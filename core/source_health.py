"""
Sante des sources : etat derive des appels reels (aucun cout supplementaire).

Chaque appel enregistre son issue (`ok`, `empty`, `error`) ; l'etat expose est
`ok`, `degraded`, `down` ou `unknown`. Les echecs d'authentification et les
reponses vides repetees font baisser la source dans les selections suivantes.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Literal

logger = logging.getLogger("websearch-agent.source_health")

State = Literal["ok", "degraded", "down", "unknown"]


class SourceHealth:
    def __init__(
        self,
        down_threshold: int = 3,
        empty_threshold: int = 5,
        recovery: float = 300.0,
    ):
        self._down_threshold = down_threshold
        self._empty_threshold = empty_threshold
        self._recovery = recovery
        self._lock = threading.RLock()
        self._failures: dict[str, int] = defaultdict(int)
        self._empties: dict[str, int] = defaultdict(int)
        self._last_outcome: dict[str, str] = {}
        self._last_error: dict[str, str] = {}
        self._last_seen: dict[str, float] = {}
        self._last_success: dict[str, float] = {}
        self._last_duration: dict[str, float] = {}
        self._down_since: dict[str, float] = {}
        self._total: dict[str, dict[str, int]] = defaultdict(lambda: {"ok": 0, "empty": 0, "error": 0})

    def record(
        self,
        source: str,
        outcome: str,
        duration: float = 0.0,
        error_type: str | None = None,
    ) -> None:
        now = time.time()
        with self._lock:
            self._last_seen[source] = now
            if outcome == "ok":
                self._failures[source] = 0
                self._empties[source] = 0
                self._down_since.pop(source, None)
                self._last_success[source] = now
                self._total[source]["ok"] += 1
            elif outcome == "empty":
                self._empties[source] += 1
                self._total[source]["empty"] += 1
                if self._empties[source] >= self._empty_threshold:
                    self._down_since.setdefault(source, now)
            else:
                self._failures[source] += 1
                self._total[source]["error"] += 1
                if error_type:
                    self._last_error[source] = error_type
                if self._failures[source] >= self._down_threshold:
                    self._down_since.setdefault(source, now)
            self._last_duration[source] = round(duration * 1000.0, 1)
            self._last_outcome[source] = outcome

    def state(self, source: str) -> State:
        with self._lock:
            if source not in self._last_outcome:
                return "unknown"
            down_since = self._down_since.get(source)
            now = time.time()
            if down_since is not None:
                if now - down_since < self._recovery:
                    return "down"
                # Fenetre de recuperation passee : on retente la source.
                self._down_since.pop(source, None)
                self._failures[source] = 0
                self._empties[source] = 0
                return "unknown"
            if self._failures.get(source) or self._empties.get(source):
                return "degraded"
            return "ok"

    def allows(self, source: str) -> bool:
        return self.state(source) != "down"

    def snapshot(self) -> dict:
        with self._lock:
            sources = set(self._last_outcome)
            return {
                source: {
                    "state": self.state(source),
                    "consecutive_failures": self._failures.get(source, 0),
                    "consecutive_empties": self._empties.get(source, 0),
                    "last_outcome": self._last_outcome.get(source),
                    "last_error": self._last_error.get(source),
                    "last_seen": self._last_seen.get(source),
                    "last_success": self._last_success.get(source),
                    "last_duration_ms": self._last_duration.get(source),
                    "counts": dict(self._total.get(source, {})),
                }
                for source in sorted(sources)
            }


health = SourceHealth()
