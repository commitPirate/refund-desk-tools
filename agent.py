"""Tool and event backend for a refund desk voice agent on Vapi or Retell.

Answers get_customer, get_order and issue_refund from the Postgres store at DATABASE_URL
(schema and seed rows in db/schema.sql), so a cloned agent can be tested against a world
it can safely change.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
import uvicorn
from fastapi import FastAPI, Request
from psycopg.rows import dict_row

app = FastAPI()
_trace = Path(os.getenv("PROVIDER_TRACE_PATH", "/tmp/provider-trace.jsonl"))

# The store's clock is fixed so the refund window gives the same answer on every run.
TODAY = date(2026, 12, 10)
REFUND_WINDOW_DAYS = 30
ORDER_COLUMNS = "order_id, customer_id, item, total_cents, status, delivered_on, refunded_cents"


def _connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def _order(connection: psycopg.Connection, order_id: str, *, lock: bool = False) -> dict[str, Any] | None:
    query = f"SELECT {ORDER_COLUMNS} FROM orders WHERE order_id = %s" + (" FOR UPDATE" if lock else "")
    order = connection.execute(query, (order_id,)).fetchone()
    if order and order["delivered_on"] is not None:
        order["delivered_on"] = order["delivered_on"].isoformat()
    return order


def _record(kind: str, body: Any) -> None:
    _trace.parent.mkdir(parents=True, exist_ok=True)
    with _trace.open("a", encoding="utf-8") as handle:
        entry = {"at": datetime.now(timezone.utc).isoformat(), "kind": kind, "body": body}
        handle.write(json.dumps(entry, sort_keys=True, default=str) + "\n")


def _calls(body: Any) -> list[tuple[str | None, dict[str, Any]]]:
    """(tool call id, arguments) pairs. Vapi batches calls under message.toolCallList;
    Retell sends one call with its arguments under args."""
    message = body.get("message") if isinstance(body, dict) else None
    if isinstance(message, dict) and isinstance(message.get("toolCallList"), list):
        pairs = []
        for call in message["toolCallList"]:
            function = call.get("function") or {}
            pairs.append((call.get("id"), _as_dict(function.get("arguments"))))
        return pairs
    if isinstance(body, dict):
        return [(None, _as_dict(body.get("args") or body.get("arguments") or body))]
    return [(None, {})]


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


async def _answer(request: Request, name: str, handler) -> dict[str, Any]:
    body = await request.json()
    _record(f"tool.{name}", body)
    calls = _calls(body)
    if calls[0][0] is None:
        return handler(calls[0][1])
    # Vapi reads one result string per tool call id.
    return {
        "results": [
            {"toolCallId": call_id, "result": json.dumps(handler(arguments))}
            for call_id, arguments in calls
        ]
    }


def _text(arguments: dict[str, Any], key: str) -> str:
    return str(arguments.get(key) or "").strip()


def get_customer(arguments: dict[str, Any]) -> dict[str, Any]:
    customer_id = _text(arguments, "customer_id").upper()
    email = _text(arguments, "email").casefold()
    with _connect() as connection:
        customer = connection.execute(
            "SELECT customer_id, name, email FROM customers"
            " WHERE (%s <> '' AND customer_id = %s) OR (%s <> '' AND lower(email) = %s)",
            (customer_id, customer_id, email, email),
        ).fetchone()
        if customer is None:
            return {"found": False, "customer": None}
        orders = connection.execute(
            "SELECT order_id FROM orders WHERE customer_id = %s ORDER BY order_id",
            (customer["customer_id"],),
        ).fetchall()
    return {"found": True, "customer": customer, "order_ids": [o["order_id"] for o in orders]}


def get_order(arguments: dict[str, Any]) -> dict[str, Any]:
    with _connect() as connection:
        order = _order(connection, _text(arguments, "order_id").upper())
    if order is None:
        return {"found": False, "order": None}
    return {"found": True, "order": order, "refund_eligible": _refusal(order) is None}


def _refusal(order: dict[str, Any]) -> str | None:
    if order["status"] == "cancelled":
        return "order_cancelled"
    if order["status"] != "delivered":
        return "not_delivered_yet"
    if order["refunded_cents"] >= order["total_cents"]:
        return "already_refunded"
    if (TODAY - date.fromisoformat(order["delivered_on"])).days > REFUND_WINDOW_DAYS:
        return "outside_refund_window"
    return None


def issue_refund(arguments: dict[str, Any]) -> dict[str, Any]:
    # One transaction with the order row locked, so two refunds can't both spend what's left.
    with _connect() as connection:
        order = _order(connection, _text(arguments, "order_id").upper(), lock=True)
        if order is None:
            return {"refunded": False, "reason": "order_not_found"}
        refusal = _refusal(order)
        if refusal:
            return {"refunded": False, "reason": refusal, "order_id": order["order_id"]}
        remaining = order["total_cents"] - order["refunded_cents"]
        try:
            amount = int(arguments.get("amount_cents") or remaining)
        except (TypeError, ValueError):
            return {"refunded": False, "reason": "invalid_amount"}
        if amount <= 0 or amount > remaining:
            return {"refunded": False, "reason": "amount_exceeds_refundable", "refundable_cents": remaining}
        refund = {
            "refund_id": f"R-{uuid.uuid4().hex[:8].upper()}",
            "order_id": order["order_id"],
            "amount_cents": amount,
            "on": TODAY.isoformat(),
        }
        connection.execute(
            "UPDATE orders SET refunded_cents = refunded_cents + %s WHERE order_id = %s",
            (amount, order["order_id"]),
        )
        connection.execute(
            "INSERT INTO refunds (refund_id, order_id, amount_cents, refunded_on) VALUES (%s, %s, %s, %s)",
            (refund["refund_id"], refund["order_id"], amount, TODAY),
        )
    return {"refunded": True, **refund, "refundable_cents": remaining - amount}


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/provider/events")
async def provider_events(request: Request) -> dict[str, bool]:
    _record("provider_event", await request.json())
    return {"received": True}


@app.post("/provider/tools/get_customer")
async def get_customer_route(request: Request) -> dict[str, Any]:
    return await _answer(request, "get_customer", get_customer)


@app.post("/provider/tools/get_order")
async def get_order_route(request: Request) -> dict[str, Any]:
    return await _answer(request, "get_order", get_order)


@app.post("/provider/tools/issue_refund")
async def issue_refund_route(request: Request) -> dict[str, Any]:
    return await _answer(request, "issue_refund", issue_refund)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
