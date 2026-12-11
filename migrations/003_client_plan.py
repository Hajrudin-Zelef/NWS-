"""
Migration 003 : ajout du plan client (basic / standard / unlimited).

Idempotente. Mappe les clients existants connus vers leur plan cible, laisse les
autres en `basic`.
"""

import logging
import os
import sqlite3
from pathlib import Path

logger = logging.getLogger("websearch-agent.migrations")

_DB_PATH = os.getenv("THREADS_DB_PATH", str(Path(__file__).parent.parent / "data" / "threads.db"))

_PLAN_BY_NAME: dict[str, str] = {}


def migrate_003_client_plan() -> None:
    if not os.path.exists(_DB_PATH):
        logger.info("DB non trouvee, migration 003 non necessaire")
        return

    db = sqlite3.connect(_DB_PATH)
    try:
        columns = [row[1] for row in db.execute("PRAGMA table_info(clients)").fetchall()]
        if not columns:
            logger.info("table clients absente, migration 003 ignoree")
            return
        if "plan" not in columns:
            db.execute("ALTER TABLE clients ADD COLUMN plan TEXT NOT NULL DEFAULT 'basic'")
            logger.info("Migration 003: colonne plan ajoutee")
        from core.plans import get as get_plan

        for name, plan in _PLAN_BY_NAME.items():
            spec = get_plan(plan)
            db.execute(
                "UPDATE clients SET plan = ?, rate_limit = ? WHERE name = ?",
                (spec.name, spec.rate_limit, name),
            )
        db.commit()
        logger.info("Migration 003 appliquee")
    finally:
        db.close()
