"""Preliminary financial verification for billing disputes and network diagnostics.

Verification never decides a dispute. It records what the authoritative records show
(matching_transaction | ambiguous | no_match | insufficient_evidence | unavailable) so a human
billing agent starts with evidence. Absence of a match is not treated as proof the claim is false.
"""
from datetime import timedelta

from ..db import all_rows, iso, utcnow_dt
from .accounts import rupees


def _window(when: str | None):
    now = utcnow_dt()
    if when == "today":
        return iso(now - timedelta(hours=30)), "the last day"
    if when == "yesterday":
        return iso(now - timedelta(hours=54)), "the last two days"
    if when == "last_week":
        return iso(now - timedelta(days=10)), "the last 10 days"
    return iso(now - timedelta(days=30)), "the last 30 days"


def verify_dispute(conn, account: dict, entities: dict) -> dict:
    try:
        since, window_label = _window(entities.get("when"))
        deductions = all_rows(conn, "SELECT id, reference, amount_paisa, description, created_at FROM transactions "
                                    "WHERE account_id = ? AND amount_paisa < 0 AND created_at >= ? ORDER BY id DESC LIMIT 20",
                              (account["id"], since))
    except Exception:
        return {"result": "unavailable", "checked": "transaction records", "window": None, "candidates": []}
    claimed = entities.get("amount_paisa")
    view = [{"reference": d["reference"], "amount": rupees(-d["amount_paisa"]), "amount_paisa": -d["amount_paisa"],
             "description": d["description"], "created_at": d["created_at"]} for d in deductions]
    out = {"window": window_label, "claimed_amount_paisa": claimed, "claimed_when": entities.get("when"),
           "deductions_in_window": len(deductions)}
    if claimed:
        matches = [v for v in view if v["amount_paisa"] == claimed]
        if len(matches) == 1:
            return {**out, "result": "matching_transaction", "candidates": matches}
        if len(matches) > 1:
            return {**out, "result": "ambiguous", "candidates": matches[:5]}
        return {**out, "result": "no_match", "candidates": view[:5]}
    if view:
        return {**out, "result": "insufficient_evidence", "candidates": view[:5]}
    return {**out, "result": "no_match", "candidates": []}


def diagnose_network(conn, account: dict, subscriptions: list[dict]) -> dict:
    outages = all_rows(conn, "SELECT id, city, service, severity, description, starts_at FROM outages "
                             "WHERE status = 'active' AND lower(city) = lower(?) ORDER BY severity DESC, id DESC", (account["city"],))
    data_remaining = sum(max(s["data_total_mb"] - s["data_used_mb"], 0) for s in subscriptions)
    return {
        "city": account["city"],
        "outage": outages[0] if outages else None,
        "active_packages": len(subscriptions),
        "data_remaining_mb": data_remaining,
        "balance_paisa": account["balance_paisa"],
        "account_status": account["status"],
    }
