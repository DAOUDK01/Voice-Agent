"""Conversations and messages: one store for AI turns, agent chat and system notices."""
import json
import uuid
from collections import Counter

from ..db import all_rows, one, scalar, transaction, utcnow
from ..errors import ApiError, not_found
from . import replies

CONTEXT_DEFAULT = {
    "language": "en", "last_intent": None, "referenced_package_id": None, "pending_quote": None,
    "troubleshooting": {"active": False, "attempts": 0, "steps_given": 0}, "kb_misses": 0, "department": None,
}


def get_owned(conn, user: dict, conversation_id: str) -> dict:
    c = one(conn, "SELECT * FROM conversations WHERE id = ?", (conversation_id,))
    if c is None or (user["role"] == "customer" and c["user_id"] != user["id"]):
        raise not_found("Conversation")
    return c


def context(conv: dict) -> dict:
    try:
        ctx = json.loads(conv.get("context_json") or "{}")
    except json.JSONDecodeError:
        ctx = {}
    merged = json.loads(json.dumps(CONTEXT_DEFAULT))
    merged.update(ctx)
    return merged


def save_context(conn, conversation_id: str, ctx: dict, **fields):
    fields = {"context_json": json.dumps(ctx, ensure_ascii=False), "last_activity_at": utcnow(), **fields}
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE conversations SET {sets} WHERE id = ?", (*fields.values(), conversation_id))


def start(conn, user: dict, channel: str, language: str) -> dict:
    language = language if language in ("en", "ur", "roman_ur") else "en"
    cid = uuid.uuid4().hex
    now = utcnow()
    ctx = {**CONTEXT_DEFAULT, "language": language}
    first_name = user["full_name"].split(" ")[0]
    welcome = replies.render("welcome", language, name=first_name)
    with transaction(conn):
        conn.execute("INSERT INTO conversations (id, user_id, channel, status, mode, language, context_json, started_at, last_activity_at) "
                     "VALUES (?, ?, ?, 'active', 'ai', ?, ?, ?, ?)",
                     (cid, user["id"], channel if channel in ("voice", "text") else "voice", language, json.dumps(ctx), now, now))
        add_message(conn, cid, "ai", welcome["text"], speech_text=welcome["speech_text"], language=language)
    return {"conversation": one(conn, "SELECT * FROM conversations WHERE id = ?", (cid,)), "welcome": welcome}


def add_message(conn, conversation_id: str, sender: str, text: str, *, sender_user_id: int | None = None, speech_text: str | None = None,
                language: str | None = None, input_mode: str | None = None, turn_id: str | None = None,
                client_msg_id: str | None = None, decision_event_id: int | None = None) -> dict:
    cur = conn.execute(
        "INSERT INTO messages (conversation_id, sender, sender_user_id, text, speech_text, language, input_mode, turn_id, client_msg_id, "
        "decision_event_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (conversation_id, sender, sender_user_id, text[:4000], speech_text, language, input_mode, turn_id, client_msg_id,
         decision_event_id, utcnow()),
    )
    return public_message(one(conn, "SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)), conn)


def public_message(m: dict, conn=None) -> dict:
    out = {k: m[k] for k in ("id", "sender", "text", "language", "input_mode", "turn_id", "client_msg_id", "created_at")}
    if m["sender"] == "agent" and conn is not None and m["sender_user_id"]:
        name = scalar(conn, "SELECT full_name FROM users WHERE id = ?", (m["sender_user_id"],)) or "Agent"
        out["sender_name"] = name.split(" ")[0]
    return out


def messages_since(conn, conversation_id: str, after_id: int = 0, limit: int = 200) -> list[dict]:
    rows = all_rows(conn, "SELECT * FROM messages WHERE conversation_id = ? AND id > ? ORDER BY id LIMIT ?",
                    (conversation_id, after_id, limit))
    return [public_message(r, conn) for r in rows]


def state(conn, conv: dict) -> dict:
    ticket = one(conn, "SELECT id, reference, status, assigned_agent_id, handover FROM tickets WHERE conversation_id = ? "
                       "ORDER BY id DESC LIMIT 1", (conv["id"],))
    ctx = context(conv)
    return {"id": conv["id"], "status": conv["status"], "mode": conv["mode"], "channel": conv["channel"], "language": ctx["language"],
            "pending_confirmation": bool(ctx.get("pending_quote")), "ticket": ticket, "started_at": conv["started_at"],
            "ended_at": conv["ended_at"]}


def summarize(conn, conv_id: str) -> tuple[str, str | None]:
    events = all_rows(conn, "SELECT intent, final_action, outcome FROM decision_events WHERE conversation_id = ? ORDER BY id", (conv_id,))
    intents = Counter(e["intent"] for e in events if e["intent"] not in (None, "greeting", "thanks", "goodbye", "unknown"))
    primary = intents.most_common(1)[0][0] if intents else None
    topics = ", ".join(i.replace("_", " ") for i, _ in intents.most_common(3)) or "general conversation"
    actions = Counter(e["final_action"] for e in events if e["final_action"])
    committed = sum(1 for e in events if e["outcome"] == "committed")
    escalated = actions.get("ESCALATE", 0) + actions.get("CREATE_TICKET", 0)
    summary = f"{len(events)} customer turn(s) about {topics}."
    if committed:
        summary += f" {committed} package activation(s) committed."
    if escalated:
        summary += " Escalated to human support."
    return summary, primary


def end(conn, user: dict, conversation_id: str) -> dict:
    conv = get_owned(conn, user, conversation_id)
    if conv["status"] == "ended":
        return conv
    summary, primary = summarize(conn, conversation_id)
    with transaction(conn):
        resolved_by = conv["resolved_by"]
        if resolved_by is None and not conv["escalated"]:
            answered = scalar(conn, "SELECT COUNT(*) FROM decision_events WHERE conversation_id = ? AND final_action IN "
                                    "('ANSWER','RECOMMEND','TROUBLESHOOT','EXECUTE_AUTHORIZED_OPERATION') AND status = 'completed'",
                              (conversation_id,))
            resolved_by = "ai" if answered else None
        conn.execute("UPDATE activation_quotes SET status = 'cancelled' WHERE conversation_id = ? AND status = 'pending'", (conversation_id,))
        ctx = context(conv)
        ctx["pending_quote"] = None
        save_context(conn, conversation_id, ctx, status="ended", ended_at=utcnow(), summary=summary, primary_intent=primary,
                     resolved_by=resolved_by)
    return one(conn, "SELECT * FROM conversations WHERE id = ?", (conversation_id,))


def list_for_user(conn, user_id: int, limit: int = 30) -> list[dict]:
    return all_rows(conn, "SELECT c.id, c.channel, c.status, c.mode, c.language, c.summary, c.primary_intent, c.escalated, c.started_at, c.ended_at, "
                          "(SELECT text FROM messages m WHERE m.conversation_id = c.id AND m.sender = 'customer' ORDER BY id LIMIT 1) AS first_message, "
                          "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count "
                          "FROM conversations c WHERE c.user_id = ? ORDER BY c.started_at DESC LIMIT ?", (user_id, limit))


def ensure_active(conv: dict):
    if conv["status"] != "active":
        raise ApiError(409, "conversation_ended", "This conversation has ended. Please start a new call.")
