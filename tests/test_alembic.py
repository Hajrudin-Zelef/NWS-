"""Tests du bootstrap Alembic (base vide, base existante, idempotence)."""

from __future__ import annotations

from sqlalchemy import inspect

_APP_TABLES = {"threads", "messages", "clients", "client_logs"}


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_upgrade_creates_schema(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'fresh.db'}")
    from infra import db
    from infra.alembic_runner import run_migrations

    db.dispose()
    try:
        run_migrations()
        names = _tables(db.get_engine())
        assert _APP_TABLES | {"alembic_version"} <= names
        # Idempotent : une seconde exécution ne casse rien.
        run_migrations()
        assert _APP_TABLES <= _tables(db.get_engine())
    finally:
        db.dispose()


def test_existing_schema_is_stamped(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'legacy.db'}")
    from infra import db
    from infra.alembic_runner import run_migrations

    db.dispose()
    try:
        # Base créée par create_all, sans alembic_version (installation existante).
        db.init_db()
        assert "alembic_version" not in _tables(db.get_engine())
        db.dispose()

        run_migrations()
        assert "alembic_version" in _tables(db.get_engine())
        assert _APP_TABLES <= _tables(db.get_engine())
    finally:
        db.dispose()
