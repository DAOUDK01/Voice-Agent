"""Agent portal API: availability, queue, claim/accept, live chat, notes, status, reassign, handback."""
import json
import sqlite3

from flask import Blueprint, g, jsonify, request

from ..audit import audit
from ..db import all_rows, one, scalar, transaction, utcnow
from ..errors import ApiError, bad_request, conflict
from ..schemas import AvailabilityIn, ChatIn, NoteIn, ReassignIn, StatusIn
from ..security import rate_limit, require_role
from ..services import conversations as convs
from ..services import tickets as ticket_service
from ..services.notifications import notify

bp = Blueprint("agent", __name__, url_prefix="/api/agent")


def _ticket(ticket_id):
    return ticket_service.load_for(g.db, g.user, ticket_id)


def _staff_view(t):
    out = ticket_service.view(g.db, t, g.user)
    after = int(request.args.get("after", 0) or 0)
    out["messages"] = convs.messages_since(g.db, t["conversation_id"], after) if t["conversation_id"] else []
    out["ai_attempts"] = all_rows(g.db, "SELECT turn_id, redacted_query, language, intent, sentiment_label, final_action, outcome, policy_reason, "
                                        "created_at FROM decision_events WHERE conversation_id = ? ORDER BY id DESC LIMIT 15",
                                  (t["conversation_id"],)) if t["conversation_id"] else []
    out["conversation_summary"] = scalar(g.db, "SELECT summary FROM conversations WHERE id = ?", (t["conversation_id"],))
    return out


@bp.get("/me")
@require_role("agent")
def me():
    st = one(g.db, "SELECT availability, updated_at FROM agent_status WHERE user_id = ?", (g.user["id"],)) or {"availability": "offline"}
    dept = one(g.db, "SELECT code, name FROM departments WHERE id = ?", (g.user["department_id"],))
    active = scalar(g.db, "SELECT COUNT(*) FROM tickets WHERE assigned_agent_id = ? AND status IN ('assigned','in_progress','awaiting_customer','reopened')",
                    (g.user["id"],))
    queued = scalar(g.db, "SELECT COUNT(*) FROM tickets WHERE assigned_agent_id IS NULL AND department_id = ? AND status IN ('open','waiting','reopened')",
                    (g.user["department_id"],))
    return jsonify({"availability": st["availability"], "department": dept, "active_tickets": active, "queued_in_department": queued})


@bp.put("/availability")
@require_role("agent")
def availability():
    data = AvailabilityIn.model_validate(request.get_json(silent=True) or {})
    g.db.execute("INSERT INTO agent_status (user_id, availability, updated_at) VALUES (?, ?, ?) "
                 "ON CONFLICT(user_id) DO UPDATE SET availability = excluded.availability, updated_at = excluded.updated_at",
                 (g.user["id"], data.availability, utcnow()))
    audit(g.db, g.user, "agent.availability", "user", g.user["id"], {"availability": data.availability})
    assigned = ticket_service.process_queue(g.db, g.user["department_id"]) if data.availability == "online" else 0
    return jsonify({"availability": data.availability, "assigned_from_queue": assigned})


@bp.get("/tickets")
@require_role("agent")
def tickets():
    a = request.args
    return jsonify({"items": ticket_service.list_for_staff(g.db, g.user, scope=a.get("scope", "mine"), status=a.get("status", ""),
                                                          priority=a.get("priority", ""), search=a.get("q", ""))})


@bp.get("/tickets/<int:ticket_id>")
@require_role("agent")
def ticket(ticket_id):
    return jsonify(_staff_view(_ticket(ticket_id)))


@bp.post("/tickets/<int:ticket_id>/claim")
@require_role("agent")
def claim(ticket_id):
    _ticket(ticket_id)
    return jsonify(_staff_view(ticket_service.claim(g.db, g.user, ticket_id)))


@bp.post("/tickets/<int:ticket_id>/accept")
@require_role("agent")
def accept(ticket_id):
    _ticket(ticket_id)
    return jsonify(_staff_view(ticket_service.accept(g.db, g.user, ticket_id)))


