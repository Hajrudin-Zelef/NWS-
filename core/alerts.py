"""Alertes : taux d'erreur 5xx, p95, budget LLM, anomalies (pic d'erreurs, IP trop active)."""
from __future__ import annotations

import asyncio
import logging
import time

from core import api_calls as ac

logger = logging.getLogger("websearch-agent.alerts")

DEFAULTS = {"error_rate_pct": 20.0, "p95_s": 30.0, "window_min": 15, "min_requests": 10,
            "budget_pct": 80.0, "ip_max_5min": 120, "cooldown_min": 60, "interval_s": 60}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, key TEXT, kind TEXT, severity TEXT,
    msg TEXT, value REAL, threshold REAL, notified INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_al_ts ON api_alerts(ts DESC);
"""


def _cfg(key):
    try:
        from core.settings import _get_setting
        return type(DEFAULTS[key])(_get_setting("alerts", key, DEFAULTS[key]))
    except Exception:
        logger.debug("seuil %s illisible, defaut utilise", key, exc_info=True)
        return DEFAULTS[key]


def config() -> dict:
    return {k: _cfg(k) for k in DEFAULTS}


def _mk(key, kind, severity, msg, value, threshold):
    return {"key": key, "kind": kind, "severity": severity, "msg": msg,
            "value": round(float(value), 2), "threshold": round(float(threshold), 2)}


def _p95(vals):
    d = sorted(vals)
    return d[min(len(d) - 1, int(len(d) * 0.95))] if d else 0.0


def evaluate(now=None) -> list:
    now = now or time.time()
    win = int(_cfg("window_min")) * 60
    out = []
    with ac._lock:
        db = ac._conn()
        rows = db.execute("SELECT status, duration_ms FROM api_calls WHERE ts>=?", (now - win,)).fetchall()
        base = db.execute(
            "SELECT COUNT(*), SUM(CASE WHEN status>=500 THEN 1 ELSE 0 END) FROM api_calls WHERE ts>=? AND ts<?",
            (now - 86400, now - win)).fetchone()
        ips = db.execute(
            "SELECT ip, COUNT(*) FROM api_calls WHERE ts>=? AND ip IS NOT NULL AND ip!='' "
            "GROUP BY ip ORDER BY 2 DESC LIMIT 5", (now - 300,)).fetchall()
    n = len(rows)
    if n >= int(_cfg("min_requests")):
        err = sum(1 for r in rows if (r[0] or 0) >= 500)
        rate = err * 100 / n
        thr = float(_cfg("error_rate_pct"))
        if rate > thr:
            out.append(_mk("error_rate", "error_rate", "critical",
                           f"Taux d'erreur 5xx {rate:.1f} % sur {win // 60} min ({err}/{n})", rate, thr))
        else:
            bn, be = base[0] or 0, base[1] or 0
            if bn >= 50:
                b = be * 100 / bn
                lim = max(3 * b, b + 10)
                if err >= 5 and rate > lim:
                    out.append(_mk("error_spike", "error_spike", "warning",
                                   f"Pic d'erreurs 5xx : {rate:.1f} % (habituel {b:.1f} %)", rate, lim))
        p95 = _p95([(r[1] or 0) for r in rows]) / 1000
        if p95 > float(_cfg("p95_s")):
            out.append(_mk("p95", "latency", "warning",
                           f"Latence p95 {p95:.1f} s sur {win // 60} min", p95, _cfg("p95_s")))
    try:
        from core import llm_budget
        s = llm_budget.snapshot()
        if s["cap_usd"] > 0:
            pct = s["spent_usd"] * 100 / s["cap_usd"]
            if pct >= float(_cfg("budget_pct")):
                out.append(_mk("budget", "budget", "critical" if pct >= 100 else "warning",
                               f"Budget LLM à {pct:.0f} % ({s['spent_usd']:.2f} / {s['cap_usd']:.2f} $)",
                               pct, _cfg("budget_pct")))
    except Exception:
        logger.debug("budget indisponible pour l'alerte", exc_info=True)
    for ip, c in ips:
        if c > int(_cfg("ip_max_5min")):
            out.append(_mk("ip:" + str(ip), "ip_abuse", "warning",
                           f"IP très active : {ip} ({c} requêtes / 5 min)", c, _cfg("ip_max_5min")))
    return out


def _ensure():
    with ac._lock:
        ac._conn().executescript(_SCHEMA)


def _log(a, notified):
    _ensure()
    with ac._lock:
        db = ac._conn()
        db.execute("INSERT INTO api_alerts (ts,key,kind,severity,msg,value,threshold,notified) VALUES (?,?,?,?,?,?,?,?)",
                   (time.time(), a["key"], a["kind"], a["severity"], a["msg"], a["value"], a["threshold"], notified))
        db.commit()


def history(limit: int = 50) -> list:
    _ensure()
    with ac._lock:
        return [dict(r) for r in ac._conn().execute(
            "SELECT ts,key,kind,severity,msg,value,threshold,notified FROM api_alerts ORDER BY ts DESC LIMIT ?",
            (max(1, min(limit, 200)),))]


async def run_loop() -> None:
    last: dict = {}
    await asyncio.sleep(30)
    while True:
        try:
            for a in await asyncio.to_thread(evaluate):
                if time.time() - last.get(a["key"], 0) < int(_cfg("cooldown_min")) * 60:
                    continue
                last[a["key"]] = time.time()
                notified = 0
                try:
                    from core.events import fire_webhook
                    await fire_webhook("alert." + a["kind"], a)
                    notified = 1
                except Exception as exc:
                    logger.warning("webhook alerte impossible: %s", exc)
                await asyncio.to_thread(_log, a, notified)
        except Exception as exc:
            logger.error("boucle d'alertes: %s", exc)
        await asyncio.sleep(max(15, int(_cfg("interval_s"))))
