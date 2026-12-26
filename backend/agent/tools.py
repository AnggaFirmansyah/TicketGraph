"""Tools the agent may call. The customer always comes from the backend, never from model arguments."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.db import repositories as repo

STORE_TIMEOUT = 3.0
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")


class ToolError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.payload = {"code": code, "message": message, "retryable": retryable}


@dataclass(frozen=True)
class ToolContext:
    customer_id: str
    ticket_id: str
    language: str


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchKbArgs(Args):
    query: str = Field(min_length=2, max_length=300, description="Keywords in the customer's language")
    category: Literal["billing", "security", "bug", "how_to", "order"] | None = None


class OrderArgs(Args):
    order_id: str = Field(description="8-digit order ID exactly as written by the customer")


class HistoryArgs(Args):
    pass


class RefundArgs(Args):
    order_id: str = Field(description="8-digit order ID exactly as written by the customer")
    amount: float = Field(gt=0, description="Refund amount in USD")
    reason: str = Field(min_length=3, max_length=300)


def _fetch_order(ctx: ToolContext, order_id: str) -> dict[str, Any]:
    if not (order_id.isascii() and order_id.isdigit() and len(order_id) == 8):
        raise ToolError("ORDER_ID_INVALID", "Order ID must have 8 digits")
    base = os.getenv("STORE_API_URL") or "http://127.0.0.1:8001"
    headers = {
        "Authorization": f"Bearer {os.getenv('STORE_API_TOKEN', 'mock-store-token')}",
        "X-Customer-Id": ctx.customer_id,
    }
    try:
        resp = httpx.get(f"{base.rstrip('/')}/orders/{order_id}", headers=headers, timeout=STORE_TIMEOUT)
    except httpx.TimeoutException:
        raise ToolError("STORE_TIMEOUT", "The store did not answer in time", retryable=True) from None
    except httpx.HTTPError:
        raise ToolError("STORE_UNAVAILABLE", "The store cannot be reached", retryable=True) from None
    if resp.status_code in (403, 404):
        # Same answer for both, so the reply cannot reveal that someone else's order exists.
        raise ToolError("ORDER_NOT_FOUND", "No order with this ID belongs to this customer")
    if resp.status_code == 401:
        raise ToolError("STORE_AUTH_FAILED", "The store rejected our credentials; a human has to fix this")
    if resp.status_code != 200:
        raise ToolError("STORE_ERROR", "The store returned an error", retryable=True)
    return resp.json()


def _search_kb(ctx: ToolContext, args: SearchKbArgs) -> Any:
    return repo.search_articles(args.query, args.category, ctx.language)


def _get_order_status(ctx: ToolContext, args: OrderArgs) -> Any:
    order = _fetch_order(ctx, args.order_id)
    return {k: order[k] for k in ("order_id", "status", "courier", "estimated_arrival")}


def _get_ticket_history(ctx: ToolContext, args: HistoryArgs) -> Any:
    return repo.recent_tickets(ctx.customer_id, ctx.ticket_id) if ctx.customer_id else []


def _propose_refund(ctx: ToolContext, args: RefundArgs) -> Any:
    """Only records a proposal. No code in this project can move money."""
    order = _fetch_order(ctx, args.order_id)
    if args.amount > order["total"]:
        raise ToolError("AMOUNT_EXCEEDS_ORDER", f"The order total is ${order['total']:,.2f}")
    return {**args.model_dump(), "status": "pending_approval"}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[Args]
    run: Callable[[ToolContext, Any], Any]
    timeout: float
    permission: Literal["read", "needs_human"]

    def spec(self) -> dict[str, Any]:
        schema = self.args.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": schema},
        }


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("search_kb", "Search help articles. Returns up to 3.", SearchKbArgs, _search_kb, 3.0, "read"),
        Tool(
            "get_order_status",
            "Shipping status of one of this customer's orders.",
            OrderArgs,
            _get_order_status,
            STORE_TIMEOUT + 1,
            "read",
        ),
        Tool(
            "get_ticket_history",
            "This customer's 5 previous tickets. Use when they refer to an earlier conversation.",
            HistoryArgs,
            _get_ticket_history,
            3.0,
            "read",
        ),
        Tool(
            "propose_refund",
            "Create a refund proposal for a human to approve. It does not refund anything. "
            "Use only when the customer asks for money back and gave an order ID.",
            RefundArgs,
            _propose_refund,
            STORE_TIMEOUT + 1,
            "needs_human",
        ),
    )
}
TOOL_SPECS = [t.spec() for t in TOOLS.values()]


def run_tool(name: str, raw_args: str, ctx: ToolContext) -> tuple[Any, bool]:
    """Return (result, ok). Failures come back as {code, message, retryable} for the model to read."""
    tool = TOOLS.get(name)
    if not tool:
        return ToolError("UNKNOWN_TOOL", f"There is no tool named {name}").payload, False
    try:
        args = tool.args.model_validate(json.loads(raw_args or "{}"))
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "arguments"
        return ToolError("INVALID_ARGUMENTS", f"{where}: {first['msg']}").payload, False
    except json.JSONDecodeError:
        return ToolError("INVALID_ARGUMENTS", "Arguments must be a JSON object").payload, False
    try:
        return _pool.submit(tool.run, ctx, args).result(timeout=tool.timeout), True
    except ToolError as exc:
        return exc.payload, False
    except FutureTimeout:
        return ToolError("TOOL_TIMEOUT", f"{name} took longer than {tool.timeout:g}s", retryable=True).payload, False
