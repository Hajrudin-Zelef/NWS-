"""Plug-ins code v2 : manifeste signe, execution isolee, kill switch.

Modele de securite :

- un manifeste signe Ed25519 par une cle publique de confiance
  (`CODE_PLUGIN_PUBLIC_KEY`) est obligatoire ;
- le hash du code est verifie avant chaque execution ;
- execution dans un sous-processus `python -I -S -B`, avec limites CPU /
  memoire / fichiers / descripteurs et timeout ;
- isolation reseau par `unshare -n` si la permission `network` n'est pas
  declaree (fail-closed si l'isolation est indisponible) ;
- aucun secret d'application dans l'environnement du processus ;
- kill switch global (`code_plugins.enabled` + `CODE_PLUGINS_KILL`).

Ce bac a sable est une isolation de processus, pas une frontiere de securite
contre du code malveillant : n'installer que des plug-ins signes par une source
de confiance.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

logger = logging.getLogger("websearch-agent.code_plugins")

RUNNER = Path(__file__).resolve().parent / "code_plugin_runner.py"
PLUGIN_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
ALLOWED_PERMISSIONS = {"network"}
MAX_CODE_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 256 * 1024
DEFAULT_TIMEOUT = 5.0
MAX_MEMORY_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 10 * 1024 * 1024

_UNSHARE_OK: bool | None = None


class CodePluginError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def base_dir() -> Path:
    return Path(os.getenv("CODE_PLUGINS_DIR") or "data/code_plugins")


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _public_key() -> Ed25519PublicKey:
    raw = (os.getenv("CODE_PLUGIN_PUBLIC_KEY") or "").strip()
    if not raw:
        raise CodePluginError("CODE_PLUGIN_PUBLIC_KEY non configuree.", 503)
    try:
        return Ed25519PublicKey.from_public_bytes(base64.b64decode(raw))
    except Exception as exc:
        raise CodePluginError("CODE_PLUGIN_PUBLIC_KEY invalide.", 503) from exc


def generate_keypair() -> tuple[str, str]:
    """Retourne (cle privee base64, cle publique base64)."""
    private = Ed25519PrivateKey.generate()
    private_b64 = base64.b64encode(
        private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode()
    public_b64 = base64.b64encode(
        private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    ).decode()
    return private_b64, public_b64


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def sign_manifest(manifest: dict, private_key_b64: str) -> dict:
    try:
        key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_b64))
    except Exception as exc:
        raise CodePluginError("Cle privee invalide.") from exc
    body = {key_name: value for key_name, value in manifest.items() if key_name != "signature"}
    signed = dict(body)
    signed["signature"] = base64.b64encode(key.sign(_canonical(body))).decode()
    return signed


def verify_manifest(manifest: dict) -> None:
    if not isinstance(manifest, dict):
        raise CodePluginError("Manifeste invalide.")
    signature = str(manifest.get("signature") or "")
    if not signature:
        raise CodePluginError("Manifeste non signe.")
    body = {key: value for key, value in manifest.items() if key != "signature"}
    try:
        _public_key().verify(base64.b64decode(signature), _canonical(body))
    except InvalidSignature as exc:
        raise CodePluginError("Signature du manifeste invalide.") from exc
    except CodePluginError:
        raise
    except Exception as exc:
        raise CodePluginError("Signature du manifeste invalide.") from exc


def _validate_manifest(manifest: dict, code: str) -> None:
    verify_manifest(manifest)
    plugin_id = str(manifest.get("id") or "")
    if not PLUGIN_ID.match(plugin_id):
        raise CodePluginError("Identifiant de plug-in invalide.")
    if str(manifest.get("entrypoint") or "") != "main.py":
        raise CodePluginError("entrypoint doit etre 'main.py'.")
    permissions = manifest.get("permissions") or []
    if not isinstance(permissions, list) or not set(map(str, permissions)) <= ALLOWED_PERMISSIONS:
        raise CodePluginError("Permissions invalides.")
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        raise CodePluginError("Code trop volumineux (64 Ko max).")
    if str(manifest.get("code_sha256") or "") != code_hash(code):
        raise CodePluginError("Hash du code invalide.")


def install(manifest: dict, code: str) -> dict:
    _validate_manifest(manifest, code)
    base = base_dir()
    base.mkdir(parents=True, exist_ok=True)
    plugin_id = str(manifest["id"])
    target = base / plugin_id
    tmp = base / f".{plugin_id}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    (tmp / "main.py").write_text(code, encoding="utf-8")
    (tmp / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if target.exists():
        shutil.rmtree(target)
    os.replace(tmp, target)
    logger.info("plug-in code installe: %s", plugin_id)
    return view(plugin_id) or {}


def _plugin_dir(plugin_id: str) -> Path:
    if not PLUGIN_ID.match(plugin_id or ""):
        raise CodePluginError("Identifiant de plug-in invalide.")
    target = (base_dir() / plugin_id).resolve()
    base = base_dir().resolve()
    if base not in target.parents:
        raise CodePluginError("Chemin invalide.")
    return target


def _load(plugin_id: str) -> tuple[dict, str]:
    target = _plugin_dir(plugin_id)
    manifest_path = target / "manifest.json"
    code_path = target / "main.py"
    if not manifest_path.is_file() or not code_path.is_file():
        raise CodePluginError("Plug-in introuvable.", 404)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    code = code_path.read_text(encoding="utf-8")
    _validate_manifest(manifest, code)
    return manifest, code


def view(plugin_id: str) -> dict | None:
    try:
        manifest, code = _load(plugin_id)
    except CodePluginError:  # silent-ok: plug-in absent ou corrompu -> non liste
        return None
    return {
        "id": manifest.get("id"),
        "name": manifest.get("name") or manifest.get("id"),
        "version": manifest.get("version"),
        "description": manifest.get("description") or "",
        "permissions": manifest.get("permissions") or [],
        "verified": True,
        "code_bytes": len(code.encode("utf-8")),
    }


def list_plugins() -> list[dict]:
    base = base_dir()
    if not base.is_dir():
        return []
    plugins = []
    for entry in sorted(base.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        item = view(entry.name)
        if item:
            plugins.append(item)
        else:
            plugins.append({"id": entry.name, "name": entry.name, "verified": False})
    return plugins


def delete(plugin_id: str) -> None:
    target = _plugin_dir(plugin_id)
    if not target.is_dir():
        raise CodePluginError("Plug-in introuvable.", 404)
    shutil.rmtree(target)
    logger.info("plug-in code supprime: %s", plugin_id)


def enabled() -> bool:
    if os.getenv("CODE_PLUGINS_KILL", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    from core.settings import _get_setting

    return bool(_get_setting("code_plugins", "enabled", False))


def set_enabled(value: bool) -> bool:
    from core.settings import _load_settings, _save_settings

    settings = _load_settings()
    section = settings.setdefault("code_plugins", {})
    section["enabled"] = bool(value)
    _save_settings(settings)
    return enabled()


def _unshare_available() -> bool:
    global _UNSHARE_OK
    if _UNSHARE_OK is None:
        try:
            probe = subprocess.run(
                ["unshare", "-n", "true"],
                capture_output=True,
                timeout=2,
                check=False,
            )
            _UNSHARE_OK = probe.returncode == 0
        except (OSError, subprocess.SubprocessError):  # silent-ok: isolation indisponible
            _UNSHARE_OK = False
    return _UNSHARE_OK


def isolation() -> dict:
    return {
        "network_namespace": _unshare_available(),
        "runner": str(RUNNER),
        "limits": {
            "memory_bytes": MAX_MEMORY_BYTES,
            "file_bytes": MAX_FILE_BYTES,
            "timeout_s": DEFAULT_TIMEOUT,
        },
    }


def _limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (int(DEFAULT_TIMEOUT) + 1, int(DEFAULT_TIMEOUT) + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE_BYTES, MAX_FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))


def _parse_output(stdout: str) -> Any:
    lines = [line for line in (stdout or "").splitlines() if line.strip()]
    if not lines:
        raise CodePluginError("Le plug-in n'a produit aucun resultat.", 502)
    last = lines[-1][:MAX_OUTPUT_BYTES]
    try:
        payload = json.loads(last)
    except json.JSONDecodeError as exc:
        raise CodePluginError("Sortie du plug-in invalide (JSON attendu).", 502) from exc
    if not isinstance(payload, dict) or not payload.get("ok"):
        message = payload.get("error") if isinstance(payload, dict) else None
        raise CodePluginError(str(message or "Echec du plug-in."), 502)
    return payload.get("result")


def run(plugin_id: str, payload: Any, timeout: float = DEFAULT_TIMEOUT) -> dict:
    if not enabled():
        raise CodePluginError("Plug-ins code desactives (kill switch).", 403)
    manifest, code = _load(plugin_id)
    permissions = set(map(str, manifest.get("permissions") or []))
    timeout = max(1.0, min(float(timeout or DEFAULT_TIMEOUT), 15.0))

    with tempfile.TemporaryDirectory(prefix="nws-plugin-") as tmp:
        workdir = Path(tmp)
        plugin_file = workdir / "main.py"
        plugin_file.write_text(code, encoding="utf-8")
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": tmp,
            "TMPDIR": tmp,
            "LANG": "C.UTF-8",
            "PYTHONHASHSEED": "0",
        }
        command = [
            sys.executable,
            "-I",
            "-S",
            "-B",
            str(RUNNER),
            str(plugin_file),
        ]
        if "network" not in permissions:
            if not _unshare_available():
                raise CodePluginError(
                    "Permission 'network' requise ou isolation reseau indisponible.",
                    503,
                )
            command = ["unshare", "-n", "--"] + command

        started = time.perf_counter()
        try:
            process = subprocess.Popen(
                command,
                cwd=tmp,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                preexec_fn=_limits,
            )
        except OSError as exc:
            raise CodePluginError(f"Execution impossible: {exc}", 500) from exc

        try:
            stdout, stderr = process.communicate(
                input=json.dumps({"input": payload}, ensure_ascii=False, default=str),
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except OSError:  # silent-ok: kill de secours
                process.kill()
            process.communicate()
            raise CodePluginError("Delai depasse.", 504) from None

    duration_ms = round((time.perf_counter() - started) * 1000)
    if process.returncode != 0:
        detail = (stderr or "").strip().splitlines()[-1][:200] if stderr else ""
        logger.warning("plug-in %s code=%s: %s", plugin_id, process.returncode, detail)
        raise CodePluginError(f"Le plug-in a echoue (code {process.returncode}).", 502)
    result = _parse_output(stdout)
    logger.info("plug-in %s execute en %d ms", plugin_id, duration_ms)
    return {"ok": True, "plugin": plugin_id, "duration_ms": duration_ms, "result": result}
