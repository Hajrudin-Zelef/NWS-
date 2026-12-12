"""Connecteurs sortants (NWS -> service externe).

Chaque connecteur est déclaratif : une URL, une méthode, des en-têtes. Aucun
code tiers n'est exécuté. Les appels passent par le garde-fou SSRF et un
timeout court.

Implémentés : Notion, GitHub, GitLab, Slack (test), webhooks n8n/Zapier/Make
(configuration), MCP distant (configuration).
"""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import quote, urlparse

import aiohttp

from core.ssrf import PinnedResolver, validate_url_for_fetch

logger = logging.getLogger("websearch-agent.connectors")

TIMEOUT = 8.0


class ConnectorError(Exception):
    pass


async def _request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    json_body: dict | None = None,
) -> tuple[int, str]:
    validation = validate_url_for_fetch(url)
    if not validation["safe"]:
        raise ConnectorError(f"URL bloquée (SSRF): {validation.get('reason', 'non sûre')}")
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    resolver = PinnedResolver({hostname: validation["resolved_ips"]})
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    connector = aiohttp.TCPConnector(limit=1, resolver=resolver, enable_cleanup_closed=True)
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        async with session.request(
            method,
            url,
            headers=headers or {},
            json=json_body,
            allow_redirects=False,
            ssl=(parsed.scheme == "https"),
        ) as response:
            text = await response.text()
            return response.status, text


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # silent-ok: corps non JSON, on renvoie le texte brut tronque
        return {"raw": text[:500]}


def _missing(label: str) -> dict:
    return {"ok": False, "message": f"{label} requis."}


def _ok(status: int, body: str) -> dict:
    ok = 200 <= status < 400
    return {
        "ok": ok,
        "message": f"HTTP {status}",
        "details": _json(body) if body else {},
    }


async def test_connector(plugin_id: str, config: dict, api_key: str) -> dict:
    """Teste la configuration d'un connecteur (réseau réel, timeout court)."""
    if plugin_id == "notion":
        if not api_key:
            return _missing("Clé API Notion")
        status, body = await _request(
            "https://api.notion.com/v1/users/me",
            headers={"Authorization": f"Bearer {api_key}", "Notion-Version": "2022-06-28"},
        )
        return _ok(status, body)

    if plugin_id == "github":
        if not api_key:
            return _missing("Token GitHub")
        status, body = await _request(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/vnd.github+json"},
        )
        return _ok(status, body)

    if plugin_id == "gitlab":
        if not api_key:
            return _missing("Token GitLab")
        status, body = await _request(
            "https://gitlab.com/api/v4/user",
            headers={"PRIVATE-TOKEN": api_key},
        )
        return _ok(status, body)

    if plugin_id == "slack":
        if not api_key:
            return _missing("Token Slack")
        status, body = await _request(
            "https://slack.com/api/auth.test",
            method="POST",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        payload = _json(body)
        ok = status < 400 and bool(payload.get("ok"))
        return {"ok": ok, "message": payload.get("error") or f"HTTP {status}", "details": payload}

    if plugin_id in ("n8n", "zapier", "make"):
        url = str(config.get("base_url", "")).strip()
        if not url:
            return _missing("URL de webhook")
        validation = validate_url_for_fetch(url)
        if not validation["safe"]:
            return {"ok": False, "message": "URL refusée (SSRF)."}
        return {"ok": True, "message": "URL de webhook valide (non déclenchée)."}

    if plugin_id == "mcp-remote":
        url = str(config.get("base_url", "")).strip()
        if not url:
            return _missing("Endpoint MCP")
        validation = validate_url_for_fetch(url)
        if not validation["safe"]:
            return {"ok": False, "message": "Endpoint refusé (SSRF)."}
        return {"ok": True, "message": "Endpoint MCP valide (négociation à la connexion)."}

    return {"ok": False, "message": "Connecteur non supporté."}


async def search_connector(
    plugin_id: str, query: str, config: dict, api_key: str, limit: int = 5
) -> dict:
    """Recherche via un connecteur installé. Retourne des résultats normalisés."""
    query = (query or "").strip()
    if not query:
        raise ConnectorError("query requise")
    limit = max(1, min(int(limit or 5), 10))

    if plugin_id == "notion":
        if not api_key:
            raise ConnectorError("Clé API Notion requise")
        status, body = await _request(
            "https://api.notion.com/v1/search",
            method="POST",
            headers={"Authorization": f"Bearer {api_key}", "Notion-Version": "2022-06-28"},
            json_body={"query": query, "page_size": limit},
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"Notion HTTP {status}: {payload}")
        results = []
        for item in payload.get("results", [])[:limit]:
            title = ""
            for prop in (item.get("properties") or {}).values():
                if prop.get("type") == "title":
                    title = "".join(part.get("plain_text", "") for part in prop.get("title", []))
                    break
            results.append({
                "id": item.get("id"),
                "title": title or item.get("object", "Notion"),
                "url": item.get("url"),
                "type": item.get("object"),
            })
        return {"connector": plugin_id, "query": query, "results": results}

    if plugin_id == "github":
        if not api_key:
            raise ConnectorError("Token GitHub requis")
        status, body = await _request(
            f"https://api.github.com/search/repositories?q={quote(query)}&per_page={limit}",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/vnd.github+json"},
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"GitHub HTTP {status}: {payload}")
        results = [
            {
                "id": item.get("id"),
                "title": item.get("full_name"),
                "url": item.get("html_url"),
                "description": item.get("description"),
                "stars": item.get("stargazers_count"),
            }
            for item in payload.get("items", [])[:limit]
        ]
        return {"connector": plugin_id, "query": query, "results": results}

    if plugin_id == "gitlab":
        if not api_key:
            raise ConnectorError("Token GitLab requis")
        status, body = await _request(
            f"https://gitlab.com/api/v4/search?scope=projects&search={quote(query)}&per_page={limit}",
            headers={"PRIVATE-TOKEN": api_key},
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"GitLab HTTP {status}: {payload}")
        results = [
            {
                "id": item.get("id"),
                "title": item.get("path_with_namespace") or item.get("name"),
                "url": item.get("web_url"),
                "description": item.get("description"),
            }
            for item in (payload if isinstance(payload, list) else [])[:limit]
        ]
        return {"connector": plugin_id, "query": query, "results": results}

    raise ConnectorError(f"Recherche non disponible pour le connecteur '{plugin_id}'")
