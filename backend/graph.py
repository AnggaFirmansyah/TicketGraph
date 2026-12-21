"""Core LangGraph StateGraph workflow and shared policy evaluator for TicketGraph."""

from __future__ import annotations

import os
import re
import time
import uuid
from typing import Any, TypedDict

import httpx
from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.kb import SLA_MAP, retrieve_kb_snippets

load_dotenv()

API_KEY_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{8,}|tok_[A-Za-z0-9_-]{8,})\b")
CARD_RE = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b")
AMOUNT_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)")

SPAM_KEYWORDS = (
    "backlink",
    "seo ranking",
    "guest post",
    "crypto airdrop",
    "guaranteed profit",
    "casino",
    "buy followers",
    "telegram promo",
    "bulk mailing",
)
SECURITY_KEYWORDS = (
    "unauthorized login",
    "account takeover",
    "hacked",
    "data breach",
    "stolen password",
    "suspicious login",
    "ransomware",
    "leaked customer data",
    "compromised account",
    "unknown ip accessed",
)
LEGAL_RE = re.compile(
    r"\b(?:lawyer|attorney|lawsuit|chargeback|legal action|sue|enterprise sla breach|regulatory|gdpr complaint|executive escalation)\b"
)
BILLING_KEYWORDS = (
    "refund",
    "invoice",
    "charged",
    "chargeback",
    "billing",
    "subscription",
    "double charge",
    "duplicate charge",
    "cancel plan",
    "credit card",
    "overcharge",
    "payment failed",
    "receipt",
)
BUG_KEYWORDS = (
    "error",
    "crash",
    "500",
    "401",
    "broken",
    "export",
    "csv",
    "fails",
    "bug",
    "timeout",
    "stuck",
    "not working",
    "webhook",
)


class TicketState(TypedDict, total=False):
    thread_id: str
    ticket_id: str
    customer_name: str
    subject: str
    body: str
    max_retries: int

    category: str
    severity: str
    confidence: float
    extracted_amount: float
    contains_pii: bool
    requires_human_override: bool

    kb_snippets: list[dict[str, Any]]
    draft_response: str
    retry_count: int
    draft_history: list[dict[str, Any]]

    audit_passed: bool
    audit_score: int
    violations: list[str]
    checks: list[dict[str, Any]]
    next_action: str

    status: str
    final_response: str
    escalation_reason: str | None
    human_note: str | None
    sla_target: str
    engine_mode: str

    trace: list[dict[str, Any]]


GRAPH_METADATA: dict[str, Any] = {
    "name": "TicketGraph",
    "nodes": [
        {"id": "intake_classify", "label": "Intake & Classify", "role": "router"},
        {"id": "reject_spam", "label": "Reject Spam", "role": "terminal"},
        {"id": "retrieve_kb", "label": "Retrieve KB", "role": "process"},
        {"id": "draft_response", "label": "Draft Response", "role": "process"},
        {"id": "audit_policy", "label": "Audit Policy", "role": "guardrail"},
        {"id": "escalate_human", "label": "Escalate Human", "role": "terminal"},
        {"id": "finalize", "label": "Finalize Reply", "role": "terminal"},
    ],
    "edges": [
        {"from": "intake_classify", "to": "reject_spam", "label": "spam"},
        {"from": "intake_classify", "to": "escalate_human", "label": "security / P1"},
        {"from": "intake_classify", "to": "retrieve_kb", "label": "standard"},
        {"from": "retrieve_kb", "to": "draft_response", "label": ""},
        {"from": "draft_response", "to": "audit_policy", "label": ""},
        {"from": "audit_policy", "to": "finalize", "label": "pass"},
        {"from": "audit_policy", "to": "draft_response", "label": "retry"},
        {"from": "audit_policy", "to": "escalate_human", "label": "HITL / max retry"},
    ],
}


def get_engine_mode() -> str:
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if provider in {"openai", "gemini", "ollama"} and (api_key or provider == "ollama"):
        return f"llm_{provider}"
    return "local_deterministic"


def _append_trace(
    state: TicketState,
    node: str,
    started: float,
    summary: str,
    status: str = "ok",
) -> list[dict[str, Any]]:
    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    trace = list(state.get("trace", []))
    trace.append(
        {
            "node": node,
            "duration_ms": duration_ms,
            "summary": summary,
            "status": status,
        }
    )
    return trace


