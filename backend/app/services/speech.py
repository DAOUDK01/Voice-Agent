"""Speech services: Speech-to-Text (Module 2) and Text-to-Speech (Module 5).

STT : OpenAI Whisper when configured. Otherwise the browser's built-in speech recognition is
      used client-side and only text reaches the server.
TTS : ElevenLabs -> OpenAI TTS when configured. Otherwise the browser's speech synthesis is
      used client-side, and if that fails too the text response is always displayed (FR-TTS-04).
"""
import httpx

from ..config import config

MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_TTS_CHARS = 2500


class SpeechUnavailable(RuntimeError):
    """No server-side provider is configured; the client should use its browser fallback."""


class SpeechFailed(RuntimeError):
    """A provider is configured but the request failed."""


def stt_provider() -> str | None:
    return "openai-whisper" if config.OPENAI_API_KEY else None


def tts_provider(preference: str = "auto") -> str | None:
    if preference == "browser":
        return None
    if preference in ("auto", "elevenlabs") and config.ELEVENLABS_API_KEY:
        return "elevenlabs"
    if preference in ("auto", "openai", "elevenlabs") and config.OPENAI_API_KEY:
        return "openai"
    return None


def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    if not stt_provider():
        raise SpeechUnavailable("Server speech recognition is not configured")
    if not audio:
        raise SpeechFailed("Empty audio")
    if len(audio) > MAX_AUDIO_BYTES:
        raise SpeechFailed("Audio is too large (max 25 MB)")
    try:
        resp = httpx.post(
            f"{config.OPENAI_BASE_URL}/audio/transcriptions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            data={"model": config.OPENAI_STT_MODEL, "language": "en", "response_format": "json"},
            files={"file": (filename or "audio.webm", audio, content_type or "audio/webm")},
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        return (resp.json().get("text") or "").strip()
    except httpx.HTTPError as exc:
        raise SpeechFailed(f"Transcription failed: {exc}") from exc


def synthesize(text: str, voice_settings: dict) -> tuple[bytes, str, str]:
    """Return (audio_bytes, mime_type, provider)."""
    text = (text or "").strip()[:MAX_TTS_CHARS]
    if not text:
        raise SpeechFailed("Nothing to synthesize")
    provider = tts_provider(voice_settings.get("tts_provider", "auto"))
    if provider is None:
        raise SpeechUnavailable("Server text-to-speech is not configured")
    rate = float(voice_settings.get("speaking_rate", 1.0))
    try:
        if provider == "elevenlabs":
            resp = httpx.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{config.ELEVENLABS_VOICE_ID}",
                headers={"xi-api-key": config.ELEVENLABS_API_KEY, "Accept": "audio/mpeg"},
                json={
                    "text": text,
                    "model_id": config.ELEVENLABS_MODEL,
                    "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": max(0.7, min(rate, 1.2))},
                },
                timeout=config.HTTP_TIMEOUT,
            )
        else:
            voice = config.OPENAI_TTS_VOICE if voice_settings.get("voice_gender") != "male" else "onyx"
            resp = httpx.post(
                f"{config.OPENAI_BASE_URL}/audio/speech",
                headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                json={"model": config.OPENAI_TTS_MODEL, "voice": voice, "input": text, "speed": rate, "response_format": "mp3"},
                timeout=config.HTTP_TIMEOUT,
            )
        resp.raise_for_status()
        return resp.content, "audio/mpeg", provider
    except httpx.HTTPError as exc:
        raise SpeechFailed(f"Speech synthesis failed: {exc}") from exc
