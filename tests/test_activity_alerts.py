"""
Seuils d'alerte : validation, bornes et persistance via /admin/settings.

La section `alerts` alimente `core/alerts.py` (via `_get_setting`). Sans entree
dans `_SETTINGS_SCHEMA`, `POST /admin/settings` l'ignorait silencieusement.
"""

from __future__ import annotations

import os
import sys

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes.admin import _clean_section
from routes.auth import _login_attempts, _sessions
from routes.rate_limit import _rate_history, _rate_lock


def _client() -> TestClient:
    from server import app

    return TestClient(app)


def _login(client: TestClient) -> str:
    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET

    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    response = client.post("/admin/api/login", json=payload)
    return response.json().get("csrf_token", "") if response.status_code == 200 else ""


@pytest.fixture()
def client() -> TestClient:
    _sessions.clear()
    _login_attempts.clear()
    with _rate_lock:
        _rate_history.clear()
    return _client()


# ─── Validation de section ────────────────────────────────────────────────


def test_alerts_section_is_accepted_with_types():
    clean = _clean_section(
        "alerts",
        {
            "error_rate_pct": 12.5,
            "p95_s": 20,
            "window_min": 30,
            "min_requests": 25,
            "budget_pct": 75.0,
            "ip_max_5min": 300,
            "cooldown_min": 90,
            "interval_s": 120,
        },
    )
    assert clean is not None
    assert clean["error_rate_pct"] == 12.5
    assert clean["p95_s"] == 20.0
    assert clean["window_min"] == 30
    assert isinstance(clean["window_min"], int)
    assert clean["ip_max_5min"] == 300


def test_alerts_bounds_are_clamped():
    clean = _clean_section(
        "alerts",
        {
            "error_rate_pct": 500,
            "p95_s": 0,
            "window_min": 0,
            "budget_pct": 1000,
            "interval_s": 5,
        },
    )
    assert clean["error_rate_pct"] == 100.0
    assert clean["p95_s"] == 1.0
    assert clean["window_min"] == 1
    assert clean["budget_pct"] == 100.0
    assert clean["interval_s"] == 15


def test_alerts_rejects_bad_type():
    with pytest.raises(HTTPException) as exc:
        _clean_section("alerts", {"window_min": "trente"})
    assert exc.value.status_code == 400


def test_alerts_drops_unknown_keys():
    clean = _clean_section("alerts", {"error_rate_pct": 10, "inconnu": 1})
    assert clean == {"error_rate_pct": 10.0}


def test_unknown_section_still_ignored():
    assert _clean_section("section_bidon", {"x": 1}) is None


# ─── Persistance bout en bout ─────────────────────────────────────────────


def test_post_settings_persists_alerts_and_config_reads_them(client: TestClient):
    from core import alerts
    from core.settings import _load_settings

    csrf = _login(client)
    assert csrf

    response = client.post(
        "/admin/settings",
        json={"alerts": {"error_rate_pct": 5, "p95_s": 12.5, "window_min": 45}},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert "alerts" in response.json()["sections"]

    stored = _load_settings()
    assert stored["alerts"]["error_rate_pct"] == 5.0
    assert stored["alerts"]["window_min"] == 45

    cfg = alerts.config()
    assert cfg["error_rate_pct"] == 5.0
    assert cfg["p95_s"] == 12.5
    assert cfg["window_min"] == 45
    # Les cles non transmises gardent leur defaut.
    assert cfg["interval_s"] == 60


def test_get_settings_exposes_alerts(client: TestClient):
    csrf = _login(client)
    response = client.post(
        "/admin/settings",
        json={"alerts": {"budget_pct": 60}},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200

    data = client.get("/admin/settings").json()
    assert data["alerts"]["budget_pct"] == 60.0
