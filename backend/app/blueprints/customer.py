"""Customer portal API. Every query is scoped to the authenticated customer's own records."""
import sqlite3

from flask import Blueprint, g, jsonify, request

from ..audit import security_event
from ..db import all_rows, one, transaction, utcnow
from ..errors import ApiError, bad_request, not_found
from ..schemas import ChatIn, ComplaintIn, ConfirmIn, FeedbackIn, NotificationReadIn, QuoteIn, ReopenIn
from ..security import rate_limit, require_role
from ..services import accounts as acc_service
from ..services import activation
from ..services import conversations as convs
from ..services import notifications as notif
from ..services import packages as pkg_service
from ..services import tickets as ticket_service

bp = Blueprint("customer", __name__, url_prefix="/api/customer")
CATEGORY = {"billing": ("Billing & deductions", "high"), "technical": ("Network & connectivity", "medium"),
            "sim_security": ("SIM & security", "critical"), "general": ("General enquiry", "standard")}


def _int(name, default=None):
    v = request.args.get(name)
    if v in (None, ""):
        return default
    try:
        return int(v)
    except ValueError:
        raise bad_request(f"{name} must be a number", {name: "Must be a number"})


@bp.get("/summary")
@require_role("customer")
def summary():
    data = acc_service.summary(g.db, g.user)
    data["notifications_unread"] = notif.list_for(g.db, g.user["id"], 1)["unread"]
    data["open_tickets"] = len([t for t in ticket_service.list_for_customer(g.db, g.user["id"]) if t["status"] not in ("resolved", "closed")])
    return jsonify(data)


@bp.get("/packages")
@require_role("customer")
def packages():
    acc = acc_service.account_for_user(g.db, g.user["id"])
    items = pkg_service.search(g.db, q=request.args.get("q", ""), period=request.args.get("period", ""), type_=request.args.get("type", ""),
                               min_price=_int("min_price"), max_price=_int("max_price"), min_data_mb=_int("min_data_mb"),
                               sort=request.args.get("sort", "price_asc"))
    active = {s["package_id"] for s in acc_service.active_subscriptions(g.db, acc["id"])}
    for p in items:
        ok, why = pkg_service.is_eligible(p, acc)
        p["eligible"], p["eligibility_note"], p["active"] = ok, why, p["id"] in active
        p["affordable"] = acc["balance_paisa"] >= p["price_paisa"]
    return jsonify({"items": items, "balance_paisa": acc["balance_paisa"]})


@bp.get("/packages/<int:package_id>")
@require_role("customer")
def package_detail(package_id):
    p = pkg_service.get(g.db, package_id)
    if p is None:
        raise not_found("Package")
    return jsonify(pkg_service.present(p))


@bp.post("/packages/recommend")
@require_role("customer")
def recommend():
    body = request.get_json(silent=True) or {}
    acc = acc_service.account_for_user(g.db, g.user["id"])
    budget = body.get("budget_paisa")
    if budget is not None and (not isinstance(budget, int) or budget <= 0):
        raise bad_request("Budget must be a positive amount", {"budget_paisa": "Invalid"})
    focus = body.get("focus") if body.get("focus") in ("data", "calls", "sms") else ""
    period = body.get("period") if body.get("period") in ("daily", "weekly", "monthly") else ""
    active = {s["package_id"] for s in acc_service.active_subscriptions(g.db, acc["id"])}
    return jsonify(pkg_service.recommend(g.db, acc, budget_paisa=budget, focus=focus, period=period, active_package_ids=active))


@bp.post("/packages/<int:package_id>/deactivate")
@require_role("customer")
def deactivate(package_id):
    security_event(g.db, "blocked_operation", g.user["id"], "customer package deactivation attempt")
    raise ApiError(403, "deactivation_not_supported", "Package deactivation is not available. Packages expire automatically at the end of their validity.")


@bp.post("/activation/quote")
@require_role("customer")
@rate_limit("quote", 30, 60)
def quote():
    data = QuoteIn.model_validate(request.get_json(silent=True) or {})
    q = activation.create_quote(g.db, g.user, data.package_id, channel="portal", auth_session_id=g.auth_session["id"])
    return jsonify(q)


@bp.post("/activation/confirm")
@require_role("customer")
@rate_limit("confirm", 20, 60)
def confirm():
    data = ConfirmIn.model_validate(request.get_json(silent=True) or {})
    result = activation.confirm(g.db, g.user, data.token, auth_session_id=g.auth_session["id"], conversation_id=None)
    return jsonify(result)


@bp.post("/activation/cancel")
@require_role("customer")
def cancel_quote():
    data = ConfirmIn.model_validate(request.get_json(silent=True) or {})
    activation.cancel_quote(g.db, g.user, data.token)
    return jsonify({"ok": True})


@bp.get("/transactions")
@require_role("customer")
def transactions():
    acc = acc_service.account_for_user(g.db, g.user["id"])
    return jsonify({"items": acc_service.transactions(g.db, acc["id"], limit=_int("limit", 50), type_=request.args.get("type", ""))})


@bp.get("/notifications")
@require_role("customer", "agent", "admin")
def notifications():
    return jsonify(notif.list_for(g.db, g.user["id"]))


