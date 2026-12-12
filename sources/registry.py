"""
Registre des sources : metadonnees uniques (cle, cout, latence, timeout, quota).

Cette table est la reference pour la selection, le budget et la supervision.
Elle ne depend d'aucun autre module du package `sources` (pas de cycle).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Cost = Literal["free", "paid"]
Latency = Literal["fast", "medium", "slow"]


@dataclass(frozen=True)
class SourceMeta:
    tool: str
    cost: Cost = "free"
    latency: Latency = "fast"
    timeout: float = 12.0
    priority: int = 50
    quota_per_day: int | None = None
    canary: bool = False


def _m(tool: str, **kwargs) -> tuple[str, SourceMeta]:
    return tool, SourceMeta(tool=tool, **kwargs)


REGISTRY: dict[str, SourceMeta] = dict([
    # ─── gratuits, rapides ───
    _m("searxng_search", cost="free", latency="fast", timeout=15, priority=80, canary=True),
    _m("datasets_search", cost="free", latency="fast", timeout=5, priority=40),
    _m("wikipedia_search", cost="free", latency="fast", timeout=10, priority=60, canary=True),
    _m("wikipedia_en_search", cost="free", latency="fast", timeout=10, priority=60, canary=True),
    _m("news_search", cost="free", latency="fast", timeout=12, priority=65, canary=True),
    _m("research_search", cost="free", latency="medium", timeout=25, priority=55),
    # ─── payants, rapides ───
    _m("tavily_search", cost="paid", latency="fast", timeout=15, priority=95,
       quota_per_day=1000, canary=True),
    _m("exa_search", cost="paid", latency="fast", timeout=20, priority=90,
       quota_per_day=1000, canary=True),
    _m("firecrawl_search", cost="paid", latency="medium", timeout=20, priority=86,
       quota_per_day=1000, canary=True),
    _m("brave_search", cost="paid", latency="fast", timeout=15, priority=88,
       quota_per_day=2000, canary=True),
    _m("querit_search", cost="paid", latency="fast", timeout=15, priority=70,
       quota_per_day=1000),
    _m("langsearch_search", cost="paid", latency="fast", timeout=15, priority=70,
       quota_per_day=1000),
    _m("youcom_search", cost="paid", latency="fast", timeout=12, priority=92,
       quota_per_day=1000),
    _m("parallel_search", cost="paid", latency="medium", timeout=12, priority=70,
       quota_per_day=500),
    _m("oxylabs_search", cost="paid", latency="medium", timeout=12, priority=65,
       quota_per_day=500),
    # ─── payants, lents (hors chemin synchrone) ───
])

_DEFAULT = SourceMeta(tool="default")


def meta(tool: str) -> SourceMeta:
    """Metadonnees d'un outil, avec des valeurs sures par defaut."""
    found = REGISTRY.get(tool)
    if found is None:
        return SourceMeta(tool=tool)
    return found


def is_slow(tool: str) -> bool:
    return meta(tool).latency == "slow"


def is_paid(tool: str) -> bool:
    return meta(tool).cost == "paid"


def quota(tool: str) -> int | None:
    return meta(tool).quota_per_day


def canary_sources() -> list[str]:
    return [tool for tool, meta_ in REGISTRY.items() if meta_.canary]
