"""Routage LiteLLM : modeles statiques, resolution et client."""

from __future__ import annotations

import asyncio

import pytest

from core import litellm_client, model_catalog


def _clear_env(monkeypatch):
    for key in ("LITELLM_MODEL", "LITELLM_URL", "CUSTOM_LLM_MODEL", "CUSTOM_LLM_URL"):
        monkeypatch.delenv(key, raising=False)


def test_static_models_are_in_catalog(monkeypatch):
    monkeypatch.setattr(model_catalog, "load", lambda: {"models": [], "fetched_at": 0})
    ids = {m["id"] for m in model_catalog.models(ensure_fresh=False)}
    assert "litellm:custom" in ids
    assert "groq:llama-3.3-70b-versatile" in ids
    assert "nim:meta/llama-3.1-70b-instruct" in ids
    assert model_catalog.resolve("litellm:custom")["provider"] == "litellm"
    assert model_catalog.resolve("groq:llama-3.3-70b-versatile")["provider"] == "groq"


def test_litellm_model_uses_provider_key(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LITELLM_MODEL", "mistral/mistral-large-latest")
    monkeypatch.setattr(litellm_client, "get_secret", lambda key: "sk-mistral" if key == "MISTRAL_API_KEY" else "")

    model, base, key = litellm_client._resolve("custom")
    assert model == "mistral/mistral-large-latest"
    assert base is None
    assert key == "sk-mistral"


def test_custom_endpoint_uses_custom_fields(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("CUSTOM_LLM_MODEL", "my-model")
    monkeypatch.setenv("CUSTOM_LLM_URL", "https://llm.example/v1")
    monkeypatch.setattr(litellm_client, "get_secret", lambda key: "ck" if key == "CUSTOM_LLM_API_KEY" else "")

    model, base, key = litellm_client._resolve("custom")
    assert model == "openai/my-model"
    assert base == "https://llm.example/v1"
    assert key == "ck"


def test_litellm_proxy_alias(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LITELLM_MODEL", "my-alias")
    monkeypatch.setenv("LITELLM_URL", "http://127.0.0.1:4000/v1/chat/completions")
    monkeypatch.setattr(litellm_client, "get_secret", lambda key: "pk" if key == "LITELLM_API_KEY" else "")

    model, base, key = litellm_client._resolve("custom")
    assert model == "my-alias"
    assert base == "http://127.0.0.1:4000/v1"
    assert key == "pk"


def test_async_client_calls_litellm(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LITELLM_MODEL", "mistral/mistral-large-latest")
    monkeypatch.setattr(litellm_client, "get_secret", lambda key: "sk-mistral")
    captured = {}

    async def fake_acompletion(**kwargs):
        captured.update(kwargs)
        return "ok"

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    client = litellm_client.AsyncLiteLLMClient("custom", timeout=12.0)
    result = asyncio.run(client.chat.completions.create(
        model="custom", messages=[{"role": "user", "content": "hi"}], max_tokens=16,
    ))
    assert result == "ok"
    assert captured["model"] == "mistral/mistral-large-latest"
    assert captured["api_key"] == "sk-mistral"
    assert captured["timeout"] == 12.0
    assert captured["drop_params"] is True
