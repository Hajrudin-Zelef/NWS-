"""Tests de /search?read_top (sources et extraction mockees)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import api as mod


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "sources.router.route_query",
        lambda q, pick_tool=True: {"tools": ["searxng_search"] if pick_tool else [],
                                   "level": 1, "group": "gratuit",
                                   "complexity_score": 0},
    )

    def fake_get_source(name):
        def run(**kwargs):
            return [
                {"title": "A", "url": "https://a.example/x", "snippet": "aaa"},
                {"title": "B", "url": "https://b.example/y", "snippet": "bbb"},
            ]
        return run

    monkeypatch.setattr("sources.get_source", fake_get_source)

    async def fake_extract(urls):
        return [{"url": u, "title": "T", "text": "CONTENU " + u} for u in urls]

    monkeypatch.setattr(
        "sources.content_extractor.extract_content_async", fake_extract
    )
    app = FastAPI()
    app.include_router(mod.router)
    return TestClient(app)


def test_read_top_ajoute_content(client):
    r = client.get("/search", params={"q": "test lecture", "max_results": 2, "read_top": 1})
    assert r.status_code == 200, r.text
    sources = r.json()["sources"]
    assert len(sources) == 2
    assert sources[0]["content"].startswith("CONTENU https://a.example/x")
    assert sources[1].get("content", "") == ""


def test_sans_read_top_pas_de_content(client):
    r = client.get("/search", params={"q": "autre question", "max_results": 2})
    assert r.status_code == 200, r.text
    assert all(s.get("content", "") == "" for s in r.json()["sources"])
