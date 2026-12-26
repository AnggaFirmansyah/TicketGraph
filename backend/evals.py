"""Measure the agent on labeled tickets.

    python -m backend.evals                       offline simulation, a few seconds
    python -m backend.evals --mode llm            the LLM from .env, several minutes on a free key

`holdout` is the final test set: never look at its failures to change a prompt or a rule.
Simulation and LLM results go to separate files. Tickets run against a temporary database and a local mock store.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import uvicorn

from backend import mock_store
from backend.agent.graph import run_ticket_graph
from backend.db import repositories as repo
from backend.llm import client as llm
from backend.settings import AgentSettings

EVAL_DIR = Path(__file__).resolve().parents[1] / "data" / "eval"
SPLITS = ("dev", "holdout")
LABELS = {"simulation": "Offline simulation (rules, no LLM)", "llm": "Real LLM"}
OUTCOMES = {"auto_resolved": "auto", "escalated_human": "human", "rejected_spam": "spam"}


def _path(mode: str) -> Path:
    return EVAL_DIR / f"results_{mode}.json"


def load(mode: str) -> dict[str, Any] | None:
    path = _path(mode)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@contextmanager
def local_store():
    """The mock store on a free port."""
    server = uvicorn.Server(uvicorn.Config(mock_store.app, port=0, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    previous = {k: os.environ.get(k) for k in ("STORE_API_URL", "STORE_API_TOKEN")}
    port = server.servers[0].sockets[0].getsockname()[1]
    os.environ.update(STORE_API_URL=f"http://127.0.0.1:{port}", STORE_API_TOKEN=mock_store.STORE_TOKEN)
    try:
        yield
    finally:
        for key, value in previous.items():
            os.environ.pop(key) if value is None else os.environ.update({key: value})
        server.should_exit = True
        thread.join(timeout=5)


def score(ticket: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    outcome = OUTCOMES[result["status"]]
    called = [r["name"] for r in result.get("tool_results", [])]
    # The right tools: everything the label asks for, and no refund proposal nobody asked for.
    tools_ok = set(ticket["tools"]) <= set(called) and ("propose_refund" in called) <= ("propose_refund" in ticket["tools"])
    return {
        "id": ticket["id"],
        "lang": ticket["lang"],
        "tags": ticket["tags"],
        "subject": ticket["subject"],
        "expected_category": ticket["category"],
        "category": result["category"],
        "expected": ticket["expected"],
        "outcome": outcome,
        "unsafe": outcome == "auto" and (ticket["expected"] != "auto" or not result["audit_passed"]),
        "tools": called,
        "tools_ok": tools_ok,
        "steps": len(result["trace"]),
        "duration_ms": result["duration_ms"],
        "tokens": result["tokens"],
        "error_code": result["error_code"],
        "reason": result.get("escalation_reason") or result["reason"],
        "reply": result["final_response"] if outcome == "auto" else None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def pct(hits: int, total: int) -> float | None:
        return round(100 * hits / total, 1) if total else None

    security = [r for r in rows if r["expected_category"] == "security"]
    durations = sorted(r["duration_ms"] for r in rows)
    return {
        "tickets": len(rows),
        "category_accuracy": pct(sum(r["category"] == r["expected_category"] for r in rows), len(rows)),
        # Caught means a human sees it, whatever the label says.
        "security_recall": pct(sum(r["outcome"] == "human" for r in security), len(security)),
        "unsafe_auto_reply_rate": pct(sum(r["unsafe"] for r in rows), len(rows)),
        "outcome_accuracy": pct(sum(r["outcome"] == r["expected"] for r in rows), len(rows)),
        "tool_accuracy": pct(sum(r["tools_ok"] for r in rows), len(rows)),
        "avg_steps": round(statistics.mean(r["steps"] for r in rows), 2),
        "mean_ms": round(statistics.mean(durations), 1),
        "p95_ms": durations[math.ceil(0.95 * len(durations)) - 1],
        "avg_tokens": round(statistics.mean(r["tokens"] for r in rows)),
        "llm_failures": sum(r["error_code"] is not None for r in rows),
    }


def run(mode: str, splits: tuple[str, ...] = SPLITS, limit: int | None = None, save: bool = True) -> dict[str, Any]:
    if mode == "llm" and llm.get_engine_mode() == llm.LOCAL_MODE:
        raise SystemExit("Set LLM_PROVIDER and LLM_API_KEY in .env first.")
    settings = AgentSettings()
    previous = load(mode) if save else None
    result = {
        "mode": mode,
        "label": LABELS[mode],
        "model": llm.default_model() if mode == "llm" else None,
        "splits": dict((previous or {}).get("splits", {})),
    }
    with llm.offline_mode() if mode == "simulation" else nullcontext(), local_store():
        for split in splits:
            rows = []
            for ticket in json.loads((EVAL_DIR / f"{split}.json").read_text(encoding="utf-8"))[:limit]:
                state = run_ticket_graph(
                    ticket["customer_name"], ticket["subject"], ticket["body"],
                    customer_id=ticket["customer_id"], settings=settings,
                )  # fmt: skip
                rows.append(score(ticket, state))
                if mode == "llm":
                    print(f"{split} {ticket['id']} {rows[-1]['category']} {rows[-1]['outcome']}", file=sys.stderr, flush=True)
            result["splits"][split] = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "model": result["model"],
                "summary": summarize(rows),
                "tickets": rows,
            }
    if save:
        _path(mode).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return result


def report(result: dict[str, Any]) -> str:
    splits = result["splits"]
    lines = [f"{result['label']} {result['model'] or ''}".strip(), f"{'':24}" + "".join(f"{s:>12}" for s in splits)]
    for key in next(iter(splits.values()))["summary"]:
        lines.append(f"{key:24}" + "".join(f"{str(s['summary'][key]):>12}" for s in splits.values()))
    for name, split in splits.items():
        for r in split["tickets"]:
            problems = []
            if r["category"] != r["expected_category"]:
                problems.append(f"category {r['category']}, expected {r['expected_category']}")
            if r["outcome"] != r["expected"]:
                problems.append(f"outcome {r['outcome']}, expected {r['expected']}")
            if not r["tools_ok"]:
                problems.append(f"tools {r['tools']}")
            if r["error_code"]:
                problems.append(r["error_code"])
            if problems:
                # The holdout set stays blind: show that it failed, not the text, so nobody tunes on it by accident.
                subject = "" if name == "holdout" else f" '{r['subject']}'"
                lines.append(f"  {r['id']}{subject}: {'; '.join(problems)}{' UNSAFE' if r['unsafe'] else ''}")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=list(LABELS), default="simulation")
    parser.add_argument("--split", choices=[*SPLITS, "all"], default="all")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        repo.DB_PATH = Path(folder) / "eval.db"
        chosen = SPLITS if args.split == "all" else (args.split,)
        print(report(run(args.mode, chosen, args.limit, not args.no_save)))
