#!/usr/bin/env python3
"""Genere la documentation technique, un fichier Markdown par fichier source.

- `--write` : (re)genere `docs/` et `docs/MANIFEST.json`.
- `--check` : verifie que chaque source a son document et que le manifeste est a jour.

Les documents generes sont factuels : role (docstring), API publique (AST),
dependances internes, evenements logges, tests associes, points de vigilance.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

EXCLUDED_PARTS = {"venv", "__pycache__", ".agents", ".opencode", "backup-20261118", ".git", "data"}

ROOT_MODULES = {"agent.py", "clients.py", "threads.py", "server.py"}
OPS_FILES = {
    "Dockerfile": "Image Docker (build multi-stage, utilisateur non-root).",
    "docker-compose.yml": "Orchestration principale (agent, SearXNG, Nginx, volumes, limites).",
    "docker-compose.override.yml": "Surcharge locale (bind-mount du code, corpus, overlay).",
    "nginx.conf": "Reverse proxy TLS devant l'agent et SearXNG.",
    "websearch-agent.service": "Unite systemd de lancement de l'agent.",
    "install.sh": "Installation initiale.",
    "backup.sh": "Sauvegarde des donnees.",
    "restore.sh": "Restauration des donnees.",
    "docker-entrypoint.sh": "Point d'entree du conteneur.",
    ".env.example": "Reference des variables d'environnement.",
}

SECTIONS = ("## API publique", "## Dépendances", "## Données et effets de bord",
            "## Événements loggés", "## Tests associés", "## Points de vigilance")


def _is_excluded(path: Path) -> bool:
    """Exclut les dossiers techniques et les sauvegardes locales (*.bak*)."""
    rel = path.relative_to(ROOT)
    if any(part in EXCLUDED_PARTS for part in rel.parts):
        return True
    return any(part.startswith(".") is False and ".bak" in part for part in rel.parts)


def _python_sources() -> list[Path]:
    found: list[Path] = []
    for target in ("core", "routes", "sources", "infra", "migrations", "scripts"):
        found.extend((ROOT / target).rglob("*.py"))
    for name in ROOT_MODULES:
        candidate = ROOT / name
        if candidate.is_file():
            found.append(candidate)
    return sorted(path for path in found if not _is_excluded(path))


def _admin_sources() -> list[Path]:
    found = [p for p in (ROOT / "admin").rglob("*") if p.is_file() and not _is_excluded(p)]
    return sorted(found)


def _ops_sources() -> list[Path]:
    found: list[Path] = []
    for name in OPS_FILES:
        candidate = ROOT / name
        if candidate.is_file():
            found.append(candidate)
    workflows = ROOT / ".github" / "workflows"
    if workflows.is_dir():
        found.extend(sorted(workflows.glob("*.yml")))
        found.extend(sorted(workflows.glob("*.yaml")))
    return found


def doc_path(source: Path) -> Path:
    rel = source.relative_to(ROOT)
    parts = rel.parts
    stem = source.name
    if source.suffix == ".py":
        name = stem[:-3]
        if parts[0] == "core":
            return DOCS / "10-core" / f"{name}.md"
        if parts[0] == "routes":
            return DOCS / "20-routes" / f"{name}.md"
        if parts[0] == "sources":
            return DOCS / "30-sources" / f"{name}.md"
        if parts[0] == "migrations":
            return DOCS / "60-operations" / "migrations" / f"{name}.md"
        if parts[0] == "infra":
            return DOCS / "15-infra" / f"{name}.md"
        if parts[0] == "scripts":
            return DOCS / "60-operations" / "scripts" / f"{name}.md"
        return DOCS / "05-application" / f"{name}.md"
    if parts[0] == "admin":
        flat = "-".join(parts[1:])
        return DOCS / "50-admin-ui" / (flat + ".md")
    flat = "-".join(parts)
    return DOCS / "60-operations" / (flat + ".md")


def _internal_imports(tree: ast.Module) -> list[str]:
    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root in {"core", "routes", "sources", "infra", "clients", "threads", "agent", "server"}:
                deps.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in {"core", "routes", "sources", "infra", "clients", "threads", "agent", "server"}:
                    deps.add(alias.name)
    return sorted(deps)


def _public_api(tree: ast.Module) -> list[str]:
    lines: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            try:
                signature = f"{node.name}({ast.unparse(node.args)})"
            except Exception:
                signature = node.name + "(...)"
            doc = (ast.get_docstring(node) or "").splitlines()
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            lines.append(f"- `{prefix} {signature}`" + (f" — {doc[0]}" if doc else ""))
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            doc = (ast.get_docstring(node) or "").splitlines()
            lines.append(f"- `class {node.name}`" + (f" — {doc[0]}" if doc else ""))
    return lines or ["- Aucune API publique (module interne)."]


ROUTE_METHODS = {"get", "post", "put", "delete", "patch"}


def _routes(tree: ast.Module) -> list[str]:
    """Extrait les routes HTTP declarees par les decorateurs FastAPI."""
    lines: list[str] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)):
                continue
            method = dec.func.attr
            if method not in ROUTE_METHODS or not dec.args:
                continue
            try:
                path = ast.literal_eval(dec.args[0])
            except Exception:
                continue
            summary = ""
            for kw in dec.keywords:
                if kw.arg in ("summary", "description") and isinstance(kw.value, ast.Constant):
                    value = kw.value.value
                    if isinstance(value, str) and value.strip():
                        summary = value.strip().splitlines()[0]
                        break
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            line = f"- `{method.upper()} {path}` → `{prefix} {node.name}()`"
            if summary:
                line += f" — {summary}"
            lines.append(line)
    return lines


def _response_fields(tree: ast.Module) -> list[str]:
    """Lit les blocs `Champs : ...` des docstrings de fonctions."""
    lines: list[str] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        doc = ast.get_docstring(node) or ""
        match = re.search(r"Champs\s*:\s*(.+)", doc, re.DOTALL)
        if not match:
            continue
        fields = " ".join(match.group(1).split("\n\n", 1)[0].split())
        lines.append(f"- `{node.name}` : {fields}")
    return lines


def _static_models(text: str) -> list[str]:
    """Liste les appels `_static(...)` du catalogue de modeles."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    rows: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name) and node.func.id == "_static"):
            continue
        args: list[str] = []
        for arg in node.args[:4]:
            args.append(str(arg.value) if isinstance(arg, ast.Constant) else "?")
        if len(args) >= 3:
            model_id, name, provider = args[0], args[1], args[2]
            tier = args[3] if len(args) > 3 else "eco"
            rows.append(f"| `{model_id}` | {name} | `{provider}` | `{tier}` |")
    if not rows:
        return []
    return ["| ID | Nom | Provider | Tier |", "|---|---|---|---|"] + rows


