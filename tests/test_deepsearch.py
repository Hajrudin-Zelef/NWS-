"""Tests de /deepsearch (retrieval et LLM mockes)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import deepsearch as mod


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(mod.corpus, "search", lambda q, limit: {
        "covered": True, "hits": [{"title": "Chunk VLAN", "path": "a/b.md", "corpus": "reseau", "snippet": "Un VLAN segmente un reseau local en domaines de diffusion distincts via le trunk 802.1Q."}],
    })
    monkeypatch.setattr(mod, "retrieve_web", lambda *a, **k: {
        "results": [{"title": "Web VLAN", "url": "https://x.example/vlan", "snippet": "Un VLAN permet d'isoler logiquement des machines sur un meme switch sans cabler de reseaux separes.", "sources": ["tavily_search"]}],
        "tools": ["tavily_search"],
    })

    async def fake_synth(question, sources, model_id=None, client_id="anon", thread_key="deepsearch", language=None):
        return {"answer": "Un VLAN segmente le reseau [2].", "model": "deepseek-v4.1-flash",
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost_usd": 0.00005},
                "fallback": False}

    monkeypatch.setattr(mod, "synthesize", fake_synth)
    monkeypatch.setattr(mod, "is_admin_request", lambda request: True)
    monkeypatch.setattr(mod, "admin_as_client", lambda request: {"id": "admin", "plan": "unlimited", "rate_limit": 0})
    mod._cache.clear()
    app = FastAPI()
    app.include_router(mod.router)
    return TestClient(app)


def test_deepsearch_returns_cited_answer(client):
    response = client.post("/admin/api/deepsearch/run", json={"question": "qu est-ce qu un vlan ?"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["answer"].startswith("Un VLAN")
    assert data["model"] == "deepseek-v4.1-flash"
    types = [s["type"] for s in data["sources"]]
    assert types == ["corpus", "web"]
    assert data["sources"][0]["id"] == 1
    assert data["usage"]["cost_usd"] > 0
    assert data["cached"] is False


def test_deepsearch_cache_hit(client):
    payload = {"question": "qu est-ce qu un vlan ?", "include_answer": True}
    client.post("/admin/api/deepsearch/run", json=payload)
    second = client.post("/admin/api/deepsearch/run", json=payload)
    assert second.json()["cached"] is True


def test_deepsearch_requires_admin_on_admin_route(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(mod, "is_admin_request", lambda request: False)
    response = client.post("/admin/api/deepsearch/run", json={"question": "test question"})
    assert response.status_code == 401


def test_deepsearch_rejects_budget_exceeded(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(mod.llm_budget, "can_spend", lambda: False)
    monkeypatch.setattr(mod.llm_budget, "snapshot", lambda: {
        "month": "2026-11", "spent_usd": 20.0, "cap_usd": 20.0, "remaining_usd": 0.0, "alert": True,
    })
    response = client.post("/admin/api/deepsearch/run", json={"question": "test question"})
    assert response.status_code == 402


def test_deepsearch_without_sources_returns_empty_answer(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(mod.corpus, "search", lambda q, limit: {"covered": False, "hits": []})
    monkeypatch.setattr(mod, "retrieve_web", lambda *a, **k: {"results": [], "tools": []})

    async def empty_synth(*a, **k):
        return {"answer": "", "model": None, "usage": {"cost_usd": 0}, "fallback": False}

    monkeypatch.setattr(mod, "synthesize", empty_synth)
    mod._cache.clear()
    response = client.post("/admin/api/deepsearch/run", json={"question": "sujet inconnu xyz"})
    assert response.status_code == 200
    assert response.json()["answer"] == ""
    assert response.json()["sources"] == []
