"""
Garde-fou : pas de `print()` dans le code d'execution.

Les `print` restent autorises dans les blocs `if __name__ == "__main__":`
(outils en ligne de commande), les scripts et les tests.
"""

from __future__ import annotations

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGETS = ("sources", "core", "routes")
FILES = ("agent.py", "clients.py", "threads.py", "server.py")


def _main_ranges(tree: ast.Module) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        try:
            normalized = ast.unparse(node.test).replace(" ", "")
        except Exception:
            continue
        if normalized in ("__name__=='__main__'", '__name__=="__main__"'):
            ranges.append((node.lineno, node.end_lineno or node.lineno))
    return ranges


def _files() -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    for target in TARGETS:
        found.extend((ROOT / target).rglob("*.py"))
    for name in FILES:
        candidate = ROOT / name
        if candidate.is_file():
            found.append(candidate)
    return sorted(found)


def test_no_runtime_prints():
    violations: list[str] = []
    for path in _files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        ranges = _main_ranges(tree)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"):
                continue
            if any(start <= node.lineno <= end for start, end in ranges):
                continue
            violations.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert not violations, "print() dans le code d'execution :\n" + "\n".join(violations)
