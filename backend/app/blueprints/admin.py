"""Administrator API: users/agents, packages, knowledge, gaps, outages, tickets, analytics,
decision inspector, security/system health and audit. All endpoints require the admin role."""
import json
import sqlite3
from pathlib import Path

from flask import Blueprint, g, jsonify, request

from ..audit import audit
from ..config import config
from ..db import all_rows, one, scalar, transaction, utcnow
from ..errors import ApiError, bad_request, not_found
from ..phone import mask_phone
from ..schemas import (GapIn, KBIn, KBStatusIn, OutageIn, OutagePatchIn, PackageIn, PackagePatchIn, ReassignIn, StaffIn, StatusIn,
                       TopupIn, UserPatchIn)
from ..security import hash_password, password_problems, require_role, revoke_user_sessions
from ..services import accounts as acc_service
from ..services import analytics, knowledge
from ..services import packages as pkg_service
from ..services import tickets as ticket_service
from ..services.notifications import notify
from ..services.vector_store import knowledge_index

bp = Blueprint("admin", __name__, url_prefix="/api/admin")
EVAL_RESULTS = Path(__file__).resolve().parents[2] / "evaluation" / "results" / "latest.json"


@bp.before_request
def _only_admin():
    user = g.get("user")
    if user is None:
        raise ApiError(401, "unauthenticated", "Please sign in to continue")
    if user["role"] != "admin":
        from ..audit import security_event

        security_event(g.db, "forbidden", user["id"], f"{request.method} {request.path} as {user['role']}")
        raise ApiError(403, "forbidden", "Administrator access required")


# --------------------------------------------------------------------------- users
@bp.get("/customers")
def customers():
    q = request.args.get("q", "")[:60]
    rows = all_rows(g.db, "SELECT u.id, u.full_name, u.phone, u.status, u.created_at, u.last_login_at, a.id AS account_id, a.balance_paisa, a.city, "
                          "(SELECT COUNT(*) FROM subscriptions s WHERE s.account_id = a.id AND s.status = 'active') AS active_packages, "
                          "(SELECT COUNT(*) FROM tickets t WHERE t.customer_id = u.id AND t.status NOT IN ('resolved','closed')) AS open_tickets "
                          "FROM users u LEFT JOIN accounts a ON a.user_id = u.id WHERE u.role = 'customer' AND (u.full_name LIKE ? OR u.phone LIKE ?) "
                          "ORDER BY u.id DESC LIMIT 300", (f"%{q}%", f"%{q}%"))
    for r in rows:
        r["masked_phone"] = mask_phone(r.pop("phone"))
    return jsonify({"items": rows})


@bp.get("/staff")
def staff():
    rows = all_rows(g.db, "SELECT u.id, u.role, u.full_name, u.phone, u.status, u.last_login_at, d.code AS department, COALESCE(s.availability,'offline') AS availability "
                          "FROM users u LEFT JOIN departments d ON d.id = u.department_id LEFT JOIN agent_status s ON s.user_id = u.id "
                          "WHERE u.role IN ('agent','admin') ORDER BY u.role, u.full_name")
    for r in rows:
        r["masked_phone"] = mask_phone(r.pop("phone"))
    return jsonify({"items": rows, "departments": all_rows(g.db, "SELECT code, name FROM departments ORDER BY id")})


