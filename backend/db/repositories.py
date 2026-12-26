"""All SQL lives here."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.db.migrations import migrate
from backend.db.models import TRANSITIONS
from backend.llm.redaction import redact_obj, redact_pii

DB_PATH = Path(os.getenv("TICKETGRAPH_DB") or Path(__file__).resolve().parents[2] / "data" / "tickets.db")
_ready: set[Path] = set()


class Conflict(Exception):
    """The row is not in a state that allows this change (HTTP 409)."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A connection inside one transaction: commit on success, roll back on error."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if DB_PATH not in _ready:
            conn.execute("PRAGMA journal_mode = WAL")
            migrate(conn, DB_PATH)
            _ready.add(DB_PATH)
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _rows(sql: str, args: Any = ()) -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, args)]


def _row(sql: str, args: Any = ()) -> dict[str, Any] | None:
    rows = _rows(sql, args)
    return rows[0] if rows else None


# --- users and sessions ------------------------------------------------------


def create_user(email: str, password_hash: str, role: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?) "
            "ON CONFLICT(email) DO UPDATE SET password_hash = excluded.password_hash, role = excluded.role",
            (email.strip().lower(), password_hash, role),
        )
        # A changed password or role must end the sessions opened with the old one.
        conn.execute(
            "DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (email.strip().lower(),)
        )


def count_users() -> int:
    return _rows("SELECT COUNT(*) AS n FROM users")[0]["n"]


def get_user_by_email(email: str) -> dict[str, Any] | None:
    return _row("SELECT * FROM users WHERE email = ?", (email.strip().lower(),))


def create_session(token_hash: str, user_id: int, hours: int) -> None:
    expires = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_iso(),))
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash, user_id, expires))


def get_session_user(token_hash: str) -> dict[str, Any] | None:
    return _row(
        "SELECT u.id, u.email, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?",
        (token_hash, now_iso()),
    )


def delete_session(token_hash: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


# --- tickets -----------------------------------------------------------------


def create_ticket(customer_id: str, customer_name: str, subject: str, body: str) -> dict[str, Any]:
    ticket_id, now = f"TKT-{uuid.uuid4().hex[:8].upper()}", now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO tickets (id, customer_id, customer_name, subject, body_redacted, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                ticket_id,
                customer_id.strip().lower(),
                redact_pii(customer_name.strip()),
                redact_pii(subject.strip()),
                redact_pii(body.strip()),
                now,
                now,
            ),
        )
    return get_ticket(ticket_id)  # type: ignore[return-value]


def get_ticket(ticket_id: str) -> dict[str, Any] | None:
    return _row(
        "SELECT t.*, u.email AS assigned_email FROM tickets t LEFT JOIN users u ON u.id = t.assigned_to WHERE t.id = ?",
        (ticket_id,),
    )


