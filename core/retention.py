"""Rétention : purge planifiée des conversations, logs et usage."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger("websearch-agent.retention")

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_PATH = Path(os.getenv("RETENTION_STATE_PATH", BASE_DIR / "data" / "retention_state.json"))


def purge_older_than(days: int, dry_run: bool = False) -> dict:
    from sqlalchemy import delete

    from infra.db import session_scope
    from infra.models import ClientLog, Message, Thread

    days = max(1, min(int(days), 3650))
    cutoff = time.time() - days * 86400
    with session_scope() as session:
        messages = session.execute(delete(Message).where(Message.created_at < cutoff)).rowcount
        threads = session.execute(delete(Thread).where(Thread.updated_at < cutoff)).rowcount
        client_logs = session.execute(delete(ClientLog).where(ClientLog.timestamp < cutoff)).rowcount
        if dry_run:
            session.rollback()

    api_calls = 0
    api_path = BASE_DIR / "data" / "api_calls.db"
    if api_path.exists():
        conn = sqlite3.connect(api_path, timeout=10)
        try:
            if dry_run:
                api_calls = conn.execute("SELECT COUNT(*) FROM api_calls WHERE ts<?", (cutoff,)).fetchone()[0]
            else:
                api_calls = conn.execute("DELETE FROM api_calls WHERE ts<?", (cutoff,)).rowcount
                conn.commit()
        finally:
            conn.close()
    return {
        "days": days,
        "dry_run": dry_run,
        "messages": messages,
        "threads": threads,
        "client_logs": client_logs,
        "api_calls": api_calls,
    }


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):  # silent-ok: etat absent/corrompu -> vide
        return {}


def _save_state(day: str) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps({"last_run": day}, indent=2), encoding="utf-8")


def maybe_run_scheduled() -> dict | None:
    """Purge quotidienne si `privacy.auto_purge` est actif (idempotent/jour)."""
    from core.settings import _load_settings

    privacy = _load_settings().get("privacy", {})
    if not privacy.get("auto_purge"):
        return None
    day = dt.date.today().isoformat()
    if _load_state().get("last_run") == day:
        return None
    days = int(privacy.get("retention_days", 30) or 30)
    try:
        result = purge_older_than(days, dry_run=False)
    except Exception as exc:
        logger.error("purge planifiee echouee: %s", exc)
        return None
    _save_state(day)
    logger.info("purge planifiee: %s", result)
    return result
