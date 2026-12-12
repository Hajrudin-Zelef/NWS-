"""Contrat des réponses : `request_id` exposé pour le feedback, texte inchangé."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.logging_setup import RequestContextMiddleware
from routes import api as api_module
from routes import deepsearch as ds_module


@pytest.fixture()
def chat_client(monkeypatch):
    async def fake_agent(message, thread_id=None, request_id="", model_override=None, session=None, client_id=None, max_tools=1, skill_prompt=None):
        return {"response": "Bonjour !", "metadata": {"model": "fake-model"}}

    monkeypatch.setattr(api_module, "run_agent_async", fake_agent)
    monkeypatch.setattr(api_module, "create_thread", lambda *a, **k: "thread-test")
    monkeypatch.setattr(api_module, "get_thread", lambda *a, **k: {"id": "thread-test"})
    monkeypatch.setattr(api_module, "add_message", lambda *a, **k: None)
    monkeypatch.setattr(api_module, "log_request", lambda *a, **k: None)
    monkeypatch.setattr(
        api_module, "extract_and_verify_client",
        lambda request: {"id": "c-std", "plan": "standard", "scopes": ["read", "write"], "rate_limit": 300},
    )
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_module.router)
    return TestClient(app)


def test_chat_exposes_request_id_without_changing_the_text(chat_client):
    response = chat_client.post("/chat", json={"message": "bonjour"})

    assert response.status_code == 200
    body = response.json()
    assert body["response"] == "Bonjour !"
    assert isinstance(body["request_id"], str) and body["request_id"]


def test_deepsearch_exposes_request_id(monkeypatch):
    async def fake_run(payload, client, client_id):
        return {"question": payload.question, "answer": "", "sources": [],
                "coverage": 0.0, "fallback": False, "model": "fake"}

    monkeypatch.setattr(ds_module, "is_admin_request", lambda request: True)
    monkeypatch.setattr(ds_module, "_run", fake_run)
    monkeypatch.setattr(ds_module, "_log_usage", lambda *a, **k: None)
    monkeypatch.setattr(ds_module, "_log_client", lambda *a, **k: None)
    monkeypatch.setattr(ds_module, "log_event", lambda *a, **k: None)
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.include_router(ds_module.router)

    response = TestClient(app).post("/deepsearch", json={"question": "question de test"})

    assert response.status_code == 200
    assert response.json()["request_id"]


def test_refused_is_an_allowed_extra_field():
    from core import api_calls as ac

    payload = json.loads(ac._extra_payload({"refused": True}, []))

    assert payload["refused"] is True


def test_slim_sources_keeps_the_corpus_path_but_not_the_snippet():
    from core import api_calls as ac

    out = ac._slim_sources([
        {"title": "Doc", "url": "https://exemple.fr/a", "path": "corpus/a.md", "snippet": "extrait"},
    ])

    assert out[0]["path"] == "corpus/a.md"
    assert "snippet" not in out[0]


def test_chat_rejects_unknown_skill(chat_client):
    response = chat_client.post("/chat", json={"message": "bonjour", "skill": "inconnu"})
    assert response.status_code == 400


def test_chat_passes_installed_skill_prompt(chat_client, monkeypatch):
    captured = {}

    async def fake_agent(message, thread_id=None, request_id="", model_override=None,
                         session=None, client_id=None, max_tools=1, skill_prompt=None):
        captured["skill_prompt"] = skill_prompt
        return {"response": "ok", "metadata": {}}

    real_get = api_module._get_setting

    def fake_get(section, key, default=None):
        if (section, key) == ("plugins", "installed"):
            return {"skill-resume": {"enabled": True}}
        return real_get(section, key, default)

    monkeypatch.setattr(api_module, "run_agent_async", fake_agent)
    monkeypatch.setattr(api_module, "_get_setting", fake_get)
    response = chat_client.post("/chat", json={"message": "bonjour", "skill": "skill-resume"})
    assert response.status_code == 200
    assert "résumé" in (captured.get("skill_prompt") or "").lower()
