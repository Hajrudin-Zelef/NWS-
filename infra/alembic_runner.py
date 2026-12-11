"""Application des migrations Alembic au démarrage.

Stratégie de bootstrap, sûre pour les bases existantes :

1. ``alembic_version`` présent  → ``upgrade head`` (applique les migrations en
   attente) ;
2. tables applicatives présentes mais pas ``alembic_version`` → ``stamp head``
   (adopte une base créée avant Alembic, sans recréer les tables) ;
3. base vide → ``upgrade head`` (crée le schéma).

Ainsi, les installations existantes ne cassent pas et les neuves passent par
Alembic.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import inspect

from infra.db import get_engine, sync_url

logger = logging.getLogger("nws.migrations")

ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = ROOT / "alembic.ini"
_APP_TABLES = {"threads", "messages", "clients", "client_logs"}
_done_for: str | None = None


def _config():
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    # ConfigParser interpole les « % » : on les échappe pour les URLs encodées.
    cfg.set_main_option("sqlalchemy.url", sync_url().replace("%", "%%"))
    return cfg


def run_migrations() -> None:
    """Applique le schéma Alembic (idempotent)."""
    global _done_for
    if not ALEMBIC_INI.is_file():
        logger.warning("alembic.ini absent : migrations ignorées")
        return

    url = sync_url()
    if _done_for == url:
        return

    from alembic import command

    tables = set(inspect(get_engine()).get_table_names())
    cfg = _config()

    if "alembic_version" not in tables and (tables & _APP_TABLES):
        logger.info("Base existante sans alembic_version : stamp head")
        command.stamp(cfg, "head")
    else:
        command.upgrade(cfg, "head")

    _done_for = url
