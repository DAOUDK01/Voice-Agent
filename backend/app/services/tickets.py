"""Escalation & support tickets (UC-03, FR-ESC-01..05)."""
from datetime import datetime

from ..db import row_to_dict, rows_to_list, utcnow

PRIORITIES = ("low", "medium", "high", "urgent")
STATUSES = ("open", "pending", "assigned", "in_review", "resolved")
URGENT_TERMS = ("fraud", "identity theft", "stolen card", "suicide", "self harm", "emergency", "police", "data breach", "harass")


def assign_priority(reason_code: str, category: str, sentiment_label: str, sensitive_hits: list[str] | None = None) -> str:
    """FR-ESC-03: priority from issue category, urgency and escalation rule."""
    hits = sensitive_hits or []
    if any(any(u in h for u in URGENT_TERMS) for h in hits):
        return "urgent"
    if reason_code == "sensitive":
        return "high"
    if sentiment_label == "angry":
        return "high"
    if category in ("Billing & Payments", "Returns & Refunds", "Account & Security"):
        return "high" if sentiment_label == "negative" else "medium"
    if reason_code in ("human_request", "repeated_failure"):
        return "medium"
    return "low"


def build_transcript(conn, session_id: str) -> str:
    rows = conn.execute(
        "SELECT role, text, created_at, intent FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
    ).fetchall()
    lines = []
    for r in rows:
        try:
            ts = datetime.fromisoformat(r["created_at"]).strftime("%H:%M:%S")
        except ValueError:
            ts = r["created_at"]
        who = "Customer" if r["role"] == "user" else "Assistant"
        lines.append(f"[{ts}] {who}: {r['text']}")
    return "\n".join(lines)


def create_ticket(conn, *, session_id: str | None, subject: str, intent: str, category: str, priority: str,
                  reason: str, transcript: str, customer_contact: str | None = None) -> dict:
    now = utcnow()
    cur = conn.execute(
        "INSERT INTO tickets (reference, session_id, subject, intent, category, priority, status, reason, transcript, "
        "customer_contact, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
        (f"tmp-{now}-{session_id}", session_id, subject[:200], intent, category, priority, reason, transcript,
         customer_contact, now, now),
    )
    ticket_id = cur.lastrowid
    reference = f"TKT-{1000 + ticket_id}"
    conn.execute("UPDATE tickets SET reference = ? WHERE id = ?", (reference, ticket_id))
    conn.commit()
    return get_ticket(conn, ticket_id)


def get_ticket(conn, ticket_id: int) -> dict | None:
    return row_to_dict(conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone())


def ticket_for_session(conn, session_id: str) -> dict | None:
    return row_to_dict(
        conn.execute("SELECT * FROM tickets WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
    )


def list_tickets(conn, status: str = "", priority: str = "", search: str = "") -> list[dict]:
    sql = "SELECT * FROM tickets WHERE 1=1"
    params: list = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if priority:
        sql += " AND priority = ?"
        params.append(priority)
    if search:
        sql += " AND (reference LIKE ? OR subject LIKE ? OR category LIKE ? OR assigned_to LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like, like]
    sql += (" ORDER BY CASE status WHEN 'resolved' THEN 1 ELSE 0 END, "
            "CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, created_at DESC")
    return rows_to_list(conn.execute(sql, params).fetchall())


def update_ticket(conn, ticket_id: int, changes: dict) -> dict | None:
    ticket = get_ticket(conn, ticket_id)
    if ticket is None:
        return None
    fields = {}
    if changes.get("status") is not None:
        if changes["status"] not in STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(STATUSES)}")
        fields["status"] = changes["status"]
        fields["resolved_at"] = utcnow() if changes["status"] == "resolved" else None
    if changes.get("priority") is not None:
        if changes["priority"] not in PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(PRIORITIES)}")
        fields["priority"] = changes["priority"]
    if changes.get("assigned_to") is not None:
        fields["assigned_to"] = changes["assigned_to"].strip() or None
        # Assigning an agent to an open ticket moves it to "assigned" unless a different status was chosen.
        if fields["assigned_to"] and ticket["status"] == "open" and fields.get("status", "open") == "open":
            fields["status"] = "assigned"
    if changes.get("notes") is not None:
        fields["notes"] = changes["notes"][:5000]
    if not fields:
        return ticket
    fields["updated_at"] = utcnow()
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE tickets SET {sets} WHERE id = ?", (*fields.values(), ticket_id))
    conn.commit()
    return get_ticket(conn, ticket_id)


def ticket_counts(conn) -> dict:
    rows = conn.execute("SELECT status, COUNT(*) c FROM tickets GROUP BY status").fetchall()
    return {r["status"]: r["c"] for r in rows}
