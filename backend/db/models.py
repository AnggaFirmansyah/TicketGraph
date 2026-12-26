"""SQLite schema. Append to MIGRATIONS, never edit an entry that has shipped."""

from __future__ import annotations

RUN_STATUSES = ("queued", "running", "waiting_human", "completed", "failed", "cancelled")

# new status -> statuses it may come from. Anything else is a 409.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "running": ("queued", "running", "waiting_human"),  # running -> running: resumed after a restart
    "waiting_human": ("running",),
    "completed": ("running",),
    "failed": ("queued", "running"),
    "cancelled": ("queued", "running", "waiting_human"),
}

V1 = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('operator', 'admin'))
);
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
CREATE TABLE tickets (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    subject TEXT NOT NULL,
    body_redacted TEXT NOT NULL,
    category TEXT,
    severity TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    assigned_to INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX tickets_customer ON tickets(customer_id, created_at);
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES tickets(id),
    status TEXT NOT NULL CHECK (status IN ('queued','running','waiting_human','completed','failed','cancelled')),
    engine_mode TEXT,
    model TEXT,
    error_code TEXT,
    tokens INTEGER NOT NULL DEFAULT 0,
    result_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX runs_ticket ON runs(ticket_id, started_at);
CREATE TABLE run_steps (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    seq INTEGER NOT NULL,
    node TEXT NOT NULL,
    tool TEXT,
    status TEXT NOT NULL,
    input_redacted TEXT,
    output_redacted TEXT,
    duration_ms REAL NOT NULL DEFAULT 0
);
CREATE INDEX run_steps_run ON run_steps(run_id, seq);
CREATE TABLE run_events (
    run_id TEXT NOT NULL REFERENCES runs(id),
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE approvals (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    operator_id INTEGER REFERENCES users(id),
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'edit', 'reject')),
    final_reply TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE kb_articles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    language TEXT NOT NULL,
    body TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
"""

MIGRATIONS = [V1]
