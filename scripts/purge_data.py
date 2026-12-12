#!/usr/bin/env python3
"""Purge les conversations et journaux clients plus anciens que N jours.

Usage :
    ./venv/bin/python scripts/purge_data.py --days 30
    ./venv/bin/python scripts/purge_data.py --days 30 --dry-run
    ./venv/bin/python scripts/purge_data.py --all
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import delete  # noqa: E402

from infra.db import session_scope  # noqa: E402
from infra.models import ClientLog, Message, Thread  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Purge des donnees anciennes")
    parser.add_argument(
        "--days",
        type=int,
        default=int(os.getenv("PRIVACY_RETENTION_DAYS", "30")),
        help="Retention en jours (defaut : PRIVACY_RETENTION_DAYS ou 30)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Compter sans supprimer")
    parser.add_argument("--all", action="store_true", help="Supprimer toutes les donnees")
    args = parser.parse_args()

    days = max(1, int(args.days))
    cutoff = time.time() + 1 if args.all else time.time() - days * 86400
    label = "toutes les donnees" if args.all else f"donnees de plus de {days} jours"

    with session_scope() as session:
        messages = session.execute(delete(Message).where(Message.created_at < cutoff)).rowcount
        threads = session.execute(delete(Thread).where(Thread.updated_at < cutoff)).rowcount
        client_logs = session.execute(
            delete(ClientLog).where(ClientLog.timestamp < cutoff)
        ).rowcount
        if args.dry_run:
            session.rollback()

    prefix = "[dry-run] " if args.dry_run else ""
    print(
        f"{prefix}purge {label} : {messages} messages, {threads} conversations, "
        f"{client_logs} logs clients"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
