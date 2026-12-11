"""Tickets, deterministic assignment, controlled status transitions and live handover.

Status model: open -> waiting (queue) -> assigned -> in_progress <-> awaiting_customer -> resolved -> closed
              resolved/closed -> reopened -> (assigned | waiting | in_progress)
An agent "assigned" has not yet accepted; the customer is told an agent has joined only after
acceptance (status in_progress). Claims use conditional UPDATEs so two agents cannot both win.
"""
import json
import uuid

from ..audit import audit
from ..config import config
from ..db import all_rows, one, scalar, transaction, utcnow
from ..errors import ApiError, bad_request, conflict, forbidden, not_found
from ..phone import mask_phone
from .notifications import notify

PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "standard": 3}
OPEN_STATUSES = ("open", "waiting", "assigned", "in_progress", "awaiting_customer", "reopened")
TRANSITIONS = {
    "open": {"waiting", "assigned"},
    "waiting": {"assigned"},
    "assigned": {"in_progress", "waiting"},
    "in_progress": {"awaiting_customer", "resolved", "waiting"},
    "awaiting_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "reopened"},
    "closed": {"reopened"},
    "reopened": {"assigned", "waiting", "in_progress"},
}
STATUS_LABEL = {
    "open": "Open", "waiting": "Waiting for an agent", "assigned": "Assigned to an agent", "in_progress": "In progress",
    "awaiting_customer": "Awaiting your reply", "resolved": "Resolved", "closed": "Closed", "reopened": "Reopened",
}


def department_id(conn, code: str) -> int:
    dep = scalar(conn, "SELECT id FROM departments WHERE code = ?", (code,))
    if dep is None:
        raise bad_request(f"Unknown department {code}")
    return dep


def _history(conn, ticket_id: int, from_s: str | None, to_s: str, actor_id: int | None, note: str | None = None):
    conn.execute("INSERT INTO ticket_status_history (ticket_id, from_status, to_status, actor_user_id, note, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (ticket_id, from_s, to_s, actor_id, note, utcnow()))


def _set_status(conn, ticket: dict, to_status: str, actor: dict | None, note: str | None = None, extra: dict | None = None,
                notify_customer: bool = True):
    if to_status not in TRANSITIONS.get(ticket["status"], set()):
        raise conflict("invalid_transition", f"A ticket cannot move from {STATUS_LABEL[ticket['status']]} to {STATUS_LABEL.get(to_status, to_status)}")
    fields = {"status": to_status, "updated_at": utcnow(), **(extra or {})}
    sets = ", ".join(f"{k} = ?" for k in fields)
    cur = conn.execute(f"UPDATE tickets SET {sets} WHERE id = ? AND status = ?", (*fields.values(), ticket["id"], ticket["status"]))
    if cur.rowcount != 1:
        raise conflict("stale_ticket", "This ticket was changed by someone else. Refresh and try again.")
    _history(conn, ticket["id"], ticket["status"], to_status, actor["id"] if actor else None, note)
    if notify_customer:
        notify(conn, ticket["customer_id"], "ticket", f"Complaint {ticket['reference']}: {STATUS_LABEL[to_status]}",
               note if (note and to_status in ("resolved", "awaiting_customer")) else f"Your complaint status is now {STATUS_LABEL[to_status].lower()}.",
               f"/app/complaints/{ticket['id']}", dedupe_key=f"ticket:{ticket['id']}:{to_status}:{uuid.uuid4().hex[:8]}")


def get(conn, ticket_id: int) -> dict | None:
    return one(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))


def system_message(conn, conversation_id: str | None, text: str):
    if conversation_id:
        conn.execute("INSERT INTO messages (conversation_id, sender, text, created_at) VALUES (?, 'system', ?, ?)",
                     (conversation_id, text, utcnow()))


def _active_load(conn, agent_id: int) -> int:
    return scalar(conn, f"SELECT COUNT(*) FROM tickets WHERE assigned_agent_id = ? AND status IN ('assigned','in_progress','awaiting_customer','reopened')",
                  (agent_id,))


