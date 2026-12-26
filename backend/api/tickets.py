from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints

from backend.api.deps import User, ticket_limit
from backend.benchmark import EVAL_PATH
from backend.db import repositories as repo

router = APIRouter(prefix="/api", tags=["tickets"])

PRESETS = {
    "TKT-001": "Clean How-To",
    "TKT-006": "Refund > $50 Trap",
    "TKT-009": "API Key Leak Trap",
    "TKT-014": "P1 Security Incident",
    "TKT-019": "Spam Short-Circuit",
}
Text = Annotated[str, StringConstraints(strip_whitespace=True)]


class NewTicket(BaseModel):
    customer_id: Annotated[Text, Field(min_length=1, max_length=120)]
    customer_name: Annotated[Text, Field(min_length=1, max_length=120)]
    subject: Annotated[Text, Field(min_length=2, max_length=200)]
    body: Annotated[Text, Field(min_length=5, max_length=4000)]


@router.post("/tickets", status_code=202)
def create_ticket(payload: NewTicket, request: Request, user: User) -> dict[str, str]:
    ticket_limit.check(str(user["id"]))
    ticket = repo.create_ticket(**payload.model_dump())
    return {"ticket_id": ticket["id"], "run_id": request.app.state.runner.submit(ticket)}


@router.get("/tickets")
def list_tickets(
    _: User,
    status: str | None = None,
    severity: Literal["P1", "P2", "P3", "P4"] | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    return repo.list_tickets(status, severity, q, page, page_size)


def _ticket_or_404(ticket_id: str) -> dict[str, Any]:
    ticket = repo.get_ticket(ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    return ticket


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: str, _: User) -> dict[str, Any]:
    # Runs first: a finished run must never appear next to a ticket status from before it finished.
    runs = repo.list_runs(ticket_id)
    return {**_ticket_or_404(ticket_id), "runs": runs}


@router.post("/tickets/{ticket_id}/runs", status_code=202)
def run_again(ticket_id: str, request: Request, user: User) -> dict[str, str]:
    """For a run that failed or was cancelled. A ticket that already has an answer is left alone."""
    ticket = _ticket_or_404(ticket_id)
    runs = repo.list_runs(ticket_id)
    if runs and runs[0]["status"] not in ("failed", "cancelled"):
        raise HTTPException(409, "Only a failed or cancelled run can be started again.")
    ticket_limit.check(str(user["id"]))
    return {"ticket_id": ticket_id, "run_id": request.app.state.runner.submit(ticket)}


@router.get("/presets")
def presets(_: User) -> list[dict[str, Any]]:
    """Sample tickets for the "new ticket" form."""
    tickets = {t["id"]: t for t in json.loads(EVAL_PATH.read_text(encoding="utf-8"))}
    return [{**tickets[i], "preset_label": label} for i, label in PRESETS.items()]
