"""Login check, role check and rate limits shared by the routes."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Annotated, Any

from fastapi import Cookie, Depends, HTTPException

from backend.db import repositories as repo
from backend.users import hash_token

COOKIE = "tg_session"


def current_user(tg_session: Annotated[str | None, Cookie()] = None) -> dict[str, Any]:
    user = repo.get_session_user(hash_token(tg_session)) if tg_session else None
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


def admin_user(user: Annotated[dict[str, Any], Depends(current_user)]) -> dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user


User = Annotated[dict[str, Any], Depends(current_user)]
Admin = Annotated[dict[str, Any], Depends(admin_user)]


class RateLimit:
    """Sliding window. ponytail: in memory, so it resets on restart and assumes one API process."""

    def __init__(self, limit: int, seconds: float) -> None:
        self.limit, self.seconds = limit, seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, count: bool = True) -> None:
        """Raise 429 when `key` is over the limit. With count=False this attempt itself is not counted."""
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:
                self._hits = defaultdict(deque, {k: v for k, v in self._hits.items() if v and now - v[-1] < self.seconds})
            hits = self._hits[key]
            while hits and now - hits[0] >= self.seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                wait = int(self.seconds - (now - hits[0])) + 1
                raise HTTPException(429, f"Too many requests. Try again in {wait} seconds.", {"Retry-After": str(wait)})
            if count:
                hits.append(now)


login_limit = RateLimit(10, 60)
ticket_limit = RateLimit(30, 60)
