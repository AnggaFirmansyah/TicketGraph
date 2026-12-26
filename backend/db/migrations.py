"""Schema upgrades, tracked with PRAGMA user_version. The V1 ticket_runs table is imported once."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.db.models import MIGRATIONS
from backend.db.seed_kb import KB_ARTICLES
from backend.llm.redaction import redact_obj, redact_pii


def migrate(conn: sqlite3.Connection, db_path: Path) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= len(MIGRATIONS):
        return
    has_legacy = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'ticket_runs'").fetchone()
    if has_legacy:
        backup = db_path.with_suffix(".v1-backup.db")
        if not backup.exists():
            with sqlite3.connect(backup) as target:
                conn.backup(target)
            target.close()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Another process may have migrated while we waited for the lock.
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            for statement in script.split(";"):
                if statement.strip():
                    conn.execute(statement)
            if number == 1:
                _seed_kb(conn)
                if has_legacy:
                    _import_ticket_runs(conn)
            conn.execute(f"PRAGMA user_version = {number}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _seed_kb(conn: sqlite3.Connection) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.executemany(
        "INSERT INTO kb_articles VALUES (:id, :title, :category, :language, :body, :now)",
        [{**article, "now": now} for article in KB_ARTICLES],
    )


def _import_ticket_runs(conn: sqlite3.Connection) -> None:
    """One V1 row becomes a ticket, a run, its steps and, if a human resolved it, an approval.

    V1 stored ticket text unmasked, so it is redacted here. The untouched original stays in the backup file.
    Escalated V1 tickets have no saved graph state to resume; their run is `failed` and can be run again.
    """
    rows = conn.execute("SELECT * FROM ticket_runs").fetchall()
    used: set[str] = set()
    for row in rows:
        payload: dict[str, Any] = redact_obj(json.loads(row["payload_json"]))
        ticket_id = row["ticket_id"] or f"TKT-{row['thread_id'][:8].upper()}"
        if ticket_id in used:  # V1 allowed the same ticket_id on several threads
            ticket_id = f"{ticket_id}-{row['thread_id'][:8]}"
        used.add(ticket_id)
        escalated = row["status"] == "escalated_human"
        conn.execute(
            "INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,NULL,?,?)",
            (
                ticket_id,
                f"legacy:{redact_pii(row['customer_name']).lower()}",
                redact_pii(row["customer_name"]),
                redact_pii(row["subject"]),
                redact_pii(row["body"]),
                row["category"],
                row["severity"],
                row["status"],
                row["created_at"],
                row["updated_at"],
            ),
        )
        conn.execute(
            "INSERT INTO runs VALUES (?,?,?,?,NULL,?,0,?,?,?)",
            (
                row["thread_id"],
                ticket_id,
                "failed" if escalated else "completed",
                payload.get("engine_mode"),
                "LEGACY_NOT_RESUMABLE" if escalated else payload.get("error_code"),
                json.dumps(payload),
                row["created_at"],
                row["updated_at"],
            ),
        )
        for seq, step in enumerate(payload.get("trace", []), start=1):
            conn.execute(
                "INSERT INTO run_steps (run_id, seq, node, status, output_redacted, duration_ms) VALUES (?,?,?,?,?,?)",
                (row["thread_id"], seq, step["node"], step["status"], step["summary"], step["duration_ms"]),
            )
        if row["status"] == "human_resolved":
            conn.execute(
                "INSERT INTO approvals (run_id, decision, final_reply, note, created_at) VALUES (?,'approve',?,?,?)",
                (
                    row["thread_id"],
                    redact_pii(row["final_response"] or ""),
                    redact_pii(row["human_note"] or ""),
                    row["updated_at"],
                ),
            )
    imported = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    if imported != len(rows):
        raise RuntimeError(f"ticket_runs import incomplete: {imported} of {len(rows)}")
    conn.execute("DROP TABLE ticket_runs")
