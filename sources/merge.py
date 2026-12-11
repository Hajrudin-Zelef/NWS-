"""
Fusion des resultats multi-sources.

- `canonical_url` normalise l'URL (schema/hote, parametres de tracking, slash final)
  pour dedupliquer entre fournisseurs.
- `rrf_merge` applique Reciprocal Rank Fusion : un document cite par plusieurs
  sources remonte, sans dependre d'echelles de score incomparables.
"""

from __future__ import annotations

import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

logger = logging.getLogger("websearch-agent.merge")

_TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source", "spm")
_TRACKING_EXACT = frozenset({"ref_src", "igshid", "yclid", "_hsenc", "_hsmi"})


def _is_tracking(key: str) -> bool:
    lowered = key.lower()
    return lowered in _TRACKING_EXACT or lowered.startswith(_TRACKING_PREFIXES)


def canonical_url(url: str) -> str:
    """URL canonique, stable entre sources (sans tracking ni fragment)."""
    if not isinstance(url, str) or not url.strip():
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        logger.debug("URL illisible ignoree: %r", url[:80])
        return ""
    scheme = (parts.scheme or "https").lower()
    host = (parts.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking(k)
    ]
    query.sort()
    return urlunsplit((scheme, host, path, urlencode(query), ""))


def rrf_merge(
    results_by_source: dict[str, list[dict]],
    k: int = 60,
    weights: dict[str, float] | None = None,
    per_domain_cap: int = 3,
    limit: int | None = None,
) -> list[dict]:
    """Fusionne des listes classees (une par source) en un classement RRF."""
    weights = weights or {}
    scores: dict[str, float] = {}
    payload: dict[str, dict] = {}
    origins: dict[str, set[str]] = {}
    domain_count: dict[str, int] = {}

    for source, rows in results_by_source.items():
        weight = float(weights.get(source, 1.0))
        rank_seen: set[str] = set()
        rank = 0
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            key = canonical_url(str(row.get("url", "")))
            if not key:
                # Lignes sans URL (corpus sans source publique, fail-closed) :
                # cle de fusion sur le chemin, jamais d'URL inventee.
                path = str(row.get("path", "")).strip()
                if not path:
                    continue
                key = "path:" + path
            if key in rank_seen:
                continue
            rank += 1
            rank_seen.add(key)
            scores[key] = scores.get(key, 0.0) + weight / (k + rank)
            if key not in payload:
                payload[key] = dict(row)
                payload[key]["url"] = row.get("url", "")
            origins.setdefault(key, set()).add(source)

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    merged: list[dict] = []
    for key, score in ordered:
        domain = key.split("/")[2] if "//" in key else key
        if domain_count.get(domain, 0) >= per_domain_cap:
            continue
        domain_count[domain] = domain_count.get(domain, 0) + 1
        item = dict(payload[key])
        item["url"] = payload[key].get("url") or ("" if key.startswith("path:") else key)
        item["sources"] = sorted(origins.get(key, set()))
        item["score"] = round(score, 6)
        merged.append(item)
        if limit is not None and len(merged) >= limit:
            break
    return merged
