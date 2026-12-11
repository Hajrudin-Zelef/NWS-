#!/usr/bin/env python3
"""Exporte le corpus vers un depot versionne.

Exemples :
  python scripts/corpus_repo_export.py --source /corpus --dry-run
  python scripts/corpus_repo_export.py --source /corpus --out /tmp/corpus-repo --version v2026-11-18
  python scripts/corpus_repo_export.py --source /corpus --out repo --force

Puis, cote utilisateur : `git init`, `git add`, `git commit`, tag, push.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sources import corpus_export


def main() -> int:
    parser = argparse.ArgumentParser(description="Export deterministe du corpus")
    parser.add_argument("--source", default=os.getenv("CORPUS_DIR", ""), help="dossier du corpus")
    parser.add_argument("--out", default="", help="destination (depot)")
    parser.add_argument("--version", default="", help="tag/version a ecrire dans VERSION")
    parser.add_argument("--dry-run", action="store_true", help="n'ecrit rien")
    parser.add_argument("--force", action="store_true", help="ecrase une destination non vide")
    parser.add_argument("--effective", action="store_true", help="vue effective (overlay applique, tombstones exclus)")
    parser.add_argument("--overlay", default=os.getenv("CORPUS_OVERLAY_DIR", ""), help="couche overlay")
    args = parser.parse_args()

    if not args.source:
        parser.error("--source (ou CORPUS_DIR) est requis")
    source = Path(args.source)
    if args.effective:
        from sources import corpus as corpus_mod
        corpus_mod.CORPUS_DIR = source
        if args.overlay:
            corpus_mod.CORPUS_OVERLAY_DIR = Path(args.overlay)
    try:
        if args.dry_run:
            result = corpus_export.dry_run_effective() if args.effective else corpus_export.dry_run(source)
        else:
            if not args.out:
                parser.error("--out est requis sans --dry-run")
            if args.effective:
                result = corpus_export.export_effective(Path(args.out), args.version or None, args.force)
            else:
                result = corpus_export.export(source, Path(args.out), args.version or None, args.force)
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
