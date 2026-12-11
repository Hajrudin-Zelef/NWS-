"""Groupes de sources + rotation ponderee par groupe.

Regle : un seul groupe travaille a la fois. Payant s'il a au moins une source
utilisable, sinon Gratuit (defaut). Data/Autre ne servent que sur intention.

La classification est *derivee* du registre (`SourceMeta.cost`) et de `BUILTIN` ;
un override manuel (`settings.source_groups`) reste prioritaire. Le tirage est
pondere par `SourceMeta.priority` afin que les meilleures sources sortent plus
souvent, sans jamais repeter la meme source deux fois de suite.
"""

from __future__ import annotations

import random
import threading
import time

from core.circuit_breaker import circuit_breaker
from core.secrets import has_secret
from core.settings import _get_setting
from core.source_health import health
from sources import budget
from sources.registry import REGISTRY, is_paid

GROUPS = ("payant", "gratuit", "data", "autre")
DEFAULT_GROUP = "gratuit"

# Sources sans cle : groupe par nature, non modifiable par derivation.
# Un override explicite dans settings.source_groups reste prioritaire.
BUILTIN = {
    "datasets_search": "data",
    "wikipedia_search": "autre",
    "wikipedia_en_search": "autre",
    "research_search": "autre",
    "news_search": "autre",
}

# Poids minimal d'une source dans le sac de tirage.
WEIGHT_MIN = 1
# Reference de priorite : 50 = poids minimal, chaque tranche de 5 points
# au-dessus ajoute un ticket.
PRIORITY_BASE = 50
PRIORITY_STEP = 5

_lock = threading.Lock()
_rng = random.Random()
_bags: dict[str, list[str]] = {}
_last: dict[str, str] = {}
_last_used: dict[str, dict] = {}


def group_of(tool: str) -> str:
    """Groupe d'une source : override > BUILTIN > cout du registre."""
    override = _get_setting("source_groups", tool, "") or ""
    if override in GROUPS:
        return override
    if tool in BUILTIN:
        return BUILTIN[tool]
    if is_paid(tool):
        return "payant"
    return DEFAULT_GROUP


def weight(tool: str) -> int:
    """Nombre de tickets d'une source dans le sac (proportionnel a priority)."""
    meta = REGISTRY.get(tool)
    if meta is None:
        return WEIGHT_MIN
    return max(WEIGHT_MIN, (meta.priority - PRIORITY_BASE) // PRIORITY_STEP)


def _disabled() -> set[str]:
    from sources.router import _disabled_source_names
    return set(_disabled_source_names())


def usable(tool: str) -> bool:
    from sources.router import _SOURCE_API_KEYS as _SOURCE_VARS

    if tool in _disabled():
        return False
    meta = REGISTRY.get(tool)
    if meta is None:
        return False
    var = _SOURCE_VARS.get(tool)
    if var and not has_secret(var):
        return False
    if circuit_breaker.is_open(tool):
        return False
    if health.state(tool) == "down":
        return False
    if is_paid(tool) and budget.paid_cap_reached():
        return False
    return not budget.exhausted(tool)


def members(group: str) -> list[str]:
    return sorted(t for t in REGISTRY if group_of(t) == group and usable(t))


def active_group() -> str:
    return "payant" if members("payant") else "gratuit"


def _build_bag(pool: list[str]) -> list[str]:
    """Permutation ponderee par `priority` (tirage sans remise, Efraimidis-Spirakis).

    Chaque source figure une fois par cycle (equite, un appel par cycle) ;
    les priorites elevees sortent en moyenne plus tot dans le cycle.
    """
    keyed: list[tuple[float, str]] = []
    for tool in pool:
        u = _rng.random() or 1e-12
        keyed.append((u ** (1.0 / weight(tool)), tool))
    keyed.sort(key=lambda item: item[0], reverse=True)
    return [tool for _, tool in keyed]


def _next_bag(group: str, pool: list[str], bag: list[str] | None) -> list[str]:
    """Sac courant filtre sur le pool, reconstruit si vide."""
    current = [t for t in (bag or []) if t in pool]
    if current:
        return current
    return _build_bag(pool)


def pick(group: str) -> str | None:
    """Tire une source du groupe : cycle equitable, ordre pondere par `priority`."""
    pool = members(group)
    if not pool:
        return None
    with _lock:
        bag = _next_bag(group, pool, _bags.get(group))
        last = _last.get(group)
        # Un cycle qui se termine ne doit pas enchainer sur la meme source.
        if len(pool) > 1 and bag[0] == last:
            bag[0], bag[-1] = bag[-1], bag[0]
        tool = bag.pop(0)
        _bags[group] = bag
        _last[group] = tool
        _last_used[group] = {"tool": tool, "at": time.time()}
    return tool


def peek(group: str) -> str | None:
    """Prochain tirage sans consommer la rotation."""
    pool = members(group)
    if not pool:
        return None
    with _lock:
        bag = list(_next_bag(group, pool, _bags.get(group)))
        last = _last.get(group)
        if len(pool) > 1 and bag[0] == last:
            bag[0], bag[-1] = bag[-1], bag[0]
        return bag[0]


def last_used(group: str) -> dict | None:
    """Dernier provider servi pour le groupe + horodatage."""
    with _lock:
        entry = _last_used.get(group)
        return dict(entry) if entry else None


def reset(seed: int | None = None) -> None:
    """Vide l'etat de rotation (et fixe la graine pour des tests deterministes)."""
    global _rng
    with _lock:
        _rng = random.Random(seed) if seed is not None else random.Random()
        _bags.clear()
        _last.clear()
        _last_used.clear()
