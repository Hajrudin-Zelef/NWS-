"""
Budget de completion : les modeles qui raisonnent ont besoin de marge.

Constate sur deepseek-v4.1-flash : avec max_tokens=300, tout le budget part en
raisonnement (reasoning_len=1342), finish_reason=length, content="" — donc une
bulle vide dans le chat.
"""

from core import model_catalog, models


def test_reasoning_model_gets_headroom(monkeypatch):
    monkeypatch.setattr(model_catalog, "resolve", lambda _model: {"reasoning": True})
    monkeypatch.setattr(
        models,
        "_get_setting",
        lambda section, key, default=None: (
            1000 if (section, key) == ("models", "reasoning_headroom") else default
        ),
    )

    assert models.completion_budget(300, "deepseek-v4.1-flash") == 1300


def test_plain_model_keeps_budget(monkeypatch):
    monkeypatch.setattr(model_catalog, "resolve", lambda _model: {"reasoning": False})

    assert models.completion_budget(300, "ling-2.6-flash") == 300


def test_headroom_never_shrinks_budget(monkeypatch):
    """Une marge negative ou un catalogue muet ne reduit pas le budget."""
    monkeypatch.setattr(model_catalog, "resolve", lambda _model: {"reasoning": True})
    monkeypatch.setattr(
        models,
        "_get_setting",
        lambda _section, _key, default=None: -500,
    )

    assert models.completion_budget(500, "eco") == 500


def test_catalog_failure_keeps_budget(monkeypatch):
    def boom(_model):
        raise RuntimeError("catalogue indisponible")

    monkeypatch.setattr(model_catalog, "resolve", boom)

    assert models.completion_budget(500, "eco") == 500
