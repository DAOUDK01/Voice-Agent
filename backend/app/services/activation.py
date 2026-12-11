"""Package activation: quote -> explicit confirmation -> atomic, idempotent execution.

Invariants (tested directly against the database):
  * Every committed activation has exactly one deduction transaction and one subscription.
  * Any failure leaves balances, transactions and subscriptions unchanged.
  * A quote is bound to customer, package, package version, price, auth session, conversation
    and expiry; it can be consumed at most once (UNIQUE transactions.quote_id).
  * Replaying a completed quote returns the original result (lost-response retry).
  * Balance is debited with a conditional UPDATE inside BEGIN IMMEDIATE, so concurrent
    requests cannot overspend; balance_paisa also has a CHECK (>= 0) constraint.
"""
import json
import secrets
from datetime import timedelta

from ..audit import audit, security_event
from ..config import config
from ..db import in_future, iso, one, parse_iso, scalar, transaction, utcnow, utcnow_dt
from ..errors import ApiError
from . import packages as pkg_service
from .accounts import account_for_user, expire_due, new_reference, rupees
from .notifications import notify

# Test hook: names of steps at which to simulate a write failure (always empty in production).
FAULTS: set[str] = set()


def _fault(step: str):
    if step in FAULTS:
        raise RuntimeError(f"simulated failure at {step}")


class ActivationRejected(ApiError):
    def __init__(self, code: str, message: str, extra: dict | None = None):
        super().__init__(409 if code not in ("not_found",) else 404, code, message, extra=extra)


def _check_package(conn, pkg: dict | None, account: dict) -> None:
    if pkg is None:
        raise ActivationRejected("package_not_found", "That package does not exist")
    if not pkg["is_available"]:
        raise ActivationRejected("package_unavailable", f"{pkg['name']} is not currently available")
    ok, why = pkg_service.is_eligible(pkg, account)
    if not ok:
        raise ActivationRejected("not_eligible", f"{pkg['name']} is not available for your account. {why}.")
    if account["status"] != "active":
        raise ActivationRejected("account_inactive", "Your account is not active")
    active_same = scalar(conn, "SELECT COUNT(*) FROM subscriptions WHERE account_id = ? AND package_id = ? AND status = 'active'",
                         (account["id"], pkg["id"]))
    if active_same:
        raise ActivationRejected("already_active", f"{pkg['name']} is already active on your number. You can activate it again after it expires.")
    if pkg["compatibility_group"]:
        clash = one(conn, "SELECT s.package_name FROM subscriptions s JOIN packages p ON p.id = s.package_id "
                          "WHERE s.account_id = ? AND s.status = 'active' AND p.compatibility_group = ?",
                    (account["id"], pkg["compatibility_group"]))
        if clash:
            raise ActivationRejected("incompatible", f"{pkg['name']} cannot be combined with your active {clash['package_name']}.")


def _quote_view(q: dict, pkg: dict, account: dict) -> dict:
    return {
        "token": q["token"],
        "status": q["status"],
        "expires_at": q["expires_at"],
        "package": pkg_service.present(pkg),
        "price_paisa": q["price_paisa"],
        "price_display": rupees(q["price_paisa"]),
        "balance_paisa": account["balance_paisa"],
        "balance_display": rupees(account["balance_paisa"]),
        "sufficient_balance": account["balance_paisa"] >= q["price_paisa"],
        "balance_after_display": rupees(account["balance_paisa"] - q["price_paisa"]) if account["balance_paisa"] >= q["price_paisa"] else None,
    }


