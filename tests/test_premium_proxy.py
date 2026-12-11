"""Proxy premium — /rag et /deepsearch vers le service nws-premium."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from routes import premium_proxy


class _FakeResponse:
    status_code = 200
    content = b'{"ok": true}'
    headers = {"content-type": "application/json"}


class _FakeClient:
    calls: list[tuple[str, str, dict]] = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def request(self, method, url, params=None, content=None, headers=None):
        type(self).calls.append((method, url, dict(headers or {})))
        return _FakeResponse()


class _DownClient(_FakeClient):
    async def request(self, *args, **kwargs):
        raise httpx.ConnectError("service down")


def _app(monkeypatch, client_cls=_FakeClient):
    monkeypatch.setattr(premium_proxy.httpx, "AsyncClient", client_cls)
    monkeypatch.setattr(premium_proxy, "require_premium", lambda feature: None)
    _FakeClient.calls = []
    app = FastAPI()
    app.include_router(premium_proxy.build_router("http://premium.test"))
    return TestClient(app)


def test_rag_proxy_forwards_auth_and_path(monkeypatch):
    client = _app(monkeypatch)
    response = client.post(
        "/rag/search",
        json={"query": "x"},
        headers={"X-API-Key": "key-123"},
    )
    assert response.status_code == 200
    method, url, headers = _FakeClient.calls[-1]
    assert method == "POST"
    assert url == "http://premium.test/rag/search"
    assert headers["x-api-key"] == "key-123"


def test_deepsearch_proxy_forwards(monkeypatch):
    client = _app(monkeypatch)
    response = client.post(
        "/deepsearch",
        json={"question": "question test", "mode": "fast"},
        headers={"Authorization": "Bearer token-abc"},
    )
    assert response.status_code == 200
    _method, url, headers = _FakeClient.calls[-1]
    assert url == "http://premium.test/deepsearch"
    assert headers["authorization"] == "Bearer token-abc"


def test_service_down_returns_503(monkeypatch):
    client = _app(monkeypatch, _DownClient)
    response = client.get("/rag/status")
    assert response.status_code == 503
    assert "premium" in response.json()["detail"].lower()


def test_license_required_before_proxy(monkeypatch):
    client = _app(monkeypatch)

    def _deny(feature):
        raise HTTPException(status_code=402, detail="Premium requis")

    monkeypatch.setattr(premium_proxy, "require_premium", _deny)
    response = client.get("/rag/status")
    assert response.status_code == 402
    assert _FakeClient.calls == []


def test_no_url_means_no_proxy_routes():
    router = premium_proxy.build_router("")
    app = FastAPI()
    app.include_router(router)
    assert app.openapi()["paths"] == {}
