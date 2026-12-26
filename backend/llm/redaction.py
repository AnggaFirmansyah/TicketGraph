"""Find and mask credentials before text reaches the LLM, the database, the logs or the UI."""

from __future__ import annotations

import re
from typing import Any

API_KEY_RE = re.compile(
    r"\b(?:sk[-_][\w-]{8,}|(?:pk|rk)_(?:live|test)_\w{8,}|tok_[\w-]{8,}|gh[a-z]_\w{20,}|github_pat_\w{20,}"
    r"|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|xox[a-z]-[\w-]{10,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)"
    r"|(?<=Bearer )[\w.~+/=-]{16,}"
)
CARD_RE = re.compile(r"\b(?:\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}|3[47]\d{2}[ -]?\d{6}[ -]?\d{5})\b")
# "password: x", "password is x", "kata sandi saya adalah x", "passwordnya x1".
# ponytail: pattern-based, so a bare letters-only password with no "is"/":" before it is missed.
LABELED_SECRET_RE = re.compile(
    r"\b(?:password|passwd|pwd|passphrase|(?:kata )?sandi|api[ _-]?key|token|secret)(?:-?nya)?(?:\s+saya)?"
    r"(?:\s*[:=]\s*(?!https?:)"
    r"|\s+(?:is|was|adalah|yaitu)\s+(?!(?:not|no|now|still|wrong|incorrect|correct|invalid|expired|rejected|being|"
    r"reset|changed|exposed|leaked|stolen|compromised|broken|tidak|salah|sudah|bocor)\b)"
    r"|\s+(?=\S*\d)(?=\S*[a-z]))"
    r"(\S{4,}?)(?=[.,;:!?\"')]*(?:\s|$))",
    re.IGNORECASE,
)
REDACTION_MARKER_RE = re.compile(r"\[REDACTED-\w+\]")


def find_secrets(text: str) -> list[str]:
    # Finding one blocks a reply outright, so a labeled word ("password: open settings")
    # only counts when it looks like a real credential. redact_pii() is broader on purpose.
    labeled = [v for v in LABELED_SECRET_RE.findall(text) if re.search(r"[\d!@#$%^&*]", v)]
    return API_KEY_RE.findall(text) + CARD_RE.findall(text) + labeled


def redact_pii(text: str) -> str:
    text = API_KEY_RE.sub("[REDACTED-SECRET]", text)
    text = CARD_RE.sub("[REDACTED-CARD]", text)
    return LABELED_SECRET_RE.sub(lambda m: m[0][: m.start(1) - m.start()] + "[REDACTED-SECRET]", text)


def redact_obj(value: Any) -> Any:
    """redact_pii() for every string inside a JSON-like value."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    return value
