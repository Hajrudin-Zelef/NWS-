"""Documentation client publique : /guides sans session admin."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.docs_public import router

ROOT = Path(__file__).resolve().parent.parent


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_guides_index_is_public():
    response = _client().get("/guides")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Documentation" in response.text


def test_guide_file_is_public():
    response = _client().get("/guides/file/README.md")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.text.strip()


def test_unknown_and_non_markdown_documents_are_rejected():
    client = _client()
    assert client.get("/guides/file/ABSENT.md").status_code == 404
    assert client.get("/guides/file/server.py").status_code == 404


def test_path_traversal_is_rejected():
    response = _client().get("/guides/file/..%2Fserver.py")
    assert response.status_code in (400, 404)


def test_docs_page_uses_the_public_base():
    html = (ROOT / "admin" / "docs.html").read_text(encoding="utf-8")
    assert "/guides/file/" in html
    assert "DOC_BASE" in html
