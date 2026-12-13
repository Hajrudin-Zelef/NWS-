"""Restrictions par app : permissions de plug-ins persistees."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clients


def test_new_client_has_no_plugin_access():
    created = clients.create_client("perm-default")
    try:
        assert created["allowed_plugins"] == []
        assert created["allowed_tools"] == []
        assert "connector:read" not in created["scopes"]
        assert "mcp:tools" not in created["scopes"]
    finally:
        clients.delete_client(created["id"])


def test_restrictions_roundtrip_keeps_unspecified_fields():
    created = clients.create_client("perm-roundtrip")
    try:
        updated = clients.update_client_restrictions(
            created["id"],
            allowed_models=[],
            allowed_sources=[],
            allowed_plugins=["github", "mcp-remote"],
            allowed_tools=["mcp-remote:echo"],
        )
        assert updated["allowed_plugins"] == ["github", "mcp-remote"]
        assert updated["allowed_tools"] == ["mcp-remote:echo"]

        # None = laisser inchange (compatibilite route existante).
        updated = clients.update_client_restrictions(
            created["id"], allowed_models=["modele-a"]
        )
        assert updated["allowed_models"] == ["modele-a"]
        assert updated["allowed_plugins"] == ["github", "mcp-remote"]
    finally:
        clients.delete_client(created["id"])
