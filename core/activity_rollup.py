"""
Agrégation horaire du journal d'appels.

Activée uniquement quand la table brute dépasse `ACTIVITY_ROLLUP_THRESHOLD`
(1 000 000 de lignes par défaut) : la table `api_hourly` permet alors aux vues
`overview` et `budget` de lire les tranches anciennes sans scanner le brut.

La tâche est idempotente : chaque heure complète est recalculée puis upsertée.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time

from core import api_calls as ac

logger = logging.getLogger("websearch-agent.rollup")

ROLLUP_THRESHOLD = int(os.getenv("ACTIVITY_ROLLUP_THRESHOLD", "1000000"))
RAW_WINDOW = int(os.getenv("ACTIVITY_RAW_WINDOW", str(72 * 3600)))
_ENABLED_TTL = 300.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_hourly (
    hour INTEGER PRIMARY KEY,
    calls INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost REAL NOT NULL DEFAULT 0,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    cache_hits INTEGER NOT NULL DEFAULT 0,
    sum_ms REAL NOT NULL DEFAULT 0,
    max_ms REAL NOT NULL DEFAULT 0,
    p95_ms REAL NOT NULL DEFAULT 0
);
"""

_enabled_cache: tuple[float, bool] = (0.0, False)


def _ensure() -> None:
    with ac._lock:
        ac._conn().executescript(SCHEMA)
        ac._conn().commit()


def _count() -> int:
    with ac._lock:
        return int(ac._conn().execute("SELECT COUNT(*) FROM api_calls").fetchone()[0])


def enabled(now: float | None = None) -> bool:
    """Vrai si le volume justifie l'agrégation (cache 5 min)."""
    global _enabled_cache
    now = now or time.time()
    ts, value = _enabled_cache
    if now - ts < _ENABLED_TTL:
        return value
    try:
        value = _count() >= ROLLUP_THRESHOLD
    except Exception as exc:
        logger.warning("comptage api_calls impossible: %s", exc)
        value = False
    _enabled_cache = (now, value)
    return value


def _hour(ts: float) -> int:
    return int(ts // 3600) * 3600


_AGG_SQL = """
WITH base AS (
    SELECT CAST(ts/3600 AS INTEGER)*3600 AS h, duration_ms, ok, tokens_in, tokens_out,
           cost, llm_calls, cache_hit
    FROM api_calls WHERE ts>=? AND ts<?
),
agg AS (
    SELECT h, COUNT(*) AS calls,
           SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END) AS errors,
           SUM(COALESCE(tokens_in,0)) AS tokens_in,
           SUM(COALESCE(tokens_out,0)) AS tokens_out,
           SUM(COALESCE(cost,0)) AS cost,
           SUM(COALESCE(llm_calls,0)) AS llm_calls,
           SUM(COALESCE(cache_hit,0)) AS cache_hits,
           SUM(COALESCE(duration_ms,0)) AS sum_ms,
           MAX(COALESCE(duration_ms,0)) AS max_ms
    FROM base GROUP BY h
),
ranked AS (
    SELECT h, duration_ms,
           ROW_NUMBER() OVER (PARTITION BY h ORDER BY duration_ms) AS rn,
           COUNT(*) OVER (PARTITION BY h) AS n
    FROM base
),
p95 AS (
    SELECT h, COALESCE(duration_ms,0) AS p95_ms FROM ranked
    WHERE rn = CAST(0.95 * n AS INTEGER) + 1
)
SELECT a.*, COALESCE(p.p95_ms, a.max_ms) AS p95_ms FROM agg a LEFT JOIN p95 p ON p.h=a.h
ORDER BY a.h
"""


def rollup(now: float | None = None) -> int:
    """Agrège les heures complètes depuis la dernière heure connue."""
    now = now or time.time()
    end = _hour(now)  # heure courante exclue (incomplète)
    _ensure()
    with ac._lock:
        db = ac._conn()
        row = db.execute("SELECT MAX(hour) AS h FROM api_hourly").fetchone()
        last = int(row["h"]) if row and row["h"] else 0
        oldest = db.execute("SELECT MIN(ts) AS t FROM api_calls").fetchone()
        if not oldest or oldest["t"] is None:
            return 0
        start = max(_hour(oldest["t"]), last or 0)
        if start >= end:
            return 0
        rows = [dict(r) for r in db.execute(_AGG_SQL, (start, end)).fetchall()]
        if not rows:
            return 0
        db.executemany(
            "INSERT INTO api_hourly (hour, calls, errors, tokens_in, tokens_out, cost, "
            "llm_calls, cache_hits, sum_ms, max_ms, p95_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(hour) DO UPDATE SET calls=excluded.calls, errors=excluded.errors, "
            "tokens_in=excluded.tokens_in, tokens_out=excluded.tokens_out, cost=excluded.cost, "
            "llm_calls=excluded.llm_calls, cache_hits=excluded.cache_hits, "
            "sum_ms=excluded.sum_ms, max_ms=excluded.max_ms, p95_ms=excluded.p95_ms",
            [
                (
                    r["h"], r["calls"], r["errors"], r["tokens_in"], r["tokens_out"],
                    r["cost"], r["llm_calls"], r["cache_hits"], r["sum_ms"], r["max_ms"],
                    r["p95_ms"],
                )
                for r in rows
            ],
        )
        db.commit()
    logger.info("rollup: %d heures agregees", len(rows))
    return len(rows)


def rollup_if_needed() -> int:
    if not enabled():
        return 0
    return rollup()


def hours(since: float, until: float) -> list[dict]:
    """Heures agrégées disponibles dans [since, until)."""
    _ensure()
    with ac._lock:
        return [
            dict(r)
            for r in ac._conn().execute(
                "SELECT * FROM api_hourly WHERE hour>=? AND hour<? ORDER BY hour",
                (_hour(since), until),
            ).fetchall()
        ]


async def run_loop() -> None:
    await asyncio.sleep(60)
    while True:
        try:
            await asyncio.to_thread(rollup_if_needed)
        except Exception as exc:
            logger.error("boucle d'agregation: %s", exc)
        await asyncio.sleep(900)
