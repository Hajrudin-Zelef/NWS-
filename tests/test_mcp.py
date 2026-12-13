"""Serveur MCP entrant : initialize, tools/list, authentification."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import clients
from server import app


def _client_with_key() -> tuple[TestClient, str, str]:
    created = clients.create_client("mcp-test", plan="standard")
    return TestClient(app), created["api_key"], created["id"]


def test_mcp_requires_auth():
    response = TestClient(app).post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    assert response.status_code == 401


def test_mcp_initialize_and_tools():
    client, api_key, client_id = _client_with_key()
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            headers=headers,
        )
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["serverInfo"]["name"] == "nws"
        assert "tools" in result["capabilities"]

        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
        assert response.status_code == 200
        names = {tool["name"] for tool in response.json()["result"]["tools"]}
        assert {"search", "corpus_search", "deepsearch"} <= names
        # Aucune permission plug-in par defaut : les outils connecteur/MCP sont masques.
        assert "connector_search" not in names
        assert "mcp_call" not in names

        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers=headers,
        )
        assert response.status_code == 202
    finally:
        clients.delete_client(client_id)


def test_mcp_unknown_method():
    client, api_key, client_id = _client_with_key()
    try:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 9, "method": "nope"},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert response.status_code == 200
        assert response.json()["error"]["code"] == -32601
    finally:
        clients.delete_client(client_id)


def test_mcp_connector_search_uninstalled():
    client, api_key, client_id = _client_with_key()
    try:
        response = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "connector_search",
                    "arguments": {"connector": "notion", "query": "test"},
                },
            },
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert response.status_code == 200
        assert response.json()["result"]["isError"] is True
    finally:
        clients.delete_client(client_id)
