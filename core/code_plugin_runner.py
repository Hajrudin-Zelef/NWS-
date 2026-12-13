"""Runner de plug-in code : charge main.py et appelle run(input).

Execute en sous-processus avec `-I -S -B`, sans acces aux modules du projet.
"""

from __future__ import annotations

import importlib.util
import json
import sys


def _fail(message: str) -> None:
    json.dump({"ok": False, "error": message}, sys.stdout)
    sys.stdout.flush()


def main() -> None:
    if len(sys.argv) != 2:
        _fail("chemin du plug-in manquant")
        return
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:  # silent-ok: erreur renvoyee au parent
        _fail("entree JSON invalide")
        return

    spec = importlib.util.spec_from_file_location("code_plugin_main", sys.argv[1])
    if spec is None or spec.loader is None:
        _fail("impossible de charger le plug-in")
        return
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # silent-ok: erreur renvoyee au parent
        _fail(f"import: {type(exc).__name__}: {exc}")
        return

    runner = getattr(module, "run", None)
    if not callable(runner):
        _fail("fonction run(input) absente")
        return
    try:
        result = runner(payload.get("input"))
    except Exception as exc:  # silent-ok: erreur renvoyee au parent
        _fail(f"execution: {type(exc).__name__}: {exc}")
        return

    json.dump({"ok": True, "result": result}, sys.stdout, ensure_ascii=False, default=str)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
