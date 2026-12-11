"""
API admin : sante et budget des sources.

Repond a `/admin/api/sources/health` avec l'etat passif de chaque source
(derive des appels reels), son cout, son quota restant et sa derniere erreur.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from core.source_health import health
from sources import budget, registry

router = APIRouter(prefix="/admin/api/sources", tags=["admin-sources"])


def _snapshot() -> dict:
    states = health.snapshot()
    quotas = budget.snapshot()
    rows = []
    for tool in sorted(registry.REGISTRY):
        meta = registry.meta(tool)
        info = states.get(tool, {})
        quota_info = quotas["sources"].get(tool)
        rows.append({
            "tool": tool,
            "cost": meta.cost,
            "latency": meta.latency,
            "timeout": meta.timeout,
            "state": info.get("state", "unknown"),
            "last_outcome": info.get("last_outcome"),
            "last_error": info.get("last_error"),
            "consecutive_failures": info.get("consecutive_failures", 0),
            "consecutive_empties": info.get("consecutive_empties", 0),
            "last_success": info.get("last_success"),
            "quota": quota_info["quota"] if quota_info else None,
            "quota_remaining": quota_info["remaining"] if quota_info else None,
        })
    return {"sources": rows, "budget": quotas}


@router.get("/health", summary="Sante et budget des sources")
async def sources_health():
    return await run_in_threadpool(_snapshot)
