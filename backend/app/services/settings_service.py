"""Assistant configuration (UC-06, FR-ADM-05, BR-6)."""
import copy
import json

from ..db import utcnow

TONES = ("professional", "friendly", "empathetic", "concise")
LENGTHS = ("short", "medium", "detailed")
KNOWLEDGE_SOURCES = ("knowledge_base_only", "knowledge_base_and_ai")

DEFAULT_SETTINGS: dict = {
    "assistant_name": "Ava",
    "company_name": "NovaMart",
    "support_domain": "E-commerce customer support",
    "greeting": "Hello! I'm Ava, NovaMart's virtual support assistant. How can I help you today?",
    "tone": "professional",
    "response_length": "medium",
    "knowledge_source": "knowledge_base_and_ai",
    "escalation": {
        "enabled": True,
        "confidence_threshold": 0.16,
        "sentiment_threshold": -0.55,
        "max_failed_attempts": 2,
        "escalate_on_human_request": True,
        "sensitive_keywords": [
            "lawyer", "legal action", "lawsuit", "sue", "court", "fraud", "scam",
            "stolen card", "identity theft", "harass", "discrimination", "data breach",
            "suicide", "self harm", "emergency", "chargeback", "police",
        ],
    },
    "voice": {
        "tts_provider": "auto",       # auto | elevenlabs | openai | browser
        "speaking_rate": 1.0,
        "voice_gender": "female",
    },
}


class SettingsError(ValueError):
    pass


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def validate_settings(settings: dict) -> dict:
    """Validate a complete settings document. Raises SettingsError with a readable message."""
    s = _merge(DEFAULT_SETTINGS, settings)
    for field in ("assistant_name", "company_name", "support_domain", "greeting"):
        value = s.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SettingsError(f"'{field.replace('_', ' ')}' is required")
        if len(value) > 400:
            raise SettingsError(f"'{field.replace('_', ' ')}' is too long (max 400 characters)")
        s[field] = value.strip()
    if s["tone"] not in TONES:
        raise SettingsError(f"Tone must be one of: {', '.join(TONES)}")
    if s["response_length"] not in LENGTHS:
        raise SettingsError(f"Response length must be one of: {', '.join(LENGTHS)}")
    if s["knowledge_source"] not in KNOWLEDGE_SOURCES:
        raise SettingsError("Invalid knowledge source")

    esc = s["escalation"]
    # BR-6: escalation rules must remain enabled for sensitive or unresolved issues.
    if esc.get("enabled") is not True:
        raise SettingsError("Escalation cannot be disabled: sensitive or unresolved issues must reach a human (BR-6)")
    try:
        esc["confidence_threshold"] = float(esc["confidence_threshold"])
        esc["sentiment_threshold"] = float(esc["sentiment_threshold"])
        esc["max_failed_attempts"] = int(esc["max_failed_attempts"])
    except (TypeError, ValueError):
        raise SettingsError("Escalation thresholds must be numeric")
    if not 0.05 <= esc["confidence_threshold"] <= 0.9:
        raise SettingsError("Confidence threshold must be between 0.05 and 0.90")
    if not -1.0 <= esc["sentiment_threshold"] <= 0.0:
        raise SettingsError("Sentiment threshold must be between -1.0 and 0.0")
    if not 1 <= esc["max_failed_attempts"] <= 5:
        raise SettingsError("Max failed attempts must be between 1 and 5")
    kws = esc.get("sensitive_keywords")
    if not isinstance(kws, list) or not all(isinstance(k, str) for k in kws):
        raise SettingsError("Sensitive keywords must be a list of text values")
    esc["sensitive_keywords"] = sorted({k.strip().lower() for k in kws if k.strip()})
    if not esc["sensitive_keywords"]:
        raise SettingsError("At least one sensitive keyword is required (BR-6)")
    esc["escalate_on_human_request"] = bool(esc.get("escalate_on_human_request", True))

    voice = s["voice"]
    if voice.get("tts_provider") not in ("auto", "elevenlabs", "openai", "browser"):
        raise SettingsError("Invalid TTS provider")
    try:
        voice["speaking_rate"] = float(voice["speaking_rate"])
    except (TypeError, ValueError):
        raise SettingsError("Speaking rate must be numeric")
    if not 0.5 <= voice["speaking_rate"] <= 2.0:
        raise SettingsError("Speaking rate must be between 0.5 and 2.0")
    if voice.get("voice_gender") not in ("female", "male"):
        raise SettingsError("Voice gender must be female or male")

    return {k: s[k] for k in DEFAULT_SETTINGS}


def get_settings(conn) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key = 'assistant'").fetchone()
    stored = json.loads(row["value"]) if row else {}
    return _merge(DEFAULT_SETTINGS, stored)


def save_settings(conn, settings: dict) -> dict:
    clean = validate_settings(settings)
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES ('assistant', ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (json.dumps(clean), utcnow()),
    )
    conn.commit()
    return clean
