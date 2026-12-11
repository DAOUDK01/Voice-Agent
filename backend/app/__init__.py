"""Flask application factory (modular monolith).

Blueprints: auth, customer, assistant (calls + live chat), agent, admin, system (health/config).
"""
import logging
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory

from .config import config
from .db import connect, migrate
from .errors import register_error_handlers
from .security import check_csrf, load_current_user

log = logging.getLogger("app")


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.update(
        MAX_CONTENT_LENGTH=max(config.MAX_AUDIO_BYTES, config.MAX_UPLOAD_BYTES) + 64 * 1024,
        JSON_SORT_KEYS=False,
        SEED=True,
    )
    if test_config:
        app.config.update(test_config)
        if "DATABASE_PATH" in test_config:
            config.DATABASE_PATH = test_config["DATABASE_PATH"]
        if "VECTOR_DIR" in test_config:
            config.VECTOR_DIR = test_config["VECTOR_DIR"]
    app.json.ensure_ascii = False
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    conn = connect()
    try:
        migrate(conn)
        if app.config.get("SEED", True):
            from .seed import seed_reference_data

            seed_reference_data(conn)
    finally:
        conn.close()

    from .services.vector_store import knowledge_index

    if app.config.get("BUILD_INDEX", True):
        c = connect()
        try:
            knowledge_index.load_or_rebuild(c)
        finally:
            c.close()

    register_error_handlers(app)

    @app.before_request
    def _before():
        db = get_db()
        if request.path.startswith("/api/"):
            load_current_user(db)
            check_csrf(db)

    @app.teardown_appcontext
    def _teardown(_exc):
        db = g.pop("db", None)
        if db is not None:
            if db.in_transaction:
                db.execute("ROLLBACK")
            db.close()

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "microphone=(self), camera=()")
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        origin = request.headers.get("Origin")
        if origin and origin in config.CORS_ORIGINS:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Vary"] = "Origin"
        if config.is_production:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp

    from .blueprints import admin, agent, assistant, auth, customer, system

    for bp in (auth.bp, customer.bp, assistant.bp, agent.bp, admin.bp, system.bp):
        app.register_blueprint(bp)

    @app.route("/api/<path:_unknown>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def _api_404(_unknown):
        return jsonify({"error": {"code": "not_found", "message": "Endpoint not found"}}), 404

    # Serve the built React SPA (frontend/dist) in production.
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.exists():
        @app.route("/", defaults={"path": ""})
        @app.route("/<path:path>")
        def _spa(path):
            candidate = dist / path
            if path and candidate.is_file():
                return send_from_directory(dist, path)
            return send_from_directory(dist, "index.html")

    return app
