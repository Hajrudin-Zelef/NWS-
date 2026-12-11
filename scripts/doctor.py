#!/usr/bin/env python3
"""Diagnostic de l'installation. Usage : scripts/doctor.py [--json] [--root DIR]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import doctor  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnostic WebSearch Agent")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--root", default=str(ROOT), help="racine de l'installation")
    args = parser.parse_args()

    checks = doctor.run(Path(args.root))
    print(doctor.report(checks, as_json=args.json))
    return doctor.exit_code(checks)


if __name__ == "__main__":
    raise SystemExit(main())
