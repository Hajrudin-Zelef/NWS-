"""Tests des groupes de sources + rotation (sans reseau)."""

from __future__ import annotations

import pytest

from sources import groups
from sources.groups import GROUPS


@pytest.fixture(autouse=True)
def _reset():
    groups.reset()
    yield
    groups.reset()


def test_defaut_gratuit_pour_outil_inconnu(monkeypatch):
    monkeypatch.setattr(groups, "_get_setting", lambda section, key, default="": default)
    assert groups.group_of("nimporte_quoi_search") == "gratuit"


def test_builtin_respecte(monkeypatch):
    monkeypatch.setattr(groups, "_get_setting", lambda section, key, default="": default)
    assert groups.group_of("datasets_search") == "data"
    assert groups.group_of("wikipedia_search") == "autre"
    assert groups.group_of("research_search") == "autre"
    assert groups.group_of("news_search") == "autre"


def test_override_prioritaire(monkeypatch):
    monkeypatch.setattr(
        groups, "_get_setting",
        lambda section, key, default="": "payant" if key == "tavily_search" else default,
    )
    assert groups.group_of("tavily_search") == "payant"


def test_active_group_payant_si_utilisable(monkeypatch):
    monkeypatch.setattr(groups, "members", lambda g: ["tavily_search"] if g == "payant" else [])
    assert groups.active_group() == "payant"


def test_active_group_gratuit_sinon(monkeypatch):
    monkeypatch.setattr(groups, "members", lambda g: [])
    assert groups.active_group() == "gratuit"
    monkeypatch.setattr(groups, "members", lambda g: ["searxng_search"] if g == "gratuit" else [])
    assert groups.active_group() == "gratuit"


def test_pick_sans_repetition_avant_epuisement(monkeypatch):
    pool = ["a_search", "b_search", "c_search"]
    monkeypatch.setattr(groups, "members", lambda g: pool)
    seen = [groups.pick("gratuit") for _ in range(len(pool))]
    assert sorted(seen) == sorted(pool)


def test_pick_gratuit_ne_rend_jamais_un_payant(monkeypatch):
    monkeypatch.setattr(groups, "members", lambda g: ["searxng_search"] if g == "gratuit" else ["tavily_search"])
    for _ in range(6):
        assert groups.pick("gratuit") == "searxng_search"


def test_pick_none_si_vide(monkeypatch):
    monkeypatch.setattr(groups, "members", lambda g: [])
    assert groups.pick("gratuit") is None
