"""Sauvegarde puis restauration : bases, JSON, .env et checksums."""

from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(**extra):
    return {**os.environ, **extra}


def _make_app(tmp_path: Path) -> Path:
    app = tmp_path / "app"
    (app / "data").mkdir(parents=True)
    (app / ".env").write_text("ADMIN_USER=admin\nADMIN_PASSWORD=secret\n", encoding="utf-8")
    (app / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (app / "data" / "settings.json").write_text('{"general": {}}\n', encoding="utf-8")
    (app / "data" / "feedback.jsonl").write_text('{"type": "vote"}\n', encoding="utf-8")
    db = sqlite3.connect(app / "data" / "threads.db")
    db.execute("CREATE TABLE t (v TEXT)")
    db.execute("INSERT INTO t VALUES ('conversation')")
    db.commit()
    db.close()
    return app


def test_backup_then_restore_roundtrip(tmp_path):
    app = _make_app(tmp_path)
    dest = app / "backups" / "websearch-backup-test"

    subprocess.run(
        ["bash", str(ROOT / "backup.sh"), str(dest)],
        check=True, env=_env(APP_DIR=str(app)), capture_output=True,
    )

    archive = Path(str(dest) + ".tar.gz")
    assert archive.is_file()
    assert (dest / "MANIFEST.txt").is_file()
    assert (dest / "SHA256SUMS").is_file()
    assert (dest / ".env").stat().st_mode & 0o777 == 0o600
    assert oct(archive.stat().st_mode & 0o777) == "0o600"

    target = tmp_path / "restore"
    (target / "data").mkdir(parents=True)
    (target / ".env").write_text("ANCIEN=1\n", encoding="utf-8")

    subprocess.run(
        ["bash", str(ROOT / "restore.sh"), str(archive)],
        check=True, env=_env(APP_DIR=str(target), NO_SERVICE="1"), capture_output=True,
    )

    db = sqlite3.connect(target / "data" / "threads.db")
    assert db.execute("SELECT v FROM t").fetchone()[0] == "conversation"
    db.close()
    assert (target / "data" / "settings.json").read_text(encoding="utf-8") == '{"general": {}}\n'
    assert (target / "data" / "feedback.jsonl").read_text(encoding="utf-8") == '{"type": "vote"}\n'
    assert (target / ".env").read_text(encoding="utf-8").startswith("ADMIN_USER=admin")
    assert list(target.glob(".env.bak.*")), "l'ancien .env doit être conservé"


def test_restore_rejects_a_corrupted_archive(tmp_path):
    app = _make_app(tmp_path)
    dest = app / "backups" / "websearch-backup-corrupt"
    subprocess.run(
        ["bash", str(ROOT / "backup.sh"), str(dest)],
        check=True, env=_env(APP_DIR=str(app)), capture_output=True,
    )
    archive = Path(str(dest) + ".tar.gz")

    tamper = tmp_path / "tamper"
    tamper.mkdir()
    subprocess.run(["tar", "-xzf", str(archive), "-C", str(tamper)], check=True)
    (tamper / "websearch-backup-corrupt" / "data" / "settings.json").write_text(
        '{"altere": true}\n', encoding="utf-8")
    subprocess.run(
        ["bash", "-c", f"cd '{tamper / 'websearch-backup-corrupt'}' && tar -czf '{archive}' ."],
        check=True,
    )

    result = subprocess.run(
        ["bash", str(ROOT / "restore.sh"), str(archive)],
        env=_env(APP_DIR=str(tmp_path / "restore2"), NO_SERVICE="1"), capture_output=True,
    )
    assert result.returncode != 0
