"""Registration, login, logout, session info, password change and safe recovery requests."""
import sqlite3

from flask import Blueprint, g, jsonify, request

from ..audit import audit, security_event
from ..config import config
from ..db import in_future, one, parse_iso, transaction, utcnow, utcnow_dt
from ..errors import ApiError, bad_request
from ..phone import mask_phone, normalize_phone
from ..schemas import LoginIn, PasswordChangeIn, RecoveryIn, RegisterIn
from ..security import (SESSION_COOKIE, clear_session_cookie, create_session, hash_password, limiter, password_problems,
                        rate_limit, require_role, revoke_session, revoke_user_sessions, set_session_cookie, verify_password)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
OPENING_BALANCE_PAISA = 50_000  # one-time, fixed sandbox opening balance (Rs 500)
INVALID_LOGIN = "Invalid phone number or password"


def user_view(u: dict) -> dict:
    return {"id": u["id"], "role": u["role"], "full_name": u["full_name"], "masked_phone": mask_phone(u["phone"]),
            "department_id": u.get("department_id")}


def _start_session(conn, user: dict):
    token, csrf = create_session(conn, user["id"])
    resp = jsonify({"user": user_view(user), "csrf_token": csrf})
    set_session_cookie(resp, token)
    return resp


@bp.post("/register")
@rate_limit("register", 10, 600, per="ip")
def register():
    data = RegisterIn.model_validate(request.get_json(silent=True) or {})
    if data.confirm_password is not None and data.confirm_password != data.password:
        raise bad_request("Passwords do not match", {"confirm_password": "Passwords do not match"})
    problem = password_problems(data.password, data.phone, data.full_name)
    if problem:
        raise bad_request(problem, {"password": problem})
    conn = g.db
    now = utcnow()
    try:
        with transaction(conn):
            cur = conn.execute("INSERT INTO users (role, full_name, phone, password_hash, created_at, updated_at) VALUES ('customer', ?, ?, ?, ?, ?)",
                               (data.full_name, data.phone, hash_password(data.password), now, now))
            uid = cur.lastrowid
            conn.execute("INSERT INTO accounts (user_id, msisdn, balance_paisa, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                         (uid, data.phone, OPENING_BALANCE_PAISA, now, now))
            acc_id = one(conn, "SELECT id FROM accounts WHERE user_id = ?", (uid,))["id"]
            conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, created_at) "
                         "VALUES (?, ?, 'recharge', ?, ?, 'Sandbox opening balance', ?)",
                         (f"OPEN-{uid:06d}", acc_id, OPENING_BALANCE_PAISA, OPENING_BALANCE_PAISA, now))
            audit(conn, {"id": uid, "role": "customer"}, "user.registered", "user", uid)
    except sqlite3.IntegrityError:
        raise ApiError(409, "phone_taken", "An account with this phone number already exists", {"phone": "Already registered"})
    user = one(conn, "SELECT * FROM users WHERE id = ?", (uid,))
    resp = _start_session(conn, user)
    resp.status_code = 201
    return resp


@bp.post("/login")
@rate_limit("login", 20, 300, per="ip")
def login():
    data = LoginIn.model_validate(request.get_json(silent=True) or {})
    conn = g.db
    phone = normalize_phone(data.phone)
    user = one(conn, "SELECT * FROM users WHERE phone = ?", (phone,)) if phone else None
    if user and user["locked_until"] and parse_iso(user["locked_until"]) > utcnow_dt():
        verify_password(data.password, None)  # equalise timing
        security_event(conn, "login_locked", user["id"])
        raise ApiError(429, "account_locked", "Too many failed attempts. Please try again later.")
    ok = verify_password(data.password, user["password_hash"] if user else None)
    if not ok or user["status"] != "active":
        if user:
            fails = user["failed_logins"] + 1
            lock = in_future(minutes=config.LOGIN_LOCK_MINUTES) if fails >= config.LOGIN_MAX_ATTEMPTS else None
            conn.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?", (0 if lock else fails, lock, user["id"]))
        security_event(conn, "login_failed", user["id"] if user else None)
        raise ApiError(401, "invalid_credentials", INVALID_LOGIN)
    conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = ? WHERE id = ?", (utcnow(), user["id"]))
    if user["role"] == "agent":
        conn.execute("INSERT OR IGNORE INTO agent_status (user_id, availability, updated_at) VALUES (?, 'offline', ?)", (user["id"], utcnow()))
    return _start_session(conn, user)


@bp.post("/logout")
def logout():
    conn = g.db
    if g.get("user") and g.user["role"] == "agent":
        conn.execute("UPDATE agent_status SET availability = 'offline', updated_at = ? WHERE user_id = ?", (utcnow(), g.user["id"]))
    revoke_session(conn, request.cookies.get(SESSION_COOKIE))
    resp = jsonify({"ok": True})
    clear_session_cookie(resp)
    return resp


@bp.get("/me")
def me():
    if not g.get("user"):
        return jsonify({"user": None})
    return jsonify({"user": user_view(g.user), "csrf_token": g.auth_session["csrf_token"]})


@bp.post("/password")
@require_role()
@rate_limit("password", 5, 600)
def change_password():
    data = PasswordChangeIn.model_validate(request.get_json(silent=True) or {})
    conn = g.db
    user = one(conn, "SELECT * FROM users WHERE id = ?", (g.user["id"],))
    if not verify_password(data.current_password, user["password_hash"]):
        security_event(conn, "login_failed", user["id"], "password change: wrong current password")
        raise bad_request("Current password is incorrect", {"current_password": "Incorrect"})
    problem = password_problems(data.new_password, user["phone"], user["full_name"])
    if problem:
        raise bad_request(problem, {"new_password": problem})
    with transaction(conn):
        conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?", (hash_password(data.new_password), utcnow(), user["id"]))
        revoke_user_sessions(conn, user["id"])
        audit(conn, g.user, "user.password_changed", "user", user["id"])
    resp = _start_session(conn, user)
    return resp


@bp.post("/recovery")
@rate_limit("recovery", 5, 3600, per="ip")
def recovery():
    """Knowing a phone number never grants access. Resets require identity verification by support."""
    RecoveryIn.model_validate(request.get_json(silent=True) or {})
    return jsonify({"message": "If this number is registered, our support team can help after verifying your identity. "
                               "Password resets are never done just because a phone number is known."})


def reset_rate_limits():  # used by tests
    limiter.reset()
