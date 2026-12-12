"""Tests du streaming SSE de /chat (agent mocke, aucun appel reseau)."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import api as api_module


async def _fake_stream(message, thread_id=None, request_id="", model_override=None, session=None, client_id=None, max_tools=1, skill_prompt=None):
    yield {"type": "meta", "model": "fake-model", "level": 1}
    for piece in ("Bon", "jour", " !"):
        yield {"type": "delta", "text": piece}
    yield {"type": "done", "response": "Bonjour !", "metadata": {"model": "fake-model"}}


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    import agent

    monkeypatch.setattr(agent, "run_agent_stream", _fake_stream)
    monkeypatch.setattr(api_module, "create_thread", lambda *a, **k: "thread-test")
    monkeypatch.setattr(api_module, "get_thread", lambda *a, **k: {"id": "thread-test"})
    monkeypatch.setattr(api_module, "add_message", lambda *a, **k: None)
    monkeypatch.setattr(api_module, "log_request", lambda *a, **k: None)
    monkeypatch.setattr(
        api_module, "extract_and_verify_client",
        lambda request: {"id": "c-std", "plan": "standard", "scopes": ["read", "write"], "rate_limit": 300},
    )
    app = FastAPI()
    app.include_router(api_module.router)
    return TestClient(app)


def test_stream_returns_sse_frames(client):
    response = client.post("/chat", json={"message": "bonjour", "stream": True})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: meta" in body
    assert body.count("event: delta") == 3
    assert "event: done" in body
    done = [line for line in body.splitlines() if line.startswith("data:")][-1]
    payload = json.loads(done[5:])
    assert payload["response"] == "Bonjour !"
    assert payload["thread_id"] == "thread-test"
    assert payload["model"] == "fake-model"


def test_stream_rejects_basic_plan(client):
    class FakeAuth:
        @staticmethod
        def extract_and_verify_client(request):
            return {"id": "c1", "plan": "basic", "scopes": ["read", "write"], "rate_limit": 30}

    import routes.api as mod

    original = mod.extract_and_verify_client
    mod.extract_and_verify_client = FakeAuth.extract_and_verify_client
    try:
        response = client.post("/chat", json={"message": "bonjour", "stream": True})
        assert response.status_code == 403
    finally:
        mod.extract_and_verify_client = original
