"""Fake shop API for development and tests. Run: python -m backend.mock_store

Fixed cases: 12345678 shipped, 23456789 delivered, 45678901 processing (all andi@example.com),
34567890 belongs to budi@example.com, 40100000 answers 401, 50400000 hangs, anything else 404.
"""

from __future__ import annotations

import os
import time

from fastapi import FastAPI, Header, HTTPException

STORE_TOKEN = os.getenv("STORE_API_TOKEN", "mock-store-token")
SLOW_SECONDS = 6.0

ORDERS = {
    "12345678": ("andi@example.com", "shipped", "JNE", "2027-01-04", 250.0),
    "23456789": ("andi@example.com", "delivered", "SiCepat", "2026-12-20", 35.0),
    "45678901": ("andi@example.com", "processing", None, "2027-01-08", 120.0),
    "34567890": ("budi@example.com", "shipped", "J&T", "2027-01-02", 90.0),
}

app = FastAPI(title="Mock store")


@app.get("/orders/{order_id}")
def get_order(order_id: str, authorization: str = Header(""), x_customer_id: str = Header("")) -> dict:
    if authorization != f"Bearer {STORE_TOKEN}" or order_id == "40100000":
        raise HTTPException(401, "Invalid store token")
    if order_id == "50400000":
        time.sleep(SLOW_SECONDS)
        raise HTTPException(504, "Too slow")
    if order_id not in ORDERS:
        raise HTTPException(404, "Order not found")
    owner, status, courier, eta, total = ORDERS[order_id]
    if owner != x_customer_id:
        raise HTTPException(403, "Order belongs to another customer")
    return {"order_id": order_id, "status": status, "courier": courier, "estimated_arrival": eta, "total": total}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("STORE_HOST", "127.0.0.1"), port=int(os.getenv("STORE_PORT", "8001")))
