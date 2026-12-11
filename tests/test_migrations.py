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
    assert [item["version"] for item in registry.MIGRATIONS] == [2, 3]
    for item in registry.MIGRATIONS:
        assert (registry.ROOT / "migrations" / item["file"]).is_file()


def test_pending_then_mark_is_idempotent():
    assert registry.applied() == set()
    assert [item["version"] for item in registry.pending()] == [2, 3]

    registry.mark(2)
    assert registry.applied() == {2}
    assert [item["version"] for item in registry.pending()] == [3]

    registry.mark(2)
    assert registry.applied() == {2}

    registry.mark(3)
    assert registry.pending() == []


def test_corrupt_state_is_treated_as_empty(state):
    state.write_text("pas du json", encoding="utf-8")
    assert registry.applied() == set()
    assert len(registry.pending()) == 2


def test_state_file_is_human_readable(state):
    registry.mark(2)
    payload = json.loads(state.read_text(encoding="utf-8"))
    assert payload["versions"] == [2]