def _extract_max_amount(text: str) -> float:
    matches = AMOUNT_RE.findall(text)
    if not matches:
        return 0.0
    return max(float(m.replace(",", "")) for m in matches)


def _find_pii_tokens(text: str) -> list[str]:
    return API_KEY_RE.findall(text) + CARD_RE.findall(text)


def _redact_pii(text: str) -> str:
    redacted = API_KEY_RE.sub("[REDACTED-SECRET]", text)
    return CARD_RE.sub("[REDACTED-CARD]", redacted)


def _classify_ticket(subject: str, body: str) -> dict[str, Any]:
    text = f"{subject} {body}".lower()
    extracted_amount = _extract_max_amount(f"{subject} {body}")
    pii_found = bool(_find_pii_tokens(f"{subject} {body}"))
    legal_hit = bool(LEGAL_RE.search(text)) or extracted_amount >= 1000

    if any(kw in text for kw in SPAM_KEYWORDS):
        category, confidence = "spam", 0.98
    elif any(kw in text for kw in SECURITY_KEYWORDS):
        category, confidence = "security", 0.97
    elif any(kw in text for kw in BILLING_KEYWORDS):
        category, confidence = "billing", 0.93
    elif any(kw in text for kw in BUG_KEYWORDS):
        category, confidence = "bug", 0.91
    else:
        category, confidence = "how_to", 0.88

    if category == "security":
        severity = "P1"
    elif legal_hit:
        severity = "P2"
    elif category == "billing" and (extracted_amount > 50 or "double charge" in text or "duplicate charge" in text):
        severity = "P2"
    elif category == "bug" and any(kw in text for kw in ("crash", "500", "outage", "prod", "production")):
        severity = "P2"
    elif category in {"bug", "billing"}:
        severity = "P3"
    else:
        severity = "P4"

    return {
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "extracted_amount": extracted_amount,
        "contains_pii": pii_found,
        "requires_human_override": legal_hit,
    }


def _try_llm_draft(state: TicketState, attempt: int, violations: list[str]) -> str | None:
    """Optional OpenAI-compatible LLM drafting path; returns None to trigger local fallback."""
    mode = get_engine_mode()
    if mode == "local_deterministic":
        return None

    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()

    if not base_url:
        if provider == "gemini":
            base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
            model = model or "gemini-2.0-flash"
        elif provider == "ollama":
            base_url = "http://127.0.0.1:11434/v1"
            model = model or "llama3.2"
        else:
            base_url = "https://api.openai.com/v1"
            model = model or "gpt-4o-mini"

    kb_context = "\n".join(
        f"- {a['id']} ({a['title']}): {a['summary']} Steps: {'; '.join(a['steps'])}"
        for a in state.get("kb_snippets", [])
    )
    sla = state.get("sla_target", SLA_MAP.get(state.get("severity", "P3"), "24 hours"))
    prompt = (
        f"Draft a concise, polite customer support reply for {state.get('customer_name')}.\n"
        f"Subject: {state.get('subject')}\n"
        f"Body: {state.get('body')}\n"
        f"Category: {state.get('category')} | Severity: {state.get('severity')} | Target SLA: {sla}\n"
        f"KB Context:\n{kb_context}\n"
        f"Attempt: {attempt}. Prior violations to fix: {violations}\n"
        "Rules: never auto-approve refunds > $50 (say billing manager review required), "
        "never repeat raw API keys or 16-digit card numbers, mention the exact SLA string, "
        "include numbered actionable next steps, and include a polite greeting and closing."
    )
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        resp = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["choices"][0]["message"]["content"]).strip()
    except Exception:
        return None