def create_quote(conn, user: dict, package_id: int, *, channel: str = "portal", conversation_id: str | None = None,
                 auth_session_id: int | None = None) -> dict:
    """Step 1: server resolves the package and states the exact price and benefits. Nothing is charged."""
    account = account_for_user(conn, user["id"])
    expire_due(conn, account["id"])
    pkg = pkg_service.get(conn, package_id)
    _check_package(conn, pkg, account)
    if account["balance_paisa"] < pkg["price_paisa"]:
        raise ActivationRejected(
            "insufficient_balance",
            f"Your balance is {rupees(account['balance_paisa'])}, but {pkg['name']} costs {rupees(pkg['price_paisa'])}.",
            extra={"balance_paisa": account["balance_paisa"], "price_paisa": pkg["price_paisa"],
                   "shortfall_paisa": pkg["price_paisa"] - account["balance_paisa"]},
        )
    with transaction(conn):
        # Only one pending confirmation per customer: older ones become stale.
        conn.execute("UPDATE activation_quotes SET status = 'cancelled' WHERE user_id = ? AND status = 'pending'", (user["id"],))
        token = secrets.token_urlsafe(18)
        conn.execute(
            "INSERT INTO activation_quotes (token, user_id, account_id, package_id, package_version, price_paisa, conversation_id, "
            "auth_session_id, channel, status, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (token, user["id"], account["id"], pkg["id"], pkg["version"], pkg["price_paisa"], conversation_id, auth_session_id,
             channel, utcnow(), in_future(seconds=config.QUOTE_TTL_SECONDS)),
        )
    q = one(conn, "SELECT * FROM activation_quotes WHERE token = ?", (token,))
    return _quote_view(q, pkg, account)


def cancel_quote(conn, user: dict, token: str) -> None:
    conn.execute("UPDATE activation_quotes SET status = 'cancelled' WHERE token = ? AND user_id = ? AND status = 'pending'",
                 (token, user["id"]))


def pending_quote(conn, user_id: int, conversation_id: str | None = None) -> dict | None:
    sql = "SELECT * FROM activation_quotes WHERE user_id = ? AND status = 'pending' AND expires_at > ?"
    params: list = [user_id, utcnow()]
    if conversation_id:
        sql += " AND conversation_id = ?"
        params.append(conversation_id)
    return one(conn, sql + " ORDER BY id DESC LIMIT 1", params)


def _fail_quote(conn, quote_id: int, status: str, code: str):
    conn.execute("UPDATE activation_quotes SET status = ?, failure_code = ? WHERE id = ? AND status = 'pending'",
                 (status, code, quote_id))


