#!/usr/bin/env python3
"""Génère la liste des composants tiers (THIRD_PARTY.md).

Usage :
    scripts/licenses.py            # affiche
    scripts/licenses.py --write    # écrit THIRD_PARTY.md
"""

from __future__ import annotations

import argparse
import importlib.metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "THIRD_PARTY.md"


def _license(meta) -> str:
    value = (meta.get("License-Expression") or meta.get("License") or "").strip()
    if value and "\n" not in value and len(value) <= 80:
        return value
    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith("License ::"):
            return classifier.split("::")[-1].strip()
    return "non précisée"


def collect() -> list[dict]:
    rows: dict[str, dict] = {}
    for dist in importlib.metadata.distributions():
        meta = dist.metadata
        name = (meta.get("Name") or "").strip()
        if not name or name.lower() == "websearch-agent":
            continue
        rows[name.lower()] = {
            "name": name,
            "version": dist.version or "",
            "license": _license(meta),
            "home": (meta.get("Home-page") or "").strip(),
        }
    return sorted(rows.values(), key=lambda row: row["name"].lower())


def render(rows: list[dict]) -> str:
    lines = [
        "# Composants tiers",
        "",
        "Ce logiciel utilise les paquets open source suivants. Les textes de licence",
        "d'origine restent la propriété de leurs auteurs.",
        "",
        "| Paquet | Version | Licence |",
        "|---|---|---|",
    ]
    for row in rows:
        name = str(row["name"]).replace("|", "\\|")
        version = str(row["version"]).replace("|", "\\|")
        license_name = str(row["license"]).replace("|", "\\|")
        lines.append(f"| {name} | {version} | {license_name} |")
    lines += [
        "",
        "---",
        "",
        "Généré par `scripts/licenses.py --write`. Ne pas éditer à la main.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Notices des composants tiers")
    parser.add_argument("--write", action="store_true", help="écrit THIRD_PARTY.md")
    args = parser.parse_args()

    markdown = render(collect())
    if args.write:
        TARGET.write_text(markdown, encoding="utf-8")
        print(f"écrit : {TARGET}")
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
