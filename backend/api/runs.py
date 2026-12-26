from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from backend.api.deps import User
from backend.db import repositories as repo

router = APIRouter(prefix="/api/runs", tags=["runs"])
POLL_SECONDS = 0.3
HEARTBEAT_SECONDS = 15


class Decision(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    final_reply: str | None = Field(default=None, min_length=10, max_length=4000)
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _complete(self) -> Decision:
        if self.decision == "edit" and not (self.final_reply or "").strip():
            raise ValueError("An edited decision needs final_reply.")
        if self.decision == "reject" and not self.note.strip():
            raise ValueError("Write a note so the agent knows what to change.")
        if self.decision != "edit":
            self.final_reply = None
        return self


def _run_or_404(run_id: str) -> dict:
    run = repo.get_run(run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


@router.get("/{run_id}/events")
async def events(
    run_id: str,
    request: Request,
    _: User,
    last_event_id: Annotated[int, Header()] = 0,
    after: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    """Every step so far, then live ones. Closes when the run ends; stays open while a human decides."""
    await run_in_threadpool(_run_or_404, run_id)

    async def stream() -> AsyncIterator[str]:
        seq, idle = max(last_event_id, after), 0.0
        while not await request.is_disconnected():
            # Read the status first: events written before a final status are then always sent.
            run = await run_in_threadpool(repo.get_run, run_id)
            new = await run_in_threadpool(repo.list_events, run_id, seq)
            for event in new:
                seq = event["seq"]
                data = json.dumps({**event["data"], "seq": seq, "at": event["at"]}, ensure_ascii=False)
                yield f"id: {seq}\nevent: {event['type']}\ndata: {data}\n\n"
            if run["status"] in ("completed", "failed", "cancelled"):
                return
            idle = 0.0 if new else idle + POLL_SECONDS
            if idle >= HEARTBEAT_SECONDS:
                idle = 0.0
                yield ": keep-alive\n\n"
            await asyncio.sleep(POLL_SECONDS)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)


@router.post("/{run_id}/cancel")
def cancel(run_id: str, _: User) -> dict[str, str]:
    _run_or_404(run_id)
    repo.cancel_run(run_id)
    return {"run_id": run_id, "status": "cancelled"}


@router.post("/{run_id}/decision", status_code=202)
def decide(run_id: str, payload: Decision, request: Request, user: User) -> dict[str, str]:
    if _run_or_404(run_id)["status"] != "waiting_human":
        raise HTTPException(409, "Only a run that is waiting for a human can be decided.")
    request.app.state.runner.decide(run_id, user["id"], payload.decision, payload.final_reply, payload.note)
    return {"run_id": run_id, "status": "running"}
