"""Tests de l'API admin de sante des sources et du script de verification."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.source_health import health
from routes.sources_admin import router
from sources import budget, registry


@pytest.fixture()
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_health_endpoint_shape(client):
    health.record("searxng_search", "ok", duration=0.2)
    health.record("langsearch_search", "error", error_type="auth")
    payload = client.get("/admin/api/sources/health").json()

    tools = {row["tool"]: row for row in payload["sources"]}
    assert tools["searxng_search"]["state"] == "ok"
    assert tools["langsearch_search"]["state"] == "degraded"
    assert tools["langsearch_search"]["last_error"] == "auth"
    assert tools["tavily_search"]["cost"] == "paid"
    assert "date" in payload["budget"]
    assert registry.meta("tavily_search").quota_per_day == payload["budget"]["sources"]["tavily_search"]["quota"]


def test_health_endpoint_lists_every_registered_source(client):
    payload = client.get("/admin/api/sources/health").json()
    listed = {row["tool"] for row in payload["sources"]}
    assert set(registry.REGISTRY) == listed


def test_budget_snapshot_is_included(client):
    budget.QUOTAS.setdefault("exa_search", 1)
    budget.try_consume("exa_search")
    payload = client.get("/admin/api/sources/health").json()
    assert payload["budget"]["sources"]["exa_search"]["used"] >= 1


# ─── Script de verification ───────────────────────────────────────────────


def _load_script():
    path = Path(__file__).resolve().parent.parent / "scripts" / "check_sources.py"
    spec = importlib.util.spec_from_file_location("check_sources", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_plan_excludes_disabled(monkeypatch: pytest.MonkeyPatch):
    module = _load_script()
    monkeypatch.setenv("DISABLED_SOURCES", "github,youtube")
    plan = module.build_plan()
    assert "github_search" not in plan
    assert "youtube_search" not in plan
    assert "searxng_search" in plan


def test_summarize_detects_insufficient_coverage():
    module = _load_script()
    results = [
        {"tool": "a", "ok": True, "count": 2},
        {"tool": "b", "ok": False, "count": 0},
        {"tool": "c", "ok": True, "count": 0},
    ]
    summary = module.summarize(results, min_ok=2)
    assert summary["working"] == 1
    assert summary["ok"] is False
    summary = module.summarize(results, min_ok=1)
    assert summary["ok"] is True


def test_plan_only_mode_does_not_hit_network(monkeypatch: pytest.MonkeyPatch, capsys):
    module = _load_script()
    monkeypatch.setattr(module, "run_check", lambda *a, **k: pytest.fail("reseau interdit"))
    assert module.main(["--plan"]) == 0
    assert "sources a verifier" in capsys.readouterr().out.lower()
