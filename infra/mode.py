"""Résolution et validation du mode de déploiement (Simple / Échelle).

Deux modes, un seul chemin de code :

* ``simple``  : SQLite + état en mémoire, **un seul worker**.
* ``scale``   : PostgreSQL + Redis, **plusieurs workers / instances**.

Le mode est déduit de la configuration, sauf si ``NWS_MODE`` est posé
explicitement. La validation empêche un démarrage incohérent (plusieurs
workers sans backends partagés, ou ``NWS_MODE=scale`` sans PostgreSQL/Redis).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

SIMPLE = "simple"
SCALE = "scale"

_VALID_MODES = (SIMPLE, SCALE)


def _int_env(name: str, default: int = 1) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:  # silent-ok: variable d'environnement invalide -> valeur par défaut
        return default


@dataclass(frozen=True)
class Deployment:
    """Instantané immuable de la configuration de déploiement."""

    mode: str
    database_url: str | None
    redis_url: str | None
    workers: int
    instances: int

    @property
    def db_is_postgres(self) -> bool:
        url = (self.database_url or "").strip()
        if not url:
            return False
        return url.split(":", 1)[0].startswith("postgresql")

    @property
    def is_shared(self) -> bool:
        """Vrai si l'état est réellement partagé entre process/instances."""
        return (
            self.mode == SCALE
            and self.db_is_postgres
            and bool((self.redis_url or "").strip())
        )

    @property
    def effective_workers(self) -> int:
        """Nombre total de process : workers par instance × instances."""
        return max(1, self.workers) * max(1, self.instances)


def resolve_mode() -> Deployment:
    """Déduit le mode depuis l'environnement (sans valider)."""
    explicit = (os.getenv("NWS_MODE") or "").strip().lower()
    database_url = (os.getenv("DATABASE_URL") or "").strip() or None
    redis_url = (os.getenv("REDIS_URL") or "").strip() or None
    workers = _int_env("WEB_CONCURRENCY", 1)
    instances = _int_env("NWS_INSTANCE_COUNT", 1)

    if explicit in _VALID_MODES:
        mode = explicit
    else:
        db_is_pg = bool(database_url) and database_url.split(":", 1)[0].startswith(
            "postgresql"
        )
        mode = SCALE if (db_is_pg and redis_url) else SIMPLE

    return Deployment(
        mode=mode,
        database_url=database_url,
        redis_url=redis_url,
        workers=workers,
        instances=instances,
    )


def _fail(headline: str, details: list[str] | None = None) -> None:
    lines = [headline]
    for detail in details or []:
        lines.append(f"  - {detail}")
    sys.stderr.write("\n".join(lines) + "\n")
    sys.stderr.flush()
    raise SystemExit(1)


def validate(deployment: Deployment | None = None) -> Deployment:
    """Valide la configuration de déploiement ou interrompt le démarrage.

    Retourne le ``Deployment`` résolu si tout est cohérent.
    """
    dep = deployment or resolve_mode()

    if dep.mode == SCALE:
        problems: list[str] = []
        if not dep.db_is_postgres:
            problems.append(
                "DATABASE_URL doit être une URL PostgreSQL "
                "(ex. postgresql+asyncpg://user:pass@host:5432/nws)"
            )
        if not (dep.redis_url or "").strip():
            problems.append("REDIS_URL est requis (ex. redis://host:6379/0)")
        if problems:
            _fail("NWS ne peut pas démarrer en mode Échelle : configuration incomplète", problems)

    if dep.effective_workers > 1 and not dep.is_shared:
        _fail(
            "NWS ne peut pas démarrer : plusieurs workers sans backends partagés.",
            [
                f"workers effectifs = {dep.effective_workers} "
                f"(WEB_CONCURRENCY={dep.workers} × NWS_INSTANCE_COUNT={dep.instances})",
                'le mode Simple (SQLite + mémoire) ne partage pas l\'état entre process.',
                "Configurez le mode Échelle :",
                "  NWS_MODE=scale",
                "  DATABASE_URL=postgresql+asyncpg://...",
                "  REDIS_URL=redis://...",
                "ou repassez à WEB_CONCURRENCY=1 / NWS_INSTANCE_COUNT=1.",
            ],
        )

    return dep


def current() -> Deployment:
    """Résolution + validation (à appeler au démarrage de l'application)."""
    return validate(resolve_mode())
