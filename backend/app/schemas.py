"""Input schemas (pydantic v2). Extra fields are forbidden so role/price/account injection fails."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .phone import normalize_phone


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterIn(Strict):
    full_name: str = Field(min_length=3, max_length=80)
    phone: str = Field(min_length=10, max_length=20)
    password: str = Field(min_length=1, max_length=128)
    confirm_password: str | None = Field(default=None, max_length=128)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v):
        v = re.sub(r"\s+", " ", v)
        if not re.fullmatch(r"[A-Za-z؀-ۿ][A-Za-z؀-ۿ .'\-]{1,78}[A-Za-z؀-ۿ.]", v):
            raise ValueError("Use letters, spaces, dots, apostrophes or hyphens only")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        n = normalize_phone(v)
        if not n:
            raise ValueError("Enter a valid Pakistani mobile number, e.g. 0300 1234567")
        return n


class LoginIn(Strict):
    phone: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeIn(Strict):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class RecoveryIn(Strict):
    phone: str = Field(min_length=1, max_length=20)


class QuoteIn(Strict):
    package_id: int = Field(gt=0)


class ConfirmIn(Strict):
    token: str = Field(min_length=10, max_length=64)


class StartConversationIn(Strict):
    channel: Literal["voice", "text"] = "voice"
    language: Literal["en", "ur", "roman_ur"] = "en"


class TurnIn(Strict):
    text: str = Field(default="", max_length=1000)
    input_mode: Literal["voice", "text"] = "text"
    client_msg_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    turn_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    confirm_token: str | None = Field(default=None, min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class ChatIn(Strict):
    text: str = Field(min_length=1, max_length=2000)
    client_msg_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class TTSIn(Strict):
    text: str = Field(min_length=1, max_length=1200)
    language: Literal["en", "ur", "roman_ur"] = "en"


class FeedbackIn(Strict):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
    conversation_id: str | None = Field(default=None, max_length=64)
    ticket_id: int | None = Field(default=None, gt=0)


class ComplaintIn(Strict):
    category: Literal["billing", "technical", "sim_security", "general"]
    description: str = Field(min_length=10, max_length=1500)


class ReopenIn(Strict):
    reason: str = Field(min_length=5, max_length=500)


class StatusIn(Strict):
    status: Literal["in_progress", "awaiting_customer", "resolved", "waiting"]
    note: str | None = Field(default=None, max_length=2000)


class ReassignIn(Strict):
    agent_id: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class NoteIn(Strict):
    body: str = Field(min_length=1, max_length=2000)


class AvailabilityIn(Strict):
    availability: Literal["online", "busy", "offline"]


class StaffIn(Strict):
    full_name: str = Field(min_length=3, max_length=80)
    phone: str = Field(min_length=10, max_length=20)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["agent", "admin"]
    department: Literal["sim_security", "billing", "technical", "general"] | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        n = normalize_phone(v)
        if not n:
            raise ValueError("Enter a valid Pakistani mobile number")
        return n


class UserPatchIn(Strict):
    status: Literal["active", "disabled"] | None = None
    department: Literal["sim_security", "billing", "technical", "general"] | None = None
    role: Literal["agent", "admin"] | None = None
    city: str | None = Field(default=None, min_length=2, max_length=40)


class TopupIn(Strict):
    amount_paisa: int = Field(gt=0, le=500_000)
    note: str = Field(min_length=5, max_length=300)


class PackageIn(Strict):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Z0-9-]+$")
    name: str = Field(min_length=3, max_length=80)
    period: Literal["daily", "weekly", "monthly", "other"]
    type: Literal["internet", "calls", "sms", "hybrid"]
    price_paisa: int = Field(gt=0, le=10_000_000)
    data_mb: int = Field(ge=0, le=10_000_000)
    onnet_minutes: int = Field(ge=0, le=100_000)
    offnet_minutes: int = Field(ge=0, le=100_000)
    sms: int = Field(ge=0, le=100_000)
    validity_days: int = Field(gt=0, le=365)
    eligibility: str = Field(default="prepaid", max_length=40)
    compatibility_group: str | None = Field(default=None, max_length=40)
    description: str = Field(default="", max_length=500)
    ussd_code: str | None = Field(default=None, max_length=20, pattern=r"^[*#0-9]+$")
    is_available: bool = True
    is_sandbox: bool = False
    source_url: str | None = Field(default=None, max_length=300, pattern=r"^https?://\S+$")
    effective_date: str | None = Field(default=None, max_length=10)


class PackagePatchIn(Strict):
    name: str | None = Field(default=None, min_length=3, max_length=80)
    price_paisa: int | None = Field(default=None, gt=0, le=10_000_000)
    data_mb: int | None = Field(default=None, ge=0)
    onnet_minutes: int | None = Field(default=None, ge=0)
    offnet_minutes: int | None = Field(default=None, ge=0)
    sms: int | None = Field(default=None, ge=0)
    validity_days: int | None = Field(default=None, gt=0, le=365)
    eligibility: str | None = Field(default=None, max_length=40)
    compatibility_group: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=500)
    is_available: bool | None = None
    source_url: str | None = Field(default=None, max_length=300, pattern=r"^https?://\S+$")
    effective_date: str | None = Field(default=None, max_length=10)
    last_verified: str | None = Field(default=None, max_length=25)


class KBIn(Strict):
    title: str | None = None
    content: str | None = None
    category: str | None = None
    language: str | None = None
    source_url: str | None = None
    source_ref: str | None = None
    effective_date: str | None = None
    last_verified_at: str | None = None
    verification: str | None = None


class KBStatusIn(Strict):
    status: Literal["draft", "pending_review", "published", "archived"]


class GapIn(Strict):
    status: Literal["open", "resolved", "dismissed"]
    document_id: int | None = None


class OutageIn(Strict):
    city: str = Field(min_length=2, max_length=40)
    service: Literal["data", "voice", "sms", "all"]
    severity: Literal["minor", "major"]
    description: str = Field(min_length=5, max_length=300)


class OutagePatchIn(Strict):
    status: Literal["active", "resolved"]


class NotificationReadIn(Strict):
    ids: list[int] | None = None
