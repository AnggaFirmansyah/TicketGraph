"""Accounts. Add or update one: python -m backend.users EMAIL {operator,admin}"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import logging
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from backend.db import repositories as repo

SESSION_HOURS = 12
MIN_PASSWORD = 10
logger = logging.getLogger(__name__)
_hasher = PasswordHasher()
# Checked when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex())


def set_user(email: str, password: str, role: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password needs at least {MIN_PASSWORD} characters.")
    repo.create_user(email, _hasher.hash(password), role)


def login(email: str, password: str) -> tuple[str, dict] | None:
    """Return (session token, user), or None when the credentials are wrong."""
    user = repo.get_user_by_email(email)
    try:
        _hasher.verify(user["password_hash"] if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return None
    if not user:
        return None
    token = secrets.token_urlsafe(32)
    repo.create_session(hash_token(token), user["id"], SESSION_HOURS)
    return token, {"id": user["id"], "email": user["email"], "role": user["role"]}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_admin() -> None:
    """First start only: use ADMIN_PASSWORD, or generate one into a file next to the database."""
    if repo.count_users():
        return
    email = os.getenv("ADMIN_EMAIL") or "admin@ticketgraph.local"
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        password = secrets.token_urlsafe(12)
        path = repo.DB_PATH.with_name("initial_admin_password.txt")
        path.touch(mode=0o600)
        path.write_text(f"{email}\n{password}\n", encoding="utf-8")
        logger.info("created %s; the first login is in %s", email, path.name)
    set_user(email, password, "admin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("role", choices=["operator", "admin"])
    args = parser.parse_args()
    set_user(args.email, getpass.getpass("Password: "), args.role)
    print(f"Saved {args.email} as {args.role}.")
