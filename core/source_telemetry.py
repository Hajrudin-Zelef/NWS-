"""
Telemetrie unifiee des appels de sources.

Une reponse vide n'est pas un succes : elle incremente un compteur distinct et
peut ouvrir le circuit breaker. Toute la logique « appel -> stats -> circuit ->
sante -> evenement » vit ici, pour que `/search` et `smart_search` se comportent
pareil.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from core.circuit_breaker import circuit_breaker
from core.logging_setup import log_event
from core.monitoring import source_stats
from core.source_health import health

logger = logging.getLogger("websearch-agent.sources")

Outcome = Literal["ok", "empty", "error"]


def record_call(
    source: str,
    results: Any,
    duration: float,
    origin: str = "search",
    error: bool = False,
    exc: BaseException | None = None,
) -> Outcome:
    """Enregistre un appel de source et retourne son issue.

    - `ok`    : au moins un resultat exploitable
    - `empty` : source joignable mais zero resultat (echec doux)
    - `error` : exception (echec dur)
    """
    count = len(results) if isinstance(results, (list, tuple)) else 0
    error_type = None
    if error:
        from sources._base import classify_error

        error_type = classify_error(exc or RuntimeError("source"))

    if error:
        outcome: Outcome = "error"
        source_stats.record(source, False, duration, origin=origin)
        circuit_breaker.record_failure(source)
    elif count == 0:
        outcome = "empty"
        source_stats.record(source, False, duration, origin=origin)
        circuit_breaker.record_empty(source)
    else:
        outcome = "ok"
        source_stats.record(source, True, duration, origin=origin)
        circuit_breaker.record_success(source)

    health.record(source, outcome, duration=duration, error_type=error_type)

    level = logging.DEBUG if outcome == "ok" else logging.WARNING
    log_event(
        logger,
        f"source.call.{outcome}",
        level=level,
        msg=f"appel source {outcome}",
        source=source,
        origin=origin,
        results=count,
        duration_ms=round(duration * 1000, 1),
        error_type=error_type,
    )
    return outcome
