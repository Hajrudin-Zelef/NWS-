"""Registre des migrations applicatives.

Indépendant du moteur de base : un fichier d'état JSON liste les versions
appliquées. Les migrations elles-mêmes restent idempotentes, donc les rejouer
est sans danger ; le registre sert à savoir où en est une installation et à
piloter `scripts/migrate.py`.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import time
from pathlib import Path

logger = logging.getLogger("websearch-agent.migrations")

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = Path(os.getenv("SCHEMA_VERSION_PATH") or ROOT / "data" / "schema_version.json")

# Ordre croissant. La version 1 est l'état initial (aucune migration).
MIGRATIONS = [
    {
        "version": 2,
        "name": "drop_plaintext_keys",
        "file": "002_drop_plaintext_keys.py",
        "func": "migrate_002_drop_plaintext_keys",
    },
    {
        "version": 3,
        "name": "client_plan",
        "file": "003_client_plan.py",
        "func": "migrate_003_client_plan",
    },
    {
        "version": 4,
        "name": "client_plugin_permissions",
        "file": "004_client_plugin_permissions.py",
        "func": "migrate_004_client_plugin_permissions",
    },
]


def _load() -> dict:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:  # silent-ok: premier demarrage
        return {"versions": []}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("etat des migrations illisible, reinitialise: %s", exc)
        return {"versions": []}
    versions = raw.get("versions") if isinstance(raw, dict) else None
    if not isinstance(versions, list):
        return {"versions": []}
    clean = {int(v) for v in versions if isinstance(v, int)}
    return {"versions": sorted(clean)}


def applied() -> set[int]:
    return set(_load()["versions"])


def pending() -> list[dict]:
    done = applied()
    return [item for item in MIGRATIONS if item["version"] not in done]


def mark(version: int) -> None:
    data = _load()
    if version not in data["versions"]:
        data["versions"] = sorted(data["versions"] + [version])
    data["updated_at"] = round(time.time(), 3)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def _load_module(item: dict):
    path = ROOT / "migrations" / item["file"]
    spec = importlib.util.spec_from_file_location(f"migration_{item['version']}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"migration introuvable: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_pending(start_version: int = 0) -> list[int]:
    """Applique les migrations en attente (>= ``start_version``) et les marque."""
    done = []
    for item in pending():
        if item["version"] < start_version:
            continue
        module = _load_module(item)
        getattr(module, item["func"])()
        mark(item["version"])
        done.append(item["version"])
    return done
