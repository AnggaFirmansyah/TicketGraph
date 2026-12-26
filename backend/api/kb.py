from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.api.deps import Admin, User
from backend.db import repositories as repo
from backend.llm.redaction import find_secrets

router = APIRouter(prefix="/api/kb", tags=["kb"])
KbCategory = Literal["billing", "security", "bug", "how_to", "order"]


class ArticleBody(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    category: KbCategory
    language: Literal["id", "en"]
    body: str = Field(min_length=10, max_length=8000)


class NewArticle(ArticleBody):
    id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,39}$")


def _save(article_id: str, article: ArticleBody) -> dict[str, Any]:
    if find_secrets(f"{article.title} {article.body}"):
        raise HTTPException(422, "The article contains a password, API key, token or card number.")
    repo.save_article({**article.model_dump(), "id": article_id})
    return next(a for a in repo.list_articles() if a["id"] == article_id)


def _exists(article_id: str) -> bool:
    return any(a["id"] == article_id for a in repo.list_articles())


@router.get("")
def list_articles(_: User) -> list[dict[str, Any]]:
    return repo.list_articles()


@router.get("/search")
def search(q: str, _: User, category: KbCategory | None = None, language: Literal["id", "en"] | None = None) -> list:
    """The same search the agent uses."""
    return repo.search_articles(q[:300], category, language)


@router.post("", status_code=201)
def create(article: NewArticle, _: Admin) -> dict[str, Any]:
    if _exists(article.id):
        raise HTTPException(409, "An article with this ID already exists.")
    return _save(article.id, article)


@router.put("/{article_id}")
def update(article_id: str, article: ArticleBody, _: Admin) -> dict[str, Any]:
    if not _exists(article_id):
        raise HTTPException(404, "Article not found")
    return _save(article_id, article)


@router.delete("/{article_id}", status_code=204)
def delete(article_id: str, _: Admin) -> None:
    if not repo.delete_article(article_id):
        raise HTTPException(404, "Article not found")