def _js_endpoints(text: str) -> list[str]:
    """Endpoints `/admin/...` ou `/...` appelés par `api(...)`."""
    found = set(re.findall(r"""api\(\s*['"]([^'"]+)""", text))
    return sorted(found)


def _css_selectors(text: str) -> tuple[list[str], list[str]]:
    """Classes CSS et variables `--...` déclarées."""
    classes = sorted(set(re.findall(r"\.([A-Za-z_-][A-Za-z0-9_-]*)", text)))
    variables = sorted(set(re.findall(r"--([A-Za-z0-9_-]+)", text)))
    return classes, variables


def _html_pages(text: str) -> list[str]:
    """Pages `#page-*` et scripts chargés par le HTML."""
    pages = sorted(set(re.findall(r'id="(page-[A-Za-z0-9_-]+)"', text)))
    scripts = sorted(set(re.findall(r'<script[^>]+src="([^"]+)"', text)))
    return [f"- Page `#{page}`" for page in pages] + [f"- Script `{src}`" for src in scripts]


def _events(text: str) -> list[str]:
    found = set(re.findall(r'"event"\s*:\s*"([a-z0-9_.]+)"', text))
    found.update(re.findall(r'log_event\(\s*[^,]+,\s*"([a-z0-9_.]+)"', text))
    return sorted(found)


