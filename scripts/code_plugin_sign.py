#!/usr/bin/env python3
"""Outil de signature des plug-ins code NWS (v2).

Usage :
  python scripts/code_plugin_sign.py keygen
  python scripts/code_plugin_sign.py sign \
      --manifest manifest.json --code main.py --key private.key --out manifest.signed.json

La cle privee doit rester hors du depot et hors de l'image.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.code_plugins import code_hash, generate_keypair, sign_manifest  # noqa: E402


def _keygen() -> None:
    private, public = generate_keypair()
    print("CODE_PLUGIN_PUBLIC_KEY=" + public)
    print("# cle privee : conserver hors depot, ne jamais publier")
    print("CODE_PLUGIN_PRIVATE_KEY=" + private)


def _sign(args: argparse.Namespace) -> None:
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    code = Path(args.code).read_text(encoding="utf-8")
    manifest["code_sha256"] = code_hash(code)
    private = Path(args.key).read_text(encoding="utf-8").strip()
    if private.startswith("CODE_PLUGIN_PRIVATE_KEY="):
        private = private.split("=", 1)[1]
    signed = sign_manifest(manifest, private)
    Path(args.out).write_text(
        json.dumps(signed, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"manifeste signe: {args.out}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Signer un plug-in code NWS")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("keygen", help="Generer une paire de cles Ed25519")

    signer = sub.add_parser("sign", help="Signer un manifeste")
    signer.add_argument("--manifest", required=True)
    signer.add_argument("--code", required=True)
    signer.add_argument("--key", required=True)
    signer.add_argument("--out", default="manifest.signed.json")

    args = parser.parse_args()
    if args.command == "keygen":
        _keygen()
    else:
        _sign(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
