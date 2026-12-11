"""Gating premium : /rag, /deepsearch et enrichissement de /search."""

from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from core import search_enrich
from routes import deepsearch as deepsearch_module
from routes import premium_license
from routes import rag as rag_module


def _payload(features: list[str]) -> dict:
    return {
        "exp": None,
        "f": list(features),
        "fp": None,
        "id": "client-demo",
        "n": "",
        "p": "nws",
        "v": 3,
    }


def test_require_premium_blocks_without_license(monkeypatch):
    monkeypatch.setattr(premium_license, "license_payload", lambda: None)
    with pytest.raises(HTTPException) as exc:
        premium_license.require_premium("rag")
    assert exc.value.status_code == 402


def test_require_premium_allows_feature(monkeypatch):
    monkeypatch.setattr(premium_license, "license_payload", lambda: _payload(["rag"]))
    premium_license.require_premium("rag")
    with pytest.raises(HTTPException) as exc:
        premium_license.require_premium("deepsearch")
    assert exc.value.status_code == 402


def test_effective_mode_forced_off(monkeypatch):
    monkeypatch.setattr(search_enrich, "mode_for", lambda client: "deep")
    assert search_enrich.effective_mode({"id": "c"}, premium=False) == "off"
    assert search_enrich.effective_mode({"id": "c"}, premium=True) == "deep"


@pytest.fixture
def rag_client(monkeypatch):
    monkeypatch.setattr(
        rag_module,
        "extract_and_verify_client",
        lambda request: {"id": "client-demo", "scopes": ["read"]},
    )
    monkeypatch.setattr(
        rag_module, "require_scope", lambda scope: (lambda client: None)
    )
    monkeypatch.setattr(
        rag_module.corpus, "status", lambda: {"corpusVersion": "v1", "chunks": 0}
    )
    app = FastAPI()
    app.include_router(rag_module.router)
    return TestClient(app)


def test_rag_status_402_without_license(rag_client, monkeypatch):
    monkeypatch.setattr(premium_license, "license_payload", lambda: None)
    response = rag_client.get("/rag/status")
    assert response.status_code == 402


def test_rag_status_200_with_license(rag_client, monkeypatch):
    monkeypatch.setattr(
        premium_license, "license_payload", lambda: _payload(["rag"])
    )
    response = rag_client.get("/rag/status")
    assert response.status_code == 200
    assert response.json()["chunks"] == 0


def test_deepsearch_402_without_license(monkeypatch):
    monkeypatch.setattr(premium_license, "license_payload", lambda: None)
    app = FastAPI()
    app.include_router(deepsearch_module.router)
    client = TestClient(app)
    response = client.post(
        "/deepsearch", json={"question": "question test", "mode": "fast"}
    )
    assert response.status_code == 402
