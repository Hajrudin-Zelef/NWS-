"""Santé système du conteneur — cgroup v2 + /proc, sans dépendance externe.

Un échantillonneur léger tourne toutes les 5 s et conserve 1 h d'historique
(720 points) pour les sparklines. L'endpoint admin lit le dernier échantillon.
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import threading
import time
from collections import deque
from pathlib import Path

logger = logging.getLogger("websearch-agent.system")

BASE_DIR = Path(__file__).resolve().parent.parent
CGROUP = Path("/sys/fs/cgroup")
_SAMPLE_INTERVAL = 5
_PING_INTERVAL = 15
_SAMPLES: deque[dict] = deque(maxlen=720)
_LOCK = threading.Lock()
_THREAD_STARTED = False
_STARTED_AT = time.time()
_PREV: dict = {"ts": None, "cpu": None}
_DEPS: dict = {"at": 0.0, "db": None, "searxng": None}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:  # silent-ok: lecture optionnelle
        return ""


def _int_file(path: Path):
    raw = _read(path)
    if not raw or raw == "max":
        return None
    try:
        return int(raw.split()[0])
    except (TypeError, ValueError):  # silent-ok: lecture optionnelle
        return None


def _flat(path: Path) -> dict:
    out = {}
    for line in _read(path).splitlines():
        parts = line.split()
        if len(parts) >= 2:
            try:
                out[parts[0]] = int(parts[1])
            except ValueError:  # silent-ok: lecture optionnelle
                continue
    return out


def _cpu() -> dict:
    stat = _flat(CGROUP / "cpu.stat")
    usec = stat.get("usage_usec")
    max_raw = _read(CGROUP / "cpu.max").split()
    limit = None
    if len(max_raw) == 2 and max_raw[0] != "max":
        try:
            limit = round(int(max_raw[0]) / int(max_raw[1]), 2)
        except (ValueError, ZeroDivisionError):  # silent-ok: lecture optionnelle
            limit = None
    now = time.time()
    pct = 0.0
    if usec is not None and _PREV["cpu"] is not None and _PREV["ts"]:
        elapsed = now - _PREV["ts"]
        if elapsed > 0:
            pct = max(0.0, (usec - _PREV["cpu"]) / 1e6 / elapsed * 100)
            if limit:
                pct = min(pct, limit * 100)
    _PREV["ts"], _PREV["cpu"] = now, usec
    return {
        "pct": round(pct, 1),
        "limit": limit,
        "throttled": stat.get("nr_throttled", 0),
        "throttled_ms": round((stat.get("throttled_usec", 0) or 0) / 1000, 1),
    }


def _meminfo_total() -> int | None:
    for line in _read(Path("/proc/meminfo")).splitlines():
        if line.startswith("MemTotal:"):
            try:
                return int(line.split()[1]) * 1024
            except (IndexError, ValueError):  # silent-ok: lecture optionnelle
                return None
    return None


def _memory() -> dict:
    used = _int_file(CGROUP / "memory.current")
    total = _int_file(CGROUP / "memory.max")
    if total is None:
        total = _meminfo_total()
    events = _flat(CGROUP / "memory.events")
    pct = round(used / total * 100, 1) if used and total else None
    return {
        "used": used,
        "total": total,
        "pct": pct,
        "oom": events.get("oom", 0),
        "oom_kill": events.get("oom_kill", 0),
    }


def _disk() -> dict:
    target = BASE_DIR / "data"
    try:
        usage = shutil.disk_usage(str(target if target.exists() else BASE_DIR))
    except OSError:  # silent-ok: lecture optionnelle
        return {"used": None, "total": None, "free": None, "pct": None}
    return {
        "used": usage.used,
        "total": usage.total,
        "free": usage.free,
        "pct": round(usage.used / usage.total * 100, 1) if usage.total else None,
    }


def _temperature() -> dict | None:
    best = None
    for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
        raw = _int_file(zone / "temp")
        if raw is None:
            continue
        celsius = raw / 1000
        if not 0 < celsius < 150:
            continue
        if best is None or celsius > best["c"]:
            best = {"c": round(celsius, 1), "source": _read(zone / "type") or "thermal"}
    if best:
        return best
    # Certains hôtes n'exposent que hwmon (coretemp).
    for chip in Path("/sys/class/hwmon").glob("hwmon*"):
        name = _read(chip / "name") or "hwmon"
        for inp in chip.glob("temp*_input"):
            raw = _int_file(inp)
            if raw is None:
                continue
            celsius = raw / 1000
            if 0 < celsius < 150 and (best is None or celsius > best["c"]):
                best = {"c": round(celsius, 1), "source": name}
    return best


def _proc_status() -> dict:
    out = {}
    for line in _read(Path("/proc/self/status")).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip()
    try:
        threads = int(out.get("Threads", 0))
    except ValueError:  # silent-ok: lecture optionnelle
        threads = 0
    try:
        fds = len(os.listdir("/proc/self/fd"))
    except OSError:  # silent-ok: lecture optionnelle
        fds = None
    return {"threads": threads, "fds": fds}


def _host_uptime() -> float | None:
    raw = _read(Path("/proc/uptime")).split()
    try:
        return round(float(raw[0]), 1) if raw else None
    except ValueError:  # silent-ok: lecture optionnelle
        return None


def _concurrency() -> dict:
    try:
        from core.concurrency import limiter

        snap = limiter.snapshot()
        return {"active": snap.get("active", 0), "limit": snap.get("global_limit")}
    except Exception:  # silent-ok: lecture optionnelle
        return {"active": None, "limit": None}


def _ping_db() -> dict:
    path = BASE_DIR / "data" / "threads.db"
    start = time.perf_counter()
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
        try:
            conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        return {"ok": True, "ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        logger.debug("ping SQLite impossible", exc_info=True)
        return {"ok": False, "ms": round((time.perf_counter() - start) * 1000, 1),
                "error": type(exc).__name__}


def _ping_searxng() -> dict:
    base = (os.getenv("SEARXNG_URL") or "").rstrip("/")
    if not base:
        return {"ok": None, "ms": None}
    import requests

    start = time.perf_counter()
    for suffix in ("/healthz", "/"):
        try:
            response = requests.get(base + suffix, timeout=1.5)
            if response.status_code < 500:
                return {"ok": response.status_code < 400,
                        "ms": round((time.perf_counter() - start) * 1000, 1),
                        "status": response.status_code}
        except Exception:  # silent-ok: lecture optionnelle
            continue
    return {"ok": False, "ms": round((time.perf_counter() - start) * 1000, 1)}


def _pings() -> dict:
    now = time.time()
    if now - _DEPS["at"] >= _PING_INTERVAL:
        _DEPS.update(at=now, db=_ping_db(), searxng=_ping_searxng())
    return {"db": _DEPS["db"], "searxng": _DEPS["searxng"]}


def snapshot() -> dict:
    now = time.time()
    cpu = _cpu()
    mem = _memory()
    disk = _disk()
    proc = _proc_status()
    pids_current = _int_file(CGROUP / "pids.current")
    pids_max = _int_file(CGROUP / "pids.max")
    try:
        load = [round(v, 2) for v in os.getloadavg()]
    except OSError:  # silent-ok: lecture optionnelle
        load = []
    return {
        "ts": now,
        "uptime_s": round(now - _STARTED_AT, 1),
        "port": os.getenv("PORT", "4500"),
        "host_uptime_s": _host_uptime(),
        "cpu": cpu,
        "memory": mem,
        "disk": disk,
        "temperature": _temperature(),
        "load": load,
        "threads": proc["threads"],
        "fds": proc["fds"],
        "pids": {"current": pids_current, "max": pids_max},
        "concurrency": _concurrency(),
        "deps": _pings(),
    }


def get_health() -> dict:
    with _LOCK:
        current = dict(_SAMPLES[-1]) if _SAMPLES else snapshot()
        history = [
            {
                "ts": sample.get("ts"),
                "cpu": (sample.get("cpu") or {}).get("pct"),
                "memory": (sample.get("memory") or {}).get("pct"),
                "disk": (sample.get("disk") or {}).get("pct"),
                "temp": (sample.get("temperature") or {}).get("c"),
            }
            for sample in _SAMPLES
        ]
    return {"current": current, "history": history}


def _loop() -> None:
    while True:
        try:
            sample = snapshot()
            with _LOCK:
                _SAMPLES.append(sample)
        except Exception:
            logger.warning("échantillon système impossible", exc_info=True)
        time.sleep(_SAMPLE_INTERVAL)


def start_sampler() -> None:
    global _THREAD_STARTED
    if _THREAD_STARTED:
        return
    _THREAD_STARTED = True
    try:
        with _LOCK:
            _SAMPLES.append(snapshot())
    except Exception:
        logger.warning("échantillon système initial impossible", exc_info=True)
    threading.Thread(target=_loop, daemon=True, name="system-health").start()