def list_tickets(
    status: str | None = None, severity: str | None = None, q: str | None = None, page: int = 1, page_size: int = 20
) -> dict[str, Any]:
    """`status` matches either the ticket status or the status of its latest run."""
    where, args = ["1=1"], []
    if status:
        where.append("(t.status = ? OR r.status = ?)")
        args += [status, status]
    if severity:
        where.append("t.severity = ?")
        args.append(severity)
    if q:
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q) + "%"
        where.append(
            "(t.id LIKE ? ESCAPE '\\' OR t.subject LIKE ? ESCAPE '\\' OR t.customer_name LIKE ? ESCAPE '\\' "
            "OR t.customer_id LIKE ? ESCAPE '\\' OR t.body_redacted LIKE ? ESCAPE '\\')"
        )
        args += [like] * 5
    source = (
        "FROM tickets t LEFT JOIN runs r ON r.id = "
        "(SELECT id FROM runs WHERE ticket_id = t.id ORDER BY started_at DESC, rowid DESC LIMIT 1) "
        f"WHERE {' AND '.join(where)}"
    )
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {source}", args).fetchone()[0]
        rows = conn.execute(
            f"SELECT t.*, r.id AS run_id, r.status AS run_status, r.error_code {source} "
            "ORDER BY COALESCE(r.status = 'waiting_human', 0) DESC, "
            "COALESCE(t.severity = 'P1' AND r.status NOT IN ('completed', 'cancelled'), 0) DESC, "
            "COALESCE(t.severity = 'P1', 0) DESC, t.created_at DESC LIMIT ? OFFSET ?",
            [*args, page_size, (page - 1) * page_size],
        ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": page_size}


def recent_tickets(customer_id: str, exclude_ticket_id: str, limit: int = 5) -> list[dict[str, Any]]:
    return _rows(
        "SELECT id, subject, category, severity, status, created_at FROM tickets "
        "WHERE customer_id = ? AND id != ? ORDER BY created_at DESC LIMIT ?",
        (customer_id, exclude_ticket_id, limit),
    )


# --- runs --------------------------------------------------------------------


def create_run(ticket_id: str) -> str:
    """Queue a run. A ticket can only have one active run at a time."""
    run_id = str(uuid.uuid4())
    with connect() as conn:
        active = conn.execute(
            "SELECT 1 FROM runs WHERE ticket_id = ? AND status IN ('queued', 'running', 'waiting_human')", (ticket_id,)
        ).fetchone()
        if active:
            raise Conflict("This ticket already has an active run.")
        conn.execute(
            "INSERT INTO runs (id, ticket_id, status, started_at) VALUES (?, ?, 'queued', ?)",
            (run_id, ticket_id, now_iso()),
        )
        conn.execute("UPDATE tickets SET status = 'open', updated_at = ? WHERE id = ?", (now_iso(), ticket_id))
    return run_id


def _load_run(row: dict[str, Any]) -> dict[str, Any]:
    row["result"] = json.loads(row.pop("result_json"))
    return row


def get_run(run_id: str) -> dict[str, Any] | None:
    row = _row("SELECT * FROM runs WHERE id = ?", (run_id,))
    return _load_run(row) if row else None


def list_runs(ticket_id: str) -> list[dict[str, Any]]:
    """Newest first, each with its steps and approvals."""
    runs = [
        _load_run(r)
        for r in _rows("SELECT * FROM runs WHERE ticket_id = ? ORDER BY started_at DESC, rowid DESC", (ticket_id,))
    ]
    for run in runs:
        run["steps"] = _rows("SELECT * FROM run_steps WHERE run_id = ? ORDER BY seq", (run["id"],))
        run["approvals"] = _rows(
            "SELECT a.*, u.email AS operator_email FROM approvals a LEFT JOIN users u ON u.id = a.operator_id "
            "WHERE run_id = ? ORDER BY a.id",
            (run["id"],),
        )
    return runs


def unfinished_runs() -> list[dict[str, Any]]:
    return [_load_run(r) for r in _rows("SELECT * FROM runs WHERE status IN ('queued', 'running')")]


def _transition(conn: sqlite3.Connection, run_id: str, status: str) -> None:
    allowed = TRANSITIONS[status]
    marks = ",".join("?" * len(allowed))
    finished = now_iso() if status in ("completed", "failed", "cancelled") else None
    cur = conn.execute(
        f"UPDATE runs SET status = ?, finished_at = ? WHERE id = ? AND status IN ({marks})",
        (status, finished, run_id, *allowed),
    )
    if cur.rowcount != 1:
        row = conn.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
        raise Conflict(f"A run that is {row['status'] if row else 'missing'} cannot become {status}.")


def _add_event(conn: sqlite3.Connection, run_id: str, type_: str, data: dict[str, Any]) -> None:
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM run_events WHERE run_id = ?", (run_id,)).fetchone()[0]
    data = redact_obj(data)
    conn.execute(
        "INSERT INTO run_events VALUES (?,?,?,?,?)", (run_id, seq, type_, json.dumps(data, default=str), now_iso())
    )
    if type_ in ("step_finished", "tool_result"):
        conn.execute(
            "INSERT INTO run_steps (run_id, seq, node, tool, status, input_redacted, output_redacted, duration_ms) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                run_id,
                seq,
                data["node"],
                data.get("tool"),
                data["status"],
                json.dumps(data["input"]) if data.get("input") is not None else None,
                data["summary"],
                data["duration_ms"],
            ),
        )


def start_run(run_id: str) -> None:
    with connect() as conn:
        _transition(conn, run_id, "running")


def add_event(run_id: str, type_: str, data: dict[str, Any]) -> None:
    with connect() as conn:
        _add_event(conn, run_id, type_, data)


def save_run_state(
    run_id: str, status: str, result: dict[str, Any], event: str, event_data: dict[str, Any], ticket_status: str
) -> None:
    """Pause or finish a run: run, ticket and event change together or not at all."""
    with connect() as conn:
        _transition(conn, run_id, status)
        conn.execute(
            "UPDATE runs SET engine_mode = ?, model = ?, error_code = ?, tokens = ?, result_json = ? WHERE id = ?",
            (
                result.get("engine_mode"),
                result.get("model"),
                result.get("error_code"),
                int(result.get("tokens") or 0),
                json.dumps(redact_obj(result)),
                run_id,
            ),
        )
        conn.execute(
            "UPDATE tickets SET status = ?, category = COALESCE(?, category), severity = COALESCE(?, severity), "
            "updated_at = ? WHERE id = (SELECT ticket_id FROM runs WHERE id = ?)",
            (ticket_status, result.get("category"), result.get("severity"), now_iso(), run_id),
        )
        _add_event(conn, run_id, event, event_data)


def cancel_run(run_id: str) -> None:
    with connect() as conn:
        _transition(conn, run_id, "cancelled")
        conn.execute("UPDATE runs SET error_code = 'CANCELLED' WHERE id = ?", (run_id,))
        conn.execute(
            "UPDATE tickets SET status = 'open', updated_at = ? WHERE id = (SELECT ticket_id FROM runs WHERE id = ?)",
            (now_iso(), run_id),
        )
        _add_event(conn, run_id, "failed", {"error_code": "CANCELLED"})