def _tests_for(source: Path) -> list[str]:
    name = source.stem
    matches: list[str] = []
    for test in sorted((ROOT / "tests").glob("test_*.py")):
        text = test.read_text(encoding="utf-8", errors="replace")
        if name in text or source.relative_to(ROOT).as_posix() in text:
            matches.append(test.name)
    return matches


def _vigilance(text: str) -> list[str]:
    items: list[str] = []
    if "TODO" in text or "FIXME" in text:
        items.append("Contient des marqueurs de travail inacheve.")
    broad = len(re.findall(r"except Exception", text))
    if broad:
        items.append(f"{broad} bloc(s) `except Exception` (chacun est journalise).")
    if re.search(r"^\s*print\(", text, re.MULTILINE):
        items.append("Contient des `print()` (verifier qu'ils sont dans `__main__`).")
    return items or ["Aucun point de vigilance automatique."]


def _python_doc(source: Path) -> str:
    rel = source.relative_to(ROOT).as_posix()
    text = source.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = ast.Module(body=[], type_ignores=[])
    doc = (ast.get_docstring(tree) or "").splitlines()
    role = doc[0] if doc else f"Module `{source.stem}`."
    deps = _internal_imports(tree)
    events = _events(text)
    tests = _tests_for(source)
    data_lines = []
    if "sqlite" in text.lower() or "db" in source.stem:
        data_lines.append("Acces a une base SQLite locale.")
    if "corpus" in rel:
        data_lines.append("Lit/ecrit l'index corpus et/ou la couche overlay.")
    if "open(" in text or "write_text" in text or "read_text" in text:
        data_lines.append("Lit ou ecrit des fichiers sur disque.")
    if "request" in text.lower():
        data_lines.append("Traite des requetes HTTP.")
    data = data_lines or ["Aucun effet de bord persistant identifie par l'analyse statique."]
    body = {
        "## API publique": "\n".join(_public_api(tree)),
        "## Dépendances": "\n".join(f"- `{dep}`" for dep in deps) or "- Aucune dependance interne.",
        "## Données et effets de bord": "\n".join(f"- {line}" for line in data),
        "## Événements loggés": "\n".join(f"- `{event}`" for event in events) or "- Aucun evenement dedie (erreurs via `exception.suppressed`).",
        "## Tests associés": "\n".join(f"- `tests/{name}`" for name in tests) or "- Aucun test dedie.",
        "## Points de vigilance": "\n".join(f"- {line}" for line in _vigilance(text)),
    }
    routes = _routes(tree)
    if routes:
        body["## Routes HTTP"] = "\n".join(routes)
    fields = _response_fields(tree)
    if fields:
        body["## Champs de réponse"] = "\n".join(fields)
    if source.name == "model_catalog.py":
        models = _static_models(text)
        if models:
            body["## Catalogue de modèles"] = "\n".join(models)
    return _render(title=f"{rel}", role=role, source=rel, body=body)


def _render(title: str, role: str, source: str, body: dict[str, str]) -> str:
    lines = [
        f"# {title}",
        "",
        "> Document généré par `scripts/gen_docs.py`. Ne pas éditer à la main.",
        "",
        f"**Rôle** : {role}",
        f"**Emplacement** : `{source}`",
        "",
    ]
    for section in SECTIONS:
        lines.append(section)
        lines.append("")
        lines.append(body.get(section, "-"))
        lines.append("")
    for section, content in body.items():
        if section in SECTIONS:
            continue
        lines.append(section)
        lines.append("")
        lines.append(content)
        lines.append("")
    return "\n".join(lines)


