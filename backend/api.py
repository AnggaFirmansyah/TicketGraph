"""FastAPI REST API and static frontend host for TicketGraph."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.benchmark import EVAL_PATH, load_or_run_benchmark, run_benchmark
from backend.graph import GRAPH_METADATA, get_engine_mode, resolve_escalated_ticket, run_ticket_graph
from backend.storage import get_run, get_stats, init_db, list_runs, save_run, update_human_resolution

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
PRESET_IDS = ("TKT-001", "TKT-006", "TKT-009", "TKT-014", "TKT-019")


class TriageRequest(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=120)
    subject: str = Field(..., min_length=2, max_length=200)
    body: str = Field(..., min_length=5, max_length=4000)
    ticket_id: str | None = None
    max_retries: int = Field(default=2, ge=0, le=5)


class ResolveRequest(BaseModel):
    approved_response: str = Field(..., min_length=10, max_length=4000)
    human_note: str = Field(default="Reviewed and approved by operator.", max_length=1000)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="TicketGraph API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine_mode": get_engine_mode(),
        "graph": GRAPH_METADATA,
        "stats": get_stats(),
    }


@app.get("/api/presets")
def presets() -> list[dict[str, Any]]:
    tickets = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in tickets}
    labels = {
        "TKT-001": "Clean How-To",
        "TKT-006": "Refund > $50 Trap",
        "TKT-009": "API Key Leak Trap",
        "TKT-014": "P1 Security Incident",
        "TKT-019": "Spam Short-Circuit",
    }
    return [
        {**by_id[pid], "preset_label": labels[pid]}
        for pid in PRESET_IDS
        if pid in by_id
    ]


@app.post("/api/tickets/triage")
def triage_ticket(payload: TriageRequest) -> dict[str, Any]:
    result = run_ticket_graph(
        customer_name=payload.customer_name,
        subject=payload.subject,
        body=payload.body,
        ticket_id=payload.ticket_id,
        max_retries=payload.max_retries,
    )
    save_run(result)
    return result


@app.get("/api/tickets")
def get_tickets(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return list_runs(status=status, limit=limit)


@app.get("/api/tickets/{thread_id}")
def get_ticket_detail(thread_id: str) -> dict[str, Any]:
    record = get_run(thread_id)
    if not record:
        raise HTTPException(status_code=404, detail="Ticket run not found")
    return record


@app.post("/api/tickets/{thread_id}/resolve")
def resolve_ticket(thread_id: str, payload: ResolveRequest) -> dict[str, Any]:
    existing = get_run(thread_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ticket run not found")

    resumed_in_memory = resolve_escalated_ticket(
        thread_id=thread_id,
        approved_response=payload.approved_response,
        human_note=payload.human_note,
    )
    updated = update_human_resolution(
        thread_id=thread_id,
        final_response=payload.approved_response,
        human_note=payload.human_note,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Unable to update ticket")
    updated["checkpointer_resumed"] = resumed_in_memory
    return updated


@app.get("/api/benchmark")
def get_benchmark() -> dict[str, Any]:
    return load_or_run_benchmark()


@app.post("/api/benchmark/run")
def trigger_benchmark() -> dict[str, Any]:
    return run_benchmark()


# Serve built React+Tailwind bundle when present
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/")
def serve_index():
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file))
    return {"message": "TicketGraph API is running. Build frontend/ to serve the React UI at /."}


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found")
    candidate = FRONTEND_DIST / full_path
    if candidate.is_file():
        return FileResponse(str(candidate))
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file))
    raise HTTPException(status_code=404, detail="Not found")
