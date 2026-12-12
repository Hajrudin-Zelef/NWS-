"""Tests des fonctions Premium Apps : analytique, restrictions, quotas, audit."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.admin import router


@pytest.fixture()
def http_client(tmp_path, monkeypatch):
    from core import api_calls
    from infra import db as infra_db

    monkeypatch.setenv("THREADS_DB_PATH", str(tmp_path / "threads.db"))
    api_calls.configure(tmp_path / "api_calls.db")
    infra_db.dispose()
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app)
    api_calls.flush()
    infra_db.dispose()


def test_client_premium_endpoints(http_client):
    created = http_client.post("/admin/clients", json={"name": "Test App", "plan": "basic"})
    assert created.status_code == 200
    client_id = created.json()["id"]

    analytics = http_client.get(f"/admin/clients/{client_id}/analytics?range=24h")
    assert analytics.status_code == 200
    payload = analytics.json()
    assert payload["requests"] == 0
    assert "p95_ms" in payload and "top_models" in payload

    restrictions = http_client.put(
        f"/admin/clients/{client_id}/restrictions",
        json={"allowed_models": ["cetas:auto"], "allowed_sources": ["wikipedia_search"]},
    )
    assert restrictions.status_code == 200
    assert restrictions.json()["allowed_models"] == ["cetas:auto"]
    assert restrictions.json()["allowed_sources"] == ["wikipedia_search"]

    quota = http_client.put(
        f"/admin/clients/{client_id}/quota",
        json={"concurrency": 4, "daily_request_cap": 50},
    )
    assert quota.status_code == 200
    assert quota.json()["concurrency"] == 4
    assert quota.json()["daily_request_cap"] == 50

    export = http_client.get(f"/admin/clients/{client_id}/export?format=json")
    assert export.status_code == 200
    assert "logs" in export.json()

    audit = http_client.get(f"/admin/clients/{client_id}/audit")
    assert audit.status_code == 200
    events = [event["event"] for event in audit.json()["events"]]
    assert "client.created" in events
    assert "client.restrictions" in events
    assert "client.quota" in events


def test_client_premium_rejects_invalid_quota(http_client):
    created = http_client.post("/admin/clients", json={"name": "Bad Quota"}).json()
    response = http_client.put(
        f"/admin/clients/{created['id']}/quota",
        json={"concurrency": 0, "daily_request_cap": -1},
    )
    assert response.status_code == 400
