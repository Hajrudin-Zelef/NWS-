"""Diagnostic d'installation : vérifications lisibles, sans dépendance externe.

Chaque contrôle renvoie un `Check(status, name, detail)` avec status
`ok` / `warn` / `fail`. `run()` assemble le tout ; `scripts/doctor.py` s'en sert
pour la CLI et le bundle de support.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

PLACEHOLDERS = ("your-", "sk-your", "change_me", "xxx", "example")


@dataclass
class Check:
    name: str
    status: str
    detail: str


def _check(name: str, status: str, detail: str) -> Check:
    return Check(name=name, status=status, detail=detail)


def check_python(minimum: tuple[int, int] = (3, 11)) -> Check:
    current = sys.version_info[:2]
    status = "ok" if current >= minimum else "fail"
    return _check("python", status, f"{current[0]}.{current[1]} (minimum {minimum[0]}.{minimum[1]})")


def check_env(path: Path) -> Check:
    if not path.is_file():
        return _check("env", "fail", f"{path} absent")
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        return _check("env", "warn", f"permissions {mode:o} (attendu 600)")
    return _check("env", "ok", f"{path} (600)")


def check_private_file(path: Path, label: str) -> Check:
    """Fichier de configuration sensible : permissions attendues 600."""
    if not path.is_file():
        return _check(label, "warn", f"{path} absent")
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        return _check(label, "warn", f"permissions {mode:o} (attendu 600)")
    return _check(label, "ok", f"{path} (600)")


def security_warnings(root: Path) -> list[str]:
    """Avertissements de permissions à journaliser au démarrage."""
    checks = (
        check_env(root / ".env"),
        check_private_file(root / "data" / "settings.json", "settings-json"),
    )
    return [f"{check.name}: {check.detail}" for check in checks if check.status != "ok"]


def check_data_dir(path: Path) -> Check:
    if not path.is_dir():
        return _check("data", "fail", f"{path} absent")
    probe = path / ".doctor-write-test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:  # silent-ok: le diagnostic rapporte l'erreur
        return _check("data", "fail", f"{path} non inscriptible: {exc}")
    return _check("data", "ok", f"{path} inscriptible")


def check_disk(path: Path, min_free_mb: int = 500) -> Check:
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:  # silent-ok: le diagnostic rapporte l'erreur
        return _check("disk", "fail", f"disque illisible: {exc}")
    free_mb = usage.free // (1024 * 1024)
    status = "ok" if free_mb >= min_free_mb else "warn" if free_mb >= 100 else "fail"
    return _check("disk", status, f"{free_mb} Mo libres (seuil {min_free_mb} Mo)")


def check_sqlite(path: Path) -> Check:
    if not path.exists():
        return _check(f"sqlite:{path.name}", "warn", "absent")
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            result = db.execute("PRAGMA integrity_check").fetchone()
        finally:
            db.close()
    except sqlite3.Error as exc:  # silent-ok: le diagnostic rapporte l'erreur
        return _check(f"sqlite:{path.name}", "fail", f"illisible: {exc}")
    if not result or result[0] != "ok":
        return _check(f"sqlite:{path.name}", "fail", f"intégrité: {result[0] if result else 'inconnue'}")
    return _check(f"sqlite:{path.name}", "ok", "intégrité ok")


def check_keys(env: dict) -> Check:
    names = ("OPENCODE_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY")
    present = [name for name in names if _usable(env.get(name))]
    if present:
        return _check("clés LLM", "ok", ", ".join(present))
    return _check("clés LLM", "fail", "aucune clé OpenCode/OpenRouter/DeepSeek exploitable")


def _usable(value: str | None) -> bool:
    if not value:
        return False
    low = value.strip().lower()
    return bool(low) and not any(mark in low for mark in PLACEHOLDERS)


def check_searxng(url: str, timeout: float = 2.0) -> Check:
    if not url:
        return _check("searxng", "warn", "URL absente")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            status = response.status
    except Exception as exc:  # silent-ok: réseau, le diagnostic rapporte l'erreur
        return _check("searxng", "warn", f"{url} injoignable: {type(exc).__name__}")
    return _check("searxng", "ok" if status < 500 else "warn", f"{url} (HTTP {status})")


def check_service(url: str, timeout: float = 2.0) -> Check:
    if not url:
        return _check("service", "warn", "URL absente")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read(2000).decode("utf-8", "replace")
    except Exception as exc:  # silent-ok: le diagnostic rapporte l'erreur
        return _check("service", "warn", f"{url} injoignable: {type(exc).__name__}")
    if '"status":"ok"' in body or '"status": "ok"' in body:
        return _check("service", "ok", url)
    return _check("service", "warn", f"{url} répond sans status=ok")


def read_env_file(path: Path) -> dict:
    values = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("\"'")
    except OSError:  # silent-ok: .env absent -> aucune valeur
        return {}
    return values


def run(root: Path, searxng_url: str | None = None, service_url: str | None = None) -> list[Check]:
    data = root / "data"
    env_file = root / ".env"
    env = {**read_env_file(env_file), **os.environ}
    checks = [
        check_python(),
        check_env(env_file),
        check_data_dir(data),
        check_disk(data if data.exists() else root),
        check_sqlite(data / "threads.db"),
        check_sqlite(data / "api_calls.db"),
        check_keys(env),
        check_searxng(searxng_url or env.get("SEARXNG_URL", "")),
        check_service(service_url or "http://127.0.0.1:4500/health"),
    ]
    return checks


def report(checks: list[Check], as_json: bool = False) -> str:
    if as_json:
        return json.dumps([asdict(check) for check in checks], ensure_ascii=False)
    lines = []
    for check in checks:
        icon = {"ok": "ok", "warn": "warn", "fail": "FAIL"}.get(check.status, check.status)
        lines.append(f"[{icon:4}] {check.name}: {check.detail}")
    fails = sum(1 for check in checks if check.status == "fail")
    warns = sum(1 for check in checks if check.status == "warn")
    lines.append(f"\n{len(checks)} contrôles, {warns} avertissement(s), {fails} échec(s)")
    return "\n".join(lines)


def exit_code(checks: list[Check]) -> int:
    return 1 if any(check.status == "fail" for check in checks) else 0
