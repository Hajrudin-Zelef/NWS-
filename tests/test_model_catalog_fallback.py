"""Catalogue absent : une installation sans clé doit démarrer avec le défaut."""

from __future__ import annotations

from core import model_catalog


def test_missing_catalog_without_key_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(model_catalog, "CACHE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(model_catalog, "get_secret", lambda name: "")

    models = model_catalog.models()

    assert models
    assert models[0]["id"] == model_catalog.DEFAULT_MODEL
    assert model_catalog.resolve(None)["id"] == model_catalog.DEFAULT_MODEL
    assert model_catalog.resolve("modele-inconnu")["id"] == "modele-inconnu"


def test_tier_high_is_reachable():
    assert model_catalog.tier_for(2.0, 1.0) == "high"
    assert model_catalog.tier_for(0.1, 0.2) == "eco"
    assert model_catalog.tier_for(0.5, 1.0) == "standard"
