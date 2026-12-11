"""Tests du registre de sources, de la validation et de la classification d'erreurs."""

from __future__ import annotations

import pytest

from sources import registry
from sources._base import classify_error, validate_results


def test_registry_tools_all_have_a_group():
    from sources.groups import GROUPS, group_of

    for tool in registry.REGISTRY:
        assert group_of(tool) in GROUPS, tool


def test_registry_entries_are_consistent():
    for tool, meta in registry.REGISTRY.items():
        assert meta.tool == tool
        assert meta.cost in ("free", "paid")
        assert meta.latency in ("fast", "medium", "slow")
        assert meta.timeout > 0
        if meta.cost == "paid":
            assert meta.quota_per_day and meta.quota_per_day > 0


def test_known_slow_and_paid_sources():
    assert all(m.latency != "slow" for m in registry.REGISTRY.values())
    assert registry.meta("tavily_search").cost == "paid"
    assert registry.meta("searxng_search").cost == "free"


def test_unknown_tool_gets_safe_default():
    meta = registry.meta("inconnue_search")
    assert meta.cost == "free"
    assert meta.timeout > 0


def test_classify_error():
    class Resp:
        status_code = 401

    class HttpErr(Exception):
        response = Resp()

    assert classify_error(HttpErr()) == "auth"
    Resp.status_code = 429
    assert classify_error(HttpErr()) == "quota"
    assert classify_error(TimeoutError()) == "network"
    assert classify_error(ValueError("bad json")) == "parse"
    assert classify_error(RuntimeError("boom")) == "unknown"


def test_validate_results_filters_malformed_entries():
    rows = [
        {"title": "ok", "url": "https://a.example", "snippet": "s"},
        {"title": "sans url", "url": ""},
        {"title": "mauvais schema", "url": "javascript:alert(1)"},
        {"title": "doublon", "url": "https://a.example/"},
        "pas un dict",
    ]
    clean = validate_results(rows)
    assert len(clean) == 1
    assert clean[0]["url"] == "https://a.example"


def test_validate_results_keeps_first_occurrence():
    rows = [
        {"title": "premier", "url": "https://x.example/page"},
        {"title": "second", "url": "https://x.example/page"},
    ]
    assert [r["title"] for r in validate_results(rows)] == ["premier"]
