"""Lightweight SQLite persistence for TicketGraph runs and HITL resolutions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "tickets.db"


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ticket_runs (
                thread_id TEXT PRIMARY KEY,
                ticket_id TEXT,
                customer_name TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                category TEXT,
                severity TEXT,
                status TEXT,
                audit_passed INTEGER,
                audit_score INTEGER,
                retry_count INTEGER,
                final_response TEXT,
                escalation_reason TEXT,
                human_note TEXT,
                duration_ms REAL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def save_run(result: dict[str, Any]) -> None:
    init_db()
    now = _now_iso()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO ticket_runs (
                thread_id, ticket_id, customer_name, subject, body,
                category, severity, status, audit_passed, audit_score,
                retry_count, final_response, escalation_reason, human_note,
                duration_ms, payload_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET
                status=excluded.status,
                audit_passed=excluded.audit_passed,
                audit_score=excluded.audit_score,
                retry_count=excluded.retry_count,
                final_response=excluded.final_response,
                escalation_reason=excluded.escalation_reason,
                human_note=excluded.human_note,
                duration_ms=excluded.duration_ms,
                payload_json=excluded.payload_json,
                updated_at=excluded.updated_at
            """,
            (
                result["thread_id"],
                result.get("ticket_id"),
                result.get("customer_name", ""),
                result.get("subject", ""),
                result.get("body", ""),
                result.get("category"),
                result.get("severity"),
                result.get("status"),
                1 if result.get("audit_passed") else 0,
                int(result.get("audit_score", 0)),
                int(result.get("retry_count", 0)),
                result.get("final_response", ""),
                result.get("escalation_reason"),
                result.get("human_note"),
                float(result.get("duration_ms", 0.0)),
                json.dumps(result),
                now,
                now,
            ),
        )
        conn.commit()


def list_runs(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        if status and status != "all":
            rows = conn.execute(
                """
                SELECT payload_json, created_at, updated_at
                FROM ticket_runs
                WHERE status = ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT payload_json, created_at, updated_at
                FROM ticket_runs
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row["payload_json"])
        payload["created_at"] = row["created_at"]
        payload["updated_at"] = row["updated_at"]
        items.append(payload)
    return items


def get_run(thread_id: str) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT payload_json, created_at, updated_at FROM ticket_runs WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
    if not row:
        return None
    payload = json.loads(row["payload_json"])
    payload["created_at"] = row["created_at"]
    payload["updated_at"] = row["updated_at"]
    return payload


def update_human_resolution(
    thread_id: str,
    final_response: str,
    human_note: str,
) -> dict[str, Any] | None:
    record = get_run(thread_id)
    if not record:
        return None

    record["status"] = "human_resolved"
    record["final_response"] = final_response
    record["human_note"] = human_note
    record["audit_passed"] = True
    record.setdefault("trace", []).append(
        {
            "node": "human_resolve",
            "duration_ms": 0.0,
            "summary": f"Operator approved & resolved ticket ({len(human_note)} char note).",
            "status": "ok",
        }
    )
    save_run(record)
    return get_run(thread_id)


def get_stats() -> dict[str, int]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) as cnt FROM ticket_runs GROUP BY status"
        ).fetchall()
    counts = {row["status"]: int(row["cnt"]) for row in rows}
    return {
        "total": sum(counts.values()),
        "auto_resolved": counts.get("auto_resolved", 0),
        "escalated_human": counts.get("escalated_human", 0),
        "human_resolved": counts.get("human_resolved", 0),
        "rejected_spam": counts.get("rejected_spam", 0),
    }
