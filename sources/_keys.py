"""Rotation de cles multiples pour un provider (401/402/403 = cle morte, 429 = pause)."""

from __future__ import annotations

import threading
import time

_dead: dict[str, set[str]] = {}
_cooldown: dict[tuple[str, str], float] = {}
_lock = threading.Lock()


def is_dead(provider: str, key: str) -> bool:
    with _lock:
        if key in _dead.get(provider, set()):
            return True
        return _cooldown.get((provider, key), 0) > time.time()


def mark_dead(provider: str, key: str) -> None:
    with _lock:
        _dead.setdefault(provider, set()).add(key)


def mark_cooldown(provider: str, key: str, seconds: int = 300) -> None:
    with _lock:
        _cooldown[(provider, key)] = time.time() + seconds


def alive(provider: str, keys: list[str]) -> list[str]:
    return [k for k in keys if not is_dead(provider, k)]


def state_of(provider: str, key: str) -> str:
    """alive | dead | cooldown (pour l'admin, jamais de valeur)."""
    with _lock:
        if key in _dead.get(provider, set()):
            return "dead"
        if _cooldown.get((provider, key), 0) > time.time():
            return "cooldown"
        return "alive"


def cooldown_until(provider: str, key: str) -> float | None:
    """Fin de pause (epoch) ou None."""
    with _lock:
        until = _cooldown.get((provider, key), 0)
        return until if until > time.time() else None
