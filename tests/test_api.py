"""Phase 2: login, roles, live events, run states, restart and migration."""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time

import httpx
import pytest

from backend import runner as runner_module
from backend import users
from backend.agent import nodes
from backend.db import repositories as repo
from backend.logs import JsonFormatter
from backend.runner import Runner
from tests.conftest import PASSWORD

HOWTO = ("How do I invite a teammate?", "We want to invite our finance auditor with read-only permissions.")
HACKED = ("Account hacked", "Unauthorized login from unknown IP.")
REPLY = "Hi Andi, we froze all sessions. 1. Please reset your password. Target SLA: 15 minutes. Best regards, Support Team"


def events(client, run_id: str, after: int = 0) -> list[dict]:
    text = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(after)}).text
    found = re.findall(r"id: (\d+)\nevent: (\w+)\ndata: (.+)\n\n", text)
    return [{"seq": int(seq), "type": type_, "data": json.loads(data)} for seq, type_, data in found]


# --- login and roles ---------------------------------------------------------


def test_everything_but_health_needs_a_login(anon) -> None:
    assert anon.get("/api/health").json()["database"] == "ok"
    open_paths = {"/api/health", "/api/auth/login", "/api/auth/logout"}
    checked = 0
    for path, methods in anon.get("/openapi.json").json()["paths"].items():
        if not path.startswith("/api") or path in open_paths:
            continue
        for method in methods:
            body = {} if method in ("post", "put") else None
            assert anon.request(method, re.sub(r"{\w+}", "x", path), json=body).status_code == 401, (method, path)
            checked += 1
    assert checked > 15


def test_operator_cannot_use_admin_endpoints(operator) -> None:
    article = {"title": "New", "category": "bug", "language": "en", "body": "Some text here"}
    for method, path, body in (
        ("get", "/api/settings", None),
        ("put", "/api/settings", {"confidence_threshold": 0}),
        ("post", "/api/settings/test", None),
        ("post", "/api/kb", {**article, "id": "KB-X"}),
        ("put", "/api/kb/KB-BUG-01", article),
        ("delete", "/api/kb/KB-BUG-01", None),
        ("post", "/api/evals/run", None),
        ("post", "/api/benchmark/run", None),
    ):
        assert operator.request(method, path, json=body).status_code == 403, (method, path)
    assert repo.load_settings() == {}


def test_session_cookie_and_logout(anon) -> None:
    bad = anon.post("/api/auth/login", json={"email": "admin@ticketgraph.local", "password": "wrong"})
    assert bad.status_code == 401
    res = anon.post("/api/auth/login", json={"email": "admin@ticketgraph.local", "password": PASSWORD})
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = anon.cookies["tg_session"]
    assert anon.get("/api/auth/me").json()["role"] == "admin"
    anon.post("/api/auth/logout")
    assert anon.get("/api/auth/me", headers={"Cookie": f"tg_session={token}"}).status_code == 401
    assert PASSWORD not in str(repo.get_user_by_email("admin@ticketgraph.local"))