def pick_agent(conn, dept_id: int, exclude: int | None = None) -> dict | None:
    """Deterministic: online agents of the department under the workload cap, least loaded first, then lowest id."""
    agents = all_rows(conn, "SELECT u.id, u.full_name FROM users u JOIN agent_status s ON s.user_id = u.id "
                            "WHERE u.role = 'agent' AND u.status = 'active' AND u.department_id = ? AND s.availability = 'online'",
                      (dept_id,))
    ranked = sorted(((_active_load(conn, a["id"]), a["id"], a) for a in agents if a["id"] != exclude), key=lambda x: (x[0], x[1]))
    for load, _, a in ranked:
        if load < config.AGENT_MAX_ACTIVE_TICKETS:
            return a
    return None


def notify_assigned(conn, ticket: dict, agent: dict) -> None:
    """Tell the customer which agent now owns their complaint (shown as a popup in the customer portal)."""
    dept = scalar(conn, "SELECT d.name FROM departments d JOIN users u ON u.department_id = d.id WHERE u.id = ?", (agent["id"],)) or "customer support"
    ref = ticket["reference"] if not str(ticket["reference"]).startswith("tmp-") else scalar(conn, "SELECT reference FROM tickets WHERE id = ?", (ticket["id"],))
    notify(conn, ticket["customer_id"], "ticket", f"Agent assigned to complaint {ref}",
           f"{agent['full_name']} from {dept} is now handling your complaint. Keep your tracking ID {ref} for reference.",
           f"/app/complaints/{ticket['id']}", dedupe_key=f"ticket:{ticket['id']}:assigned:{agent['id']}:{uuid.uuid4().hex[:8]}")


def try_assign(conn, ticket: dict) -> dict | None:
    agent = pick_agent(conn, ticket["department_id"])
    if not agent:
        return None
    cur = conn.execute("UPDATE tickets SET assigned_agent_id = ?, status = 'assigned', updated_at = ? "
                       "WHERE id = ? AND assigned_agent_id IS NULL AND status IN ('open','waiting','reopened')",
                       (agent["id"], utcnow(), ticket["id"]))
    if cur.rowcount == 1:
        _history(conn, ticket["id"], ticket["status"], "assigned", None, f"Automatically assigned to {agent['full_name']}")
        notify_assigned(conn, ticket, agent)
        return agent
    return None


def process_queue(conn, dept_id: int | None = None) -> int:
    """Assign queued tickets (highest priority, oldest first) to available agents."""
    sql = "SELECT * FROM tickets WHERE status IN ('waiting','reopened') AND assigned_agent_id IS NULL"
    params: list = []
    if dept_id:
        sql += " AND department_id = ?"
        params.append(dept_id)
    queued = all_rows(conn, sql, params)
    queued.sort(key=lambda t: (PRIORITY_ORDER[t["priority"]], t["created_at"]))
    n = 0
    with transaction(conn):
        for t in queued:
            if try_assign(conn, t):
                n += 1
    return n


def ensure_conversation(conn, customer_id: int, channel: str = "text") -> str:
    cid = uuid.uuid4().hex
    now = utcnow()
    conn.execute("INSERT INTO conversations (id, user_id, channel, status, mode, started_at, last_activity_at) VALUES (?, ?, ?, 'active', 'ai', ?, ?)",
                 (cid, customer_id, channel, now, now))
    return cid


