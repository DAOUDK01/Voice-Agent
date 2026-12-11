"""Audit trail, security events and provider-call metrics, recorded at the enforcement point."""
import json
import re

from .db import utcnow

_SENSITIVE_KEYS = {"password", "password_hash", "token", "csrf_token", "api_key", "secret"}
_PHONE = re.compile(r"(?<!\d)(?:\+?92|0)?3\d{2}[\s-]?\d{7}(?!\d)")
_CNIC = re.compile(r"\b\d{5}-?\d{7}-?\d\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PIN = re.compile(r"\b(pin|puk|password|otp)\s*(is|:)?\s*\S+", re.I)


def redact_text(text: str | None) -> str:
    """Remove phone numbers, CNICs, card numbers and credentials from free text."""
    out = text or ""
    out = _CNIC.sub("[cnic]", out)
    out = _CARD.sub("[card]", out)
    out = _PHONE.sub("[phone]", out)
    out = _PIN.sub(lambda m: f"{m.group(1)} [redacted]", out)
    return out


def _clean(details):
    if isinstance(details, dict):
        return {k: ("[redacted]" if k in _SENSITIVE_KEYS else _clean(v)) for k, v in details.items()}
    if isinstance(details, list):
        return [_clean(v) for v in details]
    if isinstance(details, str):
        return redact_text(details)
    return details


def audit(conn, actor: dict | None, action: str, target_type: str | None = None, target_id=None, details: dict | None = None):
    conn.execute(
        "INSERT INTO audit_log (actor_user_id, actor_role, action, target_type, target_id, details_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (actor["id"] if actor else None, actor["role"] if actor else "system", action, target_type,
         None if target_id is None else str(target_id), json.dumps(_clean(details or {}), ensure_ascii=False), utcnow()),
    )


def security_event(conn, type_: str, user_id: int | None = None, detail: str | None = None):
    conn.execute(
        "INSERT INTO security_events (type, user_id, detail, created_at) VALUES (?, ?, ?, ?)",
        (type_, user_id, redact_text(detail)[:300] if detail else None, utcnow()),
    )


def provider_call(conn, component: str, provider: str, ok: bool, latency_ms: int, error_code: str | None = None):
    conn.execute(
        "INSERT INTO provider_calls (component, provider, ok, latency_ms, error_code, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (component, provider, int(ok), int(latency_ms), error_code, utcnow()),
    )
