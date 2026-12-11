"""Verrou de leader pour les tâches de fond.

En mode Simple (un seul process), le verrou est un no-op. En mode Échelle, il
repose sur Redis (``SET NX PX`` + libération atomique) afin qu'une seule
instance exécute les boucles de fond (alertes, rollup, purge).
"""

from __future__ import annotations

import uuid
from typing import Protocol


class LeaderLock(Protocol):
    async def acquire(self, name: str, ttl: int = 30) -> bool:
        ...

    async def renew(self, name: str, ttl: int = 30) -> bool:
        ...

    async def release(self, name: str) -> None:
        ...


class NoopLeaderLock:
    """Mode Simple : un seul process, il est toujours « leader »."""

    async def acquire(self, name: str, ttl: int = 30) -> bool:
        return True

    async def renew(self, name: str, ttl: int = 30) -> bool:
        return True

    async def release(self, name: str) -> None:
        return None


class RedisLeaderLock:
    """Verrou distribué Redis (mode Échelle)."""

    _RELEASE_LUA = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then "
        "return redis.call('del', KEYS[1]) else return 0 end"
    )
    _RENEW_LUA = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then "
        "return redis.call('pexpire', KEYS[1], ARGV[2]) else return 0 end"
    )

    def __init__(self, client=None) -> None:
        self._client = client
        self._tokens: dict[str, str] = {}

    def _get_client(self):
        if self._client is None:
            from infra.redis import get_redis

            self._client = get_redis()
        return self._client

    async def acquire(self, name: str, ttl: int = 30) -> bool:
        token = uuid.uuid4().hex
        acquired = await self._get_client().set(
            f"nws:lock:{name}", token, nx=True, px=max(1, ttl) * 1000
        )
        if acquired:
            self._tokens[name] = token
            return True
        return False

    async def release(self, name: str) -> None:
        token = self._tokens.pop(name, None)
        if not token:
            return
        await self._get_client().eval(
            self._RELEASE_LUA, 1, f"nws:lock:{name}", token
        )

    async def renew(self, name: str, ttl: int = 30) -> bool:
        token = self._tokens.get(name)
        if not token:
            return False
        renewed = await self._get_client().eval(
            self._RENEW_LUA,
            1,
            f"nws:lock:{name}",
            token,
            max(1, int(ttl)) * 1000,
        )
        return bool(renewed)


def get_leader_lock(deployment=None) -> LeaderLock:
    """Retourne le verrou adapté au mode de déploiement."""
    if deployment is None:
        from infra.mode import resolve_mode

        deployment = resolve_mode()
    if getattr(deployment, "mode", "simple") == "scale":
        return RedisLeaderLock()
    return NoopLeaderLock()
