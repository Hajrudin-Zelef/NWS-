"""Connecteurs sortants : validation, SSRF, absence de secret."""

from __future__ import annotations

import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.connectors import ConnectorError, search_connector, test_connector as check_connector


def _run(coro):
    return asyncio.run(coro)


def test_notion_requires_key():
    result = _run(check_connector("notion", {}, ""))
    assert result["ok"] is False
    assert "requis" in result["message"].lower()


def test_github_requires_key():
    result = _run(check_connector("github", {}, ""))
    assert result["ok"] is False


def test_webhook_rejects_loopback():
    result = _run(check_connector("n8n", {"base_url": "http://127.0.0.1/hook"}, ""))
    assert result["ok"] is False
    assert "ssrf" in result["message"].lower()


def test_webhook_accepts_public_url():
    result = _run(check_connector("zapier", {"base_url": "https://example.com/hook"}, ""))
    assert result["ok"] is True


def test_unknown_connector_is_refused():
    result = _run(check_connector("inconnu", {}, ""))
    assert result["ok"] is False


def test_search_requires_key():
    with pytest.raises(ConnectorError):
        _run(search_connector("notion", "test", {}, ""))


def test_search_unknown_connector():
    with pytest.raises(ConnectorError):
        _run(search_connector("inconnu", "test", {}, ""))


def test_productivity_connectors_require_tokens():
    for connector in ("google-drive", "gmail"):
        result = _run(check_connector(connector, {}, ""))
        assert result["ok"] is False
        assert "requis" in result["message"].lower()


def test_data_connectors_require_dsn():
    for connector in ("postgresql", "mysql", "redis"):
        result = _run(check_connector(connector, {}, ""))
        assert result["ok"] is False


def test_sqlite_connector_accepts_file(tmp_path):
    result = _run(check_connector("sqlite", {"base_url": str(tmp_path / "test.db")}, ""))
    assert result["ok"] is True


def test_elasticsearch_and_qdrant_require_url():
    for connector in ("elasticsearch", "qdrant"):
        result = _run(check_connector(connector, {}, ""))
        assert result["ok"] is False


def test_s3_requires_endpoint_and_keys():
    result = _run(check_connector("s3", {}, ""))
    assert result["ok"] is False