@bp.post("/staff")
def create_staff():
    data = StaffIn.model_validate(request.get_json(silent=True) or {})
    if data.role == "agent" and not data.department:
        raise bad_request("Agents need a department", {"department": "Required"})
    problem = password_problems(data.password, data.phone, data.full_name)
    if problem:
        raise bad_request(problem, {"password": problem})
    dept = scalar(g.db, "SELECT id FROM departments WHERE code = ?", (data.department,)) if data.department else None
    now = utcnow()
    try:
        with transaction(g.db):
            cur = g.db.execute("INSERT INTO users (role, full_name, phone, password_hash, department_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (data.role, data.full_name, data.phone, hash_password(data.password), dept, now, now))
            if data.role == "agent":
                g.db.execute("INSERT INTO agent_status (user_id, availability, updated_at) VALUES (?, 'offline', ?)", (cur.lastrowid, now))
            audit(g.db, g.user, "staff.created", "user", cur.lastrowid, {"role": data.role, "department": data.department})
    except sqlite3.IntegrityError:
        raise ApiError(409, "phone_taken", "This phone number is already registered", {"phone": "Already registered"})
    return jsonify({"id": cur.lastrowid}), 201


@bp.patch("/users/<int:user_id>")
def patch_user(user_id):
    data = UserPatchIn.model_validate(request.get_json(silent=True) or {})
    u = one(g.db, "SELECT * FROM users WHERE id = ?", (user_id,))
    if not u:
        raise not_found("User")
    if user_id == g.user["id"] and (data.status == "disabled" or (data.role and data.role != "admin")):
        raise bad_request("You cannot disable or demote your own account")
    if data.role and u["role"] == "customer":
        raise bad_request("Customer accounts cannot be promoted. Create a separate staff account.")
    changes = {}
    with transaction(g.db):
        if data.status:
            changes["status"] = data.status
        if data.role:
            changes["role"] = data.role
        if data.department:
            changes["department_id"] = scalar(g.db, "SELECT id FROM departments WHERE code = ?", (data.department,))
        if changes:
            changes["updated_at"] = utcnow()
            g.db.execute(f"UPDATE users SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", (*changes.values(), user_id))
        if data.city and u["role"] == "customer":
            g.db.execute("UPDATE accounts SET city = ?, updated_at = ? WHERE user_id = ?", (data.city, utcnow(), user_id))
            changes["city"] = data.city
        if data.status == "disabled" or data.role:
            revoke_user_sessions(g.db, user_id)
        if data.role == "admin" or (data.role and u["role"] == "admin"):
            audit(g.db, g.user, "security.role_changed", "user", user_id, {"from": u["role"], "to": data.role})
        audit(g.db, g.user, "user.updated", "user", user_id, {k: v for k, v in changes.items() if k != "updated_at"})
    return jsonify({"ok": True})


@bp.post("/accounts/<int:account_id>/topup")
def topup(account_id):
    data = TopupIn.model_validate(request.get_json(silent=True) or {})
    return jsonify(acc_service.sandbox_topup(g.db, g.user, account_id, data.amount_paisa, data.note))


# --------------------------------------------------------------------------- packages
@bp.get("/packages")
def packages():
    items = pkg_service.search(g.db, q=request.args.get("q", ""), period=request.args.get("period", ""), type_=request.args.get("type", ""),
                               sort=request.args.get("sort", "name"), include_unavailable=True)
    for p in items:
        p["active_subscriptions"] = scalar(g.db, "SELECT COUNT(*) FROM subscriptions WHERE package_id = ? AND status = 'active'", (p["id"],))
    return jsonify({"items": items})


@bp.post("/packages")
def create_package():
    data = PackageIn.model_validate(request.get_json(silent=True) or {})
    now = utcnow()
    d = data.model_dump()
    try:
        with transaction(g.db):
            cur = g.db.execute(
                "INSERT INTO packages (code, name, period, type, price_paisa, data_mb, onnet_minutes, offnet_minutes, sms, validity_days, eligibility, "
                "compatibility_group, description, ussd_code, is_available, is_sandbox, source_url, effective_date, version, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (d["code"], d["name"], d["period"], d["type"], d["price_paisa"], d["data_mb"], d["onnet_minutes"], d["offnet_minutes"], d["sms"],
                 d["validity_days"], d["eligibility"], d["compatibility_group"], d["description"], d["ussd_code"], int(d["is_available"]),
                 int(d["is_sandbox"]), d["source_url"], d["effective_date"], now, now))
            audit(g.db, g.user, "package.created", "package", cur.lastrowid, {"code": d["code"], "price_paisa": d["price_paisa"]})
    except sqlite3.IntegrityError:
        raise ApiError(409, "code_taken", "A package with this code already exists", {"code": "Already exists"})
    return jsonify(pkg_service.present(pkg_service.get(g.db, cur.lastrowid))), 201


