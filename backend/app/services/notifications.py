"""In-app notifications (activation, expiry, complaint status, outages). Deduplicated by key."""
from ..db import all_rows, scalar, utcnow


def notify(conn, user_id: int, type_: str, title: str, body: str, link: str | None = None, dedupe_key: str | None = None):
    conn.execute(
        "INSERT OR IGNORE INTO notifications (user_id, type, title, body, link, dedupe_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, type_, title[:200], body[:1000], link, dedupe_key, utcnow()),
    )


def list_for(conn, user_id: int, limit: int = 50) -> dict:
    items = all_rows(conn, "SELECT id, type, title, body, link, read_at, created_at FROM notifications WHERE user_id = ? "
                           "ORDER BY id DESC LIMIT ?", (user_id, limit))
    unread = scalar(conn, "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL", (user_id,))
    return {"items": items, "unread": unread}


def mark_read(conn, user_id: int, ids: list[int] | None = None):
    if ids:
        marks = ",".join("?" * len(ids))
        conn.execute(f"UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL AND id IN ({marks})",
                     (utcnow(), user_id, *ids))
    else:
        conn.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (utcnow(), user_id))
