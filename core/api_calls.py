"""Journal des appels API : une ligne par requete (module Threads / Activity)."""
from __future__ import annotations

import contextvars
import ipaddress
import json
import logging
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

logger = logging.getLogger("websearch-agent")

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "api_calls.db"
# Base injectable : les tests et les deploiements peuvent la deplacer.
DB_PATH = Path(os.getenv("API_CALLS_DB") or _DEFAULT_DB)
RETENTION_DAYS = 30
SKIP_PREFIXES = ("/admin", "/health", "/docs", "/redoc", "/openapi",
                 "/.well-known", "/metrics", "/favicon", "/static")

call_ctx_var: contextvars.ContextVar = contextvars.ContextVar("call_ctx", default=None)

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT, ts REAL NOT NULL,
    method TEXT, route TEXT, status INTEGER, ok INTEGER, duration_ms REAL,
    ip TEXT, xff TEXT, user_agent TEXT,
    auth TEXT, client_id TEXT, app TEXT,
    model TEXT, models TEXT, provider TEXT,
    tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0, cost REAL DEFAULT 0,
    llm_calls INTEGER DEFAULT 0, llm_errors INTEGER DEFAULT 0,
    cache_hit INTEGER DEFAULT 0, path TEXT, tools TEXT, sources TEXT,
    error TEXT, extra TEXT
);
CREATE INDEX IF NOT EXISTS idx_ac_ts ON api_calls(ts DESC);
CREATE INDEX IF NOT EXISTS idx_ac_model ON api_calls(model, ts);
CREATE INDEX IF NOT EXISTS idx_ac_app ON api_calls(app, ts);
CREATE INDEX IF NOT EXISTS idx_ac_status ON api_calls(status, ts);
CREATE INDEX IF NOT EXISTS idx_ac_ts_ok ON api_calls(ts, ok);
CREATE INDEX IF NOT EXISTS idx_ac_ip_ts ON api_calls(ip, ts);
CREATE INDEX IF NOT EXISTS idx_ac_client_ts ON api_calls(client_id, ts);
CREATE TABLE IF NOT EXISTS api_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS client_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    client_id TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_ca_client_ts ON client_audit(client_id, ts DESC);
"""

SPANS_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_spans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL, idx INTEGER, name TEXT, kind TEXT,
    start_ms REAL, dur_ms REAL, ok INTEGER DEFAULT 1, detail TEXT, ts REAL
);
CREATE INDEX IF NOT EXISTS idx_sp_req ON api_spans(request_id, idx);
CREATE INDEX IF NOT EXISTS idx_sp_kind ON api_spans(kind, ts);
"""

_lock = threading.Lock()
_db: sqlite3.Connection | None = None
_count = 0
_last_purge = 0.0
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="api-calls")


def configure(db_path: str | Path) -> None:
    """Bascule le journal sur une autre base (tests, deploiement)."""
    global DB_PATH, _db, _count, _last_purge
    flush()
    with _lock:
        if _db is not None:
            try:
                _db.close()
            except sqlite3.Error as exc:
                logger.debug("fermeture api_calls ignoree: %s", exc)
            _db = None
        DB_PATH = Path(db_path)
        _count = 0
        _last_purge = 0.0
        # Cree le fichier et le schema immediatement (tests et bascule explicite).
        _conn()


def flush() -> None:
    """Attend la fin des ecritures en file (utile aux tests)."""
    try:
        _pool.submit(lambda: None).result(timeout=10)
    except Exception as exc:
        logger.debug("flush api_calls: %s", exc)


