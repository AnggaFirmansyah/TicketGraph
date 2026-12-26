"""One code per way an LLM call can fail, so a bad key never looks like a timeout."""

from __future__ import annotations

import httpx


class LLMError(Exception):
    """Carries only the code: exception text can include the URL or the response body."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


RETRYABLE = {"LLM_RATE_LIMITED", "LLM_SERVER_ERROR"}


def error_code(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "LLM_TIMEOUT"
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return "LLM_AUTH_FAILED"
        if status == 429:
            return "LLM_RATE_LIMITED"
        # Gemini answers 400, not 401, when the API key is invalid.
        if status == 400 and "API_KEY_INVALID" in exc.response.text:
            return "LLM_AUTH_FAILED"
        return "LLM_SERVER_ERROR" if status >= 500 else "LLM_REQUEST_REJECTED"
    if isinstance(exc, (httpx.HTTPError, httpx.InvalidURL)):
        return "LLM_UNREACHABLE"
    return "LLM_BAD_RESPONSE"
