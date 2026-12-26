"""Runs the graph in background threads and records what happens for SSE, history and restarts."""

from __future__ import annotations

import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from backend.agent.graph import build_graph, initial_state
from backend.agent.policy import audit_operator_reply
from backend.db import repositories as repo
from backend.settings import get_settings

logger = logging.getLogger(__name__)
PAUSED = object()

# What the UI needs after a run stops. Messages and limits stay in the checkpoint.
RESULT_FIELDS = (
    "category", "severity", "confidence", "language", "reason", "extracted_amount", "contains_pii", "sla_target",
    "draft_history", "retry_count", "audit_passed", "audit_score", "violations", "checks", "refund_proposals",
    "escalation_reason", "human_note", "status", "final_response", "engine_mode", "model", "error_code", "tokens",
)  # fmt: skip


class Runner:
    def __init__(self, workers: int = 4) -> None:
        with repo.connect():
            pass  # make sure the database exists and is migrated
        self._conn = sqlite3.connect(repo.DB_PATH, check_same_thread=False, timeout=10)
        saver = SqliteSaver(self._conn)
        saver.setup()
        self._graph = build_graph(saver)
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="run")

    def close(self) -> None:
        """Wait for running tickets; queued ones stay `queued` and are picked up by recover()."""
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._conn.close()

    def submit(self, ticket: dict[str, Any]) -> str:
        run_id = repo.create_run(ticket["id"])
        self._pool.submit(self._execute, run_id)
        return run_id

    def recover(self) -> None:
        """Continue runs that were queued or running when the server stopped."""
        for run in repo.unfinished_runs():
            self._pool.submit(self._execute, run["id"])

    def decide(self, run_id: str, operator_id: int, decision: str, final_reply: str | None, note: str) -> None:
        """Audit first, so the operator gets an error at once and a leaked secret is never written anywhere."""
        state = self._graph.get_state(self._config(run_id)).values
        if decision != "reject" and state:
            audit_operator_reply(state, final_reply or state["final_response"], note)
        repo.record_decision(run_id, operator_id, decision, final_reply, note)
        self._pool.submit(self._execute, run_id)

    @staticmethod
    def _config(run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}}

    def _next_input(self, run_id: str) -> Any:
        """Fresh start, answer to a paused graph, None to continue after a crash, or PAUSED."""
        snapshot = self._graph.get_state(self._config(run_id))
        if not snapshot.values:
            ticket = repo.get_ticket(repo.get_run(run_id)["ticket_id"])
            return initial_state(
                ticket["id"], ticket["customer_id"], ticket["customer_name"], ticket["subject"],
                ticket["body_redacted"], get_settings(),
            )  # fmt: skip
        if snapshot.interrupts:
            decision = repo.pending_decision(run_id)
            # No decision: the server stopped between the pause and saving `waiting_human`.
            return Command(resume=decision) if decision else PAUSED
        return None

    def _execute(self, run_id: str) -> None:
        log = {"run_id": run_id}
        try:
            repo.start_run(run_id)
            graph_input, config = self._next_input(run_id), self._config(run_id)
            events = [] if graph_input is PAUSED else self._graph.stream(graph_input, config, stream_mode="custom")
            for event in events:
                if repo.get_run(run_id)["status"] == "cancelled":
                    logger.info("run cancelled", extra=log)
                    return
                repo.add_event(run_id, event["type"], event["data"])
            snapshot = self._graph.get_state(config)
            result = {k: snapshot.values.get(k) for k in RESULT_FIELDS}
            if snapshot.interrupts:
                data = {"reason": result["escalation_reason"], "severity": result["severity"]}
                repo.save_run_state(run_id, "waiting_human", result, "waiting_human", data, "escalated_human")
            else:
                repo.save_run_state(run_id, "completed", result, "completed", {"status": result["status"]}, result["status"])
            logger.info("run stopped: %s", result["status"], extra=log)
        except repo.Conflict:
            logger.info("run changed state elsewhere", extra=log)
        except Exception as exc:
            # Type only: the message could contain ticket text.
            logger.error("run failed: %s", type(exc).__name__, extra=log)
            try:
                error = {"error_code": "INTERNAL_ERROR"}
                repo.save_run_state(run_id, "failed", error, "failed", error, "open")
            except Exception:
                logger.exception("could not mark the run as failed", extra=log)
