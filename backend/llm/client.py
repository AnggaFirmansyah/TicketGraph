"""OpenAI-compatible chat client for OpenAI, Gemini and Ollama."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx
from dotenv import load_dotenv

from backend.llm.errors import RETRYABLE, LLMError, error_code
from backend.llm.redaction import redact_obj

load_dotenv()
logger = logging.getLogger(__name__)

LOCAL_MODE = "local_deterministic"
TIMEOUT_SECONDS = 20.0
RETRY_DELAYS = (2.0, 6.0)
PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.5-flash-lite"),
    "ollama": ("http://127.0.0.1:11434/v1", "llama3.2"),
}

_pace_lock = threading.Lock()
_next_slot = 0.0


_forced_offline: ContextVar[bool] = ContextVar("forced_offline", default=False)


@contextmanager
def offline_mode() -> Iterator[None]:
    """Ignore the configured LLM, for simulations."""
    token = _forced_offline.set(True)
    try:
        yield
    finally:
        _forced_offline.reset(token)


def get_engine_mode() -> str:
    if _forced_offline.get():
        return LOCAL_MODE
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if provider in PROVIDERS and (api_key or provider == "ollama"):
        return f"llm_{provider}"
    return LOCAL_MODE


def default_model() -> str:
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    return os.getenv("LLM_MODEL", "").strip() or PROVIDERS.get(provider, ("", ""))[1]


def _wait_for_slot() -> None:
    """Space calls evenly when LLM_RPM is set. Free Gemini keys allow 15 requests per minute.

    ponytail: per process; share it through the database if the API ever runs several workers.
    """
    global _next_slot
    rpm = float(os.getenv("LLM_RPM") or 0)
    if rpm <= 0:
        return
    with _pace_lock:
        now = time.monotonic()
        wait = max(0.0, _next_slot - now)
        _next_slot = max(now, _next_slot) + 60.0 / rpm
    time.sleep(wait)


def chat(
    messages: list[dict[str, Any]],
    *,
    model: str = "",
    tools: list[dict[str, Any]] | None = None,
    schema: dict[str, Any] | None = None,
    deadline: float | None = None,
) -> tuple[dict[str, Any], int]:
    """Return (assistant message, total tokens). Raises LLMError.

    401/403 and timeouts are not retried; 429 and 5xx are retried twice, never past `deadline`.
    """
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip() or PROVIDERS[provider][0]
    payload: dict[str, Any] = {
        "model": model or default_model(),
        "messages": redact_obj(messages),
        "temperature": 0.1,
    }
    if tools:
        payload["tools"] = tools
    if schema:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": schema.get("title", "result"), "strict": True, "schema": schema},
        }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    for attempt in range(len(RETRY_DELAYS) + 1):
        _wait_for_slot()
        timeout = TIMEOUT_SECONDS
        if deadline is not None:
            timeout = min(timeout, deadline - time.time())
            if timeout <= 0:
                raise LLMError("LLM_TIMEOUT")
        try:
            resp = httpx.post(
                f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=timeout
            )
            resp.raise_for_status()
            data = resp.json()
            message = data["choices"][0]["message"]
            if not message.get("tool_calls") and not message["content"].strip():
                raise ValueError("empty message")
            return message, int((data.get("usage") or {}).get("total_tokens") or 0)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, LookupError, TypeError, AttributeError) as exc:
            code = error_code(exc)
            logger.warning("LLM call failed: %s (attempt %d)", code, attempt + 1)
            if code not in RETRYABLE or attempt == len(RETRY_DELAYS):
                raise LLMError(code) from None
            delay = RETRY_DELAYS[attempt]
            if deadline is not None and time.time() + delay >= deadline:
                raise LLMError(code) from None
            time.sleep(delay)
    raise AssertionError("unreachable")
