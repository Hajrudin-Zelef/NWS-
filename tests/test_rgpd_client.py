"""RGPD par client : export complet et suppression ciblée."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import clients
import threads
from routes.auth import _login_attempts, _sessions
from server import app


def _client() -> TestClient:
    _sessions.clear()
    _login_attempts.clear()
    return TestClient(app)


def _csrf(client: TestClient) -> str:
    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET

    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    return client.post("/admin/api/login", json=payload).json().get("csrf_token", "")


def _post(client, path, **kwargs):
    return client.post(path, headers={"X-CSRF-Token": _csrf(client)}, **kwargs)


def _seed_client() -> dict:
    created = clients.create_client("rgpd-test", plan="basic")
    thread_id = threads.create_thread("Question RGPD", client_id=created["id"])
    threads.add_message(thread_id, "assistant", "Reponse RGPD")
    return created


def test_gdpr_export_contains_client_data():
    created = _seed_client()
    http = _client()
    _csrf(http)
    response = http.get(f"/admin/clients/{created['id']}/gdpr-export")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["client"]["id"] == created["id"]
    assert body["client"]["name"] == "rgpd-test"
    assert body["threads"] and body["threads"][0]["messages"]
    assert "api_key_hash" not in body["client"]
    assert "client_secret_hash" not in body["client"]


def test_gdpr_delete_requires_confirmation_and_keeps_client_by_default(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)
    created = _seed_client()
    http = _client()
    assert _post(
        http, f"/admin/clients/{created['id']}/gdpr-delete", json={"confirm": "oui"}
    ).status_code == 400

    response = _post(
        http,
        f"/admin/clients/{created['id']}/gdpr-delete",
        json={"confirm": "SUPPRIMER", "delete_client": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["messages"] >= 1
    assert body["client_deleted"] is False
    assert body["backup"].endswith(".tar.gz")
    assert clients.get_client(created["id"]) is not None
    assert threads.list_threads(client_id=created["id"]) == []


def test_gdpr_delete_can_remove_client(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)
    created = _seed_client()
    http = _client()
    response = _post(
        http,
        f"/admin/clients/{created['id']}/gdpr-delete",
        json={"confirm": "SUPPRIMER", "delete_client": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["client_deleted"] is True
    assert clients.get_client(created["id"]) is None