@bp.post("/tickets/<int:ticket_id>/status")
@require_role("agent")
def status(ticket_id):
    data = StatusIn.model_validate(request.get_json(silent=True) or {})
    _ticket(ticket_id)
    return jsonify(_staff_view(ticket_service.change_status(g.db, g.user, ticket_id, data.status, data.note)))


@bp.post("/tickets/<int:ticket_id>/reassign")
@require_role("agent")
def reassign(ticket_id):
    data = ReassignIn.model_validate(request.get_json(silent=True) or {})
    _ticket(ticket_id)
    t = ticket_service.reassign(g.db, g.user, ticket_id, data.agent_id, data.note)
    return jsonify({"ok": True, "ticket_id": t["id"]})


@bp.post("/tickets/<int:ticket_id>/notes")
@require_role("agent")
def note(ticket_id):
    data = NoteIn.model_validate(request.get_json(silent=True) or {})
    t = _ticket(ticket_id)
    if t["assigned_agent_id"] != g.user["id"]:
        raise ApiError(403, "forbidden", "Claim the ticket before adding notes")
    ticket_service.add_note(g.db, g.user, ticket_id, data.body)
    return jsonify(_staff_view(ticket_service.get(g.db, ticket_id))), 201


@bp.post("/tickets/<int:ticket_id>/messages")
@require_role("agent")
@rate_limit("agent_chat", 60, 60)
def message(ticket_id):
    data = ChatIn.model_validate(request.get_json(silent=True) or {})
    t = _ticket(ticket_id)
    if t["assigned_agent_id"] != g.user["id"]:
        raise conflict("not_connected", "Claim the ticket before replying to the customer")
    if t["status"] == "assigned":
        # Replying is accepting: the agent's first message connects them to the customer.
        t = ticket_service.accept(g.db, g.user, ticket_id)
    if t["status"] not in ("in_progress", "awaiting_customer"):
        raise conflict("not_connected", "This ticket is not open for replies")
    try:
        msg = convs.add_message(g.db, t["conversation_id"], "agent", data.text, sender_user_id=g.user["id"], client_msg_id=data.client_msg_id)
        first = g.user["full_name"].split(" ")[0]
        notify(g.db, t["customer_id"], "ticket", f"New reply on complaint {t['reference']}",
               f"{first} from customer support: {data.text[:160]}", f"/app/complaints/{t['id']}", dedupe_key=f"ticketmsg:{msg['id']}")
    except sqlite3.IntegrityError:
        msg = convs.public_message(one(g.db, "SELECT * FROM messages WHERE conversation_id = ? AND client_msg_id = ?",
                                       (t["conversation_id"], data.client_msg_id)), g.db)
    ticket_service.mark_read(g.db, g.user["id"], t)
    return jsonify({"message": msg}), 201


@bp.post("/tickets/<int:ticket_id>/read")
@require_role("agent")
def read(ticket_id):
    ticket_service.mark_read(g.db, g.user["id"], _ticket(ticket_id))
    return jsonify({"ok": True})


@bp.post("/tickets/<int:ticket_id>/handback")
@require_role("agent")
def handback(ticket_id):
    t = _ticket(ticket_id)
    if t["assigned_agent_id"] != g.user["id"]:
        raise ApiError(403, "forbidden", "Only the assigned agent can hand the conversation back")
    with transaction(g.db):
        ticket_service.handback_to_ai(g.db, g.user, t)
    return jsonify(_staff_view(ticket_service.get(g.db, ticket_id)))


@bp.get("/agents")
@require_role("agent", "admin")
def agents():
    rows = all_rows(g.db, "SELECT u.id, u.full_name, d.code AS department, COALESCE(s.availability, 'offline') AS availability, "
                          "(SELECT COUNT(*) FROM tickets t WHERE t.assigned_agent_id = u.id AND t.status IN ('assigned','in_progress','awaiting_customer','reopened')) AS active_tickets "
                          "FROM users u LEFT JOIN departments d ON d.id = u.department_id LEFT JOIN agent_status s ON s.user_id = u.id "
                          "WHERE u.role = 'agent' AND u.status = 'active' ORDER BY d.code, u.full_name")
    return jsonify({"items": rows})
