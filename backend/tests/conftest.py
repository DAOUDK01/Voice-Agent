"""Isolated test environment: temporary database + vector dir, fast TF-IDF embeddings, demo seed."""
import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="jvs-test-", dir=str(Path(__file__).resolve().parents[1] / "data"))
os.environ["DATABASE_PATH"] = os.path.join(_tmp, "test.db")
os.environ["VECTOR_DIR"] = os.path.join(_tmp, "vectors")
os.environ["EMBEDDINGS_BACKEND"] = "tfidf"       # deterministic + fast; model eval is separate
os.environ["RETRIEVAL_MIN_SCORE"] = "0.45"
os.environ["RETRIEVAL_LOW_SCORE"] = "0.30"
os.environ["GROQ_API_KEY"] = ""                  # never call external providers in unit tests
os.environ["OLLAMA_MODEL"] = ""
os.environ["TTS_PROVIDER"] = "browser"
os.environ["APP_ENV"] = "test"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.db import connect  # noqa: E402
from app.seed import seed_demo  # noqa: E402
from app.security import limiter  # noqa: E402


@pytest.fixture(scope="session")
def app():
    application = create_app({"TESTING": True})
    conn = connect()
    seed_demo(conn)
    conn.close()
    return application


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield


@pytest.fixture
def db(app):
    conn = connect()
    yield conn
    conn.close()


class Session:
    def __init__(self, app, phone=None, password=None):
        self.c = app.test_client()
        self.csrf = None
        if phone:
            r = self.c.post("/api/auth/login", json={"phone": phone, "password": password})
            assert r.status_code == 200, r.json
            self.csrf = r.json["csrf_token"]

    def get(self, path):
        return self.c.get(path)

    def post(self, path, body=None, csrf=True):
        return self.c.post(path, json=body or {}, headers={"X-CSRF-Token": self.csrf} if csrf and self.csrf else {})

    def put(self, path, body):
        return self.c.put(path, json=body, headers={"X-CSRF-Token": self.csrf})

    def patch(self, path, body):
        return self.c.patch(path, json=body, headers={"X-CSRF-Token": self.csrf})

    def turn(self, cid, text, confirm_token=None):
        body = {"text": text, "input_mode": "text", "client_msg_id": uuid.uuid4().hex}
        if confirm_token:
            body["confirm_token"] = confirm_token
        r = self.post(f"/api/assistant/conversations/{cid}/turns", body)
        assert r.status_code == 200, r.json
        return r.json


@pytest.fixture
def new_customer(app):
    """Fresh registered customer (Rs 500 opening balance) for isolated financial tests."""
    import random

    def make():
        s = Session(app)
        phone = f"03{random.randint(10, 49)}{random.randint(1000000, 9999999)}"
        r = s.c.post("/api/auth/register", json={"full_name": "Test User", "phone": phone, "password": "Sandbox2026x"})
        assert r.status_code == 201, r.json
        s.csrf = r.json["csrf_token"]
        s.phone = phone
        return s

    return make


@pytest.fixture
def admin(app):
    return Session(app, "03000000001", "Admin@2026")


def pkg_id(db, code):
    return db.execute("SELECT id FROM packages WHERE code = ?", (code,)).fetchone()[0]


def money_state(db, phone):
    acc = db.execute("SELECT a.id, a.balance_paisa FROM accounts a JOIN users u ON u.id = a.user_id WHERE u.phone = ?",
                     ("92" + phone[1:],)).fetchone()
    tx = db.execute("SELECT COUNT(*), COALESCE(SUM(amount_paisa), 0) FROM transactions WHERE account_id = ?", (acc[0],)).fetchone()
    subs = db.execute("SELECT COUNT(*) FROM subscriptions WHERE account_id = ?", (acc[0],)).fetchone()[0]
    return {"balance": acc[1], "tx_count": tx[0], "tx_sum": tx[1], "subs": subs}
