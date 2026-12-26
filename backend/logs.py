"""JSON log lines with run_id and without sensitive data."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from backend.llm.redaction import redact_pii


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_pii(record.getMessage()),
        }
        if run_id := getattr(record, "run_id", None):
            entry["run_id"] = run_id
        if record.exc_info:
            entry["error"] = redact_pii(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("backend")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
