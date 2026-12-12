"""Tests des lots admin : peek, pools, familles _N, test a la demande, reset groupes."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import secrets
from routes import admin as admin_module
from routes.admin import router
from sources import _keys, groups


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = tmp_path / "settings.json"
    store.write_text(json.dumps({"api_keys": {}}), encoding="utf-8")
    monkeypatch.setattr(secrets, "_SETTINGS_PATH", store)
    monkeypatch.setattr(secrets, "_cache", {})
    monkeypatch.setattr(secrets, "_cache_mtime", 0.0)
    monkeypatch.setattr(admin_module, "ENV_FILE", tmp_path / ".env")
    for name in list(secrets.KNOWN_KEYS) + ["YOUCOM_API_KEY_4", "FOO_API_KEY_4",
                                            "YOUCOM_API_KEY", "YOUCOM_API_KEY_2"]:
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / ".env"
    monkeypatch.setattr(admin_module, "ENV_FILE", env_file)
    groups.reset()
    admin_module._TEST_LAST.clear()
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), env_file


def test_peek_ne_consomme_pas(monkeypatch):
    pool = ["a_search", "b_search"]
    monkeypatch.setattr(groups, "members", lambda g: pool)
    groups.reset()
    first = groups.pick("gratuit")
    assert groups.peek("gratuit") == first or groups.peek("gratuit") in pool
    # peek repete sans avancer
    assert groups.peek("gratuit") == groups.peek("gratuit")


def test_last_used_enregistre(monkeypatch):
    monkeypatch.setattr(groups, "members", lambda g: ["a_search"])
    groups.reset()
    assert groups.last_used("gratuit") is None
    groups.pick("gratuit")
    used = groups.last_used("gratuit")
    assert used and used["tool"] == "a_search" and used["at"] <= time.time()


def test_pools_masque_et_etats(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(secrets, "get_secret", lambda n: {
        "YOUCOM_API_KEY": "key-one-abcdef", "YOUCOM_API_KEY_2": "key-two-abcdef"}.get(n, ""))
    r = http.get("/admin/sources/pools")
    assert r.status_code == 200
    you = r.json()["YOUCOM_API_KEY"]
    assert you["total"] == 2 and you["alive"] == 2
    assert all("k" not in k["masked"] or k["masked"].endswith("***") for k in you["keys"])
    assert you["keys"][0]["masked"] == "key-***"
    assert all(k["state"] == "alive" for k in you["keys"])
    _keys.mark_dead("youcom", "key-one-abcdef")
    _keys.mark_cooldown("youcom", "key-two-abcdef", seconds=60)
    try:
        r = http.get("/admin/sources/pools")
        you = r.json()["YOUCOM_API_KEY"]
        by_slot = {k["slot"]: k for k in you["keys"]}
        assert by_slot["YOUCOM_API_KEY"]["state"] == "dead"
        assert by_slot["YOUCOM_API_KEY_2"]["state"] == "cooldown"
        assert by_slot["YOUCOM_API_KEY_2"]["until"] is not None
    finally:
        _keys._dead.clear()
        _keys._cooldown.clear()


def test_env_accepte_familles_N_et_supprime(client):
    import json as _json

    http, env_file = client
    store = secrets._SETTINGS_PATH
    r = http.post("/admin/env", json={"YOUCOM_API_KEY_4": "k4"})
    assert r.status_code == 200
    assert "YOUCOM_API_KEY_4" in r.json()["saved"]
    assert secrets.get_secret("YOUCOM_API_KEY_4") == "k4"
    assert "YOUCOM_API_KEY_4" in _json.loads(store.read_text())["api_keys"]
    assert "YOUCOM_API_KEY_4" not in (env_file.read_text() if env_file.exists() else "")
    # cle inconnue -> .env runtime, pas le magasin
    r = http.post("/admin/env", json={"FOO_API_KEY_4": "x"})
    assert "FOO_API_KEY_4" in r.json().get("saved", [])
    assert "FOO_API_KEY_4" not in _json.loads(store.read_text())["api_keys"]
    # suppression explicite
    r = http.post("/admin/env", json={"YOUCOM_API_KEY_4": ""})
    assert r.status_code == 200
    assert secrets.get_secret("YOUCOM_API_KEY_4") == "" ""


def test_source_test_ok_puis_429(client, monkeypatch):
    http, _ = client

    def fake_run(**kwargs):
        return [{"title": "T", "url": "https://x.example", "snippet": "s"}]

    monkeypatch.setattr("sources.get_source", lambda name: fake_run)
    r = http.post("/admin/sources/searxng_search/test", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["count"] == 1
    assert body["first_title"] == "T" and body["billed"] is False
    r2 = http.post("/admin/sources/searxng_search/test", json={})
    assert r2.status_code == 429


def test_source_test_erreur(monkeypatch, client):
    http, _ = client

    def boom(**kwargs):
        raise RuntimeError("cle invalide")

    monkeypatch.setattr("sources.get_source", lambda name: boom)
    # « facture » suit le groupe choisi par l admin, pas le cout technique du registre
    monkeypatch.setattr(groups, "group_of", lambda tool: "payant")
    admin_module._TEST_LAST.clear()
    r = http.post("/admin/sources/tavily_search/test", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False and "cle invalide" in body["error"]
    assert body["billed"] is True


def test_update_settings_reset_groupes(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(groups, "members", lambda g: ["a_search", "b_search"])
    groups.reset()
    first = groups.pick("gratuit")
    assert groups.last_used("gratuit")["tool"] == first
    # Un changement de groupes remet la rotation a zero.
    r = http.post("/admin/settings", json={"source_groups": {"tavily_search": "payant"}})
    assert r.status_code == 200
    assert groups.last_used("gratuit") is None


def test_settings_accept_paid_cap(client):
    http, _ = client
    r = http.post("/admin/settings", json={"sources": {"paid_daily_cap": 2000}})
    assert r.status_code == 200
    assert "sources" in r.json()["sections"]
    assert http.get("/admin/settings").json()["sources"]["paid_daily_cap"] == 2000

    # Borne haute appliquee, puis 0 = illimite.
    http.post("/admin/settings", json={"sources": {"paid_daily_cap": 999999}})
    assert http.get("/admin/settings").json()["sources"]["paid_daily_cap"] == 100000
    http.post("/admin/settings", json={"sources": {"paid_daily_cap": 0}})
    assert http.get("/admin/settings").json()["sources"]["paid_daily_cap"] == 0


def test_sources_expose_premium_analytics_fields(client):
    http, _ = client
    from core.source_health import health

    health.record("tavily_search", "ok", duration=0.12)
    r = http.get("/admin/sources")
    assert r.status_code == 200
    row = next(item for item in r.json() if item["name"] == "tavily")
    assert row["pool_base"] == "TAVILY_API_KEY"
    assert row["canary"] is True
    assert isinstance(row["priority"], int)
    assert row["counts"]["ok"] >= 1
    assert row["last_seen"]


def test_models_catalog_marks_free_providers(client):
    http, _ = client
    r = http.get("/admin/models")
    assert r.status_code == 200
    catalog = {model["id"]: model for model in r.json()["catalog"]}
    assert catalog["groq:openai/gpt-oss-120b"]["free"] is True
    assert catalog["nim:nvidia/nemotron-3.5-bolt-e4b"]["free"] is True
    assert catalog["cetas:auto"]["free"] is True
    assert catalog["litellm:mistral/mistral-large-latest"]["free"] is False
