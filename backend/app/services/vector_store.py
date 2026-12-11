"""Persistent FAISS knowledge index with metadata, multilingual embeddings and safe rebuilds.

* Embeddings: sentence-transformers (default intfloat/multilingual-e5-small, 384-d, local CPU)
  with a TF-IDF fallback backend if the model cannot be loaded.
* Persistence: data/vectors/{index.faiss, meta.json}. Files are written to temporaries and
  atomically replaced, so a crash mid-rebuild never leaves a half-written index.
* Safety: meta.json records the backend, model, dimension and a fingerprint of the published
  documents. Any mismatch (model change, edited documents) triggers a full rebuild, so vectors
  of different models/dimensions are never mixed.
* Only *published* documents are indexed; the relational table is the source of truth.
"""
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from ..config import config
from ..db import all_rows

log = logging.getLogger("vector_store")

# Roman Urdu -> English query normalisation (validated in the retrieval evaluation set).
ROMAN_TO_EN = {
    "balance": "balance", "baqaya": "balance", "kaise": "how", "kese": "how", "kya": "what", "kitna": "how much", "kitne": "how many",
    "recharge": "recharge", "load": "recharge", "karna": "do", "karen": "do", "karein": "do", "sim": "sim", "gum": "lost",
    "chori": "stolen", "band": "block", "internet": "internet", "net": "internet", "nahi": "not", "chal": "working", "raha": "",
    "rahi": "", "signal": "signal", "kamzor": "weak", "settings": "settings", "roaming": "roaming", "bahar": "abroad",
    "mulk": "country", "advance": "advance", "qarz": "loan", "udhaar": "loan", "number": "number", "port": "port",
    "malkiyat": "ownership", "malik": "owner", "tabdeel": "change", "nayi": "new", "naya": "new", "duplicate": "duplicate",
    "helpline": "helpline", "shikayat": "complaint", "tax": "tax", "katoti": "deduction", "minute": "minutes", "minutes": "minutes",
    "baqi": "remaining", "check": "check", "pata": "know", "chalega": "", "mera": "my", "meri": "my", "mujhe": "i", "hai": "is",
    "puk": "puk", "code": "code", "package": "package", "khatam": "end", "unsubscribe": "unsubscribe", "bundle": "bundle",
}


def _fingerprint(docs: list[dict]) -> str:
    h = hashlib.sha256()
    for d in docs:
        h.update(f"{d['id']}:{d['content_hash']}:{d['version']};".encode())
    return h.hexdigest()


def chunk_text(text: str, size: int = 600) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) + 1 <= size:
            cur = f"{cur}\n{p}".strip()
        else:
            if cur:
                chunks.append(cur)
            while len(p) > size:
                cut = p.rfind(". ", 0, size)
                cut = cut + 1 if cut > size // 2 else size
                chunks.append(p[:cut].strip())
                p = p[cut:].strip()
            cur = p
    if cur:
        chunks.append(cur)
    return chunks or [text[:size]]


class _STBackend:
    name = "sentence-transformers"

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        getdim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = getdim()
        self._e5 = "e5" in model_name.lower()

    def encode(self, texts: list[str], kind: str) -> np.ndarray:
        if self._e5:
            texts = [("query: " if kind == "query" else "passage: ") + t for t in texts]
        v = self.model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
        return v.astype("float32")


class _TfidfBackend:
    name = "tfidf"

    def __init__(self):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.model_name = "tfidf-char-wb"
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, min_df=1)
        self.dim = 0
        self._fitted = False

    def fit(self, texts: list[str]):
        self.vec.fit(texts or ["empty"])
        self.dim = len(self.vec.vocabulary_)
        self._fitted = True

    def encode(self, texts: list[str], kind: str) -> np.ndarray:
        m = self.vec.transform(texts).toarray().astype("float32")
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return m / norms


_backend_cache: dict = {}


def get_backend():
    key = (config.EMBEDDINGS_BACKEND, config.EMBEDDING_MODEL)
    if key in _backend_cache:
        return _backend_cache[key]
    backend = None
    if config.EMBEDDINGS_BACKEND in ("sentence-transformers", "local"):  # "local" = local model (legacy .env value)
        try:
            backend = _STBackend(config.EMBEDDING_MODEL)
        except Exception as exc:  # model not downloaded / no torch
            log.warning("Embedding model unavailable (%s); falling back to TF-IDF", exc)
    if backend is None:
        backend = _TfidfBackend()
    _backend_cache[key] = backend
    return backend


