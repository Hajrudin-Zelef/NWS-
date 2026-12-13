"""Serveur MCP (Model Context Protocol) entrant.

Les apps tierces se connectent avec leur clé API/JWT et appellent les outils
NWS via JSON-RPC 2.0. Aucun code tiers n'est exécuté.

Outils exposés : `search`, `corpus_search`, `deepsearch`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from core import features, plans
from routes.oauth import extract_and_verify_client, require_scope

logger = logging.getLogger("websearch-agent.mcp")
router = APIRouter(tags=["MCP"])

PROTOCOL_VERSION = "2025-03-26"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search",
        "description": "Recherche web via NWS (sources, fusion, nettoyage).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Requête de recherche"},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "corpus_search",
        "description": "Recherche dans le corpus documentaire NWS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Requête"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "connector_search",
        "description": "Recherche via un connecteur installé (Notion, GitHub, GitLab, Drive, Gmail, SQL, Redis, S3/MinIO, Elasticsearch, Qdrant).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "connector": {"type": "string", "description": "Identifiant du connecteur"},
                "query": {"type": "string", "description": "Requête"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["connector", "query"],
        },
    },
    {
        "name": "mcp_list_tools",
        "description": "Liste les outils d'un serveur MCP distant installé.",
        "inputSchema": {
            "type": "object",
            "properties": {"server": {"type": "string", "description": "Identifiant du serveur MCP"}},
            "required": ["server"],
        },
    },
    {
        "name": "mcp_call",
        "description": "Appelle un outil d'un serveur MCP distant installé.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "server": {"type": "string", "description": "Identifiant du serveur MCP"},
                "tool": {"type": "string", "description": "Nom de l'outil distant"},
                "arguments": {"type": "object", "description": "Arguments de l'outil"},
            },
            "required": ["server", "tool"],
        },
    },
    {
        "name": "deepsearch",
        "description": "Recherche consolidée (corpus + web) avec synthèse citée.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Question"},
                "max_sources": {"type": "integer", "minimum": 3, "maximum": 15},
            },
            "required": ["question"],
        },
    },
]


def _error(rid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _text_result(payload: Any) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, default=str)}],
        "isError": False,
    }


def _client_list(client: dict, key: str) -> list[str]:
    raw = client.get(key)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError):  # silent-ok: liste invalide -> vide
            raw = []
    return [str(item) for item in raw] if isinstance(raw, list) else []


def _has_scope(client: dict, scope: str) -> bool:
    return scope in (client.get("scopes") or [])


def _plugin_allowed(client: dict, plugin_id: str) -> bool:
    allowed = _client_list(client, "allowed_plugins")
    return "*" in allowed or plugin_id in allowed


def _tool_allowed(client: dict, server: str, tool: str) -> bool:
    allowed = _client_list(client, "allowed_tools")
    if not allowed:
        return True  # liste vide = tous les outils des serveurs autorises
    for entry in allowed:
        if entry in ("*", f"{server}:*", f"{server}:{tool}", f"{server}.{tool}"):
            return True
    return False


def _available_tools(client: dict) -> list[dict[str, Any]]:
    """Liste d'outils visible par une app (allowlist + scopes + plan)."""
    from core.plugin_catalog import CATALOG_BY_ID
    from core.settings import _get_setting

    installed = _get_setting("plugins", "installed", {}) or {}
    if not isinstance(installed, dict):
        installed = {}

    def usable(plugin_id: str) -> bool:
        state = installed.get(plugin_id) or {}
        return bool(state.get("enabled")) and _plugin_allowed(client, plugin_id)

    connector_ok = _has_scope(client, "connector:read") and any(
        usable(pid) and CATALOG_BY_ID.get(pid, {}).get("type") == "connector"
        for pid in installed
    )
    mcp_ok = _has_scope(client, "mcp:tools") and any(
        usable(pid) and CATALOG_BY_ID.get(pid, {}).get("type") == "mcp"
        for pid in installed
    )
    try:
        from routes.premium_license import FEATURE_DEEPSEARCH, premium_enabled

        deepsearch_ok = (
            premium_enabled(FEATURE_DEEPSEARCH)
            and plans.for_client(client).deepsearch
            and features.deepsearch()
        )
    except Exception:  # silent-ok: licence illisible = fonctionnalite masquee
        deepsearch_ok = False

    tools: list[dict[str, Any]] = []
    for tool in TOOLS:
        name = tool["name"]
        if name == "connector_search" and not connector_ok:
            continue
        if name in ("mcp_list_tools", "mcp_call") and not mcp_ok:
            continue
        if name == "deepsearch" and not deepsearch_ok:
            continue
        tools.append(tool)
    return tools


