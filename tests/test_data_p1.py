"""Données P1 : Markdown, import, backups download/restore."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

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


def _post(client: TestClient, path: str, **kwargs):
    return client.post(path, headers={"X-CSRF-Token": _csrf(client)}, **kwargs)


CONVERSATIONS = {
    "threads": [
        {
            "title": "Import test",
            "messages": [
                {"role": "user", "content": "Bonjour", "created_at": 1_700_000_000},
                {"role": "assistant", "content": "Salut", "created_at": 1_700_000_010},
            ],
        }
    ]
}


def test_export_markdown():
    client = _client()
    _csrf(client)
    response = client.get("/admin/data/export?format=markdown")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "# Conversations NWS" in response.text


def test_import_conversations_dry_run_then_apply():
    client = _client()
    _csrf(client)
    before = len(client.get("/admin/data/export").json()["threads"])

    response = _post(
        client,
        "/admin/data/import",
        json={"kind": "conversations", "data": CONVERSATIONS, "dry_run": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["threads"] == 1
    assert len(client.get("/admin/data/export").json()["threads"]) == before

    response = _post(
        client,
        "/admin/data/import",
        json={"kind": "conversations", "data": CONVERSATIONS, "dry_run": False},
    )
    assert response.status_code == 200, response.text
    assert len(client.get("/admin/data/export").json()["threads"]) == before + 1


def test_import_conversations_rejects_bad_role():
    client = _client()
    bad = {"threads": [{"messages": [{"role": "root", "content": "x"}]}]}
    response = _post(
        client,
        "/admin/data/import",
        json={"kind": "conversations", "data": bad, "dry_run": True},
    )
    assert response.status_code == 400


def test_import_settings_accepts_safe_and_rejects_secrets():
    client = _client()
    response = _post(
        client,
        "/admin/data/import",
        json={
            "kind": "settings",
            "data": {
                "general": {"language": "fr"},
                "api_keys": {"OPENAI_API_KEY": "sk-x"},
                "developer": {"webhook_url": "https://example.com"},
            },
            "dry_run": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "general" in body["sections"]
    assert "api_keys" in body["rejected"]
    assert "developer" in body["rejected"]


def test_backup_download_and_stage_restore(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)

    client = _client()
    created = _post(client, "/admin/data/backup")
    assert created.status_code == 200, created.text
    name = created.json()["name"]

    listing = client.get("/admin/data/backups").json()["backups"]
    assert listing[0]["name"] == name
    assert listing[0]["sha256"]

    download = client.get(f"/admin/data/backups/{name}")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/gzip"

    assert _post(
        client, f"/admin/data/backups/{name}/restore", json={"confirm": "oui"}
    ).status_code == 400
    staged = _post(
        client, f"/admin/data/backups/{name}/restore", json={"confirm": "RESTAURER"}
    )
    assert staged.status_code == 200, staged.text
    assert staged.json()["status"] == "staged"