def test_login_is_rate_limited(anon) -> None:
    attempt = {"email": "a@b.c", "password": "x"}
    codes = [anon.post("/api/auth/login", json=attempt).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_cors_only_allows_listed_origins(anon) -> None:
    res = anon.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers


# --- runs and events ---------------------------------------------------------


def test_reconnecting_browser_gets_every_step(operator) -> None:
    run_id = operator.new_ticket(*HOWTO)["run_id"]
    everything = events(operator, run_id)
    assert [e["seq"] for e in everything] == list(range(1, len(everything) + 1))
    assert everything[-1]["type"] == "completed"
    assert {"step_started", "step_finished", "tool_called", "tool_result"} <= {e["type"] for e in everything}
    for cut in (1, 5, len(everything) - 1):
        assert everything[:cut] + events(operator, run_id, after=cut) == everything


def test_rejected_draft_names_the_rule(operator) -> None:
    run_id = operator.new_ticket("Refund $250", "Invoice shows a duplicate charge, please refund $250.")["run_id"]
    rejected = next(e for e in events(operator, run_id) if e["type"] == "draft_rejected")
    assert rejected["data"]["violations"] == ["NO_UNAUTHORIZED_REFUND"]


def test_events_are_live(operator, monkeypatch) -> None:
    """The first step is visible while a later node is still working."""
    release = []
    original = nodes.classify_by_rules

    def slow(*args):
        while not release:
            time.sleep(0.01)
        return original(*args)

    monkeypatch.setattr(nodes, "classify_by_rules", slow)
    created = operator.new_ticket(*HOWTO)
    seen: list[dict] = []
    for _ in range(300):
        seen = repo.list_events(created["run_id"])
        if len(seen) >= 3:
            break
        time.sleep(0.01)
    release.append(True)
    assert [(e["type"], e["data"]["node"]) for e in seen] == [
        ("step_started", "redact_input"),
        ("step_finished", "redact_input"),
        ("step_started", "classify"),
    ]
    operator.wait(created["ticket_id"])


def test_cancel_and_run_again(operator, monkeypatch) -> None:
    release = []
    original = nodes.classify_by_rules
    monkeypatch.setattr(nodes, "classify_by_rules", lambda *a: [time.sleep(0.01) for _ in iter(lambda: bool(release), True)] and None or original(*a))
    created = operator.new_ticket(*HOWTO)
    assert operator.post(f"/api/runs/{created['run_id']}/cancel").json()["status"] == "cancelled"
    assert operator.post(f"/api/runs/{created['run_id']}/cancel").status_code == 409
    release.append(True)
    assert events(operator, created["run_id"])[-1]["data"]["error_code"] == "CANCELLED"

    again = operator.post(f"/api/tickets/{created['ticket_id']}/runs")
    assert again.status_code == 202
    ticket = operator.wait(created["ticket_id"])
    assert ticket["status"] == "auto_resolved"
    assert [r["status"] for r in ticket["runs"]] == ["completed", "cancelled"]
    assert operator.post(f"/api/tickets/{created['ticket_id']}/runs").status_code == 409


def test_reject_makes_the_agent_rewrite_and_ask_again(operator) -> None:
    created = operator.new_ticket(*HACKED)
    operator.wait(created["ticket_id"])
    url = f"/api/runs/{created['run_id']}/decision"
    assert operator.post(url, json={"decision": "reject"}).status_code == 422
    assert operator.post(url, json={"decision": "reject", "note": "Be more specific"}).status_code == 202
    ticket = operator.wait(created["ticket_id"])
    run = ticket["runs"][0]
    assert run["status"] == "waiting_human" and len(run["result"]["draft_history"]) == 1
    assert operator.post(url, json={"decision": "approve"}).status_code == 202
    ticket = operator.wait(created["ticket_id"])
    assert ticket["status"] == "human_resolved"
    assert ticket["assigned_email"] == "operator@example.com"
    assert [a["decision"] for a in ticket["runs"][0]["approvals"]] == ["reject", "approve"]


def test_failed_run_is_visible_and_can_be_repeated(operator, monkeypatch) -> None:
    def broken(*_):
        raise RuntimeError("secret detail")

    with monkeypatch.context() as patch:
        patch.setattr(nodes, "classify_by_rules", broken)
        created = operator.new_ticket(*HOWTO)
        ticket = operator.wait(created["ticket_id"])
    assert (ticket["runs"][0]["status"], ticket["runs"][0]["error_code"]) == ("failed", "INTERNAL_ERROR")
    assert "secret detail" not in str(ticket)
    operator.post(f"/api/tickets/{created['ticket_id']}/runs")
    assert operator.wait(created["ticket_id"])["status"] == "auto_resolved"


def test_list_filters_and_order(operator) -> None:
    first = operator.new_ticket(*HACKED)["ticket_id"]
    second = operator.new_ticket(*HOWTO)["ticket_id"]
    operator.wait(first), operator.wait(second)
    listed = operator.get("/api/tickets").json()
    assert [t["id"] for t in listed["items"]] == [first, second]
    assert operator.get("/api/tickets?status=waiting_human").json()["total"] == 1
    assert operator.get("/api/tickets?severity=P4").json()["items"][0]["id"] == second
    assert operator.get("/api/tickets", params={"q": "teammate"}).json()["total"] == 1
    assert operator.get("/api/tickets", params={"q": "%"}).json()["total"] == 0
    page = operator.get("/api/tickets?page=2&page_size=1").json()
    assert (page["total"], page["items"][0]["id"]) == (2, second)


# --- knowledge base and settings ---------------------------------------------


def test_admin_edits_articles_and_the_agent_finds_them(admin) -> None:
    article = {"title": "Zebra mode", "category": "how_to", "language": "en", "body": "Zebra mode paints stripes.\n1. Open Labs."}
    assert admin.post("/api/kb", json={**article, "id": "KB-ZEBRA"}).status_code == 201
    assert admin.post("/api/kb", json={**article, "id": "KB-ZEBRA"}).status_code == 409
    found = admin.get("/api/kb/search", params={"q": "zebra"}).json()[0]
    assert (found["summary"], found["steps"]) == ("Zebra mode paints stripes.", ["Open Labs."])
    leak = {**article, "body": "Use sk-live-9876543210ABCDEFGH for this"}
    assert admin.put("/api/kb/KB-ZEBRA", json=leak).status_code == 422
    assert admin.delete("/api/kb/KB-ZEBRA").status_code == 204
    assert admin.get("/api/kb/search", params={"q": "zebra"}).json() == []


def test_settings_apply_and_never_show_the_key(admin, monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "very-private-key")
    assert admin.put("/api/settings", json={"max_tool_calls": 99}).status_code == 422
    saved = admin.put("/api/settings", json={"confidence_threshold": 0.95, "model": "m1"})
    assert saved.json()["confidence_threshold"] == 0.95
    assert "very-private-key" not in saved.text + admin.get("/api/settings").text + admin.get("/api/health").text
    monkeypatch.delenv("LLM_API_KEY")
    assert admin.wait(admin.new_ticket(*HOWTO)["ticket_id"])["status"] == "escalated_human"  # rules are 0.9 sure


# --- restart -----------------------------------------------------------------


def test_queued_and_paused_runs_survive_a_new_process_state(monkeypatch) -> None:
    users.set_user("op@example.com", PASSWORD, "operator")
    operator_id = repo.get_user_by_email("op@example.com")["id"]
    ticket = repo.create_ticket("a@example.com", "Andi", *HACKED)

    first = Runner()
    run_id = first.submit(ticket)
    first.close()
    assert repo.get_run(run_id)["status"] in ("waiting_human", "queued")

    second = Runner()
    second.recover()
    second.close()
    assert repo.get_run(run_id)["status"] == "waiting_human"

    # The decision is stored, then the server dies before the graph continues.
    third = Runner()
    monkeypatch.setattr(third._pool, "submit", lambda *a: None)
    third.decide(run_id, operator_id, "edit", REPLY, "")
    third.close()
    assert repo.get_run(run_id)["status"] == "running"

    fourth = Runner()
    fourth.recover()
    fourth.close()
    run = repo.get_run(run_id)
    assert (run["status"], run["result"]["final_response"]) == ("completed", REPLY)


def test_pause_that_was_not_saved_does_not_replay_a_decision(monkeypatch) -> None:
    ticket = repo.create_ticket("a@example.com", "Andi", *HACKED)
    with monkeypatch.context() as patch:
        patch.setattr(runner_module.repo, "save_run_state", lambda *a: (_ for _ in ()).throw(repo.Conflict("died")))
        first = Runner()
        run_id = first.submit(ticket)
        first._pool.shutdown(wait=True)
        first._conn.close()
    assert repo.get_run(run_id)["status"] == "running"
    second = Runner()
    second.recover()
    second.close()
    assert repo.get_run(run_id)["status"] == "waiting_human"


def _serve(db, port: int) -> subprocess.Popen:
    env = {**os.environ, "TICKETGRAPH_DB": str(db), "ADMIN_PASSWORD": PASSWORD, "LLM_PROVIDER": "none"}
    args = [sys.executable, "-m", "uvicorn", "backend.api:app", "--port", str(port), "--log-level", "critical"]
    process = subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1).status_code == 200:
                return process
        except httpx.HTTPError:
            time.sleep(0.1)
    process.kill()
    raise AssertionError("server did not start")


