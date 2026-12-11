"""Oxylabs — recherche web (POST webapi.oxylabs.io/v1/search)."""

import logging

import requests

from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.oxylabs")
URL = "https://webapi.oxylabs.io/v1/search"


def oxylabs_search(query: str, max_results: int = 5,
                   time_range: str | None = None) -> list[dict[str, str]]:
    """time_range est ignore : Oxylabs rejette tout champ inconnu (400)."""
    key = get_secret("OXYLABS_API_KEY")
    if not key:
        raise RuntimeError("OXYLABS_API_KEY non definie.")
    body = {"query": query, "max_results": max(1, min(max_results, 20))}
    r = requests.post(URL, json=body,
                      headers={"Authorization": f"Bearer {key}"}, timeout=12)
    r.raise_for_status()
    return [{"title": i.get("title", ""), "url": i.get("url", ""),
             "snippet": " ".join(i.get("outline") or [])[:300]}
            for i in (r.json().get("results") or [])[:max_results]]
