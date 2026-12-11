"""Tests du budget quotidien par source (quotas persistants)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sources import budget


@pytest.fixture()
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "budget.json"
    monkeypatch.setattr(budget, "_PATH", path)
    monkeypatch.setattr(budget, "_state", {})
    monkeypatch.setattr(budget, "_day", "")
    return path


def test_free_source_is_unlimited(store):
    assert budget.remaining("searxng_search") is None
    for _ in range(50):
        assert budget.try_consume("searxng_search") is True


def test_paid_source_is_capped(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(budget.QUOTAS, "tavily_search", 3)
    assert budget.remaining("tavily_search") == 3
    assert [budget.try_consume("tavily_search") for _ in range(4)] == [True, True, True, False]
    assert budget.remaining("tavily_search") == 0
    assert budget.try_consume("tavily_search") is False


def test_counter_is_persisted(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(budget.QUOTAS, "exa_search", 5)
    budget.try_consume("exa_search")
    budget.try_consume("exa_search")
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["counts"]["exa_search"] == 2


def test_day_rollover_resets_counters(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(budget.QUOTAS, "exa_search", 1)
    assert budget.try_consume("exa_search") is True
    assert budget.try_consume("exa_search") is False
    store.write_text(json.dumps({"date": "1970-01-01", "counts": {"exa_search": 1}}), encoding="utf-8")
    monkeypatch.setattr(budget, "_state", {"exa_search": 1})
    monkeypatch.setattr(budget, "_day", "1970-01-01")
    assert budget.try_consume("exa_search") is True


def test_snapshot_reports_usage(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(budget.QUOTAS, "brave_search", 2)
    budget.try_consume("brave_search")
    snap = budget.snapshot()
    assert snap["date"]
    assert snap["sources"]["brave_search"] == {"used": 1, "quota": 2, "remaining": 1}
