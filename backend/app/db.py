"""SQLite persistence layer (sessions, messages, knowledge base, tickets, settings)."""
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    category TEXT NOT NULL,
    keywords TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',          -- active | draft | archived
    quality TEXT NOT NULL DEFAULT 'good',           -- good | needs_review | poor
    usage_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_embeddings (
    entry_id INTEGER NOT NULL,
    model TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (entry_id, model)
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL DEFAULT 'voice',          -- voice | text
    status TEXT NOT NULL DEFAULT 'active',          -- active | ended | escalated
    started_at TEXT NOT NULL,
    ended_at TEXT,
    resolved INTEGER NOT NULL DEFAULT 0,
    escalated INTEGER NOT NULL DEFAULT 0,
    pending_escalation INTEGER NOT NULL DEFAULT 0,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    feedback TEXT,                                  -- resolved | not_resolved
    summary TEXT,
    primary_intent TEXT,
    user_agent TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                             -- user | assistant
    text TEXT NOT NULL,
    intent TEXT,
    category TEXT,
    sentiment REAL,
    sentiment_label TEXT,
    confidence REAL,
    source TEXT,                                    -- kb | ai | smalltalk | fallback | escalation | clarify
    kb_entry_id INTEGER,
    response_ms INTEGER,
    input_mode TEXT,                                -- voice | text
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT UNIQUE NOT NULL,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    subject TEXT NOT NULL,
    intent TEXT,
    category TEXT,
    priority TEXT NOT NULL DEFAULT 'medium',        -- low | medium | high | urgent
    status TEXT NOT NULL DEFAULT 'open',            -- open | pending | assigned | in_review | resolved
    reason TEXT NOT NULL,
    transcript TEXT NOT NULL,
    customer_contact TEXT,
    assigned_to TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_init_lock = threading.Lock()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DATABASE_PATH, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db() -> None:
    with _init_lock:
        conn = connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()


def get_db():
    """FastAPI dependency: one connection per request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row) -> dict | None:
    return dict(row) if row is not None else None


def rows_to_list(rows) -> list[dict]:
    return [dict(r) for r in rows]
