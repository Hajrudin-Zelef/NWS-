"""Clients Redis (mode Échelle uniquement).

En mode Simple, ``REDIS_URL`` est absent : aucune connexion n'est ouverte et
``enabled()`` retourne ``False``. Les imports de ``redis`` restent paresseux
pour ne pas alourdir le mode Simple.

On expose deux clients :

* ``get_redis()``      : client **asynchrone** (concurrence, leader lock).
* ``get_sync_redis()`` : client **synchrone** (rate-limit, cache, sessions),
  adapté aux modules historiques qui exposent une API synchrone.
"""

from __future__ import annotations

import os
from typing import Any

_async_client: Any | None = None
_sync_client: Any | None = None


def redis_url() -> str | None:
    return (os.getenv("REDIS_URL") or "").strip() or None


def enabled() -> bool:
    return redis_url() is not None


def get_redis():
    """Retourne (et mémorise) le client Redis asynchrone."""
    global _async_client
    if _async_client is not None:
        return _async_client
    url = redis_url()
    if not url:
        raise RuntimeError(
            "REDIS_URL n'est pas configuré : Redis est réservé au mode Échelle."
        )
    import redis.asyncio as aioredis

    _async_client = aioredis.from_url(
        url,
        encoding="utf-8",
        decode_responses=True,
        health_check_interval=30,
    )
    return _async_client


def get_sync_redis():
    """Retourne (et mémorise) le client Redis synchrone."""
    global _sync_client
    if _sync_client is not None:
        return _sync_client
    url = redis_url()
    if not url:
        raise RuntimeError(
            "REDIS_URL n'est pas configuré : Redis est réservé au mode Échelle."
        )
    import redis

    _sync_client = redis.Redis.from_url(
        url,
        encoding="utf-8",
        decode_responses=True,
        health_check_interval=30,
    )
    return _sync_client


async def close() -> None:
    """Ferme les clients Redis (arrêt propre / tests)."""
    global _async_client, _sync_client
    if _async_client is not None:
        await _async_client.aclose()
    _async_client = None
    if _sync_client is not None:
        _sync_client.close()
    _sync_client = None
