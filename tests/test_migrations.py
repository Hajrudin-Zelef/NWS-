"""Registre de migrations : ordre, idempotence, état corrompu."""

from __future__ import annotations

import json

import pytest

from migrations import registry


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    path = tmp_path / "schema_version.json"
    monkeypatch.setattr(registry, "STATE_PATH", path)
    return path


def test_registry_lists_known_migrations():
    assert [item["version"] for item in registry.MIGRATIONS] == [2, 3, 4]
    for item in registry.MIGRATIONS:
        assert (registry.ROOT / "migrations" / item["file"]).is_file()


def test_pending_then_mark_is_idempotent():
    assert registry.applied() == set()
    assert [item["version"] for item in registry.pending()] == [2, 3, 4]

    registry.mark(2)
    assert registry.applied() == {2}
    assert [item["version"] for item in registry.pending()] == [3, 4]

    registry.mark(2)
    assert registry.applied() == {2}

    registry.mark(3)
    assert [item["version"] for item in registry.pending()] == [4]

    registry.mark(4)
    assert registry.pending() == []


def test_corrupt_state_is_treated_as_empty(state):
    state.write_text("pas du json", encoding="utf-8")
    assert registry.applied() == set()
    assert len(registry.pending()) == 3


def test_state_file_is_human_readable(state):
    registry.mark(2)
    payload = json.loads(state.read_text(encoding="utf-8"))
    assert payload["versions"] == [2]


def test_migration_004_adds_columns_and_scopes(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect, text

    import infra.db

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE clients (id TEXT PRIMARY KEY, scopes TEXT NOT NULL DEFAULT '[]')")
        )
        conn.execute(
            text("INSERT INTO clients (id, scopes) VALUES ('c1', :scopes)"),
            {"scopes": '["read"]'},
        )

    monkeypatch.setattr(infra.db, "get_engine", lambda url=None: engine)
    module = registry._load_module(
        {
            "version": 4,
            "file": "004_client_plugin_permissions.py",
            "func": "migrate_004_client_plugin_permissions",
        }
    )
    module.migrate_004_client_plugin_permissions()
    module.migrate_004_client_plugin_permissions()  # idempotente

    columns = {column["name"] for column in inspect(engine).get_columns("clients")}
    assert {"allowed_plugins", "allowed_tools"} <= columns

    with engine.connect() as conn:
        raw = conn.execute(text("SELECT scopes FROM clients WHERE id = 'c1'")).fetchone()[0]
    scopes = json.loads(raw)
    assert scopes.count("connector:read") == 1
    assert scopes.count("mcp:tools") == 1


def test_migration_004_defers_to_alembic_when_versioned(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect, text

    import infra.db

    engine = create_engine(f"sqlite:///{tmp_path / 'alembic.db'}")
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE clients (id TEXT PRIMARY KEY, scopes TEXT NOT NULL DEFAULT '[]')")
        )
        conn.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        )
        conn.execute(
            text("INSERT INTO alembic_version (version_num) VALUES ('9a1b2c3d4e5f')")
        )

    monkeypatch.setattr(infra.db, "get_engine", lambda url=None: engine)
    module = registry._load_module(
        {
            "version": 4,
            "file": "004_client_plugin_permissions.py",
            "func": "migrate_004_client_plugin_permissions",
        }
    )
    module.migrate_004_client_plugin_permissions()

    columns = {column["name"] for column in inspect(engine).get_columns("clients")}
    assert "allowed_plugins" not in columns
    assert "allowed_tools" not in columns
