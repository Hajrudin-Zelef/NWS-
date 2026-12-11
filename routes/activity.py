"""Activite API : agregats, exploration et logs des appels (table api_calls)."""
from __future__ import annotations

import csv
import io
import json
import logging
import time
from collections import defaultdict

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from core import activity_rollup as rollup
from core import api_calls as ac

logger = logging.getLogger("websearch-agent.activity")

router = APIRouter()

RANGES = {"1h": 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}
BUCKETS = {"1h": 300, "24h": 3600, "7d": 21600, "30d": 86400}
GROUPS = ("model", "app", "ip", "route", "status", "provider", "client_id")
METRICS = ("requests", "tokens", "cost", "errors", "latency")
COLS = "ts,route,status,ok,duration_ms,ip,app,model,provider,tokens_in,tokens_out,cost,cache_hit,client_id"


def _span(rng):
    if rng not in RANGES:
        rng = "24h"
    now = time.time()
    b = BUCKETS[rng]
    since = now - RANGES[rng]
    start = int(since // b) * b
    n = int((now - start) // b) + 1
    return rng, now, since, b, start, n


def _idx(ts, start, b, n):
    return max(0, min(n - 1, int((ts - start) // b)))


AI_SQL = " AND (model IS NOT NULL OR llm_calls>0)"


def _fetch(since, until, ai=False):
    with ac._lock:
        cur = ac._conn().execute(
            f"SELECT {COLS} FROM api_calls WHERE ts>=? AND ts<?" + (AI_SQL if ai else ""), (since, until))
        return [dict(r) for r in cur.fetchall()]


def _tok(r):
    return (r["tokens_in"] or 0) + (r["tokens_out"] or 0)


def _kpi(rows):
    n = len(rows)
    err = sum(1 for r in rows if not r["ok"])
    d = sorted(r["duration_ms"] or 0 for r in rows)

    def pct(p):
        return d[min(len(d) - 1, int(len(d) * p))] if d else 0

    return {
        "requests": n, "errors": err, "err5xx": sum(1 for r in rows if (r.get("status") or 0) >= 500), "err4xx": sum(1 for r in rows if 400 <= (r.get("status") or 0) < 500),
        "error_rate": round(err * 100 / n, 1) if n else 0,
        "tokens": sum(_tok(r) for r in rows),
        "cost": round(sum(r["cost"] or 0 for r in rows), 6),
        "p50": round(pct(0.5)), "p95": round(pct(0.95)),
        "cache_rate": round(sum(r["cache_hit"] or 0 for r in rows) * 100 / n, 1) if n else 0,
    }


def _top(rows, key, limit=8):
    g = defaultdict(lambda: {"calls": 0, "errors": 0, "tokens": 0, "cost": 0.0, "ms": 0.0})
    for r in rows:
        k = r[key] if r[key] not in (None, "") else "—"
        x = g[str(k)]
        x["calls"] += 1
        x["errors"] += 0 if r["ok"] else 1
        x["tokens"] += _tok(r)
        x["cost"] += r["cost"] or 0
        x["ms"] += r["duration_ms"] or 0
    out = [{"name": k, "calls": v["calls"], "errors": v["errors"], "tokens": v["tokens"],
            "cost": round(v["cost"], 6), "avg_ms": round(v["ms"] / v["calls"])} for k, v in g.items()]
    out.sort(key=lambda x: -x["calls"])
    return out[:limit]


def _overview_accelerated(rng, since, now, b, start, n, ai):
    """Vue agrégée (heures complètes) : séries et KPI sans scan du brut.

    Les champs qui exigent les lignes brutes (top, by_model, errors détaillées)
    ne sont pas disponibles : ils sont signalés dans `truncated_fields`.
    """
    rows = rollup.hours(since, now)
    if ai:
        rows = [r for r in rows if (r["llm_calls"] or 0) > 0]
    buckets = [start + i * b for i in range(n)]
    spark = {k: [0] * n for k in ("requests", "errors", "tokens", "cost")}
    lat_sum = [0.0] * n
    lat_n = [0] * n
    ok_s, err_s = [0] * n, [0] * n
    totals = {"requests": 0, "errors": 0, "tokens": 0, "cost": 0.0, "cache": 0, "p95": 0.0}
    for r in rows:
        i = _idx(r["hour"], start, b, n)
        calls = r["calls"] or 0
        spark["requests"][i] += calls
        spark["errors"][i] += r["errors"] or 0
        tokens = (r["tokens_in"] or 0) + (r["tokens_out"] or 0)
        spark["tokens"][i] += tokens
        spark["cost"][i] += r["cost"] or 0
        ok_s[i] += calls - (r["errors"] or 0)
        err_s[i] += r["errors"] or 0
        lat_sum[i] += r["sum_ms"] or 0
        lat_n[i] += calls
        totals["requests"] += calls
        totals["errors"] += r["errors"] or 0
        totals["tokens"] += tokens
        totals["cost"] += r["cost"] or 0
        totals["cache"] += r["cache_hits"] or 0
        totals["p95"] = max(totals["p95"], r["p95_ms"] or 0)
    spark["latency"] = [round(lat_sum[i] / lat_n[i]) if lat_n[i] else 0 for i in range(n)]
    nreq = totals["requests"]
    kpi = {
        "requests": nreq,
        "errors": totals["errors"],
        "error_rate": round(totals["errors"] * 100 / nreq, 1) if nreq else 0,
        "tokens": totals["tokens"],
        "cost": round(totals["cost"], 6),
        "p50": round(sum(lat_sum) / nreq) if nreq else 0,
        "p95": round(totals["p95"]),
        "cache_rate": round(totals["cache"] * 100 / nreq, 1) if nreq else 0,
    }
    return {
        "range": rng, "bucket": b, "buckets": buckets,
        "kpi": kpi, "prev": _kpi([]), "spark": spark,
        "by_model": {}, "by_status": {"ok": ok_s, "error": err_s},
        "top": {}, "errors": [],
        "approx": True,
        "truncated_fields": ["top", "by_model", "errors"],
    }


@router.get("/admin/api/activity/overview")
def overview(rng_q: str = Query("24h", alias="range"), ai: int = 0):
    rng, now, since, b, start, n = _span(rng_q)
    if rollup.enabled() and (now - since) > rollup.RAW_WINDOW:
        return _overview_accelerated(rng, since, now, b, start, n, bool(ai))
    span = RANGES[rng]
    rows = _fetch(since - span, now + 1, bool(ai))
    cur = [r for r in rows if r["ts"] >= since]
    prev = [r for r in rows if r["ts"] < since]
    buckets = [start + i * b for i in range(n)]

    spark = {k: [0] * n for k in ("requests", "errors", "err5xx", "tokens", "cost")}
    lat = [[] for _ in range(n)]
    ok_s, err_s = [0] * n, [0] * n
    counts = defaultdict(int)
    for r in cur:
        counts[r["model"] or "Sans LLM"] += 1
    top_models = [m for m, _ in sorted(counts.items(), key=lambda x: -x[1])[:6]]
    by_model = {m: [0] * n for m in top_models}
    by_model["Autres"] = [0] * n
    for r in cur:
        i = _idx(r["ts"], start, b, n)
        spark["requests"][i] += 1
        if r["ok"]:
            ok_s[i] += 1
        else:
            err_s[i] += 1
            spark["errors"][i] += 1
            if (r.get("status") or 0) >= 500:
                spark["err5xx"][i] += 1
        spark["tokens"][i] += _tok(r)
        spark["cost"][i] += r["cost"] or 0
        lat[i].append(r["duration_ms"] or 0)
        m = r["model"] or "Sans LLM"
        by_model[m if m in by_model else "Autres"][i] += 1
    spark["latency"] = [round(sum(x) / len(x)) if x else 0 for x in lat]
    if not any(by_model["Autres"]):
        del by_model["Autres"]

    with ac._lock:
        errors = [dict(r) for r in ac._conn().execute(
            "SELECT id,ts,route,status,app,model,error FROM api_calls "
            "WHERE ts>=? AND ok=0" + (AI_SQL if ai else "") + " ORDER BY ts DESC LIMIT 6", (since,))]
    return {
        "range": rng, "bucket": b, "buckets": buckets,
        "kpi": _kpi(cur), "prev": _kpi(prev), "spark": spark,
        "by_model": by_model, "by_status": {"ok": ok_s, "error": err_s},
        "top": {
            "model": _top([r for r in cur if r["model"]], "model"),
            "app": _top(cur, "app"), "ip": _top(cur, "ip"), "route": _top(cur, "route"),
        },
        "errors": errors, "errors_5xx": _errs5(since, ai),
    }


@router.get("/admin/api/activity/explore")
def explore(rng_q: str = Query("24h", alias="range"), metric: str = "requests",
            group: str = "model", top: int = 8, ai: int = 0):
    if metric not in METRICS:
        metric = "requests"
    if group not in GROUPS:
        group = "model"
    top = max(1, min(top, 15))
    rng, now, since, b, start, n = _span(rng_q)
    rows = _fetch(since, now + 1, bool(ai))
    cells = defaultdict(lambda: defaultdict(list))
    for r in rows:
        k = r[group]
        k = "—" if k in (None, "") else str(k)
        cells[k][_idx(r["ts"], start, b, n)].append(r)

    def val(lst):
        if metric == "requests":
            return len(lst)
        if metric == "errors":
            return sum(1 for r in lst if not r["ok"])
        if metric == "tokens":
            return sum(_tok(r) for r in lst)
        if metric == "cost":
            return round(sum(r["cost"] or 0 for r in lst), 6)
        return round(sum(r["duration_ms"] or 0 for r in lst) / len(lst)) if lst else 0

    table = []
    for k, bm in cells.items():
        allrows = [r for lst in bm.values() for r in lst]
        vals = [val(bm[i]) if i in bm else 0 for i in range(n)]
        nz = [v for v in vals if v]
        table.append({"name": k, "values": vals, "total": val(allrows),
                      "min": min(nz) if nz else 0, "max": max(nz) if nz else 0,
                      "avg": round(sum(nz) / len(nz), 6) if nz else 0})
    table.sort(key=lambda x: -x["total"])
    head, rest = table[:top], table[top:]
    if rest and metric != "latency":
        vals = [sum(x["values"][i] for x in rest) for i in range(n)]
        nz = [v for v in vals if v]
        head.append({"name": "Autres", "values": vals, "total": sum(x["total"] for x in rest),
                     "min": min(nz) if nz else 0, "max": max(nz) if nz else 0,
                     "avg": round(sum(nz) / len(nz), 6) if nz else 0})
    grand = sum(x["total"] for x in head) if metric != "latency" else 0
    return {
        "range": rng, "bucket": b, "buckets": [start + i * b for i in range(n)],
        "metric": metric, "group": group,
        "series": [{"name": x["name"], "values": x["values"]} for x in head],
        "table": [{"name": x["name"], "min": x["min"], "max": x["max"], "avg": x["avg"],
                   "total": x["total"], "share": round(x["total"] * 100 / grand, 1) if grand else None}
                  for x in head],
    }


SORTS = {"ts": "ts", "status": "status", "app": "app", "model": "model", "ip": "ip",
         "route": "route", "duration": "duration_ms",
         "tokens": "(COALESCE(tokens_in,0)+COALESCE(tokens_out,0))", "cost": "cost"}
LOG_COLS = ("id,ts,request_id,method,route,status,ok,duration_ms,ip,app,auth,model,provider,"
            "tokens_in,tokens_out,cost,cache_hit,thread_id,error")
EXPORT_MAX = 10000


def _log_filter(since, status, model, app, ip, q, ai):
    where, args = ["ts>=?"], [since]
    if ai:
        where.append("(model IS NOT NULL OR llm_calls>0)")
    if status == "ok":
        where.append("ok=1")
    elif status == "error":
        where.append("ok=0")
    elif status == "5xx":
        where.append("status>=500")
    elif status == "4xx":
        where.append("status>=400 AND status<500")
    for col, v in (("model", model), ("app", app), ("ip", ip)):
        if v:
            where.append(f"{col}=?")
            args.append(v)
    if q:
        where.append("(route LIKE ? OR error LIKE ? OR request_id LIKE ? OR tools LIKE ? OR thread_id LIKE ?)")
        args += [f"%{q}%"] * 5
    return " AND ".join(where), args


def _order(sort, direction):
    return f"ORDER BY {SORTS.get(sort, 'ts')} {'ASC' if direction == 'asc' else 'DESC'}, id DESC"


@router.get("/admin/api/activity/logs")
def logs(rng_q: str = Query("24h", alias="range"), status: str = "", model: str = "",
         app: str = "", ip: str = "", q: str = "", limit: int = 50, offset: int = 0, ai: int = 0,
         sort: str = "ts", direction: str = Query("desc", alias="dir")):
    rng, now, since, *_ = _span(rng_q)
    w, args = _log_filter(since, status, model, app, ip, q, ai)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    with ac._lock:
        db = ac._conn()
        total = db.execute(f"SELECT COUNT(*) FROM api_calls WHERE {w}", args).fetchone()[0]
        items = [dict(r) for r in db.execute(
            f"SELECT {LOG_COLS} FROM api_calls WHERE {w} {_order(sort, direction)} LIMIT ? OFFSET ?",
            args + [limit, offset])]
        facets = {}
        if offset == 0:
            for col in ("model", "app", "ip"):
                facets[col] = [r[0] for r in db.execute(
                    f"SELECT {col} FROM api_calls WHERE ts>=? AND {col} IS NOT NULL AND {col}!='' "
                    f"GROUP BY {col} ORDER BY COUNT(*) DESC LIMIT 30", (since,))]
    return {"total": total, "items": items, "facets": facets}


def _csv_cell(v):
    if v is None:
        return ""
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


@router.get("/admin/api/activity/export")
def export(rng_q: str = Query("24h", alias="range"), status: str = "", model: str = "",
           app: str = "", ip: str = "", q: str = "", ai: int = 0, sort: str = "ts",
           direction: str = Query("desc", alias="dir"), fmt: str = Query("csv", alias="format")):
    rng, now, since, *_ = _span(rng_q)
    w, args = _log_filter(since, status, model, app, ip, q, ai)
    with ac._lock:
        rows = [dict(r) for r in ac._conn().execute(
            f"SELECT {LOG_COLS} FROM api_calls WHERE {w} {_order(sort, direction)} LIMIT ?",
            args + [EXPORT_MAX])]
    for r in rows:
        r["date"] = datetime.fromtimestamp(r["ts"], timezone.utc).isoformat(timespec="seconds")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if fmt == "json":
        return Response(json.dumps(rows, ensure_ascii=False, default=str), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="logs-{stamp}.json"'})
    cols = ["date"] + LOG_COLS.split(",")
    buf = io.StringIO()
    cw = csv.writer(buf)
    cw.writerow(cols)
    for r in rows:
        cw.writerow([_csv_cell(r.get(c)) for c in cols])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="logs-{stamp}.csv"'})


@router.get("/admin/api/activity/trends")
def trends(rng_q: str = Query("24h", alias="range"), ai: int = 0):
    rng, now, since, b, start, n = _span(rng_q)
    rows = _fetch(since - RANGES[rng], now + 1, bool(ai))
    cur = [r for r in rows if r["ts"] >= since]
    prev = [r for r in rows if r["ts"] < since]

    def by_model(rs):
        g = defaultdict(list)
        for r in rs:
            g[r["model"] or "Sans LLM"].append(r)
        return g

    gc, gp = by_model(cur), by_model(prev)
    models = [{"name": m, "cur": _kpi(v), "prev": _kpi(gp.get(m, []))}
              for m, v in sorted(gc.items(), key=lambda x: -len(x[1]))[:12]]
    bk = [[] for _ in range(n)]
    for r in cur:
        bk[_idx(r["ts"], start, b, n)].append(r)
    ks = [_kpi(x) for x in bk]
    return {"range": rng, "bucket": b, "buckets": [start + i * b for i in range(n)],
            "kpi": _kpi(cur), "prev": _kpi(prev),
            "series": {"p95": [k["p95"] for k in ks], "error_rate": [k["error_rate"] for k in ks],
                       "requests": [k["requests"] for k in ks]},
            "models": models}


@router.get("/admin/api/activity/recent-errors")
def recent_errors(since: float = 0, minutes: int = 15):
    t = max(since, time.time() - max(1, min(minutes, 1440)) * 60)
    with ac._lock:
        n = ac._conn().execute(
            "SELECT COUNT(*) FROM api_calls WHERE ts>=? AND ok=0 AND status>=500", (t,)).fetchone()[0]
    return {"count": n, "since": t}


@router.get("/admin/api/activity/sources")
def sources_view(rng_q: str = Query("24h", alias="range")):
    rng, now, since, *_ = _span(rng_q)
    with ac._lock:
        rows = ac._conn().execute(
            "SELECT name,dur_ms,ok FROM api_spans WHERE kind='source' AND ts>=?", (since,)).fetchall()
    g = defaultdict(list)
    for r in rows:
        g[str(r["name"]).split(":", 1)[-1]].append((r["dur_ms"] or 0, r["ok"]))
    try:
        from core.circuit_breaker import circuit_breaker
        br = circuit_breaker.stats()
    except Exception:
        logger.debug("circuit breaker indisponible", exc_info=True)
        br = {}
    out = []
    for name, v in g.items():
        d = sorted(x[0] for x in v)
        n = len(v)
        err = sum(1 for x in v if not x[1])
        b = br.get(name, {})
        out.append({"name": name, "calls": n, "errors": err, "error_rate": round(err * 100 / n, 1),
                    "avg_ms": round(sum(d) / n), "p95_ms": round(d[min(n - 1, int(n * 0.95))]),
                    "state": b.get("state", "closed"), "failures": b.get("failures", 0),
                    "empties": b.get("empties", 0)})
    for name, b in br.items():
        if name not in g and b.get("state") == "open":
            out.append({"name": name, "calls": 0, "errors": 0, "error_rate": 0, "avg_ms": 0, "p95_ms": 0,
                        "state": "open", "failures": b.get("failures", 0), "empties": b.get("empties", 0)})
    out.sort(key=lambda x: (x["state"] != "open", -x["calls"]))
    return {"range": rng, "sources": out}


@router.get("/admin/api/activity/slow")
def slow(rng_q: str = Query("24h", alias="range"), by: str = "duration", limit: int = 10, ai: int = 0):
    rng, now, since, *_ = _span(rng_q)
    expr = {"duration": "duration_ms", "cost": "cost",
            "tokens": "(COALESCE(tokens_in,0)+COALESCE(tokens_out,0))"}.get(by, "duration_ms")
    limit = max(1, min(limit, 50))
    with ac._lock:
        items = [dict(r) for r in ac._conn().execute(
            "SELECT id,ts,request_id,route,status,app,model,duration_ms,cost,tokens_in,tokens_out,thread_id "
            f"FROM api_calls WHERE ts>=?{AI_SQL if ai else ''} ORDER BY {expr} DESC LIMIT ?", (since, limit))]
    return {"range": rng, "by": by, "items": items}


@router.get("/admin/api/activity/budget")
def budget():
    import calendar
    from core import llm_budget
    snap = llm_budget.snapshot()
    lt = time.localtime()
    start = time.mktime((lt.tm_year, lt.tm_mon, 1, 0, 0, 0, 0, 0, -1))
    dim = calendar.monthrange(lt.tm_year, lt.tm_mon)[1]
    cutoff = time.time() - rollup.RAW_WINDOW
    if rollup.enabled():
        # Au-dela de la fenetre brute : sommes horaires pre-calculees.
        with ac._lock:
            raw = ac._conn().execute(
                "SELECT ts,cost FROM api_calls WHERE ts>=? AND cost>0 ORDER BY ts",
                (max(start, cutoff),)).fetchall()
        hourly = rollup.hours(start, cutoff)
    else:
        with ac._lock:
            raw = ac._conn().execute(
                "SELECT ts,cost FROM api_calls WHERE ts>=? AND cost>0 ORDER BY ts", (start,)).fetchall()
        hourly = []
    daily = [0.0] * dim
    for r in hourly:
        daily[min(dim - 1, int((r["hour"] - start) // 86400))] += r["cost"] or 0
    for r in raw:
        daily[min(dim - 1, int((r["ts"] - start) // 86400))] += r["cost"]
    cum, t = [], 0.0
    for v in daily:
        t += v
        cum.append(round(t, 6))
    today = min(dim, int((time.time() - start) // 86400) + 1)
    elapsed = max((time.time() - start) / 86400, 1.0)
    forecast = round(snap["spent_usd"] / elapsed * dim, 4)
    return {"snapshot": snap, "days": dim, "today": today, "daily": [round(x, 6) for x in daily],
            "cumulative": cum[:today], "db_spent": round(t, 6), "forecast": forecast,
            "forecast_pct": round(forecast * 100 / snap["cap_usd"], 1) if snap["cap_usd"] else None}


@router.post("/admin/api/activity/anonymize-ips", summary="Anonymiser les IP stockees")
def anonymize_ips():
    """Masque les IP des lignes existantes (idempotent)."""
    updated = ac.anonymize_existing()
    ac.meta_set("privacy_backfill", "1")
    return {"updated": updated}


@router.get("/admin/api/activity/alerts")
def alerts_view():
    from core import alerts
    return {"active": alerts.evaluate(), "history": alerts.history(50), "config": alerts.config()}


@router.get("/admin/api/activity/call/{call_id}")
def call_detail(call_id: int):
    with ac._lock:
        r = ac._conn().execute("SELECT * FROM api_calls WHERE id=?", (call_id,)).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Appel introuvable")
    d = dict(r)
    for k in ("models", "sources", "extra"):
        try:
            d[k] = json.loads(d[k]) if d.get(k) else None
        except Exception:
            logger.debug("champ JSON invalide ignore: %s", k)
    with ac._lock:
        d["spans"] = [dict(x) for x in ac._conn().execute(
            "SELECT name,kind,start_ms,dur_ms,ok,detail FROM api_spans WHERE request_id=? ORDER BY idx",
            (d.get("request_id"),))]
    d["logs"] = _app_logs(d.get("request_id"), d.get("ts"), d.get("route"), d.get("status"))
    return d


def _app_logs(request_id, ts, route, status, limit=20):
    """Logs serveur (data/logs/app.jsonl) lies a un appel : par request_id, sinon par route et heure."""
    import pathlib
    import datetime as _dt
    p = pathlib.Path(__file__).resolve().parent.parent / "data" / "logs" / "app.jsonl"
    keys = ("ts", "level", "event", "msg", "exc_type", "exc_msg", "stack")
    by_id, by_time = [], []
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                hit_id = bool(request_id) and request_id in line
                hit_route = bool(route) and (status or 0) >= 500 and '"ERROR"' in line and route in line
                if not (hit_id or hit_route):
                    continue
                try:
                    j = json.loads(line)
                except ValueError:  # silent-ok: ligne de log tronquee
                    continue
                item = {k: (str(j[k])[:8000] if k == "stack" else j[k]) for k in keys if j.get(k)}
                if request_id and j.get("request_id") == request_id:
                    by_id.append(item)
                elif hit_route and j.get("route") == route and ts:
                    try:
                        t = _dt.datetime.fromisoformat(j["ts"]).timestamp()
                    except (ValueError, KeyError):  # silent-ok: horodatage absent
                        continue
                    if abs(t - ts) <= 5:
                        by_time.append(item)
    except OSError:
        logger.debug("journal applicatif illisible: %s", p)
        return []
    seen, merged = set(), []
    for it in by_id + by_time:
        k = (it.get("ts"), it.get("msg"))
        if k not in seen:
            seen.add(k)
            merged.append(it)
    merged.sort(key=lambda x: x.get("ts") or "")
    return merged[-limit:]


def _errs5(since, ai):
    with ac._lock:
        return [dict(r) for r in ac._conn().execute(
            "SELECT id,ts,route,status,app,model,error FROM api_calls WHERE ts>=? AND status>=500"
            + (AI_SQL if ai else "") + " ORDER BY ts DESC LIMIT 6", (since,))]