def test_waiting_ticket_continues_after_the_server_is_killed(tmp_path) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    login = {"email": "admin@ticketgraph.local", "password": PASSWORD}
    base = f"http://127.0.0.1:{port}"

    def until(client: httpx.Client, ticket_id: str, status: str) -> None:
        for _ in range(100):
            if client.get(f"/api/tickets/{ticket_id}").json()["runs"][0]["status"] == status:
                return
            time.sleep(0.1)
        raise AssertionError(f"never became {status}")

    server = _serve(tmp_path / "live.db", port)
    try:
        with httpx.Client(base_url=base) as client:
            client.post("/api/auth/login", json=login)
            body = {"customer_id": "a@b.c", "customer_name": "Andi", "subject": HACKED[0], "body": HACKED[1]}
            created = client.post("/api/tickets", json=body).json()
            until(client, created["ticket_id"], "waiting_human")
    finally:
        server.kill()
        server.wait()

    server = _serve(tmp_path / "live.db", port)
    try:
        with httpx.Client(base_url=base) as client:
            client.post("/api/auth/login", json=login)
            decision = {"decision": "edit", "final_reply": REPLY}
            assert client.post(f"/api/runs/{created['run_id']}/decision", json=decision).status_code == 202
            until(client, created["ticket_id"], "completed")
            assert client.get(f"/api/tickets/{created['ticket_id']}").json()["status"] == "human_resolved"
    finally:
        server.kill()
        server.wait()


