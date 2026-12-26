from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend import evals
from backend.api.deps import Admin, User
from backend.benchmark import load_or_run_benchmark, run_benchmark

router = APIRouter(prefix="/api", tags=["evals"])


@router.get("/evals")
def results(_: User) -> dict[str, Any]:
    return {"simulation": evals.load("simulation"), "llm": evals.load("llm")}


@router.post("/evals/run")
def run_simulation(_: Admin) -> dict[str, Any]:
    """Offline only. A real LLM run takes minutes and quota: python -m backend.evals --mode llm"""
    return evals.run("simulation")


@router.get("/benchmark")
def benchmark(_: User) -> dict[str, Any]:
    return load_or_run_benchmark()


@router.post("/benchmark/run")
def rerun_benchmark(_: Admin) -> dict[str, Any]:
    return run_benchmark()
