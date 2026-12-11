"""Tests du disjoncteur d'authentification des providers (401).

Contexte (2026-11-19) : la cle OpenRouter etait invalide, donc les trois
modeles de secours renvoyaient « 401 User not found » a chaque tour. Le
disjoncteur evite de les retenter pendant 10 minutes.
"""

from __future__ import annotations

import pytest

from core import models


@pytest.fixture(autouse=True)
def _clean_blocks():
    models.reset_provider_blocks()
    yield
    models.reset_provider_blocks()


def test_breaker_starts_open():
    assert models.provider_block_remaining("openrouter") == 0.0


def test_breaker_blocks_only_the_failed_provider():
    models.block_provider("openrouter", "401 User not found")
    assert models.provider_block_remaining("openrouter") > 0
    assert models.provider_block_remaining("deepseek") == 0.0


def test_breaker_expires(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(models, "_AUTH_BLOCK_SECONDS", 0.0)
    models.block_provider("openrouter", "401")
    assert models.provider_block_remaining("openrouter") == 0.0


def test_breaker_defaults_to_global_provider():
    assert models.provider_name(None) == models.PROVIDER
    models.block_provider(None, "401")
    assert models.provider_block_remaining(None) > 0


def test_dead_openrouter_ids_removed():
    """Les IDs absents du catalogue OpenRouter ne doivent pas revenir."""
    ids = {m["model"] for m in models.MODEL_POOL}
    for dead in (
        "inclusionai/ling-2.6-flash",
        "ibm-granite/granite-4.1-8b",
        "poolside/laguna-xs-2.1",
        "xiaomi/mimo-v2-flash",
        "stepfun/step-3.5-flash",
        "deepseek/deepseek-v4-flash-latest",
    ):
        assert dead not in ids


def test_auth_error_detection():
    from agent import _is_auth_error

    class Unauthorized(Exception):
        status_code = 401

    assert _is_auth_error(Unauthorized("User not found."))
    assert not _is_auth_error(TypeError("'list' object has no attribute 'get'"))