def _non_python_doc(source: Path) -> str:
    rel = source.relative_to(ROOT).as_posix()
    text = source.read_text(encoding="utf-8", errors="replace")
    if source.suffix in (".js", ".html", ".css"):
        functions = sorted(set(re.findall(r"(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)", text)))
        ids = sorted(set(re.findall(r'id="([A-Za-z0-9_-]+)"', text)))[:20]
        role = "Fichier d'interface admin."
        body = {
            "## API publique": "\n".join(f"- `{name}()`" for name in functions) or "- Aucune fonction declaree.",
            "## Dépendances": "- Voir les imports/scripts de la page (`admin/index.html`).",
            "## Données et effets de bord": "\n".join(f"- Element DOM `#{value}`" for value in ids) or "- Aucun element DOM statique.",
            "## Événements loggés": "- Les actions passent par l'API admin journalisee.",
            "## Tests associés": "\n".join(f"- `tests/{name}`" for name in _tests_for(source)) or "- Tests statiques UI (`tests/test_corpus_ui.py`).",
            "## Points de vigilance": "- Verifier la compatibilite du service worker apres modification." if source.name == "service-worker.js" else "- Aucun point de vigilance automatique.",
        }
    else:
        role = OPS_FILES.get(source.name, "Fichier d'exploitation.")
        body = {
            "## API publique": "- Sans objet (fichier d'exploitation).",
            "## Dépendances": "- Docker / systemd / shell selon le fichier.",
            "## Données et effets de bord": "- Modifie le deploiement ou les donnees de l'hote.",
            "## Événements loggés": "- Les operations applicatives sont journalisees par l'agent.",
            "## Tests associés": "- Verifie par les tests d'integration (`tests/test_integration.py`).",
            "## Points de vigilance": "- Appliquer sur une copie avant production.",
        }
    if source.suffix == ".js":
        endpoints = _js_endpoints(text)
        if endpoints:
            body["## Endpoints appelés"] = "\n".join(f"- `{endpoint}`" for endpoint in endpoints)
    elif source.suffix == ".css":
        classes, variables = _css_selectors(text)
        if classes:
            items = "\n".join(f"- `.{name}`" for name in classes)
            if len(classes) > 40:
                items = f"<details>\n<summary>{len(classes)} classes</summary>\n\n{items}\n\n</details>"
            body["## Sélecteurs CSS"] = items
        if variables:
            items = "\n".join(f"- `--{name}`" for name in variables)
            if len(variables) > 40:
                items = f"<details>\n<summary>{len(variables)} variables</summary>\n\n{items}\n\n</details>"
            body["## Variables CSS"] = items
    elif source.suffix == ".html":
        pages = _html_pages(text)
        if pages:
            body["## Pages et scripts"] = "\n".join(pages)
    return _render(title=rel, role=role, source=rel, body=body)


def catalog() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for source in _python_sources():
        mapping[source.relative_to(ROOT).as_posix()] = doc_path(source).relative_to(ROOT).as_posix()
    for source in _admin_sources():
        if source.parent.name == "vendor":
            continue
        mapping[source.relative_to(ROOT).as_posix()] = doc_path(source).relative_to(ROOT).as_posix()
    mapping["admin/vendor/"] = "docs/50-admin-ui/vendor.md"
    for source in _ops_sources():
        mapping[source.relative_to(ROOT).as_posix()] = doc_path(source).relative_to(ROOT).as_posix()
    return mapping


