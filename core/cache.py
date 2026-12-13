"""
Cache LRU en memoire — resultats de recherche avec TTL.
Extrait de agent.py lors du refactoring.
"""

import logging
import threading
import time
from collections import OrderedDict

from core.settings import _get_setting

from infra.redis import enabled as _redis_enabled

logger = logging.getLogger("websearch-agent.cache")

_cache: OrderedDict[str, tuple[float, str]] = OrderedDict()
_CACHE_TTL = 300  # 5 minutes
_CACHE_MAX_SIZE = 200
_cache_lock = threading.Lock()


def _cache_log(event: str, query: str, tools) -> None:
    try:
        from core.logging_setup import log_event
        log_event(logging.getLogger("websearch-agent"), event, msg=event.replace(".", " "),
                  tools=list(tools), query_len=len(query or ""))
    except Exception:  # silent-ok: la journalisation ne doit jamais casser le cache
        pass


def _get_cache_ttl() -> int:
    return _get_setting("cache", "ttl", _CACHE_TTL)


def _get_cache_max_size() -> int:
    return _get_setting("cache", "max_size", _CACHE_MAX_SIZE)


def _cache_key(query: str, tools: list[str], client_id: str = "") -> str:
    return f"{client_id}|{query}|{'|'.join(tools)}"


def _get_cached(query: str, tools: list[str], client_id: str = "") -> str | None:
    key = _cache_key(query, tools, client_id)
    if _redis_enabled():
        try:
            from infra.state import cache_get

            cached = cache_get(key)
        except Exception:  # silent-ok: Redis indisponible -> miss
            logger.warning("cache Redis indisponible (get)", exc_info=True)
            cached = None
        from core.monitoring import cache_stats

        if cached is not None:
            cache_stats.hit()
            _cache_log("cache.hit", query, tools)
            return cached
        cache_stats.miss()
        _cache_log("cache.miss", query, tools)
        return None
    with _cache_lock:
        if key in _cache:
            ts, result = _cache[key]
            if time.time() - ts < _get_cache_ttl():
                _cache.move_to_end(key)
                from core.monitoring import cache_stats
                cache_stats.hit()
                _cache_log("cache.hit", query, tools)
                return result
            del _cache[key]
    from core.monitoring import cache_stats
    cache_stats.miss()
    _cache_log("cache.miss", query, tools)
    return None


def _set_cached(query: str, tools: list[str], result: str, client_id: str = ""):
    key = _cache_key(query, tools, client_id)
    if _redis_enabled():
        try:
            from infra.state import cache_set

            cache_set(key, result, _get_cache_ttl())
        except Exception:  # silent-ok: Redis indisponible -> pas de cache
            logger.warning("cache Redis indisponible (set)", exc_info=True)
        return
    with _cache_lock:
        now = time.time()
        # Remove expired entries
        while _cache:
            oldest_key = next(iter(_cache))
            ts, _ = _cache[oldest_key]
            if now - ts > _get_cache_ttl():
                del _cache[oldest_key]
            else:
                break
        # Add new entry, evict LRU if at capacity
        _cache[key] = (now, result)
        _cache.move_to_end(key)
        while len(_cache) > _get_cache_max_size():
            _cache.popitem(last=False)


def _cache_stats() -> dict:
    """Retourne les stats du cache."""
    with _cache_lock:
        return {"size": len(_cache), "max_size": _get_cache_max_size()}


def _cache_clear():
    """Vide le cache."""
    with _cache_lock:
        _cache.clear()
