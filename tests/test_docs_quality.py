"""
Garde-fou : qualite des documents generes (sections remplies, index valide).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

# `docs/` est privé et gitignoré : absent d'un clone/CI. Le garde-fou ne
# s'exécute que sur un poste où la doc a été générée (`gen_docs.py --write`).
pytestmark = pytest.mark.skipif(
    not (DOCS / "MANIFEST.json").is_file(),
    reason="docs/ privé non généré (gen_docs.py --write)",
)
SECTIONS = (
    "## API publique",
    "## Dépendances",
    "## Données et effets de bord",
    "## Événements loggés",
    "## Tests associés",
    "## Points de vigilance",
)


def _manifest() -> dict:
    return json.loads((DOCS / "MANIFEST.json").read_text(encoding="utf-8"))


def test_every_generated_doc_has_filled_sections():
    problems: list[str] = []
    for source, doc in _manifest()["sources"].items():
        path = ROOT / doc
        if not path.is_file():
            problems.append(f"absent: {doc}")
            continue
        text = path.read_text(encoding="utf-8")
        for section in SECTIONS:
            if section not in text:
                problems.append(f"{doc}: section {section} absente")
                continue
            tail = text.split(section, 1)[1]
            body = tail.split("\n## ", 1)[0].strip()
            if not body:
                problems.append(f"{doc}: section {section} vide")
        if "TODO" in text:
            problems.append(f"{doc}: contient TODO")
    assert not problems, "\n".join(problems[:40])


def test_readme_links_resolve():
    readme = DOCS / "README.md"
    assert readme.is_file()
    text = readme.read_text(encoding="utf-8")
    missing: list[str] = []
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if link.startswith("http"):
            continue
        target = (DOCS / link).resolve()
        if not target.is_file():
            missing.append(link)
    assert not missing, "\n".join(missing)
