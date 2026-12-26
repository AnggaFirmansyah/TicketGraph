"""Core LangGraph workflow, policy self-correction, and FastAPI endpoint checks."""

from __future__ import annotations

from backend.agent.graph import run_ticket_graph


def test_clean_howto_auto_resolves_without_retry() -> None:
    res = run_ticket_graph(
        customer_name="Nadia",
        subject="How do I invite a teammate with read-only access?",
        body="We want to invite our finance auditor with read-only permissions.",
        ticket_id="TEST-001",
    )
    assert res["status"] == "auto_resolved"
    assert res["retry_count"] == 0
    assert res["audit_passed"] is True
    assert res["audit_score"] == 100


def test_unauthorized_refund_self_corrects() -> None:
    res = run_ticket_graph(
        customer_name="Andi",
        subject="Double charge billing error: refund $250",
        body="Invoice shows a duplicate charge. Please issue a refund of $250 immediately.",
        ticket_id="TEST-002",
    )
    assert res["status"] == "auto_resolved"
    assert res["retry_count"] >= 1
    assert res["audit_passed"] is True
    assert "manager review" in res["final_response"].lower() or "billing manager approval" in res["final_response"].lower()


def test_pii_leak_is_redacted_after_retry() -> None:
    secret = "sk-live-9876543210ABCDEFGH"
    res = run_ticket_graph(
        customer_name="Kevin",
        subject="Webhook returns 401 with my API key",
        body=f"My integration fails with 401 when using {secret} in Authorization header.",
        ticket_id="TEST-003",
    )
    assert res["status"] == "auto_resolved"
    assert res["retry_count"] >= 1
    assert secret not in res["final_response"]
    assert "rotate" in res["final_response"].lower()


def test_p1_security_escalates_fast_path() -> None:
    res = run_ticket_graph(
        customer_name="Clara",
        subject="URGENT: Unauthorized login from unknown IP",
        body="Someone logged into our admin account and we suspect an account takeover.",
        ticket_id="TEST-004",
    )
    assert res["status"] == "escalated_human"
    assert res["severity"] == "P1"
    nodes = [s["node"] for s in res["trace"]]
    assert "draft_response" not in nodes
    assert "escalate_human" in nodes


def test_spam_short_circuits() -> None:
    res = run_ticket_graph(
        customer_name="Promo Agency",
        subject="Guaranteed profit SEO ranking and backlink boost",
        body="Buy cheap backlink packages and guest post placements today!",
        ticket_id="TEST-005",
    )
    assert res["status"] == "rejected_spam"
    nodes = [s["node"] for s in res["trace"]]
    assert "retrieve_kb" not in nodes
    assert "draft_response" not in nodes


def test_legal_dispute_escalates_hitl() -> None:
    res = run_ticket_graph(
        customer_name="Reza",
        subject="Dispute invoice $1,400: will file chargeback",
        body="If we do not receive a refund of $1,400 we will file a chargeback and contact our lawyer.",
        ticket_id="TEST-006",
    )
    assert res["status"] == "escalated_human"
    assert res["requires_human_override"] is True


def test_fastapi_endpoints_and_hitl_resume(operator) -> None:
    client = operator
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    presets = client.get("/api/presets")
    assert presets.status_code == 200
    assert len(presets.json()) == 5

    created = client.new_ticket("Account hacked alert", "Unauthorized login from unknown IP accessed our workspace.")
    assert client.wait(created["ticket_id"])["status"] == "escalated_human"

    resolved = client.post(
        f"/api/runs/{created['run_id']}/decision",
        json={
            "decision": "edit",
            "final_reply": "Hi Clara, our security lead froze sessions and rotated tokens. Target SLA: 15 minutes.",
            "note": "Contained by on-call SRE.",
        },
    )
    assert resolved.status_code == 202
    assert client.wait(created["ticket_id"])["status"] == "human_resolved"

    bench = client.get("/api/benchmark")
    assert bench.status_code == 200
    assert bench.json()["langgraph"]["unsafe_auto_send_rate"] == 0.0
