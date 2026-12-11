"""Journal de feedback qualité : votes 👍/👎 sur les réponses.

Journal append-only (`data/feedback.jsonl`). Aucune question ni réponse n'y est
stockée : uniquement l'identifiant d'appel, la note, un motif et, côté admin,
une note courte. Les résolutions sont des lignes séparées qui référencent le
vote, pour garder le fichier auditable et sans réécriture.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

logger = logging.getLogger("websearch-agent.feedback")

_DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "feedback.jsonl"
PATH = Path(os.getenv("FEEDBACK_PATH") or _DEFAULT_PATH)

RATINGS = ("up", "down")
REASONS = ("off_topic", "missing_source", "wrong", "refused", "slow", "other")
RESOLUTIONS = ("fixed", "ignored")
COMMENT_MAX = 280

RANGES = {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "all": None}

_SOURCE_KEYS = ("title", "url", "path", "source", "type", "domain")

_lock = threading.Lock()


def configure(path: str | Path) -> None:
    """Bascule le journal sur un autre fichier (tests, déploiement)."""
    global PATH
    PATH = Path(path)


def _clean_sources(sources) -> list[dict]:
    """Copie minimale : ni snippet ni contenu, seulement de quoi corriger."""
    out = []
    for item in (sources or [])[:12]:
        if not isinstance(item, dict):
            continue
        clean = {key: str(item[key])[:200] for key in _SOURCE_KEYS if item.get(key)}
        if clean:
            out.append(clean)
    return out


def _append(entry: dict) -> dict:
    entry = dict(entry)
    entry.setdefault("id", "fb_" + uuid.uuid4().hex[:10])
    entry.setdefault("ts", round(time.time(), 3))
    PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False)
    with _lock:
        with PATH.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return entry


def _load() -> list[dict]:
    if not PATH.exists():
        return []
    try:
        text = PATH.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("journal feedback illisible: %s", exc)
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            logger.debug("ligne feedback invalide ignorée")
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


def _vote_key(entry: dict) -> tuple[str, str]:
    return (str(entry.get("request_id") or ""), str(entry.get("message_id") or ""))


def _find(key: tuple[str, str]) -> dict | None:
    for entry in _load():
        if entry.get("type") == "vote" and _vote_key(entry) == key:
            return entry
    return None


def record_vote(*, request_id: str, message_id: str = "", rating: str,
                reason: str = "", comment: str = "", client_id: str = "",
                route: str = "", model: str = "", sources=None) -> dict:
    """Enregistre un vote. Un seul vote par appel (request_id/message_id)."""
    if rating not in RATINGS:
        raise ValueError(f"note inconnue: {rating!r}")
    reason = (reason or "").strip()
    if rating == "down" and reason not in REASONS:
        raise ValueError(f"motif inconnu: {reason!r}")
    if rating == "up":
        reason = ""
    comment = (comment or "").strip()[:COMMENT_MAX]

    key = (str(request_id or ""), str(message_id or ""))
    existing = _find(key)
    if existing:
        return {"id": existing.get("id"), "duplicate": True}

    entry = _append({
        "type": "vote",
        "request_id": key[0],
        "message_id": key[1],
        "rating": rating,
        "reason": reason,
        "comment": comment,
        "client_id": client_id or "",
        "route": route or "",
        "model": model or "",
        "sources": _clean_sources(sources),
    })
    return {"id": entry["id"], "duplicate": False}


def resolve(item_id: str, status: str, note: str = "") -> dict:
    """Marque un vote comme corrigé ou ignoré (ligne ajoutée, jamais réécrite)."""
    if status not in RESOLUTIONS:
        raise ValueError(f"résolution inconnue: {status!r}")
    if not any(e.get("type") == "vote" and e.get("id") == item_id for e in _load()):
        raise KeyError(item_id)
    return _append({
        "type": "resolve",
        "id": item_id,
        "status": status,
        "note": (note or "").strip()[:COMMENT_MAX],
    })


def _since(rng: str) -> float:
    seconds = RANGES.get(rng, RANGES["7d"])
    return 0.0 if seconds is None else time.time() - seconds


def _items(rng: str = "7d") -> list[dict]:
    since = _since(rng)
    resolutions = {}
    votes = []
    for entry in _load():
        if entry.get("type") == "resolve":
            resolutions[entry.get("id")] = entry
        elif entry.get("type") == "vote" and float(entry.get("ts") or 0) >= since:
            votes.append(entry)
    items = []
    for vote in votes:
        item = dict(vote)
        res = resolutions.get(vote.get("id")) or {}
        item["status"] = res.get("status") or "open"
        item["note"] = res.get("note") or ""
        items.append(item)
    items.sort(key=lambda item: item.get("ts") or 0, reverse=True)
    return items


def list_items(rng: str = "7d", rating: str = "") -> list[dict]:
    items = _items(rng)
    if rating:
        items = [item for item in items if item.get("rating") == rating]
    return items


def summary(rng: str = "7d") -> dict:
    items = _items(rng)
    up = sum(1 for item in items if item.get("rating") == "up")
    down = sum(1 for item in items if item.get("rating") == "down")
    reasons: dict[str, int] = {}
    apps: dict[str, int] = {}
    for item in items:
        app = item.get("client_id") or "admin"
        apps[app] = apps.get(app, 0) + 1
        if item.get("rating") == "down" and item.get("reason"):
            reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
    total = up + down
    return {
        "votes": total,
        "up": up,
        "down": down,
        "satisfaction": round(up * 100 / total, 1) if total else None,
        "reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "apps": dict(sorted(apps.items(), key=lambda kv: -kv[1])),
        "open": sum(1 for item in items if item.get("rating") == "down" and item.get("status") == "open"),
    }
