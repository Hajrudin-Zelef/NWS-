"""You.com — recherche web (POST ydc-index.io/v1/search). Pool de cles."""

import logging

import requests

from core.secrets import get_secret_pool
from sources import _keys

logger = logging.getLogger("websearch-agent.youcom")
URL = "https://ydc-index.io/v1/search"
_FRESH = {"day": "day", "week": "week", "month": "month", "year": "year"}


def youcom_search(query: str, max_results: int = 5, time_range: str | None = None,
                  include_domains=None, exclude_domains=None) -> list[dict[str, str]]:
    keys = _keys.alive("youcom", get_secret_pool("YOUCOM_API_KEY"))
    if not keys:
        raise RuntimeError("YOUCOM_API_KEY non definie.")
    body = {"query": query, "count": min(max_results, 10)}
    if time_range in _FRESH:
        body["freshness"] = _FRESH[time_range]
    if include_domains:
        body["include_domains"] = include_domains
    if exclude_domains:
        body["exclude_domains"] = exclude_domains
    last: Exception | None = None
    for key in keys:
        try:
            r = requests.post(URL, json=body, timeout=12,
                              headers={"X-API-Key": key})
        except requests.RequestException as exc:
            logger.debug("youcom requete KO, cle suivante: %s", exc)
            last = exc
            continue
        if r.status_code in (401, 402, 403):
            _keys.mark_dead("youcom", key)
            last = RuntimeError(f"youcom {r.status_code}")
            continue
        if r.status_code == 429:
            _keys.mark_cooldown("youcom", key)
            last = RuntimeError("youcom quota")
            continue
        r.raise_for_status()
        rows = ((r.json().get("results") or {}).get("web") or [])[:max_results]
        return [{"title": i.get("title", ""), "url": i.get("url", ""),
                 "snippet": (i.get("description") or "")[:300]} for i in rows]
    raise last or RuntimeError("youcom: aucune cle disponible")
