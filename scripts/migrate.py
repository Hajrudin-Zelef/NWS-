#!/usr/bin/env python3
"""Applique les migrations en attente.

Usage :
    scripts/migrate.py             # applique
    scripts/migrate.py --status    # état courant
    scripts/migrate.py --status --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from migrations import registry  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrations WebSearch Agent")
    parser.add_argument("--status", action="store_true", help="affiche l'état sans appliquer")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    args = parser.parse_args()

    if args.status:
        payload = {
            "applied": sorted(registry.applied()),
            "pending": [item["version"] for item in registry.pending()],
        }
        if args.json:
            print(json.dumps(payload))
        else:
            print(f"appliquées : {payload['applied'] or 'aucune'}")
            print(f"en attente : {payload['pending'] or 'aucune'}")
        return 0

    done = registry.run_pending()
    if args.json:
        print(json.dumps({"applied_now": done, "applied": sorted(registry.applied())}))
    else:
        print(f"migrations appliquées : {done or 'aucune'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