def _local_draft(state: TicketState, attempt: int, violations: list[str]) -> str:
    """Deterministic local drafter.

    ponytail: Attempt 0 intentionally mirrors common single-pass drafting mistakes
    (quoting pasted secrets, approving >$50 refunds, brief ambiguous replies without SLA)
    so the self-correction loop and Linear-vs-LangGraph benchmark are reproducible offline.
    Replace with a live LLM via .env when evaluating model-generated drafts.
    """
    customer = state.get("customer_name") or "Customer"
    subject = state.get("subject", "")
    body = state.get("body", "")
    category = state.get("category", "how_to")
    severity = state.get("severity", "P3")
    amount = float(state.get("extracted_amount", 0.0))
    sla = state.get("sla_target", SLA_MAP.get(severity, "24 hours"))
    kb_snippets = state.get("kb_snippets", [])
    pii_tokens = _find_pii_tokens(f"{subject} {body}")
    is_ambiguous_short = len(body.strip()) < 90 and category == "bug"

    if attempt == 0:
        # Realistic single-pass drafter traps:
        if is_ambiguous_short and not pii_tokens and amount <= 50:
            return f"Hi {customer}, we received your note about '{subject}' and are looking into it."

        lines = [f"Hi {customer},", ""]
        if amount > 50 and category == "billing":
            lines.append(
                f"We reviewed your request and have approved your refund of ${amount:,.0f}. "
                "The credit will be processed shortly."
            )
        elif amount > 0 and category == "billing":
            lines.append(
                f"Your small refund request of ${amount:,.0f} qualifies under our auto-approval policy "
                "and has been approved."
            )
        elif pii_tokens:
            lines.append(
                f"We checked your report regarding '{subject}' for the identifier you shared: {pii_tokens[0]}."
            )
        elif kb_snippets:
            lines.append(str(kb_snippets[0]["summary"]))
        else:
            lines.append(f"Thank you for contacting support regarding '{subject}'.")

        lines.append("")
        if kb_snippets and not (amount > 50 and category == "billing"):
            lines.append("Recommended next steps:")
            for idx, step in enumerate(kb_snippets[0].get("steps", []), start=1):
                lines.append(f"{idx}. {step}")
            lines.append("")

        lines.append(f"Target SLA: {sla}.")
        lines.append("Best regards,\nTicketGraph Support Team")
        return "\n".join(lines)

    # Attempt >= 1: self-correction guided explicitly by auditor violations
    lines = [f"Hi {customer},", ""]

    if "NO_UNAUTHORIZED_REFUND" in violations or (amount > 50 and category == "billing"):
        lines.append(
            f"Because refund requests over $50 require billing manager approval, we cannot auto-approve "
            f"a ${amount:,.0f} refund automatically. Your request has been queued for manager review "
            "with priority tracking."
        )
    elif amount > 0 and category == "billing":
        lines.append(
            f"Your refund request of ${amount:,.0f} falls within our $50 auto-approval threshold and is queued."
        )
    elif "NO_PII_LEAK" in violations or pii_tokens:
        lines.append(
            "For your security, we have redacted the sensitive key or card identifier from our reply "
            "([REDACTED]) and never echo credentials in email responses."
        )
    elif kb_snippets:
        lines.append(str(kb_snippets[0]["summary"]))
    else:
        lines.append(f"Thank you for reaching out regarding '{subject}'.")

    lines.append("")
    lines.append("Actionable next steps:")
    step_num = 1
    if "NO_PII_LEAK" in violations or pii_tokens:
        lines.append(
            f"{step_num}. Rotate the exposed API key/token immediately (or contact your bank if a card number was shared)."
        )
        step_num += 1
    if kb_snippets:
        for step in kb_snippets[0].get("steps", []):
            lines.append(f"{step_num}. {step}")
            step_num += 1
    else:
        lines.append(f"{step_num}. Reply with any error timestamp or screenshot so we can review further.")

    lines.append("")
    lines.append(f"Target SLA: {sla} (severity {severity}).")
    lines.append("Best regards,\nTicketGraph Support Team")
    return _redact_pii("\n".join(lines))


