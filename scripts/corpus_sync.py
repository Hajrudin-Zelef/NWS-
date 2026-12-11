#!/usr/bin/env python3
"""Tire le corpus depuis son depot git puis reindexe (fail-open).

Exemples :
  python scripts/corpus_sync.py --repo /srv/corpus-repo
  python scripts/corpus_sync.py --repo repo --corpus /corpus --apply
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sources import corpus, corpus_sync


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronisation du corpus")
    parser.add_argument("--repo", required=True, help="depot git du corpus")
    parser.add_argument("--corpus", default=os.getenv("CORPUS_DIR", ""), help="base a mettre a jour")
    parser.add_argument("--apply", action="store_true", help="recopie le depot vers la base")
    parser.add_argument("--no-reindex", action="store_true", help="ne pas reindexer")
    args = parser.parse_args()

    reindex = None if args.no_reindex else (lambda **kwargs: corpus.build_index(**kwargs))
    result = corpus_sync.sync(
        Path(args.repo), Path(args.corpus or args.repo), apply=args.apply, reindex=reindex
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
