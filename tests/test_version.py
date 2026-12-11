"""Version exposée par /health et cohérente avec le fichier VERSION."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.logging_setup import RequestContextMiddleware
from core.version import commit, version
from routes import api as api_module

ROOT = Path(__file__).resolve().parent.parent


def test_version_matches_the_version_file():
    expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version() == expected
    assert version()


def test_commit_is_empty_without_build_variable(monkeypatch):
    monkeypatch.delenv("GIT_COMMIT", raising=False)
    assert commit() == ""


def test_health_exposes_version_and_commit(monkeypatch):
    monkeypatch.setenv("GIT_COMMIT", "abcdef1234567890")
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_module.router)

    body = TestClient(app).get("/health").json()

    assert body["status"] == "ok"
    assert body["version"] == version()
    assert body["commit"] == "abcdef123456"