@bp.patch("/packages/<int:package_id>")
def patch_package(package_id):
    data = PackagePatchIn.model_validate(request.get_json(silent=True) or {})
    p = pkg_service.get(g.db, package_id)
    if not p:
        raise not_found("Package")
    changes = {k: (int(v) if isinstance(v, bool) else v) for k, v in data.model_dump(exclude_unset=True).items()}
    if not changes:
        return jsonify(pkg_service.present(p))
    terms = {"price_paisa", "data_mb", "onnet_minutes", "offnet_minutes", "sms", "validity_days", "eligibility", "compatibility_group"}
    bump = any(k in terms and changes[k] != p[k] for k in changes)
    with transaction(g.db):
        changes["updated_at"] = utcnow()
        sql = f"UPDATE packages SET {', '.join(f'{k} = ?' for k in changes)}" + (", version = version + 1" if bump else "") + " WHERE id = ?"
        g.db.execute(sql, (*changes.values(), package_id))
        if bump:  # outstanding quotes at the old terms can no longer be confirmed
            g.db.execute("UPDATE activation_quotes SET status = 'cancelled', failure_code = 'terms_changed' WHERE package_id = ? AND status = 'pending'", (package_id,))
        audit(g.db, g.user, "package.updated", "package", package_id,
              {"before": {k: p[k] for k in changes if k in p and k != "updated_at"}, "after": {k: v for k, v in changes.items() if k != "updated_at"}})
    return jsonify(pkg_service.present(pkg_service.get(g.db, package_id)))


# --------------------------------------------------------------------------- knowledge
@bp.get("/kb")
def kb_list():
    a = request.args
    return jsonify({"items": knowledge.list_docs(g.db, a.get("q", ""), a.get("category", ""), a.get("status", ""), a.get("language", "")),
                    "categories": knowledge.CATEGORIES, "index": knowledge_index.status()})


@bp.post("/kb")
def kb_create():
    data = KBIn.model_validate(request.get_json(silent=True) or {})
    return jsonify(knowledge.create(g.db, g.user, data.model_dump(), status="pending_review")), 201


@bp.get("/kb/<int:doc_id>")
def kb_get(doc_id):
    return jsonify(knowledge.get(g.db, doc_id))


@bp.patch("/kb/<int:doc_id>")
def kb_update(doc_id):
    data = KBIn.model_validate(request.get_json(silent=True) or {})
    return jsonify(knowledge.update(g.db, g.user, doc_id, data.model_dump(exclude_none=True)))


@bp.post("/kb/<int:doc_id>/status")
def kb_status(doc_id):
    data = KBStatusIn.model_validate(request.get_json(silent=True) or {})
    return jsonify(knowledge.set_status(g.db, g.user, doc_id, data.status))


@bp.delete("/kb/<int:doc_id>")
def kb_delete(doc_id):
    knowledge.delete(g.db, g.user, doc_id)
    return jsonify({"ok": True})


@bp.get("/kb/<int:doc_id>/versions")
def kb_versions(doc_id):
    return jsonify({"items": knowledge.versions(g.db, doc_id)})


@bp.post("/kb/<int:doc_id>/restore/<int:version>")
def kb_restore(doc_id, version):
    return jsonify(knowledge.restore(g.db, g.user, doc_id, version))


