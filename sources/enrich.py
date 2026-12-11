"""
Enrichissement de `/search` par le corpus local.

Deux modes, decides par `core.search_enrich` :
- `corpus_rows` : 2-3 fiches quand la couverture est bonne (gratuit, rapide) ;
- `deep_rows`   : consolidation corpus + web multi-sources (requetes complexes).

Les fiches sont au format de `sources.merge.rrf_merge` (cle = URL canonique),
donc elles se dedupliquent naturellement avec les resultats web. `type` permet
au consommateur de distinguer corpus et web.
"""

from __future__ import annotations

import logging

from core import chunk_links
from sources import corpus

logger = logging.getLogger("websearch-agent.enrich")

# Meme seuil que /rag : une seule verite (sources.corpus.QUALITY_MIN_BM25).
MIN_BM25 = corpus.QUALITY_MIN_BM25
MAX_CORPUS_ROWS = 3
DEEP_CORPUS_ROWS = 5
# Escalade « deep » : niveau >= 2 (comparaison, comment faire) et score >= 50.
COMPLEX_MIN_LEVEL = 2
COMPLEX_MIN_SCORE = 50


def _is_http(url: str) -> bool:
    low = str(url or "").strip().lower()
    return low.startswith("http://") or low.startswith("https://")


def corpus_rows(
    query: str,
    limit: int = MAX_CORPUS_ROWS,
    min_bm25: float = MIN_BM25,
) -> list[dict]:
    """Fiches corpus pretes pour rrf_merge (vide si couverture insuffisante)."""
    try:
        result = corpus.search(query, limit)
    except Exception as exc:  # fail-open : jamais bloquer /search
        logger.warning("enrichissement corpus indisponible: %s", exc)
        return []
    if not isinstance(result, dict) or not result.get("covered"):
        return []
    try:
        if float(result.get("bm25Top") or 0.0) < float(min_bm25):
            return []
    except (TypeError, ValueError):  # silent-ok: score non numerique
        return []
    hits = [h for h in (result.get("hits") or []) if isinstance(h, dict)]
    if not hits:
        return []

    paths = [str(h.get("path")) for h in hits if h.get("path")]
    try:
        sources = corpus.sources_for_paths(paths)
    except Exception as exc:  # fail-open
        logger.debug("sources_for_paths indisponible: %s", exc)
        sources = {}

    rows: list[dict] = []
    for hit in hits[: max(1, int(limit))]:
        path = str(hit.get("path") or "")
        url = sources.get(path, "") if path else ""
        if not _is_http(url):
            # Fail-closed (2026-12-06) : pas de lien signe vers le brut.
            if not path:
                continue
            url = ""
        rows.append({
            "url": url,
            "title": str(hit.get("title") or path),
            "snippet": str(hit.get("snippet") or "")[:300],
            "content": "",
            "type": "corpus",
            "corpus": str(hit.get("corpus") or ""),
            "path": path,
            "source": "corpus",
        })
    return rows


def is_complex(query: str) -> bool:
    """Vrai si le routeur classe la requete comme complexe (multi-hop)."""
    try:
        from sources.router import route_query

        route = route_query(query, pick_tool=False)
    except Exception as exc:  # fail-open : pas d'escalade si le routeur casse
        logger.debug("routeur indisponible pour is_complex: %s", exc)
        return False
    try:
        return (
            int(route.get("level") or 0) >= COMPLEX_MIN_LEVEL
            and int(route.get("complexity_score") or 0) >= COMPLEX_MIN_SCORE
        )
    except (TypeError, ValueError):  # silent-ok: champs de routage absents
        return False


def deep_rows(query: str, max_results: int = 8, corpus_limit: int = DEEP_CORPUS_ROWS) -> list[dict]:
    """Consolidation corpus + web multi-sources (sans LLM)."""
    from sources.merge import rrf_merge
    from sources.pipeline import retrieve_web

    web_rows: list[dict] = []
    try:
        web = retrieve_web(
            query, max_results, None, None, None, max_results, "search/deep", multi=True
        )
        for row in web.get("results") or []:
            if isinstance(row, dict):
                web_rows.append(dict(row, type=row.get("type") or "web"))
    except Exception as exc:  # fail-open
        logger.warning("consolidation web indisponible: %s", exc)

    rows = corpus_rows(query, limit=corpus_limit)
    if not rows and not web_rows:
        return []
    merged = rrf_merge(
        {"corpus": rows, "web": web_rows},
        weights={"corpus": 0.9},
        limit=max(max_results, 10),
    )
    for row in merged:
        row.setdefault("type", "web")
    return merged
