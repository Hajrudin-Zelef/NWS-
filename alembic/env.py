"""Environnement Alembic pour NWS.

L'URL de base est fournie par ``infra.db.sync_url()`` : elle suit
``DATABASE_URL`` (PostgreSQL) ou ``THREADS_DB_PATH`` (SQLite), exactement comme
l'application. ``render_as_batch`` assure les ALTER compatibles SQLite.
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infra.db import sync_url  # noqa: E402
from infra.models import Base  # noqa: E402

config = context.config
# On ne configure PAS le logging d'Alembic : l'application a le sien et
# fileConfig() désactiverait les loggers existants (casserait l'instrumentation).
target_metadata = Base.metadata
config.set_main_option("sqlalchemy.url", sync_url().replace("%", "%%"))


def run_migrations_offline() -> None:
    context.configure(
        url=sync_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
