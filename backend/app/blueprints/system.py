"""Public health/readiness endpoint (no sensitive details) and public catalog preview."""
from flask import Blueprint, jsonify

from ..config import config
from ..db import scalar
from flask import g

bp = Blueprint("system", __name__, url_prefix="/api")


@bp.get("/health")
def health():
    from ..services.vector_store import knowledge_index

    try:
        scalar(g.db, "SELECT 1")
        db = True
    except Exception:
        db = False
    ready = db and knowledge_index.status()["ready"]
    return jsonify({"status": "ok" if ready else "degraded", "database": db, "knowledge_index": knowledge_index.status()["ready"]}), (200 if ready else 503)


@bp.get("/public/info")
def info():
    return jsonify({"product": config.PRODUCT_NAME, "sandbox": True,
                    "disclosure": "Independent sandbox support service using synthetic accounts. Not affiliated with or operated by Jazz."})
