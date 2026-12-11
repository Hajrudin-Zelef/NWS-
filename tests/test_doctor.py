"""Contrôles du diagnostic d'installation."""

from __future__ import annotations

import json
import sqlite3

from core import doctor


def test_env_permissions(tmp_path):
    env = tmp_path / ".env"
    env.write_text("X=1\n", encoding="utf-8")

    env.chmod(0o600)
    assert doctor.check_env(env).status == "ok"

    env.chmod(0o644)
    assert doctor.check_env(env).status == "warn"

    assert doctor.check_env(tmp_path / "absent").status == "fail"


def test_sqlite_integrity(tmp_path):
    db_path = tmp_path / "ok.db"
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE t (v TEXT)")
    db.commit()
    db.close()
    assert doctor.check_sqlite(db_path).status == "ok"

    assert doctor.check_sqlite(tmp_path / "absent.db").status == "warn"

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"pas une base sqlite")
    assert doctor.check_sqlite(corrupt).status == "fail"


def test_keys_reject_placeholders():
    assert doctor.check_keys({}).status == "fail"
    assert doctor.check_keys({"OPENROUTER_API_KEY": "sk-your-key-here"}).status == "fail"
    assert doctor.check_keys({"DEEPSEEK_API_KEY": "sk-reelle-123"}).status == "ok"


def test_disk_check(tmp_path):
    assert doctor.check_disk(tmp_path).status == "ok"


def test_searxng_unreachable_is_a_warning(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("réseau")

    monkeypatch.setattr(doctor.urllib.request, "urlopen", boom)
    assert doctor.check_searxng("http://127.0.0.1:8080").status == "warn"


def test_run_and_json_report(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=sk-reelle\n", encoding="utf-8")
    (tmp_path / ".env").chmod(0o600)

    checks = doctor.run(tmp_path, searxng_url="", service_url="")
    payload = json.loads(doctor.report(checks, as_json=True))

    assert {item["name"] for item in payload} >= {"env", "data", "clés LLM"}
    assert "contrôles" in doctor.report(checks)


def test_private_file_permissions(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text("{}", encoding="utf-8")

    settings.chmod(0o600)
    assert doctor.check_private_file(settings, "settings.json").status == "ok"

    settings.chmod(0o640)
    assert doctor.check_private_file(settings, "settings.json").status == "warn"

    assert doctor.check_private_file(tmp_path / "absent", "settings.json").status == "warn"


def test_security_warnings_reports_open_files(tmp_path):
    (tmp_path / "data").mkdir()
    env = tmp_path / ".env"
    env.write_text("X=1\n", encoding="utf-8")
    settings = tmp_path / "data" / "settings.json"
    settings.write_text("{}\n", encoding="utf-8")

    env.chmod(0o600)
    settings.chmod(0o600)
    assert doctor.security_warnings(tmp_path) == []

    env.chmod(0o644)
    warnings = doctor.security_warnings(tmp_path)
    assert len(warnings) == 1
    assert "env" in warnings[0]
