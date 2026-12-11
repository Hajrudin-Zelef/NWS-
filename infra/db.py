"""Couche base de données (SQLAlchemy, mode synchrone).

Le même code sert deux dialectes, choisis par ``DATABASE_URL`` :

* Simple  : ``sqlite:///…`` (défaut, fichier ``data/threads.db``)
* Échelle : ``postgresql+psycopg://…`` (nécessite ``psycopg``)

Les ``PRAGMA`` SQLite sont appliqués **uniquement** au dialecte SQLite.

On utilise volontairement un moteur **synchrone** : les modules historiques
(``threads.py``, ``clients.py``, ``core/api_calls.py``…) exposent une API
synchrone déjà exécutée dans des threads (``asyncio.to_thread``). Cela permet
un portage sans changer les routes ni leur comportement.

L'URL asynchrone (``postgresql+asyncpg://``, ``sqlite+aiosqlite://``) est
normalisée vers son équivalent synchrone.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_SQLITE_PRAGMAS = (
    "journal_mode=WAL",
    "synchronous=NORMAL",
    "foreign_keys=ON",
    "busy_timeout=5000",
    "temp_store=MEMORY",
    "mmap_size=268435456",
    "wal_autocheckpoint=1000",
)

_engine: Any | None = None
_session_factory: Any | None = None
_tables_ready = False


def is_sqlite(url: str) -> bool:
    return url.split(":", 1)[0].startswith("sqlite")


def default_sqlite_url() -> str:
    """URL SQLite par défaut (compatible ``THREADS_DB_PATH`` historique)."""
    raw_path = (
        os.getenv("THREADS_DB_PATH")
        or os.getenv("NWS_SQLITE_PATH")
        or "data/threads.db"
    )
    path = Path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip() or default_sqlite_url()


def sync_url(url: str | None = None) -> str:
    """Normalise une URL async/standard vers un dialecte synchrone."""
    resolved = url or database_url()
    if resolved.startswith("postgresql+asyncpg"):
        return "postgresql+psycopg" + resolved[len("postgresql+asyncpg") :]
    if resolved.startswith("postgresql://"):
        return "postgresql+psycopg://" + resolved[len("postgresql://") :]
    if resolved.startswith("sqlite+aiosqlite"):
        return "sqlite" + resolved[len("sqlite+aiosqlite") :]
    return resolved


def get_engine(url: str | None = None):
    """Retourne (et mémorise) le moteur SQLAlchemy synchrone."""
    global _engine
    if _engine is not None:
        return _engine

    from sqlalchemy import create_engine
    from sqlalchemy import event

    resolved = sync_url(url)
    if is_sqlite(resolved):
        _engine = create_engine(
            resolved,
            future=True,
            connect_args={"check_same_thread": False, "timeout": 15},
        )

        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            try:
                for pragma in _SQLITE_PRAGMAS:
                    cursor.execute(f"PRAGMA {pragma}")
            finally:
                cursor.close()
    else:
        _engine = create_engine(
            resolved,
            future=True,
            pool_pre_ping=True,
            pool_size=int(os.getenv("NWS_DB_POOL_SIZE", "10")),
            max_overflow=int(os.getenv("NWS_DB_MAX_OVERFLOW", "10")),
        )
    return _engine


def get_sessionmaker():
    global _session_factory
    if _session_factory is None:
        from sqlalchemy.orm import sessionmaker

        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Any]:
    """Session transactionnelle (commit auto, rollback sur erreur)."""
    init_db()
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(force: bool = False) -> None:
    """Crée les tables manquantes (idempotent)."""
    global _tables_ready
    if _tables_ready and not force:
        return
    from infra.models import Base

    Base.metadata.create_all(get_engine())
    _tables_ready = True


def ping() -> None:
    """Vérifie que la base répond (healthcheck)."""
    from sqlalchemy import text

    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def dispose() -> None:
    global _engine, _session_factory, _tables_ready
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    _tables_ready = False
