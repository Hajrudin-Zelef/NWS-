"""P3 — profondeur des connecteurs : OAuth refresh, SQL, Redis, S3, Qdrant."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import connectors
from core.connectors import (
    ConnectorError,
    _query_redis,
    _s3_search,
    search_connector,
    test_connector as check_connector,
)


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _clear_google_cache(monkeypatch):
    monkeypatch.setattr(connectors, "_GOOGLE_TOKEN_CACHE", {})


def test_google_drive_uses_refresh_token(monkeypatch):
    calls = []

    async def fake_request(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/token"):
            return 200, json.dumps({"access_token": "fresh-token", "expires_in": 3600})
        return 200, json.dumps({"user": {"email": "user@example.com"}})

    secrets = {"client_secret": "client-secret", "refresh_token": "refresh-token"}
    monkeypatch.setattr(connectors, "_request", fake_request)
    monkeypatch.setattr(connectors, "_secret", lambda plugin_id, field: secrets.get(field, ""))

    result = _run(check_connector("google-drive", {"client_id": "client-id"}, "old-token"))

    assert result["ok"] is True
    assert calls[0][0] == "https://oauth2.googleapis.com/token"
    assert calls[0][1]["data"]["grant_type"] == "refresh_token"
    assert calls[1][1]["headers"]["Authorization"] == "Bearer fresh-token"


def test_google_refresh_requires_client_secret(monkeypatch):
    monkeypatch.setattr(
        connectors,
        "_secret",
        lambda plugin_id, field: "refresh-token" if field == "refresh_token" else "",
    )
    result = _run(check_connector("gmail", {"client_id": "client-id"}, ""))
    assert result["ok"] is False
    assert "client_secret" in result["message"]


def test_sqlite_read_query_is_limited(tmp_path):
    db = tmp_path / "data.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE people (name TEXT, age INTEGER)")
    conn.executemany(
        "INSERT INTO people VALUES (?, ?)",
        [("Alice", 30), ("Bob", 40), ("Carol", 50)],
    )
    conn.commit()
    conn.close()

    result = _run(
        search_connector(
            "sqlite",
            "SELECT name, age FROM people ORDER BY age",
            {"base_url": str(db)},
            "",
            2,
        )
    )
    assert result["columns"] == ["name", "age"]
    assert [row["name"] for row in result["results"]] == ["Alice", "Bob"]


def test_sql_write_is_refused(tmp_path):
    db = tmp_path / "data.db"
    sqlite3.connect(db).close()
    with pytest.raises(ConnectorError):
        _run(search_connector("sqlite", "DELETE FROM people", {"base_url": str(db)}, "", 5))
    with pytest.raises(ConnectorError):
        _run(
            search_connector(
                "sqlite", "SELECT 1; DROP TABLE people", {"base_url": str(db)}, "", 5
            )
        )


def test_postgres_read_dispatch(monkeypatch):
    monkeypatch.setattr(
        connectors,
        "_query_postgres",
        lambda dsn, query, limit: {
            "connector": "postgresql",
            "query": query,
            "columns": ["ok"],
            "results": [{"ok": 1}],
        },
    )
    result = _run(
        search_connector("postgresql", "SELECT 1 AS ok", {}, "postgresql://u:p@h/db", 5)
    )
    assert result["results"] == [{"ok": 1}]


def test_redis_read_query(monkeypatch):
    class FakeRedis:
        def scan_iter(self, match, count):
            yield b"user:1"

        def type(self, key):
            return b"string"

        def get(self, key):
            return b"Alice"

        def close(self):
            return None

    fake_module = SimpleNamespace(from_url=lambda *args, **kwargs: FakeRedis())
    monkeypatch.setitem(sys.modules, "redis", fake_module)

    result = _query_redis("redis://localhost:6379/0", "user", 5)
    assert result["results"][0]["key"] == "user:1"
    assert result["results"][0]["value"] == "Alice"


def test_s3_lists_objects(monkeypatch):
    class FakeS3:
        def list_objects_v2(self, Bucket, Prefix, MaxKeys):
            assert Bucket == "bucket"
            assert Prefix == "docs/"
            return {
                "Contents": [
                    {"Key": "docs/a.txt", "Size": 12, "LastModified": "2026-01-01"},
                    {"Key": "docs/b.txt", "Size": 24, "LastModified": "2026-01-02"},
                ]
            }

    fake_boto = SimpleNamespace(client=lambda *args, **kwargs: FakeS3())
    monkeypatch.setitem(sys.modules, "boto3", fake_boto)

    result = _s3_search(
        "https://s3.example.com", "access", "secret", {"bucket": "bucket"}, "docs/", 5
    )
    assert [item["key"] for item in result["results"]] == ["docs/a.txt", "docs/b.txt"]


def test_qdrant_scroll_filters_payload(monkeypatch):
    async def fake_request(url, **kwargs):
        assert "/collections/docs/points/scroll" in url
        return 200, json.dumps(
            {
                "result": {
                    "points": [
                        {"id": 1, "payload": {"text": "needle in haystack"}},
                        {"id": 2, "payload": {"text": "something else"}},
                    ]
                }
            }
        )

    monkeypatch.setattr(connectors, "_request", fake_request)

    result = _run(
        search_connector(
            "qdrant",
            "needle",
            {"base_url": "https://qdrant.example.com", "collection": "docs"},
            "key",
            5,
        )
    )
    assert [item["id"] for item in result["results"]] == [1]
