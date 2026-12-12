import importlib
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    import agent

    importlib.reload(agent)  # fresh seeded data per test
    return TestClient(agent.app)


def retell(client, tool, **args):
    return client.post(f"/provider/tools/{tool}", json={"name": tool, "args": args, "call": {}}).json()


def test_refund_policy(client):
    assert retell(client, "get_order", order_id="o-101")["refund_eligible"] is True
    assert retell(client, "issue_refund", order_id="O-102")["reason"] == "outside_refund_window"
    assert retell(client, "issue_refund", order_id="O-103")["reason"] == "not_delivered_yet"
    assert retell(client, "issue_refund", order_id="O-104")["reason"] == "already_refunded"
    assert retell(client, "issue_refund", order_id="O-105")["reason"] == "order_cancelled"
    partial = retell(client, "issue_refund", order_id="O-101", amount_cents=2900)
    assert partial["refunded"] is True and partial["refundable_cents"] == 10000
    assert retell(client, "issue_refund", order_id="O-101", amount_cents=10001)["reason"] == "amount_exceeds_refundable"
    assert retell(client, "get_customer", email="Maya.Patel@example.com")["order_ids"] == ["O-101", "O-102"]


def test_vapi_tool_calls_get_one_result_per_call(client):
    body = {"message": {"type": "tool-calls", "toolCallList": [
        {"id": "call_1", "function": {"name": "get_order", "arguments": {"order_id": "O-106"}}},
        {"id": "call_2", "function": {"name": "get_order", "arguments": json.dumps({"order_id": "O-999"})}},
    ]}}
    results = client.post("/provider/tools/get_order", json=body).json()["results"]
    assert [r["toolCallId"] for r in results] == ["call_1", "call_2"]
    assert json.loads(results[0]["result"])["found"] is True
    assert json.loads(results[1]["result"])["found"] is False
