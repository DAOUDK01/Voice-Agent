from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class StartSessionRequest(BaseModel):
    channel: str = "voice"


class MessageRequest(BaseModel):
    text: str = Field(default="", max_length=2000)
    input_mode: str = "voice"


class FeedbackRequest(BaseModel):
    resolved: bool


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2500)


class KBEntryIn(BaseModel):
    question: str = ""
    answer: str = ""
    category: str = ""
    keywords: str = ""
    status: str = "active"
    quality: str = "good"


class KBEntryPatch(BaseModel):
    question: str | None = None
    answer: str | None = None
    category: str | None = None
    keywords: str | None = None
    status: str | None = None
    quality: str | None = None


class SearchTestRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class TicketPatch(BaseModel):
    status: str | None = None
    priority: str | None = None
    assigned_to: str | None = None
    notes: str | None = None


class PreviewRequest(BaseModel):
    settings: dict
    query: str = Field(min_length=1, max_length=500)
