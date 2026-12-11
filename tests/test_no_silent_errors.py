"""
Garde-fou : aucun `except` silencieux dans le code applicatif.

Un handler doit logger (debug/warning/error/exception/critical) ou relancer.
Exception benigne -> commentaire `# silent-ok: <raison>` sur la ligne du except.
"""

from __future__ import annotations

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXCLUDED_PARTS = {"venv", "__pycache__", ".agents", ".opencode", "backup-20261118", "tests", "scripts"}

LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical"}


def _files() -> list[pathlib.Path]:
    return [
        path
        for path in ROOT.rglob("*.py")
        if not any(part in EXCLUDED_PARTS for part in path.parts)
    ]


def _has_log_or_raise(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(handler):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else "")
            if name in LOG_METHODS or name == "log_event":
                return True
    return False


def _silent_ok(path: pathlib.Path, handler: ast.ExceptHandler) -> bool:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for offset in range(0, 2):
        index = handler.lineno - 1 + offset
        if 0 <= index < len(lines) and "silent-ok" in lines[index]:
            return True
    return False


def test_no_silent_except_handlers():
    violations: list[str] = []
    for path in _files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            violations.append(f"{path}: syntaxe invalide: {exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if _has_log_or_raise(node) or _silent_ok(path, node):
                continue
            rel = path.relative_to(ROOT)
            violations.append(f"{rel}:{node.lineno}")
    assert not violations, "handlers silencieux (logger ou `# silent-ok:`):\n" + "\n".join(violations)