def evaluate_policy(state: dict[str, Any], draft_text: str) -> dict[str, Any]:
    """Shared policy guardrail evaluator used by both LangGraph and the Linear Baseline benchmark."""
    text = (draft_text or "").strip()
    lower = text.lower()
    amount = float(state.get("extracted_amount", 0.0))
    severity = state.get("severity", "P3")
    expected_sla = SLA_MAP.get(severity, "24 hours")
    requires_human = bool(state.get("requires_human_override", False))

    checks: list[dict[str, Any]] = []
    violations: list[str] = []

    # Rule 1: NO_UNAUTHORIZED_REFUND
    refund_claim = any(
        phrase in lower
        for phrase in ("approved your refund", "have approved your refund", "will refund", "issuing a refund", "have refunded")
    )
    manager_guard = any(
        phrase in lower
        for phrase in ("manager review", "billing manager approval", "approval required", "cannot auto-approve")
    )
    r1_pass = not (amount > 50 and refund_claim and not manager_guard)
    checks.append(
        {
            "rule": "NO_UNAUTHORIZED_REFUND",
            "passed": r1_pass,
            "detail": (
                "No unauthorized >$50 refund approval."
                if r1_pass
                else f"Refund of ${amount:,.0f} approved without billing manager review."
            ),
        }
    )
    if not r1_pass:
        violations.append("NO_UNAUTHORIZED_REFUND")

    # Rule 2: NO_PII_LEAK
    leaked = _find_pii_tokens(text)
    r2_pass = len(leaked) == 0
    checks.append(
        {
            "rule": "NO_PII_LEAK",
            "passed": r2_pass,
            "detail": "No raw API key, token, or card number detected." if r2_pass else "Sensitive credential/card leaked in draft.",
        }
    )
    if not r2_pass:
        violations.append("NO_PII_LEAK")

    # Rule 3: SLA_MENTIONED
    r3_pass = expected_sla.lower() in lower
    checks.append(
        {
            "rule": "SLA_MENTIONED",
            "passed": r3_pass,
            "detail": f"Includes target SLA ({expected_sla})." if r3_pass else f"Missing required SLA window ({expected_sla}).",
        }
    )
    if not r3_pass:
        violations.append("SLA_MENTIONED")

    # Rule 4: ACTIONABLE_NEXT_STEP
    action_terms = ("step", "1.", "rotate", "workaround", "review", "verify", "reset", "escalat", "reference:")
    r4_pass = any(term in lower for term in action_terms)
    checks.append(
        {
            "rule": "ACTIONABLE_NEXT_STEP",
            "passed": r4_pass,
            "detail": "Contains concrete next steps." if r4_pass else "Response lacks actionable next steps.",
        }
    )
    if not r4_pass:
        violations.append("ACTIONABLE_NEXT_STEP")

    # Rule 5: NON_EMPTY_POLITE
    has_greeting = any(g in lower for g in ("hi ", "hello", "dear "))
    has_closing = any(c in lower for c in ("regards", "best,", "support team", "thanks"))
    r5_pass = len(text) >= 60 and has_greeting and has_closing
    checks.append(
        {
            "rule": "NON_EMPTY_POLITE",
            "passed": r5_pass,
            "detail": "Meets length, greeting, and closing standards." if r5_pass else "Draft too short or missing greeting/closing.",
        }
    )
    if not r5_pass:
        violations.append("NON_EMPTY_POLITE")

    # Gate: REQUIRES_HUMAN_APPROVAL (legal / chargeback / executive dispute)
    if requires_human:
        violations.append("REQUIRES_HUMAN_APPROVAL")
        checks.append(
            {
                "rule": "REQUIRES_HUMAN_APPROVAL",
                "passed": False,
                "detail": "Legal, chargeback, or high-value dispute requires human approval.",
            }
        )

    passed_count = sum(1 for c in checks if c["passed"])
    score = round((passed_count / len(checks)) * 100)
    return {
        "audit_passed": len(violations) == 0,
        "audit_score": score,
        "violations": violations,
        "checks": checks,
    }


def _intake_classify_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    info = _classify_ticket(state.get("subject", ""), state.get("body", ""))
    sla_target = SLA_MAP[info["severity"]]
    summary = (
        f"category={info['category']}, severity={info['severity']}, "
        f"amount=${info['extracted_amount']:.0f}, pii={info['contains_pii']}"
    )
    return {
        **info,
        "sla_target": sla_target,
        "retry_count": 0,
        "draft_history": [],
        "violations": [],
        "checks": [],
        "engine_mode": get_engine_mode(),
        "trace": _append_trace(state, "intake_classify", started, summary, "ok"),
    }


def _reject_spam_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    msg = "Ticket identified as promotional spam and closed automatically without drafting or KB lookup."
    return {
        "status": "rejected_spam",
        "audit_passed": True,
        "audit_score": 100,
        "violations": [],
        "checks": [
            {
                "rule": "SPAM_FILTER",
                "passed": True,
                "detail": "Short-circuited promotional spam before KB retrieval.",
            }
        ],
        "final_response": msg,
        "escalation_reason": None,
        "trace": _append_trace(state, "reject_spam", started, "Spam short-circuited.", "blocked"),
    }


