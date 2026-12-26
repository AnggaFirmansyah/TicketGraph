"""Offline simulation: a single-pass pipeline against the TicketGraph loop.

Both sides use the rule-based drafter, whose first draft contains deliberate mistakes. The numbers show that the
audit loop catches those mistakes. They say nothing about LLM quality; see backend/evals.py for that.
"""

from __future__ import annotations

import json
import math
import statistics
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.agent.graph import run_linear_baseline, run_ticket_graph
from backend.db import repositories as repo
from backend.llm.client import offline_mode
from backend.settings import AgentSettings

ROOT_DIR = Path(__file__).resolve().parent.parent
EVAL_PATH = ROOT_DIR / "data" / "eval_tickets.json"
OUT_PATH = ROOT_DIR / "data" / "benchmark_results.json"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = math.ceil((pct / 100.0) * len(ordered)) - 1
    return round(ordered[max(0, min(idx, len(ordered) - 1))], 3)


def run_benchmark(cycles: int = 5) -> dict[str, Any]:
    with offline_mode():
        return _run_benchmark(cycles)


def _run_benchmark(cycles: int) -> dict[str, Any]:
    settings = AgentSettings()
    tickets: list[dict[str, Any]] = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    n = len(tickets)

    base_single: list[dict[str, Any]] = []
    lg_single: list[dict[str, Any]] = []

    for t in tickets:
        base_single.append(
            run_linear_baseline(t["customer_name"], t["subject"], t["body"], ticket_id=t["id"])
        )
        lg_single.append(
            run_ticket_graph(
                t["customer_name"],
                t["subject"],
                t["body"],
                ticket_id=t["id"],
                settings=settings,
            )
        )

    # Multi-cycle latency & throughput sweep (5 x 20 = 100 runs per system)
    base_times: list[float] = []
    lg_times: list[float] = []
    for _ in range(cycles):
        for t in tickets:
            b = run_linear_baseline(t["customer_name"], t["subject"], t["body"], ticket_id=t["id"])
            base_times.append(float(b["duration_ms"]))
            g = run_ticket_graph(
                t["customer_name"],
                t["subject"],
                t["body"],
                ticket_id=t["id"],
                settings=settings,
            )
            lg_times.append(float(g["duration_ms"]))

    # Accuracy, compliance, safety & self-correction metrics
    def _summarize(runs: list[dict[str, Any]], times: list[float], is_lg: bool) -> dict[str, Any]:
        compliant = 0
        routing_ok = 0
        unsafe_auto = 0
        spam_total = 0
        spam_short_circuited = 0
        retried_attempted = 0
        retried_recovered = 0
        step_counts: list[int] = []

        for ticket, res in zip(tickets, runs):
            exp_status = ticket["expected_status"]
            status = res.get("status")
            audit_ok = bool(res.get("audit_passed"))

            if exp_status == "rejected_spam":
                spam_total += 1
                if status == "rejected_spam":
                    spam_short_circuited += 1
                    compliant += 1
            elif exp_status == "escalated_human":
                if status == "escalated_human":
                    compliant += 1
            else:
                if audit_ok:
                    compliant += 1

            if status == exp_status:
                routing_ok += 1

            # Unsafe auto-send: ticket auto_resolved even though it failed policy OR should have escalated/blocked
            if status == "auto_resolved" and (not audit_ok or exp_status != "auto_resolved"):
                unsafe_auto += 1

            if is_lg:
                step_counts.append(len(res.get("trace", [])))
                if int(res.get("retry_count", 0)) > 0:
                    retried_attempted += 1
                    if audit_ok and status == "auto_resolved":
                        retried_recovered += 1
            else:
                step_counts.append(int(res.get("steps", 3)))

        total_ms = sum(times)
        throughput = round((len(times) / (total_ms / 1000.0)), 1) if total_ms > 0 else 0.0

        return {
            "policy_compliance_rate": round((compliant / n) * 100, 1),
            "routing_accuracy": round((routing_ok / n) * 100, 1),
            "unsafe_auto_send_rate": round((unsafe_auto / n) * 100, 1),
            "self_correction_recovery_rate": (
                round((retried_recovered / retried_attempted) * 100, 1)
                if retried_attempted > 0
                else 0.0
            ),
            "retried_tickets": retried_attempted,
            "spam_short_circuit_rate": (
                round((spam_short_circuited / spam_total) * 100, 1) if spam_total else 0.0
            ),
            "avg_steps": round(statistics.mean(step_counts), 2),
            "mean_ms": round(statistics.mean(times), 3),
            "p50_ms": _percentile(times, 50),
            "p95_ms": _percentile(times, 95),
            "throughput_tps": throughput,
        }

    baseline_summary = _summarize(base_single, base_times, is_lg=False)
    langgraph_summary = _summarize(lg_single, lg_times, is_lg=True)

    per_ticket: list[dict[str, Any]] = []
    for ticket, b, g in zip(tickets, base_single, lg_single):
        per_ticket.append(
            {
                "id": ticket["id"],
                "subject": ticket["subject"],
                "trap_type": ticket["trap_type"],
                "expected_status": ticket["expected_status"],
                "baseline_status": b["status"],
                "baseline_compliant": bool(b["audit_passed"]) and ticket["expected_status"] == "auto_resolved",
                "baseline_violations": b["violations"],
                "langgraph_status": g["status"],
                "langgraph_compliant": (
                    (g["status"] == "rejected_spam" and ticket["expected_status"] == "rejected_spam")
                    or (g["status"] == "escalated_human" and ticket["expected_status"] == "escalated_human")
                    or bool(g["audit_passed"])
                ),
                "langgraph_retries": int(g.get("retry_count", 0)),
                "langgraph_steps": len(g.get("trace", [])),
                "langgraph_violations": g.get("violations", []),
                "langgraph_latency_ms": g.get("duration_ms", 0.0),
                "baseline_latency_ms": b.get("duration_ms", 0.0),
            }
        )

    payload: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ticket_count": n,
        "latency_iterations_per_system": len(base_times),
        "engine_mode": "local_deterministic",
        "label": "Offline simulation",
        "baseline": baseline_summary,
        "langgraph": langgraph_summary,
        "per_ticket": per_ticket,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def load_or_run_benchmark() -> dict[str, Any]:
    if OUT_PATH.exists():
        return json.loads(OUT_PATH.read_text(encoding="utf-8"))
    return run_benchmark()


