"""Tests du budget de tokens, du resume glissant et de la politique de raisonnement."""

from __future__ import annotations

import pytest

from core import model_catalog, tokens
from core.opencode import reasoning_kwargs


def test_count_and_fit_keep_system_and_recent():
    messages = [{"role": "system", "content": "systeme"}]
    messages += [{"role": "user", "content": "x" * 4000} for _ in range(5)]
    total = tokens.count_messages(messages)
    assert total > 0
    fitted = tokens.fit_messages(messages, max_tokens=1200)
    assert fitted[0]["role"] == "system"
    assert len(fitted) < len(messages)
    assert tokens.count_messages(fitted) <= 1200


def test_fit_never_drops_system():
    messages = [{"role": "system", "content": "s" * 2000}, {"role": "user", "content": "u"}]
    fitted = tokens.fit_messages(messages, max_tokens=10)
    assert [m["role"] for m in fitted] == ["system"]


def test_reasoning_policy_low_for_non_disableable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("core.opencode.resolve", lambda m: {
        "id": m or "deepseek-v4.1-flash", "provider": "go", "reasoning_mode": "low",
    })
    assert reasoning_kwargs("deepseek-v4.1-flash") == {"extra_body": {"reasoning": {"effort": "low"}}}


def test_reasoning_policy_none_when_disableable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("core.opencode.resolve", lambda m: {
        "id": m, "provider": "zen", "reasoning_mode": "none",
    })
    assert reasoning_kwargs("gpt-6-luna")["extra_body"]["reasoning"]["effort"] == "none"


def test_reasoning_ignored_for_other_providers(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("core.opencode.resolve", lambda m: {"id": m, "provider": "openrouter"})
    assert reasoning_kwargs("inclusionai/ling-2.6-flash") == {}


def test_catalog_excludes_expensive_output():
    for item in model_catalog.models():
        assert item["output_price"] <= model_catalog.MAX_OUTPUT_PRICE


def test_catalog_reasoning_mode_is_consistent():
    for item in model_catalog.models():
        if item["reasoning"]:
            assert item["reasoning_mode"] in ("none", "minimal", "low")
        else:
            assert item["reasoning_mode"] is None


def test_thread_summary_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch):
    import threads
    from infra import db as infra_db

    monkeypatch.setenv("THREADS_DB_PATH", str(tmp_path / "threads.db"))
    infra_db.dispose()
    try:
        tid = threads.create_thread("question initiale")
        threads.add_message(tid, "user", "bonjour")
        threads.add_message(tid, "assistant", "salut")
        threads.set_thread_summary(tid, "resume test")
        assert threads.get_thread_summary(tid) == "resume test"
        summary, ctx = threads.get_thread_context_tokens(tid)
        assert summary == "resume test"
        assert ctx[0]["content"].startswith("Resume des echanges")
    finally:
        infra_db.dispose()


def test_thread_context_respects_max_messages(tmp_path, monkeypatch: pytest.MonkeyPatch):
    import threads
    from infra import db as infra_db

    monkeypatch.setenv("THREADS_DB_PATH", str(tmp_path / "threads.db"))
    infra_db.dispose()
    try:
        tid = threads.create_thread("question")
        for index in range(5):
            threads.add_message(tid, "user", f"m{index}")
        _summary, ctx = threads.get_thread_context_tokens(tid, max_messages=2)
        assert [m["content"] for m in ctx] == ["m3", "m4"]
    finally:
        infra_db.dispose()
