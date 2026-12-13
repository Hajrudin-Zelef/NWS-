"""
Authentification admin — sessions, 2FA, middleware.
Extrait de server.py lors du refactoring.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

logger = logging.getLogger("websearch-agent")

# --- Authentication ---
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "")
ADMIN_TOTP_SECRET = os.getenv("ADMIN_TOTP_SECRET", "")

# Migration legacy: ADMIN_PASSWORD (clair) → ADMIN_PASSWORD_HASH
from core.password import migrate_legacy_password

_env_path = Path(__file__).parent.parent / ".env"
_migration = migrate_legacy_password(_env_path)
if _migration["migrated"]:
    # Recharger les variables d'environnement après migration
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "")
    logger.warning("Migration ADMIN_PASSWORD → ADMIN_PASSWORD_HASH effectuée")

if ENVIRONMENT == "production":
    _has_password = ADMIN_PASSWORD_HASH or ADMIN_PASSWORD
    _is_weak = ADMIN_PASSWORD and ADMIN_PASSWORD in ("admin123", "password", "changeme")
    if not _has_password or _is_weak:
        raise RuntimeError(
            "ADMIN_PASSWORD must be set to a strong value in production. "
            "Refusing to start with default/empty password."
        )

_sessions: dict[str, float] = {}  # token -> expiry timestamp
_SESSION_TTL = 86400  # 24 hours
_rate_lock = threading.Lock()  # Initialized at module level to avoid race condition


def _redis_sessions() -> bool:
    from infra.redis import enabled

    return enabled()


def _create_session() -> str:
    """Cree un nouveau token de session."""
    if _redis_sessions():
        from infra import state

        return state.create_session(_SESSION_TTL)
    token = secrets.token_hex(32)
    _sessions[token] = time.time() + _SESSION_TTL
    return token


def _validate_session(token: str) -> bool:
    """Verifie si un token de session est valide."""
    if _redis_sessions():
        from infra import state

        return state.validate_session(token)
    if not token or token not in _sessions:
        return False
    if time.time() > _sessions[token]:
        del _sessions[token]
        return False
    return True


def _invalidate_all_sessions(keep_token: str | None = None) -> int:
    """Invalide toutes les sessions sauf keep_token. Retourne le nombre invalidé."""
    if _redis_sessions():
        from infra import state

        return state.invalidate_sessions(keep_token)
    global _sessions
    now = time.time()
    to_remove = [t for t, exp in _sessions.items() if t != keep_token and now <= exp]
    for t in to_remove:
        del _sessions[t]
    return len(to_remove)


def _cleanup_sessions():
    """Nettoie les sessions expirees (Redis : TTL natif)."""
    if _redis_sessions():
        return
    now = time.time()
    expired = [t for t, exp in _sessions.items() if now > exp]
    for t in expired:
        del _sessions[t]


def _delete_session(token: str) -> bool:
    """Supprime une session (logout)."""
    if _redis_sessions():
        from infra.redis import get_sync_redis

        return bool(get_sync_redis().delete(f"nws:sess:{token}"))
    return _sessions.pop(token, None) is not None


def _session_items() -> list[tuple[str, float]]:
    """Liste (token, expiration) des sessions actives (admin)."""
    if _redis_sessions():
        from infra.redis import get_sync_redis

        client = get_sync_redis()
        out: list[tuple[str, float]] = []
        for token in client.smembers("nws:sessions"):
            ttl = client.ttl(f"nws:sess:{token}")
            if ttl and ttl > 0:
                out.append((token, time.time() + ttl))
            else:
                client.srem("nws:sessions", token)
        return out
    return list(_sessions.items())


def _session_count() -> int:
    if _redis_sessions():
        from infra.redis import get_sync_redis

        return int(get_sync_redis().scard("nws:sessions"))
    return len(_sessions)


def _set_rate_lock(lock: threading.Lock):
    """Partage le lock avec rate_limit.py."""
    global _rate_lock
    _rate_lock = lock


# --- Login brute-force protection ---
_login_attempts: dict[str, list[float]] = defaultdict(list)
_LOGIN_MAX_ATTEMPTS = 5
_LOGIN_WINDOW = 300  # 5 minutes


def _check_login_rate(ip: str) -> bool:
    """Verifie le rate limiting des tentatives de login."""
    now = time.time()
    with _rate_lock:
        attempts = _login_attempts[ip]
        _login_attempts[ip] = [t for t in attempts if now - t < _LOGIN_WINDOW]
        if len(_login_attempts[ip]) >= _LOGIN_MAX_ATTEMPTS:
            return False
        _login_attempts[ip].append(now)
        return True


class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str | None = None


# --- CSRF protection ---
# Jeton derive de la session (HMAC) : stable et multi-usage, sans stockage.
# Un jeton a usage unique avec TTL 1 h cassait toutes les sauvegardes apres un
# redemarrage, apres une heure d'inactivite, ou des mutations concurrentes.
_CSRF_KEY = secrets.token_bytes(32)


def generate_csrf_token(session_token: str) -> str:
    """Jeton CSRF stable, lie a la session."""
    return hmac.new(_CSRF_KEY, session_token.encode(), hashlib.sha256).hexdigest()


def validate_csrf_token(session_token: str, csrf_token: str) -> bool:
    """Verifie le jeton CSRF d'une session (comparaison a temps constant)."""
    if not session_token or not csrf_token:
        return False
    return hmac.compare_digest(generate_csrf_token(session_token), csrf_token)


def require_admin_session(request) -> str | None:
    """Exige une session admin valide. Retourne le token ou None."""
    token = request.cookies.get("admin_session")
    if _validate_session(token):
        return token
    return None


# --- Admin routes config ---
ADMIN_STATIC_PATHS = [
    "/admin/login.html", "/admin/styles.css", "/admin/premium.css",
    "/admin/nws-theme.css",
    "/admin/utils.js",
    "/admin/vendor", "/admin/img", "/admin/js",
    "/admin/service-worker.js", "/admin/manifest.json",
    "/admin/pwa.css", "/admin/pwa.js",
    "/admin/app.html", "/admin/test-pwa.html", "/admin/diag-pwa.html",
    "/admin/install.html",
]
ADMIN_API_LOGIN = "/admin/api/login"
ADMIN_API_LOGOUT = "/admin/api/logout"
ADMIN_API_CHECK = "/admin/api/auth/check"
ADMIN_API_LOGIN_INFO = "/admin/api/login-info"