def create_or_reuse(conn, *, customer_id: int, conversation_id: str | None, category: str, department: str, priority: str,
                    reason: str, summary: str, incident_key: str, verification: dict | None = None,
                    troubleshooting: list | None = None, handover: bool = False, actor: dict | None = None) -> tuple[dict, bool]:
    """Create a ticket, or reuse the customer's unresolved ticket for the same incident (no duplicates).
    Distinct incidents get distinct incident keys and therefore separate tickets."""
    if priority not in PRIORITY_ORDER:
        raise bad_request("Invalid priority")
    dept_id = department_id(conn, department)
    with transaction(conn):
        existing = one(conn, f"SELECT * FROM tickets WHERE customer_id = ? AND incident_key = ? AND status IN ({','.join('?' * len(OPEN_STATUSES))}) "
                             "ORDER BY id DESC LIMIT 1", (customer_id, incident_key, *OPEN_STATUSES))
        if existing:
            updates = {"updated_at": utcnow()}
            if PRIORITY_ORDER[priority] < PRIORITY_ORDER[existing["priority"]]:
                updates["priority"] = priority
            if handover and not existing["handover"]:
                updates["handover"] = 1
            if verification:
                updates["verification_json"] = json.dumps(verification)
            sets = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE tickets SET {sets} WHERE id = ?", (*updates.values(), existing["id"]))
            _history(conn, existing["id"], existing["status"], existing["status"], None, "Customer reported the same issue again")
            if conversation_id and existing["conversation_id"] != conversation_id and handover:
                # The live handover follows the customer's current conversation.
                conn.execute("UPDATE tickets SET conversation_id = ? WHERE id = ?", (conversation_id, existing["id"]))
            return get(conn, existing["id"]), True

        conv_id = conversation_id or ensure_conversation(conn, customer_id)
        now = utcnow()
        cur = conn.execute(
            "INSERT INTO tickets (reference, customer_id, conversation_id, category, department_id, priority, status, reason, summary, "
            "incident_key, verification_json, troubleshooting_json, handover, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"tmp-{uuid.uuid4().hex}", customer_id, conv_id, category, dept_id, priority, reason[:500], summary[:2000], incident_key,
             json.dumps(verification) if verification else None, json.dumps(troubleshooting) if troubleshooting else None,
             int(handover), now, now),
        )
        tid = cur.lastrowid
        reference = f"JZ-{now[2:4]}{now[5:7]}{now[8:10]}-{tid:04d}"
        conn.execute("UPDATE tickets SET reference = ? WHERE id = ?", (reference, tid))
        _history(conn, tid, None, "open", actor["id"] if actor else None, reason[:300])
        conn.execute("UPDATE tickets SET status = 'waiting' WHERE id = ?", (tid,))
        _history(conn, tid, "open", "waiting", None, "Placed in the department queue")
        if handover and conversation_id:
            conn.execute("UPDATE conversations SET mode = 'handover_pending', escalated = 1 WHERE id = ?", (conversation_id,))
        elif conversation_id:
            conn.execute("UPDATE conversations SET escalated = 1 WHERE id = ?", (conversation_id,))
        ticket = get(conn, tid)
        try_assign(conn, ticket)
        notify(conn, customer_id, "ticket", f"Complaint {reference} created",
               f"We logged your {category.lower()} issue. Track it under Complaints.", f"/app/complaints/{tid}",
               dedupe_key=f"ticket:{tid}:created")
        audit(conn, actor, "ticket.created", "ticket", tid, {"reference": reference, "priority": priority, "department": department})
    return get(conn, tid), False


# --------------------------------------------------------------------------- access control
def can_access(user: dict, ticket: dict) -> bool:
    if user["role"] == "admin":
        return True
    if user["role"] == "customer":
        return ticket["customer_id"] == user["id"]
    if user["role"] == "agent":
        if ticket["assigned_agent_id"] == user["id"]:
            return True
        # Queue visibility: unassigned tickets of the agent's own department only.
        return ticket["assigned_agent_id"] is None and ticket["department_id"] == user["department_id"]
    return False


def load_for(conn, user: dict, ticket_id: int) -> dict:
    t = get(conn, ticket_id)
    if t is None or not can_access(user, t):
        if t is not None:
            from ..audit import security_event

            security_event(conn, "forbidden", user["id"], f"ticket {ticket_id} access as {user['role']}")
        raise not_found("Ticket")
    return t


