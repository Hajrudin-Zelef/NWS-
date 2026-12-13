"""Permissions MCP par application : allowlist, scopes et outils."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import clients
from server import app

INSTALLED = {
    "github": {"enabled": True, "config": {}},
    "mcp-remote": {"enabled": True, "config": {"base_url": "https://mcp.example.com"}},
}


def _patch_installed(monkeypatch) -> None:
    import core.settings as core_settings

    def fake_setting(section, key, default=None):
        if (section, key) == ("plugins", "installed"):
            return INSTALLED
        return default

    monkeypatch.setattr(core_settings, "_get_setting", fake_setting)


def _call(http: TestClient, key: str, method: str, params: dict | None = None) -> dict:
    response = http.post(
        "/mcp",
        headers={"Authorization": f"Bearer {key}"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _tools(http: TestClient, key: str) -> set[str]:
    result = _call(http, key, "tools/list")["result"]
    return {tool["name"] for tool in result["tools"]}


def _create() -> dict:
    return clients.create_client("perm-test", plan="standard")


def test_tools_list_hides_plugins_without_permissions(monkeypatch):
    _patch_installed(monkeypatch)
    created = _create()
    http = TestClient(app)
    try:
        names = _tools(http, created["api_key"])
        assert {"search", "corpus_search"} <= names
        assert "connector_search" not in names
        assert "mcp_list_tools" not in names

        clients.update_client_scopes(created["id"], ["read", "write", "connector:read", "mcp:tools"])
        clients.update_client_restrictions(created["id"], None, None, ["github"], [])

        names = _tools(http, created["api_key"])
        assert "connector_search" in names
        assert "mcp_list_tools" not in names

        clients.update_client_restrictions(created["id"], None, None, ["github", "mcp-remote"], [])
        names = _tools(http, created["api_key"])
        assert {"mcp_list_tools", "mcp_call"} <= names
    finally:
        clients.delete_client(created["id"])


def test_connector_requires_scope_and_allowlist(monkeypatch):
    _patch_installed(monkeypatch)
    created = _create()
    http = TestClient(app)

    async def fake_search(connector_id, query, config, api_key, limit):
        return {"connector": connector_id, "results": [{"title": "ok"}]}

    monkeypatch.setattr("core.connectors.search_connector", fake_search)
    try:
        result = _call(
            http,
            created["api_key"],
            "tools/call",
            {"name": "connector_search", "arguments": {"connector": "github", "query": "nws"}},
        )["result"]
        assert result["isError"] is True
        assert "connector:read" in result["content"][0]["text"]

        clients.update_client_scopes(created["id"], ["read", "write", "connector:read"])
        result = _call(
            http,
            created["api_key"],
            "tools/call",
            {"name": "connector_search", "arguments": {"connector": "github", "query": "nws"}},
        )["result"]
        assert result["isError"] is True
        assert "non autorise" in result["content"][0]["text"]

        clients.update_client_restrictions(created["id"], None, None, ["github"], [])
        result = _call(
            http,
            created["api_key"],
            "tools/call",
            {"name": "connector_search", "arguments": {"connector": "github", "query": "nws"}},
        )["result"]
        assert result["isError"] is False
        assert "github" in result["content"][0]["text"]
    finally:
        clients.delete_client(created["id"])


def test_mcp_tool_allowlist(monkeypatch):
    _patch_installed(monkeypatch)
    created = _create()
    http = TestClient(app)

    async def fake_call(endpoint, token, tool, arguments):
        return {"tool": tool, "ok": True}

    monkeypatch.setattr("core.mcp_client.call_tool", fake_call)
    try:
        clients.update_client_scopes(created["id"], ["read", "write", "mcp:tools"])
        clients.update_client_restrictions(
            created["id"], None, None, ["mcp-remote"], ["mcp-remote:echo"]
        )

        result = _call(
            http,
            created["api_key"],
            "tools/call",
            {"name": "mcp_call", "arguments": {"server": "mcp-remote", "tool": "delete"}},
        )["result"]
        assert result["isError"] is True
        assert "non autorise" in result["content"][0]["text"]

        result = _call(
            http,
            created["api_key"],
            "tools/call",
            {"name": "mcp_call", "arguments": {"server": "mcp-remote", "tool": "echo"}},
        )["result"]
        assert result["isError"] is False
        assert '"echo"' in result["content"][0]["text"]
    finally:
        clients.delete_client(created["id"])
