"""Admin API: auth, knowledge base, conversations, tickets, analytics, settings (UC-04..06)."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from ..auth import authenticate, create_token, require_admin
from ..db import get_db
from ..schemas import KBEntryIn, KBEntryPatch, LoginRequest, PreviewRequest, SearchTestRequest, TicketPatch
from ..services import analytics
from ..services import conversations as conv
from ..services import knowledge
from ..services import tickets as ticket_service
from ..services.decision_engine import process_query
from ..services.llm import llm_available
from ..services.settings_service import SettingsError, get_settings, save_settings, validate_settings
from ..services.speech import stt_provider, tts_provider
from ..services.vector_store import knowledge_index

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ------------------------------------------------------------------ auth
@auth_router.post("/login")
def login(body: LoginRequest, conn=Depends(get_db)):
    user = authenticate(conn, body.username.strip(), body.password)
    if user is None:
        raise HTTPException(401, "Invalid username or password")
    return {"token": create_token(user["username"]), "user": user}


@auth_router.get("/me")
def me(user=Depends(require_admin)):
    return {"user": user}


# ------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(conn=Depends(get_db)):
    data = analytics.overview(conn, 7)
    data["recent_calls"] = conv.list_sessions(conn, limit=6)
    data["recent_tickets"] = ticket_service.list_tickets(conn)[:5]
    data["system"] = {
        "llm": "openai" if llm_available() else "local composer",
        "stt": stt_provider() or "browser",
        "tts": tts_provider(get_settings(conn)["voice"]["tts_provider"]) or "browser",
        "vector_index": knowledge_index.status(),
    }
    return data


@router.get("/analytics")
def get_analytics(days: int = 7, conn=Depends(get_db)):
    return analytics.overview(conn, days)


# -------------------------------------------------------- knowledge base
def _kb_error(exc: knowledge.ValidationError):
    return JSONResponse(status_code=422, content={"detail": "Please fix the highlighted fields", "errors": exc.errors})


@router.get("/kb")
def list_kb(search: str = "", category: str = "", status: str = "", quality: str = "", conn=Depends(get_db)):
    return {
        "entries": knowledge.list_entries(conn, search, category, status, quality),
        "categories": knowledge.categories(conn),
        "index": knowledge_index.status(),
    }


@router.post("/kb", status_code=201)
def create_kb(body: KBEntryIn, conn=Depends(get_db)):
    try:
        return knowledge.create_entry(conn, body.model_dump())
    except knowledge.ValidationError as exc:
        return _kb_error(exc)


@router.get("/kb/{entry_id}")
def get_kb(entry_id: int, conn=Depends(get_db)):
    entry = knowledge.get_entry(conn, entry_id)
    if entry is None:
        raise HTTPException(404, "Entry not found")
    return entry


@router.put("/kb/{entry_id}")
def update_kb(entry_id: int, body: KBEntryPatch, conn=Depends(get_db)):
    try:
        entry = knowledge.update_entry(conn, entry_id, body.model_dump())
    except knowledge.ValidationError as exc:
        return _kb_error(exc)
    if entry is None:
        raise HTTPException(404, "Entry not found")
    return entry


@router.delete("/kb/{entry_id}")
def delete_kb(entry_id: int, conn=Depends(get_db)):
    if not knowledge.delete_entry(conn, entry_id):
        raise HTTPException(404, "Entry not found")
    return {"deleted": entry_id}


@router.post("/kb/search-test")
def search_test(body: SearchTestRequest, conn=Depends(get_db)):
    threshold = get_settings(conn)["escalation"]["confidence_threshold"]
    results = knowledge_index.search(body.query, k=5)
    return {
        "query": body.query,
        "results": [
            {"id": e["id"], "question": e["question"], "category": e["category"], "score": s} for e, s in results
        ],
        "threshold": threshold,
    }


@router.post("/kb/reindex")
def reindex(conn=Depends(get_db)):
    return knowledge_index.rebuild(conn)


# ---------------------------------------------------------- conversations
@router.get("/conversations")
def list_conversations(status: str = "", search: str = "", date_from: str = "", date_to: str = "", conn=Depends(get_db)):
    return {"sessions": conv.list_sessions(conn, status, search, date_from, date_to)}


@router.get("/conversations/{session_id}")
def get_conversation(session_id: str, conn=Depends(get_db)):
    session = conv.get_session(conn, session_id)
    if session is None:
        raise HTTPException(404, "Conversation not found")
    return {
        "session": session,
        "messages": conv.get_messages(conn, session_id),
        "ticket": ticket_service.ticket_for_session(conn, session_id),
    }


# ----------------------------------------------------------------- tickets
@router.get("/tickets")
def list_tickets(status: str = "", priority: str = "", search: str = "", conn=Depends(get_db)):
    return {"tickets": ticket_service.list_tickets(conn, status, priority, search),
            "counts": ticket_service.ticket_counts(conn)}


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: int, conn=Depends(get_db)):
    ticket = ticket_service.get_ticket(conn, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")
    return ticket


@router.patch("/tickets/{ticket_id}")
def patch_ticket(ticket_id: int, body: TicketPatch, conn=Depends(get_db)):
    try:
        ticket = ticket_service.update_ticket(conn, ticket_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if ticket is None:
        raise HTTPException(404, "Ticket not found")
    return ticket


# ---------------------------------------------------------------- settings
@router.get("/settings")
def read_settings(conn=Depends(get_db)):
    return get_settings(conn)


@router.put("/settings")
def write_settings(body: dict, conn=Depends(get_db)):
    try:
        return save_settings(conn, body)
    except SettingsError as exc:
        raise HTTPException(422, str(exc))


@router.post("/settings/preview")
def preview(body: PreviewRequest, conn=Depends(get_db)):
    """UC-06 step 3: preview a response with unsaved settings. Nothing is logged."""
    try:
        settings = validate_settings(body.settings)
    except SettingsError as exc:
        raise HTTPException(422, str(exc))
    decision = process_query(conn, None, body.query, settings=settings, persist=False)
    return decision.to_dict()
