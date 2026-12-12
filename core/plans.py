"""
Paliers clients : capacites accordees selon le plan.

`basic` / `standard` / `unlimited`. Le plan fixe le debit, la concurrence, l'acces
au streaming et a /deepsearch, le nombre de sources et les tiers de modeles
autorises. Un rate_limit explicite sur le client reste prioritaire (0 = illimite).
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_PLAN = "basic"


@dataclass(frozen=True)
class PlanSpec:
    name: str
    rate_limit: int          # 0 = illimite
    concurrency: int
    streaming: bool
    deepsearch: bool
    max_sources: int
    sources_per_request: int
    model_tiers: tuple[str, ...]
    thread_messages: int | None   # None = budget tokens (pas de limite de messages)


PLANS: dict[str, PlanSpec] = {
    "basic": PlanSpec(
        name="basic",
        rate_limit=30,
        concurrency=2,
        streaming=False,
        deepsearch=False,
        max_sources=3,
        sources_per_request=1,
        model_tiers=("eco",),
        thread_messages=20,
    ),
    "standard": PlanSpec(
        name="standard",
        rate_limit=300,
        concurrency=6,
        streaming=True,
        deepsearch=True,
        max_sources=8,
        sources_per_request=2,
        model_tiers=("eco", "standard"),
        thread_messages=100,
    ),
    "unlimited": PlanSpec(
        name="unlimited",
        rate_limit=0,
        concurrency=16,
        streaming=True,
        deepsearch=True,
        max_sources=15,
        sources_per_request=3,
        model_tiers=("eco", "standard", "high"),
        thread_messages=None,
    ),
}


def get(name: str | None) -> PlanSpec:
    return PLANS.get((name or "").strip().lower(), PLANS[DEFAULT_PLAN])


def for_client(client: dict | None) -> PlanSpec:
    if not client:
        return PLANS[DEFAULT_PLAN]
    return get(client.get("plan"))


def effective_rate_limit(client: dict) -> int:
    """Le rate_limit explicite du client prime ; sinon celui du plan."""
    if "rate_limit" in client and client["rate_limit"] is not None:
        return int(client["rate_limit"])
    return for_client(client).rate_limit


def effective_concurrency(client: dict | None) -> int:
    """La concurrence explicite du client prime ; sinon celle du plan."""
    if client and client.get("concurrency") is not None:
        return max(1, int(client["concurrency"]))
    return for_client(client).concurrency


def effective_sources(client: dict | None) -> int:
    """Nombre de sources interrogees en parallele par requete (1 a 3)."""
    return max(1, min(3, for_client(client).sources_per_request))


def effective_daily_cap(client: dict | None) -> int:
    """Plafond quotidien explicite (0 = illimite)."""
    if not client:
        return 0
    return max(0, int(client.get("daily_request_cap") or 0))


def allows_model(plan: PlanSpec, tier: str) -> bool:
    if tier == "free":
        return True
    return tier in plan.model_tiers
