from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend import users
from backend.api.deps import COOKIE, User, login_limit
from backend.db import repositories as repo

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(payload: Login, request: Request, response: Response) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    login_limit.check(client, count=False)
    session = users.login(payload.email, payload.password)
    if not session:
        login_limit.check(client)  # only failures count, so a team behind one IP can log in together
        raise HTTPException(401, "Wrong email or password.")
    token, user = session
    response.set_cookie(
        COOKIE,
        token,
        max_age=users.SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=os.getenv("COOKIE_SECURE", "").lower() in ("1", "true"),
    )
    return user


@router.post("/logout", status_code=204)
def logout(response: Response, tg_session: Annotated[str | None, Cookie()] = None) -> None:
    if tg_session:
        repo.delete_session(users.hash_token(tg_session))
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: User) -> dict[str, Any]:
    return user
