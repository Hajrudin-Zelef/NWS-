"""Endpoints licence premium — activation, statut, révocation, entitlements."""

from __future__ import annotations

import base64
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import settings as settings_core
from routes import premium_license

pytestmark = pytest.mark.no_premium_license

PREFIX = "nws-prem-"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _payload(**overrides) -> dict:
    payload = {
        "exp": None,
        "f": ["rag", "deepsearch"],
        "fp": None,
        "id": "client-demo",
        "n": "",
        "p": "nws",
        "v": 3,
    }
    payload.update(overrides)
    return payload


def _sign(private_key: Ed25519PrivateKey, payload: dict) -> str:
    body = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    payload_b64 = _b64url(body)
    signature = private_key.sign(payload_b64.encode("ascii"))
    return PREFIX + payload_b64 + "." + _b64url(signature)


def _public_b64(private_key: Ed25519PrivateKey) -> str:
    der = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode("ascii")


@pytest.fixture
def api(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setenv("NWS_PREMIUM_PUBLIC_KEY", _public_b64(key))
    monkeypatch.setattr(settings_core, "_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings_core, "_settings_cache", {})
    monkeypatch.setattr(settings_core, "_settings_mtime", 0)
    monkeypatch.setattr(settings_core, "_settings_last_check", 0.0)
    monkeypatch.setattr(premium_license, "is_admin_request", lambda request: True)
    app = FastAPI()
    app.include_router(premium_license.router)
    return TestClient(app), key, tmp_path / "settings.json"


def test_status_disabled_by_default(api):
    client, _key, _path = api
    response = client.get("/premium/license/status")
    assert response.status_code == 200
    assert response.json()["licensed"] is False


def test_activate_then_entitlements(api):
    client, key, path = api
    signed = _sign(key, _payload())
    response = client.post("/premium/license/activate", json={"key": signed})
    assert response.status_code == 200, response.text
    assert response.json()["licensed"] is True
    assert "rag" in response.json()["features"]

    status = client.get("/premium/license/status").json()
    assert status["licensed"] is True
    assert status["features"] == ["rag", "deepsearch"]

    entitlements = client.get("/entitlements").json()
    assert entitlements["premium"] is True
    assert entitlements["features"] == ["rag", "deepsearch"]

    stored = path.read_text(encoding="utf-8")
    assert PREFIX not in stored
    assert signed not in stored


def test_activate_rejects_forged_key(api):
    client, _key, _path = api
    other = Ed25519PrivateKey.generate()
    forged = _sign(other, _payload())
    response = client.post("/premium/license/activate", json={"key": forged})
    assert response.status_code == 400


def test_activate_rejects_expired(api):
    client, key, _path = api
    expired = _sign(key, _payload(exp="2020-01-01T00:00:00Z"))
    response = client.post("/premium/license/activate", json={"key": expired})
    assert response.status_code == 400


def test_revoke(api):
    client, key, _path = api
    client.post("/premium/license/activate", json={"key": _sign(key, _payload())})
    response = client.post("/premium/license/revoke")
    assert response.status_code == 200
    assert response.json()["licensed"] is False
    assert client.get("/premium/license/status").json()["licensed"] is False


def test_activation_requires_admin(api, monkeypatch):
    client, key, _path = api
    monkeypatch.setattr(premium_license, "is_admin_request", lambda request: False)
    response = client.post("/premium/license/activate", json={"key": _sign(key, _payload())})
    assert response.status_code == 401