def meta_get(key: str, default: str | None = None) -> str | None:
    with _lock:
        row = _conn().execute("SELECT value FROM api_meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def meta_set(key: str, value: str) -> None:
    with _lock:
        db = _conn()
        db.execute(
            "INSERT INTO api_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        db.commit()


def new_ctx() -> dict:
    return {"llm": [], "error": None, "meta": {}, "spans": []}


def note(**kw) -> None:
    """Enrichit l'appel HTTP en cours (modele, tokens, cout, sources...)."""
    ctx = call_ctx_var.get()
    if ctx is not None:
        ctx["meta"].update({k: v for k, v in kw.items() if v not in (None, "")})


def lookup(request_id: str) -> dict | None:
    """Retourne l'appel journalise pour un request_id (ou None)."""
    if not request_id:
        return None
    with _lock:
        row = _conn().execute(
            "SELECT id, ts, route, status, client_id, app, model, sources "
            "FROM api_calls WHERE request_id=? ORDER BY ts DESC LIMIT 1",
            (request_id,),
        ).fetchone()
    if not row:
        return None
    data = dict(row)
    try:
        data["sources"] = json.loads(data["sources"]) if data.get("sources") else []
    except (TypeError, json.JSONDecodeError):
        logger.debug("sources JSON invalides ignorees (request_id=%s)", request_id, exc_info=True)
        data["sources"] = []
    return data


def add_llm(entry: dict) -> None:
    ctx = call_ctx_var.get()
    if ctx is not None:
        ctx["llm"].append(entry)


def retention_days() -> int:
    """Duree de conservation des appels/spans (reglable dans Parametres)."""
    try:
        from core.settings import _get_setting

        return max(1, int(_get_setting("privacy", "retention_days", RETENTION_DAYS)))
    except Exception as exc:
        logger.debug("retention illisible, defaut %s j: %s", RETENTION_DAYS, exc)
        return RETENTION_DAYS


def purge_now() -> int:
    """Supprime appels et spans plus anciens que la retention. Retourne le total."""
    global _last_purge
    cutoff = time.time() - retention_days() * 86400
    with _lock:
        db = _conn()
        calls = db.execute("DELETE FROM api_calls WHERE ts < ?", (cutoff,)).rowcount
        spans = db.execute("DELETE FROM api_spans WHERE ts < ?", (cutoff,)).rowcount
        db.commit()
    _last_purge = time.time()
    if calls or spans:
        logger.info("api_calls: purge retention (%d appels, %d spans)", calls, spans)
    return max(0, calls) + max(0, spans)


def _maybe_purge() -> int:
    """Purge au plus une fois par heure (appel hors verrou)."""
    if time.time() - _last_purge < 3600:
        return 0
    return purge_now()


def _conn() -> sqlite3.Connection:
    global _db
    if _db is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _db = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=10)
        _db.row_factory = sqlite3.Row
        _db.execute("PRAGMA journal_mode=WAL")
        _db.execute("PRAGMA synchronous=NORMAL")
        _db.executescript(SCHEMA)
        _db.executescript(SPANS_SCHEMA)
        _cols = {r[1] for r in _db.execute("PRAGMA table_info(api_calls)")}
        if "thread_id" not in _cols:
            _db.execute("ALTER TABLE api_calls ADD COLUMN thread_id TEXT")
        _db.execute("CREATE INDEX IF NOT EXISTS idx_ac_thread ON api_calls(thread_id)")
    return _db


def _insert(row: dict) -> None:
    global _count
    try:
        with _lock:
            db = _conn()
            cols = ",".join(row)
            marks = ",".join("?" * len(row))
            db.execute(f"INSERT INTO api_calls ({cols}) VALUES ({marks})", list(row.values()))
            _count += 1
            db.commit()
        _maybe_purge()
    except Exception as exc:
        logger.warning("api_calls: ecriture impossible: %s", exc)


def _insert_spans(request_id: str, spans: list, t0: float) -> None:
    if not spans or not request_id:
        return
    try:
        rows = [(request_id, i, s["name"], s["kind"], max(0.0, round((s["start"] - t0) * 1000, 1)),
                 s["dur_ms"], s["ok"], s.get("detail"), t0)
                for i, s in enumerate(sorted(spans, key=lambda x: x["start"]))]
        with _lock:
            db = _conn()
            db.executemany(
                "INSERT INTO api_spans (request_id,idx,name,kind,start_ms,dur_ms,ok,detail,ts) VALUES (?,?,?,?,?,?,?,?,?)", rows)
            db.commit()
    except Exception as exc:
        logger.warning("api_spans: ecriture impossible: %s", exc)


def mask_ip(value: str | None) -> str:
    """Masque une IP : IPv4 -> dernier octet a 0, IPv6 -> /48, invalide -> ""."""
    if not value:
        return ""
    try:
        addr = ipaddress.ip_address(str(value).strip())
    except ValueError:  # silent-ok: entree non-IP (hostname, "testclient")
        return ""
    if isinstance(addr, ipaddress.IPv4Address):
        parts = str(addr).split(".")
        parts[-1] = "0"
        return ".".join(parts)
    # IPv6 : on conserve les 48 premiers bits (prefixe reseau).
    masked = ipaddress.IPv6Address((int(addr) >> 80) << 80)
    return str(masked)


def _anonymize_enabled() -> bool:
    try:
        from core.settings import _get_setting

        return bool(_get_setting("privacy", "anonymize_ip", True))
    except Exception as exc:
        logger.debug("option d'anonymisation illisible, active par defaut: %s", exc)
        return True


def _mask_chain(value: str) -> str:
    parts = [mask_ip(p) for p in str(value or "").split(",")]
    return ",".join(p for p in parts if p)


def anonymize_existing() -> int:
    """Masque les IP deja stockees (idempotent). Retourne le nombre de lignes."""
    changed = 0
    with _lock:
        db = _conn()
        rows = db.execute(
            "SELECT id, ip, xff FROM api_calls WHERE (ip IS NOT NULL AND ip != '') "
            "OR (xff IS NOT NULL AND xff != '')"
        ).fetchall()
        updates = []
        for row in rows:
            new_ip = mask_ip(row["ip"]) if row["ip"] else ("" if row["ip"] is not None else None)
            new_xff = _mask_chain(row["xff"]) if row["xff"] else ""
            if new_ip != row["ip"] or new_xff != row["xff"]:
                updates.append((new_ip, new_xff, row["id"]))
        if updates:
            db.executemany("UPDATE api_calls SET ip=?, xff=? WHERE id=?", updates)
            db.commit()
            changed = len(updates)
    if changed:
        logger.info("api_calls: %d IP anonymisees", changed)
    return changed


def maybe_backfill() -> int:
    """Anonymise une seule fois les lignes anterieures a l'activation."""
    if not _anonymize_enabled():
        return 0
    if meta_get("privacy_backfill") == "1":
        return 0
    changed = anonymize_existing()
    meta_set("privacy_backfill", "1")
    return changed


def _real_ip(peer: str, headers: dict) -> str:
    try:
        if ipaddress.ip_address(peer).is_private:
            cand = (headers.get("x-real-ip") or (headers.get("x-forwarded-for") or "").split(",")[0]).strip()
            if cand:
                ipaddress.ip_address(cand)
                return cand
    except ValueError:
        logger.debug("IP client non analysable: %r", peer)
    return peer


def _skip(method: str, path: str) -> bool:
    if method == "OPTIONS" or path == "/" or path.startswith(SKIP_PREFIXES):
        return True
    return method == "GET" and (path.startswith("/threads") or path in ("/rag/status", "/rag/corpora", "/api"))


def _st(state, key):
    if isinstance(state, dict):
        return state.get(key)
    return getattr(state, key, None)


def _slim_sources(sources) -> list:
    out = []
    for s in (sources or [])[:12]:
        if isinstance(s, dict):
            out.append({k: str(s[k])[:200] for k in ("name", "source", "tool", "title", "url", "path") if s.get(k)})
        else:
            out.append({"name": str(s)[:200]})
    return out


_EXTRA_KEYS = ("results", "covered", "quality", "bm25", "entities", "refused")


def _extra_payload(meta: dict, llm: list) -> str:
    """`extra` : metadonnees d'appel, liste blanche explicite (ADR 0009).

    Aucun contenu (prompt/reponse) ne doit y entrer ; on n'ajoute que des
    champs scalaires connus quand ils sont presents.
    """
    payload: dict = {"llm": llm[:20]}
    for key in _EXTRA_KEYS:
        if meta.get(key) is not None:
            payload[key] = meta[key]
    return json.dumps(payload, default=str)


def record_http(scope, request_id: str, ctx: dict, status: int, duration_ms: float) -> None:
    method = scope.get("method", "")
    path = scope.get("path", "")
    if _skip(method, path):
        return
    state = scope.get("state") or {}
    client = _st(state, "client") or {}
    meta = {**(_st(state, "agent_metadata") or {}), **(ctx.get("meta") or {})}
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in (scope.get("headers") or [])}
    admin = "admin_session=" in headers.get("cookie", "")

    llm = ctx.get("llm") or []
    models: list = []
    for e in llm:
        if e.get("model") and e["model"] not in models:
            models.append(e["model"])
    model = meta.get("model") if meta.get("model") not in (None, "unknown") else (models[-1] if models else None)
    llm_errors = [e for e in llm if e.get("error")]
    error = ctx.get("error") or (llm_errors[-1]["error"] if llm_errors and status >= 400 else None)
    if not error and status >= 400:
        error = f"HTTP {status}"

    route = getattr(scope.get("route"), "path", None) or path
    ip_value = _real_ip((scope.get("client") or ("",))[0], headers)
    xff_value = (headers.get("x-forwarded-for") or headers.get("x-real-ip") or "")[:100]
    if _anonymize_enabled():
        ip_value = mask_ip(ip_value)
        xff_value = _mask_chain(xff_value)
    row = {
        "request_id": request_id,
        "ts": time.time(),
        "method": method,
        "route": route,
        "status": status,
        "ok": 1 if status < 400 else 0,
        "duration_ms": round(duration_ms, 1),
        "ip": ip_value,
        "xff": xff_value,
        "user_agent": headers.get("user-agent", "")[:200],
        "auth": "api_key" if client else ("admin" if admin else "anon"),
        "client_id": client.get("id") if isinstance(client, dict) else None,
        "app": (headers.get("x-app-name") or headers.get("x-title")
                or (client.get("name") if isinstance(client, dict) else None)
                or ("Admin UI" if admin else "Anonyme"))[:80],
        "model": model,
        "models": json.dumps(models),
        "provider": llm[-1].get("provider") if llm else None,
        "tokens_in": meta.get("tokens_in") or sum(e.get("prompt_tokens") or 0 for e in llm),
        "tokens_out": meta.get("tokens_out") or sum(e.get("completion_tokens") or 0 for e in llm),
        "cost": round(meta.get("cost") or sum(e.get("cost_usd") or 0 for e in llm), 6),
        "llm_calls": len(llm),
        "llm_errors": len(llm_errors),
        "cache_hit": 1 if meta.get("cached") else 0,
        "path": str(meta.get("path") or "")[:200],
        "thread_id": (str(meta.get("thread_id") or "")[:64] or None),
        "tools": ",".join(meta.get("tools_used") or [])[:300],
        "sources": json.dumps(_slim_sources(meta.get("sources"))),
        "error": error,
        "extra": _extra_payload(meta, llm),
    }
    if route == "/chat" and row.get("cost"):
        try:
            from core import llm_budget

            llm_budget.record(row["cost"])
        except Exception:
            logger.debug("budget LLM non debite", exc_info=True)
    _pool.submit(_insert, row)
    _pool.submit(_insert_spans, request_id, ctx.get("spans") or [], row["ts"] - duration_ms / 1000.0)


