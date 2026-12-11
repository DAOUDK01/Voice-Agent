"""Customer accounts: balance, subscriptions/resources, transactions, lifecycle and sandbox top-ups.

All values come from authoritative relational records. The LLM never writes here.
"""
import secrets

from ..audit import audit
from ..db import all_rows, one, transaction, utcnow
from ..errors import ApiError, bad_request
from ..phone import mask_phone
from .notifications import notify

SANDBOX_TOPUP_MAX_PAISA = 500_000  # Rs 5,000 per sandbox top-up


def rupees(paisa: int) -> str:
    """Format paisa as 'Rs 1,234' or 'Rs 12.50'."""
    sign = "-" if paisa < 0 else ""
    p = abs(int(paisa))
    whole, frac = divmod(p, 100)
    return f"{sign}Rs {whole:,}" + (f".{frac:02d}" if frac else "")


def new_reference(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(5).upper()}"


def account_for_user(conn, user_id: int) -> dict:
    acc = one(conn, "SELECT * FROM accounts WHERE user_id = ?", (user_id,))
    if acc is None:
        raise ApiError(404, "no_account", "No telecom account is linked to this profile")
    return acc


def expire_due(conn, account_id: int | None = None) -> int:
    """Natural expiry of subscriptions whose validity has passed (internal lifecycle)."""
    now = utcnow()
    sql = ("SELECT s.id, s.package_name, a.user_id FROM subscriptions s JOIN accounts a ON a.id = s.account_id "
           "WHERE s.status = 'active' AND s.expires_at <= ?")
    params: list = [now]
    if account_id is not None:
        sql += " AND s.account_id = ?"
        params.append(account_id)
    due = all_rows(conn, sql, params)
    if not due:
        return 0
    with transaction(conn):
        for s in due:
            conn.execute("UPDATE subscriptions SET status = 'expired' WHERE id = ? AND status = 'active'", (s["id"],))
            notify(conn, s["user_id"], "expiry", f"{s['package_name']} has expired",
                   "Your package validity has ended. You can activate a new package any time from Packages.",
                   "/app/packages", dedupe_key=f"expired:{s['id']}")
    return len(due)


def notify_expiring_soon(conn, account_id: int, user_id: int):
    """One reminder per subscription when less than 24 hours remain."""
    from ..db import in_future

    soon = all_rows(conn, "SELECT id, package_name, expires_at FROM subscriptions WHERE account_id = ? AND status = 'active' "
                          "AND expires_at <= ? AND expiry_notified = 0", (account_id, in_future(hours=24)))
    for s in soon:
        notify(conn, user_id, "expiry", f"{s['package_name']} expires soon",
               "Your package expires within 24 hours. Remaining resources will lapse at expiry.",
               "/app", dedupe_key=f"expiring:{s['id']}")
        conn.execute("UPDATE subscriptions SET expiry_notified = 1 WHERE id = ?", (s["id"],))


def active_subscriptions(conn, account_id: int) -> list[dict]:
    rows = all_rows(conn, "SELECT * FROM subscriptions WHERE account_id = ? AND status = 'active' ORDER BY expires_at",
                    (account_id,))
    for r in rows:
        r["remaining"] = {
            "data_mb": max(r["data_total_mb"] - r["data_used_mb"], 0),
            "onnet_minutes": max(r["onnet_total"] - r["onnet_used"], 0),
            "offnet_minutes": max(r["offnet_total"] - r["offnet_used"], 0),
            "sms": max(r["sms_total"] - r["sms_used"], 0),
        }
    return rows


def resource_totals(subs: list[dict]) -> dict:
    def tot(total_key, used_key):
        total = sum(s[total_key] for s in subs)
        used = sum(min(s[used_key], s[total_key]) for s in subs)
        return {"total": total, "used": used, "remaining": total - used}

    return {
        "data_mb": tot("data_total_mb", "data_used_mb"),
        "onnet_minutes": tot("onnet_total", "onnet_used"),
        "offnet_minutes": tot("offnet_total", "offnet_used"),
        "sms": tot("sms_total", "sms_used"),
    }


def summary(conn, user: dict) -> dict:
    acc = account_for_user(conn, user["id"])
    expire_due(conn, acc["id"])
    notify_expiring_soon(conn, acc["id"], user["id"])
    acc = account_for_user(conn, user["id"])
    subs = active_subscriptions(conn, acc["id"])
    return {
        "customer": {"full_name": user["full_name"], "masked_phone": mask_phone(user["phone"])},
        "account": {"balance_paisa": acc["balance_paisa"], "balance_display": rupees(acc["balance_paisa"]),
                    "connection_type": acc["connection_type"], "city": acc["city"], "status": acc["status"]},
        "subscriptions": subs,
        "resources": resource_totals(subs),
    }


def transactions(conn, account_id: int, limit: int = 50, type_: str = "") -> list[dict]:
    sql = "SELECT id, reference, type, amount_paisa, balance_after_paisa, description, package_id, created_at FROM transactions WHERE account_id = ?"
    params: list = [account_id]
    if type_:
        sql += " AND type = ?"
        params.append(type_)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(min(max(limit, 1), 200))
    return all_rows(conn, sql, params)


def sandbox_topup(conn, admin: dict, account_id: int, amount_paisa: int, note: str) -> dict:
    """Controlled, audited sandbox balance top-up. Admin only; never available to customers or the AI."""
    if not isinstance(amount_paisa, int) or amount_paisa <= 0 or amount_paisa > SANDBOX_TOPUP_MAX_PAISA:
        raise bad_request("Top-up must be between Rs 0.01 and Rs 5,000", {"amount_paisa": "Out of range"})
    if not note or len(note.strip()) < 5:
        raise bad_request("A reason of at least 5 characters is required", {"note": "Required"})
    with transaction(conn):
        acc = one(conn, "SELECT * FROM accounts WHERE id = ?", (account_id,))
        if acc is None:
            raise ApiError(404, "not_found", "Account not found")
        conn.execute("UPDATE accounts SET balance_paisa = balance_paisa + ?, updated_at = ? WHERE id = ?",
                     (amount_paisa, utcnow(), account_id))
        new_bal = one(conn, "SELECT balance_paisa FROM accounts WHERE id = ?", (account_id,))["balance_paisa"]
        ref = new_reference("RCH")
        conn.execute(
            "INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, created_by, created_at) "
            "VALUES (?, ?, 'recharge', ?, ?, ?, ?, ?)",
            (ref, account_id, amount_paisa, new_bal, "Sandbox balance top-up", admin["id"], utcnow()),
        )
        notify(conn, acc["user_id"], "system", "Balance updated", f"{rupees(amount_paisa)} sandbox top-up was added to your balance.",
               "/app/transactions", dedupe_key=f"topup:{ref}")
        audit(conn, admin, "account.sandbox_topup", "account", account_id, {"amount_paisa": amount_paisa, "note": note.strip(), "reference": ref})
    return {"reference": ref, "balance_paisa": new_bal}