# --- migration and logs ------------------------------------------------------


def test_v1_database_is_migrated_without_losing_rows() -> None:
    key = "sk-live-9876543210ABCDEFGH"
    old = sqlite3.connect(repo.DB_PATH)
    old.execute(
        "CREATE TABLE ticket_runs (thread_id TEXT PRIMARY KEY, ticket_id TEXT, customer_name TEXT, subject TEXT, body TEXT,"
        " category TEXT, severity TEXT, status TEXT, audit_passed INTEGER, audit_score INTEGER, retry_count INTEGER,"
        " final_response TEXT, escalation_reason TEXT, human_note TEXT, duration_ms REAL, payload_json TEXT,"
        " created_at TEXT, updated_at TEXT)"
    )
    trace = [{"node": "intake_classify", "status": "ok", "summary": "s", "duration_ms": 1.5}]
    for thread, status in (("t1", "auto_resolved"), ("t2", "human_resolved"), ("t3", "escalated_human")):
        payload = json.dumps({"status": status, "final_response": "Bye", "trace": trace, "body": f"key {key}"})
        old.execute(
            "INSERT INTO ticket_runs VALUES (?,'SAME-ID','Nadia','Subject',?,'bug','P3',?,1,100,0,'Bye',NULL,'note',2.0,?,"
            "'2026-01-01','2026-01-02')",
            (thread, f"key {key}", status, payload),
        )
    old.commit()
    old.close()

    listed = repo.list_tickets()
    assert listed["total"] == 3
    assert {t["id"] for t in listed["items"]} == {"SAME-ID", "SAME-ID-t2", "SAME-ID-t3"}
    assert all(t["created_at"] == "2026-01-01" and key not in str(t) for t in listed["items"])
    human = repo.list_runs("SAME-ID-t2")[0]
    assert human["steps"][0]["node"] == "intake_classify"
    assert (human["approvals"][0]["final_reply"], human["approvals"][0]["note"]) == ("Bye", "note")
    waiting = repo.list_runs("SAME-ID-t3")[0]
    assert (waiting["status"], waiting["error_code"]) == ("failed", "LEGACY_NOT_RESUMABLE")
    backup = sqlite3.connect(repo.DB_PATH.with_suffix(".v1-backup.db"))
    assert backup.execute("SELECT COUNT(*) FROM ticket_runs").fetchone()[0] == 3
    backup.close()


@pytest.mark.parametrize("extra", [{}, {"run_id": "r1"}])
def test_logs_are_json_without_secrets(extra) -> None:
    import logging

    record = logging.LogRecord("backend.x", logging.INFO, "", 0, "key %s", ("sk-live-9876543210ABCDEFGH",), None)
    record.__dict__.update(extra)
    line = json.loads(JsonFormatter().format(record))
    assert "sk-live" not in line["message"] and line.get("run_id") == extra.get("run_id")
