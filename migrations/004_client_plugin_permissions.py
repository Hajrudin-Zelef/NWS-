"""
Migration 004 : permissions de plug-ins par application.

Ajoute ``allowed_plugins`` et ``allowed_tools`` sur ``clients`` et accorde les
scopes ``connector:read`` / ``mcp:tools`` aux clients existants. Idempotente et
compatible SQLite / PostgreSQL (via SQLAlchemy, contrairement a la 003).
"""

import json
import logging

from sqlalchemy import inspect, text

logger = logging.getLogger("websearch-agent.migrations")

PLUGIN_SCOPES = ("connector:read", "mcp:tools")
ALEMBIC_HEAD = "b7c1d2e3f4a5"


def _add_column(conn, columns: set[str], name: str) -> None:
    if name in columns:
        return
    conn.execute(text(f"ALTER TABLE clients ADD COLUMN {name} TEXT NOT NULL DEFAULT '[]'"))
    columns.add(name)
    logger.info("Migration 004: colonne %s ajoutee", name)


def migrate_004_client_plugin_permissions() -> None:
    from infra.db import get_engine

    engine = get_engine()
    inspector = inspect(engine)
    if "clients" not in inspector.get_table_names():
        logger.info("table clients absente, migration 004 ignoree")
        return

    columns = {column["name"] for column in inspector.get_columns("clients")}
    with engine.begin() as conn:
        if "alembic_version" in inspector.get_table_names():
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if version and version != ALEMBIC_HEAD:
                logger.info(
                    "Migration 004 deleguee a Alembic (version %s -> %s)",
                    version,
                    ALEMBIC_HEAD,
                )
                return
        _add_column(conn, columns, "allowed_plugins")
        _add_column(conn, columns, "allowed_tools")

        rows = conn.execute(text("SELECT id, scopes FROM clients")).fetchall()
        for client_id, scopes_raw in rows:
            try:
                scopes = json.loads(scopes_raw or "[]")
            except (json.JSONDecodeError, TypeError):  # silent-ok: scopes invalides -> vides
                scopes = []
            if not isinstance(scopes, list):
                scopes = []
            changed = False
            for scope in PLUGIN_SCOPES:
                if scope not in scopes:
                    scopes.append(scope)
                    changed = True
            if changed:
                conn.execute(
                    text("UPDATE clients SET scopes = :scopes WHERE id = :id"),
                    {"scopes": json.dumps(scopes), "id": client_id},
                )
        logger.info("Migration 004 appliquee")