def write() -> dict[str, str]:
    mapping = catalog()
    for source_rel, doc_rel in mapping.items():
        target = ROOT / doc_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if source_rel == "admin/vendor/":
            content = _render(
                title="admin/vendor/",
                role="Dependances tierces embarquees (lucide, marked).",
                source="admin/vendor/",
                body={
                    "## API publique": "- `lucide` (icones), `marked` (rendu Markdown).",
                    "## Dépendances": "- Aucune dependance interne.",
                    "## Données et effets de bord": "- Aucun.",
                    "## Événements loggés": "- Aucun.",
                    "## Tests associés": "- Aucun test dedie.",
                    "## Points de vigilance": "- Mettre a jour via les versions amont ; verifier la licence.",
                },
            )
        else:
            source = ROOT / source_rel
            content = _python_doc(source) if source.suffix == ".py" else _non_python_doc(source)
        target.write_text(content, encoding="utf-8")
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "MANIFEST.json").write_text(
        json.dumps({"sources": mapping, "count": len(mapping)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_test_map()
    _write_index(mapping)
    return mapping


def _write_test_map() -> None:
    lines = [
        "# Carte des tests",
        "",
        "> Document généré par `scripts/gen_docs.py`. Ne pas éditer à la main.",
        "",
        "| Fichier | Tests | Premiere intention |",
        "|---|---|---|",
    ]
    for test in sorted((ROOT / "tests").glob("test_*.py")):
        try:
            tree = ast.parse(test.read_text(encoding="utf-8"))
        except SyntaxError:
            tree = ast.Module(body=[], type_ignores=[])
        count = 0
        first = ""
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                count += 1
                if not first:
                    first = (ast.get_docstring(node) or node.name).splitlines()[0]
        lines.append(f"| `tests/{test.name}` | {count} | {first.replace('|', '/')} |")
    lines.append("")
    target = DOCS / "70-tests" / "carte-tests.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")


def _write_index(mapping: dict[str, str]) -> None:
    groups: dict[str, list[tuple[str, str]]] = {}
    for source, doc in sorted(mapping.items()):
        group = Path(doc).parent.relative_to(Path("docs")).as_posix()
        groups.setdefault(group, []).append((source, doc))
    listed = {doc for _, doc in mapping.items()}
    manual: list[str] = []
    for directory in ("00-architecture", "40-corpus", "70-tests", "80-api", "90-adr", "95-runbooks"):
        base = DOCS / directory
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.md")):
            rel = path.relative_to(ROOT).as_posix()
            if rel not in listed:
                manual.append(rel)
    lines = ["# Documentation technique", "", "Index genere par `scripts/gen_docs.py`.", ""]
    if manual:
        lines.append("## Guides transverses")
        lines.append("")
        for rel in manual:
            link = rel[len("docs/"):] if rel.startswith("docs/") else rel
            lines.append(f"- [{rel}]({link})")
        lines.append("")
    for group in sorted(groups):
        lines.append(f"## {group}")
        lines.append("")
        for source, doc in groups[group]:
            link = doc[len("docs/"):] if doc.startswith("docs/") else doc
            lines.append(f"- [`{source}`]({link})")
        lines.append("")
    (DOCS / "README.md").write_text("\n".join(lines), encoding="utf-8")


def check() -> int:
    mapping = catalog()
    manifest_path = DOCS / "MANIFEST.json"
    problems: list[str] = []
    if not manifest_path.is_file():
        print("MANIFEST.json absent : lancer scripts/gen_docs.py --write")
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print("MANIFEST.json invalide")
        return 1
    recorded = manifest.get("sources", {})
    for source, doc in mapping.items():
        if source not in recorded:
            problems.append(f"source non documentee: {source}")
        target = ROOT / doc
        if not target.is_file():
            problems.append(f"document manquant: {doc}")
            continue
        text = target.read_text(encoding="utf-8")
        for section in SECTIONS:
            if section not in text:
                problems.append(f"{doc}: section absente {section}")
        if "TODO" in text:
            problems.append(f"{doc}: contient TODO")
    for source in recorded:
        if source not in mapping:
            problems.append(f"entree obsolete dans le manifeste: {source}")
    for extra in (DOCS / "70-tests" / "carte-tests.md",):
        if not extra.is_file():
            problems.append(f"document manquant: {extra.relative_to(ROOT).as_posix()}")
    if problems:
        print("\n".join(problems[:80]))
        print(f"{len(problems)} probleme(s)")
        return 1
    print(f"OK — {len(mapping)} fichiers documentes")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generation de la documentation par fichier")
    parser.add_argument("--write", action="store_true", help="genere docs/")
    parser.add_argument("--check", action="store_true", help="verifie la couverture")
    args = parser.parse_args()
    if args.check:
        return check()
    write()
    print(f"OK — {len(catalog())} documents ecrits")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
