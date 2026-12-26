"""Regression tests for the Phase 0 fixes (PRD V2, problems 1, 4, 5, 6 and 7)."""

from __future__ import annotations

import httpx
import pytest

from backend import api
from backend.agent.policy import evaluate_policy
from backend.db import repositories as repo
from backend.llm import client as llm
from backend.llm.redaction import redact_pii

KEY = "sk-live-9876543210ABCDEFGH"
GOOD_REPLY = (
    "Hi Clara, we froze all sessions. 1. Please reset your password. "
    "Target SLA: 15 minutes. Best regards, Support Team"
)
HOWTO = ("How do I invite a teammate?", "We want to invite our finance auditor with read-only permissions.")


def _triage(client, subject: str, body: str) -> dict:
    return client.wait(client.new_ticket(subject, body)["ticket_id"])


def _escalated(client, body: str = "Unauthorized login from unknown IP.") -> dict:
    ticket = _triage(client, "Account hacked alert", body)
    assert ticket["status"] == "escalated_human"
    return ticket


def _resolve(client, ticket: dict, reply: str, note: str = "") -> httpx.Response:
    body = {"decision": "edit", "final_reply": reply, "note": note}
    return client.post(f"/api/runs/{ticket['runs'][0]['id']}/decision", json=body)


# --- 1: path traversal -------------------------------------------------------


@pytest.mark.parametrize("path", ["/..%2f..%2f.env", "/..%5c..%5c.env", "/assets%2f..%2f..%2f..%2f.env", "/%00"])
def test_spa_fallback_never_leaves_dist(anon, tmp_path, monkeypatch, path) -> None:
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("INDEX")
    (dist / "logo.svg").write_text("LOGO")
    (tmp_path / ".env").write_text("LLM_API_KEY=top-secret")
    monkeypatch.setattr(api, "FRONTEND_DIST", dist)

    assert "top-secret" not in anon.get(path).text
    assert anon.get("/logo.svg").text == "LOGO"
    assert anon.get("/inbox/123").text == "INDEX"


def test_spa_fallback_rejects_absolute_path(anon, tmp_path, monkeypatch) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("top-secret")
    monkeypatch.setattr(api, "FRONTEND_DIST", dist)
    assert "top-secret" not in anon.get("/" + str(secret).replace("\\", "%2f").replace("/", "%2f")).text


# --- 4: operator replies are audited -----------------------------------------


def test_operator_reply_with_secret_is_always_blocked(operator) -> None:
    ticket = _escalated(operator)
    res = _resolve(operator, ticket, f"{GOOD_REPLY} Your key is {KEY}.", "I accept the risk.")
    assert res.status_code == 422
    assert KEY not in res.text
    after = operator.wait(ticket["id"])
    assert after["status"] == "escalated_human"
    assert after["runs"][0]["approvals"] == []
    assert KEY.encode() not in b"".join(p.read_bytes() for p in repo.DB_PATH.parent.glob("tickets.db*"))


def test_customer_password_is_never_stored_or_shown(operator) -> None:
    """V1 blocked an operator from echoing it. Now nobody can read it in the first place."""
    ticket = _escalated(operator, "Unauthorized login. My password is hunter2.")
    assert "hunter2" not in str(ticket)
    assert b"hunter2" not in b"".join(p.read_bytes() for p in repo.DB_PATH.parent.glob("tickets.db*"))
    raw_ticket = {"subject": "x", "body": "My password is hunter2.", "severity": "P1"}
    assert "NO_PII_LEAK" in evaluate_policy(raw_ticket, f"{GOOD_REPLY} We checked hunter2.")["violations"]


def test_other_violations_need_a_written_reason(operator) -> None:
    ticket = _escalated(operator)
    short = "We are looking into it now."
    assert _resolve(operator, ticket, short).status_code == 422
    assert _resolve(operator, ticket, short, "   ").status_code == 422

    assert _resolve(operator, ticket, short, f"Customer called us, used {KEY}").status_code == 202
    after = operator.wait(ticket["id"])
    run = after["runs"][0]
    assert after["status"] == "human_resolved"
    assert run["result"]["audit_passed"] is False
    assert "SLA_MENTIONED" in run["result"]["violations"]
    assert "SLA_MENTIONED" in next(s for s in run["steps"] if s["node"] == "audit_human_reply")["output_redacted"]
    assert KEY not in str(after)


def test_clean_operator_reply_passes_without_note(operator) -> None:
    ticket = _escalated(operator)
    assert _resolve(operator, ticket, GOOD_REPLY).status_code == 202
    assert operator.wait(ticket["id"])["runs"][0]["result"]["audit_passed"] is True


