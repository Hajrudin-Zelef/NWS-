"""Zone danger P1 : backup préalable, audit, recovery 2FA, vacuum."""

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


def test_danger_action_creates_backup_and_audit(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)
    client = _client()
    response = _post(client, "/admin/danger/purge-logs", json={"confirm": "SUPPRIMER"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["backup"].endswith(".tar.gz")
    assert (tmp_path / "data" / "backups" / body["backup"]).is_file()

    audit = client.get("/admin/danger/audit?limit=20")
    assert audit.status_code == 200
    events = [item["event"] for item in audit.json()["events"]]
    assert "danger.purge-logs" in events


def test_reset_2fa_requires_recovery_code(monkeypatch):
    client = _client()
    monkeypatch.delenv("ADMIN_RECOVERY_CODE", raising=False)
    assert _post(
        client, "/admin/danger/reset-2fa", json={"confirm": "SUPPRIMER", "recovery_code": "x"}
    ).status_code == 400

    monkeypatch.setenv("ADMIN_RECOVERY_CODE", "secret-code")
    assert _post(
        client, "/admin/danger/reset-2fa", json={"confirm": "SUPPRIMER", "recovery_code": "bad"}
    ).status_code == 403


def test_vacuum_danger_requires_confirmation():
    client = _client()
    assert _post(
        client, "/admin/danger/vacuum", json={"confirm": "oui"}
    ).status_code == 400


def test_reset_db_is_gated(monkeypatch):
    client = _client()
    monkeypatch.delenv("ALLOW_DB_RESET", raising=False)
    assert _post(
        client, "/admin/danger/reset-db", json={"confirm": "RESET"}
    ).status_code == 403
