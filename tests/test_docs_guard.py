"""Garde-fous de couverture documentaire (scripts et fichiers légaux)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_script_is_listed_in_scripts_doc():
    doc = (ROOT / "docs-users" / "SCRIPTS.md").read_text(encoding="utf-8")
    internal = {"gen_docs.py", "gen_api_docs.py", "gen_config_docs.py", "refresh_docs.sh"}
    missing = sorted(
        path.name
        for path in (ROOT / "scripts").iterdir()
        if path.is_file() and path.suffix in (".py", ".sh")
        and path.name not in doc and path.name not in internal
    )
    assert not missing, f"Scripts absents de SCRIPTS.md: {missing}"


def test_legal_and_release_files_are_linked_from_readme():
    readme = (ROOT / "docs-users" / "README.md").read_text(encoding="utf-8")
    for name in ("LICENSE", "EULA.md", "THIRD_PARTY.md", "CHANGELOG.md"):
        assert name in readme, f"{name} n'est pas cité dans docs-users/README.md"


def test_docs_viewer_handles_mobile_tables_and_anchors():
    html = (ROOT / "admin" / "docs.html").read_text(encoding="utf-8")
    assert "table-wrap" in html
    assert "hr + h2" in html
    assert "wrapTables" in html
    assert "addHeadingIds" in html
    assert "rewriteDocLinks" in html
    assert "nws-doc-fix" in html


def test_docs_viewer_typography_is_readable():
    html = (ROOT / "admin" / "docs.html").read_text(encoding="utf-8")
    assert "nws-doc-typo" in html
    assert "max-width: 760px" in html
    assert "#doc-content p" in html
    assert "font-size: 16px" in html
    assert "#doc-content code { font-size: 14px; }" in html
    assert ".doc-nav-item { font-size: 15px; }" in html
