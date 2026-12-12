"""
Journal des appels API : isolation de la base, rétention, anonymisation,
absence de contenu et agrégation horaire.

Ces tests utilisent une base temporaire (`API_CALLS_DB`), jamais celle de
production (`data/api_calls.db`).
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest

from core import api_calls as ac

PROD_DB = Path(__file__).resolve().parent.parent / "data" / "api_calls.db"


def _prod_fingerprint() -> tuple[float, int]:
    if not PROD_DB.exists():
        return (0.0, 0)
    return (PROD_DB.stat().st_mtime, PROD_DB.stat().st_size)


def _rows(db: Path, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _scope(path: str = "/chat", method: str = "POST", client=("127.0.0.1", 1234), headers=None):
    return {
        "method": method,
        "path": path,
        "client": client,
        "headers": headers or [],
        "state": {},
    }


@pytest.fixture()
def temp_db(tmp_path):
    """Bascule le journal sur une base jetable pour le test courant."""
    db = tmp_path / "api_calls.db"
    ac.configure(db)
    yield db
    ac.configure(ac.DB_PATH)


# ─── T1 : isolation par variable d'environnement ──────────────────────────


def test_db_path_comes_from_env():
    env_path = Path(os.environ["API_CALLS_DB"]).resolve()
    assert Path(ac.DB_PATH).resolve() == env_path
    assert Path(ac.DB_PATH).resolve() != PROD_DB.resolve()


def test_configure_switches_database(temp_db):
    assert Path(ac.DB_PATH) == temp_db
    assert temp_db.exists()


def test_testclient_requests_are_recorded_in_temp_db(temp_db):
    """Le bypass historique est supprime : le chemin reel est couvert."""
    before = _prod_fingerprint()
    ac.record_http(_scope(client=("testclient", 50000)), "req-testclient", ac.new_ctx(), 200, 12.0)
    ac.flush()

    rows = _rows(temp_db, "SELECT request_id, method, route FROM api_calls")
    assert any(r["request_id"] == "req-testclient" for r in rows)
    assert _prod_fingerprint() == before


def test_flush_waits_for_pending_writes(temp_db):
    for i in range(5):
        ac.record_http(_scope(), f"req-flush-{i}", ac.new_ctx(), 200, 5.0)
    ac.flush()
    count = _rows(temp_db, "SELECT COUNT(*) AS n FROM api_calls")[0]["n"]
    assert count == 5


def test_meta_table_exists(temp_db):
    tables = {r["name"] for r in _rows(temp_db, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "api_meta" in tables


# ─── T2 : index, retention configurable, purge ────────────────────────────


def test_indexes_present(temp_db):
    ac.flush()
    names = {r["name"] for r in _rows(temp_db, "PRAGMA index_list(api_calls)")}
    assert "idx_ac_ts_ok" in names
    assert "idx_ac_ip_ts" in names


def _insert_at(db_ts: float, request_id: str) -> None:
    """Insere une ligne datee (et un span) directement dans la base courante."""
    with ac._lock:
        c = ac._conn()
        c.execute(
            "INSERT INTO api_calls (request_id, ts, method, route, status, ok) VALUES (?,?,?,?,?,?)",
            (request_id, db_ts, "POST", "/chat", 200, 1),
        )
        c.execute(
            "INSERT INTO api_spans (request_id, idx, name, kind, start_ms, dur_ms, ok, ts) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (request_id, 0, "llm:x", "llm", 0.0, 1.0, 1, db_ts),
        )
        c.commit()


def test_retention_days_from_settings(temp_db):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"retention_days": 7}
    _save_settings(settings)
    assert ac.retention_days() == 7


def test_purge_respects_retention(temp_db, monkeypatch):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"retention_days": 2}
    _save_settings(settings)

    now = time.time()
    _insert_at(now - 10 * 86400, "old")
    _insert_at(now - 3600, "fresh")

    removed = ac.purge_now()
    ac.flush()
    assert removed >= 2  # 1 appel + 1 span anciens
    ids = {r["request_id"] for r in _rows(temp_db, "SELECT request_id FROM api_calls")}
    assert ids == {"fresh"}
    span_ids = {r["request_id"] for r in _rows(temp_db, "SELECT request_id FROM api_spans")}
    assert span_ids == {"fresh"}


def test_maybe_purge_is_throttled(temp_db, monkeypatch):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"retention_days": 1}
    _save_settings(settings)
    _insert_at(time.time() - 5 * 86400, "old")

    first = ac._maybe_purge()
    second = ac._maybe_purge()
    assert first >= 1
    assert second == 0


def test_meta_roundtrip(temp_db):
    ac.meta_set("privacy_backfill", "1")
    assert ac.meta_get("privacy_backfill") == "1"
    assert ac.meta_get("absent", "defaut") == "defaut"


# ─── T3 : anonymisation des IP ────────────────────────────────────────────


def test_mask_ipv4():
    assert ac.mask_ip("203.0.113.77") == "203.0.113.0"
    assert ac.mask_ip(" 10.1.2.3 ") == "10.1.2.0"


def test_mask_ipv6():
    assert ac.mask_ip("2001:db8:abcd:12::1") == "2001:db8:abcd::"
    assert ac.mask_ip("::1") == "::"


def test_mask_invalid():
    for value in ("", "testclient", "nope", None):
        assert ac.mask_ip(value) == ""


def test_write_masks_ip_and_xff_when_enabled(temp_db):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"anonymize_ip": True}
    _save_settings(settings)

    headers = [(b"x-real-ip", b"203.0.113.77"), (b"x-forwarded-for", b"203.0.113.77, 10.0.0.9")]
    ac.record_http(_scope(headers=headers, client=("172.18.0.1", 1)), "req-mask", ac.new_ctx(), 200, 3.0)
    ac.flush()
    row = _rows(temp_db, "SELECT ip, xff FROM api_calls WHERE request_id='req-mask'")[0]
    assert row["ip"] == "203.0.113.0"
    assert "77" not in (row["xff"] or "")
    assert row["xff"] == "203.0.113.0,10.0.0.0"


def test_write_keeps_ip_when_disabled(temp_db):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"anonymize_ip": False}
    _save_settings(settings)

    headers = [(b"x-real-ip", b"203.0.113.77")]
    ac.record_http(_scope(headers=headers, client=("172.18.0.1", 1)), "req-raw", ac.new_ctx(), 200, 3.0)
    ac.flush()
    row = _rows(temp_db, "SELECT ip FROM api_calls WHERE request_id='req-raw'")[0]
    assert row["ip"] == "203.0.113.77"


def test_anonymize_existing_and_backfill_once(temp_db):
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    settings["privacy"] = {"anonymize_ip": True}
    _save_settings(settings)

    with ac._lock:
        c = ac._conn()
        c.execute(
            "INSERT INTO api_calls (request_id, ts, ip, xff) VALUES (?,?,?,?)",
            ("legacy", time.time(), "198.51.100.42", "198.51.100.42"),
        )
        c.commit()

    updated = ac.anonymize_existing()
    assert updated == 1
    row = _rows(temp_db, "SELECT ip, xff FROM api_calls WHERE request_id='legacy'")[0]
    assert row["ip"] == "198.51.100.0"
    assert row["xff"] == "198.51.100.0"

    assert ac.anonymize_existing() == 0  # idempotent

    ac.meta_set("privacy_backfill", "0")
    ac.maybe_backfill()
    assert ac.meta_get("privacy_backfill") == "1"
    ac.maybe_backfill()  # ne rejoue pas
    assert ac.meta_get("privacy_backfill") == "1"


# ─── T4 : aucun prompt ni reponse en base ─────────────────────────────────

FORBIDDEN_COLUMNS = {"prompt", "response", "content", "message", "question", "body", "answer", "query"}


def test_schema_has_no_content_columns(temp_db):
    cols = {r["name"].lower() for r in _rows(temp_db, "PRAGMA table_info(api_calls)")}
    assert not (cols & FORBIDDEN_COLUMNS), cols & FORBIDDEN_COLUMNS
    span_cols = {r["name"].lower() for r in _rows(temp_db, "PRAGMA table_info(api_spans)")}
    assert not (span_cols & FORBIDDEN_COLUMNS), span_cols & FORBIDDEN_COLUMNS


def _all_text(db: Path) -> str:
    chunks = []
    for table in ("api_calls", "api_spans"):
        rows = _rows(db, f"SELECT * FROM {table}")
        for row in rows:
            chunks.extend(str(v) for v in tuple(row) if v is not None)
    return "\n".join(chunks)


def test_sentinel_never_stored(temp_db, monkeypatch):
    """Un contenu utilisateur ne doit jamais atterrir dans le journal."""
    from fastapi.testclient import TestClient

    from routes import api as api_routes
    from server import app

    sentinel = "SENTINELLE-INTERDITE-42"

    async def fake_agent(message, thread_id=None, request_id="", model_override=None, session=None, client_id=None, max_tools=1, skill_prompt=None):
        return {"response": "reponse factice", "refused": False, "thread_id": thread_id or "t1",
                "metadata": {"model": "test"}}

    monkeypatch.setattr(api_routes, "run_agent_async", fake_agent)
    with TestClient(app) as client:
        client.post("/chat", json={"message": sentinel})

    ac.flush()
    assert sentinel not in _all_text(temp_db)


def test_llm_log_metadata_only(temp_db):
    """Les entrees LLM stockees ne contiennent que des metadonnees."""
    ctx = ac.new_ctx()
    ctx["llm"].append({
        "kind": "synthesis", "model": "m1", "provider": "go",
        "duration_ms": 12.0, "prompt_tokens": 10, "completion_tokens": 5,
    })
    ac.record_http(_scope(), "req-llm", ctx, 200, 15.0)
    ac.flush()
    row = _rows(temp_db, "SELECT extra FROM api_calls WHERE request_id='req-llm'")[0]
    import json as _json

    extra = _json.loads(row["extra"])
    allowed = {"kind", "model", "provider", "duration_ms", "prompt_tokens", "completion_tokens", "cost_usd", "error"}
    for entry in extra["llm"]:
        assert set(entry) <= allowed, set(entry) - allowed


# ─── T5 : agrégation horaire ──────────────────────────────────────────────

from core import activity_rollup as rollup_mod


def _call(ts, request_id, ok=1, ms=10.0, tin=0, tout=0, cost=0.0, llm=0, cache=0):
    with ac._lock:
        c = ac._conn()
        c.execute(
            "INSERT INTO api_calls (request_id, ts, method, route, status, ok, duration_ms, "
            "tokens_in, tokens_out, cost, llm_calls, cache_hit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (request_id, ts, "POST", "/chat", 200 if ok else 500, ok, ms, tin, tout, cost, llm, cache),
        )
        c.commit()


def test_rollup_sums_and_p95(temp_db):
    base = 1_700_000_000 - (1_700_000_000 % 3600)
    for i in range(3):
        _call(base + i * 60, f"h1-{i}", ok=1 if i < 2 else 0, ms=[10, 20, 30][i], tin=10, tout=5, cost=0.1, llm=1, cache=1)
    _call(base + 3600 + 60, "h2-0", ok=1, ms=50, tin=1, tout=1, cost=0.5)

    inserted = rollup_mod.rollup(now=base + 3 * 3600)
    assert inserted == 2
    rows = {r["hour"]: r for r in rollup_mod.hours(base, base + 3 * 3600)}
    first = rows[base]
    assert first["calls"] == 3
    assert first["errors"] == 1
    assert first["tokens_in"] == 30
    assert first["tokens_out"] == 15
    assert abs(first["cost"] - 0.3) < 1e-9
    assert first["llm_calls"] == 3
    assert first["cache_hits"] == 3
    assert first["max_ms"] == 30
    assert first["p95_ms"] == 30
    assert rows[base + 3600]["calls"] == 1


def test_rollup_is_idempotent(temp_db):
    base = 1_700_010_000 - (1_700_010_000 % 3600)
    _call(base + 10, "idem")
    assert rollup_mod.rollup(now=base + 7200) == 1
    assert rollup_mod.rollup(now=base + 7200) == 1  # recalcule, pas de doublon
    rows = rollup_mod.hours(base, base + 7200)
    assert len(rows) == 1
    assert rows[0]["calls"] == 1


def test_rollup_excludes_current_hour(temp_db):
    now = 1_700_020_000
    base = now - (now % 3600)
    _call(base + 5, "current")
    assert rollup_mod.rollup(now=now) == 0
    assert rollup_mod.hours(base, base + 3600) == []


def test_rollup_disabled_below_threshold(temp_db, monkeypatch):
    monkeypatch.setattr(rollup_mod, "ROLLUP_THRESHOLD", 10_000)
    monkeypatch.setattr(rollup_mod, "_enabled_cache", (0.0, False))
    _call(time.time() - 7200, "below")
    assert rollup_mod.enabled() is False
    assert rollup_mod.rollup_if_needed() == 0


def test_rollup_enabled_above_threshold(temp_db, monkeypatch):
    monkeypatch.setattr(rollup_mod, "ROLLUP_THRESHOLD", 1)
    monkeypatch.setattr(rollup_mod, "_enabled_cache", (0.0, False))
    now = time.time()
    _call(now - 7200, "above")
    assert rollup_mod.enabled(now) is True
    assert rollup_mod.rollup_if_needed() >= 1


def test_overview_accelerated_uses_hourly(temp_db, monkeypatch):
    from routes import activity as activity_routes

    monkeypatch.setattr(rollup_mod, "ROLLUP_THRESHOLD", 1)
    monkeypatch.setattr(rollup_mod, "RAW_WINDOW", 0)
    monkeypatch.setattr(rollup_mod, "_enabled_cache", (0.0, False))

    now = time.time()
    _call(now - 3 * 3600, "old-1")
    _call(now - 2 * 3600, "old-2", ok=0)
    rollup_mod.rollup(now=now)

    data = activity_routes.overview("24h")
    assert data["approx"] is True
    assert data["truncated_fields"] == ["top", "by_model", "errors"]
    assert data["kpi"]["requests"] >= 2
    assert data["kpi"]["errors"] >= 1
    assert sum(data["spark"]["requests"]) >= 2


def test_budget_uses_hourly_when_enabled(temp_db, monkeypatch):
    from routes import activity as activity_routes

    monkeypatch.setattr(rollup_mod, "ROLLUP_THRESHOLD", 1)
    monkeypatch.setattr(rollup_mod, "RAW_WINDOW", 0)
    monkeypatch.setattr(rollup_mod, "_enabled_cache", (0.0, False))

    now = time.time()
    _call(now - 3 * 3600, "budget-1", cost=0.25)
    rollup_mod.rollup(now=now)

    data = activity_routes.budget()
    assert data["db_spent"] >= 0.25


# ─── T6 : section privacy validee par /admin/settings ────────────────────


def test_privacy_section_accepted(client):
    from routes.admin import _clean_section

    clean = _clean_section("privacy", {"anonymize_ip": False, "retention_days": 14})
    assert clean == {"anonymize_ip": False, "retention_days": 14}


def test_privacy_retention_bounds():
    from routes.admin import _clean_section

    assert _clean_section("privacy", {"retention_days": 0})["retention_days"] == 1
    assert _clean_section("privacy", {"retention_days": 9999})["retention_days"] == 365


def test_privacy_persisted_and_used(client):
    from core import api_calls as calls

    csrf = _login_admin(client)
    response = client.post(
        "/admin/settings",
        json={"privacy": {"anonymize_ip": True, "retention_days": 12}},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert "privacy" in response.json()["sections"]
    assert calls.retention_days() == 12


def _login_admin(client):
    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET, _login_attempts, _sessions

    _sessions.clear()
    _login_attempts.clear()
    from routes.rate_limit import _rate_history, _rate_lock

    with _rate_lock:
        _rate_history.clear()
    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    response = client.post("/admin/api/login", json=payload)
    return response.json().get("csrf_token", "") if response.status_code == 200 else ""


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from server import app

    return TestClient(app)


def test_privacy_ui_present():
    root = Path(__file__).resolve().parent.parent
    html = (root / "admin" / "index.html").read_text(encoding="utf-8")
    assert 'id="set-anonymize-ip"' in html
    assert 'id="set-retention-days"' in html
    assert "anonymizeExistingIps" in html
    js = (root / "admin" / "js" / "settings.js").read_text(encoding="utf-8")
    assert "privacy:" in js
    assert "/admin/api/activity/anonymize-ips" in js


# ─── Dashboard v3 : filtres 5xx/4xx, erreurs 5xx, logs d'un appel ──────────


def test_status_filter_5xx_and_4xx(temp_db):
    now = time.time()
    _insert_at(now - 60, "req-ok")
    with ac._lock:
        ac._conn().execute(
            "UPDATE api_calls SET status=200, ok=1 WHERE request_id='req-ok'")
        ac._conn().execute(
            "INSERT INTO api_calls (request_id, ts, method, route, status, ok, duration_ms) "
            "VALUES ('req-500', ?, 'GET', '/chat', 500, 0, 12.0)", (now - 30,))
        ac._conn().execute(
            "INSERT INTO api_calls (request_id, ts, method, route, status, ok, duration_ms) "
            "VALUES ('req-404', ?, 'GET', '/search', 404, 0, 8.0)", (now - 20,))
        ac._conn().commit()
    from routes.activity import _log_filter

    w5, p5 = _log_filter(now - 3600, "5xx", "", "", "", "", 0)
    w4, p4 = _log_filter(now - 3600, "4xx", "", "", "", "", 0)
    assert "status>=500" in w5
    assert "status>=400 AND status<500" in w4


def test_kpi_counts_5xx_separately():
    from routes.activity import _kpi

    base = {"tokens_in": 0, "tokens_out": 0, "cost": 0.0, "cache_hit": 0}
    rows = [
        {**base, "status": 500, "ok": 0, "duration_ms": 10},
        {**base, "status": 404, "ok": 0, "duration_ms": 10},
        {**base, "status": 200, "ok": 1, "duration_ms": 10},
    ]
    k = _kpi(rows)
    assert k["err5xx"] == 1
    assert k["err4xx"] == 1
    assert k["errors"] == 2


def test_call_detail_includes_logs(temp_db, monkeypatch):
    from routes import activity as activity_routes

    now = time.time()
    _insert_at(now, "abcdef1234567890")
    with ac._lock:
        ac._conn().execute(
            "UPDATE api_calls SET route='/chat', status=500, ok=0 WHERE request_id='abcdef1234567890'")
        ac._conn().commit()

    logs_dir = Path(temp_db).parent / "data" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "app.jsonl").write_text(
        '{"ts":"2026-01-01T00:00:00+00:00","level":"ERROR","event":"boom",'
        '"request_id":"abcdef1234567890","msg":"echec synthese"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(activity_routes, "__file__", str(Path(temp_db).parent / "routes" / "activity.py"))
    logs = activity_routes._app_logs("abcdef1234567890", now, "/chat", 500)
    assert logs and logs[0]["msg"] == "echec synthese"


# ─── extra : les metadonnees de porte doivent y figurer ───────────────────


def test_extra_payload_carries_rag_gate_fields():
    from core import api_calls as ac

    payload = json.loads(ac._extra_payload(
        {"results": 4, "covered": True, "quality": True, "bm25": 19.947, "entities": 1}, []))
    assert payload["quality"] is True
    assert payload["bm25"] == 19.947
    assert payload["entities"] == 1
    assert payload["covered"] is True


def test_extra_payload_keeps_false_quality():
    from core import api_calls as ac

    payload = json.loads(ac._extra_payload({"quality": False}, []))
    assert payload["quality"] is False


def test_extra_payload_omits_absent_fields():
    from core import api_calls as ac

    payload = json.loads(ac._extra_payload({"results": 0}, []))
    assert "quality" not in payload and "bm25" not in payload and "entities" not in payload
