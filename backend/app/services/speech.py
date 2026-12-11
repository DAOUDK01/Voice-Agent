"""Speech adapters.

STT  : Groq-hosted Whisper large-v3 when GROQ_API_KEY is set; otherwise the browser's built-in
       speech recognition is used on the client (server returns 501 so the client knows).
TTS  : Microsoft Edge neural voices via the free `edge-tts` client (no key; online service,
       unofficial endpoint - see docs/AI_MODELS.md). Female voices only, enforced by an allow-list:
       en -> en-US-JennyNeural, ur/roman_ur -> ur-PK-UzmaNeural. If TTS fails, the client shows
       the text and may fall back to a verified female browser voice - never a male one.
"""
import asyncio
import logging
import time

import httpx

from ..audit import provider_call
from ..config import config

log = logging.getLogger("speech")

import re  # noqa: E402

DEVANAGARI = re.compile(r"[\u0900-\u097F]")

FEMALE_VOICES = {
    "en-US-JennyNeural", "en-US-AriaNeural", "en-US-AvaNeural", "en-US-EmmaNeural", "en-GB-SoniaNeural", "en-GB-LibbyNeural",
    "en-IN-NeerjaNeural", "ur-PK-UzmaNeural", "ur-IN-GulNeural",
}
AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp4", "audio/m4a", "audio/x-m4a", "video/webm"}
_MAGIC = (b"\x1aE\xdf\xa3", b"OggS", b"RIFF", b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


class SpeechUnavailable(Exception):
    pass


class SpeechFailed(Exception):
    pass


def stt_provider() -> str | None:
    return "groq-whisper" if config.GROQ_API_KEY else None


def tts_provider() -> str | None:
    return "edge-neural" if config.TTS_PROVIDER == "edge" else None


def voice_for(language: str) -> str:
    voice = config.TTS_VOICE_UR if language in ("ur", "roman_ur") else config.TTS_VOICE_EN
    if voice not in FEMALE_VOICES:  # configuration can never select a non-allow-listed voice
        voice = "ur-PK-UzmaNeural" if language in ("ur", "roman_ur") else "en-US-JennyNeural"
    return voice


def validate_audio(data: bytes, content_type: str | None) -> None:
    if not data or len(data) < 800:
        raise SpeechFailed("empty_audio")
    if len(data) > config.MAX_AUDIO_BYTES:
        raise SpeechFailed("audio_too_large")
    base = (content_type or "").split(";")[0].strip().lower()
    if base not in AUDIO_TYPES:
        raise SpeechFailed("unsupported_format")
    if not (data.startswith(_MAGIC) or data[4:8] == b"ftyp"):
        raise SpeechFailed("unsupported_format")


def transcribe(conn, data: bytes, filename: str, content_type: str, language_hint: str | None = None) -> dict:
    if not stt_provider():
        raise SpeechUnavailable("Server speech recognition is not configured")
    validate_audio(data, content_type)
    t0 = time.perf_counter()

    def call(lang: str | None) -> dict:
        form = {"model": config.GROQ_STT_MODEL, "response_format": "verbose_json", "temperature": "0"}
        if lang:
            form["language"] = lang
        r = httpx.post(f"{config.GROQ_BASE_URL}/audio/transcriptions", timeout=config.LLM_TIMEOUT + 8,
                       headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                       files={"file": (filename or "audio.webm", data, content_type)}, data=form)
        r.raise_for_status()
        return r.json()

    try:
        # en/ur hint = customer explicitly chose that call language. No hint = auto-detect, so a customer
        # who switches between English and Urdu is not forced into the wrong language.
        body = call(language_hint if language_hint in ("en", "ur") else None)
        text = (body.get("text") or "").strip()
        # Whisper sometimes labels Urdu speech as Hindi and writes Devanagari, which nobody here reads.
        if language_hint not in ("en",) and (DEVANAGARI.search(text) or (body.get("language") or "").lower() in ("hindi", "hi")):
            body = call("ur")
    except Exception as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None) or type(exc).__name__
        provider_call(conn, "stt", "groq-whisper", False, int((time.perf_counter() - t0) * 1000), str(code)[:40])
        raise SpeechFailed("stt_provider_error")
    ms = int((time.perf_counter() - t0) * 1000)
    provider_call(conn, "stt", "groq-whisper", True, ms)
    return {"text": (body.get("text") or "").strip(), "language": body.get("language"), "latency_ms": ms}


async def _edge(text: str, voice: str) -> bytes:
    import edge_tts

    buf = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate="+0%").stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    return bytes(buf)


def synthesize(conn, text: str, language: str) -> tuple[bytes, str, str]:
    if not tts_provider():
        raise SpeechUnavailable("Server speech synthesis is disabled")
    voice = voice_for(language)
    t0 = time.perf_counter()
    try:
        audio = asyncio.run(asyncio.wait_for(_edge(text[:1200], voice), timeout=config.TTS_TIMEOUT))
        if not audio:
            raise SpeechFailed("no_audio")
    except Exception as exc:
        provider_call(conn, "tts", "edge-neural", False, int((time.perf_counter() - t0) * 1000), type(exc).__name__[:40])
        raise SpeechFailed("tts_provider_error")
    provider_call(conn, "tts", "edge-neural", True, int((time.perf_counter() - t0) * 1000))
    return audio, "audio/mpeg", voice
