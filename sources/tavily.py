"""
Source Tavily — recherche web via l'API Tavily.
Retourne [{"title", "url", "snippet"}].

Auth via pool TAVILY_API_KEY (+ _2) avec rotation (401/402/403 = cle morte, 429 = pause).
"""

import logging
import re
from core.secrets import get_secret_pool
from typing import Any

from sources import _keys

logger = logging.getLogger("websearch-agent.tavily")

_clients: dict[str, Any] = {}


def _get_client(api_key: str):
    if api_key not in _clients:
        from tavily import TavilyClient
        _clients[api_key] = TavilyClient(api_key=api_key)
    return _clients[api_key]


def _status_of(exc: Exception) -> int | None:
    for obj in (exc, getattr(exc, "response", None)):
        status = getattr(obj, "status_code", None)
        if isinstance(status, int):
            return status
    m = re.search(r"\b(401|402|403|429)\b", str(exc))
    return int(m.group(1)) if m else None


def tavily_search(
    query: str,
    max_results: int = 5,
    time_range: str | None = None,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
) -> list[dict[str, str]]:
    """Recherche web via Tavily et retourne des resultats structures."""
    keys = _keys.alive("tavily", get_secret_pool("TAVILY_API_KEY"))
    if not keys:
        raise RuntimeError("TAVILY_API_KEY non definie.")
    last: Exception | None = None
    for api_key in keys:
        try:
            return _tavily_search_one(
                _get_client(api_key), query, max_results,
                time_range, include_domains, exclude_domains,
            )
        except Exception as exc:
            status = _status_of(exc)
            if status in (401, 402, 403):
                _keys.mark_dead("tavily", api_key)
                logger.warning("tavily: cle inactive (%s), suivante", status)
            elif status == 429:
                _keys.mark_cooldown("tavily", api_key)
                logger.warning("tavily: quota epuise, cle en pause")
            else:
                logger.warning("tavily: echec cle, suivante (%s)", exc)
            last = exc
    raise last or RuntimeError("tavily: aucune cle disponible")


def _tavily_search_one(
    client,
    query: str,
    max_results: int = 5,
    time_range: str | None = None,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
) -> list[dict[str, str]]:
    kwargs: dict[str, Any] = {
        "query": query,
        "max_results": max_results,
        "search_depth": "basic",
        "include_answer": True,
    }
    if time_range:
        kwargs["time_range"] = time_range
    if include_domains:
        kwargs["include_domains"] = include_domains
    if exclude_domains:
        kwargs["exclude_domains"] = exclude_domains

    response = client.search(**kwargs)

    results: list[dict[str, str]] = []

    for item in response.get("results", []):
        results.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "snippet": item.get("content", "")[:300],
        })

    # Si pas de resultats mais qu'il y a une reponse directe
    if not results and response.get("answer"):
        results.append({
            "title": "Tavily Answer",
            "url": "",
            "snippet": response["answer"][:500],
        })

    return results[:max_results]


if __name__ == "__main__":
    import json
    import sys

    query = sys.argv[1] if len(sys.argv) > 1 else "latest AI news"
    results = tavily_search(query)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"\n-> {len(results)} resultat(s)")
