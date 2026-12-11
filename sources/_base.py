"""
Contrat commun des adaptateurs de sources : classification d'erreur et
validation des resultats, pour eviter qu'une reponse malformee remonte
jusqu'a la synthese.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

logger = logging.getLogger("websearch-agent.sources.base")

_ALLOWED_SCHEMES = ("http", "https")


def classify_error(exc: BaseException) -> str:
    """Taxonomie stable : auth, quota, network, parse, unknown."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "quota"
    if status is not None and 500 <= status < 600:
        return "network"
    name = type(exc).__name__.lower()
    if isinstance(exc, (TimeoutError, ConnectionError)) or "timeout" in name or "connection" in name:
        return "network"
    if isinstance(exc, (ValueError, KeyError)) or "json" in name or "parse" in name:
        return "parse"
    return "unknown"


def _is_valid_row(row: object) -> bool:
    if not isinstance(row, dict):
        return False
    url = row.get("url")
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        logger.debug("URL non analysable ecartee: %r", url[:80])
        return False
    return parts.scheme in _ALLOWED_SCHEMES and bool(parts.netloc)


def validate_results(rows: object) -> list[dict]:
    """Garde les lignes exploitables, deduplique par URL, preserve l'ordre."""
    if not isinstance(rows, (list, tuple)):
        logger.warning("reponse source non liste (%s), ignoree", type(rows).__name__)
        return []
    seen: set[str] = set()
    clean: list[dict] = []
    dropped = 0
    for row in rows:
        if not _is_valid_row(row):
            dropped += 1
            continue
        key = str(row["url"]).strip().rstrip("/")
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        clean.append(row)
    if dropped:
        logger.debug("validate_results: %d ligne(s) ecartee(s)", dropped)
    return clean