def export_client_calls(client_id: str, limit: int = 5000) -> list[dict]:
    """Exporte les appels API d'un client (RGPD)."""
    limit = max(1, min(int(limit or 5000), 20000))
    with _lock:
        rows = _conn().execute(
            "SELECT ts, method, route, status, duration_ms, model, tokens_in, tokens_out, "
            "cost, cache_hit, path, error FROM api_calls "
            "WHERE client_id=? ORDER BY ts DESC LIMIT ?",
            (client_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_client_calls(client_id: str) -> int:
    """Supprime les appels API d'un client (RGPD)."""
    with _lock:
        db = _conn()
        removed = db.execute("DELETE FROM api_calls WHERE client_id=?", (client_id,)).rowcount
        db.commit()
    return int(removed or 0)


def client_calls_today(client_id: str) -> int:
    """Nombre d'appels API du client depuis minuit (fuseau local)."""
    now = time.localtime()
    start = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))
    with _lock:
        row = _conn().execute(
            "SELECT COUNT(*) FROM api_calls WHERE client_id=? AND ts>=?",
            (client_id, start),
        ).fetchone()
    return int(row[0]) if row else 0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return float(ordered[index])


def client_analytics(client_id: str, since: float) -> dict:
    """Agrege les appels d'un client (tokens, cout, latence, modeles, sources)."""
    with _lock:
        rows = _conn().execute(
            "SELECT ts, status, duration_ms, tokens_in, tokens_out, cost, cache_hit, "
            "model, models, sources FROM api_calls "
            "WHERE client_id=? AND ts>=? ORDER BY ts ASC",
            (client_id, since),
        ).fetchall()

    requests = len(rows)
    errors = sum(1 for row in rows if int(row["status"] or 0) >= 400)
    durations = [float(row["duration_ms"] or 0) for row in rows]
    tokens_in = sum(int(row["tokens_in"] or 0) for row in rows)
    tokens_out = sum(int(row["tokens_out"] or 0) for row in rows)
    cost = round(sum(float(row["cost"] or 0) for row in rows), 6)
    cache_hits = sum(1 for row in rows if int(row["cache_hit"] or 0))
    models: dict[str, int] = {}
    sources: dict[str, int] = {}
    daily: dict[str, int] = {}

    for row in rows:
        day = time.strftime("%Y-%m-%d", time.localtime(float(row["ts"])))
        daily[day] = daily.get(day, 0) + 1
        try:
            model_list = json.loads(row["models"] or "[]")
        except (json.JSONDecodeError, TypeError):
            logger.debug("models invalides ignores", exc_info=True)
            model_list = []
        if row["model"]:
            model_list.append(row["model"])
        for name in set(str(item) for item in model_list if item):
            models[name] = models.get(name, 0) + 1
        try:
            source_list = json.loads(row["sources"] or "[]")
        except (json.JSONDecodeError, TypeError):
            logger.debug("sources invalides ignorees", exc_info=True)
            source_list = []
        for item in source_list:
            if isinstance(item, dict):
                name = item.get("source") or item.get("provider") or item.get("name")
            else:
                name = item
            if name:
                key = str(name)
                sources[key] = sources.get(key, 0) + 1

    return {
        "requests": requests,
        "errors": errors,
        "error_rate": round(errors * 100.0 / requests, 1) if requests else 0.0,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost": cost,
        "avg_ms": round(sum(durations) / requests, 1) if requests else 0.0,
        "p50_ms": round(_percentile(durations, 50), 1),
        "p95_ms": round(_percentile(durations, 95), 1),
        "cache_hits": cache_hits,
        "cache_rate": round(cache_hits * 100.0 / requests, 1) if requests else 0.0,
        "top_models": sorted(models.items(), key=lambda item: item[1], reverse=True)[:8],
        "top_sources": sorted(sources.items(), key=lambda item: item[1], reverse=True)[:8],
        "daily": [{"date": day, "requests": count} for day, count in sorted(daily.items())],
    }


