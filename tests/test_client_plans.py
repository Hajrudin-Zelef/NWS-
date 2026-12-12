"""Tests des plans clients (creation, changement, migration)."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

import clients
from core import plans


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from infra import db as infra_db

    path = tmp_path / "threads.db"
    monkeypatch.setenv("THREADS_DB_PATH", str(path))
    infra_db.dispose()
    yield path
    infra_db.dispose()


def test_create_client_defaults_to_basic(db):
    c = clients.create_client("nouveau")
    assert c["plan"] == "basic"
    assert c["rate_limit"] == plans.get("basic").rate_limit


def test_create_client_uses_plan_rate_limit(db):
    c = clients.create_client("std", plan="standard")
    assert c["plan"] == "standard"
    assert c["rate_limit"] == plans.get("standard").rate_limit


def test_create_unlimited_client(db):
    c = clients.create_client("full", plan="unlimited")
    assert c["rate_limit"] == 0
    assert c["plan"] == "unlimited"


def test_explicit_rate_limit_wins_over_plan(db):
    c = clients.create_client("custom", plan="standard", rate_limit=7)
    assert c["rate_limit"] == 7


def test_update_client_plan_aligns_rate_limit(db):
    c = clients.create_client("evolue")
    updated = clients.update_client_plan(c["id"], "unlimited")
    assert updated["plan"] == "unlimited"
    assert updated["rate_limit"] == 0
    assert clients.get_client(c["id"])["plan"] == "unlimited"


def test_unknown_plan_falls_back_to_basic(db):
    c = clients.create_client("bizarre", plan="platinum")
    assert c["plan"] == "basic"


def test_get_client_exposes_plan(db):
    c = clients.create_client("visible", plan="standard")
    assert clients.get_client(c["id"])["plan"] == "standard"
    assert {x["name"]: x["plan"] for x in clients.list_clients()}["visible"] == "standard"


def test_migration_adds_plan_column_without_rewriting_clients(tmp_path, monkeypatch):
    path = tmp_path / "threads.db"
    db = sqlite3.connect(path)
    db.execute("""
        CREATE TABLE clients (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, api_key_hash TEXT UNIQUE NOT NULL,
            client_secret_hash TEXT UNIQUE NOT NULL DEFAULT '', description TEXT DEFAULT '',
            created_at REAL NOT NULL, last_used_at REAL, active INTEGER DEFAULT 1,
            request_count INTEGER DEFAULT 0, scopes TEXT NOT NULL DEFAULT '[]',
            rate_limit INTEGER NOT NULL DEFAULT 30
        )
    """)
    db.executemany(
        "INSERT INTO clients (id, name, api_key_hash, client_secret_hash, created_at) VALUES (?, ?, ?, ?, 0)",
        [
            ("1", "client-a", "h1", "s1"),
            ("2", "client-b", "h2", "s2"),
            ("3", "autre", "h3", "s3"),
        ],
    )
    db.commit()
    db.close()

    spec = importlib.util.spec_from_file_location(
        "mig003", Path(__file__).resolve().parent.parent / "migrations" / "003_client_plan.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_DB_PATH", str(path))
    mod.migrate_003_client_plan()
    mod.migrate_003_client_plan()  # idempotent

    db = sqlite3.connect(path)
    rows = dict(db.execute("SELECT name, plan FROM clients").fetchall())
    assert rows == {"client-a": "basic", "client-b": "basic", "autre": "basic"}

    # Un plan choisi dans l'admin ne doit plus être écrasé au démarrage.
    db.execute("UPDATE clients SET plan='unlimited', rate_limit=0 WHERE name='client-a'")
    db.commit()
    db.close()
    mod.migrate_003_client_plan()
    db = sqlite3.connect(path)
    plan, rate = db.execute(
        "SELECT plan, rate_limit FROM clients WHERE name='client-a'").fetchone()
    db.close()
    assert (plan, rate) == ("unlimited", 0)


def test_effective_concurrency_and_daily_cap():
    assert plans.effective_concurrency({"plan": "basic", "concurrency": 5}) == 5
    assert plans.effective_concurrency({"plan": "basic"}) == plans.get("basic").concurrency
    assert plans.effective_daily_cap({"daily_request_cap": 10}) == 10
    assert plans.effective_daily_cap({}) == 0


def test_sources_per_request_by_plan():
    assert plans.effective_sources({"plan": "basic"}) == 1
    assert plans.effective_sources({"plan": "standard"}) == 2
    assert plans.effective_sources({"plan": "unlimited"}) == 3
    assert plans.effective_sources(None) == 1
    # Borne haute : jamais plus de 3 sources par requete.
    assert plans.effective_sources({"plan": "unlimited", "sources_per_request": 99}) == 3
