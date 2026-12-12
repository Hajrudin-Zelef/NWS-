"""
Garde-fous de concurrence pour les routes couteuses.

`concurrency_slot` resserve une place selon le plan du client et traduit une
saturation en `429` avec `Retry-After` — jamais de blocage ni de crash.
"""

from __future__ import annotations

import contextlib
import logging

from fastapi import HTTPException

from core import plans
from core.concurrency import TooBusy, limiter

logger = logging.getLogger("websearch-agent.guards")


def is_admin_request(request) -> bool:
    """Vrai si la requete porte une session admin valide (interface integree)."""
    try:
        from routes.auth import _validate_session

        token = request.cookies.get("admin_session") if request is not None else None
        return bool(token and _validate_session(token))
    except Exception as exc:
        logger.debug("verification session admin impossible: %s", exc)
        return False


def admin_as_client(request) -> dict | None:
    """Client virtuel illimite pour l'interface d'administration."""
    if request is not None and is_admin_request(request):
        return {"id": "admin", "plan": "unlimited", "scopes": ["read", "write"], "rate_limit": 0}
    return None


@contextlib.asynccontextmanager
async def concurrency_slot(client: dict | None, client_ip: str):
    plan = plans.for_client(client)
    limit = plans.effective_concurrency(client)
    key = f"client:{client['id']}" if client else f"ip:{client_ip}"
    try:
        await limiter.acquire(key, limit)
    except TooBusy as exc:
        logger.warning(
            "saturation: %s (plan %s, limite %d) — 429",
            key, plan.name, limit,
        )
        raise HTTPException(
            status_code=429,
            detail="Trop de requetes simultanees. Reessayez dans un instant.",
            headers={"Retry-After": "2"},
        ) from exc
    try:
        yield
    finally:
        limiter.release(key)


def require_feature(client: dict | None, feature: str) -> None:
    """Refuse une fonctionnalite non incluse dans le plan du client."""
    plan = plans.for_client(client)
    if not getattr(plan, feature, False):
        raise HTTPException(
            status_code=403,
            detail=f"Fonctionnalite '{feature}' non incluse dans le plan {plan.name}.",
        )
