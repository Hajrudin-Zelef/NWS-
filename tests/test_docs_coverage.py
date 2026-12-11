"""
Garde-fou : la documentation couvre chaque fichier et reste synchronisee.

Les generateurs sont executes en `--check` dans un sous-processus.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# `docs/` est privé et gitignoré : absent d'un clone/CI. Les générateurs
# `--check` ne sont exécutés que si la doc a été générée localement.
pytestmark = pytest.mark.skipif(
    not (ROOT / "docs" / "MANIFEST.json").is_file(),
    reason="docs/ privé non généré (gen_docs.py --write)",
)


def _run(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), "--check"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_docs_cover_every_source():
    result = _run("gen_docs.py")
    assert result.returncode == 0, result.stdout + result.stderr


def test_configuration_doc_is_in_sync():
    result = _run("gen_config_docs.py")
    assert result.returncode == 0, result.stdout + result.stderr


def test_api_doc_is_in_sync():
    result = _run("gen_api_docs.py")
    assert result.returncode == 0, result.stdout + result.stderr
