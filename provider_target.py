"""Create and delete the temporary refund desk agent for one test world.

The test platform runs `provision` before the world starts and `destroy` after it ends. It passes
the world's signed tool and event URLs and the provider key in the environment; ALK_PROVIDER says
which provider (vapi or retell) to create the agent on.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROMPT = (
    "You are the refund desk voice agent for an online store. Callers phone in to check orders "
    "and get refunds.\n"
    "1. Ask for the order number first and look it up with get_order before anything else.\n"
    "2. Use get_customer when you need the caller's account, by customer ID or email.\n"
    "3. Refund an order with issue_refund only when get_order says it is refund eligible. "
    "If issue_refund refuses, tell the caller the reason in plain words.\n"
    "4. Never ask for or read back card numbers.\n"
    "5. Keep each answer to one or two short sentences."
)
FIRST_MESSAGE = "Hi, this is the refund desk. What's your order number?"

TOOLS = [
    {
        "name": "get_customer",
        "description": "Look up the caller's account by customer ID or email.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string", "description": "The customer's ID, e.g. C-001"},
                "email": {"type": "string", "description": "The customer's email"},
            },
        },
    },
    {
        "name": "get_order",
        "description": "Look up an order and whether it can be refunded.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "The order ID, e.g. O-104"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "issue_refund",
        "description": "Refund an order, in full unless an amount is given.",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order ID to refund"},
                "amount_cents": {"type": "integer", "description": "Refund amount in cents"},
            },
            "required": ["order_id"],
        },
    },
]

BASES = {"vapi": "https://api.vapi.ai", "retell": "https://api.retellai.com"}


def request(provider: str, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    key = os.environ["VAPI_API_KEY" if provider == "vapi" else "RETELL_API_KEY"]
    req = Request(
        BASES[provider] + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "refund-desk-tools/1.0",
        },
    )
    try:
        with urlopen(req, timeout=30) as response:
            raw = response.read()
    except HTTPError as exc:
        if method == "DELETE" and exc.code == 404:
            return {}
        raise
    return json.loads(raw) if raw else {}


def _tool_url(name: str) -> str:
    return os.environ["ALK_TOOL_BASE_URL"].rstrip("/") + "/" + name


def provision_vapi(context: dict[str, Any]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    created = request(
        "vapi",
        "POST",
        "/assistant",
        {
            "name": context["provider_resource_prefix"],
            "firstMessage": FIRST_MESSAGE,
            "server": {"url": os.environ["ALK_EVENT_URL"]},
            "model": {
                "provider": "openai",
                "model": "gpt-4o-mini",
                "messages": [{"role": "system", "content": PROMPT}],
                "tools": [
                    {"type": "function", "function": tool, "server": {"url": _tool_url(tool["name"])}}
                    for tool in TOOLS
                ],
            },
            "voice": {"provider": "vapi", "voiceId": "Elliot"},
            "metadata": {"alk_attempt_id": context["attempt_id"], "alk_world_id": context["world_id"]},
        },
    )
    target = {"kind": "assistant", "id": created["id"]}
    return target, [{**target, "owned": True}]


def provision_retell(context: dict[str, Any]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    llm = request(
        "retell",
        "POST",
        "/create-retell-llm",
        {
            "general_prompt": PROMPT,
            "begin_message": FIRST_MESSAGE,
            "general_tools": [
                {"type": "custom", "url": _tool_url(tool["name"]), "method": "POST", **tool}
                for tool in TOOLS
            ]
            + [{"type": "end_call", "name": "end_call", "description": "End the call once the caller is done."}],
        },
    )
    llm_id = llm["llm_id"]
    try:
        agent = request(
            "retell",
            "POST",
            "/create-agent",
            {
                "agent_name": context["provider_resource_prefix"],
                "voice_id": "11labs-Adrian",
                "response_engine": {"type": "retell-llm", "llm_id": llm_id},
                "webhook_url": os.environ["ALK_EVENT_URL"],
            },
        )
    except Exception:
        request("retell", "DELETE", f"/delete-retell-llm/{llm_id}")
        raise
    target = {"kind": "voice_agent", "id": agent["agent_id"]}
    return target, [{"kind": "retell_llm", "id": llm_id, "owned": True}, {**target, "owned": True}]


def provision() -> None:
    provider = os.environ["ALK_PROVIDER"]
    context = json.loads(Path(os.environ["ALK_PROVIDER_CONTEXT"]).read_text())
    target, resources = {"vapi": provision_vapi, "retell": provision_retell}[provider](context)
    receipt = {
        "schema_version": "1",
        "provider": provider,
        "attempt_id": context["attempt_id"],
        "world_id": context["world_id"],
        "target": target,
        "resources": resources,
        "cleanup": {"receipt_version": "1", "idempotency_key": context["idempotency_key"]},
        "metadata": {"fixture": "refund_desk"},
    }
    Path(os.environ["ALK_PROVIDER_OUTPUT"]).write_text(json.dumps(receipt))


def destroy() -> None:
    receipt = json.loads(Path(os.environ["ALK_PROVIDER_RECEIPT"]).read_text())
    provider = receipt["provider"]
    paths = {
        "assistant": "/assistant/{}",
        "voice_agent": "/delete-agent/{}",
        "retell_llm": "/delete-retell-llm/{}",
    }
    for resource in reversed(receipt["resources"]):
        request(provider, "DELETE", paths[resource["kind"]].format(resource["id"]))


if __name__ == "__main__":
    {"provision": provision, "destroy": destroy}[sys.argv[1]]()