@bp.post("/notifications/read")
@require_role("customer", "agent", "admin")
def notifications_read():
    data = NotificationReadIn.model_validate(request.get_json(silent=True) or {})
    notif.mark_read(g.db, g.user["id"], data.ids)
    return jsonify(notif.list_for(g.db, g.user["id"]))


@bp.get("/tickets")
@require_role("customer")
def tickets():
    return jsonify({"items": ticket_service.list_for_customer(g.db, g.user["id"])})


@bp.post("/tickets")
@require_role("customer")
@rate_limit("complaint", 10, 3600)
def create_ticket():
    data = ComplaintIn.model_validate(request.get_json(silent=True) or {})
    category, priority = CATEGORY[data.category]
    ticket, reused = ticket_service.create_or_reuse(
        g.db, customer_id=g.user["id"], conversation_id=None, category=category, department=data.category, priority=priority,
        reason=data.description[:300], summary=data.description, incident_key=f"form:{data.category}", handover=False, actor=g.user)
    # A repeat report of the same issue is added to the open complaint, so the agent sees the new details.
    convs.add_message(g.db, ticket["conversation_id"], "customer", data.description, sender_user_id=g.user["id"], input_mode="text")
    return jsonify({"ticket": ticket_service.view(g.db, ticket, g.user), "reused": reused}), (200 if reused else 201)


@bp.get("/tickets/<int:ticket_id>")
@require_role("customer")
def ticket_detail(ticket_id):
    t = ticket_service.load_for(g.db, g.user, ticket_id)
    after = _int("after", 0)
    out = ticket_service.view(g.db, t, g.user)
    out["messages"] = convs.messages_since(g.db, t["conversation_id"], after) if t["conversation_id"] else []
    if t["conversation_id"]:
        ticket_service.mark_read(g.db, g.user["id"], t)
    return jsonify(out)


@bp.post("/tickets/<int:ticket_id>/messages")
@require_role("customer")
@rate_limit("ticket_chat", 30, 60)
def ticket_message(ticket_id):
    data = ChatIn.model_validate(request.get_json(silent=True) or {})
    t = ticket_service.load_for(g.db, g.user, ticket_id)
    if t["status"] == "closed":
        raise ApiError(409, "ticket_closed", "This complaint is closed. Reopen it to send a message.")
    try:
        msg = convs.add_message(g.db, t["conversation_id"], "customer", data.text, sender_user_id=g.user["id"], input_mode="text",
                                client_msg_id=data.client_msg_id)
    except sqlite3.IntegrityError:  # duplicate submit
        msg = convs.public_message(one(g.db, "SELECT * FROM messages WHERE conversation_id = ? AND client_msg_id = ?",
                                       (t["conversation_id"], data.client_msg_id)))
    if t["status"] == "awaiting_customer":
        with transaction(g.db):
            ticket_service._set_status(g.db, t, "in_progress", g.user, "Customer replied", notify_customer=False)
    return jsonify({"message": msg}), 201


@bp.post("/tickets/<int:ticket_id>/reopen")
@require_role("customer")
def ticket_reopen(ticket_id):
    data = ReopenIn.model_validate(request.get_json(silent=True) or {})
    t = ticket_service.customer_reopen(g.db, g.user, ticket_id, data.reason)
    return jsonify(ticket_service.view(g.db, t, g.user))


@bp.post("/tickets/<int:ticket_id>/close")
@require_role("customer")
def ticket_close(ticket_id):
    t = ticket_service.customer_close(g.db, g.user, ticket_id)
    return jsonify(ticket_service.view(g.db, t, g.user))


@bp.post("/feedback")
@require_role("customer")
def feedback():
    data = FeedbackIn.model_validate(request.get_json(silent=True) or {})
    if not data.conversation_id and not data.ticket_id:
        raise bad_request("Feedback must refer to a conversation or complaint")
    if data.conversation_id:
        convs.get_owned(g.db, g.user, data.conversation_id)
    if data.ticket_id:
        t = ticket_service.load_for(g.db, g.user, data.ticket_id)
        if t["status"] not in ("resolved", "closed"):
            raise bad_request("You can rate a complaint after it is resolved")
    try:
        g.db.execute("INSERT INTO feedback (user_id, conversation_id, ticket_id, rating, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (g.user["id"], data.conversation_id, data.ticket_id, data.rating, (data.comment or "").strip() or None, utcnow()))
    except sqlite3.IntegrityError:
        raise ApiError(409, "feedback_exists", "You have already rated this")
    return jsonify({"ok": True}), 201


@bp.get("/conversations")
@require_role("customer")
def conversations():
    return jsonify({"items": convs.list_for_user(g.db, g.user["id"])})


@bp.get("/conversations/<conversation_id>")
@require_role("customer")
def conversation(conversation_id):
    c = convs.get_owned(g.db, g.user, conversation_id)
    fb = one(g.db, "SELECT rating FROM feedback WHERE conversation_id = ? AND user_id = ?", (conversation_id, g.user["id"]))
    return jsonify({"conversation": convs.state(g.db, c), "summary": c["summary"], "messages": convs.messages_since(g.db, conversation_id, 0),
                    "feedback": fb})
