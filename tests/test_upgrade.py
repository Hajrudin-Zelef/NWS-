"""Upgrade réel : base au schéma antérieur → migrations 002 et 003."""

from __future__ import annotations

import json
import sqlite3

import pytest

from migrations import registry

OLD_SCHEMA = """
CREATE TABLE clients (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    api_key TEXT,
    client_secret TEXT,
    api_key_hash TEXT UNIQUE,
    client_secret_hash TEXT,
    description TEXT DEFAULT '',
    created_at REAL NOT NULL,
    last_used_at REAL,
    active INTEGER DEFAULT 1,
    request_count INTEGER DEFAULT 0,
    scopes TEXT NOT NULL DEFAULT '[]',
    rate_limit INTEGER NOT NULL DEFAULT 30
)
"""


def _old_db(path, *, with_hash=True):
    db = sqlite3.connect(path)
    db.execute(OLD_SCHEMA)
    db.execute(
        "INSERT INTO clients (id, name, api_key, client_secret, api_key_hash, client_secret_hash,"
        " description, created_at, scopes, rate_limit) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("c1", "client-a", "ws_plain", "secret", "hash-abc" if with_hash else "",
         "secret-hash", "client historique", 1_700_000_000.0, '["read"]', 30),
    )
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    db = tmp_path / "threads.db"
    _old_db(db)
    monkeypatch.setenv("THREADS_DB_PATH", str(db))
    monkeypatch.setattr(registry, "STATE_PATH", tmp_path / "schema_version.json")
    return db


def _columns(db):
    con = sqlite3.connect(db)
    try:
        return [row[1] for row in con.execute("PRAGMA table_info(clients)")]
    finally:
        con.close()


def _row(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        return dict(con.execute("SELECT * FROM clients WHERE id='c1'").fetchone())
    finally:
        con.close()


def test_upgrade_drops_plaintext_and_adds_plan(isolated):
    from infra import db as infra_db

    infra_db.dispose()
    applied = registry.run_pending()
    infra_db.dispose()

    assert applied == [2, 3, 4]
    columns = _columns(isolated)
    assert "api_key" not in columns and "client_secret" not in columns
    assert "plan" in columns
    assert "allowed_plugins" in columns
    assert "allowed_tools" in columns
    row = _row(isolated)
    assert row["name"] == "client-a"
    assert row["api_key_hash"] == "hash-abc"
    assert row["description"] == "client historique"
    # Aucun nom de client en dur : le plan par défaut est basic et le
    # rate_limit existant n'est pas réécrit au démarrage.
    assert row["plan"] == "basic"
    assert row["rate_limit"] == 30
    assert json.loads((isolated.parent / "schema_version.json").read_text())["versions"] == [2, 3, 4]


def test_upgrade_is_idempotent(isolated):
    registry.run_pending()
    before = _row(isolated)

    assert registry.run_pending() == []
    assert _row(isolated) == before


def test_upgrade_refuses_to_drop_keys_without_hash(tmp_path, monkeypatch):
    db = tmp_path / "threads-nohash.db"
    _old_db(db, with_hash=False)
    monkeypatch.setenv("THREADS_DB_PATH", str(db))
    monkeypatch.setattr(registry, "STATE_PATH", tmp_path / "schema_version.json")

    with pytest.raises(RuntimeError):
        registry.run_pending()

    assert "api_key" in _columns(db)
    assert registry.applied() == set()
