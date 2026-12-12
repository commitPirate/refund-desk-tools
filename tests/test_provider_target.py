import json

import pytest

import provider_target


@pytest.fixture
def world(tmp_path, monkeypatch):
    context = {"provider_resource_prefix": "alk-job-w1", "attempt_id": "a1", "world_id": "w1", "idempotency_key": "k1"}
    (tmp_path / "context.json").write_text(json.dumps(context))
    monkeypatch.setenv("ALK_PROVIDER_CONTEXT", str(tmp_path / "context.json"))
    monkeypatch.setenv("ALK_PROVIDER_OUTPUT", str(tmp_path / "receipt.json"))
    monkeypatch.setenv("ALK_PROVIDER_RECEIPT", str(tmp_path / "receipt.json"))
    monkeypatch.setenv("ALK_TOOL_BASE_URL", "https://world.test/provider/tools/")
    monkeypatch.setenv("ALK_EVENT_URL", "https://world.test/provider/events")
    sent = []

    def fake(provider, method, path, body=None):
        sent.append((provider, method, path, body))
        return {"id": "asst_1", "llm_id": "llm_1", "agent_id": "agent_1"}

    monkeypatch.setattr(provider_target, "request", fake)
    return tmp_path, sent


@pytest.mark.parametrize("provider", ["vapi", "retell"])
def test_provision_points_every_tool_at_the_world_and_destroy_removes_what_it_made(world, monkeypatch, provider):
    tmp_path, sent = world
    monkeypatch.setenv("ALK_PROVIDER", provider)
    provider_target.provision()
    receipt = json.loads((tmp_path / "receipt.json").read_text())
    assert receipt["provider"] == provider and receipt["world_id"] == "w1"
    blob = json.dumps([body for *_, body in sent])
    for tool in ("get_customer", "get_order", "issue_refund"):
        assert f"https://world.test/provider/tools/{tool}" in blob
    made = len(sent)
    provider_target.destroy()
    deleted = [path for _, method, path, _ in sent[made:] if method == "DELETE"]
    assert len(deleted) == len(receipt["resources"])
