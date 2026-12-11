"""
Budget quotidien par source : evite d'epuiser un fournisseur payant.

Les quotas par defaut viennent de `sources.registry`. Les sources gratuites
n'ont pas de quota (illimitees). L'etat est persiste dans data/budget.json et
remis a zero chaque jour.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import tempfile
import threading
from pathlib import Path

from sources.registry import REGISTRY, quota

logger = logging.getLogger("websearch-agent.budget")

_REPO = Path(__file__).resolve().parent.parent
_PATH = _REPO / "data" / "budget.json"
_LOCK = threading.Lock()

_state: dict[str, int] = {}
_day: str = ""

QUOTAS: dict[str, int] = {
    tool: meta.quota_per_day
    for tool, meta in REGISTRY.items()
    if meta.quota_per_day
}


def _today() -> str:
    return _dt.date.today().isoformat()


def _load() -> None:
    global _state, _day
    day = _today()
    if _day == day:
        return
    _state, _day = {}, day
    try:
        raw = json.loads(_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.debug("budget.json absent, compteurs neufs")
        return
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("budget illisible, remise a zero: %s", exc)
        return
    if raw.get("date") == day:
        counts = raw.get("counts") or {}
        _state = {k: int(v) for k, v in counts.items() if isinstance(v, (int, float))}


def _flush() -> None:
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(_PATH.parent), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"date": _day, "counts": _state}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, _PATH)
    except OSError as exc:
        logger.warning("ecriture budget impossible: %s", exc)


def remaining(tool: str) -> int | None:
    """Quota restant, ou None si la source est illimitee."""
    limit = QUOTAS.get(tool)
    if limit is None:
        return None
    with _LOCK:
        _load()
        return max(0, limit - _state.get(tool, 0))


def try_consume(tool: str) -> bool:
    """Reserve une unite de quota. False si le quota est epuise."""
    limit = QUOTAS.get(tool)
    with _LOCK:
        _load()
        if limit is None:
            return True
        used = _state.get(tool, 0)
        if used >= limit:
            logger.warning("quota epuise pour %s (%d/%d)", tool, used, limit)
            return False
        _state[tool] = used + 1
        _flush()
        return True


def exhausted(tool: str) -> bool:
    left = remaining(tool)
    return left is not None and left <= 0


def paid_used() -> int:
    """Appels payants consommes aujourd'hui (somme des compteurs quotas)."""
    with _LOCK:
        _load()
        return sum(_state.get(tool, 0) for tool in QUOTAS)


def paid_cap() -> int:
    """Plafond global d'appels payants / jour (0 = illimite)."""
    try:
        from core.settings import _get_setting

        return max(0, int(_get_setting("sources", "paid_daily_cap", 0) or 0))
    except (TypeError, ValueError) as exc:
        logger.warning("plafond payant illisible, ignore: %s", exc)
        return 0


def paid_cap_reached() -> bool:
    cap = paid_cap()
    return cap > 0 and paid_used() >= cap


def snapshot() -> dict:
    with _LOCK:
        _load()
        return {
            "date": _day,
            "paid_used": sum(_state.get(tool, 0) for tool in QUOTAS),
            "paid_cap": paid_cap(),
            "sources": {
                tool: {
                    "used": _state.get(tool, 0),
                    "quota": limit,
                    "remaining": max(0, limit - _state.get(tool, 0)),
                }
                for tool, limit in QUOTAS.items()
            },
        }
