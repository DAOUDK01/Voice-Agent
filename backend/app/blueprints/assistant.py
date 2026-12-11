"""Voice/text support call API: conversations, turns (text or audio), polling, TTS and capabilities."""
import uuid

from flask import Blueprint, Response, g, jsonify, request

from ..config import config
from ..errors import ApiError, bad_request
from ..schemas import StartConversationIn, TTSIn, TurnIn
from ..security import rate_limit, require_role
from ..services import conversations as convs
from ..services import llm, speech
from ..services.decision_engine import process_turn
from ..services.speech import FEMALE_VOICES

bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


@bp.get("/capabilities")
@require_role("customer")
def capabilities():
    return jsonify({
        "stt": "server" if speech.stt_provider() else "browser",
        "stt_provider": speech.stt_provider() or "browser-speech-recognition",
        "tts": "server" if speech.tts_provider() else "browser",
        "tts_voices": {"en": speech.voice_for("en"), "ur": speech.voice_for("ur")},
        "llm": llm.provider() or "none",
        "female_voice_allowlist": sorted(FEMALE_VOICES),
        "max_audio_bytes": config.MAX_AUDIO_BYTES,
    })


@bp.post("/conversations")
@require_role("customer")
@rate_limit("start_conversation", 20, 600)
def start():
    data = StartConversationIn.model_validate(request.get_json(silent=True) or {})
    out = convs.start(g.db, g.user, data.channel, data.language)
    c = out["conversation"]
    return jsonify({"conversation": convs.state(g.db, c), "messages": convs.messages_since(g.db, c["id"], 0),
                    "welcome": out["welcome"]}), 201


@bp.get("/conversations/<conversation_id>")
@require_role("customer")
def poll(conversation_id):
    c = convs.get_owned(g.db, g.user, conversation_id)
    try:
        after = int(request.args.get("after", 0))
    except ValueError:
        raise bad_request("after must be a number")
    return jsonify({"conversation": convs.state(g.db, c), "messages": convs.messages_since(g.db, conversation_id, after)})


@bp.post("/conversations/<conversation_id>/turns")
@require_role("customer")
@rate_limit("turn", 40, 60)
def turn(conversation_id):
    data = TurnIn.model_validate(request.get_json(silent=True) or {})
    c = convs.get_owned(g.db, g.user, conversation_id)
    out = process_turn(g.db, g.user, c, data.text, input_mode=data.input_mode, turn_id=data.turn_id or uuid.uuid4().hex,
                       client_msg_id=data.client_msg_id, auth_session_id=g.auth_session["id"], confirm_token=data.confirm_token)
    return jsonify(out)


@bp.post("/conversations/<conversation_id>/voice")
@require_role("customer")
@rate_limit("voice_turn", 30, 60)
def voice_turn(conversation_id):
    c = convs.get_owned(g.db, g.user, conversation_id)
    convs.ensure_active(c)
    client_msg_id = request.form.get("client_msg_id", "")
    if not (8 <= len(client_msg_id) <= 64) or not client_msg_id.replace("-", "").replace("_", "").isalnum():
        raise bad_request("client_msg_id is required")
    audio = request.files.get("audio")
    if audio is None:
        raise bad_request("No audio was received", {"audio": "Required"})
    data = audio.read(config.MAX_AUDIO_BYTES + 1)
    hint = request.form.get("language") if request.form.get("language") in ("en", "ur") else None
    try:
        stt = speech.transcribe(g.db, data, audio.filename or "audio.webm", audio.mimetype, hint)
    except speech.SpeechUnavailable:
        raise ApiError(501, "stt_unavailable", "Server speech recognition is not configured; use browser recognition or type instead.")
    except speech.SpeechFailed as exc:
        messages = {"empty_audio": "I couldn't hear anything. Please try again.", "audio_too_large": "That recording is too long.",
                    "unsupported_format": "That audio format is not supported."}
        status = 400 if str(exc) in messages else 502
        raise ApiError(status, str(exc), messages.get(str(exc), "Speech recognition failed. Please try again or type your message."))
    out = process_turn(g.db, g.user, c, stt["text"], input_mode="voice", turn_id=request.form.get("turn_id") or uuid.uuid4().hex,
                       client_msg_id=client_msg_id, auth_session_id=g.auth_session["id"], stt=stt)
    out["transcript"] = stt["text"]
    return jsonify(out)


@bp.post("/conversations/<conversation_id>/partial-transcript")
@require_role("customer")
@rate_limit("partial_stt", 40, 60)
def partial_transcript(conversation_id):
    """Live captions while the customer is still talking: transcribe the audio so far, display only.
    Nothing is stored or acted on; the final utterance goes through /voice as usual."""
    c = convs.get_owned(g.db, g.user, conversation_id)
    convs.ensure_active(c)
    audio = request.files.get("audio")
    if audio is None:
        raise bad_request("No audio was received", {"audio": "Required"})
    data = audio.read(config.MAX_AUDIO_BYTES + 1)
    hint = request.form.get("language") if request.form.get("language") in ("en", "ur") else None
    try:
        stt = speech.transcribe(g.db, data, audio.filename or "audio.wav", audio.mimetype, hint)
    except speech.SpeechUnavailable:
        raise ApiError(501, "stt_unavailable", "Server speech recognition is not configured")
    except speech.SpeechFailed as exc:
        return jsonify({"text": "", "error": str(exc)})
    return jsonify({"text": stt["text"], "language": stt.get("language")})


@bp.post("/conversations/<conversation_id>/end")
@require_role("customer")
def end(conversation_id):
    c = convs.end(g.db, g.user, conversation_id)
    return jsonify({"conversation": convs.state(g.db, c), "summary": c["summary"]})


@bp.post("/tts")
@require_role("customer")
@rate_limit("tts", 60, 60)
def tts():
    data = TTSIn.model_validate(request.get_json(silent=True) or {})
    try:
        audio, mime, voice = speech.synthesize(g.db, data.text, data.language)
    except speech.SpeechUnavailable:
        raise ApiError(501, "tts_unavailable", "Server voice is disabled")
    except speech.SpeechFailed:
        raise ApiError(502, "tts_failed", "Voice playback is unavailable right now. The written reply is shown.")
    return Response(audio, mimetype=mime, headers={"X-TTS-Voice": voice, "Cache-Control": "no-store"})
