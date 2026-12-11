"""Version de l'application : fichier `VERSION` + commit de build optionnel."""

from __future__ import annotations

import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = _ROOT / "VERSION"


def version() -> str:
    """Version lisible (ex. 1.0.0), lue dans le fichier VERSION."""
    try:
        value = VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:  # silent-ok: version absente -> 0.0.0
        return "0.0.0"
    return value or "0.0.0"


def commit() -> str:
    """Commit de build (12 caractères), vide hors image Docker."""
    return os.getenv("GIT_COMMIT", "").strip()[:12]
