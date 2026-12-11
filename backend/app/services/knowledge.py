"""Knowledge base management: CRUD, review-before-publish, versions, ingestion and gap detection.

Published documents are the only ones indexed. Every create/edit/delete/approve re-syncs the
FAISS index. AI-generated text is never auto-published.
"""
import hashlib
import io
import json
import re

from ..audit import audit, redact_text
from ..db import all_rows, one, transaction, utcnow
from ..errors import ApiError, bad_request, conflict, not_found
from .nlp import INJECTION, normalize
from .vector_store import knowledge_index

CATEGORIES = ("balance", "recharge", "billing", "contact", "complaints", "advance", "sim_security", "ownership", "internet",
              "troubleshooting", "roaming", "mnp", "packages", "platform", "general")
LANGUAGES = ("en", "ur", "roman_ur")
VERIFICATION = ("verified", "unverified", "outdated", "sandbox")


def content_hash(title: str, content: str) -> str:
    return hashlib.sha256(normalize(title + "\n" + content).encode()).hexdigest()


def validate(data: dict, partial_of: dict | None = None) -> dict:
    src = {**(partial_of or {}), **{k: v for k, v in data.items() if v is not None}}
    errors, clean = {}, {}
    for f, lo, hi in (("title", 5, 300), ("content", 20, 8000)):
        v = (src.get(f) or "").strip()
        if len(v) < lo:
            errors[f] = f"Must be at least {lo} characters"
        elif len(v) > hi:
            errors[f] = f"Must be at most {hi} characters"
        clean[f] = v
    clean["category"] = src.get("category") or "general"
    if clean["category"] not in CATEGORIES:
        errors["category"] = "Unknown category"
    clean["language"] = src.get("language") or "en"
    if clean["language"] not in LANGUAGES:
        errors["language"] = "Unknown language"
    clean["verification"] = src.get("verification") or "unverified"
    if clean["verification"] not in VERIFICATION:
        errors["verification"] = "Unknown verification state"
    url = (src.get("source_url") or "").strip()
    if url and not re.match(r"^https?://[^\s]+$", url):
        errors["source_url"] = "Must be an http(s) URL"
    clean["source_url"] = url or None
    clean["source_ref"] = (src.get("source_ref") or "").strip()[:300] or None
    clean["effective_date"] = (src.get("effective_date") or "").strip()[:10] or None
    clean["last_verified_at"] = (src.get("last_verified_at") or "").strip()[:25] or None
    if clean["verification"] == "verified" and not clean["source_url"] and not clean["source_ref"]:
        errors["source_url"] = "Verified content needs a source URL or reference"
    if errors:
        raise bad_request("Please correct the highlighted fields", errors)
    return clean


def warnings_for(clean: dict) -> list[str]:
    w = []
    if INJECTION.search(clean["content"]) or INJECTION.search(clean["title"]):
        w.append("Contains instruction-like text (possible prompt injection). Review carefully; it will be treated as data only.")
    if clean["verification"] != "verified":
        w.append(f"Marked as {clean['verification']}; the assistant will present it with care.")
    return w


def _snapshot(conn, doc_id: int, actor: dict | None):
    d = one(conn, "SELECT * FROM kb_documents WHERE id = ?", (doc_id,))
    conn.execute("INSERT OR IGNORE INTO kb_versions (document_id, version, snapshot_json, changed_by, created_at) VALUES (?, ?, ?, ?, ?)",
                 (doc_id, d["version"], json.dumps({k: d[k] for k in ("title", "content", "category", "language", "source_url",
                                                                       "source_ref", "effective_date", "last_verified_at",
                                                                       "verification", "status")}, ensure_ascii=False),
                  actor["id"] if actor else None, utcnow()))


def _dup_check(conn, h: str, exclude_id: int | None = None):
    dup = one(conn, "SELECT id, title FROM kb_documents WHERE content_hash = ? AND status != 'archived'" +
              (" AND id != ?" if exclude_id else ""), (h, exclude_id) if exclude_id else (h,))
    if dup:
        raise conflict("duplicate_document", f"Identical content already exists: \"{dup['title']}\" (#{dup['id']})")


