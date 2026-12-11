#!/usr/bin/env python3
"""
Verification fonctionnelle des sources de recherche.

`--plan`  : liste les sources a tester, sans reseau (sur, hors ligne)
`--live`  : appelle chaque source sur des requetes canari et affiche un tableau
`--json`  : sortie JSON exploitable par un monitoring
`--min-ok`: nombre minimal de sources productives pour un code de sortie 0

Exemples :
    python scripts/check_sources.py --plan
    python scripts/check_sources.py --live --min-ok 6
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    print("python-dotenv absent : variables d'environnement non chargees", file=sys.stderr)

CANARY_QUERIES = (
    "fortigate vlan configuration",
    "react hooks documentation",
    "dernieres actualites intelligence artificielle",
)


def build_plan() -> list[str]:
    from sources import SOURCES
    from sources.registry import REGISTRY
    from sources.router import _has_valid_key

    disabled = {
        item.strip()
        for item in (os.getenv("DISABLED_SOURCES", "") or "").split(",")
        if item.strip()
    }
    plan: list[str] = []
    for tool in sorted(REGISTRY):
        name = tool[:-7] if tool.endswith("_search") else tool
        if name not in SOURCES or name in disabled:
            continue
        if not _has_valid_key(tool):
            continue
        plan.append(tool)
    return plan


def run_check(tool: str, query: str, timeout: float = 20.0) -> dict:
    from sources import get_source
    from sources._base import classify_error, validate_results

    started = time.perf_counter()
    try:
        func = get_source(tool[:-7] if tool.endswith("_search") else tool)
        rows = validate_results(func(query=query, max_results=3))
        return {
            "tool": tool,
            "ok": bool(rows),
            "count": len(rows),
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "error": None,
        }
    except Exception as exc:
        return {
            "tool": tool,
            "ok": False,
            "count": 0,
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "error": f"{classify_error(exc)}: {type(exc).__name__}: {str(exc)[:80]}",
        }


def summarize(results: list[dict], min_ok: int) -> dict:
    working = [r for r in results if r.get("ok") and r.get("count", 0) > 0]
    failing = [r for r in results if r.get("error")]
    empty = [r for r in results if not r.get("ok") and not r.get("error")]
    return {
        "checked": len(results),
        "working": len(working),
        "empty": len(empty),
        "failing": len(failing),
        "min_ok": min_ok,
        "ok": len(working) >= min_ok,
        "results": results,
    }


def _print_table(summary: dict) -> None:
    print(f"{'source':30s} {'etat':10s} {'res':>4s} {'ms':>8s}  detail")
    for row in summary["results"]:
        state = "OK" if row["ok"] else ("VIDE" if not row["error"] else "ERREUR")
        print(f"{row['tool']:30s} {state:10s} {row['count']:4d} {row['ms']:8.1f}  {row['error'] or ''}")
    print(
        f"\n{summary['working']}/{summary['checked']} sources productives "
        f"(minimum requis : {summary['min_ok']}) -> {'OK' if summary['ok'] else 'ECHEC'}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifie les sources de recherche")
    parser.add_argument("--plan", action="store_true", help="liste les sources sans appel reseau")
    parser.add_argument("--live", action="store_true", help="execute les appels reels")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--min-ok", type=int, default=6, help="sources productives minimales")
    parser.add_argument("--query", default=CANARY_QUERIES[0], help="requete canari")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args(argv)

    plan = build_plan()
    if args.plan or not args.live:
        print(f"{len(plan)} sources a verifier :")
        for tool in plan:
            print(f"  - {tool}")
        print("\nRelancer avec --live pour executer les appels.")
        return 0

    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(run_check, tool, args.query, args.timeout): tool for tool in plan}
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda row: (not row["ok"], row["tool"]))
    summary = summarize(results, args.min_ok)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_table(summary)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
