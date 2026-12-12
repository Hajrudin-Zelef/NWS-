"""Connecteurs sortants (NWS -> service externe).

Chaque connecteur est déclaratif : une URL, une méthode, des en-têtes. Aucun
code tiers n'est exécuté. Les appels passent par le garde-fou SSRF et un
timeout court.

Implémentés : Notion, GitHub, GitLab, Slack (test), webhooks n8n/Zapier/Make
(configuration), MCP distant (configuration).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from typing import Any
from urllib.parse import quote, unquote, urlparse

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


def _auth_header(api_key: str) -> dict[str, str]:
    key = (api_key or "").strip()
    if not key:
        return {}
    if key.lower().startswith(("apikey ", "bearer ")):
        return {"Authorization": key}
    return {"Authorization": f"ApiKey {key}"}


def _test_postgres(dsn: str) -> dict:
    import psycopg

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
    return {"ok": True, "message": "Connexion PostgreSQL OK."}


def _test_mysql(dsn: str) -> dict:
    import pymysql

    parsed = urlparse(dsn)
    conn = pymysql.connect(
        host=parsed.hostname or "localhost",
        port=parsed.port or 3306,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        database=(parsed.path or "").lstrip("/"),
        connect_timeout=5,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
    finally:
        conn.close()
    return {"ok": True, "message": "Connexion MySQL OK."}


def _test_sqlite(path: str) -> dict:
    conn = sqlite3.connect(path, timeout=5)
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
    return {"ok": True, "message": "Connexion SQLite OK."}


def _test_redis(url: str) -> dict:
    import redis

    client = redis.from_url(url, socket_timeout=5, socket_connect_timeout=5)
    try:
        client.ping()
    finally:
        client.close()
    return {"ok": True, "message": "Connexion Redis OK."}


def _test_s3(endpoint: str, access_key: str, secret_key: str) -> dict:
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="us-east-1",
    )
    client.list_buckets()
    return {"ok": True, "message": "Connexion S3/MinIO OK."}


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

    if plugin_id == "google-drive":
        if not api_key:
            return _missing("Jeton OAuth Google Drive")
        status, body = await _request(
            "https://www.googleapis.com/drive/v3/about?fields=user",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        return _ok(status, body)

    if plugin_id == "gmail":
        if not api_key:
            return _missing("Jeton OAuth Gmail")
        status, body = await _request(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        return _ok(status, body)

    if plugin_id == "postgresql":
        if not api_key:
            return _missing("DSN PostgreSQL")
        return await asyncio.to_thread(_test_postgres, api_key)

    if plugin_id == "mysql":
        if not api_key:
            return _missing("DSN MySQL")
        return await asyncio.to_thread(_test_mysql, api_key)

    if plugin_id == "sqlite":
        path = str(config.get("base_url", "")).strip()
        if not path:
            return _missing("Chemin du fichier SQLite")
        return await asyncio.to_thread(_test_sqlite, path)

    if plugin_id == "redis":
        if not api_key:
            return _missing("URL Redis")
        return await asyncio.to_thread(_test_redis, api_key)

    if plugin_id in ("s3", "minio"):
        endpoint = str(config.get("base_url", "")).strip()
        access = str(config.get("access_key", "")).strip()
        if not endpoint or not access or not api_key:
            return _missing("Endpoint, Access key et Secret key")
        return await asyncio.to_thread(_test_s3, endpoint, access, api_key)

    if plugin_id == "elasticsearch":
        base = str(config.get("base_url", "")).strip().rstrip("/")
        if not base:
            return _missing("URL Elasticsearch")
        status, body = await _request(
            base,
            headers=_auth_header(api_key),
        )
        return _ok(status, body)

    if plugin_id == "qdrant":
        base = str(config.get("base_url", "")).strip().rstrip("/")
        if not base:
            return _missing("URL Qdrant")
        status, body = await _request(
            f"{base}/collections",
            headers={"api-key": api_key} if api_key else {},
        )
        return _ok(status, body)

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

    if plugin_id == "google-drive":
        if not api_key:
            raise ConnectorError("Jeton OAuth Google Drive requis")
        q = "name contains '" + query.replace("'", "\\'") + "'"
        status, body = await _request(
            f"https://www.googleapis.com/drive/v3/files?q={quote(q)}&pageSize={limit}"
            "&fields=files(id,name,mimeType,webViewLink)",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"Google Drive HTTP {status}: {payload}")
        results = [
            {
                "id": item.get("id"),
                "title": item.get("name"),
                "url": item.get("webViewLink"),
                "type": item.get("mimeType"),
            }
            for item in payload.get("files", [])[:limit]
        ]
        return {"connector": plugin_id, "query": query, "results": results}

    if plugin_id == "gmail":
        if not api_key:
            raise ConnectorError("Jeton OAuth Gmail requis")
        status, body = await _request(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages"
            f"?q={quote(query)}&maxResults={limit}",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"Gmail HTTP {status}: {payload}")
        results = []
        for item in payload.get("messages", [])[:limit]:
            mid = item.get("id")
            if not mid:
                continue
            detail_status, detail_body = await _request(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}"
                "?format=metadata&metadataHeaders=Subject&metadataHeaders=From",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            detail = _json(detail_body) if detail_status < 400 else {}
            headers_list = (detail.get("payload") or {}).get("headers") or []
            meta = {h.get("name"): h.get("value") for h in headers_list}
            results.append({
                "id": mid,
                "subject": meta.get("Subject", ""),
                "from": meta.get("From", ""),
                "snippet": detail.get("snippet", ""),
            })
        return {"connector": plugin_id, "query": query, "results": results}

    if plugin_id == "elasticsearch":
        base = str(config.get("base_url", "")).strip().rstrip("/")
        if not base:
            raise ConnectorError("URL Elasticsearch requise")
        status, body = await _request(
            f"{base}/_search?q={quote(query)}&size={limit}",
            headers=_auth_header(api_key),
        )
        payload = _json(body)
        if status >= 400:
            raise ConnectorError(f"Elasticsearch HTTP {status}: {payload}")
        hits = (payload.get("hits") or {}).get("hits") or []
        results = [
            {
                "id": hit.get("_id"),
                "index": hit.get("_index"),
                "score": hit.get("_score"),
                "source": hit.get("_source"),
            }
            for hit in hits[:limit]
        ]
        return {"connector": plugin_id, "query": query, "results": results}

    raise ConnectorError(f"Recherche non disponible pour le connecteur '{plugin_id}'")