# --------------------------------------------------------------------------- agent actions
def claim(conn, agent: dict, ticket_id: int) -> dict:
    with transaction(conn):
        t = get(conn, ticket_id)
        if t is None:
            raise not_found("Ticket")
        if agent["role"] == "agent" and t["department_id"] != agent["department_id"]:
            raise forbidden("This ticket belongs to another department")
        if _active_load(conn, agent["id"]) >= config.AGENT_MAX_ACTIVE_TICKETS:
            raise conflict("workload_limit", "You have reached the maximum number of active tickets")
        cur = conn.execute("UPDATE tickets SET assigned_agent_id = ?, status = 'assigned', updated_at = ? "
                           "WHERE id = ? AND assigned_agent_id IS NULL AND status IN ('open','waiting','reopened')",
                           (agent["id"], utcnow(), ticket_id))
        if cur.rowcount != 1:
            raise conflict("already_claimed", "Another agent has already claimed this ticket")
        _history(conn, ticket_id, t["status"], "assigned", agent["id"], f"Claimed by {agent['full_name']}")
        notify_assigned(conn, t, agent)
        audit(conn, agent, "ticket.claimed", "ticket", ticket_id)
    return get(conn, ticket_id)


def accept(conn, agent: dict, ticket_id: int) -> dict:
    with transaction(conn):
        t = get(conn, ticket_id)
        if t is None or t["assigned_agent_id"] != agent["id"]:
            raise forbidden("Only the assigned agent can accept this ticket")
        _set_status(conn, t, "in_progress", agent, f"{agent['full_name']} accepted the ticket", {"accepted_at": utcnow()})
        if t["handover"] and t["conversation_id"]:
            conn.execute("UPDATE conversations SET mode = 'human' WHERE id = ?", (t["conversation_id"],))
            system_message(conn, t["conversation_id"], f"{agent['full_name'].split(' ')[0]} from customer support has joined the chat.")
        audit(conn, agent, "ticket.accepted", "ticket", ticket_id)
    return get(conn, ticket_id)


def handback_to_ai(conn, agent: dict, ticket: dict) -> None:
    if ticket["conversation_id"]:
        conn.execute("UPDATE conversations SET mode = 'ai' WHERE id = ? AND mode != 'ai'", (ticket["conversation_id"],))
        system_message(conn, ticket["conversation_id"], "The agent has handed the conversation back to the AI assistant.")
        audit(conn, agent, "conversation.handback", "ticket", ticket["id"])


def change_status(conn, actor: dict, ticket_id: int, to_status: str, note: str | None = None) -> dict:
    with transaction(conn):
        t = get(conn, ticket_id)
        if t is None:
            raise not_found("Ticket")
        if actor["role"] == "agent" and t["assigned_agent_id"] != actor["id"]:
            raise forbidden("Only the assigned agent can change this ticket")
        extra = {}
        if to_status == "resolved":
            if not note or len(note.strip()) < 5:
                raise bad_request("Resolution notes are required", {"note": "Describe how the issue was resolved"})
            extra = {"resolved_at": utcnow(), "resolution_notes": note.strip()[:2000]}
        if to_status == "waiting":  # release back to the queue
            extra = {"assigned_agent_id": None}
        _set_status(conn, t, to_status, actor, note, extra)
        if to_status == "resolved":
            handback_to_ai(conn, actor, t)
            conn.execute("UPDATE conversations SET resolved_by = 'human' WHERE id = ?", (t["conversation_id"],))
        audit(conn, actor, "ticket.status", "ticket", ticket_id, {"from": t["status"], "to": to_status})
    if to_status == "waiting":
        process_queue(conn, t["department_id"])
    return get(conn, ticket_id)


