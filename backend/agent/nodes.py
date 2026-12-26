"""One function per graph node. Each returns the state fields it changed."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from functools import wraps
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.types import interrupt
from pydantic import ValidationError

from backend.agent import offline, prompts
from backend.agent.policy import (
    SLA_MAP,
    SLA_MAP_ID,
    Classification,
    ReplyRefused,
    audit_operator_reply,
    classify_by_rules,
    evaluate_policy,
    merge_classification,
)
from backend.agent.tools import TOOL_SPECS, TOOLS, ToolContext, run_tool
from backend.llm import client as llm
from backend.llm.errors import LLMError
from backend.llm.redaction import REDACTION_MARKER_RE, redact_pii

HANDOFF = "HANDOFF:"


class TicketState(TypedDict, total=False):
    # input
    ticket_id: str
    customer_id: str
    customer_name: str
    subject: str
    body: str
    model: str
    confidence_threshold: float
    max_tool_calls: int
    max_revisions: int
    timeout_seconds: float
    # classification
    category: str
    severity: str
    confidence: float
    language: str
    reason: str
    requires_human_override: bool
    extracted_amount: float
    contains_pii: bool
    sla_target: str
    # agent loop
    messages: list[dict[str, Any]]
    pending_calls: list[dict[str, str]]
    tool_results: list[dict[str, Any]]
    agent_text: str
    refund_proposals: list[dict[str, Any]]
    # draft and audit
    draft_response: str
    draft_history: list[dict[str, Any]]
    retry_count: int
    audit_passed: bool
    audit_score: int
    violations: list[str]
    checks: list[dict[str, Any]]
    # human
    escalation_reason: str | None
    decision: dict[str, Any] | None
    operator_note: str
    human_note: str | None
    # outcome
    status: str
    final_response: str
    engine_mode: str
    error_code: str | None
    tokens: int
    deadline: float
    trace: list[dict[str, Any]]


def emit(type_: str, **data: Any) -> None:
    get_stream_writer()({"type": type_, "data": data})


def step(name: str) -> Callable:
    """Time a node, add it to the trace and stream step_started / step_finished.

    The node returns its state update plus `_summary` and optionally `_status` (default "ok").
    """

    def wrap(fn: Callable[[TicketState], dict[str, Any]]) -> Callable[[TicketState], dict[str, Any]]:
        @wraps(fn)
        def node(state: TicketState) -> dict[str, Any]:
            emit("step_started", node=name)
            started = time.perf_counter()
            update = fn(state)
            entry = {
                "node": name,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                "summary": redact_pii(update.pop("_summary")),
                "status": update.pop("_status", "ok"),
            }
            code = update.get("error_code")
            if code and code != state.get("error_code"):
                entry["error_code"] = code
                entry["summary"] += f" LLM failed ({code}); switched to offline mode."
            emit("step_finished", **entry)
            return {**update, "trace": [*state.get("trace", []), entry]}

        return node

    return wrap


def _uses_llm(state: TicketState) -> bool:
    return state["engine_mode"] != llm.LOCAL_MODE


def _llm_failed(exc: LLMError) -> dict[str, Any]:
    """The rest of the run stays offline, so one outage is not paid for at every node."""
    return {"engine_mode": llm.LOCAL_MODE, "error_code": exc.code}


def _out_of_time(state: TicketState) -> bool:
    return time.time() >= state["deadline"]


def _time_reason(state: TicketState) -> str:
    return f"Time limit reached ({state['timeout_seconds']:g} seconds)."


@step("redact_input")
def redact_input(state: TicketState) -> dict[str, Any]:
    subject, body = redact_pii(state["subject"]), redact_pii(state["body"])
    found = bool(REDACTION_MARKER_RE.search(f"{subject} {body}"))
    return {
        "subject": subject,
        "body": body,
        "customer_name": redact_pii(state["customer_name"]),
        "contains_pii": found,
        "engine_mode": llm.get_engine_mode(),
        "error_code": None,
        "tokens": 0,
        "deadline": time.time() + state["timeout_seconds"],
        "messages": [],
        "pending_calls": [],
        "tool_results": [],
        "refund_proposals": [],
        "draft_history": [],
        "retry_count": 0,
        "violations": [],
        "checks": [],
        "escalation_reason": None,
        "human_note": None,
        "_summary": "Sensitive data masked." if found else "No sensitive data found.",
    }


@step("classify")
def classify(state: TicketState) -> dict[str, Any]:
    info = classify_by_rules(state["subject"], state["body"])
    update: dict[str, Any] = {}
    if _uses_llm(state):
        try:
            message, tokens = llm.chat(
                [
                    {"role": "system", "content": prompts.CLASSIFY},
                    {"role": "user", "content": prompts.ticket_block(state)},
                ],
                model=state["model"],
                schema=Classification.model_json_schema(),
                deadline=state["deadline"],
            )
            update["tokens"] = state["tokens"] + tokens
            info = merge_classification(info, Classification.model_validate_json(message["content"]))
        except (ValidationError, TypeError):
            update |= _llm_failed(LLMError("LLM_BAD_RESPONSE"))
        except LLMError as exc:
            update |= _llm_failed(exc)
    reason = None
    if info["category"] == "security" or info["severity"] == "P1":
        reason = "P1 security incident: goes straight to a human, no automatic reply."
    elif info["category"] == "other" or info["confidence"] < state["confidence_threshold"]:
        reason = f"Low confidence ({info['confidence']:.2f}): {info['reason']}"
    elif info["category"] == "spam" and info["requires_human_override"]:
        reason = "Possible spam, but it needs a human to confirm."
    return {
        **update,
        **info,
        "sla_target": SLA_MAP[info["severity"]],
        "escalation_reason": reason,
        "_summary": f"{info['category']} / {info['severity']}, confidence {info['confidence']:.2f}. {info['reason']}",
    }


def after_classify(state: TicketState) -> str:
    if state["escalation_reason"]:
        return "escalate_human"
    return "reject_spam" if state["category"] == "spam" else "agent"


@step("reject_spam")
def reject_spam(state: TicketState) -> dict[str, Any]:
    return {
        "status": "rejected_spam",
        "audit_passed": True,
        "audit_score": 100,
        "final_response": "Closed as promotional spam. No reply was sent.",
        "_summary": "Closed as spam without a reply.",
        "_status": "blocked",
    }


@step("agent")
def agent(state: TicketState) -> dict[str, Any]:
    """Decide the next tool calls, or finish with a reply."""
    if _out_of_time(state):
        return {"pending_calls": [], "escalation_reason": _time_reason(state), "_summary": _time_reason(state), "_status": "escalate"}
    used, limit = len(state["tool_results"]), state["max_tool_calls"]
    update: dict[str, Any] = {"pending_calls": [], "agent_text": ""}
    calls: list[dict[str, str]] | None = None
    if _uses_llm(state):
        messages = state["messages"] or [
            {"role": "system", "content": prompts.agent_system(state)},
            {"role": "user", "content": prompts.ticket_block(state)},
        ]
        try:
            message, tokens = llm.chat(messages, model=state["model"], tools=TOOL_SPECS, deadline=state["deadline"])
            raw_calls = message.get("tool_calls") or []
            calls = [
                {"id": c["id"], "name": c["function"]["name"], "arguments": c["function"]["arguments"] or "{}"}
                for c in raw_calls
            ]
            # The whole message goes back unchanged: Gemini rejects a tool call without its thought signature.
            update |= {"messages": [*messages, message], "tokens": state["tokens"] + tokens}
            update["agent_text"] = (message.get("content") or "").strip()
        except LLMError as exc:
            update |= _llm_failed(exc)
        except (LookupError, TypeError):
            update |= _llm_failed(LLMError("LLM_BAD_RESPONSE"))
    if calls is None:
        calls = offline.plan_tools(state)
    if update["agent_text"].startswith(HANDOFF) and not calls:
        reason = "Agent asked for a human: " + update["agent_text"][len(HANDOFF) :].strip()
        return {**update, "agent_text": "", "escalation_reason": reason, "_summary": reason, "_status": "escalate"}
    if used + len(calls) > limit:
        reason = f"Tool limit reached ({limit} calls)."
        return {**update, "escalation_reason": reason, "_summary": reason, "_status": "escalate"}
    names = ", ".join(c["name"] for c in calls)
    return {**update, "pending_calls": calls, "_summary": f"Next: {names}." if calls else "Enough information to reply."}


def after_agent(state: TicketState) -> str:
    if state.get("escalation_reason"):
        return "escalate_human"
    return "tools" if state["pending_calls"] else "draft"


def tools(state: TicketState) -> dict[str, Any]:
    """Run the requested calls. Each one is its own step, so there is no @step here."""
    context = ToolContext(state["customer_id"], state["ticket_id"], state["language"])
    results, trace = list(state["tool_results"]), list(state["trace"])
    messages, proposals = list(state["messages"]), list(state["refund_proposals"])
    for call in state["pending_calls"]:
        name, arguments = call["name"], call["arguments"]
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            parsed = arguments
        emit("tool_called", node="tools", tool=name, input=parsed)
        started = time.perf_counter()
        repeats = sum(r["name"] == name and r["input"] == parsed for r in results)
        if repeats >= 2:
            ok = False
            result: Any = {
                "code": "DUPLICATE_CALL",
                "message": "This exact call already ran twice. Try something else or answer HANDOFF: <reason>.",
                "retryable": False,
            }
        else:
            result, ok = run_tool(name, arguments, context)
        duration = round((time.perf_counter() - started) * 1000, 3)
        text = redact_pii(json.dumps(result, ensure_ascii=False, default=str))
        results.append({"name": name, "input": parsed, "ok": ok, "result": result})
        if ok and TOOLS[name].permission == "needs_human":
            proposals.append(result)
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
        entry = {"node": "tools", "tool": name, "duration_ms": duration, "summary": text, "status": "ok" if ok else "error"}
        if not ok:
            entry["error_code"] = result["code"]
        trace.append(entry)
        emit("tool_result", input=parsed, **entry)
    return {
        "tool_results": results,
        "messages": messages if _uses_llm(state) else [],
        "refund_proposals": proposals,
        "requires_human_override": state["requires_human_override"] or bool(proposals),
        "pending_calls": [],
        "trace": trace,
    }


@step("draft")
def draft(state: TicketState) -> dict[str, Any]:
    attempt = state["retry_count"]
    violations = state["violations"]
    note = state.get("operator_note", "")
    update: dict[str, Any] = {}
    text = state.get("agent_text", "") if attempt == 0 and not note else ""
    if not text and _uses_llm(state) and not _out_of_time(state):
        messages = state["messages"] or [
            {"role": "system", "content": prompts.agent_system(state)},
            {"role": "user", "content": prompts.ticket_block(state)},
        ]
        try:
            message, tokens = llm.chat(
                [*messages, {"role": "user", "content": prompts.revise(state)}],
                model=state["model"],
                deadline=state["deadline"],
            )
            text = (message.get("content") or "").strip()
            update["tokens"] = state["tokens"] + tokens
        except LLMError as exc:
            update |= _llm_failed(exc)
    mode = state["engine_mode"] if text else llm.LOCAL_MODE
    # A note cannot steer a template, so offline a rejected draft is rebuilt without the deliberate mistakes.
    text = text or offline.draft(state, max(attempt, 1) if note else attempt, violations)
    summary = f"Draft {attempt + 1} written ({len(text)} characters)."
    if attempt:
        summary = f"Draft {attempt + 1} fixes {', '.join(violations)}."
    elif note:
        summary = "Rewritten after the operator's note." if mode != llm.LOCAL_MODE else "Rewritten from a template; offline mode cannot apply the note."
    entry = {"attempt": attempt, "draft": redact_pii(text), "fixed_violations": violations, "mode": mode}
    return {
        **update,
        "draft_response": text,
        "draft_history": [*state["draft_history"], entry],
        "_summary": summary,
        "_status": "retry" if attempt or note else "ok",
    }


@step("audit")
def audit(state: TicketState) -> dict[str, Any]:
    result = evaluate_policy(state, state["draft_response"])
    if result["audit_passed"]:
        if state["refund_proposals"]:
            reason = "A refund proposal needs approval."
        elif state["requires_human_override"]:
            reason = "Legal, high-value or explicitly requested human review."
        else:
            reason = None
        return {**result, "escalation_reason": reason, "_summary": "Draft follows every policy rule."}
    failed = ", ".join(result["violations"])
    emit(
        "draft_rejected",
        violations=result["violations"],
        details=[c["detail"] for c in result["checks"] if not c["passed"]],
        attempt=state["retry_count"] + 1,
    )
    if _out_of_time(state):
        reason = _time_reason(state)
    elif state["retry_count"] < state["max_revisions"]:
        return {**result, "retry_count": state["retry_count"] + 1, "_summary": f"Draft rejected: {failed}.", "_status": "retry"}
    else:
        reason = f"The draft still breaks policy after {state['max_revisions']} revisions: {failed}."
    return {**result, "escalation_reason": reason, "_summary": f"Draft rejected: {failed}.", "_status": "escalate"}


def after_audit(state: TicketState) -> str:
    if state["escalation_reason"]:
        return "escalate_human"
    return "finalize" if state["audit_passed"] else "draft"


@step("escalate_human")
def escalate_human(state: TicketState) -> dict[str, Any]:
    """Save the reason and a suggested reply before the graph pauses in human_review."""
    if state.get("draft_response"):
        suggested = state["draft_response"]
    elif state["language"] == "id":
        suggested = (
            f"Halo {state['customer_name']},\n\nTiket Anda sudah diteruskan ke tim spesialis kami dan sedang ditinjau.\n"
            "1. Mohon balas pesan ini jika ada informasi baru.\n\n"
            f"Target respons: {SLA_MAP_ID[state['severity']]}.\nSalam,\nTicketGraph Support Team"
        )
    else:
        suggested = (
            f"Hi {state['customer_name']},\n\nYour ticket is with our specialist team and is being reviewed now.\n"
            "1. Please reply to this message if you have new information.\n\n"
            f"Target SLA: {SLA_MAP[state['severity']]}.\nBest regards,\nTicketGraph Support Team"
        )
    return {
        "status": "escalated_human",
        "final_response": suggested,
        "audit_passed": False,
        "audit_score": state.get("audit_score", 0),
        "_summary": state["escalation_reason"],
        "_status": "escalate",
    }


def human_review(state: TicketState) -> dict[str, Any]:
    """Pause until an operator decides. LangGraph runs this again from the top on resume, so it only waits."""
    decision = interrupt({"reason": state["escalation_reason"], "suggested_reply": state["final_response"]})
    if decision["decision"] != "reject":
        return {"decision": decision}
    # Fresh limits for the rewrite, and it always comes back to a human.
    return {
        "decision": decision,
        "operator_note": redact_pii(decision["note"]),
        "requires_human_override": True,
        "escalation_reason": None,
        "retry_count": 0,
        "violations": [],
        "checks": [],
        "agent_text": "",
        "draft_response": state["final_response"],
        "deadline": time.time() + state["timeout_seconds"],
        "status": "",
    }


def after_human(state: TicketState) -> str:
    return "draft" if state["decision"]["decision"] == "reject" else "audit_human_reply"


@step("audit_human_reply")
def audit_human_reply(state: TicketState) -> dict[str, Any]:
    decision = state["decision"]
    reply = decision["final_reply"] or state["final_response"]
    note = redact_pii(decision["note"].strip())
    try:
        result = audit_operator_reply(state, reply, note)
    except ReplyRefused as exc:
        return {"decision": None, "escalation_reason": str(exc), "_summary": str(exc), "_status": "blocked"}
    summary = "Operator reply passed the policy audit."
    if result["violations"]:
        summary = f"Operator overrode {', '.join(result['violations'])}. Reason: {note}"
    proposals = [{**p, "status": "approved"} for p in state["refund_proposals"]]
    return {**result, "final_response": reply, "human_note": note, "refund_proposals": proposals, "_summary": summary}


def after_human_audit(state: TicketState) -> str:
    return "finalize" if state["decision"] else "human_review"


@step("finalize")
def finalize(state: TicketState) -> dict[str, Any]:
    if state.get("decision"):
        return {"status": "human_resolved", "_summary": "Reply approved by an operator."}
    return {
        "status": "auto_resolved",
        "final_response": state["draft_response"],
        "_summary": f"Reply sent automatically after {state['retry_count']} revision(s).",
    }
