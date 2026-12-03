"""Vector database for semantic knowledge retrieval (FR-KB-03, FR-KB-04).

Two embedding backends:
- ``local``  : TF-IDF word (1-2 gram) + character (3-5 gram) vectors with domain synonym
               expansion. Runs fully offline, refit on each knowledge-base save.
- ``openai`` : OpenAI embedding model, vectors cached in SQLite per entry/content hash.

Search is cosine similarity over an L2-normalised in-memory matrix (inner product index).
"""
import hashlib
import re
import threading
from datetime import datetime, timezone

import httpx
import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize as l2_normalize

from ..config import config

SYNONYMS = {
    "package": "order", "parcel": "order", "shipment": "order delivery", "purchase": "order",
    "money back": "refund", "reimburse": "refund", "reimbursement": "refund",
    "send back": "return", "send it back": "return",
    "charged": "charge billing", "invoice": "billing", "bill": "billing", "paid": "payment",
    "login": "log in sign in account", "log in": "sign in account", "signin": "sign in",
    "sign in": "log in account",
    "passcode": "password", "forgot": "reset forgot",
    "arrive": "delivery", "arrived": "delivery", "come": "delivery",
    "shipping": "delivery shipping", "deliver": "delivery",
    "broken": "damaged", "defective": "damaged", "faulty": "damaged",
    "cost": "price fee", "fee": "price fee charge",
    "hours": "opening hours open time", "open": "opening hours",
    "talk": "contact", "call": "contact phone",
    "billed": "charged charge billing", "two times": "twice", "double": "twice duplicate",
    "where is": "track tracking status", "receipt": "invoice", "how much": "cost price fee",
    "down": "not working", "crash": "not working error", "money": "refund", "e-mail": "email",
    "available": "availability hours",
}

_STOP = "english"


def expand(text: str) -> str:
    t = (text or "").lower()
    extra = [v for k, v in SYNONYMS.items() if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", t)]
    return t + (" " + " ".join(extra) if extra else "")


def entry_document(entry: dict) -> str:
    # The question is repeated to weight it above the answer body.
    parts = [entry["question"], entry["question"], entry.get("keywords") or "", entry["category"], entry["answer"]]
    return expand(" ".join(parts))


def content_hash(entry: dict) -> str:
    raw = f"{entry['question']}|{entry.get('keywords','')}|{entry['category']}|{entry['answer']}"
    return hashlib.sha256(raw.encode()).hexdigest()


class OpenAIEmbedder:
    def __init__(self):
        self.model = config.OPENAI_EMBED_MODEL

    def embed(self, texts: list[str]) -> np.ndarray:
        resp = httpx.post(
            f"{config.OPENAI_BASE_URL}/embeddings",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={"model": self.model, "input": texts},
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        data = sorted(resp.json()["data"], key=lambda d: d["index"])
        return np.array([d["embedding"] for d in data], dtype=np.float32)


class KnowledgeIndex:
    def __init__(self):
        self._lock = threading.RLock()
        self.ids: list[int] = []
        self.entries: dict[int, dict] = {}
        self.matrix = None
        self.backend = "local"
        self._word = None
        self._char = None
        self.built_at: str | None = None

    # ------------------------------------------------------------------ build
    def _use_openai(self) -> bool:
        mode = config.EMBEDDINGS_BACKEND
        return bool(config.OPENAI_API_KEY) and mode in ("openai", "auto")

    def rebuild(self, conn) -> dict:
        rows = conn.execute(
            "SELECT id, question, answer, category, keywords FROM kb_entries WHERE status = 'active' ORDER BY id"
        ).fetchall()
        entries = [dict(r) for r in rows]
        with self._lock:
            self.entries = {e["id"]: e for e in entries}
            self.ids = [e["id"] for e in entries]
            self.built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if not entries:
                self.matrix = None
                return self.status()
            if self._use_openai():
                try:
                    self.matrix = self._build_openai(conn, entries)
                    self.backend = "openai"
                    return self.status()
                except Exception:  # network/API failure -> local vectors keep the system usable
                    pass
            self.matrix = self._build_local(entries)
            self.backend = "local"
        return self.status()

    def _build_local(self, entries: list[dict]):
        docs = [entry_document(e) for e in entries]
        self._word = TfidfVectorizer(ngram_range=(1, 2), stop_words=_STOP, sublinear_tf=True, min_df=1)
        self._char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=1)
        w = self._word.fit_transform(docs) * 0.65
        c = self._char.fit_transform(docs) * 0.35
        return l2_normalize(hstack([w, c]).tocsr())

    def _build_openai(self, conn, entries: list[dict]) -> np.ndarray:
        embedder = OpenAIEmbedder()
        vectors, missing = {}, []
        for e in entries:
            row = conn.execute(
                "SELECT vector, content_hash FROM kb_embeddings WHERE entry_id = ? AND model = ?",
                (e["id"], embedder.model),
            ).fetchone()
            if row and row["content_hash"] == content_hash(e):
                vectors[e["id"]] = np.frombuffer(row["vector"], dtype=np.float32)
            else:
                missing.append(e)
        if missing:
            embs = embedder.embed([f"{e['question']}\n{e.get('keywords','')}\n{e['answer']}" for e in missing])
            for e, v in zip(missing, embs):
                vectors[e["id"]] = v
                conn.execute(
                    "INSERT OR REPLACE INTO kb_embeddings (entry_id, model, content_hash, vector) VALUES (?, ?, ?, ?)",
                    (e["id"], embedder.model, content_hash(e), v.astype(np.float32).tobytes()),
                )
            conn.commit()
        mat = np.vstack([vectors[e["id"]] for e in entries])
        return mat / np.linalg.norm(mat, axis=1, keepdims=True).clip(min=1e-9)

    # ----------------------------------------------------------------- search
    def search(self, query: str, k: int = 3) -> list[tuple[dict, float]]:
        with self._lock:
            if self.matrix is None or not self.ids:
                return []
            if self.backend == "openai":
                try:
                    q = OpenAIEmbedder().embed([query])[0]
                    q = q / max(np.linalg.norm(q), 1e-9)
                    sims = self.matrix @ q
                except Exception:
                    return []
            else:
                qe = expand(query)
                qv = hstack([self._word.transform([qe]) * 0.65, self._char.transform([qe]) * 0.35]).tocsr()
                qv = l2_normalize(qv)
                sims = (self.matrix @ qv.T).toarray().ravel()
            order = np.argsort(-sims)[:k]
            return [(self.entries[self.ids[i]], float(round(sims[i], 4))) for i in order if sims[i] > 0]

    def status(self) -> dict:
        return {
            "backend": self.backend,
            "entries_indexed": len(self.ids),
            "built_at": self.built_at,
        }


knowledge_index = KnowledgeIndex()
