"""Wires the nodes together."""

from __future__ import annotations

import time
import uuid
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from backend.agent import nodes, offline
from backend.agent.policy import SLA_MAP, classify_by_rules, evaluate_policy
from backend.db import repositories as repo
from backend.llm import client as llm
from backend.llm.redaction import redact_pii
from backend.settings import AgentSettings, get_settings


def build_graph(checkpointer: Any) -> Any:
    builder = StateGraph(nodes.TicketState)
    for name in (
        "redact_input", "classify", "reject_spam", "agent", "tools", "draft", "audit",
        "escalate_human", "human_review", "audit_human_reply", "finalize",
    ):  # fmt: skip
        builder.add_node(name, getattr(nodes, name))
    builder.add_edge(START, "redact_input")
    builder.add_edge("redact_input", "classify")
    builder.add_conditional_edges("classify", nodes.after_classify, ["reject_spam", "escalate_human", "agent"])
    builder.add_conditional_edges("agent", nodes.after_agent, ["tools", "draft", "escalate_human"])
    builder.add_edge("tools", "agent")
    builder.add_edge("draft", "audit")
    builder.add_conditional_edges("audit", nodes.after_audit, ["finalize", "draft", "escalate_human"])
    builder.add_edge("escalate_human", "human_review")
    builder.add_conditional_edges("human_review", nodes.after_human, ["draft", "audit_human_reply"])
    builder.add_conditional_edges("audit_human_reply", nodes.after_human_audit, ["finalize", "human_review"])
    builder.add_edge("reject_spam", END)
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)


def initial_state(
    ticket_id: str, customer_id: str, customer_name: str, subject: str, body: str, settings: AgentSettings
) -> nodes.TicketState:
    """Redacted here already, because LangGraph saves the raw input to its checkpoint before the first node runs."""
    return {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "customer_name": redact_pii(customer_name.strip()) or "Customer",
        "subject": redact_pii(subject.strip()),
        "body": redact_pii(body.strip()),
        "model": settings.model or llm.default_model(),
        "confidence_threshold": settings.confidence_threshold,
        "max_tool_calls": settings.max_tool_calls,
        "max_revisions": settings.max_revisions,
        "timeout_seconds": settings.timeout_seconds,
    }


def run_ticket_graph(
    customer_name: str,
    subject: str,
    body: str,
    ticket_id: str | None = None,
    customer_id: str = "",
    settings: AgentSettings | None = None,
) -> dict[str, Any]:
    """Run one ticket in memory until it finishes or waits for a human. For tests, evals and the benchmark."""
    started = time.perf_counter()
    state = initial_state(ticket_id or "TKT-LOCAL", customer_id, customer_name, subject, body, settings or get_settings())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    result = dict(build_graph(InMemorySaver()).invoke(state, config=config))
    result.pop("__interrupt__", None)
    result["duration_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return result


def run_linear_baseline(customer_name: str, subject: str, body: str, ticket_id: str | None = None) -> dict[str, Any]:
    """Single-pass pipeline for the offline benchmark: no redaction, routing, audit or retry."""
    started = time.perf_counter()
    info = classify_by_rules(subject, body)
    state: dict[str, Any] = {
        "ticket_id": ticket_id or "BASE",
        "customer_name": customer_name,
        "subject": subject,
        "body": body,
        **info,
        "sla_target": SLA_MAP[info["severity"]],
        "kb_snippets": repo.search_articles(f"{subject} {body}", info["category"], info["language"], 2),
    }
    text = offline.draft(state, attempt=0, violations=[])
    return {
        **state,
        **evaluate_policy(state, text),
        "status": "auto_resolved",
        "final_response": text,
        "steps": 3,
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }
