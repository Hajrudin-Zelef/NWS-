"""Runner de plug-in code : charge main.py et appelle run(input).

Execute en sous-processus avec `-I -S -B`, sans acces aux modules du projet.
"""

from __future__ import annotations

import importlib.util
import json
import resource
import sys

MAX_MEMORY_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_CPU_SECONDS = 6


def _fail(message: str) -> None:
    json.dump({"ok": False, "error": message}, sys.stdout)
    sys.stdout.flush()


def _apply_limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_CPU_SECONDS, MAX_CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE_BYTES, MAX_FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))


def main() -> None:
    _apply_limits()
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