def record_decision(run_id: str, operator_id: int, decision: str, final_reply: str | None, note: str) -> None:
    """Claim a waiting run for one decision. A second click finds it `running` and gets a Conflict."""
    with connect() as conn:
        row = conn.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row or row["status"] != "waiting_human":
            raise Conflict("Only a run that is waiting for a human can be decided.")
        _transition(conn, run_id, "running")
        conn.execute(
            "INSERT INTO approvals (run_id, operator_id, decision, final_reply, note, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, operator_id, decision, final_reply, redact_pii(note), now_iso()),
        )
        conn.execute(
            "UPDATE tickets SET assigned_to = ?, updated_at = ? WHERE id = (SELECT ticket_id FROM runs WHERE id = ?)",
            (operator_id, now_iso(), run_id),
        )


def pending_decision(run_id: str) -> dict[str, Any] | None:
    """The decision that answers the current pause. Each recorded pause gets exactly one."""
    return _row(
        "SELECT decision, final_reply, note FROM approvals WHERE run_id = :id AND "
        "(SELECT COUNT(*) FROM approvals WHERE run_id = :id) = "
        "(SELECT COUNT(*) FROM run_events WHERE run_id = :id AND type = 'waiting_human') ORDER BY id DESC LIMIT 1",
        {"id": run_id},
    )


def list_events(run_id: str, after: int = 0) -> list[dict[str, Any]]:
    rows = _rows("SELECT * FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq", (run_id, after))
    return [
        {"seq": r["seq"], "type": r["type"], "at": r["created_at"], "data": json.loads(r["data_json"])} for r in rows
    ]


# --- knowledge base ----------------------------------------------------------

STOPWORDS = frozenset(
    "a an and are as at be by can do for from have how i in is it my not of on or our that the this to we what when "
    "with you your ada apa atau bisa dan dari di ini itu kami ke mau saya tidak untuk yang dengan tolong sudah".split()
)


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9-]+", text.lower())) - STOPWORDS


def list_articles() -> list[dict[str, Any]]:
    return _rows("SELECT * FROM kb_articles ORDER BY id")


def save_article(article: dict[str, str]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO kb_articles VALUES (:id, :title, :category, :language, :body, :now) ON CONFLICT(id) DO UPDATE "
            "SET title = :title, category = :category, language = :language, body = :body, updated_at = :now",
            {**article, "now": now_iso()},
        )


def delete_article(article_id: str) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM kb_articles WHERE id = ?", (article_id,)).rowcount == 1


def search_articles(
    query: str, category: str | None = None, language: str | None = None, limit: int = 3
) -> list[dict[str, Any]]:
    """Token overlap; title matches count double, category and language break ties.

    ponytail: scans every article. Move to SQLite FTS5 when the knowledge base reaches thousands.
    """
    tokens = _tokenize(query)
    scored = []
    for a in list_articles():
        overlap = 2 * len(tokens & _tokenize(a["title"])) + len(tokens & _tokenize(a["body"]))
        if not overlap:
            continue
        score = overlap + 3 * (a["category"] == category) + 2 * (a["language"] == language)
        lines = [line.strip() for line in a["body"].splitlines() if line.strip()]
        steps = [re.sub(r"^(?:\d+[.)]|-)\s+", "", line) for line in lines if re.match(r"(?:\d+[.)]|-)\s+", line)]
        summary = " ".join(line for line in lines if not re.match(r"(?:\d+[.)]|-)\s+", line))
        scored.append((score, {"id": a["id"], "title": a["title"], "summary": summary, "steps": steps}))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [article for _, article in scored[:limit]]


# --- settings and metrics ----------------------------------------------------


def load_settings() -> dict[str, Any]:
    return {r["key"]: json.loads(r["value_json"]) for r in _rows("SELECT * FROM settings")}


def save_settings(values: dict[str, Any]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            [(k, json.dumps(v)) for k, v in values.items()],
        )


def metrics() -> dict[str, Any]:
    """Aggregates only, no ticket text."""
    return {
        "ticket_status": _rows("SELECT status, COUNT(*) AS count FROM tickets GROUP BY status"),
        "severity": _rows(
            "SELECT COALESCE(severity, 'unknown') AS severity, COUNT(*) AS count FROM tickets GROUP BY 1"
        ),
        "run_status": _rows("SELECT status, COUNT(*) AS count FROM runs GROUP BY status"),
        "errors": _rows(
            "SELECT error_code, COUNT(*) AS count FROM runs WHERE error_code IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
        ),
        "engine": _rows(
            "SELECT COALESCE(engine_mode, 'unknown') AS engine_mode, COUNT(*) AS runs, SUM(tokens) AS tokens "
            "FROM runs GROUP BY 1"
        ),
        "steps": _rows(
            "SELECT node, COALESCE(tool, '') AS tool, COUNT(*) AS calls, ROUND(AVG(duration_ms), 1) AS avg_ms, "
            "ROUND(MAX(duration_ms), 1) AS max_ms, SUM(status = 'error') AS errors FROM run_steps GROUP BY 1, 2"
        ),
        "per_day": _rows("SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS tickets FROM tickets GROUP BY 1"),
    }
