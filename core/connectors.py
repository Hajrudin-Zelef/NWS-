"""Connecteurs sortants (NWS -> service externe).

Chaque connecteur est déclaratif : une URL, une méthode, des en-têtes. Aucun
code tiers n'est exécuté. Les appels passent par le garde-fou SSRF et un
timeout court.

Implémentés : Notion, GitHub, GitLab, Slack (test), webhooks n8n/Zapier/Make
(configuration), MCP distant (configuration).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import sqlite3
import time
from pathlib import Path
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
    data: dict | None = None,
) -> tuple[int, str]:
    validation = await asyncio.to_thread(validate_url_for_fetch, url)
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
            data=data,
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




_GOOGLE_TOKEN_CACHE: dict[str, tuple[str, float]] = {}
_READ_QUERY = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)


def _secret(plugin_id: str, field: str) -> str:
    """Lit un secret de configuration (jamais journalise)."""
    try:
        from core.plugin_catalog import secret_key
        from core.secrets import get_secret

        return get_secret(secret_key(plugin_id, field)) or ""
    except Exception as exc:  # silent-ok: coffre indisponible -> valeur vide
        logger.debug("secret connecteur indisponible (%s/%s): %s", plugin_id, field, exc)
        return ""


async def _google_access_token(plugin_id: str, api_key: str, config: dict) -> str:
    """Retourne un access token Google.

    Priorite au refresh token si configure ; sinon le jeton fourni est utilise.
    """
    refresh = _secret(plugin_id, "refresh_token").strip()
    if not refresh:
        return (api_key or "").strip()

    client_id = str(config.get("client_id") or "").strip()
    client_secret = _secret(plugin_id, "client_secret").strip()
    if not client_id or not client_secret:
        raise ConnectorError("client_id, client_secret et refresh_token requis.")

    cache_key = hashlib.sha256(f"{plugin_id}:{refresh}".encode()).hexdigest()[:16]
    cached = _GOOGLE_TOKEN_CACHE.get(cache_key)
    if cached and cached[1] > time.time():
        return cached[0]

    status, body = await _request(
        "https://oauth2.googleapis.com/token",
        method="POST",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    payload = _json(body)
    token = str(payload.get("access_token") or "")
    if status >= 400 or not token:
        raise ConnectorError(f"Rafraichissement OAuth Google echoue (HTTP {status}).")
    expires_in = int(payload.get("expires_in") or 3600)
    _GOOGLE_TOKEN_CACHE[cache_key] = (token, time.time() + max(60, expires_in - 120))
    return token


def _safe_read_query(query: str) -> str:
    value = (query or "").strip().rstrip(";").strip()
    if not value or not _READ_QUERY.match(value) or ";" in value:
        raise ConnectorError("Requete en lecture seule requise (SELECT ou WITH).")
    return value


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return value[:64].hex() + ("..." if len(value) > 64 else "")
    return str(value)[:500]


def _table(plugin_id: str, query: str, columns: list[str], rows: list) -> dict:
    results = []
    for row in rows:
        if isinstance(row, dict):
            results.append({str(k): _cell(v) for k, v in row.items()})
        else:
            results.append({columns[i]: _cell(v) for i, v in enumerate(row) if i < len(columns)})
    return {"connector": plugin_id, "query": query, "columns": columns, "results": results}


def _query_postgres(dsn: str, query: str, limit: int) -> dict:
    import psycopg

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = 5000")
            cur.execute(query)
            columns = [column.name for column in cur.description] if cur.description else []
            rows = cur.fetchmany(limit)
    return _table("postgresql", query, columns, rows)


def _query_mysql(dsn: str, query: str, limit: int) -> dict:
    import pymysql

    parsed = urlparse(dsn)
    conn = pymysql.connect(
        host=parsed.hostname or "localhost",
        port=parsed.port or 3306,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        database=(parsed.path or "").lstrip("/"),
        connect_timeout=5,
        read_timeout=6,
        write_timeout=6,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            conn.begin()
            cur.execute(query)
            columns = [column[0] for column in cur.description] if cur.description else []
            rows = cur.fetchmany(limit)
        conn.rollback()
    finally:
        conn.close()
    return _table("mysql", query, columns, rows)


def _query_sqlite(path: str, query: str, limit: int) -> dict:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        conn.execute("PRAGMA query_only=ON")
        cur = conn.execute(query)
        columns = [column[0] for column in cur.description] if cur.description else []
        rows = cur.fetchmany(limit)
    finally:
        conn.close()
    return _table("sqlite", query, columns, rows)


def _redis_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _redis_value(client, key: str) -> Any:
    kind = _redis_text(client.type(key))
    if kind == "string":
        return _redis_text(client.get(key) or "")[:1000]
    if kind == "hash":
        return {_redis_text(k): _redis_text(v) for k, v in list(client.hgetall(key).items())[:20]}
    if kind == "list":
        return [_redis_text(v) for v in client.lrange(key, 0, 19)]
    if kind == "set":
        return [_redis_text(v) for v in list(client.smembers(key))[:20]]
    if kind == "zset":
        return [{"value": _redis_text(v), "score": s} for v, s in client.zrange(key, 0, 19, withscores=True)]
    return None


def _query_redis(url: str, query: str, limit: int) -> dict:
    import redis

    client = redis.from_url(url, socket_timeout=5, socket_connect_timeout=5)
    results = []
    try:
        for raw_key in client.scan_iter(match=f"*{query}*", count=200):
            if len(results) >= limit:
                break
            key = _redis_text(raw_key)
            results.append({"key": key, "type": _redis_text(client.type(raw_key)), "value": _redis_value(client, raw_key)})
    finally:
        client.close()
    return {"connector": "redis", "query": query, "results": results}


def _s3_search(endpoint: str, access: str, secret: str, config: dict, query: str, limit: int) -> dict:
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access,
        aws_secret_access_key=secret,
        region_name="us-east-1",
    )
    bucket = str(config.get("bucket") or "").strip()
    prefix = query
    if "/" in query:
        head, _, tail = query.partition("/")
        if not bucket:
            bucket, prefix = head, tail
        else:
            prefix = query
    if not bucket:
        raise ConnectorError("Bucket S3 requis (configuration ou 'bucket/prefixe').")

    payload = client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=limit)
    results = [
        {
            "key": item.get("Key"),
            "size": item.get("Size"),
            "last_modified": str(item.get("LastModified") or ""),
            "bucket": bucket,
        }
        for item in payload.get("Contents", [])[:limit]
    ]

    # Lecture d'apercu si la requete designe une cle exacte.
    exact = next((item for item in results if item.get("key") == prefix), None)
    if exact:
        try:
            head = client.head_object(Bucket=bucket, Key=prefix)
            if int(head.get("ContentLength") or 0) <= 1_048_576:
                obj = client.get_object(Bucket=bucket, Key=prefix, Range="bytes=0-4095")
                exact["preview"] = obj["Body"].read(4096).decode("utf-8", "replace")
        except Exception:  # silent-ok: lecture refusee ou objet absent
            pass
    return {"connector": "s3", "query": query, "bucket": bucket, "results": results}


async def _qdrant_search(base: str, config: dict, api_key: str, query: str, limit: int) -> dict:
    collection = str(config.get("collection") or "").strip()
    if not collection:
        raise ConnectorError("Collection Qdrant requise.")
    headers = {"api-key": api_key} if api_key else {}
    path = f"{base}/collections/{quote(collection)}/points"

    vector = None
    embedding_url = str(config.get("embedding_url") or "").strip().rstrip("/")
    if embedding_url:
        model = str(config.get("embedding_model") or "text-embedding-3-small").strip()
        key = _secret("qdrant", "embedding_key") or api_key
        embed_headers = {"Authorization": f"Bearer {key}"} if key else {}
        status, body = await _request(
            f"{embedding_url}/embeddings",
            method="POST",
            headers=embed_headers,
            json_body={"model": model, "input": query},
        )
        payload = _json(body)
        if status < 400:
            data = payload.get("data") or []
            if data and isinstance(data[0], dict):
                vector = data[0].get("embedding")

    if vector:
        status, body = await _request(
            f"{path}/search",
            method="POST",
            headers=headers,
            json_body={"vector": vector, "limit": limit, "with_payload": True},
        )
    else:
        text_field = str(config.get("text_field") or "text").strip()
        status, body = await _request(
            f"{path}/scroll",
            method="POST",
            headers=headers,
            json_body={
                "limit": max(limit * 5, 20),
                "with_payload": True,
                "filter": {"must": [{"key": text_field, "match": {"text": query}}]},
            },
        )
        if status >= 400:
            # Index plein-texte absent : scroll sans filtre puis filtrage local.
            status, body = await _request(
                f"{path}/scroll",
                method="POST",
                headers=headers,
                json_body={"limit": max(limit * 10, 50), "with_payload": True},
            )

    payload = _json(body)
    if status >= 400:
        raise ConnectorError(f"Qdrant HTTP {status}.")
    points = payload.get("result") if isinstance(payload, dict) else None
    if isinstance(points, dict):
        points = points.get("points") or []
    points = points or []
    needle = query.lower()
    results = []
    for point in points:
        if not isinstance(point, dict):
            continue
        text = json.dumps(point.get("payload") or {}, ensure_ascii=False, default=str)
        if not vector and needle not in text.lower():
            continue
        results.append({
            "id": point.get("id"),
            "score": point.get("score"),
            "payload": point.get("payload"),
        })
        if len(results) >= limit:
            break
    return {"connector": "qdrant", "query": query, "collection": collection, "results": results}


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
        validation = await asyncio.to_thread(validate_url_for_fetch, url)
        if not validation["safe"]:
            return {"ok": False, "message": "URL refusée (SSRF)."}
        return {"ok": True, "message": "URL de webhook valide (non déclenchée)."}

    if plugin_id == "mcp-remote":
        url = str(config.get("base_url", "")).strip()
        if not url:
            return _missing("Endpoint MCP")
        validation = await asyncio.to_thread(validate_url_for_fetch, url)
        if not validation["safe"]:
            return {"ok": False, "message": "Endpoint refusé (SSRF)."}
        return {"ok": True, "message": "Endpoint MCP valide (négociation à la connexion)."}

    if plugin_id == "google-drive":
        try:
            token = await _google_access_token(plugin_id, api_key, config)
        except ConnectorError as exc:  # silent-ok: erreur OAuth renvoyee a l admin
            return {"ok": False, "message": str(exc)}
        if not token:
            return _missing("Jeton OAuth Google Drive ou refresh token")
        status, body = await _request(
            "https://www.googleapis.com/drive/v3/about?fields=user",
            headers={"Authorization": f"Bearer {token}"},
        )
        return _ok(status, body)

    if plugin_id == "gmail":
        try:
            token = await _google_access_token(plugin_id, api_key, config)
        except ConnectorError as exc:  # silent-ok: erreur OAuth renvoyee a l admin
            return {"ok": False, "message": str(exc)}
        if not token:
            return _missing("Jeton OAuth Gmail ou refresh token")
        status, body = await _request(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token}"},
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
        token = await _google_access_token(plugin_id, api_key, config)
        if not token:
            raise ConnectorError("Jeton OAuth Google Drive requis")
        q = "name contains '" + query.replace("'", "\\'") + "'"
        status, body = await _request(
            f"https://www.googleapis.com/drive/v3/files?q={quote(q)}&pageSize={limit}"
            "&fields=files(id,name,mimeType,webViewLink)",
            headers={"Authorization": f"Bearer {token}"},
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
        token = await _google_access_token(plugin_id, api_key, config)
        if not token:
            raise ConnectorError("Jeton OAuth Gmail requis")
        status, body = await _request(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages"
            f"?q={quote(query)}&maxResults={limit}",
            headers={"Authorization": f"Bearer {token}"},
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

    if plugin_id in ("postgresql", "mysql", "sqlite"):
        safe_query = _safe_read_query(query)
        if plugin_id == "postgresql":
            if not api_key:
                raise ConnectorError("DSN PostgreSQL requis")
            runner, target = _query_postgres, api_key
        elif plugin_id == "mysql":
            if not api_key:
                raise ConnectorError("DSN MySQL requis")
            runner, target = _query_mysql, api_key
        else:
            target = str(config.get("base_url", "")).strip()
            if not target:
                raise ConnectorError("Chemin SQLite requis")
            runner = _query_sqlite
        return await asyncio.wait_for(
            asyncio.to_thread(runner, target, safe_query, limit), timeout=TIMEOUT
        )

    if plugin_id == "redis":
        if not api_key:
            raise ConnectorError("URL Redis requise")
        return await asyncio.wait_for(
            asyncio.to_thread(_query_redis, api_key, query, limit), timeout=TIMEOUT
        )

    if plugin_id in ("s3", "minio"):
        endpoint = str(config.get("base_url", "")).strip()
        access = str(config.get("access_key", "")).strip()
        if not endpoint or not access or not api_key:
            raise ConnectorError("Endpoint, Access key et Secret key requis")
        return await asyncio.wait_for(
            asyncio.to_thread(_s3_search, endpoint, access, api_key, config, query, limit),
            timeout=TIMEOUT,
        )

    if plugin_id == "qdrant":
        base = str(config.get("base_url", "")).strip().rstrip("/")
        if not base:
            raise ConnectorError("URL Qdrant requise")
        return await _qdrant_search(base, config, api_key, query, limit)

    raise ConnectorError(f"Recherche non disponible pour le connecteur '{plugin_id}'")