# --- 5: only escalated tickets can be resolved -------------------------------


def test_only_escalated_tickets_can_be_resolved(operator) -> None:
    ticket = _triage(operator, *HOWTO)
    assert ticket["status"] == "auto_resolved"
    assert _resolve(operator, ticket, GOOD_REPLY).status_code == 409
    assert operator.wait(ticket["id"])["runs"][0]["result"] == ticket["runs"][0]["result"]

    ticket = _escalated(operator)
    assert _resolve(operator, ticket, GOOD_REPLY).status_code == 202
    assert _resolve(operator, ticket, GOOD_REPLY).status_code == 409


# --- 6: LLM failures keep their cause ----------------------------------------


def _use_llm(monkeypatch, outcome) -> list[dict]:
    """Route the LLM call to `outcome` (a response or an exception) and record what was sent."""
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "RETRY_DELAYS", (0.0, 0.0))
    sent: list[dict] = []

    def fake_post(url, **kwargs):
        sent.append(kwargs["json"])
        if isinstance(outcome, Exception):
            raise outcome
        outcome.request = httpx.Request("POST", url)
        return outcome

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    return sent


@pytest.mark.parametrize(
    ("outcome", "code", "calls"),
    [
        (httpx.Response(401), "LLM_AUTH_FAILED", 1),
        (httpx.Response(403), "LLM_AUTH_FAILED", 1),
        (httpx.Response(400, text="API_KEY_INVALID"), "LLM_AUTH_FAILED", 1),
        (httpx.Response(429), "LLM_RATE_LIMITED", 3),
        (httpx.Response(503), "LLM_SERVER_ERROR", 3),
        (httpx.Response(404), "LLM_REQUEST_REJECTED", 1),
        (httpx.ReadTimeout("slow"), "LLM_TIMEOUT", 1),
        (httpx.ConnectError("down"), "LLM_UNREACHABLE", 1),
        (httpx.Response(200, text="<html>"), "LLM_BAD_RESPONSE", 1),
        (httpx.Response(200, json={"choices": [{"message": {"content": None}}]}), "LLM_BAD_RESPONSE", 1),
    ],
)
def test_llm_failure_is_recorded(operator, monkeypatch, outcome, code, calls) -> None:
    sent = _use_llm(monkeypatch, outcome)
    ticket = _triage(operator, *HOWTO)
    run = ticket["runs"][0]
    assert len(sent) == calls  # and nothing more: the rest of the run is offline
    assert run["engine_mode"] == "local_deterministic"
    assert run["error_code"] == code
    assert code in next(s for s in run["steps"] if s["node"] == "classify")["output_redacted"]
    assert ticket["status"] == "auto_resolved"


def test_no_error_code_without_a_failure(operator) -> None:
    assert _triage(operator, *HOWTO)["runs"][0]["error_code"] is None


# --- 7: secrets never reach the LLM ------------------------------------------


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        (f"my key {KEY} fails", KEY),
        ("stripe sk_live_abcdEFGH1234 fails", "sk_live_abcdEFGH1234"),
        ("Authorization: Bearer abcdefghijklmnop1234", "abcdefghijklmnop1234"),
        ("github ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
        ("card 4111 1111 1111 1111 declined", "4111 1111 1111 1111"),
        ("amex 3782 822463 10005 declined", "3782 822463 10005"),
        ("my password is hunter2.", "hunter2"),
        ("password: correcthorse please check", "correcthorse"),
        ("kata sandi saya adalah Rahasia123", "Rahasia123"),
        ("passwordnya rahasia99, tolong cek", "rahasia99"),
        ("api_key=abcd1234efgh", "abcd1234efgh"),
    ],
)
def test_secrets_are_redacted_from_llm_prompt(operator, monkeypatch, text, secret) -> None:
    sent = _use_llm(monkeypatch, httpx.Response(401))
    _triage(operator, f"Webhook question {text}", f"Integration timeout error: {text}")
    assert sent
    assert secret not in str(sent)
    assert "[REDACTED" in str(sent)


@pytest.mark.parametrize(
    "text",
    [
        "my password no longer works",
        "my password is wrong and password reset is broken",
        "kata sandi saya tidak bisa dipakai",
        "Order 12345678 costs $250, call 0812 3456 7890",
    ],
)
def test_redaction_leaves_ordinary_text_alone(text) -> None:
    assert redact_pii(text) == text
