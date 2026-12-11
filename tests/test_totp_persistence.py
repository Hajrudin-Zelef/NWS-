"""Le secret 2FA modifie depuis l'UI doit persister dans data/.env.

Regression : le .env de deploiement est monte en lecture seule, donc l'ancien
code echouait a ecrire le secret tout en le gardant en memoire — le code scanne
par l'utilisateur ne survivait pas au redemarrage suivant.
"""

from pathlib import Path

from routes import admin


def test_runtime_env_lives_in_data_dir():
    assert admin.ENV_FILE.parent.name == "data"


def test_write_then_read_roundtrip(tmp_path, monkeypatch):
    target = tmp_path / ".env"
    monkeypatch.setattr(admin, "ENV_FILE", target)

    admin._write_env({"ADMIN_TOTP_SECRET": "JBSWY3DPEHPK3PXP"})

    assert target.is_file()
    assert admin._read_env()["ADMIN_TOTP_SECRET"] == "JBSWY3DPEHPK3PXP"


def test_write_creates_parent_directory(tmp_path, monkeypatch):
    target = tmp_path / "data" / ".env"
    monkeypatch.setattr(admin, "ENV_FILE", target)

    admin._write_env({"ADMIN_TOTP_SECRET": "ABC"})

    assert Path(target).is_file()
