"""Client MCP minimal (HTTP JSON-RPC) pour les serveurs MCP distants.

Utilisé par l'admin (test de connexion) et par le serveur MCP de NWS pour
relayer `mcp_list_tools` / `mcp_call` vers un serveur installé.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlparse

import aiohttp

from core.ssrf import PinnedResolver, validate_url_for_fetch

logger = logging.getLogger("websearch-agent.mcp_client")

TIMEOUT = 10.0


class MCPClientError(Exception):
    pass


async def _post(endpoint: str, token: str, payload: dict) -> Any:
    validation = await asyncio.to_thread(validate_url_for_fetch, endpoint)
    if not validation["safe"]:
        raise MCPClientError(f"Endpoint bloqué (SSRF): {validation.get('reason', 'non sûr')}")
    parsed = urlparse(endpoint)
    hostname = parsed.hostname or ""
    resolver = PinnedResolver({hostname: validation["resolved_ips"]})
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    connector = aiohttp.TCPConnector(limit=1, resolver=resolver, enable_cleanup_closed=True)
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        async with session.post(
            endpoint,
            json=payload,
            headers=headers,
            allow_redirects=False,
            ssl=(parsed.scheme == "https"),
        ) as response:
            text = await response.text()
            if not text:
                return {}
            content_type = response.headers.get("Content-Type", "")
            if "text/event-stream" in content_type:
                for line in text.splitlines():
                    if line.startswith("data:"):
                        text = line[5:].strip()
                        break
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise MCPClientError(f"Réponse non JSON: {text[:200]}") from exc
            if isinstance(data, dict) and data.get("error"):
                raise MCPClientError(str(data["error"]))
            return data.get("result", data) if isinstance(data, dict) else data


async def list_tools(endpoint: str, token: str = "") -> list[dict]:
    result = await _post(
        endpoint,
        token,
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    if isinstance(result, dict):
        return list(result.get("tools") or [])
    return []


async def call_tool(endpoint: str, token: str, tool: str, arguments: dict) -> Any:
    return await _post(
        endpoint,
        token,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments or {}},
        },
    )


async def test_server(endpoint: str, token: str = "") -> dict:
    init = await _post(
        endpoint,
        token,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "nws", "version": "1.0.0"},
            },
        },
    )
    await _post(
        endpoint,
        token,
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
    )
    tools = await list_tools(endpoint, token)
    return {
        "ok": True,
        "message": f"Serveur MCP OK ({len(tools)} outils).",
        "details": {
            "serverInfo": (init or {}).get("serverInfo") if isinstance(init, dict) else None,
            "tools": [tool.get("name") for tool in tools],
        },
    }
