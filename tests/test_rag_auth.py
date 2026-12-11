"""Les routes /rag/* exigent une cle client (401 sans authentification)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.rag import router


def test_rag_routes_require_client_key():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    assert client.post("/rag/search", json={"query": "kimi"}).status_code == 401
    assert client.get("/rag/status").status_code == 401
    assert client.get("/rag/corpora").status_code == 401