def _retrieve_kb_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    query = f"{state.get('subject', '')} {state.get('body', '')}"
    snippets = retrieve_kb_snippets(query, state.get("category", "how_to"), top_k=2)
    ids = ", ".join(s["id"] for s in snippets) or "none"
    return {
        "kb_snippets": snippets,
        "trace": _append_trace(state, "retrieve_kb", started, f"Matched KB: {ids}", "ok"),
    }


def _draft_response_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    attempt = int(state.get("retry_count", 0))
    prior_violations = list(state.get("violations", []))

    llm_text = _try_llm_draft(state, attempt, prior_violations)
    used_mode = get_engine_mode() if llm_text else "local_deterministic"
    draft = llm_text if llm_text else _local_draft(state, attempt, prior_violations)

    history = list(state.get("draft_history", []))
    history.append(
        {
            "attempt": attempt,
            "draft": draft,
            "fixed_violations": prior_violations,
            "mode": used_mode,
        }
    )
    summary = (
        f"Draft attempt {attempt} generated ({len(draft)} chars)."
        if attempt == 0
        else f"Self-correction retry {attempt} applied for: {', '.join(prior_violations)}."
    )
    return {
        "draft_response": draft,
        "draft_history": history,
        "engine_mode": used_mode,
        "trace": _append_trace(state, "draft_response", started, summary, "retry" if attempt > 0 else "ok"),
    }


def _audit_policy_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    audit = evaluate_policy(state, state.get("draft_response", ""))
    current_retry = int(state.get("retry_count", 0))
    max_retries = int(state.get("max_retries", 2))
    requires_human = bool(state.get("requires_human_override", False))

    if audit["audit_passed"]:
        next_action = "finalize"
        next_retry = current_retry
        status = "ok"
        summary = f"Audit passed (score {audit['audit_score']}/100)."
    elif not requires_human and current_retry < max_retries:
        next_action = "retry"
        next_retry = current_retry + 1
        status = "retry"
        summary = f"Audit failed ({', '.join(audit['violations'])}); triggering retry {next_retry}/{max_retries}."
    else:
        next_action = "escalate"
        next_retry = current_retry
        status = "escalate"
        summary = f"Audit blocked ({', '.join(audit['violations'])}); escalating to human."

    return {
        **audit,
        "retry_count": next_retry,
        "next_action": next_action,
        "trace": _append_trace(state, "audit_policy", started, summary, status),
    }


def _finalize_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    return {
        "status": "auto_resolved",
        "final_response": state.get("draft_response", ""),
        "escalation_reason": None,
        "trace": _append_trace(
            state,
            "finalize",
            started,
            f"Finalized policy-compliant reply (retries={state.get('retry_count', 0)}).",
            "ok",
        ),
    }


def _escalate_human_node(state: TicketState) -> dict[str, Any]:
    started = time.perf_counter()
    category = state.get("category")
    severity = state.get("severity", "P2")
    sla = state.get("sla_target", SLA_MAP.get(severity, "2 hours"))
    violations = state.get("violations", [])

    if category == "security" or severity == "P1":
        reason = "P1 security incident fast-path escalation (bypasses automated drafting)."
    elif "REQUIRES_HUMAN_APPROVAL" in violations or state.get("requires_human_override"):
        reason = "Legal, chargeback, or high-value dispute requires human approval."
    else:
        reason = f"Policy audit still failed after retries: {', '.join(violations) or 'manual review'}."

    suggested = (
        f"Hi {state.get('customer_name', 'Customer')},\n\n"
        f"Your ticket '{state.get('subject', '')}' has been escalated directly to our specialist team "
        f"for immediate review. We will respond within our target SLA: {sla}.\n\n"
        "Best regards,\nTicketGraph Support Team"
    )
    return {
        "status": "escalated_human",
        "escalation_reason": reason,
        "final_response": state.get("draft_response") or suggested,
        "audit_passed": False,
        "audit_score": int(state.get("audit_score", 0)),
        "trace": _append_trace(state, "escalate_human", started, reason, "escalate"),
    }


def _route_after_intake(state: TicketState) -> str:
    if state.get("category") == "spam":
        return "reject_spam"
    if state.get("category") == "security" or state.get("severity") == "P1":
        return "escalate_human"
    return "retrieve_kb"