@bp.post("/kb/upload")
def kb_upload():
    f = request.files.get("file")
    if f is None:
        raise bad_request("Choose a file to upload", {"file": "Required"})
    text = knowledge.extract_upload(f.filename, f.read(config.MAX_UPLOAD_BYTES + 1), config.MAX_UPLOAD_BYTES)
    title = (request.form.get("title") or Path(f.filename).stem.replace("_", " ").replace("-", " ")).strip()[:300]
    doc = knowledge.create(g.db, g.user, {"title": title, "content": text, "category": request.form.get("category") or "general",
                                          "language": request.form.get("language") or "en", "source_ref": f"Uploaded file: {f.filename}"[:300],
                                          "verification": "unverified"}, status="pending_review")
    return jsonify(doc), 201


@bp.post("/kb/search-test")
def kb_search_test():
    body = request.get_json(silent=True) or {}
    q = (body.get("query") or "").strip()[:300]
    if not q:
        raise bad_request("Enter a query", {"query": "Required"})
    from ..services.nlp import detect_language

    return jsonify({"items": knowledge_index.search(q, k=5, language=detect_language(q)), "threshold": config.RETRIEVAL_MIN_SCORE})


@bp.post("/kb/reindex")
def kb_reindex():
    knowledge_index.rebuild(g.db)
    audit(g.db, g.user, "kb.reindexed", "vector_index", None)
    return jsonify(knowledge_index.status())


@bp.get("/gaps")
def gaps():
    return jsonify({"items": knowledge.list_gaps(g.db, request.args.get("status", "open"))})


@bp.patch("/gaps/<int:gap_id>")
def gap_update(gap_id):
    data = GapIn.model_validate(request.get_json(silent=True) or {})
    return jsonify(knowledge.update_gap(g.db, g.user, gap_id, data.status, data.document_id))


# --------------------------------------------------------------------------- outages (simulated)
@bp.get("/outages")
def outages():
    return jsonify({"items": all_rows(g.db, "SELECT * FROM outages ORDER BY status, id DESC LIMIT 200")})


@bp.post("/outages")
def create_outage():
    data = OutageIn.model_validate(request.get_json(silent=True) or {})
    now = utcnow()
    with transaction(g.db):
        cur = g.db.execute("INSERT INTO outages (city, service, severity, status, description, is_simulated, starts_at, created_by, created_at) "
                           "VALUES (?, ?, ?, 'active', ?, 1, ?, ?, ?)", (data.city.strip().title(), data.service, data.severity, data.description, now, g.user["id"], now))
        for r in all_rows(g.db, "SELECT user_id FROM accounts WHERE lower(city) = lower(?)", (data.city.strip(),)):
            notify(g.db, r["user_id"], "outage", f"Service notice for {data.city.strip().title()} (sandbox)", data.description, "/app",
                   dedupe_key=f"outage:{cur.lastrowid}:{r['user_id']}")
        audit(g.db, g.user, "outage.created", "outage", cur.lastrowid, data.model_dump())
    return jsonify(one(g.db, "SELECT * FROM outages WHERE id = ?", (cur.lastrowid,))), 201


@bp.patch("/outages/<int:outage_id>")
def patch_outage(outage_id):
    data = OutagePatchIn.model_validate(request.get_json(silent=True) or {})
    if not one(g.db, "SELECT id FROM outages WHERE id = ?", (outage_id,)):
        raise not_found("Outage")
    g.db.execute("UPDATE outages SET status = ?, ends_at = ? WHERE id = ?", (data.status, utcnow() if data.status == "resolved" else None, outage_id))
    audit(g.db, g.user, "outage." + data.status, "outage", outage_id)
    return jsonify(one(g.db, "SELECT * FROM outages WHERE id = ?", (outage_id,)))


# --------------------------------------------------------------------------- tickets
@bp.get("/tickets")
def tickets():
    a = request.args
    return jsonify({"items": ticket_service.list_for_staff(g.db, g.user, status=a.get("status", ""), priority=a.get("priority", ""),
                                                          department=a.get("department", ""), search=a.get("q", ""))})


