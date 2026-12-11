"""Budget mensuel du LLM : alerte a 80 %, arret a 100 %."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger("websearch-agent.llm_budget")

_REPO = Path(__file__).resolve().parent.parent
_PATH = Path(os.getenv("LLM_BUDGET_PATH", str(_REPO / "data" / "llm_usage.json")))
DEFAULT_MONTHLY_USD = float(os.getenv("LLM_MONTHLY_BUDGET_USD", "20"))
_LOCK = threading.Lock()


def _month() -> str:
    return dt.date.today().strftime("%Y-%m")


def _load() -> dict:
    try:
        data = json.loads(_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.debug("budget LLM absent, initialisation")
        return {"month": _month(), "spent_usd": 0.0}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("budget LLM illisible, remise a zero: %s", exc)
        return {"month": _month(), "spent_usd": 0.0}
    if data.get("month") != _month():
        return {"month": _month(), "spent_usd": 0.0}
    return data


def _save(data: dict) -> None:
    _PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(_PATH.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, _PATH)


def cap() -> float:
    try:
        from core.settings import _get_setting

        return float(_get_setting("deepsearch", "monthly_budget_usd", DEFAULT_MONTHLY_USD))
    except Exception as exc:
        logger.debug("budget configure illisible: %s", exc)
        return DEFAULT_MONTHLY_USD


def snapshot() -> dict:
    with _LOCK:
        data = _load()
    limit = cap()
    return {
        "month": data["month"],
        "spent_usd": round(float(data.get("spent_usd", 0)), 6),
        "cap_usd": limit,
        "remaining_usd": round(max(0.0, limit - float(data.get("spent_usd", 0))), 6),
        "alert": float(data.get("spent_usd", 0)) >= 0.8 * limit,
    }


def can_spend() -> bool:
    snap = snapshot()
    return snap["spent_usd"] < snap["cap_usd"]


def record(cost_usd: float) -> None:
    if not cost_usd:
        return
    with _LOCK:
        data = _load()
        data["spent_usd"] = round(float(data.get("spent_usd", 0)) + float(cost_usd), 6)
        _save(data)
    logger.info("cout LLM enregistre: +%.6f$ (total %.4f$)", cost_usd, data["spent_usd"])