def create(conn, actor: dict | None, data: dict, status: str = "pending_review", reindex: bool = True) -> dict:
    clean = validate(data)
    h = content_hash(clean["title"], clean["content"])
    _dup_check(conn, h)
    now = utcnow()
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO kb_documents (title, content, category, language, source_url, source_ref, effective_date, last_verified_at, "
            "verification, status, content_hash, version, created_by, approved_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
            (clean["title"], clean["content"], clean["category"], clean["language"], clean["source_url"], clean["source_ref"],
             clean["effective_date"], clean["last_verified_at"], clean["verification"], status, h,
             actor["id"] if actor else None, actor["id"] if (actor and status == "published") else None, now, now),
        )
        _snapshot(conn, cur.lastrowid, actor)
        audit(conn, actor, "kb.created", "kb_document", cur.lastrowid, {"title": clean["title"], "status": status})
    if reindex and status == "published":
        knowledge_index.rebuild(conn)
    doc = get(conn, cur.lastrowid)
    doc["warnings"] = warnings_for(clean)
    return doc


def get(conn, doc_id: int) -> dict:
    d = one(conn, "SELECT * FROM kb_documents WHERE id = ?", (doc_id,))
    if d is None:
        raise not_found("Document")
    return d


def update(conn, actor: dict, doc_id: int, data: dict) -> dict:
    existing = get(conn, doc_id)
    clean = validate(data, existing)
    h = content_hash(clean["title"], clean["content"])
    _dup_check(conn, h, doc_id)
    was_published = existing["status"] == "published"
    with transaction(conn):
        # Edits require re-approval before they reach customers.
        conn.execute(
            "UPDATE kb_documents SET title=?, content=?, category=?, language=?, source_url=?, source_ref=?, effective_date=?, "
            "last_verified_at=?, verification=?, content_hash=?, version=version+1, status='pending_review', approved_by=NULL, updated_at=? WHERE id=?",
            (clean["title"], clean["content"], clean["category"], clean["language"], clean["source_url"], clean["source_ref"],
             clean["effective_date"], clean["last_verified_at"], clean["verification"], h, utcnow(), doc_id),
        )
        _snapshot(conn, doc_id, actor)
        audit(conn, actor, "kb.updated", "kb_document", doc_id, {"title": clean["title"]})
    if was_published:
        knowledge_index.rebuild(conn)
    doc = get(conn, doc_id)
    doc["warnings"] = warnings_for(clean)
    return doc


def set_status(conn, actor: dict, doc_id: int, status: str) -> dict:
    if status not in ("draft", "pending_review", "published", "archived"):
        raise bad_request("Invalid status")
    existing = get(conn, doc_id)
    if status == "published" and existing["status"] == "archived":
        _dup_check(conn, existing["content_hash"], doc_id)
    with transaction(conn):
        conn.execute("UPDATE kb_documents SET status = ?, approved_by = ?, updated_at = ? WHERE id = ?",
                     (status, actor["id"] if status == "published" else existing["approved_by"], utcnow(), doc_id))
        audit(conn, actor, f"kb.{status}", "kb_document", doc_id)
    if status == "published" or existing["status"] == "published":
        knowledge_index.rebuild(conn)
    return get(conn, doc_id)


def delete(conn, actor: dict, doc_id: int):
    existing = get(conn, doc_id)
    with transaction(conn):
        conn.execute("UPDATE knowledge_gaps SET resolved_document_id = NULL WHERE resolved_document_id = ?", (doc_id,))
        conn.execute("DELETE FROM kb_documents WHERE id = ?", (doc_id,))
        audit(conn, actor, "kb.deleted", "kb_document", doc_id, {"title": existing["title"]})
    if existing["status"] == "published":
        knowledge_index.rebuild(conn)


def versions(conn, doc_id: int) -> list[dict]:
    get(conn, doc_id)
    rows = all_rows(conn, "SELECT v.version, v.snapshot_json, v.created_at, u.full_name AS changed_by FROM kb_versions v "
                          "LEFT JOIN users u ON u.id = v.changed_by WHERE v.document_id = ? ORDER BY v.version DESC", (doc_id,))
    for r in rows:
        r["snapshot"] = json.loads(r.pop("snapshot_json"))
    return rows


