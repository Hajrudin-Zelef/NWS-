"""
Rapport de doublons du corpus — lecture seule.

Deux familles :
  - exacts   : meme sha256 (contenu strictement identique) ;
  - proches  : simhash 32 bits (shingles de 4 tokens, echantillonnes), LSH
               4 bandes de 8 bits + verification de Hamming <= seuil.

Aucune ecriture : ni fichiers, ni lignes de `chunks`. Le resultat est mis en
cache quelques minutes, cle sur (chemin d'index, mtime, seuil).
"""

from __future__ import annotations

import hashlib
import re
import time
from typing import Any

from core.logging_setup import log_event
from sources import corpus, corpus_store
import logging
logger = logging.getLogger("websearch-agent.corpus.dedup")


_SHINGLE = 4
_SAMPLE = 40
_BANDS = ((0, 8), (8, 16), (16, 24), (24, 32))
_CACHE_TTL = 300.0
_cache: dict[tuple[str, float, int], tuple[float, dict[str, Any]]] = {}


class InvalidToken(ValueError):
    """Le plan de doublons a change depuis le rapport (token perime)."""


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", corpus._normalize(text or ""))


def _signature(text: str) -> tuple[int, frozenset[int]]:
    """Simhash 32 bits + ensemble de shingles (echantillonnes) en un passage."""
    tokens = _tokens(text)
    if not tokens:
        return 0, frozenset()
    if len(tokens) <= _SHINGLE:
        positions = [0]
    else:
        total = len(tokens) - _SHINGLE + 1
        step = max(1, total // _SAMPLE)
        positions = list(range(0, total, step))[:_SAMPLE]
    weights = [0] * 32
    shingles: set[int] = set()
    for position in positions:
        sample = " ".join(tokens[position:position + _SHINGLE])
        # hash() est stable pendant le rapport ; blake2b serait trop lent ici.
        value = hash(sample) & 0xFFFFFFFF
        if value in shingles:
            continue
        shingles.add(value)
        for bit in range(32):
            weights[bit] += 1 if (value >> bit) & 1 else -1
    result = 0
    for bit, weight in enumerate(weights):
        if weight > 0:
            result |= 1 << bit
    return result, frozenset(shingles)


def simhash(text: str) -> int:
    return _signature(text)[0]


def jaccard(left: frozenset[int], right: frozenset[int]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def hamming(a: int, b: int) -> int:
    return int(a ^ b).bit_count()


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, left: str, right: str) -> None:
        root_left, root_right = self.find(left), self.find(right)
        if root_left != root_right:
            self.parent[root_right] = root_left


def _items(groups: list[list[dict[str, Any]]], kind: str, limit: int) -> dict[str, Any]:
    groups = [group for group in groups if len(group) > 1]
    groups.sort(key=lambda group: len(group), reverse=True)
    duplicate_chunks = sum(len(group) - 1 for group in groups)
    savings = 0
    items: list[dict[str, Any]] = []
    for group in groups:
        largest = max((row.get("body_len") or 0) for row in group)
        savings += sum((row.get("body_len") or 0) for row in group) - largest
        if len(items) >= limit:
            continue
        paths = sorted({row["path"] for row in group})
        items.append({
            "kind": kind,
            "hash": hex(int(group[0].get("_hash") or 0)),
            "size": len(group),
            "collections": sorted({row["corpus"] for row in group}),
            "paths": paths[:40],
            "truncated": len(paths) > 40,
            "body_len": largest,
        })
    return {
        "groups": len(groups),
        "duplicate_chunks": duplicate_chunks,
        "savings_bytes": savings,
        "items": items,
    }


def _compute(near_threshold: int, limit: int) -> dict[str, Any]:
    corpus.ensure_index()
    conn = corpus._connect()
    try:
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT path, corpus, sha256, body, body_len FROM chunks"
            )
        ]
    finally:
        conn.close()

    exact: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        exact.setdefault(row["sha256"], []).append({**row, "_hash": 0})
    exact_paths = {
        row["path"] for group in exact.values() if len(group) > 1 for row in group
    }

    # Quasi-doublons : candidats par bandes LSH, verification Hamming + Jaccard.
    by_hash: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row["path"] in exact_paths:
            continue
        value, shingles = _signature(row.get("body") or "")
        row["_simhash"] = value
        row["_shingles"] = shingles
        by_hash[row["path"]] = row

    buckets: dict[tuple[int, int], list[str]] = {}
    for path, row in by_hash.items():
        value = row["_simhash"]
        for index, (offset, width) in enumerate(_BANDS):
            key = (index, (value >> offset) & ((1 << width) - 1))
            buckets.setdefault(key, []).append(path)

    union = _UnionFind()
    for paths in buckets.values():
        if len(paths) < 2:
            continue
        for i in range(len(paths)):
            left = by_hash[paths[i]]
            for j in range(i + 1, len(paths)):
                right = by_hash[paths[j]]
                if left["sha256"] == right["sha256"]:
                    continue
                if hamming(left["_simhash"], right["_simhash"]) > near_threshold:
                    continue
                # Verification forte : evite les faux positifs de boilerplate.
                if jaccard(left["_shingles"], right["_shingles"]) >= 0.75:
                    union.union(paths[i], paths[j])

    near_groups: dict[str, list[dict[str, Any]]] = {}
    for path, row in by_hash.items():
        if path in union.parent:
            near_groups.setdefault(union.find(path), []).append({**row, "_hash": row["_simhash"]})

    exact_result = _items([[row for row in group] for group in exact.values()], "exact", limit)
    plan = _plan_from_rows(rows)
    exact_result["token"] = plan["token"]
    exact_result["remove_count"] = len(plan["remove"])
    return {
        "ok": True,
        "chunks": len(rows),
        "near_threshold": near_threshold,
        "exact": exact_result,
        "near": _items(list(near_groups.values()), "near", limit),
    }


