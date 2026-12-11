"""Authentication, sessions, CSRF, rate limiting and role-based authorization.

- Passwords: Argon2id (argon2-cffi defaults).
- Sessions: random 256-bit token in an HttpOnly, SameSite=Lax cookie (Secure in production);
  only its SHA-256 hash is stored server-side, with absolute and idle expiry.
- CSRF: per-session token returned to the SPA and required in the X-CSRF-Token header on every
  state-changing request (double submit bound to the server session).
- Rate limits: in-process sliding windows (single-process deployment) plus persisted
  login-failure lockout.
"""
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import g, request

from .audit import security_event
from .config import config
from .db import in_future, one, parse_iso, utcnow, utcnow_dt
from .errors import ApiError

SESSION_COOKIE = "jvs_session"
# Argon2id with the OWASP-recommended minimum profile (m=19 MiB, t=2, p=1).
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY_HASH = _hasher.hash("timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problems(password: str, phone_digits: str = "", name: str = "") -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters"
    if len(password) > 128:
        return "Password must be at most 128 characters"
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Use at least one letter and one number"
    low = password.lower()
    if low in {"password1", "12345678a", "qwerty123", "jazz1234", "pakistan1", "password123"}:
        return "This password is too common"
    if phone_digits and phone_digits[-7:] in password:
        return "Do not use your phone number in the password"
    first = (name or "").split(" ")[0].lower()
    if len(first) >= 4 and first in low:
        return "Do not use your name in the password"
    return None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --------------------------------------------------------------------------- sessions
def create_session(conn, user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = utcnow()
    conn.execute(
        "INSERT INTO auth_sessions (token_hash, user_id, csrf_token, created_at, expires_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
        (_token_hash(token), user_id, csrf, now, in_future(hours=config.SESSION_HOURS), now),
    )
    return token, csrf


def revoke_session(conn, token: str | None):
    if token:
        conn.execute("UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
                     (utcnow(), _token_hash(token)))


def revoke_user_sessions(conn, user_id: int):
    conn.execute("UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (utcnow(), user_id))


def set_session_cookie(response, token: str):
    response.set_cookie(SESSION_COOKIE, token, max_age=config.SESSION_HOURS * 3600, httponly=True,
                        secure=config.COOKIE_SECURE, samesite="Lax", path="/")


def clear_session_cookie(response):
    response.delete_cookie(SESSION_COOKIE, path="/", samesite="Lax", secure=config.COOKIE_SECURE, httponly=True)


def load_current_user(conn):
    """Resolve the session cookie to a user. Sets g.user / g.auth_session (or None)."""
    g.user = None
    g.auth_session = None
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return
    sess = one(conn, "SELECT * FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),))
    if not sess or sess["revoked_at"]:
        return
    now = utcnow_dt()
    if parse_iso(sess["expires_at"]) <= now:
        return
    idle = (now - parse_iso(sess["last_seen_at"])).total_seconds()
    if idle > config.SESSION_IDLE_MINUTES * 60:
        conn.execute("UPDATE auth_sessions SET revoked_at = ? WHERE id = ?", (utcnow(), sess["id"]))
        return
    user = one(conn, "SELECT id, role, full_name, phone, status, department_id FROM users WHERE id = ?", (sess["user_id"],))
    if not user or user["status"] != "active":
        return
    if idle > 60:  # avoid a write on every request
        conn.execute("UPDATE auth_sessions SET last_seen_at = ? WHERE id = ?", (utcnow(), sess["id"]))
    g.user = user
    g.auth_session = sess


def check_csrf(conn):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if g.get("auth_session") is None:
        return  # unauthenticated endpoints (login/register) are protected by SameSite + no ambient session
    header = request.headers.get("X-CSRF-Token", "")
    if not hmac.compare_digest(header, g.auth_session["csrf_token"]):
        security_event(conn, "csrf_failed", g.user["id"] if g.user else None, request.path)
        raise ApiError(403, "csrf_failed", "Your session security token is missing or invalid. Please refresh the page.")


# --------------------------------------------------------------------------- authorization
def require_role(*roles: str):
    """Decorator: authenticated user with one of the given roles. Enforced on every endpoint."""

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = g.get("user")
            if user is None:
                raise ApiError(401, "unauthenticated", "Please sign in to continue")
            if roles and user["role"] not in roles:
                security_event(g.db, "forbidden", user["id"], f"{request.method} {request.path} as {user['role']}")
                raise ApiError(403, "forbidden", "You do not have permission to access this resource")
            return fn(*args, **kwargs)

        return wrapper

    return deco


# --------------------------------------------------------------------------- rate limiting
class RateLimiter:
    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_s: int) -> bool:
        """Record a hit; return False if the key exceeded `limit` hits within `window_s`."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self):
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def rate_limit(name: str, limit: int, window_s: int, per: str = "user"):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            ident = (g.user["id"] if per == "user" and g.get("user") else request.remote_addr) or "anon"
            if not limiter.hit(f"{name}:{ident}", limit, window_s):
                security_event(g.db, "rate_limited", g.user["id"] if g.get("user") else None, name)
                raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment and try again.")
            return fn(*args, **kwargs)

        return wrapper

    return deco
