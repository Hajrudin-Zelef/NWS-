"""Hygiène de distribution : pas de chemins personnels ni d'infra en clair."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_PREFIXES = (
    "Plan Offline/",
    "tests/",
    ".github/",
    "admin/vendor/",
    "backup-20261118/",
)
EXCLUDED_FILES = {"sources/datasets_index.json", "scripts/publish.sh"}


def _tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True,
    )
    return [line for line in out.stdout.splitlines() if line]


def _shipped_texts():
    for name in _tracked():
        if name.startswith(EXCLUDED_PREFIXES) or name in EXCLUDED_FILES:
            continue
        path = ROOT / name
        try:
            yield name, path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue


def _deny_patterns() -> list[str]:
    """Motifs d'infra à ne pas publier (fichier local `.publish-deny` ou env)."""
    raw = os.getenv("PUBLISH_DENY", "")
    deny_file = ROOT / ".publish-deny"
    if deny_file.is_file():
        raw += "\n" + deny_file.read_text(encoding="utf-8", errors="ignore")
    return [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_release_archive_excludes_internal_material():
    rules = (ROOT / ".gitattributes").read_text(encoding="utf-8").replace('"', "")
    for entry in ("Plan Offline/**", ".github/**", "docker-compose.override.yml", "nginx.conf"):
        assert f"{entry} export-ignore" in rules, entry


def test_no_personal_home_path_in_shipped_files():
    offenders = [name for name, text in _shipped_texts() if "/home/" in text]
    assert not offenders, f"chemins personnels dans: {offenders}"


def test_no_lan_address_in_shipped_files():
    patterns = _deny_patterns()
    if not patterns:
        pytest.skip("pas de liste .publish-deny : contrôle infra ignoré")
    rx = re.compile("|".join(re.escape(p) for p in patterns))
    offenders = [name for name, text in _shipped_texts() if rx.search(text)]
    assert not offenders, f"motifs infra dans: {offenders}"


def test_admin_placeholders_are_generic():
    js = (ROOT / "admin" / "js" / "apikeys.js").read_text(encoding="utf-8")
    assert "/home/" not in js
    assert "~/.agent-reach/" in js


def test_nginx_is_untracked_but_an_example_ships():
    tracked = set(_tracked())
    assert "nginx.conf" not in tracked
    assert (ROOT / "nginx.conf.example").is_file()
    example = (ROOT / "nginx.conf.example").read_text(encoding="utf-8")
    assert "example.com" in example
