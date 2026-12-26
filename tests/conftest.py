"""Every test gets its own database, no LLM and no real .env values."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend import users
from backend.api import app, deps
from backend.db import repositories as repo
from backend.evals import local_store

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(repo, "DB_PATH", tmp_path / "tickets.db")
    for name in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_RPM", "ADMIN_EMAIL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    for limit in (deps.login_limit, deps.ticket_limit):
        limit._hits.clear()


@pytest.fixture(scope="session")
def store():
    with local_store():
        yield


class Api(TestClient):
    def login(self, email: str) -> Api:
        assert self.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
        return self

    def new_ticket(self, subject: str, body: str, customer: str = "andi@example.com") -> dict:
        res = self.post(
            "/api/tickets",
            json={"customer_id": customer, "customer_name": "Andi", "subject": subject, "body": body},
        )
        assert res.status_code == 202, res.text
        return res.json()

    def wait(self, ticket_id: str) -> dict:
        """The ticket once its latest run has stopped."""
        for _ in range(400):
            ticket = self.get(f"/api/tickets/{ticket_id}").json()
            if ticket["runs"][0]["status"] not in ("queued", "running"):
                return ticket
            time.sleep(0.02)
        raise AssertionError("run did not stop")


@pytest.fixture
def anon():
    with Api(app) as client:
        yield client


@pytest.fixture
def operator(anon):
    users.set_user("operator@example.com", PASSWORD, "operator")
    return anon.login("operator@example.com")


@pytest.fixture
def admin(anon):
    return anon.login("admin@ticketgraph.local")