def restore(conn, actor: dict, doc_id: int, version: int) -> dict:
    v = one(conn, "SELECT snapshot_json FROM kb_versions WHERE document_id = ? AND version = ?", (doc_id, version))
    if not v:
        raise not_found("Version")
    snap = json.loads(v["snapshot_json"])
    snap.pop("status", None)
    return update(conn, actor, doc_id, snap)


def list_docs(conn, search: str = "", category: str = "", status: str = "", language: str = "") -> list[dict]:
    sql = "SELECT id, title, category, language, source_url, verification, status, version, usage_count, effective_date, last_verified_at, updated_at FROM kb_documents WHERE 1=1"
    params: list = []
    if search:
        sql += " AND (title LIKE ? OR content LIKE ?)"
        params += [f"%{search[:80]}%"] * 2
    for col, val in (("category", category), ("status", status), ("language", language)):
        if val:
            sql += f" AND {col} = ?"
            params.append(val)
    return all_rows(conn, sql + " ORDER BY updated_at DESC, id DESC", params)


# --------------------------------------------------------------------------- ingestion
ALLOWED_EXT = {".txt": "text", ".md": "text", ".pdf": "pdf"}


def extract_upload(filename: str, data: bytes, max_bytes: int) -> str:
    name = (filename or "").lower()
    ext = next((e for e in ALLOWED_EXT if name.endswith(e)), None)
    if not ext:
        raise bad_request("Only .txt, .md and .pdf files are accepted", {"file": "Unsupported file type"})
    if not data:
        raise bad_request("The file is empty", {"file": "Empty file"})
    if len(data) > max_bytes:
        raise bad_request(f"File is larger than {max_bytes // 1024} KB", {"file": "Too large"})
    if ext == ".pdf":
        if not data.startswith(b"%PDF"):
            raise bad_request("This file is not a valid PDF", {"file": "Invalid PDF"})
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise bad_request("Encrypted PDFs are not supported", {"file": "Encrypted"})
            text = "\n\n".join((p.extract_text() or "") for p in reader.pages[:50])
        except ApiError:
            raise
        except Exception:
            raise bad_request("The PDF could not be read", {"file": "Unreadable PDF"})
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise bad_request("Text files must be UTF-8 encoded", {"file": "Invalid encoding"})
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 20:
        raise bad_request("No readable text was found in the file", {"file": "No text"})
    return text[:8000]


# --------------------------------------------------------------------------- knowledge gaps
def _gap_key(query: str) -> str:
    words = sorted(set(w for w in re.findall(r"[a-z؀-ۿ]{3,}", normalize(redact_text(query)))))
    return " ".join(words)[:200] or normalize(query)[:200]


def record_gap(conn, query: str, category: str, language: str):
    key = _gap_key(query)
    now = utcnow()
    conn.execute(
        "INSERT INTO knowledge_gaps (normalized_query, sample_query, category, language, occurrences, first_seen_at, last_seen_at) "
        "VALUES (?, ?, ?, ?, 1, ?, ?) ON CONFLICT(normalized_query) DO UPDATE SET occurrences = occurrences + 1, last_seen_at = excluded.last_seen_at, "
        "status = CASE WHEN status = 'dismissed' THEN 'dismissed' ELSE 'open' END",
        (key, redact_text(query)[:300], category, language, now, now),
    )


def list_gaps(conn, status: str = "open") -> list[dict]:
    sql = "SELECT * FROM knowledge_gaps"
    params: list = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    return all_rows(conn, sql + " ORDER BY occurrences DESC, last_seen_at DESC LIMIT 200", params)


def update_gap(conn, actor: dict, gap_id: int, status: str, document_id: int | None = None) -> dict:
    if status not in ("open", "resolved", "dismissed"):
        raise bad_request("Invalid status")
    if not one(conn, "SELECT id FROM knowledge_gaps WHERE id = ?", (gap_id,)):
        raise not_found("Knowledge gap")
    conn.execute("UPDATE knowledge_gaps SET status = ?, resolved_document_id = ? WHERE id = ?", (status, document_id, gap_id))
    audit(conn, actor, "kb.gap_" + status, "knowledge_gap", gap_id)
    return one(conn, "SELECT * FROM knowledge_gaps WHERE id = ?", (gap_id,))
