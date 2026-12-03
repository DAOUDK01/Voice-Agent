"""Admin authentication (FR-ADM-01, BR-4): PBKDF2 password hashing + JWT bearer tokens."""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import config
from .db import get_db, utcnow

_ITERATIONS = 200_000
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"pbkdf2${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def create_token(username: str) -> str:
    payload = {
        "sub": username,
        "role": "admin",
        "exp": datetime.now(timezone.utc) + timedelta(hours=config.JWT_EXPIRE_HOURS),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


DEFAULT_ADMIN = ("admin", "admin123")


def ensure_default_admin(conn) -> None:
    """Create or sync the admin account from ADMIN_USERNAME / ADMIN_PASSWORD (backend/.env is the source of truth)."""
    row = conn.execute("SELECT password_hash FROM admins WHERE username = ?", (config.ADMIN_USERNAME,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO admins (username, password_hash, display_name, created_at) VALUES (?, ?, ?, ?)",
            (config.ADMIN_USERNAME, hash_password(config.ADMIN_PASSWORD), "Administrator", utcnow()),
        )
    elif not verify_password(config.ADMIN_PASSWORD, row["password_hash"]):
        conn.execute("UPDATE admins SET password_hash = ? WHERE username = ?",
                     (hash_password(config.ADMIN_PASSWORD), config.ADMIN_USERNAME))
    conn.commit()


def using_default_credentials() -> bool:
    return (config.ADMIN_USERNAME, config.ADMIN_PASSWORD) == DEFAULT_ADMIN


def authenticate(conn, username: str, password: str) -> dict | None:
    row = conn.execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
    if row and verify_password(password, row["password_hash"]):
        return {"username": row["username"], "display_name": row["display_name"]}
    return None


def require_admin(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), conn=Depends(get_db)
) -> dict:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    try:
        payload = jwt.decode(creds.credentials, config.JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid authentication token")
    row = conn.execute("SELECT username, display_name FROM admins WHERE username = ?", (payload.get("sub"),)).fetchone()
    if row is None or payload.get("role") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return dict(row)