class KnowledgeIndex:
    def __init__(self):
        self._lock = threading.RLock()
        self.index = None
        self.meta: dict = {}
        self.items: list[dict] = []
        self.last_error: str | None = None

    @property
    def dir(self) -> Path:
        return Path(config.VECTOR_DIR)

    def _published(self, conn) -> list[dict]:
        return all_rows(conn, "SELECT id, title, content, category, language, source_url, verification, content_hash, version, "
                              "effective_date, last_verified_at FROM kb_documents WHERE status = 'published' ORDER BY id")

    def status(self) -> dict:
        return {"ready": self.index is not None, "backend": self.meta.get("backend"), "model": self.meta.get("model"),
                "dimension": self.meta.get("dim"), "vectors": len(self.items), "documents": self.meta.get("documents"),
                "built_at": self.meta.get("built_at"), "error": self.last_error}

    def load_or_rebuild(self, conn) -> str:
        import faiss

        with self._lock:
            docs = self._published(conn)
            fp = _fingerprint(docs)
            backend = get_backend()
            meta_path, index_path = self.dir / "meta.json", self.dir / "index.faiss"
            if meta_path.exists() and index_path.exists() and backend.name != "tfidf":
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if (meta.get("fingerprint") == fp and meta.get("backend") == backend.name and meta.get("model") == backend.model_name
                            and meta.get("dim") == backend.dim):
                        index = faiss.read_index(str(index_path))
                        if index.ntotal == len(meta["items"]) and index.d == backend.dim:
                            self.index, self.meta, self.items = index, meta, meta["items"]
                            self.last_error = None
                            return "loaded"
                except Exception as exc:  # corrupt files -> rebuild
                    log.warning("Vector index load failed: %s", exc)
            self._rebuild(docs, fp)
            return "rebuilt"

    def rebuild(self, conn):
        with self._lock:
            docs = self._published(conn)
            self._rebuild(docs, _fingerprint(docs))

    def _rebuild(self, docs: list[dict], fp: str):
        import faiss

        backend = get_backend()
        items, texts = [], []
        for d in docs:
            for i, chunk in enumerate(chunk_text(d["content"])):
                items.append({"document_id": d["id"], "chunk": i, "title": d["title"], "text": chunk, "category": d["category"],
                              "language": d["language"], "source_url": d["source_url"], "verification": d["verification"],
                              "version": d["version"], "effective_date": d["effective_date"], "last_verified_at": d["last_verified_at"]})
                texts.append(f"{d['title']}\n{chunk}")
        try:
            if isinstance(backend, _TfidfBackend):
                backend.fit(texts)
            dim = backend.dim
            index = faiss.IndexFlatIP(dim) if dim else None
            if texts and index is not None:
                index.add(backend.encode(texts, "passage"))
            meta = {"backend": backend.name, "model": backend.model_name, "dim": dim, "fingerprint": fp, "documents": len(docs),
                    "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "items": items}
            self.dir.mkdir(parents=True, exist_ok=True)
            if index is not None and backend.name != "tfidf":
                tmp_idx, tmp_meta = self.dir / "index.faiss.tmp", self.dir / "meta.json.tmp"
                faiss.write_index(index, str(tmp_idx))
                tmp_meta.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp_idx, self.dir / "index.faiss")
                os.replace(tmp_meta, self.dir / "meta.json")
            self.index, self.meta, self.items = index, meta, items
            self.last_error = None
        except Exception as exc:
            # Keep serving the previous index; surface the failure in health.
            self.last_error = f"rebuild failed: {type(exc).__name__}"
            log.exception("Vector index rebuild failed")
            raise

    @staticmethod
    def normalise_query(query: str) -> str:
        words = re.findall(r"[a-z]+", query.lower())
        mapped = [ROMAN_TO_EN.get(w, w) for w in words]
        return " ".join(w for w in mapped if w)

    def search(self, query: str, k: int = 4, language: str | None = None) -> list[dict]:
        with self._lock:
            if self.index is None or not self.items or not query.strip():
                return []
            backend = get_backend()
            queries = [query]
            if language == "roman_ur":
                norm = self.normalise_query(query)
                if norm and norm != query.lower():
                    queries.append(norm)
            vecs = backend.encode(queries, "query")
            best: dict[int, float] = {}
            for v in vecs:
                scores, idx = self.index.search(v.reshape(1, -1), min(k * 2, len(self.items)))
                for s, i in zip(scores[0], idx[0]):
                    if i >= 0:
                        best[int(i)] = max(best.get(int(i), -1.0), float(s))
            # one hit per document
            seen, out = set(), []
            for i, s in sorted(best.items(), key=lambda x: -x[1]):
                it = self.items[i]
                if it["document_id"] in seen:
                    continue
                seen.add(it["document_id"])
                out.append({**it, "score": round(s, 4)})
                if len(out) >= k:
                    break
            # Margin against the best hit from a *different* category: two documents on the same
            # topic agree rather than compete, so they should not make the answer look ambiguous.
            for hit in out:
                rival = max((o["score"] for o in out if o["category"] != hit["category"]), default=0.0)
                hit["margin"] = round(hit["score"] - rival, 4)
            return out

    @staticmethod
    def is_relevant(hit: dict) -> bool:
        """Calibrated relevance rule (score threshold, or lower score with a clear margin)."""
        if hit["score"] >= config.RETRIEVAL_MIN_SCORE:
            return True
        return hit["score"] >= config.RETRIEVAL_LOW_SCORE and hit.get("margin", 0) >= config.RETRIEVAL_MIN_MARGIN


knowledge_index = KnowledgeIndex()
