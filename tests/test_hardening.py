"""Durcissement (audit 2026-12) : stabilite, Linux, securite."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import tarfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from routes.auth import _login_attempts, _sessions
from server import app

ROOT = Path(__file__).resolve().parent.parent


def _client() -> TestClient:
    _sessions.clear()
    _login_attempts.clear()
    return TestClient(app)


def _login(client: TestClient) -> str:
    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET

    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    return client.post("/admin/api/login", json=payload).json().get("csrf_token", "")


# --- H3 : repli cache quand Redis tombe ------------------------------------

def test_cache_redis_failure_falls_back_to_miss(monkeypatch):
    from core import cache
    import infra.state as state

    monkeypatch.setattr(cache, "_redis_enabled", lambda: True)

    def boom(*_a, **_k):
        raise ConnectionError("redis down")

    monkeypatch.setattr(state, "cache_get", boom)
    monkeypatch.setattr(state, "cache_set", boom)
    assert cache._get_cached("q", ["web"]) is None
    cache._set_cached("q", ["web"], "r")  # ne leve pas


# --- H1 : plug-in code hors boucle d'evenements ----------------------------

def test_code_plugin_run_executes_off_event_loop(monkeypatch):
    import routes.code_plugins as rcp
    from core import code_plugins

    seen: dict[str, object] = {}

    def fake_run(plugin_id, payload, *a, **k):
        seen["thread"] = threading.current_thread()
        return {"ok": True}

    monkeypatch.setattr(code_plugins, "run", fake_run)
    monkeypatch.setattr(rcp, "_require_premium", lambda: None)

    async def body():
        return {"input": 1}

    request = SimpleNamespace(json=body)

    async def main():
        seen["loop_thread"] = threading.current_thread()
        return await rcp.run_code_plugin("demo", request)

    assert asyncio.run(main()) == {"ok": True}
    assert seen["thread"] is not seen["loop_thread"]


# --- H2 : resolution DNS SSRF hors boucle ----------------------------------

def _record_thread(store: dict):
    def validate(url):
        store["thread"] = threading.current_thread()
        return {"safe": False, "reason": "test", "resolved_ips": []}

    return validate


def test_content_extractor_resolves_dns_off_loop(monkeypatch):
    from sources import content_extractor as ce

    seen: dict = {}
    monkeypatch.setattr(ce, "_should_skip", lambda url: False)
    monkeypatch.setattr(ce, "_validate_url_for_fetch", _record_thread(seen))

    async def main():
        seen["loop"] = threading.current_thread()
        return await ce._fetch_and_extract("https://example.com/a")

    assert asyncio.run(main()) is None
    assert seen["thread"] is not seen["loop"]


def test_send_test_webhook_resolves_dns_off_loop(monkeypatch):
    from core import events

    seen: dict = {}
    monkeypatch.setattr(events, "validate_url_for_fetch", _record_thread(seen))

    async def main():
        seen["loop"] = threading.current_thread()
        return await events.send_test_webhook("https://example.com/h")

    assert asyncio.run(main())["ok"] is False
    assert seen["thread"] is not seen["loop"]


def test_mcp_client_resolves_dns_off_loop(monkeypatch):
    from core import mcp_client

    seen: dict = {}
    monkeypatch.setattr(mcp_client, "validate_url_for_fetch", _record_thread(seen))

    async def main():
        seen["loop"] = threading.current_thread()
        with pytest.raises(mcp_client.MCPClientError):
            await mcp_client._post("https://example.com/mcp", "", {})

    asyncio.run(main())
    assert seen["thread"] is not seen["loop"]


# --- H4 : cle CSRF stable entre processus ----------------------------------

def test_csrf_key_persisted_and_shared(tmp_path):
    from routes.auth import _load_csrf_key

    path = tmp_path / "csrf.key"
    first = _load_csrf_key(path)
    second = _load_csrf_key(path)
    assert first == second and len(first) == 32
    assert (path.stat().st_mode & 0o777) == 0o600


# --- H5 : compteur de login borne ------------------------------------------

def test_login_attempts_map_is_bounded(monkeypatch):
    from routes import auth

    monkeypatch.setattr(auth, "_redis_sessions", lambda: False)
    _login_attempts.clear()
    old = 0.0
    for i in range(auth._LOGIN_MAX_KEYS + 50):
        _login_attempts[f"10.0.{i // 256}.{i % 256}"] = [old]
    assert auth._check_login_rate("203.0.113.9") is True
    assert len(_login_attempts) <= auth._LOGIN_MAX_KEYS
    _login_attempts.clear()


# --- H6 : sauvegarde dans data/backups, SQLite coherent --------------------

def test_backup_goes_to_data_dir_with_consistent_sqlite(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)
    monkeypatch.delenv("NWS_BACKUP_DIR", raising=False)
    data = tmp_path / "data"
    data.mkdir()
    db = sqlite3.connect(data / "threads.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE t (v INTEGER)")
    db.execute("INSERT INTO t VALUES (42)")
    db.commit()  # reste dans le WAL tant que la connexion vit

    client = _client()
    csrf = _login(client)
    created = client.post("/admin/data/backup", headers={"X-CSRF-Token": csrf})
    db.close()
    assert created.status_code == 200, created.text
    archive = data / "backups" / created.json()["name"]
    assert archive.is_file()
    assert not (tmp_path / "backups").exists()

    out = tmp_path / "x"
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(out, filter="data")
    copy = sqlite3.connect(out / "data" / "threads.db")
    assert copy.execute("SELECT v FROM t").fetchone() == (42,)
    copy.close()


# --- H7 : migration legacy sur .env en lecture seule -----------------------

def test_password_migration_tolerates_readonly_env(tmp_path):
    from core.password import migrate_legacy_password

    env = tmp_path / ".env"
    env.write_text("ADMIN_PASSWORD=s3cret-legacy\n")
    env.chmod(0o400)
    tmp_path.chmod(0o500)
    try:
        if os.access(env, os.W_OK):
            pytest.skip("root : lecture seule non simulable")
        result = migrate_legacy_password(env)
    finally:
        tmp_path.chmod(0o700)
        env.chmod(0o600)
    assert result["migrated"] is False
    assert result["password"] == "s3cret-legacy"


def test_password_migration_writes_atomically(tmp_path):
    from core.password import migrate_legacy_password

    env = tmp_path / ".env"
    env.write_text("FOO=1\nADMIN_PASSWORD=s3cret-legacy\n")
    env.chmod(0o600)
    assert migrate_legacy_password(env)["migrated"] is True
    text = env.read_text()
    assert "ADMIN_PASSWORD_HASH=$argon2" in text and "ADMIN_PASSWORD=" not in text
    assert (env.stat().st_mode & 0o777) == 0o600
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".env") and p != env]


# --- H8 : corps chunked borne + limite dediee aux plug-ins ------------------

def test_chunked_body_over_limit_is_rejected():
    client = _client()

    def gen():
        for _ in range(64):
            yield b"x" * 1024

    resp = client.post("/chat", content=gen(), headers={"Content-Type": "application/json"})
    assert resp.status_code == 413


def test_chunked_body_under_limit_reaches_handler():
    client = _client()

    def gen():
        yield b'{"username": "nobody", '
        yield b'"password": "wrong"}'

    resp = client.post("/admin/api/login", content=gen(), headers={"Content-Type": "application/json"})
    assert resp.status_code == 401  # corps rejoue : identifiants lus puis refuses


def test_code_plugin_install_has_larger_body_limit():
    from server import _body_limit

    assert _body_limit("/chat") == 10 * 1024
    assert _body_limit("/admin/code-plugins/install") >= 256 * 1024


# --- C1 : IP client non usurpable ------------------------------------------

def test_real_ip_header_ignored_when_forwarded_for_present():
    from routes.rate_limit import get_client_ip

    req = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.5"),
        headers={"x-real-ip": "1.2.3.4", "x-forwarded-for": "5.6.7.8"},
    )
    assert get_client_ip(req) == "172.18.0.5"


def test_deployment_does_not_trust_every_proxy():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert '"--forwarded-allow-ips", "*"' not in dockerfile
    compose = (ROOT / "docker-compose.yml").read_text()
    assert '"0.0.0.0:4500:4500"' not in compose
    nginx = (ROOT / "nginx.conf.example").read_text()
    assert "$proxy_add_x_forwarded_for" not in nginx


# --- C2 : /admin/env ne touche pas aux cles sensibles ----------------------

@pytest.mark.parametrize("key", [
    "ADMIN_PASSWORD_HASH", "ADMIN_TOTP_SECRET", "CODE_PLUGIN_PUBLIC_KEY",
    "ENVIRONMENT", "JWT_SECRET", "LD_PRELOAD", "PYTHONPATH", "PATH",
])
def test_admin_env_refuses_protected_keys(tmp_path, monkeypatch, key):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "ENV_FILE", tmp_path / ".env")
    before = os.environ.get(key)
    client = _client()
    csrf = _login(client)
    resp = client.post("/admin/env", json={key: "attaque"}, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200
    assert key in resp.json().get("rejected", [])
    assert not (tmp_path / ".env").exists() or key not in (tmp_path / ".env").read_text()
    assert os.environ.get(key) == before


def test_runtime_env_loader_skips_process_keys():
    from core.envfile import parse_env, is_process_key

    parsed = parse_env('A="quoted"\nB=\'x\'\nC=plain\n# c\nLD_PRELOAD=/x.so\n')
    assert parsed["A"] == "quoted" and parsed["B"] == "x" and parsed["C"] == "plain"
    assert is_process_key("LD_PRELOAD") and is_process_key("PYTHONPATH") and is_process_key("PATH")
    assert not is_process_key("TAVILY_API_KEY")


# --- M5 : SSRF, plages non globales ----------------------------------------

@pytest.mark.parametrize("ip", [
    "192.0.0.8", "198.18.0.1", "224.0.0.1", "240.0.0.1", "255.255.255.255",
    "64:ff9b::a00:1", "2002:a00:1::1", "ff02::1", "::",
])
def test_ssrf_blocks_non_global_ranges(ip):
    from core.ssrf import is_safe_ip

    assert is_safe_ip(ip) is False


def test_ssrf_allows_public_ip():
    from core.ssrf import is_safe_ip

    assert is_safe_ip("93.184.215.14") is True
    assert is_safe_ip("2606:4700:4700::1111") is True


# --- M7 : tiktoken charge paresseusement -----------------------------------

def test_tokens_encoding_is_lazy():
    import importlib

    from core import tokens

    importlib.reload(tokens)
    assert tokens._ENC is tokens._UNLOADED
    assert tokens.count("bonjour") > 0


# --- M8 : le GET 2FA n'expose pas le secret --------------------------------

def test_2fa_setup_get_does_not_leak_secret(monkeypatch):
    from routes import auth

    monkeypatch.setattr(auth, "ADMIN_TOTP_SECRET", "JBSWY3DPEHPK3PXP")
    client = _client()
    _login_with = {"username": "admin", "password": "admin123"}
    import pyotp

    _login_with["totp_code"] = pyotp.TOTP("JBSWY3DPEHPK3PXP").now()
    assert client.post("/admin/api/login", json=_login_with).status_code == 200
    data = client.get("/admin/api/2fa/setup").json()
    assert data["enabled"] is True
    assert "JBSWY3DPEHPK3PXP" not in str(data)


# --- B2 : pages de diagnostic protegees ------------------------------------

@pytest.mark.parametrize("page", ["/admin/test-pwa.html", "/admin/diag-pwa.html"])
def test_diag_pages_require_session(page):
    resp = _client().get(page, follow_redirects=False)
    assert resp.status_code in (302, 401)


# --- M13 : _write_env robuste si mkstemp echoue ----------------------------

def test_write_env_reports_original_error(tmp_path, monkeypatch):
    import tempfile

    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "ENV_FILE", tmp_path / ".env")

    def fail(*a, **k):
        raise PermissionError("ro")

    monkeypatch.setattr(tempfile, "mkstemp", fail)
    with pytest.raises(PermissionError):
        admin_mod._write_env({"FOO": "1"})


def test_read_env_strips_quotes(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    env = tmp_path / ".env"
    env.write_text('FOO="bar"\n')
    monkeypatch.setattr(admin_mod, "ENV_FILE", env)
    assert admin_mod._read_env()["FOO"] == "bar"


# --- B1 : hash non cryptographiques compatibles FIPS -----------------------

def test_non_security_hashes_flagged_for_fips():
    for rel in ("routes/api.py", "routes/admin.py"):
        text = (ROOT / rel).read_text()
        for algo in ("md5(", "sha1("):
            for line in text.splitlines():
                if f"hashlib.{algo}" in line or f"_lg_hl.{algo}" in line:
                    assert "usedforsecurity=False" in line, line