def _read_rows() -> list[dict[str, Any]]:
    corpus.ensure_index()
    conn = corpus._connect()
    try:
        return [
            dict(row)
            for row in conn.execute("SELECT path, corpus, sha256, body_len FROM chunks")
        ]
    finally:
        conn.close()


def _plan_from_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[str]] = {}
    for row in rows:
        groups.setdefault(row["sha256"], []).append(row["path"])
    keep: list[str] = []
    remove: list[str] = []
    for paths in groups.values():
        if len(paths) < 2:
            continue
        ordered = sorted(paths)
        keep.append(ordered[0])
        remove.extend(ordered[1:])
    remove.sort()
    token = hashlib.sha256(("exact\n" + "\n".join(remove)).encode("utf-8")).hexdigest()
    return {"groups": len(keep), "keep": sorted(keep), "remove": remove, "token": token}


def exact_plan() -> dict[str, Any]:
    """Plan de suppression des doublons exacts (garde un exemplaire par groupe)."""
    return _plan_from_rows(_read_rows())


def apply(token: str) -> dict[str, Any]:
    """Applique le plan exact. Tombstones uniquement, historique par fiche."""
    plan = exact_plan()
    if not token or token != plan["token"]:
        raise InvalidToken("le plan de doublons a change : relance l'analyse")
    removed = 0
    failed: list[dict[str, str]] = []
    for rel in plan["remove"]:
        try:
            corpus_store.delete_chunk(rel, reason="doublon exact")
            removed += 1
        except Exception as exc:
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_dedup.py:244"}})
            failed.append({"path": rel, "error": str(exc)})
    # Un seul reindex pour tout le lot : 965 index_path individuels seraient
    # inutilement couteux (upsert des collections a chaque fiche).
    reindexed = False
    reindex_error = ""
    if removed:
        try:
            corpus.build_index(force=False, trigger="dedup")
            reindexed = True
        except Exception as exc:  # fail-open : tombstones deja poses
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_dedup.py:254"}})
            reindex_error = str(exc)
    _cache.clear()
    log_event(
        logger, "corpus.dedup.apply", msg="doublons retires",
        removed=removed, failed=len(failed), groups=plan["groups"], reindexed=reindexed,
    )
    result = {
        "ok": not failed and not reindex_error,
        "removed": removed,
        "failed": failed,
        "groups": plan["groups"],
        "token": plan["token"],
        "reindexed": reindexed,
    }
    if reindex_error:
        result["error"] = reindex_error
    return result


def report(near_threshold: int = 3, limit: int = 200) -> dict[str, Any]:
    """Rapport de doublons. Fail-open : jamais d'ecriture, jamais d'exception brute."""
    near_threshold = max(0, min(int(near_threshold), 8))
    limit = max(1, min(int(limit), 500))
    try:
        key = (str(corpus.INDEX_PATH), corpus.INDEX_PATH.stat().st_mtime if corpus.INDEX_PATH.is_file() else 0.0, near_threshold)
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_dedup.py:276"}})
        key = (str(corpus.INDEX_PATH), 0.0, near_threshold)
    cached = _cache.get(key)
    if cached and (time.time() - cached[0]) < _CACHE_TTL:
        return cached[1]
    try:
        result = _compute(near_threshold, limit)
    except Exception as exc:  # pragma: no cover - disque indisponible
        logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_dedup.py:283"}})
        return {"ok": False, "error": str(exc), "exact": {"groups": 0, "duplicate_chunks": 0, "savings_bytes": 0, "items": []},
                "near": {"groups": 0, "duplicate_chunks": 0, "savings_bytes": 0, "items": []}}
    _cache[key] = (time.time(), result)
    log_event(
        logger, "corpus.dedup.report", level=logging.DEBUG, msg="rapport de doublons",
        exact_groups=result["exact"]["groups"], near_groups=result["near"]["groups"],
    )
    return result
