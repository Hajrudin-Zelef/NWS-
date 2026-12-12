"""
Source Firecrawl — recherche web via l'API Firecrawl.
Retourne [{"title", "url", "snippet"}].

Auth via FIRECRAWL_API_KEY.
"""

import logging

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.firecrawl")

FIRECRAWL_API_URL = "https://api.firecrawl.dev/v1/search"

_TIME_RANGE = {
    "day": "qdr:d",
    "week": "qdr:w",
    "month": "qdr:m",
    "year": "qdr:y",
}


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
    reraise=True,
)
def firecrawl_search(
    query: str,
    max_results: int = 5,
    time_range: str | None = None,
) -> list[dict[str, str]]:
    """Recherche web via Firecrawl et retourne des resultats structures."""
    api_key = get_secret("FIRECRAWL_API_KEY")
    if not api_key:
        raise RuntimeError("FIRECRAWL_API_KEY non definie.")

    payload: dict[str, object] = {
        "query": query,
        "limit": max_results,
    }
    if time_range in _TIME_RANGE:
        payload["tbs"] = _TIME_RANGE[time_range]

    response = requests.post(
        FIRECRAWL_API_URL,
        json=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        timeout=20,
    )
    response.raise_for_status()
    data = response.json()

    items = data.get("data") or []
    if isinstance(items, dict):
        items = items.get("web") or []

    results: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        description = item.get("description") or item.get("markdown") or ""
        results.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "snippet": str(description)[:300],
        })

    return results[:max_results]


if __name__ == "__main__":
    import json
    import sys

    query = sys.argv[1] if len(sys.argv) > 1 else "latest AI news"
    print(json.dumps(firecrawl_search(query), ensure_ascii=False, indent=2))
