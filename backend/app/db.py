"""SQLite persistence: per-request connections, numbered SQL migrations, transaction helper.

SQLite in WAL mode with BEGIN IMMEDIATE transactions serialises writers, which together with
conditional UPDATEs and UNIQUE constraints gives us concurrency-safe financial mutations at
demonstration scale. Money is integer paisa everywhere.
"""
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import config

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_init_lock = threading.Lock()


def utcnow_dt() -> datetime:
    return datetime.now(timezone.utc)


def utcnow() -> str:
    return utcnow_dt().isoformat(timespec="seconds")


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def in_future(**delta) -> str:
    return iso(utcnow_dt() + timedelta(**delta))


def connect(path: str | None = None) -> sqlite3.Connection:
    db_path = path or config.DATABASE_PATH
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: we control transactions explicitly (BEGIN IMMEDIATE / COMMIT).
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=20, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 20000")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection, immediate: bool = True):
    """Atomic unit of work. BEGIN IMMEDIATE takes the write lock up front so concurrent
    spenders are serialised instead of failing late with SQLITE_BUSY."""
    if conn.in_transaction:  # nested use joins the outer transaction
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply pending numbered migrations in order. Returns the versions applied."""
    with _init_lock:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        applied = []
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = path.stem
            if version in done:
                continue
            sql = path.read_text(encoding="utf-8")
            conn.executescript("BEGIN;\n" + sql + f"\nINSERT INTO schema_migrations VALUES ('{version}', '{utcnow()}');\nCOMMIT;")
            applied.append(version)
        return applied


def one(conn, sql: str, params=()) -> dict | None:
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row is not None else None


def all_rows(conn, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def scalar(conn, sql: str, params=()):
    row = conn.execute(sql, params).fetchone()
    return row[0] if row is not None else None
