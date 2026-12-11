#!/usr/bin/env python3
"""Migration Simple → Échelle : copie SQLite vers PostgreSQL.

Le mode Simple stocke threads/messages/clients/client_logs dans une base SQLite
(`data/threads.db`). Ce script les recopie dans PostgreSQL (mode Échelle), de
façon **idempotente** (upsert par clé primaire), avec vérification des compteurs.

Le journal d'appels (`api_calls`) et les métriques restent en SQLite local
(décision de conception) : ils ne sont pas migrés.

Exemples :
    python scripts/migrate_simple_to_scale.py --database-url "$DATABASE_URL"
    python scripts/migrate_simple_to_scale.py --dry-run
    python scripts/migrate_simple_to_scale.py --force --batch-size 1000

Options :
    --source PATH        base SQLite source (défaut : $THREADS_DB_PATH ou data/threads.db)
    --database-url URL   URL PostgreSQL destination (défaut : $DATABASE_URL)
    --dry-run            n'écrit rien, affiche les compteurs
    --force              autorise une destination non vide (upsert)
    --batch-size N       commit tous les N enregistrements (défaut : 500)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Permet l'exécution directe : python scripts/migrate_simple_to_scale.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from infra.db import sync_url  # noqa: E402
from infra.models import Base, Client, ClientLog, Message, Thread  # noqa: E402

TABLES = ("clients", "threads", "messages", "client_logs")


def _source_url(source: str) -> str:
    path = Path(source)
    if not path.is_file():
        raise SystemExit(f"Base source introuvable : {path}")
    return f"sqlite:///{path}"


def _dest_url(url: str | None) -> str:
    resolved = (url or os.getenv("DATABASE_URL") or "").strip()
    if not resolved:
        raise SystemExit("DATABASE_URL (PostgreSQL) requis pour la migration.")
    resolved = sync_url(resolved)
    if not resolved.startswith("postgresql"):
        raise SystemExit(
            "La destination doit être PostgreSQL (postgresql+psycopg://…)."
        )
    return resolved


def _count(conn, table: str) -> int:
    try:
        return int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())
    except Exception:  # silent-ok: table absente = 0
        return 0


def _read(conn, table: str) -> list[dict]:
    try:
        rows = conn.execute(text(f"SELECT * FROM {table}")).mappings().all()
        return [dict(row) for row in rows]
    except Exception:  # silent-ok: table source absente
        return []


def _thread(row: dict) -> Thread:
    return Thread(
        id=row["id"],
        client_id=row.get("client_id") or "",
        title=row.get("title") or "",
        created_at=float(row.get("created_at") or 0.0),
        updated_at=float(row.get("updated_at") or 0.0),
        summary=row.get("summary") or "",
    )


def _message(row: dict) -> Message:
    return Message(
        id=row["id"],
        thread_id=row["thread_id"],
        role=row.get("role") or "user",
        content=row.get("content") or "",
        created_at=float(row.get("created_at") or 0.0),
        meta=row.get("metadata") or "{}",
    )


def _client(row: dict) -> Client:
    return Client(
        id=row["id"],
        name=row.get("name") or "",
        api_key_hash=row.get("api_key_hash") or "",
        client_secret_hash=row.get("client_secret_hash") or "",
        description=row.get("description") or "",
        created_at=float(row.get("created_at") or 0.0),
        last_used_at=row.get("last_used_at"),
        active=int(row.get("active") if row.get("active") is not None else 1),
        request_count=int(row.get("request_count") or 0),
        scopes=row.get("scopes") or "[]",
        rate_limit=int(row.get("rate_limit") or 30),
        plan=row.get("plan") or "basic",
    )


def _client_log(row: dict) -> ClientLog:
    return ClientLog(
        id=row["id"],
        client_id=row.get("client_id"),
        endpoint=row.get("endpoint") or "",
        method=row.get("method") or "",
        status_code=row.get("status_code"),
        ip_address=row.get("ip_address"),
        user_agent=row.get("user_agent"),
        timestamp=float(row.get("timestamp") or 0.0),
        query=row.get("query"),
        tools_used=row.get("tools_used"),
        path=row.get("path"),
        models_used=row.get("models_used"),
        response_time_ms=row.get("response_time_ms"),
        cached=int(row.get("cached") or 0),
    )


_BUILDERS = {
    "clients": _client,
    "threads": _thread,
    "messages": _message,
    "client_logs": _client_log,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Migration Simple → Échelle (SQLite → PostgreSQL)")
    parser.add_argument("--source", default=os.getenv("THREADS_DB_PATH") or "data/threads.db")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()

    source_engine = create_engine(_source_url(args.source), future=True)
    dest_engine = create_engine(_dest_url(args.database_url), future=True)

    Base.metadata.create_all(dest_engine)
    Session = sessionmaker(bind=dest_engine, expire_on_commit=False)

    with source_engine.connect() as src, dest_engine.connect() as dst:
        src_counts = {t: _count(src, t) for t in TABLES}
        dst_counts = {t: _count(dst, t) for t in TABLES}

    print("Source SQLite :", args.source)
    print("Destination   :", dest_engine.url.render_as_string(hide_password=True))
    print("Compteurs source :", src_counts)
    print("Compteurs dest.  :", dst_counts)

    if any(v > 0 for v in dst_counts.values()) and not args.force:
        raise SystemExit(
            "Destination non vide : relancez avec --force pour faire un upsert."
        )

    if args.dry_run:
        print("DRY-RUN : aucune écriture.")
        return 0

    session = Session()
    total = 0
    try:
        for table in TABLES:
            with source_engine.connect() as src:
                rows = _read(src, table)
            builder = _BUILDERS[table]
            for row in rows:
                session.merge(builder(row))
                total += 1
                if total % max(1, args.batch_size) == 0:
                    session.commit()
            session.commit()
            print(f"  {table}: {len(rows)} enregistrements traités")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    # Réaligne la séquence PostgreSQL de client_logs (id autoincrement).
    if dest_engine.dialect.name == "postgresql":
        with dest_engine.begin() as conn:
            max_id = conn.execute(text("SELECT COALESCE(MAX(id), 0) FROM client_logs")).scalar()
            if max_id:
                conn.execute(
                    text("SELECT setval(pg_get_serial_sequence('client_logs','id'), :m, true)"),
                    {"m": max_id},
                )

    # Vérification des compteurs.
    with dest_engine.connect() as dst:
        final = {t: _count(dst, t) for t in TABLES}
    print("Compteurs destination après migration :", final)
    ok = all(final[t] >= src_counts[t] for t in TABLES)
    print("MIGRATION", "OK" if ok else "INCOMPLETE", f"({total} lignes traitées)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
