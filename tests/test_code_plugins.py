"""P4 — plug-ins code signes, execution sandboxee et kill switch."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import code_plugins
from core.code_plugins import CodePluginError, code_hash, generate_keypair, sign_manifest

CODE = """
def run(value):
    return {"echo": value}
"""


@pytest.fixture(autouse=True)
def _sandbox_env(tmp_path, monkeypatch):
    private, public = generate_keypair()
    monkeypatch.setenv("CODE_PLUGINS_DIR", str(tmp_path / "plugins"))
    monkeypatch.setenv("CODE_PLUGIN_PUBLIC_KEY", public)
    monkeypatch.delenv("CODE_PLUGINS_KILL", raising=False)
    monkeypatch.setattr(code_plugins, "_UNSHARE_OK", None)
    return private


def _manifest(private: str, *, plugin_id: str = "hello", permissions=None, code: str = CODE):
    manifest = {
        "id": plugin_id,
        "name": "Hello",
        "version": "1.0.0",
        "description": "Plugin de test",
        "entrypoint": "main.py",
        "permissions": permissions if permissions is not None else ["network"],
        "code_sha256": code_hash(code),
    }
    return sign_manifest(manifest, private)


def test_install_rejects_bad_signature(_sandbox_env):
    manifest = _manifest(_sandbox_env)
    manifest["signature"] = "AAAA"
    with pytest.raises(CodePluginError):
        code_plugins.install(manifest, CODE)


def test_install_rejects_wrong_code_hash(_sandbox_env):
    manifest = _manifest(_sandbox_env)
    with pytest.raises(CodePluginError):
        code_plugins.install(manifest, CODE + "\n# tampered")


def test_install_rejects_invalid_id(_sandbox_env):
    manifest = _manifest(_sandbox_env, plugin_id="../evil")
    with pytest.raises(CodePluginError):
        code_plugins.install(manifest, CODE)


def test_install_list_and_delete(_sandbox_env):
    manifest = _manifest(_sandbox_env)
    view = code_plugins.install(manifest, CODE)
    assert view["id"] == "hello"
    assert view["verified"] is True
    assert code_plugins.list_plugins()[0]["id"] == "hello"

    code_plugins.delete("hello")
    assert code_plugins.list_plugins() == []


def test_run_is_blocked_by_kill_switch(_sandbox_env, monkeypatch):
    code_plugins.install(_manifest(_sandbox_env), CODE)
    monkeypatch.setenv("CODE_PLUGINS_KILL", "1")
    with pytest.raises(CodePluginError) as exc:
        code_plugins.run("hello", {"a": 1})
    assert exc.value.status == 403


def test_run_with_network_permission(_sandbox_env):
    code_plugins.install(_manifest(_sandbox_env), CODE)
    code_plugins.set_enabled(True)

    result = code_plugins.run("hello", {"a": 1})
    assert result["ok"] is True
    assert result["result"] == {"echo": {"a": 1}}


def test_run_without_network_refuses_when_isolation_unavailable(_sandbox_env, monkeypatch):
    code_plugins.install(_manifest(_sandbox_env, permissions=[]), CODE)
    code_plugins.set_enabled(True)
    monkeypatch.setattr(code_plugins, "_UNSHARE_OK", False)

    with pytest.raises(CodePluginError) as exc:
        code_plugins.run("hello", {})
    assert exc.value.status == 503
    assert "isolation" in str(exc.value).lower()


def test_run_timeout_kills_plugin(_sandbox_env):
    slow = "import time\n\ndef run(value):\n    time.sleep(10)\n    return value\n"
    code_plugins.install(_manifest(_sandbox_env, code=slow), slow)
    code_plugins.set_enabled(True)

    with pytest.raises(CodePluginError) as exc:
        code_plugins.run("hello", {}, timeout=1)
    assert exc.value.status == 504


def test_admin_api_install_and_run(_sandbox_env):
    from fastapi.testclient import TestClient

    from routes.auth import _login_attempts, _sessions
    from server import app

    _sessions.clear()
    _login_attempts.clear()
    http = TestClient(app)

    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET

    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    csrf = http.post("/admin/api/login", json=payload).json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}

    response = http.post(
        "/admin/code-plugins/toggle", json={"enabled": True}, headers=headers
    )
    assert response.status_code == 200

    manifest = _manifest(_sandbox_env)
    response = http.post(
        "/admin/code-plugins/install",
        json={"manifest": manifest, "code": CODE},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    response = http.post(
        "/admin/code-plugins/hello/run",
        json={"input": {"x": 2}},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"] == {"echo": {"x": 2}}

    listing = http.get("/admin/code-plugins")
    assert listing.status_code == 200
    assert listing.json()["enabled"] is True
    assert listing.json()["plugins"][0]["id"] == "hello"
