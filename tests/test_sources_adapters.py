"""Tests de l'adaptateur SearXNG (sans reseau)."""

from __future__ import annotations

import sys
import types

import pytest

from sources import searxng


# ─── SearXNG ───────────────────────────────────────────────────────────────


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[dict] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params or {}, "timeout": timeout})
        return _FakeResponse(self.payload)


@pytest.fixture()
def fake_searxng(monkeypatch: pytest.MonkeyPatch):
    payload = {
        "results": [
            {"title": "A", "url": "https://a.example", "content": "x" * 400},
            {"title": "B", "url": "https://b.example", "content": "y"},
        ]
    }
    session = _FakeSession(payload)
    monkeypatch.setattr(searxng, "_get_session", lambda: session)
    monkeypatch.setattr(searxng, "_get_base_url", lambda: "http://searx.local")
    for name in ("SEARXNG_LANGUAGE", "SEARXNG_ENGINES", "SEARXNG_SAFESEARCH", "SEARXNG_CATEGORIES"):
        monkeypatch.delenv(name, raising=False)
    return session


def test_searxng_parses_and_truncates(fake_searxng):
    results = searxng.searxng_search("q", max_results=5)
    assert len(results) == 2
    assert results[0]["snippet"] == "x" * 300
    assert fake_searxng.calls[0]["url"] == "http://searx.local/search"
    assert fake_searxng.calls[0]["params"]["format"] == "json"


def test_searxng_sends_time_range_and_language(fake_searxng, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEARXNG_LANGUAGE", "fr-FR")
    searxng.searxng_search("q", max_results=5, time_range="month")
    params = fake_searxng.calls[0]["params"]
    assert params["time_range"] == "month"
    assert params["language"] == "fr-FR"
    assert params["safesearch"] == "0"


def test_searxng_engines_whitelist_is_optional(fake_searxng, monkeypatch: pytest.MonkeyPatch):
    searxng.searxng_search("q")
    assert "engines" not in fake_searxng.calls[0]["params"]
    fake_searxng.calls.clear()
    monkeypatch.setenv("SEARXNG_ENGINES", "google cse, wikipedia")
    searxng.searxng_search("q")
    assert fake_searxng.calls[0]["params"]["engines"] == "google cse,wikipedia"


def test_searxng_invalid_time_range_is_ignored(fake_searxng):
    searxng.searxng_search("q", time_range="siècle")
    assert "time_range" not in fake_searxng.calls[0]["params"]