def log_client_event(client_id: str, event: str, detail: str = "") -> None:
    """Journal d'audit local des actions sur une app."""
    with _lock:
        db = _conn()
        db.execute(
            "INSERT INTO client_audit(ts, client_id, event, detail) VALUES(?,?,?,?)",
            (time.time(), client_id, event, str(detail)[:1000]),
        )
        db.commit()


def recent_audit(limit: int = 50) -> list[dict]:
    """Derniers evenements d'audit, toutes apps confondues."""
    limit = max(1, min(int(limit or 50), 200))
    with _lock:
        rows = _conn().execute(
            "SELECT ts, client_id, event, detail FROM client_audit "
            "ORDER BY ts DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "ts": row["ts"],
            "client_id": row["client_id"],
            "event": row["event"],
            "detail": row["detail"] or "",
        }
        for row in rows
    ]


def client_audit(client_id: str, limit: int = 100) -> list[dict]:
    limit = max(1, min(int(limit or 100), 500))
    with _lock:
        rows = _conn().execute(
            "SELECT ts, event, detail FROM client_audit "
            "WHERE client_id=? ORDER BY ts DESC LIMIT ?",
            (client_id, limit),
        ).fetchall()
    return [
        {"ts": row["ts"], "event": row["event"], "detail": row["detail"] or ""}
        for row in rows
    ]
