import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Never hit real providers during tests unless a test opts in with monkeypatch.
for key in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[key] = ""

import pytest
from fastapi.testclient import TestClient

from app.config import config
from app.db import connect


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    monkeypatch.setattr(config, "SEED_DEMO_DATA", False)
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def conn(client):
    c = connect()
    yield c
    c.close()


@pytest.fixture()
def admin_headers(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def session_id(client):
    r = client.post("/api/sessions", json={"channel": "voice"})
    assert r.status_code == 201
    return r.json()["session"]["id"]


def say(client, sid, text, mode="voice"):
    r = client.post(f"/api/sessions/{sid}/message", json={"text": text, "input_mode": mode})
    assert r.status_code == 200, r.text
    return r.json()