def reassign(conn, actor: dict, ticket_id: int, new_agent_id: int, note: str | None = None) -> dict:
    with transaction(conn):
        t = get(conn, ticket_id)
        if t is None:
            raise not_found("Ticket")
        if actor["role"] == "agent" and t["assigned_agent_id"] != actor["id"]:
            raise forbidden("Only the assigned agent or an administrator can reassign this ticket")
        if t["status"] not in OPEN_STATUSES:
            raise conflict("invalid_transition", "Closed or resolved tickets cannot be reassigned")
        target = one(conn, "SELECT id, full_name, department_id FROM users WHERE id = ? AND role = 'agent' AND status = 'active'", (new_agent_id,))
        if not target:
            raise bad_request("Choose an active agent", {"agent_id": "Invalid agent"})
        if target["id"] == t["assigned_agent_id"]:
            raise bad_request("The ticket is already assigned to this agent")
        conn.execute("UPDATE tickets SET assigned_agent_id = ?, department_id = ?, status = 'assigned', updated_at = ? WHERE id = ?",
                     (target["id"], target["department_id"], utcnow(), ticket_id))
        _history(conn, ticket_id, t["status"], "assigned", actor["id"], note or f"Reassigned to {target['full_name']}")
        notify_assigned(conn, t, target)
        if t["conversation_id"] and t["handover"]:
            conn.execute("UPDATE conversations SET mode = 'handover_pending' WHERE id = ? AND mode = 'human'", (t["conversation_id"],))
            system_message(conn, t["conversation_id"], "Your chat is being transferred to another agent. Please stay connected.")
        audit(conn, actor, "ticket.reassigned", "ticket", ticket_id, {"to_agent": target["id"]})
    return get(conn, ticket_id)


def add_note(conn, agent: dict, ticket_id: int, body: str) -> dict:
    body = (body or "").strip()
    if not body or len(body) > 2000:
        raise bad_request("Note must be 1-2000 characters", {"body": "Required"})
    conn.execute("INSERT INTO ticket_notes (ticket_id, author_id, body, created_at) VALUES (?, ?, ?, ?)",
                 (ticket_id, agent["id"], body, utcnow()))
    return {"ok": True}


# --------------------------------------------------------------------------- customer actions
def customer_reopen(conn, customer: dict, ticket_id: int, reason: str) -> dict:
    with transaction(conn):
        t = load_for(conn, customer, ticket_id)
        if not reason or len(reason.strip()) < 5:
            raise bad_request("Tell us why you are reopening this complaint", {"reason": "Required"})
        _set_status(conn, t, "reopened", customer, reason.strip()[:500], {"assigned_agent_id": None, "resolved_at": None})
        t2 = get(conn, ticket_id)
        try_assign(conn, t2)
    return get(conn, ticket_id)


def customer_close(conn, customer: dict, ticket_id: int) -> dict:
    with transaction(conn):
        t = load_for(conn, customer, ticket_id)
        _set_status(conn, t, "closed", customer, "Closed by customer", {"closed_at": utcnow()}, notify_customer=False)
    return get(conn, ticket_id)


# --------------------------------------------------------------------------- views
def _agent_name(conn, agent_id):
    if not agent_id:
        return None
    return scalar(conn, "SELECT full_name FROM users WHERE id = ?", (agent_id,))


def view(conn, t: dict, viewer: dict) -> dict:
    out = {k: t[k] for k in ("id", "reference", "category", "priority", "status", "reason", "summary", "created_at", "updated_at",
                             "accepted_at", "resolved_at", "closed_at", "resolution_notes", "handover", "conversation_id")}
    out["status_label"] = STATUS_LABEL[t["status"]]
    out["department"] = one(conn, "SELECT code, name FROM departments WHERE id = ?", (t["department_id"],))
    out["agent_name"] = _agent_name(conn, t["assigned_agent_id"])
    out["assigned_agent_id"] = t["assigned_agent_id"]
    out["history"] = all_rows(conn, "SELECT from_status, to_status, note, created_at FROM ticket_status_history WHERE ticket_id = ? ORDER BY id", (t["id"],))
    if viewer["role"] in ("agent", "admin"):
        cust = one(conn, "SELECT u.id, u.full_name, u.phone, a.city, a.balance_paisa, a.status FROM users u JOIN accounts a ON a.user_id = u.id WHERE u.id = ?",
                   (t["customer_id"],))
        if cust:
            out["customer"] = {"id": cust["id"], "full_name": cust["full_name"], "masked_phone": mask_phone(cust["phone"]),
                               "city": cust["city"], "balance_paisa": cust["balance_paisa"], "account_status": cust["status"]}
        out["verification"] = json.loads(t["verification_json"]) if t["verification_json"] else None
        out["troubleshooting"] = json.loads(t["troubleshooting_json"]) if t["troubleshooting_json"] else None
        out["notes"] = all_rows(conn, "SELECT n.id, n.body, n.created_at, u.full_name AS author FROM ticket_notes n JOIN users u ON u.id = n.author_id "
                                      "WHERE n.ticket_id = ? ORDER BY n.id", (t["id"],))
        out["conversation_mode"] = scalar(conn, "SELECT mode FROM conversations WHERE id = ?", (t["conversation_id"],))
    out["feedback"] = one(conn, "SELECT rating, comment FROM feedback WHERE ticket_id = ?", (t["id"],))
    return out


