"""Limits an admin can change. The upper bounds are the PRD maximums."""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.db import repositories as repo


class AgentSettings(BaseModel):
    model: str = Field(default="", max_length=100)  # empty: use LLM_MODEL from .env
    confidence_threshold: float = Field(default=0.7, ge=0, le=1)
    max_tool_calls: int = Field(default=5, ge=1, le=5)
    max_revisions: int = Field(default=2, ge=0, le=2)
    timeout_seconds: int = Field(default=60, ge=10, le=60)


def get_settings() -> AgentSettings:
    return AgentSettings(**repo.load_settings())
