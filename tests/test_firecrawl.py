"""Source Firecrawl : contrat HTTP, mapping et enregistrement."""

from __future__ import annotations

import pytest

from sources import firecrawl
from sources.registry import REGISTRY


class _Response:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def test_firecrawl_requires_key(monkeypatch):
    monkeypatch.setattr(firecrawl, "get_secret", lambda key: "")
    with pytest.raises(RuntimeError):
        firecrawl.firecrawl_search("test")


def test_firecrawl_maps_results_and_time_range(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured.update({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return _Response({
            "success": True,
            "data": [
                {"title": "A", "url": "https://a.example", "description": "desc A"},
                {"title": "B", "url": "https://b.example", "description": "desc B"},
            ],
        })

    monkeypatch.setattr(firecrawl.requests, "post", fake_post)
    monkeypatch.setattr(firecrawl, "get_secret", lambda key: "fc-test")

    results = firecrawl.firecrawl_search("question", max_results=1, time_range="week")

    assert results == [{"title": "A", "url": "https://a.example", "snippet": "desc A"}]
    assert captured["headers"]["Authorization"] == "Bearer fc-test"
    assert captured["json"]["query"] == "question"
    assert captured["json"]["limit"] == 1
    assert captured["json"]["tbs"] == "qdr:w"


def test_firecrawl_is_registered():
    assert "firecrawl_search" in REGISTRY
    assert REGISTRY["firecrawl_search"].cost == "paid"