async def _call_tool(name: str, arguments: dict, client: dict) -> Any:
    if name == "search":
        from sources.pipeline import retrieve_web

        query = str(arguments.get("query", "")).strip()
        if not query:
            raise ValueError("query requis")
        max_results = max(1, min(int(arguments.get("max_results", 5)), 10))
        return retrieve_web(query, max_results=max_results, origin="mcp", multi=False)

    if name == "corpus_search":
        from sources import corpus

        query = str(arguments.get("query", "")).strip()
        if not query:
            raise ValueError("query requis")
        limit = max(1, min(int(arguments.get("limit", 3)), 10))
        return corpus.search(query, limit=limit)

    if name == "connector_search":
        from core.connectors import search_connector
        from core.plugin_catalog import secret_key
        from core.secrets import get_secret
        from core.settings import _get_setting

        connector_id = str(arguments.get("connector", "")).strip()
        query = str(arguments.get("query", "")).strip()
        if not connector_id or not query:
            raise ValueError("connector et query requis")
        if not _has_scope(client, "connector:read"):
            raise HTTPException(status_code=403, detail="Scope connector:read requis.")
        if not _plugin_allowed(client, connector_id):
            raise HTTPException(
                status_code=403,
                detail=f"Connecteur '{connector_id}' non autorise pour cette application.",
            )
        installed = _get_setting("plugins", "installed", {}) or {}
        state = installed.get(connector_id) if isinstance(installed, dict) else None
        if not state or not state.get("enabled"):
            raise ValueError("Connecteur non installe ou desactive")
        config = state.get("config") or {}
        api_key = get_secret(secret_key(connector_id, "api_key"))
        limit = max(1, min(int(arguments.get("limit", 5)), 10))
        return await search_connector(connector_id, query, config, api_key, limit)

    if name in ("mcp_list_tools", "mcp_call"):
        from core.mcp_client import call_tool, list_tools
        from core.plugin_catalog import secret_key
        from core.secrets import get_secret
        from core.settings import _get_setting

        server = str(arguments.get("server", "")).strip()
        if not server:
            raise ValueError("server requis")
        if not _has_scope(client, "mcp:tools"):
            raise HTTPException(status_code=403, detail="Scope mcp:tools requis.")
        if not _plugin_allowed(client, server):
            raise HTTPException(
                status_code=403,
                detail=f"Serveur MCP '{server}' non autorise pour cette application.",
            )
        installed = _get_setting("plugins", "installed", {}) or {}
        state = installed.get(server) if isinstance(installed, dict) else None
        if not state or not state.get("enabled"):
            raise ValueError("Serveur MCP non installe ou desactive")
        endpoint = str((state.get("config") or {}).get("base_url", "")).strip()
        if not endpoint:
            raise ValueError("Endpoint MCP manquant")
        token = get_secret(secret_key(server, "api_key"))
        if name == "mcp_list_tools":
            return {"server": server, "tools": await list_tools(endpoint, token)}
        tool = str(arguments.get("tool", "")).strip()
        if not tool:
            raise ValueError("tool requis")
        if not _tool_allowed(client, server, tool):
            raise HTTPException(
                status_code=403,
                detail=f"Outil '{tool}' non autorise pour cette application.",
            )
        return {
            "server": server,
            "result": await call_tool(endpoint, token, tool, arguments.get("arguments") or {}),
        }

    if name == "deepsearch":
        from routes.deepsearch import DeepSearchRequest, _run
        from routes.premium_license import FEATURE_DEEPSEARCH, premium_enabled

        if not premium_enabled(FEATURE_DEEPSEARCH):
            raise HTTPException(status_code=402, detail="Premium requis pour DeepSearch.")
        if not plans.for_client(client).deepsearch:
            raise HTTPException(status_code=403, detail="DeepSearch non inclus dans le plan.")
        if not features.deepsearch():
            raise HTTPException(status_code=403, detail="DeepSearch desactive par l'administrateur.")

        question = str(arguments.get("question", "")).strip()
        if not question:
            raise ValueError("question requise")
        payload = DeepSearchRequest(
            question=question,
            max_sources=max(3, min(int(arguments.get("max_sources", 8)), 15)),
        )
        return await _run(payload, client, client["id"])

    raise ValueError(f"outil inconnu: {name}")


@router.post("/mcp", summary="Serveur MCP (JSON-RPC 2.0)")
async def mcp_endpoint(request: Request):
    client = extract_and_verify_client(request)
    if not client:
        raise HTTPException(
            status_code=401,
            detail="Clé API ou token requis.",
            headers={"WWW-Authenticate": 'ApiKey header="X-API-Key"'},
        )
    require_scope("read")(client)

    from routes.rate_limit import _check_rate

    limit = int(client.get("rate_limit", 30) or 30)
    allowed, retry_after = _check_rate(f"mcp:{client['id']}", max_requests=limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Trop de requêtes MCP.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = await request.json()
    except Exception:
        # silent-ok: corps JSON invalide, erreur JSON-RPC renvoyee au client
        return JSONResponse(_error(None, -32700, "JSON invalide"), status_code=400)

    if not isinstance(body, dict):
        return JSONResponse(_error(None, -32600, "Requête invalide"), status_code=400)

    method = body.get("method")
    rid = body.get("id")
    params = body.get("params") or {}

    if method == "notifications/initialized":
        return Response(status_code=202)

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nws", "version": "1.0.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": _available_tools(client)}}

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return JSONResponse(_error(rid, -32602, "arguments invalides"), status_code=400)
        try:
            result = await _call_tool(str(name), arguments, client)
        except HTTPException as exc:
            logger.debug("MCP tool %s: %s", name, exc.detail)
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": str(exc.detail)}],
                "isError": True,
            }}
        except Exception as exc:
            logger.warning("MCP tool %s failed: %s", name, exc, exc_info=True)
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            }}
        try:
            from clients import log_request

            await asyncio.to_thread(
                log_request,
                client["id"],
                "/mcp",
                "POST",
                200,
                metadata={"tools_used": [str(name)]},
            )
        except Exception:  # silent-ok: l'audit ne doit pas casser l'appel
            logger.debug("audit MCP indisponible", exc_info=True)
        return {"jsonrpc": "2.0", "id": rid, "result": _text_result(result)}

    return JSONResponse(_error(rid, -32601, f"Méthode inconnue: {method}"), status_code=200)
