"""État partagé entre workers via Redis (mode Échelle).

Ces helpers ne sont utilisés que lorsque ``REDIS_URL`` est configuré. En mode
Simple, les modules gardent leur état en mémoire (aucun appel ici).

Le code métier ne dépend pas de Redis : ce sont les modules d'état
(`routes/rate_limit.py`, `core/cache.py`, `core/concurrency.py`,
`routes/auth.py`) qui choisissent l'implémentation selon le mode.
"""

from __future__ import annotations

import secrets
import time
import uuid

from infra.redis import enabled as redis_enabled
from infra.redis import get_redis, get_sync_redis

__all__ = [
    "redis_enabled",
    "rate_limit_allow",
    "cache_get",
    "cache_set",
    "create_session",
    "validate_session",
    "invalidate_sessions",
    "acquire_slot",
    "release_slot",
    "acquire_slot_sync",
    "release_slot_sync",
]


# --- Rate limiting : fenêtre glissante atomique (ZSET) ---

_RATE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count < max_requests then
  redis.call('ZADD', key, now, member)
  redis.call('EXPIRE', key, window + 1)
  return {1, 0}
end
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
local retry = window
if oldest[2] then
  retry = math.ceil(window - (now - tonumber(oldest[2])))
end
if retry < 1 then retry = 1 end
return {0, retry}
"""


def rate_limit_allow(key: str, max_requests: int, window: int = 60) -> tuple[bool, int]:
    member = f"{time.time()}:{uuid.uuid4().hex}"
    result = get_sync_redis().eval(
        _RATE_LUA,
        1,
        f"nws:rl:{key}",
        time.time(),
        window,
        max_requests,
        member,
    )
    return bool(result[0]), int(result[1])


# --- Cache de résultats (TTL) ---


def cache_get(cache_key: str) -> str | None:
    return get_sync_redis().get(f"nws:cache:{cache_key}")


def cache_set(cache_key: str, result: str, ttl: int) -> None:
    get_sync_redis().set(
        f"nws:cache:{cache_key}", result, ex=max(1, int(ttl))
    )


# --- Sessions admin (TTL + index pour invalidation globale) ---


def create_session(ttl: int) -> str:
    token = secrets.token_urlsafe(32)
    client = get_sync_redis()
    client.set(f"nws:sess:{token}", "1", ex=max(1, int(ttl)))
    client.sadd("nws:sessions", token)
    client.expire("nws:sessions", max(1, int(ttl)))
    return token


def validate_session(token: str) -> bool:
    if not token:
        return False
    return bool(get_sync_redis().exists(f"nws:sess:{token}"))


def invalidate_sessions(keep: str | None = None) -> int:
    client = get_sync_redis()
    tokens = client.smembers("nws:sessions")
    removed = 0
    for token in tokens:
        if keep and token == keep:
            continue
        if client.delete(f"nws:sess:{token}"):
            removed += 1
        client.srem("nws:sessions", token)
    return removed


# --- Concurrence : sémaphore distribué (ZSET + purge des slots expirés) ---

_CONCURRENCY_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - ttl)
local count = redis.call('ZCARD', key)
if count < limit then
  redis.call('ZADD', key, now, member)
  redis.call('EXPIRE', key, ttl + 1)
  return 1
end
return 0
"""


async def acquire_slot(key: str, limit: int, ttl: int = 120) -> str | None:
    """Réserve un slot ; retourne le jeton (à passer à release_slot) ou None."""
    member = uuid.uuid4().hex
    ok = await get_redis().eval(
        _CONCURRENCY_LUA,
        1,
        key,
        time.time(),
        max(1, int(limit)),
        max(1, int(ttl)),
        member,
    )
    return member if ok else None


async def release_slot(key: str, member: str | None) -> None:
    if not member:
        return
    await get_redis().zrem(key, member)


def acquire_slot_sync(key: str, limit: int, ttl: int = 120) -> str | None:
    """Variante synchrone (utilisée par le limiteur de concurrence)."""
    member = uuid.uuid4().hex
    ok = get_sync_redis().eval(
        _CONCURRENCY_LUA,
        1,
        key,
        time.time(),
        max(1, int(limit)),
        max(1, int(ttl)),
        member,
    )
    return member if ok else None


def release_slot_sync(key: str, member: str | None) -> None:
    if member:
        get_sync_redis().zrem(key, member)
