"""FastAPI app: REST API, live events and the built frontend."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.agent.policy import ReplyRefused
from backend.api import auth, evals, kb, runs, settings, tickets
from backend.db import repositories as repo
from backend.llm import client as llm
from backend.logs import setup_logging
from backend.runner import Runner
from backend.settings import get_settings
from backend.users import ensure_admin

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    app.state.runner = Runner()
    ensure_admin()
    app.state.runner.recover()
    yield
    app.state.runner.close()


app = FastAPI(title="TicketGraph API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Last-Event-ID"],
)


@app.exception_handler(repo.Conflict)
def conflict(_, exc: repo.Conflict) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409)


@app.exception_handler(ReplyRefused)
def reply_refused(_, exc: ReplyRefused) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 422)


@app.get("/api/health")
def health() -> dict[str, Any]:
    """Public, so it says nothing about tickets or users."""
    try:
        model, database = get_settings().model, "ok"
    except Exception:
        model, database = "", "error"
    mode = llm.get_engine_mode()
    offline = mode == llm.LOCAL_MODE
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "llm": "not_configured" if offline else "configured",
        "engine_mode": mode,
        "model": None if offline else model or llm.default_model(),
    }


for module in (auth, tickets, runs, kb, settings, evals):
    app.include_router(module.router)

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/")
def serve_index():
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"message": "TicketGraph API is running. Build frontend/ to serve the UI at /."}


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "API route not found")
    try:
        candidate = (FRONTEND_DIST / full_path).resolve()
    except (OSError, ValueError):  # e.g. a NUL byte
        raise HTTPException(404, "Not found") from None
    if not candidate.is_relative_to(FRONTEND_DIST.resolve()):
        raise HTTPException(404, "Not found")
    if candidate.is_file():
        return FileResponse(candidate)
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    raise HTTPException(404, "Not found")
