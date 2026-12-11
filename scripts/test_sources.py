#!/usr/bin/env python3
"""
Teste chaque source de recherche une par une et rapporte son etat.

Pour chaque source du registre `sources.SOURCES`, charge la fonction via
`sources.get_source` (lazy) et execute une recherche test avec un timeout
(individuel) pour eviter les blocages (SearXNG/YaCy injoignables, etc.).

Statuts possibles :
  OK          -> >= 1 resultat retourne
  EMPTY       -> 0 resultat, sans erreur
  NO_KEY      -> cle API manquante (RuntimeError "non definie/configure")
  AUTH        -> HTTP 401/403 (cle refusee)
  NETWORK     -> erreur de connexion / timeout reseau
  MISSING_DEP -> module Python requis non installe
  TIMEOUT     -> la source n'a pas repondu dans le delai
  ERROR       -> autre exception (message capture)

Usage :
  python scripts/test_sources.py
  python scripts/test_sources.py --only tavily
  python scripts/test_sources.py --query "intelligence artificielle" --timeout 30
"""

import argparse
import concurrent.futures
import datetime
import importlib
import os
import sys
import traceback

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PLACEHOLDER_VALUES = {"", "***", "your-key-here", "test", "placeholder"}

# Mapping source -> variable d'env requise (miroir de sources.router)
try:
    from sources.router import _SOURCE_API_KEYS as _ROUTER_KEYS
except Exception:
    _ROUTER_KEYS = {}

# Cas particuliers non couverts par le routeur
_SPECIAL_KEYS: dict = {
}


def _key_status(source_name: str):
    """Retourne (present: bool, placeholder: bool, info: str)."""
    env_var = _ROUTER_KEYS.get(f"{source_name}_search")
    if env_var:
        val = os.getenv(env_var, "")
        placeholder = val.strip().lower() in PLACEHOLDER_VALUES or "test" in val.lower()
        return bool(val), placeholder, f"{env_var}={'<set>' if val else '<empty>'}"
    if source_name in _SPECIAL_KEYS:
        var, loc = _SPECIAL_KEYS[source_name]
        if loc == "settings":
            try:
                from core.settings import _get_setting
                val = _get_setting("api_keys", var, "") or ""
            except Exception:
                val = ""
        else:
            val = os.getenv(var, "")
        placeholder = val.strip().lower() in PLACEHOLDER_VALUES or "test" in val.lower()
        return bool(val), placeholder, f"{var}({loc})={'<set>' if val else '<empty>'}"
    return True, False, "pas de cle requise"


def _classify_exception(exc: Exception):
    import requests

    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        return "MISSING_DEP", f"module manquant: {exc}"
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        if any(k in msg for k in ("non definie", "non configur", "clé", "cle", "key", "token", "api_key")):
            return "NO_KEY", str(exc)
        return "ERROR", str(exc)
    if isinstance(exc, requests.HTTPError):
        resp = getattr(exc, "response", None)
        status = getattr(resp, "status_code", None)
        if status in (401, 403):
            return "AUTH", f"HTTP {status}"
        return "ERROR", f"HTTP {status}"
    net_types = (requests.ConnectionError, requests.Timeout, ConnectionError, TimeoutError)
    try:
        import socket
        net_types = net_types + (socket.timeout,)
    except Exception:
        pass
    try:
        import aiohttp
        net_types = net_types + (aiohttp.ClientError,)
    except Exception:
        pass
    if isinstance(exc, net_types):
        return "NETWORK", str(exc)[:200]
    return "ERROR", f"{type(exc).__name__}: {exc}"


def _call_source(func, query):
    try:
        return func(query=query, max_results=3)
    except TypeError:
        return func(query=query)


def run_source(name: str, query: str, timeout: int):
    try:
        from sources import get_source
        func = get_source(name)
    except Exception as e:
        return _classify_exception(e), None

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(_call_source, func, query)
        try:
            results = fut.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            return ("TIMEOUT", f"aucune reponse en > {timeout}s"), None
        except Exception as e:
            return _classify_exception(e), None

    if isinstance(results, list) and len(results) > 0:
        sample = results[0].get("url") or results[0].get("link") or ""
        return ("OK", f"{len(results)} resultat(s)"), sample
    return ("EMPTY", "0 resultat"), None


def main():
    parser = argparse.ArgumentParser(description="Teste les sources de recherche une par une.")
    parser.add_argument("--only", help="Teste une seule source (ex: tavily).")
    parser.add_argument("--query", default="python", help="Requete de test.")
    parser.add_argument("--timeout", type=int, default=25, help="Timeout par source (s).")
    parser.add_argument("--report", default="data/sources_test_report.md",
                        help="Chemin du rapport Markdown.")
    args = parser.parse_args()

    from sources import SOURCES

    names = list(SOURCES.keys())
    if args.only:
        if args.only not in SOURCES:
            print(f"Source inconnue : {args.only}. Disponibles : {', '.join(names)}")
            sys.exit(1)
        names = [args.only]

    print(f"\n=== Test des sources ({len(names)}) | query={args.query!r} | timeout={args.timeout}s ===\n")

    records = []
    for name in names:
        present, placeholder, key_info = _key_status(name)
        key_flag = ""
        if not present:
            key_flag = " [CLE MANQUANTE]"
        elif placeholder:
            key_flag = " [CLE PLACEHOLDER?]"

        (status, detail), sample = run_source(name, args.query, args.timeout)

        # Une cle placeholder mais statut OK -> on avertit quand meme
        if placeholder and status == "OK":
            status = "OK*"
            detail += " (cle semble placeholder mais reponse recue)"

        line = f"[{status:>9}] {name:<18} {detail}{key_flag}"
        print(line)
        if sample:
            print(f"            -> {sample}")

        records.append({
            "name": name,
            "status": status,
            "detail": detail,
            "key": key_info,
        })

    # Resume
    counts = {}
    for r in records:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("\n=== Resume ===")
    for st in sorted(counts, key=lambda k: (-counts[k], k)):
        print(f"  {st:<10}: {counts[st]}")
    ok_like = counts.get("OK", 0) + counts.get("OK*", 0)
    print(f"  -> {ok_like}/{len(records)} source(s) fonctionnelle(s)")

    # Rapport Markdown
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        f"# Rapport de test des sources",
        "",
        f"- Date : {now}",
        f"- Requete test : `{args.query}`",
        f"- Timeout par source : {args.timeout}s",
        f"- Python : {sys.version.split()[0]}",
        "",
        "## Resume",
        "",
        "| Statut | Nombre |",
        "|--------|--------|",
    ]
    for st in sorted(counts, key=lambda k: (-counts[k], k)):
        lines.append(f"| {st} | {counts[st]} |")
    lines += ["", "## Detail par source", "", "| Source | Statut | Detail | Cle |",
              "|--------|--------|--------|-----|"]
    for r in records:
        lines.append(f"| {r['name']} | {r['status']} | {r['detail']} | {r['key']} |")
    lines.append("")
    with open(args.report, "w") as f:
        f.write("\n".join(lines))
    print(f"\nRapport ecrit : {args.report}")


if __name__ == "__main__":
    main()
