"""
Limiteur de concurrence : protege le service contre la saturation.

Deux niveaux : un plafond global (toutes sources confondues) et un plafond par
client (issu de son plan). `acquire` attend un court instant puis leve `TooBusy`,
que les routes traduisent en `429` avec `Retry-After` — jamais de crash ni de
blocage indefini.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import deque

from infra import state as _shared
from infra.redis import enabled as _redis_enabled

logger = logging.getLogger("websearch-agent.concurrency")

GLOBAL_LIMIT = int(os.getenv("MAX_CONCURRENT_LLM", "32"))
DEFAULT_WAIT = float(os.getenv("CONCURRENCY_WAIT_SECONDS", "2.0"))


class TooBusy(RuntimeError):
    """Aucune place disponible dans le delai d'attente."""


class _Counter:
    """Compteur borné avec file d'attente équitable (non bloquant si wait=0)."""

    def __init__(self, limit: int):
        self.limit = max(1, int(limit))
        self.used = 0
        self._waiters: deque[asyncio.Future] = deque()

    def try_acquire(self) -> bool:
        if self.used < self.limit:
            self.used += 1
            return True
        return False

    async def acquire(self, wait: float) -> bool:
        if self.try_acquire():
            return True
        if wait <= 0:
            return False
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._waiters.append(fut)
        try:
            await asyncio.wait_for(fut, timeout=wait)
            return True
        except asyncio.TimeoutError:
            logger.debug("attente de place expiree, requete refusee")
            try:
                self._waiters.remove(fut)
            except ValueError:
                logger.debug("waiter deja retire de la file")
            return False

    def release(self) -> None:
        # Transfere la place au premier en attente, sinon libere le compteur.
        while self._waiters:
            fut = self._waiters.popleft()
            if not fut.done():
                fut.set_result(True)
                return
        self.used = max(0, self.used - 1)


class ConcurrencyLimiter:
    def __init__(self, global_limit: int = GLOBAL_LIMIT):
        self._global_limit = max(1, int(global_limit))
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._global: _Counter | None = None
        self._per_client: dict[str, _Counter] = {}
        self._active: dict[str, int] = {}
        self._active_total = 0
        self._redis_tokens: dict[str, list[tuple[str, str]]] = {}

    def _ensure_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop = loop
            self._global = _Counter(self._global_limit)
            self._per_client = {}
            self._active = {}
            self._active_total = 0

    def _counter(self, key: str, limit: int) -> _Counter:
        counter = self._per_client.get(key)
        if counter is None or counter.limit != max(1, int(limit)):
            counter = _Counter(limit)
            self._per_client[key] = counter
        return counter

    async def acquire(self, key: str, limit: int, wait: float = DEFAULT_WAIT) -> None:
        if _redis_enabled():
            await self._acquire_redis(key, limit, wait)
            return
        self._ensure_loop()
        assert self._global is not None
        if not await self._global.acquire(wait):
            raise TooBusy(key)
        if not await self._counter(key, limit).acquire(wait):
            self._global.release()
            raise TooBusy(key)
        with self._lock:
            self._active[key] = self._active.get(key, 0) + 1
            self._active_total += 1

    async def _acquire_redis(self, key: str, limit: int, wait: float) -> None:
        """Sémaphore distribué (ZSET Redis) avec attente bornée."""
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            global_token = _shared.acquire_slot_sync(
                "nws:cc:__global__", self._global_limit
            )
            if global_token:
                client_token = _shared.acquire_slot_sync(f"nws:cc:{key}", limit)
                if client_token:
                    self._redis_tokens.setdefault(key, []).append(
                        (global_token, client_token)
                    )
                    return
                _shared.release_slot_sync("nws:cc:__global__", global_token)
            if time.monotonic() >= deadline:
                raise TooBusy(key)
            await asyncio.sleep(0.05)

    def release(self, key: str) -> None:
        tokens = self._redis_tokens.get(key)
        if tokens:
            global_token, client_token = tokens.pop()
            _shared.release_slot_sync(f"nws:cc:{key}", client_token)
            _shared.release_slot_sync("nws:cc:__global__", global_token)
            return
        if self._global is None:
            return
        counter = self._per_client.get(key)
        if counter is not None:
            counter.release()
        self._global.release()
        with self._lock:
            if self._active.get(key):
                self._active[key] -= 1
                self._active_total = max(0, self._active_total - 1)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "active": self._active_total,
                "global_limit": self._global_limit,
                "by_client": {k: v for k, v in self._active.items() if v},
            }


limiter = ConcurrencyLimiter()
