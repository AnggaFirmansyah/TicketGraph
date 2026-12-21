"""Streamlit Ops & Benchmark Dashboard for TicketGraph (LangGraph).

Connects to FastAPI (API_BASE_URL) when online, and falls back seamlessly
to direct local Python execution if FastAPI is not running.
"""

from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.benchmark import load_or_run_benchmark, run_benchmark
from backend.graph import get_engine_mode, resolve_escalated_ticket, run_ticket_graph
from backend.storage import init_db, list_runs, save_run, update_human_resolution

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="TicketGraph: LangGraph Ops",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

      html, body, [class*="css"] {
        font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, sans-serif;
      }

      /* Soft header matching the off-white stage */
      header[data-testid="stHeader"] {
        background-color: #f7f8f7 !important;
        border-bottom: 1px solid #e2e7e5;
      }

      section[data-testid="stSidebar"] {
        background-color: #ffffff;
        border-right: 1px solid #e2e7e5;
      }

      /* Form card & inputs */
      div[data-testid="stForm"] {
        background-color: #ffffff;
        border: 1px solid #e2e7e5;
        border-radius: 20px;
        padding: 1.25rem;
        box-shadow: 0 4px 16px rgba(28, 34, 32, 0.04);
      }

      /* Primary & form submit buttons in verified teal #1E7E73 */
      button[kind="primary"],
      button[kind="primaryFormSubmit"],
      button[data-testid="stBaseButton-primary"],
      button[data-testid="stBaseButton-primaryFormSubmit"] {
        background-color: #1e7e73 !important;
        border-color: #1e7e73 !important;
        color: #ffffff !important;
        border-radius: 12px !important;
        font-weight: 600 !important;
      }
      button[kind="primary"]:hover,
      button[kind="primaryFormSubmit"]:hover,
      button[data-testid="stBaseButton-primary"]:hover,
      button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
        background-color: #17685f !important;
        border-color: #17685f !important;
      }

      /* Clean custom KPI cards (prevents st.metric ellipsis truncation) */
      .tg-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin-bottom: 14px;
      }
      @media (max-width: 900px) {
        .tg-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      .tg-kpi {
        background: #ffffff;
        border: 1px solid #e2e7e5;
        border-radius: 16px;
        padding: 14px 16px;
        box-shadow: 0 4px 14px rgba(28, 34, 32, 0.04);
      }
      .tg-kpi-label {
        font-size: 12px;
        color: #535e5a;
        font-weight: 500;
        margin-bottom: 6px;
      }
      .tg-kpi-value {
        font-size: 18px;
        font-weight: 700;
        color: #1c2220;
        line-height: 1.25;
        font-variant-numeric: tabular-nums;
      }
      .tg-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 9999px;
        font-size: 12px;
        font-weight: 600;
      }
      .tg-badge-ok { background: #d8f1ec; color: #0f6a60; }
      .tg-badge-danger { background: #fdeceb; color: #b42318; }
      .tg-badge-info { background: #e8f1fa; color: #1c4e80; }
      .tg-badge-muted { background: #f0f2f1; color: #535e5a; }

      .tg-reply-box {
        background: #ffffff;
        border: 1px solid #e2e7e5;
        border-radius: 16px;
        padding: 16px 18px;
        font-family: "IBM Plex Mono", ui-monospace, monospace;
        font-size: 13px;
        line-height: 1.65;
        color: #1c2220;
        white-space: pre-wrap;
        word-break: break-word;
        box-shadow: 0 4px 14px rgba(28, 34, 32, 0.04);
      }
      .tg-meta-strip {
        font-family: "IBM Plex Mono", ui-monospace, monospace;
        font-size: 12px;
        color: #535e5a;
        background: #f0f2f1;
        border: 1px solid #e2e7e5;
        border-radius: 10px;
        padding: 8px 12px;
        margin-bottom: 12px;
      }
      .tg-hero-pill {
        display: inline-block;
        background: #d8f1ec;
        color: #0f6a60;
        padding: 2px 10px;
        border-radius: 9999px;
        font-size: 12px;
        font-weight: 600;
        margin-bottom: 6px;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

init_db()


def _api_get(path: str) -> Any | None:
    try:
        resp = httpx.get(f"{API_BASE_URL}{path}", timeout=2.0)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def _api_post(path: str, payload: dict[str, Any] | None = None) -> Any | None:
    try:
        resp = httpx.post(f"{API_BASE_URL}{path}", json=payload or {}, timeout=15.0)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def _status_badge_html(status: str) -> str:
    mapping = {
        "auto_resolved": ("Auto-Resolved", "tg-badge-ok"),
        "human_resolved": ("Human-Resolved", "tg-badge-info"),
        "escalated_human": ("Escalated HITL", "tg-badge-danger"),
        "rejected_spam": ("Rejected Spam", "tg-badge-muted"),
    }
    label, cls = mapping.get(status, (status, "tg-badge-muted"))
    return f'<span class="tg-badge {cls}">{html.escape(label)}</span>'


def _build_dot(trace: list[dict[str, Any]], retries: int) -> str:
    visited = {step["node"] for step in trace}
    node_labels = {
        "intake_classify": "Intake & Classify",
        "reject_spam": "Reject Spam",
        "retrieve_kb": "Retrieve KB",
        "draft_response": "Draft Response",
        "audit_policy": "Audit Policy",
        "escalate_human": "Escalate Human",
        "finalize": "Finalize Reply",
    }

    lines = [
        "digraph TicketGraph {",
        '  rankdir=LR; bgcolor="transparent";',
        '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, penwidth=1.4];',
        '  edge [fontname="Helvetica", fontsize=9, color="#6E7B76"];',
    ]
    for nid, label in node_labels.items():
        if nid in visited:
            fill = "#FDECEB" if nid == "escalate_human" else "#D8F1EC"
            border = "#B42318" if nid == "escalate_human" else "#1E7E73"
            fontcolor = "#1C2220"
        else:
            fill = "#F0F2F1"
            border = "#C5CECA"
            fontcolor = "#535E5A"
        lines.append(
            f'  {nid} [label="{label}", fillcolor="{fill}", color="{border}", fontcolor="{fontcolor}"];'
        )

    lines.extend(
        [
            '  intake_classify -> reject_spam [label="spam"];',
            '  intake_classify -> escalate_human [label="security/P1"];',
            '  intake_classify -> retrieve_kb [label="normal"];',
            "  retrieve_kb -> draft_response;",
            "  draft_response -> audit_policy;",
            '  audit_policy -> finalize [label="pass"];',
            '  audit_policy -> escalate_human [label="HITL/max"];',
        ]
    )
    retry_color = "#B42318" if retries > 0 else "#6E7B76"
    retry_style = "bold" if retries > 0 else "dashed"
    lines.append(
        f'  audit_policy -> draft_response [label="retry ({retries})", color="{retry_color}", style="{retry_style}", constraint=false];'
    )
    lines.append("}")
    return "\n".join(lines)


health = _api_get("/api/health")
using_api = health is not None

with st.sidebar:
    st.markdown('<span class="tg-hero-pill">Streamlit Ops Console</span>', unsafe_allow_html=True)
    st.title("ticketgraph")
    st.caption("LangGraph triage and benchmark console")
    if using_api:
        st.success(f"Connected: FastAPI ({API_BASE_URL})")
        engine_mode = health.get("engine_mode", "local_deterministic")
        st.link_button("Open React + Tailwind UI", API_BASE_URL, use_container_width=True)
    else:
        st.info("Standalone mode (FastAPI offline, running backend directly)")
        engine_mode = get_engine_mode()
    st.markdown(f"**Engine:** `{engine_mode}`")
    st.markdown("**Stack:** LangGraph, FastAPI, React + Tailwind, Streamlit")
    st.divider()
    if st.button("Refresh Data", use_container_width=True):
        st.rerun()

tab_triage, tab_queue, tab_bench = st.tabs(
    ["Live Triage", "HITL Escalation Queue", "Benchmark Lab"]
)

with tab_triage:
    st.markdown('<span class="tg-hero-pill">7-Node StateGraph</span>', unsafe_allow_html=True)
    st.subheader("Run Ticket Through LangGraph StateGraph")
    presets = _api_get("/api/presets")
    if not presets:
        eval_path = ROOT_DIR / "data" / "eval_tickets.json"
        all_t = json.loads(eval_path.read_text(encoding="utf-8"))
        presets = [
            t for t in all_t if t["id"] in {"TKT-001", "TKT-006", "TKT-009", "TKT-014", "TKT-019"}
        ]

    preset_options: dict[str, dict[str, Any] | None] = {"Custom Input": None}
    for p in presets:
        label = f"{p['id']} - {p.get('preset_label', p['trap_type'])}"
        preset_options[label] = p

    selected_label = st.selectbox("Load Demo Preset", list(preset_options.keys()))
    selected = preset_options[selected_label]

    col_form, col_out = st.columns([1, 1.35], gap="large")
    with col_form:
        with st.form("triage_form"):
            customer_name = st.text_input(
                "Customer Name",
                value=selected["customer_name"] if selected else "",
                placeholder="Customer name",
            )
            subject = st.text_input(
                "Ticket Subject",
                value=selected["subject"] if selected else "",
                placeholder="Short summary of the issue",
            )
            body = st.text_area(
                "Ticket Body",
                height=160,
                value=selected["body"] if selected else "",
                placeholder="Paste the incoming support ticket text here...",
            )
            max_retries = st.slider("Max Self-Correction Retries", 0, 4, 2)
            submitted = st.form_submit_button(
                "Run LangGraph Triage",
                type="primary",
                use_container_width=True,
            )

        if submitted:
            if not customer_name.strip() or not subject.strip() or not body.strip():
                st.error("Please fill in Customer Name, Ticket Subject, and Ticket Body (or pick a Demo Preset above).")
            else:
                payload = {
                    "customer_name": customer_name.strip(),
                    "subject": subject.strip(),
                    "body": body.strip(),
                    "ticket_id": selected["id"] if selected else None,
                    "max_retries": max_retries,
                }
                res = _api_post("/api/tickets/triage", payload) if using_api else None
                if res is None:
                    res = run_ticket_graph(**payload)
                    save_run(res)
                st.session_state["last_triage"] = res

    with col_out:
        result = st.session_state.get("last_triage")
        if result:
            status_badge = _status_badge_html(str(result.get("status", "-")))
            cat_sev = html.escape(f"{result.get('category', '-')} / {result.get('severity', '-')}")
            retries = int(result.get("retry_count", 0))
            score = int(result.get("audit_score", 0))

            st.markdown(
                f"""
                <div class="tg-kpi-grid">
                  <div class="tg-kpi">
                    <div class="tg-kpi-label">Status</div>
                    <div class="tg-kpi-value">{status_badge}</div>
                  </div>
                  <div class="tg-kpi">
                    <div class="tg-kpi-label">Category / Severity</div>
                    <div class="tg-kpi-value">{cat_sev}</div>
                  </div>
                  <div class="tg-kpi">
                    <div class="tg-kpi-label">Self-Correction</div>
                    <div class="tg-kpi-value">{retries} retr{"y" if retries == 1 else "ies"}</div>
                  </div>
                  <div class="tg-kpi">
                    <div class="tg-kpi-label">Audit Score</div>
                    <div class="tg-kpi-value">{score}/100</div>
                  </div>
                </div>
                <div class="tg-meta-strip">
                  Thread: {html.escape(str(result.get("thread_id", "-"))[:18])} &middot;
                  SLA: {html.escape(str(result.get("sla_target", "-")))} &middot;
                  Latency: {result.get("duration_ms", 0)} ms
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.graphviz_chart(
                _build_dot(result.get("trace", []), retries),
                use_container_width=True,
            )

            if result.get("escalation_reason"):
                st.warning(f"Escalated: {result['escalation_reason']}")

            st.markdown("**Final Response**")
            safe_reply = html.escape(str(result.get("final_response", "")))
            st.markdown(f'<div class="tg-reply-box">{safe_reply}</div>', unsafe_allow_html=True)

            if result.get("checks"):
                st.markdown("")
                st.markdown("**Policy Guardrail Checks**")
                st.dataframe(pd.DataFrame(result["checks"]), use_container_width=True, hide_index=True)

            if result.get("trace"):
                st.markdown("**Execution Trace**")
                st.dataframe(pd.DataFrame(result["trace"]), use_container_width=True, hide_index=True)
        else:
            st.info(
                "Pick a demo preset above (for example TKT-006 Refund > $50 Trap) or enter a custom ticket on the left, then click Run LangGraph Triage."
            )

with tab_queue:
    st.subheader("Ticket History & Human-in-the-Loop Escalation Queue")
    status_filter = st.selectbox(
        "Filter by Status",
        ["all", "escalated_human", "auto_resolved", "human_resolved", "rejected_spam"],
    )
    runs = _api_get(f"/api/tickets?status={status_filter}") if using_api else None
    if runs is None:
        runs = list_runs(status=status_filter)

    if not runs:
        st.info("No tickets recorded for this filter yet. Run a ticket in the Live Triage tab first.")
    else:
        summary_rows = [
            {
                "thread_id": r["thread_id"],
                "ticket_id": r.get("ticket_id"),
                "customer": r.get("customer_name"),
                "subject": r.get("subject"),
                "category": r.get("category"),
                "severity": r.get("severity"),
                "status": r.get("status"),
                "retries": r.get("retry_count", 0),
                "audit_score": r.get("audit_score", 0),
                "latency_ms": r.get("duration_ms", 0),
            }
            for r in runs
        ]
        st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

        escalated = [r for r in runs if r.get("status") == "escalated_human"]
        if escalated:
            st.divider()
            st.markdown("### Resolve Escalated Ticket (HITL)")
            pick_map = {
                f"{r['ticket_id']} | {r['subject']} ({r['thread_id'][:8]})": r for r in escalated
            }
            chosen_key = st.selectbox("Select Escalated Ticket", list(pick_map.keys()))
            chosen = pick_map[chosen_key]
            st.warning(f"Escalation Reason: {chosen.get('escalation_reason')}")

            with st.form("hitl_resolve_form"):
                approved_text = st.text_area(
                    "Approved Customer Response",
                    value=chosen.get("final_response", ""),
                    height=140,
                )
                operator_note = st.text_input(
                    "Operator Note",
                    value="Verified manually and cleared for sending.",
                )
                do_resolve = st.form_submit_button("Approve & Resolve (Resume State)", type="primary")

            if do_resolve:
                resolved = (
                    _api_post(
                        f"/api/tickets/{chosen['thread_id']}/resolve",
                        {"approved_response": approved_text, "human_note": operator_note},
                    )
                    if using_api
                    else None
                )
                if resolved is None:
                    resolve_escalated_ticket(chosen["thread_id"], approved_text, operator_note)
                    resolved = update_human_resolution(chosen["thread_id"], approved_text, operator_note)
                if resolved:
                    st.success(f"Ticket {chosen['ticket_id']} marked as human_resolved.")
                    st.rerun()

with tab_bench:
    st.subheader("Baseline Linear Pipeline vs TicketGraph (LangGraph)")
    col_head, col_btn = st.columns([3, 1])
    with col_btn:
        if st.button("Re-run Benchmark", type="primary", use_container_width=True):
            refreshed = _api_post("/api/benchmark/run") if using_api else None
            st.session_state["bench_data"] = refreshed if refreshed else run_benchmark()

    bench = st.session_state.get("bench_data")
    if bench is None:
        bench = _api_get("/api/benchmark") if using_api else None
    if bench is None:
        bench = load_or_run_benchmark()

    b = bench["baseline"]
    g = bench["langgraph"]

    st.markdown(
        f"""
        <div class="tg-kpi-grid">
          <div class="tg-kpi">
            <div class="tg-kpi-label">Policy Compliance</div>
            <div class="tg-kpi-value">{g['policy_compliance_rate']}%</div>
            <div class="tg-kpi-label" style="margin-top:4px;">Baseline: {b['policy_compliance_rate']}%</div>
          </div>
          <div class="tg-kpi">
            <div class="tg-kpi-label">Routing Accuracy</div>
            <div class="tg-kpi-value">{g['routing_accuracy']}%</div>
            <div class="tg-kpi-label" style="margin-top:4px;">Baseline: {b['routing_accuracy']}%</div>
          </div>
          <div class="tg-kpi">
            <div class="tg-kpi-label">Unsafe Auto-Send</div>
            <div class="tg-kpi-value">{g['unsafe_auto_send_rate']}%</div>
            <div class="tg-kpi-label" style="margin-top:4px;">Baseline: {b['unsafe_auto_send_rate']}%</div>
          </div>
          <div class="tg-kpi">
            <div class="tg-kpi-label">Self-Correction</div>
            <div class="tg-kpi-value">{g['self_correction_recovery_rate']}%</div>
            <div class="tg-kpi-label" style="margin-top:4px;">{g['retried_tickets']} trap tickets repaired</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    chart_df = pd.DataFrame(
        {
            "Metric": ["Policy Compliance (%)", "Routing Accuracy (%)", "Unsafe Auto-Send (%)"],
            "Linear Baseline": [
                b["policy_compliance_rate"],
                b["routing_accuracy"],
                b["unsafe_auto_send_rate"],
            ],
            "LangGraph (TicketGraph)": [
                g["policy_compliance_rate"],
                g["routing_accuracy"],
                g["unsafe_auto_send_rate"],
            ],
        }
    ).set_index("Metric")
    st.bar_chart(chart_df, color=["#9BA8A3", "#1E7E73"])

    perf_df = pd.DataFrame(
        [
            {
                "System": "Linear Baseline",
                "Avg Steps": b["avg_steps"],
                "Mean (ms)": b["mean_ms"],
                "p50 (ms)": b["p50_ms"],
                "p95 (ms)": b["p95_ms"],
                "Throughput (tickets/s)": b["throughput_tps"],
            },
            {
                "System": "LangGraph (TicketGraph)",
                "Avg Steps": g["avg_steps"],
                "Mean (ms)": g["mean_ms"],
                "p50 (ms)": g["p50_ms"],
                "p95 (ms)": g["p95_ms"],
                "Throughput (tickets/s)": g["throughput_tps"],
            },
        ]
    )
    st.markdown("**Latency & Throughput Summary**")
    st.dataframe(perf_df, use_container_width=True, hide_index=True)

    st.markdown(f"**Per-Ticket Evaluation ({bench['ticket_count']} tickets)**")
    st.dataframe(pd.DataFrame(bench["per_ticket"]), use_container_width=True, hide_index=True)
