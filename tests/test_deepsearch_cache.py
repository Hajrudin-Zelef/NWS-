"""Le cache DeepSearch doit distinguer les modèles."""

from __future__ import annotations

from routes.deepsearch import DeepSearchRequest, _cache_key


def test_cache_key_includes_model():
    first = DeepSearchRequest(question="bonjour", model="model-a")
    second = DeepSearchRequest(question="bonjour", model="model-b")
    assert _cache_key(first) != _cache_key(second)
