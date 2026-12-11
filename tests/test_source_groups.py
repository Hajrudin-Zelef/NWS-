"""
Tests de la classification des sources (groupes payant / gratuit / data / autre).

Contrat : le groupe est *derive* du registre (`cost`) et de `BUILTIN`, un override
manuel dans `settings.source_groups` reste prioritaire, et le tirage est pondere
par `priority`.
"""

from __future__ import annotations

import pytest

from sources import budget, groups
from sources.registry import REGISTRY, is_paid

PAID = sorted(t for t in REGISTRY if is_paid(t))


@pytest.fixture(autouse=True)
def _clean_groups(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(groups, "_get_setting", lambda *args, **kwargs: "")
    groups.reset(seed=1234)
    yield
    groups.reset()


def test_registry_has_paid_sources():
    assert len(PAID) == 8, PAID


def test_paid_sources_are_in_payant_group():
    for tool in PAID:
        assert groups.group_of(tool) == "payant", tool


def test_free_sources_stay_gratuit():
    for tool in ("searxng_search",):
        assert groups.group_of(tool) == "gratuit", tool


def test_builtin_groups_are_kept():
    assert groups.group_of("datasets_search") == "data"
    for tool in ("news_search", "research_search", "wikipedia_search", "wikipedia_en_search"):
        assert groups.group_of(tool) == "autre", tool


def test_manual_override_wins(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        groups, "_get_setting", lambda section, key, default=None: "gratuit" if key == "tavily_search" else ""
    )
    assert groups.group_of("tavily_search") == "gratuit"


def test_active_group_prefers_payant_when_usable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(groups, "members", lambda group: ["tavily_search"] if group == "payant" else [])
    assert groups.active_group() == "payant"


def test_active_group_falls_back_to_gratuit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(groups, "members", lambda group: [] if group == "payant" else ["searxng_search"])
    assert groups.active_group() == "gratuit"


def test_pick_orders_by_priority_within_cycle(monkeypatch: pytest.MonkeyPatch):
    """Chaque source passe une fois par cycle ; les prioritaires passent plus tot."""
    pool = ["tavily_search", "brave_search", "oxylabs_search"]
    monkeypatch.setattr(groups, "members", lambda group: pool)
    groups.reset(seed=7)
    ranks: dict[str, list[int]] = {name: [] for name in pool}
    for _ in range(400):
        cycle = set()
        for position in range(len(pool)):
            tool = groups.pick("payant")
            assert tool not in cycle, "une source ne revient pas dans le meme cycle"
            cycle.add(tool)
            ranks[tool].append(position)
    mean = {name: sum(pos) / len(pos) for name, pos in ranks.items()}
    assert mean["tavily_search"] < mean["oxylabs_search"], mean
    assert mean["brave_search"] < mean["oxylabs_search"], mean


def test_pick_never_repeats_immediately(monkeypatch: pytest.MonkeyPatch):
    pool = ["tavily_search", "brave_search"]
    monkeypatch.setattr(groups, "members", lambda group: pool)
    groups.reset(seed=99)
    previous = None
    for _ in range(200):
        tool = groups.pick("payant")
        assert tool is not None
        assert tool != previous, "deux tirages consecutifs identiques"
        previous = tool


def test_usable_rejects_exhausted_quota(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(budget, "exhausted", lambda tool: True)
    assert groups.usable("tavily_search") is False


def test_paid_cap_disables_paid_sources(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(budget, "paid_cap_reached", lambda: True)
    assert groups.usable("tavily_search") is False
    # Une source gratuite reste disponible malgre le plafond.
    monkeypatch.setattr(groups, "_disabled", lambda: set())
    assert groups.usable("searxng_search") is True


def test_paid_cap_counts_only_paid_calls(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(budget, "_state", {"tavily_search": 3, "brave_search": 2})
    monkeypatch.setattr(budget, "_day", budget._today())
    assert budget.paid_used() == 5


def test_paid_cap_default_is_unlimited(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(budget, "_state", {})
    monkeypatch.setattr(budget, "_day", budget._today())
    monkeypatch.setattr("core.settings._get_setting", lambda *a, **k: 0)
    assert budget.paid_cap() == 0
    assert budget.paid_cap_reached() is False