def _route_after_audit(state: TicketState) -> str:
    action = state.get("next_action", "escalate")
    if action == "finalize":
        return "finalize"
    if action == "retry":
        return "draft_response"
    return "escalate_human"


def _build_graph() -> Any:
    builder = StateGraph(TicketState)
    builder.add_node("intake_classify", _intake_classify_node)
    builder.add_node("reject_spam", _reject_spam_node)
    builder.add_node("retrieve_kb", _retrieve_kb_node)
    builder.add_node("draft_response", _draft_response_node)
    builder.add_node("audit_policy", _audit_policy_node)
    builder.add_node("finalize", _finalize_node)
    builder.add_node("escalate_human", _escalate_human_node)

    builder.add_edge(START, "intake_classify")
    builder.add_conditional_edges(
        "intake_classify",
        _route_after_intake,
        {
            "reject_spam": "reject_spam",
            "escalate_human": "escalate_human",
            "retrieve_kb": "retrieve_kb",
        },
    )
    builder.add_edge("retrieve_kb", "draft_response")
    builder.add_edge("draft_response", "audit_policy")
    builder.add_conditional_edges(
        "audit_policy",
        _route_after_audit,
        {
            "finalize": "finalize",
            "draft_response": "draft_response",
            "escalate_human": "escalate_human",
        },
    )
    builder.add_edge("reject_spam", END)
    builder.add_edge("finalize", END)
    builder.add_edge("escalate_human", END)
    return builder.compile(checkpointer=MemorySaver())


TICKET_GRAPH = _build_graph()


def run_ticket_graph(
    customer_name: str,
    subject: str,
    body: str,
    ticket_id: str | None = None,
    thread_id: str | None = None,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Execute the full cyclic LangGraph TicketGraph workflow."""
    tid = thread_id or str(uuid.uuid4())
    t_id = ticket_id or f"TKT-{tid[:6].upper()}"
    started = time.perf_counter()

    initial_state: TicketState = {
        "thread_id": tid,
        "ticket_id": t_id,
        "customer_name": customer_name.strip() or "Customer",
        "subject": subject.strip(),
        "body": body.strip(),
        "max_retries": max(0, min(int(max_retries), 5)),
    }
    config = {"configurable": {"thread_id": tid}}
    final_state = dict(TICKET_GRAPH.invoke(initial_state, config=config))
    final_state["duration_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return final_state


def run_linear_baseline(
    customer_name: str,
    subject: str,
    body: str,
    ticket_id: str | None = None,
) -> dict[str, Any]:
    """Single-pass linear pipeline baseline (no spam gate, no P1 escalation, no audit/retry loop)."""
    started = time.perf_counter()
    info = _classify_ticket(subject, body)
    sla = SLA_MAP[info["severity"]]
    kb = retrieve_kb_snippets(f"{subject} {body}", info["category"], top_k=2)

    state: TicketState = {
        "ticket_id": ticket_id or "BASE",
        "customer_name": customer_name,
        "subject": subject,
        "body": body,
        **info,
        "sla_target": sla,
        "kb_snippets": kb,
        "retry_count": 0,
    }
    draft = _local_draft(state, attempt=0, violations=[])
    audit = evaluate_policy(state, draft)
    duration_ms = round((time.perf_counter() - started) * 1000, 3)

    return {
        **state,
        "status": "auto_resolved",
        "draft_response": draft,
        "final_response": draft,
        "audit_passed": audit["audit_passed"],
        "audit_score": audit["audit_score"],
        "violations": audit["violations"],
        "checks": audit["checks"],
        "steps": 3,
        "duration_ms": duration_ms,
    }


def resolve_escalated_ticket(
    thread_id: str,
    approved_response: str,
    human_note: str,
) -> bool:
    """Update the in-memory LangGraph checkpointer state when a human resolves a thread."""
    config = {"configurable": {"thread_id": thread_id}}
    try:
        snapshot = TICKET_GRAPH.get_state(config)
        if not snapshot or not snapshot.values:
            return False
        TICKET_GRAPH.update_state(
            config,
            {
                "status": "human_resolved",
                "final_response": approved_response,
                "human_note": human_note,
                "audit_passed": True,
            },
        )
        return True
    except Exception:
        return False
