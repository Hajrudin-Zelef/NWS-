#!/usr/bin/env python3
"""Exporte l'OpenAPI et un catalogue d'endpoints dans `docs/80-api/`.

`--check` echoue si les fichiers generes sont desynchronises.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "docs" / "80-api"
OPENAPI = OUT_DIR / "openapi.json"
ENDPOINTS = OUT_DIR / "endpoints.md"


def _schema() -> dict:
    import server  # configure aussi la journalisation

    return server.app.openapi()


def build_openapi(schema: dict) -> str:
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_endpoints(schema: dict) -> str:
    rows: list[tuple[str, str, str, str]] = []
    for path, methods in sorted(schema.get("paths", {}).items()):
        for method, operation in sorted(methods.items()):
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            rows.append((
                method.upper(),
                path,
                operation.get("summary") or "",
                ", ".join(operation.get("tags") or []),
            ))
    lines = [
        "# Endpoints HTTP",
        "",
        "> Document généré par `scripts/gen_api_docs.py`. Ne pas éditer à la main.",
        "",
        f"{len(rows)} operations.",
        "",
        "| Methode | Chemin | Resume | Tags |",
        "|---|---|---|---|",
    ]
    for method, path, summary, tags in rows:
        lines.append(f"| {method} | `{path}` | {summary.replace('|', '/')} | {tags} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Documentation OpenAPI")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    schema = _schema()
    expected_openapi = build_openapi(schema)
    expected_endpoints = build_endpoints(schema)
    if args.check:
        problems = []
        if not OPENAPI.is_file() or OPENAPI.read_text(encoding="utf-8") != expected_openapi:
            problems.append("openapi.json desynchronise")
        if not ENDPOINTS.is_file() or ENDPOINTS.read_text(encoding="utf-8") != expected_endpoints:
            problems.append("endpoints.md desynchronise")
        if problems:
            print("; ".join(problems))
            return 1
        print("OK — API a jour")
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OPENAPI.write_text(expected_openapi, encoding="utf-8")
    ENDPOINTS.write_text(expected_endpoints, encoding="utf-8")
    print(f"ecrit {OPENAPI.relative_to(ROOT)} et {ENDPOINTS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
