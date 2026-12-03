"""Support sessions & message log (UC-01, FR-CVI-01/05, FR-STT-05, FR-ADM-03)."""
import uuid
from collections import Counter

from ..db import row_to_dict, rows_to_list, utcnow
from . import tickets as ticket_service

SMALL_TALK = {"greeting", "thanks", "goodbye", "general_inquiry", "unclear", "confirmation"}


def start_session(conn, channel: str = "voice", user_agent: str | None = None) -> dict:
    sid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO sessions (id, channel, status, started_at, user_agent) VALUES (?, ?, 'active', ?, ?)",
        (sid, channel if channel in ("voice", "text") else "voice", utcnow(), (user_agent or "")[:300]),
    )
    conn.commit()
    return get_session(conn, sid)


def get_session(conn, session_id: str) -> dict | None:
    return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone())


def get_messages(conn, session_id: str) -> list[dict]:
    return rows_to_list(conn.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,)).fetchall())


def add_message(conn, session_id: str, role: str, text: str, created_at: str | None = None, **meta) -> dict:
    cols = ["session_id", "role", "text", "created_at", *meta.keys()]
    vals = [session_id, role, text, created_at or utcnow(), *meta.values()]
    cur = conn.execute(
        f"INSERT INTO messages ({', '.join(cols)}) VALUES ({', '.join('?' * len(vals))})", vals
    )
    return row_to_dict(conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone())


def update_session(conn, session_id: str, **fields) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE sessions SET {sets} WHERE id = ?", (*fields.values(), session_id))


def summarize(conn, session_id: str) -> tuple[str, str | None, bool]:
    msgs = get_messages(conn, session_id)
    session = get_session(conn, session_id)
    user_msgs = [m for m in msgs if m["role"] == "user"]
    intents = Counter(m["intent"] for m in user_msgs if m["intent"] and m["intent"] not in SMALL_TALK)
    answered = any(m["role"] == "assistant" and m["source"] in ("kb", "ai") for m in msgs)
    primary = intents.most_common(1)[0][0] if intents else None
    escalated = bool(session["escalated"])
    resolved = answered and not escalated and session.get("feedback") != "not_resolved"
    outcome = "escalated to a human agent" if escalated else ("resolved by AI" if resolved else "unresolved")
    topics = ", ".join(i.replace("_", " ") for i, _ in intents.most_common(3)) or "general conversation"
    summary = f"{len(user_msgs)} customer message(s) about {topics}; {outcome}."
    return summary, primary, resolved


def end_session(conn, session_id: str) -> dict | None:
    session = get_session(conn, session_id)
    if session is None:
        return None
    if session["status"] != "ended" and session["ended_at"] is None:
        summary, primary, resolved = summarize(conn, session_id)
        update_session(
            conn, session_id, status="escalated" if session["escalated"] else "ended", ended_at=utcnow(),
            summary=summary, primary_intent=primary, resolved=int(resolved), pending_escalation=0,
        )
        # Refresh the transcript on the ticket so agents see the whole conversation (FR-ESC-02)
        ticket = ticket_service.ticket_for_session(conn, session_id)
        if ticket:
            conn.execute(
                "UPDATE tickets SET transcript = ?, updated_at = ? WHERE id = ?",
                (ticket_service.build_transcript(conn, session_id), utcnow(), ticket["id"]),
            )
        conn.commit()
    return get_session(conn, session_id)


def set_feedback(conn, session_id: str, resolved: bool) -> dict | None:
    session = get_session(conn, session_id)
    if session is None:
        return None
    feedback = "resolved" if resolved else "not_resolved"
    new_resolved = int(resolved and not session["escalated"])
    update_session(conn, session_id, feedback=feedback, resolved=new_resolved)
    conn.commit()
    return get_session(conn, session_id)


def list_sessions(conn, status: str = "", search: str = "", date_from: str = "", date_to: str = "",
                  limit: int = 200) -> list[dict]:
    sql = (
        "SELECT s.*, (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.role = 'user') AS user_messages, "
        "(SELECT CAST(AVG(response_ms) AS INTEGER) FROM messages m WHERE m.session_id = s.id AND m.role = 'assistant' "
        " AND response_ms IS NOT NULL) AS avg_response_ms, "
        "(SELECT text FROM messages m WHERE m.session_id = s.id AND m.role = 'user' ORDER BY id LIMIT 1) AS first_query, "
        "(SELECT reference FROM tickets t WHERE t.session_id = s.id ORDER BY id DESC LIMIT 1) AS ticket_reference "
        "FROM sessions s WHERE 1=1"
    )
    params: list = []
    if status == "resolved":
        sql += " AND s.resolved = 1"
    elif status:
        sql += " AND s.status = ?"
        params.append(status)
    if date_from:
        sql += " AND s.started_at >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND s.started_at <= ?"
        params.append(date_to + "T23:59:59" if len(date_to) == 10 else date_to)
    if search:
        sql += " AND (s.id LIKE ? OR s.summary LIKE ? OR EXISTS (SELECT 1 FROM messages m WHERE m.session_id = s.id AND m.text LIKE ?))"
        like = f"%{search}%"
        params += [like, like, like]
    sql += " ORDER BY s.started_at DESC LIMIT ?"
    params.append(limit)
    return rows_to_list(conn.execute(sql, params).fetchall())
