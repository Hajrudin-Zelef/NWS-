#!/usr/bin/env python3
"""Genere la reference de configuration dans `docs/00-architecture/configuration.md`.

Sources : `.env.example` et les blocs `environment:` des fichiers compose.
`--check` echoue si la documentation n'est plus a jour.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "00-architecture" / "configuration.md"
ENV_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=")
COMPOSE_RE = re.compile(r"^\s*-\s*([A-Z][A-Z0-9_]*)=")
COMPOSE_DICT_RE = re.compile(r"^\s{6,}([A-Z][A-Z0-9_]*):\s*(.*)$")


def _env_rows() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    path = ROOT / ".env.example"
    if not path.is_file():
        return rows
    comments: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            text = stripped.lstrip("#").strip()
            if text:
                comments.append(text)
            continue
        match = ENV_RE.match(stripped)
        if match:
            key = match.group(1)
            default = stripped.split("=", 1)[1].strip()
            description = " ".join(comments) if comments else "Variable d'environnement."
            rows.append((key, default, description))
            comments = []
        elif not stripped:
            comments = []
    return rows


def _compose_rows() -> list[tuple[str, str, str]]:
    rows: dict[str, tuple[str, str, str]] = {}
    for name in ("docker-compose.yml", "docker-compose.override.yml"):
        path = ROOT / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            match = COMPOSE_RE.match(line) or COMPOSE_DICT_RE.match(line)
            if not match:
                continue
            key = match.group(1)
            value = match.group(2).strip() if match.lastindex and match.lastindex >= 2 else ""
            rows.setdefault(key, (key, value, f"Definie dans `{name}`."))
    return [rows[key] for key in sorted(rows)]


def _table(rows: list[tuple[str, str, str]]) -> list[str]:
    if not rows:
        return ["_Aucune variable._", ""]
    lines = ["| Variable | Valeur par defaut | Description |", "|---|---|---|"]
    for key, value, description in rows:
        safe = value.replace("|", "\\|")
        lines.append(f"| `{key}` | `{safe}` | {description.replace('|', '/')} |")
    lines.append("")
    return lines


def build() -> str:
    lines = [
        "# Configuration",
        "",
        "> Document généré par `scripts/gen_config_docs.py`. Ne pas éditer à la main.",
        "",
        "## Variables applicatives (`.env.example`)",
        "",
    ]
    lines.extend(_table(_env_rows()))
    lines.extend(["## Variables injectees par compose", ""])
    lines.extend(_table(_compose_rows()))
    lines.extend([
        "## Regles",
        "",
        "- Aucun secret ne doit etre commite : `.env` est ignore par git.",
        "- Les valeurs sensibles sont redigees dans les logs (`core/logging_setup.py`).",
        "- Toute nouvelle variable doit etre ajoutee a `.env.example` puis ce document regenere.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Documentation de configuration")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = build()
    if args.check:
        if not TARGET.is_file():
            print(f"absent: {TARGET.relative_to(ROOT)}")
            return 1
        if TARGET.read_text(encoding="utf-8") != expected:
            print(f"desynchronise: {TARGET.relative_to(ROOT)} (relancer --write)")
            return 1
        print("OK — configuration a jour")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(expected, encoding="utf-8")
    print(f"ecrit {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
