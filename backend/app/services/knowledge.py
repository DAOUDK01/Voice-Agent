"""Knowledge base CRUD (FR-KB-01, FR-KB-02, FR-KB-05). Every save re-indexes the vector store."""
from ..db import row_to_dict, rows_to_list, utcnow
from .vector_store import knowledge_index

STATUSES = ("active", "draft", "archived")
QUALITIES = ("good", "needs_review", "poor")


class ValidationError(ValueError):
    def __init__(self, errors: dict):
        super().__init__("Invalid knowledge base entry")
        self.errors = errors


def validate_entry(data: dict) -> dict:
    errors = {}
    clean = {}
    for field, min_len, max_len in (("question", 5, 500), ("answer", 10, 4000), ("category", 2, 80)):
        value = (data.get(field) or "").strip()
        if not value:
            errors[field] = "This field is required"
        elif len(value) < min_len:
            errors[field] = f"Must be at least {min_len} characters"
        elif len(value) > max_len:
            errors[field] = f"Must be at most {max_len} characters"
        clean[field] = value
    clean["keywords"] = (data.get("keywords") or "").strip()[:500]
    clean["status"] = data.get("status") or "active"
    clean["quality"] = data.get("quality") or "good"
    if clean["status"] not in STATUSES:
        errors["status"] = f"Must be one of {', '.join(STATUSES)}"
    if clean["quality"] not in QUALITIES:
        errors["quality"] = f"Must be one of {', '.join(QUALITIES)}"
    if errors:
        raise ValidationError(errors)
    return clean


def list_entries(conn, search: str = "", category: str = "", status: str = "", quality: str = "") -> list[dict]:
    sql = "SELECT * FROM kb_entries WHERE 1=1"
    params: list = []
    if search:
        sql += " AND (question LIKE ? OR answer LIKE ? OR keywords LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like]
    if category:
        sql += " AND category = ?"
        params.append(category)
    if status:
        sql += " AND status = ?"
        params.append(status)
    if quality:
        sql += " AND quality = ?"
        params.append(quality)
    sql += " ORDER BY updated_at DESC, id DESC"
    return rows_to_list(conn.execute(sql, params).fetchall())


def get_entry(conn, entry_id: int) -> dict | None:
    return row_to_dict(conn.execute("SELECT * FROM kb_entries WHERE id = ?", (entry_id,)).fetchone())


def create_entry(conn, data: dict, reindex: bool = True) -> dict:
    clean = validate_entry(data)
    now = utcnow()
    cur = conn.execute(
        "INSERT INTO kb_entries (question, answer, category, keywords, status, quality, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (clean["question"], clean["answer"], clean["category"], clean["keywords"], clean["status"], clean["quality"], now, now),
    )
    conn.commit()
    if reindex:
        knowledge_index.rebuild(conn)
    return get_entry(conn, cur.lastrowid)


def update_entry(conn, entry_id: int, data: dict) -> dict | None:
    existing = get_entry(conn, entry_id)
    if existing is None:
        return None
    clean = validate_entry({**existing, **{k: v for k, v in data.items() if v is not None}})
    conn.execute(
        "UPDATE kb_entries SET question=?, answer=?, category=?, keywords=?, status=?, quality=?, updated_at=? WHERE id=?",
        (clean["question"], clean["answer"], clean["category"], clean["keywords"], clean["status"], clean["quality"], utcnow(), entry_id),
    )
    conn.commit()
    knowledge_index.rebuild(conn)
    return get_entry(conn, entry_id)


def delete_entry(conn, entry_id: int) -> bool:
    cur = conn.execute("DELETE FROM kb_entries WHERE id = ?", (entry_id,))
    conn.execute("DELETE FROM kb_embeddings WHERE entry_id = ?", (entry_id,))
    conn.commit()
    if cur.rowcount:
        knowledge_index.rebuild(conn)
    return cur.rowcount > 0


def categories(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT category FROM kb_entries ORDER BY category").fetchall()]


def record_usage(conn, entry_id: int) -> None:
    conn.execute("UPDATE kb_entries SET usage_count = usage_count + 1 WHERE id = ?", (entry_id,))
