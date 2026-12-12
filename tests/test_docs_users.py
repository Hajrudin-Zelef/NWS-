"""Garde-fous de la documentation publique `docs-users/`."""

import asyncio
import re
from pathlib import Path

import pytest
from fastapi import HTTPException

from routes.admin import docs_file

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs-users"
DOCS_PAGE = ROOT / "admin" / "docs.html"
README = DOCS_DIR / "README.md"


def test_docs_file_serves_markdown():
    response = asyncio.run(docs_file("README.md"))
    assert response.path == DOCS_DIR / "README.md"
    assert "markdown" in response.media_type


@pytest.mark.parametrize("name", ["../README.md", "/etc/passwd", "README.txt", "missing.md"])
def test_docs_file_rejects_invalid_paths(name):
    with pytest.raises(HTTPException):
        asyncio.run(docs_file(name))


def test_every_public_doc_is_listed_on_docs_page():
    html = DOCS_PAGE.read_text(encoding="utf-8")
    missing = sorted(
        path.name
        for path in DOCS_DIR.glob("*.md")
        if f'"{path.name}"' not in html
    )
    assert not missing, f"Documents absents de admin/docs.html: {missing}"


def test_every_public_doc_is_linked_from_readme():
    readme = README.read_text(encoding="utf-8")
    missing = sorted(
        path.name
        for path in DOCS_DIR.glob("*.md")
        if path != README and f"({path.name})" not in readme and f"(./{path.name})" not in readme
    )
    assert not missing, f"Documents absents de l'index README: {missing}"


def test_public_docs_do_not_contain_obvious_secrets():
    patterns = [
        re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
        re.compile(r"ghp_[A-Za-z0-9]{20,}"),
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(r"/home/[A-Za-z0-9_-]+/"),
    ]
    hits = []
    for path in DOCS_DIR.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            if pattern.search(text):
                hits.append(path.name)
                break
    assert not hits, f"Secrets ou chemins internes probables: {hits}"


def test_docs_page_rewrites_markdown_links():
    html = DOCS_PAGE.read_text(encoding="utf-8")
    assert "DOC_BY_FILE" in html
    assert "function rewriteDocLinks" in html
    assert "function addHeadingIds" in html
    assert "&a=" in html


def test_public_files_have_no_personal_github_urls():
    paths = [
        DOCS_DIR,
        ROOT / "README.md",
        ROOT / "install.sh",
        ROOT / "EULA.md",
        ROOT / "scripts" / "publish.sh",
        ROOT / "sources" / "research.py",
    ]
    offenders = []
    for path in paths:
        files = path.rglob("*") if path.is_dir() else [path]
        for file in files:
            if not file.is_file() or file.suffix not in (".md", ".sh", ".py"):
                continue
            if "Hajrudin-Zelef" in file.read_text(encoding="utf-8", errors="replace"):
                offenders.append(str(file.relative_to(ROOT)))
    assert not offenders, offenders
