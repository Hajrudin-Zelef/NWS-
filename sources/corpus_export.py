"""
Export du corpus vers un depot versionne.

Le depot ne contient que l'actif textuel : chunks `.md`, manifestes,
`INDEX.md`/`NOTES.md`, `suggested-questions.yaml`. Les archives, vecteurs,
outils et toute la mecanique de l'overlay (surcharges, historique, tombstones)
restent locaux.

Sortie deterministe : `MANIFEST.sha256` (chemin + sha256, trie) permet de
comparer deux exports et de verifier une copie.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any
import logging
logger = logging.getLogger("websearch-agent")


EXCLUDED_DIRS = {"_overlay", "_tools", "__pycache__", ".git", ".vectors", "node_modules"}
FORBIDDEN_SUFFIXES = (
    ".tar", ".gz", ".tgz", ".zip", ".bin", ".npy", ".faiss",
    ".sqlite", ".db", ".pyc", ".tmp",
)
ROOT_ALLOWED = {"manifest.json", "suggested-questions.yaml"}
CHANGELOG_SKELETON = """# Changelog

## {version}
- Export du corpus (`corpus_repo_export.py`).
"""


def _included(rel: Path) -> bool:
    parts = rel.parts
    if not parts:
        return False
    if any(part in EXCLUDED_DIRS or part.startswith(".") for part in parts):
        return False
    name = rel.name
    if name.endswith(FORBIDDEN_SUFFIXES):
        return False
    if len(parts) == 1:
        return name in ROOT_ALLOWED
    return name.endswith(".md") or name == "manifest.json"


def plan(source: Path) -> list[Path]:
    """Fichiers a exporter, tries par chemin relatif."""
    source = Path(source)
    if not source.is_dir():
        return []
    files: list[Path] = []
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(source)
        except ValueError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_export.py:60"}})
            continue
        if _included(rel):
            files.append(path)
    return sorted(files, key=lambda path: str(path.relative_to(source)))


def dry_run(source: Path) -> dict[str, Any]:
    files = plan(source)
    collections = sorted({str(path.relative_to(source)).split("/", 1)[0] for path in files if len(path.relative_to(source).parts) > 1})
    return {
        "ok": True,
        "dry_run": True,
        "files": len(files),
        "bytes": sum(path.stat().st_size for path in files),
        "collections": len(collections),
        "sample": [str(path.relative_to(source)) for path in files[:20]],
    }


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(out: Path, exported: list[str]) -> str:
    lines = ["%s  %s" % (_digest(out / rel), rel) for rel in sorted(exported)]
    return "\n".join(lines) + "\n"


def export(source: Path, out: Path, version: str | None = None, force: bool = False) -> dict[str, Any]:
    """Copie l'actif du corpus vers `out` et ecrit VERSION/CHANGELOG/MANIFEST."""
    source = Path(source).resolve()
    out = Path(out).resolve()
    if not source.is_dir():
        raise FileNotFoundError(str(source))
    if out == source or source in out.parents:
        raise ValueError("la destination ne peut pas etre dans le corpus source")
    files = plan(source)
    if not files:
        raise ValueError("aucun fichier a exporter")

    if out.exists() and any(out.iterdir()) and not force:
        raise FileExistsError(str(out))

    version = version or "local"
    source_version = source / "VERSION"
    if source_version.is_file() and not version or version == "local":
        try:
            version = source_version.read_text(encoding="utf-8").strip() or version
        except OSError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_export.py:109"}})
            pass

    out.mkdir(parents=True, exist_ok=True)
    exported: list[str] = []
    total = 0
    for path in files:
        rel = path.relative_to(source)
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        exported.append(str(rel))
        total += path.stat().st_size

    (out / "VERSION").write_text(version + "\n", encoding="utf-8")
    changelog = out / "CHANGELOG.md"
    if not changelog.exists():
        changelog.write_text(CHANGELOG_SKELETON.format(version=version), encoding="utf-8")
    (out / "MANIFEST.sha256").write_text(_manifest(out, exported), encoding="utf-8")

    return {
        "ok": True,
        "files": len(exported),
        "bytes": total,
        "version": version,
        "out": str(out),
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


# ---------------------------------------------------------------------------
# Export de la vue effective (base + overlay, tombstones exclus)
# ---------------------------------------------------------------------------


def _effective_entries() -> list[dict[str, Any]]:
    """Vue effective du corpus, sans les fichiers tombstones."""
    from sources import corpus

    entries: list[dict[str, Any]] = []
    exported_paths: set[str] = set()
    for entry in corpus.effective_files():
        rel = Path(entry["rel"])
        if not _included(rel):
            continue
        exported_paths.add(entry["rel"])
        entries.append({"rel": entry["rel"], "path": Path(entry["path"])})
    # Manifestes de collection : la couche overlay ecrase la base.
    manifests: dict[str, Path] = {}
    for root in (Path(corpus.CORPUS_DIR), Path(corpus.CORPUS_OVERLAY_DIR)):
        if not root.is_dir():
            continue
        for manifest in root.glob("*/manifest.json"):
            rel = str(manifest.relative_to(root)).replace("\\", "/")
            if _included(Path(rel)):
                manifests[rel] = manifest
    for rel, manifest in sorted(manifests.items()):
        if rel not in exported_paths:
            entries.append({"rel": rel, "path": manifest})
    for name in ROOT_ALLOWED:
        root_file = Path(corpus.CORPUS_DIR) / name
        if root_file.is_file():
            entries.append({"rel": name, "path": root_file})
    entries.sort(key=lambda item: item["rel"])
    return entries


def _filter_manifest(path: Path, exported: set[str]) -> str | None:
    """Retire d'un manifeste les chunks absents de l'export."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_export.py:180"}})
        return None
    if not isinstance(data, dict) or not isinstance(data.get("chunks"), list):
        return None
    kept = [entry for entry in data["chunks"] if isinstance(entry, dict) and entry.get("path") in exported]
    data["chunks"] = kept
    data["chunk_count"] = len(kept)
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def dry_run_effective() -> dict[str, Any]:
    entries = _effective_entries()
    return {
        "ok": True,
        "dry_run": True,
        "effective": True,
        "files": len(entries),
        "bytes": sum(entry["path"].stat().st_size for entry in entries),
        "sample": [entry["rel"] for entry in entries[:20]],
    }


def export_effective(out: Path, version: str | None = None, force: bool = False) -> dict[str, Any]:
    """Exporte la vue effective (surcharges appliquees, tombstones exclus).

    Les manifestes de collection sont reecrits pour ne lister que les chunks
    reellement exportes ; `chunk_count` est mis a jour.
    """
    from sources import corpus

    out = Path(out).resolve()
    source = Path(corpus.CORPUS_DIR).resolve()
    if out == source or source in out.parents:
        raise ValueError("la destination ne peut pas etre dans le corpus source")
    entries = _effective_entries()
    if not entries:
        raise ValueError("aucun fichier a exporter")
    if out.exists() and any(out.iterdir()) and not force:
        raise FileExistsError(str(out))

    version = version or "local"
    exported: set[str] = {entry["rel"] for entry in entries}
    out.mkdir(parents=True, exist_ok=True)
    total = 0
    for entry in entries:
        rel = entry["rel"]
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith("manifest.json"):
            rewritten = _filter_manifest(entry["path"], exported)
            if rewritten is not None:
                target.write_text(rewritten, encoding="utf-8")
                total += target.stat().st_size
                continue
        shutil.copy2(entry["path"], target)
        total += entry["path"].stat().st_size

    (out / "VERSION").write_text(version + "\n", encoding="utf-8")
    changelog = out / "CHANGELOG.md"
    if not changelog.exists():
        changelog.write_text(CHANGELOG_SKELETON.format(version=version), encoding="utf-8")
    manifest_files = sorted(rel for rel in exported)
    (out / "MANIFEST.sha256").write_text(_manifest(out, manifest_files), encoding="utf-8")
    return {
        "ok": True,
        "effective": True,
        "files": len(exported),
        "bytes": total,
        "version": version,
        "out": str(out),
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
