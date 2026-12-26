from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter

from backend.api.deps import Admin
from backend.db import repositories as repo
from backend.llm import client as llm
from backend.llm.errors import LLMError
from backend.settings import AgentSettings, get_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _payload(settings: AgentSettings) -> dict[str, Any]:
    mode = llm.get_engine_mode()
    return {**settings.model_dump(), "engine_mode": mode, "default_model": llm.default_model()}


@router.get("")
def read(_: Admin) -> dict[str, Any]:
    return _payload(get_settings())


@router.put("")
def write(settings: AgentSettings, _: Admin) -> dict[str, Any]:
    repo.save_settings(settings.model_dump())
    return _payload(settings)


@router.post("/test")
def test_connection(_: Admin) -> dict[str, Any]:
    """One tiny LLM call with the saved model."""
    if llm.get_engine_mode() == llm.LOCAL_MODE:
        return {"ok": False, "error_code": "LLM_NOT_CONFIGURED"}
    started = time.perf_counter()
    try:
        llm.chat([{"role": "user", "content": "Reply with: ok"}], model=get_settings().model, deadline=time.time() + 15)
    except LLMError as exc:
        return {"ok": False, "error_code": exc.code}
    return {"ok": True, "duration_ms": round((time.perf_counter() - started) * 1000)}