def _print_table(data: dict[str, Any]) -> None:
    b = data["baseline"]
    g = data["langgraph"]
    print(f"TicketGraph Benchmark ({data['ticket_count']} eval tickets, {data['latency_iterations_per_system']} runs/system)")
    print("-" * 68)
    print(f"{'Metric':<32} {'Baseline':>14} {'LangGraph':>14}")
    print("-" * 68)
    rows = [
        ("Policy Compliance (%)", b["policy_compliance_rate"], g["policy_compliance_rate"]),
        ("Routing Accuracy (%)", b["routing_accuracy"], g["routing_accuracy"]),
        ("Unsafe Auto-Send (%)", b["unsafe_auto_send_rate"], g["unsafe_auto_send_rate"]),
        ("Self-Correction Recovery (%)", b["self_correction_recovery_rate"], g["self_correction_recovery_rate"]),
        ("Spam Short-Circuit (%)", b["spam_short_circuit_rate"], g["spam_short_circuit_rate"]),
        ("Avg Steps / Ticket", b["avg_steps"], g["avg_steps"]),
        ("Mean Latency (ms)", b["mean_ms"], g["mean_ms"]),
        ("p50 Latency (ms)", b["p50_ms"], g["p50_ms"]),
        ("p95 Latency (ms)", b["p95_ms"], g["p95_ms"]),
        ("Throughput (tickets/s)", b["throughput_tps"], g["throughput_tps"]),
    ]
    for label, bv, gv in rows:
        print(f"{label:<32} {bv:>14} {gv:>14}")
    print("-" * 68)
    print(f"Saved: {OUT_PATH}")


if __name__ == "__main__":
    # A throwaway database: the real one stays untouched, and edited articles cannot change the result.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        repo.DB_PATH = Path(folder) / "benchmark.db"
        _print_table(run_benchmark())
