"""Fichier d'environnement runtime (data/.env) : lecture et cles interdites.

Le fichier est recharge au demarrage et prime sur l'environnement de
deploiement ; il ne doit donc jamais pouvoir modifier le processus lui-meme
(chargeur dynamique, interpreteur) ni, via /admin/env, les reglages
d'authentification et de securite.
"""

from __future__ import annotations

# Variables qui changent le comportement du processus ou de ses enfants.
_PROCESS_KEYS = frozenset({
    "PATH", "HOME", "SHELL", "USER", "LOGNAME", "PWD", "TMPDIR", "IFS", "ENV", "BASH_ENV",
})
_PROCESS_PREFIXES = ("LD_", "DYLD_", "PYTHON", "GCONV_", "MALLOC_")

# Cles reservees au deploiement ou aux endpoints dedies (mot de passe, 2FA),
# qui exigent une preuve supplementaire (mot de passe actuel, code 2FA).
PROTECTED_KEYS = frozenset({
    "ADMIN_USER", "ADMIN_PASSWORD", "ADMIN_PASSWORD_HASH", "ADMIN_TOTP_SECRET",
    "ADMIN_RECOVERY_CODE", "JWT_SECRET", "CODE_PLUGIN_PUBLIC_KEY", "CODE_PLUGINS_KILL",
    "ENVIRONMENT", "ADMIN_COOKIE_SECURE", "ADMIN_ALLOW_DOCS", "ADMIN_ALLOW_LOCAL_CORS",
    "PUBLIC_DOCS", "CORS_ORIGINS", "ENABLE_HSTS", "FORWARDED_ALLOW_IPS",
    "NWS_MODE", "DATABASE_URL", "REDIS_URL", "WEB_CONCURRENCY",
    "NWS_CSRF_KEY_FILE", "NWS_BACKUP_DIR", "LOG_DIR",
})


def is_process_key(key: str) -> bool:
    return key in _PROCESS_KEYS or key.startswith(_PROCESS_PREFIXES)


def is_protected_key(key: str) -> bool:
    return key in PROTECTED_KEYS or is_process_key(key)


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_env(text: str) -> dict[str, str]:
    """KEY=VALUE par ligne ; commentaires et lignes vides ignores, guillemets retires."""
    env: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if key:
            env[key] = _unquote(value.strip())
    return env