def confirm(conn, user: dict, token: str, *, auth_session_id: int | None = None, conversation_id: str | None = None) -> dict:
    """Step 2: explicit confirmation. Revalidates everything, then executes atomically.

    Returns {"replayed": bool, "transaction": {...}, "subscription": {...}, "balance_paisa": int}.
    Raises ActivationRejected with a stable code on any business-rule failure.
    """
    q = one(conn, "SELECT * FROM activation_quotes WHERE token = ?", (token or "",))
    if q is None or q["user_id"] != user["id"]:
        if q is not None:  # someone else's quote: never reveal or execute it
            security_event(conn, "blocked_operation", user["id"], "activation confirm with another customer's quote")
        raise ActivationRejected("quote_not_found", "This confirmation is not valid. Please request the package again.")
    if q["status"] == "completed":
        return {**json.loads(q["result_json"]), "replayed": True}
    if q["status"] != "pending":
        raise ActivationRejected(f"quote_{q['status']}", "This confirmation is no longer valid. Please request the package again.")
    if parse_iso(q["expires_at"]) <= utcnow_dt():
        _fail_quote(conn, q["id"], "expired", "expired")
        raise ActivationRejected("quote_expired", "The confirmation expired. Please request the package again to see the current price.")
    if q["auth_session_id"] and auth_session_id and q["auth_session_id"] != auth_session_id:
        _fail_quote(conn, q["id"], "cancelled", "session_mismatch")
        raise ActivationRejected("quote_session_mismatch", "This confirmation belongs to a different sign-in session.")
    if q["conversation_id"] and conversation_id != q["conversation_id"]:
        raise ActivationRejected("quote_conversation_mismatch", "This confirmation belongs to a different conversation.")

    # Pre-checks that permanently invalidate the quote (persisted outside the money transaction).
    account = account_for_user(conn, user["id"])
    expire_due(conn, account["id"])
    pkg = pkg_service.get(conn, q["package_id"])
    if pkg is None or pkg["version"] != q["package_version"] or pkg["price_paisa"] != q["price_paisa"]:
        _fail_quote(conn, q["id"], "cancelled", "terms_changed")
        raise ActivationRejected("price_changed", "The package price or terms changed since you were quoted. Please review the new price and confirm again.")
    try:
        _check_package(conn, pkg, account)
    except ActivationRejected as exc:
        # A concurrent request for the same quote may have just committed it (e.g. the package is
        # now "already active" because of it): return the original result instead of an error.
        latest = one(conn, "SELECT status, result_json FROM activation_quotes WHERE id = ?", (q["id"],))
        if latest["status"] == "completed":
            return {**json.loads(latest["result_json"]), "replayed": True}
        _fail_quote(conn, q["id"], "failed", exc.code)
        raise

    result = None
    try:
        with transaction(conn):
            # Re-read inside the write lock: closes the race with any concurrent confirmation.
            locked = one(conn, "SELECT status, result_json FROM activation_quotes WHERE id = ?", (q["id"],))
            if locked["status"] == "completed":
                result = {**json.loads(locked["result_json"]), "replayed": True}
            elif locked["status"] != "pending":
                raise ActivationRejected(f"quote_{locked['status']}", "This confirmation is no longer valid.")
            else:
                conn.execute("UPDATE activation_quotes SET status = 'processing' WHERE id = ? AND status = 'pending'", (q["id"],))
                debit = conn.execute(
                    "UPDATE accounts SET balance_paisa = balance_paisa - ?, updated_at = ? WHERE id = ? AND balance_paisa >= ?",
                    (q["price_paisa"], utcnow(), account["id"], q["price_paisa"]),
                )
                if debit.rowcount != 1:
                    raise ActivationRejected("insufficient_balance", f"Your balance is not enough for {pkg['name']} ({rupees(q['price_paisa'])}).")
                _fault("after_debit")
                balance_after = scalar(conn, "SELECT balance_paisa FROM accounts WHERE id = ?", (account["id"],))
                now_dt = utcnow_dt()
                ref = new_reference("TXN")
                tx_cur = conn.execute(
                    "INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, package_id, quote_id, created_by, created_at) "
                    "VALUES (?, ?, 'package_purchase', ?, ?, ?, ?, ?, ?, ?)",
                    (ref, account["id"], -q["price_paisa"], balance_after, f"{pkg['name']} activation", pkg["id"], q["id"], user["id"], iso(now_dt)),
                )
                _fault("after_transaction")
                expires = now_dt + timedelta(days=pkg["validity_days"])
                sub_cur = conn.execute(
                    "INSERT INTO subscriptions (account_id, package_id, transaction_id, package_name, price_paisa, data_total_mb, onnet_total, "
                    "offnet_total, sms_total, activated_at, expires_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')",
                    (account["id"], pkg["id"], tx_cur.lastrowid, pkg["name"], q["price_paisa"], pkg["data_mb"], pkg["onnet_minutes"],
                     pkg["offnet_minutes"], pkg["sms"], iso(now_dt), iso(expires)),
                )
                _fault("after_subscription")
                result = {
                    "replayed": False,
                    "transaction": {"id": tx_cur.lastrowid, "reference": ref, "amount_paisa": -q["price_paisa"],
                                    "amount_display": rupees(q["price_paisa"]), "created_at": iso(now_dt)},
                    "subscription": {"id": sub_cur.lastrowid, "package_name": pkg["name"], "benefits": pkg_service.benefits_text(pkg),
                                     "activated_at": iso(now_dt), "expires_at": iso(expires)},
                    "balance_paisa": balance_after,
                    "balance_display": rupees(balance_after),
                }
                conn.execute("UPDATE activation_quotes SET status = 'completed', result_json = ?, completed_at = ? WHERE id = ?",
                             (json.dumps(result), utcnow(), q["id"]))
                notify(conn, user["id"], "activation", f"{pkg['name']} activated",
                       f"{rupees(q['price_paisa'])} was deducted. {pkg_service.benefits_text(pkg)} valid until expiry.",
                       "/app", dedupe_key=f"activation:{q['id']}")
                audit(conn, user, "package.activated", "subscription", sub_cur.lastrowid,
                      {"package": pkg["code"], "price_paisa": q["price_paisa"], "reference": ref, "channel": q["channel"]})
                _fault("before_commit")
    except ActivationRejected as exc:
        if exc.code == "insufficient_balance":
            _fail_quote(conn, q["id"], "failed", exc.code)
        raise
    except Exception:
        # Write failure: the whole transaction rolled back. The quote stays pending so a retry is safe.
        raise ApiError(503, "activation_failed", "We could not complete the activation. No amount was deducted. Please try again.")
    return result
