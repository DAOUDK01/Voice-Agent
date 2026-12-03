"""Customer-facing API: voice sessions, queries, STT and TTS (UC-01, UC-02)."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response

from ..auth import DEFAULT_ADMIN, using_default_credentials
from ..db import get_db
from ..schemas import FeedbackRequest, MessageRequest, StartSessionRequest, TTSRequest
from ..services import conversations as conv
from ..services import speech
from ..services import tickets as ticket_service
from ..services.decision_engine import process_query
from ..services.settings_service import get_settings

router = APIRouter(prefix="/api", tags=["customer"])


@router.get("/public/config")
def public_config(conn=Depends(get_db)):
    s = get_settings(conn)
    return {
        "assistant_name": s["assistant_name"],
        "company_name": s["company_name"],
        "support_domain": s["support_domain"],
        "greeting": s["greeting"],
        "voice": {
            "speaking_rate": s["voice"]["speaking_rate"],
            "voice_gender": s["voice"]["voice_gender"],
            "server_tts": speech.tts_provider(s["voice"]["tts_provider"]) is not None,
            "tts_provider": speech.tts_provider(s["voice"]["tts_provider"]) or "browser",
        },
        "server_stt": speech.stt_provider() is not None,
        "stt_provider": speech.stt_provider() or "browser",
        # Login hint is only exposed while the well-known demo credentials are still active.
        "demo_login": {"username": DEFAULT_ADMIN[0], "password": DEFAULT_ADMIN[1]} if using_default_credentials() else None,
    }


def _active_session(conn, session_id: str) -> dict:
    session = conv.get_session(conn, session_id)
    if session is None:
        raise HTTPException(404, "Session not found")
    if session["ended_at"] is not None:
        raise HTTPException(409, "This support session has ended. Please start a new call.")
    return session


def _session_payload(conn, session_id: str) -> dict:
    return {
        "session": conv.get_session(conn, session_id),
        "messages": conv.get_messages(conn, session_id),
        "ticket": ticket_service.ticket_for_session(conn, session_id),
    }


@router.post("/sessions", status_code=201)
def start_session(body: StartSessionRequest, request: Request, conn=Depends(get_db)):
    session = conv.start_session(conn, body.channel, request.headers.get("user-agent"))
    greeting = get_settings(conn)["greeting"]
    conv.add_message(conn, session["id"], "assistant", greeting, source="smalltalk", intent="greeting",
                     category="Small talk", response_ms=0)
    conn.commit()
    return {"session": session, "greeting": greeting}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, conn=Depends(get_db)):
    if conv.get_session(conn, session_id) is None:
        raise HTTPException(404, "Session not found")
    return _session_payload(conn, session_id)


@router.post("/sessions/{session_id}/message")
def send_message(session_id: str, body: MessageRequest, conn=Depends(get_db)):
    _active_session(conn, session_id)
    decision = process_query(conn, session_id, body.text, input_mode=body.input_mode if body.input_mode in ("voice", "text") else "text")
    return {"transcript": body.text.strip(), **decision.to_dict()}


@router.post("/sessions/{session_id}/voice")
async def send_voice(session_id: str, audio: UploadFile = File(...), conn=Depends(get_db)):
    """Server-side STT (Whisper) -> decision engine. 501 means: use the browser recognizer."""
    _active_session(conn, session_id)
    data = await audio.read()
    try:
        transcript = speech.transcribe(data, audio.filename, audio.content_type)
    except speech.SpeechUnavailable as exc:
        raise HTTPException(501, str(exc))
    except speech.SpeechFailed as exc:
        raise HTTPException(502, str(exc))
    decision = process_query(conn, session_id, transcript, input_mode="voice")
    return {"transcript": transcript, **decision.to_dict()}


@router.post("/sessions/{session_id}/end")
def end_session(session_id: str, conn=Depends(get_db)):
    session = conv.end_session(conn, session_id)
    if session is None:
        raise HTTPException(404, "Session not found")
    return _session_payload(conn, session_id)


@router.post("/sessions/{session_id}/feedback")
def feedback(session_id: str, body: FeedbackRequest, conn=Depends(get_db)):
    session = conv.set_feedback(conn, session_id, body.resolved)
    if session is None:
        raise HTTPException(404, "Session not found")
    return {"session": session}


@router.post("/tts")
def tts(body: TTSRequest, conn=Depends(get_db)):
    """Server-side TTS. 501 means: use the browser's speech synthesis."""
    voice = get_settings(conn)["voice"]
    try:
        audio, mime, provider = speech.synthesize(body.text, voice)
    except speech.SpeechUnavailable as exc:
        raise HTTPException(501, str(exc))
    except speech.SpeechFailed as exc:
        raise HTTPException(502, str(exc))
    return Response(content=audio, media_type=mime, headers={"X-TTS-Provider": provider})