def list_for_customer(conn, customer_id: int) -> list[dict]:
    rows = all_rows(conn, "SELECT t.id, t.reference, t.category, t.priority, t.status, t.reason, t.created_at, t.updated_at, "
                          "(SELECT full_name FROM users WHERE id = t.assigned_agent_id) AS agent_name, "
                          "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = t.conversation_id AND m.sender = 'agent' "
                          " AND m.id > COALESCE((SELECT last_read_message_id FROM ticket_reads r WHERE r.ticket_id = t.id AND r.user_id = ?), 0)) AS unread "
                          "FROM tickets t WHERE t.customer_id = ? ORDER BY t.id DESC", (customer_id, customer_id))
    for r in rows:
        r["status_label"] = STATUS_LABEL[r["status"]]
    return rows


def list_for_staff(conn, user: dict, scope: str = "mine", status: str = "", priority: str = "", department: str = "",
                   search: str = "") -> list[dict]:
    sql = ("SELECT t.*, d.code AS department_code, d.name AS department_name, u.full_name AS customer_name, "
           "(SELECT full_name FROM users WHERE id = t.assigned_agent_id) AS agent_name, "
           "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = t.conversation_id AND m.sender = 'customer' "
           " AND m.id > COALESCE((SELECT last_read_message_id FROM ticket_reads r WHERE r.ticket_id = t.id AND r.user_id = ?), 0)) AS unread "
           "FROM tickets t JOIN departments d ON d.id = t.department_id JOIN users u ON u.id = t.customer_id WHERE 1=1")
    params: list = [user["id"]]
    if user["role"] == "agent":
        if scope == "queue":
            sql += " AND t.assigned_agent_id IS NULL AND t.department_id = ? AND t.status IN ('open','waiting','reopened')"
            params.append(user["department_id"])
        else:
            sql += " AND t.assigned_agent_id = ?"
            params.append(user["id"])
    if status:
        sql += " AND t.status = ?"
        params.append(status)
    if priority:
        sql += " AND t.priority = ?"
        params.append(priority)
    if department:
        sql += " AND d.code = ?"
        params.append(department)
    if search:
        sql += " AND (t.reference LIKE ? OR t.reason LIKE ? OR u.full_name LIKE ?)"
        like = f"%{search[:60]}%"
        params += [like, like, like]
    sql += (" ORDER BY CASE WHEN t.status IN ('resolved','closed') THEN 1 ELSE 0 END, "
            "CASE t.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, t.created_at LIMIT 300")
    rows = all_rows(conn, sql, params)
    out = []
    for r in rows:
        out.append({k: r[k] for k in ("id", "reference", "category", "priority", "status", "reason", "created_at", "updated_at",
                                      "department_code", "department_name", "customer_name", "agent_name", "assigned_agent_id",
                                      "handover", "unread")} | {"status_label": STATUS_LABEL[r["status"]]})
    return out


def mark_read(conn, user_id: int, ticket: dict):
    last = scalar(conn, "SELECT COALESCE(MAX(id), 0) FROM messages WHERE conversation_id = ?", (ticket["conversation_id"],)) or 0
    conn.execute("INSERT INTO ticket_reads (ticket_id, user_id, last_read_message_id) VALUES (?, ?, ?) "
                 "ON CONFLICT(ticket_id, user_id) DO UPDATE SET last_read_message_id = excluded.last_read_message_id",
                 (ticket["id"], user_id, last))
