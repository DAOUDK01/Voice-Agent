"""Modules 2, 3, 5: STT, LLM generation and TTS, with and without (mocked) external providers."""
import httpx

from app.config import config
from conftest import say


class FakeResponse:
    def __init__(self, json_data=None, content=b"", status=200):
        self._json, self.content, self.status_code = json_data, content, status

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=httpx.Request("POST", "http://x"), response=None)


def test_voice_endpoint_without_provider_returns_501(client, session_id):
    r = client.post(f"/api/sessions/{session_id}/voice", files={"audio": ("a.webm", b"123", "audio/webm")})
    assert r.status_code == 501  # client falls back to browser speech recognition


def test_tts_without_provider_returns_501(client):
    assert client.post("/api/tts", json={"text": "Hello there"}).status_code == 501


def test_whisper_stt_pipeline(client, session_id, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    calls = {}

    def fake_post(url, **kw):
        calls["url"] = url
        if url.endswith("/audio/transcriptions"):
            assert kw["data"]["model"] == config.OPENAI_STT_MODEL
            return FakeResponse({"text": "How do I reset my password?"})
        if url.endswith("/chat/completions"):
            return FakeResponse({"choices": [{"message": {"content": "Use **Forgot Password** on the sign in page."}}]})
        raise AssertionError(url)

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(f"/api/sessions/{session_id}/voice", files={"audio": ("q.webm", b"fake-audio", "audio/webm")})
    assert r.status_code == 200
    body = r.json()
    assert body["transcript"] == "How do I reset my password?"
    assert body["source"] == "ai" and body["reply"] == "Use Forgot Password on the sign in page."  # markdown stripped


def test_llm_failure_falls_back_to_kb(client, session_id, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")

    def boom(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "post", boom)
    r = say(client, session_id, "How do I reset my password?")
    assert r["source"] == "kb" and "Forgot Password" in r["reply"]


def test_llm_receives_context_and_history(client, session_id, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    seen = {}

    def fake_post(url, **kw):
        seen["messages"] = kw["json"]["messages"]
        return FakeResponse({"choices": [{"message": {"content": "Refunds take 3 business days to process."}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    say(client, session_id, "What is your return policy?")
    say(client, session_id, "How long does a refund take?")
    msgs = seen["messages"]
    assert msgs[0]["role"] == "system" and "NovaMart" in msgs[0]["content"]
    assert any("return policy" in m["content"].lower() for m in msgs[1:-1])  # history included
    assert "KB #" in msgs[-1]["content"]  # retrieved knowledge included (RAG)


def test_kb_only_mode_skips_llm(client, admin_headers, session_id, monkeypatch):
    s = client.get("/api/admin/settings", headers=admin_headers).json()
    s["knowledge_source"] = "knowledge_base_only"
    assert client.put("/api/admin/settings", json=s, headers=admin_headers).status_code == 200
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("LLM must not be called")))
    assert say(client, session_id, "How do I reset my password?")["source"] == "kb"


def test_elevenlabs_tts(client, monkeypatch):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "el-test")

    def fake_post(url, **kw):
        assert "elevenlabs" in url and kw["headers"]["xi-api-key"] == "el-test"
        return FakeResponse(content=b"ID3mp3data")

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post("/api/tts", json={"text": "Hello"})
    assert r.status_code == 200 and r.content == b"ID3mp3data"
    assert r.headers["x-tts-provider"] == "elevenlabs" and r.headers["content-type"] == "audio/mpeg"


def test_tts_provider_error_returns_502(client, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(status=500))
    assert client.post("/api/tts", json={"text": "Hello"}).status_code == 502


def test_tone_and_length_applied_locally(client, admin_headers):
    s = client.get("/api/admin/settings", headers=admin_headers).json()
    s["tone"], s["response_length"] = "friendly", "short"
    r = client.post("/api/admin/settings/preview", json={"settings": s, "query": "What is your return policy?"}, headers=admin_headers)
    friendly = r.json()["reply"]
    s["tone"], s["response_length"] = "concise", "detailed"
    concise = client.post("/api/admin/settings/preview", json={"settings": s, "query": "What is your return policy?"}, headers=admin_headers).json()["reply"]
    assert friendly.startswith("Happy to help")
    assert not concise.startswith("Happy") and "anything else" not in concise.lower()
