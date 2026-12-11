"""Parallel AI — recherche web (POST api.parallel.ai/v1beta/search)."""

import logging

import requests

from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.parallel")
URL = "https://api.parallel.ai/v1beta/search"


def _status(exc: Exception) -> int | None:
    resp = getattr(exc, "response", None)
    return getattr(resp, "status_code", None)


def parallel_search(query: str, max_results: int = 5,
                    time_range: str | None = None) -> list[dict[str, str]]:
    key = get_secret("PARALLEL_API_KEY")
    if not key:
        raise RuntimeError("PARALLEL_API_KEY non definie.")
    body = {"objective": query, "search_queries": [query]}
    try:
        r = requests.post(URL, json=body, headers={"x-api-key": key}, timeout=12)
        r.raise_for_status()
    except requests.HTTPError as exc:
        if _status(exc) == 429:
            logger.warning("parallel quota epuise")
        raise
    out = []
    for item in (r.json().get("results") or [])[:max_results]:
        excerpt = " ".join(item.get("excerpts") or [])[:300]
        out.append({"title": item.get("title", ""), "url": item.get("url", ""),
                    "snippet": excerpt})
    return out
