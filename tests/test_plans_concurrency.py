"""Tests des paliers clients et du limiteur de concurrence."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from core import concurrency, plans


# ─── Paliers ───────────────────────────────────────────────────────────────


def test_plans_have_expected_limits():
    assert plans.get("basic").rate_limit == 30
    assert plans.get("standard").rate_limit == 300
    assert plans.get("unlimited").rate_limit == 0
    assert plans.get("unlimited").concurrency >= plans.get("standard").concurrency


def test_unknown_plan_falls_back_to_basic():
    assert plans.get("inconnu").name == plans.DEFAULT_PLAN


def test_unlimited_has_every_feature():
    spec = plans.get("unlimited")
    assert spec.deepsearch and spec.streaming
    assert spec.thread_messages is None
    assert "high" in spec.model_tiers


def test_basic_is_restricted():
    spec = plans.get("basic")
    assert not spec.deepsearch
    assert not spec.streaming
    assert spec.max_sources <= 3
    assert "high" not in spec.model_tiers


def test_for_client_uses_plan_field():
    client = {"plan": "standard", "rate_limit": 300}
    assert plans.for_client(client).name == "standard"


def test_effective_rate_limit_respects_explicit_override():
    assert plans.effective_rate_limit({"plan": "basic", "rate_limit": 5}) == 5
    assert plans.effective_rate_limit({"plan": "unlimited", "rate_limit": 0}) == 0


# ─── Concurrence ───────────────────────────────────────────────────────────


@pytest.fixture()
def limiter():
    return concurrency.ConcurrencyLimiter(global_limit=4)


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def test_slot_allows_up_to_limit(limiter):
    async def scenario():
        held = []
        for _ in range(2):
            await limiter.acquire("client-a", 2, wait=0)
            held.append(True)
        with pytest.raises(concurrency.TooBusy):
            await limiter.acquire("client-a", 2, wait=0)
        for _ in held:
            limiter.release("client-a")

    asyncio.run(scenario())


def test_release_frees_a_slot(limiter):
    async def scenario():
        await limiter.acquire("client-b", 1, wait=0)
        limiter.release("client-b")
        await limiter.acquire("client-b", 1, wait=0)
        limiter.release("client-b")

    asyncio.run(scenario())


def test_clients_are_independent(limiter):
    async def scenario():
        await limiter.acquire("c1", 1, wait=0)
        await limiter.acquire("c2", 1, wait=0)
        limiter.release("c1")
        limiter.release("c2")

    asyncio.run(scenario())


def test_global_limit_applies_across_clients(limiter):
    async def scenario():
        await limiter.acquire("g1", 10, wait=0)
        await limiter.acquire("g2", 10, wait=0)
        await limiter.acquire("g3", 10, wait=0)
        await limiter.acquire("g4", 10, wait=0)
        with pytest.raises(concurrency.TooBusy):
            await limiter.acquire("g5", 10, wait=0)
        for key in ("g1", "g2", "g3", "g4"):
            limiter.release(key)

    asyncio.run(scenario())


def test_snapshot_reports_usage(limiter):
    async def scenario():
        await limiter.acquire("snap", 3, wait=0)
        snap = limiter.snapshot()
        assert snap["active"] == 1
        assert snap["by_client"]["snap"] == 1
        limiter.release("snap")

    asyncio.run(scenario())


# ─── Garde-fous de route ───────────────────────────────────────────────────


def test_concurrency_slot_translates_saturation_to_429(monkeypatch):
    from fastapi import HTTPException

    from routes import guards

    class FakeLimiter:
        async def acquire(self, *args, **kwargs):
            raise concurrency.TooBusy("x")

        def release(self, key):
            pass

    monkeypatch.setattr(guards, "limiter", FakeLimiter())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(_enter_slot())
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "2"


async def _enter_slot():
    from routes import guards

    async with guards.concurrency_slot({"id": "c", "plan": "basic"}, "ip"):
        pass


def test_require_feature_blocks_deepsearch_on_basic():
    from fastapi import HTTPException

    from routes.guards import require_feature

    with pytest.raises(HTTPException) as exc:
        require_feature({"plan": "basic"}, "deepsearch")
    assert exc.value.status_code == 403
    require_feature({"plan": "unlimited"}, "deepsearch")
    require_feature({"plan": "standard"}, "streaming")
    with pytest.raises(HTTPException):
        require_feature({"plan": "basic"}, "streaming")


def test_all_tools_failed_handles_list_results():
    import json

    from agent import _all_tools_failed

    success = [{"role": "tool", "content": json.dumps([{"url": "https://a"}])}]
    empty = [{"role": "tool", "content": "[]"}]
    error = [{"role": "tool", "content": json.dumps({"error": "boom"})}]
    assert _all_tools_failed(success) is False
    assert _all_tools_failed(empty) is True
    assert _all_tools_failed(error) is True
