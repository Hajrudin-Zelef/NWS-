"""
Verification / qualite du corpus.

Produit un rapport structure (severites error/warn/info) et, sur demande,
applique les corrections sures : tombstones orphelins, compteurs de
collection perimes. Le resultat est persiste dans `chunk_issues`.

Read-only par defaut : `verify(fix=False)` ne modifie que la table
`chunk_issues` de l'index, jamais les fichiers du corpus.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sources import corpus

logger = logging.getLogger("websearch-agent.corpus.verify")

_FM_RE = re.compile(r"^---\s*\n")
_REQUIRED = ("title",)


def _issue(path: str, severity: str, kind: str, detail: str = "", fixable: bool = False) -> dict[str, Any]:
    return {
        "path": path,
        "severity": severity,
        "kind": kind,
        "detail": detail,
        "fixable": fixable,
    }


def _counts(issues: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"error": 0, "warn": 0, "info": 0}
    for issue in issues:
        counts[issue["severity"]] = counts.get(issue["severity"], 0) + 1
    return counts


def _read_text(path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_verify.py:46"}})
        return ""


def _persist(conn, issues: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM chunk_issues")
    conn.executemany(
        "INSERT OR REPLACE INTO chunk_issues(path, severity, kind, detail, fixable) VALUES (?,?,?,?,?)",
        [
            (issue["path"], issue["severity"], issue["kind"], issue["detail"], int(issue["fixable"]))
            for issue in issues
        ],
    )
    conn.commit()


def verify(fix: bool = False) -> dict[str, Any]:
    """Rapport de qualite du corpus. Fail-open : jamais d'exception remontee."""
    corpus.ensure_index()
    files = {entry["rel"]: entry for entry in corpus.effective_files()}
    issues: list[dict[str, Any]] = []
    fixed_kinds: set[str] = set()
    fixed = 0

    try:
        conn = corpus._connect()
    except Exception as exc:  # pragma: no cover - disque indisponible
        logger.warning("verification impossible: %s", exc)
        return {"ok": False, "counts": {"error": 1, "warn": 0, "info": 0},
                "issues": [_issue("", "error", "index_unavailable", str(exc))],
                "fixed": 0, "checked": 0}

    try:
        rows = conn.execute(
            "SELECT path, corpus, doc_id, title, sha256, base_sha, layer, body_len FROM chunks"
        ).fetchall()

        # --- Contenu : frontmatter, cles requises, corps trop court ---
        seen_ids: dict[str, list[str]] = {}
        for row in rows:
            path = row["path"]
            if row["body_len"] and row["body_len"] < corpus._MIN_BODY_CHARS:
                issues.append(_issue(path, "info", "short_body",
                                     "corps de %d caracteres (< %d)" % (row["body_len"], corpus._MIN_BODY_CHARS)))
            if not row["title"]:
                entry = files.get(path)
                text = _read_text(entry["path"]) if entry else ""
                if text and not _FM_RE.match(text):
                    issues.append(_issue(path, "warn", "no_frontmatter",
                                         "chunk sans frontmatter (contenu collecte)"))
                else:
                    issues.append(_issue(path, "error", "missing_key",
                                         "cle requise absente: title"))
            if row["doc_id"]:
                seen_ids.setdefault(row["doc_id"], []).append(path)

        for doc_id, paths in seen_ids.items():
            if len(paths) < 2:
                continue
            for path in paths:
                others = ", ".join(other for other in paths if other != path)
                issues.append(_issue(path, "error", "duplicate_id",
                                     "id '%s' partage avec %s" % (doc_id, others)))

        # --- Fichiers presents mais absents de l'index (courts, junk, erreur) ---
        indexed = {row["path"] for row in rows}
        for rel, entry in files.items():
            if rel in indexed:
                continue
            parsed = corpus.parse_chunk(_read_text(entry["path"]))
            if len(parsed["body"]) < corpus._MIN_BODY_CHARS:
                issues.append(_issue(rel, "info", "short_body",
                                     "corps de %d caracteres (< %d), non indexe"
                                     % (len(parsed["body"]), corpus._MIN_BODY_CHARS)))
            elif any(marker in parsed["title"].lower() for marker in corpus._JUNK_TITLE_MARKERS):
                issues.append(_issue(rel, "info", "junk_skipped",
                                     "artefact de collecte, non indexe"))
            else:
                issues.append(_issue(rel, "warn", "not_indexed",
                                     "fichier present mais absent de l'index"))

        # --- Tombstones orphelins (chemin de base absent) ---
        deletions = corpus.read_deletions()
        for rel in deletions:
            entry = files.get(rel)
            base_exists = False
            try:
                from sources import corpus_store
                base_exists = corpus_store.base_path(rel).is_file()
            except Exception:
                logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_verify.py:135"}})
                base_exists = False
            if not base_exists and (entry is None):
                issues.append(_issue(rel, "warn", "orphan_tombstone",
                                     "tombstone sans chunk de base", fixable=True))

        # --- Surcharges obsoletes (la base a change depuis l'indexation) ---
        import hashlib
        for row in rows:
            if row["layer"] != "override":
                continue
            current = files.get(row["path"])
            if not current or not current.get("base_path"):
                continue
            try:
                base_text = _read_text(__import__("pathlib").Path(current["base_path"]))
            except Exception:
                logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_verify.py:151"}})
                continue
            current_sha = hashlib.sha256(base_text.encode("utf-8")).hexdigest()
            if row["base_sha"] and current_sha != row["base_sha"]:
                issues.append(_issue(row["path"], "warn", "stale_override",
                                     "la base a change depuis la surcharge"))

        # --- Compteurs de collection perimes ---
        actual = {
            row["corpus"]: row["n"]
            for row in conn.execute("SELECT corpus, COUNT(*) AS n FROM chunks GROUP BY corpus")
        }
        for row in conn.execute("SELECT corpus, chunk_count FROM collections"):
            expected = actual.get(row["corpus"], 0)
            if row["chunk_count"] != expected:
                issues.append(_issue(row["corpus"], "info", "manifest_count_mismatch",
                                     "manifeste %d chunks, index %d" % (row["chunk_count"], expected),
                                     fixable=True))

        # --- Depot git de l'overlay non propre ---
        try:
            from sources import corpus_store
            if (corpus.CORPUS_OVERLAY_DIR / ".git").is_dir():
                result = corpus_store._run_git("status", "--porcelain")
                if result is not None and result.returncode == 0 and result.stdout.strip():
                    issues.append(_issue("_overlay", "warn", "git_dirty",
                                         "modifications non commitees dans l'overlay"))
        except Exception:
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_verify.py:178"}})
            pass

        # --- Corrections sures ---
        if fix:
            for issue in list(issues):
                if not issue["fixable"]:
                    continue
                if issue["kind"] == "orphan_tombstone":
                    try:
                        from sources import corpus_store
                        corpus_store.remove_deletion(issue["path"])
                        fixed += 1
                        fixed_kinds.add(issue["kind"])
                    except Exception as exc:
                        logger.warning("fix orphan_tombstone %s: %s", issue["path"], exc)
                elif issue["kind"] == "manifest_count_mismatch":
                    try:
                        conn.execute(
                            "UPDATE collections SET chunk_count=? WHERE corpus=?",
                            (actual.get(issue["path"], 0), issue["path"]),
                        )
                        conn.commit()
                        fixed += 1
                        fixed_kinds.add(issue["kind"])
                    except Exception as exc:
                        logger.warning("fix manifest_count %s: %s", issue["path"], exc)

            # Les kinds entierement repares disparaissent du rapport final.
            if fixed_kinds:
                remaining = [issue for issue in issues if issue["kind"] not in fixed_kinds]
                if not any(issue["kind"] == "orphan_tombstone" for issue in remaining):
                    issues = remaining
                else:
                    issues = remaining

        _persist(conn, issues)
        counts = _counts(issues)
        return {
            "ok": counts["error"] == 0,
            "counts": counts,
            "issues": issues,
            "fixed": fixed,
            "checked": len(rows),
        }
    except Exception as exc:
        logger.warning("verification corpus echouee: %s", exc)
        return {"ok": False, "counts": {"error": 1, "warn": 0, "info": 0},
                "issues": [_issue("", "error", "verify_failed", str(exc))],
                "fixed": fixed, "checked": 0}
    finally:
        conn.close()