@bp.get("/tickets/<int:ticket_id>")
def ticket(ticket_id):
    t = ticket_service.get(g.db, ticket_id)
    if not t:
        raise not_found("Ticket")
    from ..services import conversations as convs

    out = ticket_service.view(g.db, t, g.user)
    out["messages"] = convs.messages_since(g.db, t["conversation_id"], 0) if t["conversation_id"] else []
    return jsonify(out)


@bp.post("/tickets/<int:ticket_id>/reassign")
def ticket_reassign(ticket_id):
    data = ReassignIn.model_validate(request.get_json(silent=True) or {})
    t = ticket_service.reassign(g.db, g.user, ticket_id, data.agent_id, data.note)
    return jsonify(ticket_service.view(g.db, t, g.user))


# --------------------------------------------------------------------------- analytics, inspector, health, audit
@bp.get("/analytics")
def analytics_view():
    a = request.args
    return jsonify(analytics.compute(g.db, a.get("from"), a.get("to"), a.get("language", ""), a.get("department", ""),
                                     a.get("category", ""), a.get("status", "")))


def _event_view(e: dict) -> dict:
    out = dict(e)
    for k in ("retrieval_json", "verification_json", "steps_json", "latency_json"):
        out[k.replace("_json", "")] = json.loads(e[k]) if e.get(k) else None
        out.pop(k, None)
    out["customer"] = scalar(g.db, "SELECT full_name FROM users WHERE id = ?", (e["user_id"],))
    out["ticket_reference"] = scalar(g.db, "SELECT reference FROM tickets WHERE id = ?", (e["ticket_id"],)) if e.get("ticket_id") else None
    out.pop("user_id", None)
    return out


@bp.get("/inspector/events")
def inspector_events():
    a = request.args
    sql = "SELECT * FROM decision_events WHERE 1=1"
    params: list = []
    if a.get("after_id"):
        sql += " AND id > ?"
        params.append(int(a["after_id"]))
    if a.get("conversation_id"):
        sql += " AND conversation_id = ?"
        params.append(a["conversation_id"])
    for key in ("final_action", "language", "intent"):
        if a.get(key):
            sql += f" AND {key} = ?"
            params.append(a[key])
    # include rows still processing / updated after the cursor so the inspector sees status changes
    if a.get("updated_since"):
        sql = sql.replace("AND id > ?", "AND (id > ? OR updated_at >= ?)")
        params.insert(1, a["updated_since"])
    sql += " ORDER BY id DESC LIMIT 100"
    return jsonify({"items": [_event_view(e) for e in all_rows(g.db, sql, params)]})


@bp.get("/inspector/events/<int:event_id>")
def inspector_event(event_id):
    e = one(g.db, "SELECT * FROM decision_events WHERE id = ?", (event_id,))
    if not e:
        raise not_found("Decision event")
    audit(g.db, g.user, "inspector.viewed", "decision_event", event_id)
    return jsonify(_event_view(e))


@bp.get("/health")
def health():
    return jsonify(analytics.health(g.db))


@bp.get("/audit")
def audit_log():
    a = request.args
    sql = ("SELECT a.id, a.action, a.actor_role, a.target_type, a.target_id, a.details_json, a.created_at, u.full_name AS actor "
           "FROM audit_log a LEFT JOIN users u ON u.id = a.actor_user_id WHERE 1=1")
    params: list = []
    if a.get("action"):
        sql += " AND a.action LIKE ?"
        params.append(f"%{a['action'][:40]}%")
    rows = all_rows(g.db, sql + " ORDER BY a.id DESC LIMIT 200", params)
    for r in rows:
        r["details"] = json.loads(r.pop("details_json") or "{}")
    return jsonify({"items": rows})


@bp.get("/evaluation")
def evaluation():
    if not EVAL_RESULTS.exists():
        return jsonify({"available": False})
    return jsonify({"available": True, **json.loads(EVAL_RESULTS.read_text(encoding="utf-8"))})
