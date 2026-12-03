"""FastAPI application entry point.

Run:  uvicorn app.main:app --reload --port 8000
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .auth import ensure_default_admin, using_default_credentials
from .config import config
from .db import connect, init_db
from .routers import admin, customer
from .seed import seed_demo_conversations, seed_knowledge_base
from .services.llm import llm_available
from .services.speech import stt_provider, tts_provider
from .services.vector_store import knowledge_index


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    conn = connect()
    try:
        ensure_default_admin(conn)
        seed_knowledge_base(conn)
        if config.SEED_DEMO_DATA and conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0:
            seed_demo_conversations(conn)
    finally:
        conn.close()
    pw = config.ADMIN_PASSWORD if using_default_credentials() else "(set in backend/.env)"
    print(
        "\n  VoiceDesk AI backend ready\n"
        "  Customer page : http://localhost:5173/\n"
        "  Admin portal  : http://localhost:5173/admin\n"
        f"  Admin login   : {config.ADMIN_USERNAME} / {pw}\n"
        "  API docs      : http://127.0.0.1:8000/docs\n",
        flush=True,
    )
    yield


app = FastAPI(title="AI Voice Agent for Intelligent Customer Support", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-TTS-Provider"],
)
app.include_router(customer.router)
app.include_router(admin.auth_router)
app.include_router(admin.router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "providers": {
            "llm": "openai" if llm_available() else "local",
            "stt": stt_provider() or "browser",
            "tts": tts_provider() or "browser",
        },
        "vector_index": knowledge_index.status(),
    }


# Serve the built React app (frontend/dist) in production, if present.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = _dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
