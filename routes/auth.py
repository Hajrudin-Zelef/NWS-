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
import sys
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

_WEAK_PASSWORDS = frozenset({
    "admin", "admin123", "admin1234", "administrator", "password", "password1",
    "password123", "changeme", "changeit", "secret", "root", "toor", "123456",
    "12345678", "123456789", "azerty", "azerty123", "qwerty", "qwerty123", "letmein",
    "welcome", "motdepasse",
})

if ENVIRONMENT == "production":
    _has_password = ADMIN_PASSWORD_HASH or ADMIN_PASSWORD
    _is_weak = ADMIN_PASSWORD and ADMIN_PASSWORD.lower() in _WEAK_PASSWORDS
    if not _has_password or _is_weak:
        raise RuntimeError(
            "ADMIN_PASSWORD must be set to a strong value in production. "
            "Refusing to start with default/empty password."
        )
    # Avertissements seulement : un refus casserait des deploiements existants.
    if ADMIN_PASSWORD and len(ADMIN_PASSWORD) < 12:
        logger.warning("ADMIN_PASSWORD fait moins de 12 caracteres : a renforcer")
    if ADMIN_USER == "admin":
        logger.warning("ADMIN_USER par defaut ('admin') : un nom dedie est recommande")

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
_LOGIN_MAX_KEYS = 10000  # borne memoire : une IP par cle


def _purge_login_attempts_locked(now: float) -> None:
    """Retire les IP sans tentative recente ; a appeler sous _rate_lock."""
    stale = [k for k, ts in _login_attempts.items() if not ts or now - ts[-1] >= _LOGIN_WINDOW]
    for key in stale:
        del _login_attempts[key]
    # Toujours trop de cles actives : on evince les plus anciennes inserees.
    overflow = len(_login_attempts) - _LOGIN_MAX_KEYS + 1
    for key in list(_login_attempts)[:max(0, overflow)]:
        del _login_attempts[key]


def _check_login_rate(ip: str) -> bool:
    """Verifie le rate limiting des tentatives de login."""
    if _redis_sessions():
        # Mode Echelle : compteur partage entre workers/instances.
        try:
            from infra.state import rate_limit_allow

            allowed, _retry = rate_limit_allow(f"login:{ip}", _LOGIN_MAX_ATTEMPTS, _LOGIN_WINDOW)
            return allowed
        except Exception:  # silent-ok: repli memoire si Redis indisponible
            logger.warning("rate limit login Redis indisponible, repli memoire", exc_info=True)
    now = time.time()
    with _rate_lock:
        if ip not in _login_attempts and len(_login_attempts) >= _LOGIN_MAX_KEYS:
            _purge_login_attempts_locked(now)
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
# La cle doit etre identique dans tous les workers/instances (mode Echelle),
# sinon un jeton emis par un worker est refuse par un autre : Redis si actif,
# sinon fichier data/csrf.key cree une seule fois.
_CSRF_KEY_BYTES = 32
_CSRF_KEY_FILE = Path(
    os.getenv("NWS_CSRF_KEY_FILE") or Path(__file__).resolve().parent.parent / "data" / "csrf.key"
)
_CSRF_KEY: bytes | None = None
_csrf_key_lock = threading.Lock()


def _load_csrf_key(path: Path) -> bytes:
    """Cree la cle (O_EXCL, 0600) ou relit celle d'un autre processus."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        for _ in range(100):  # un autre worker peut etre en train de l'ecrire
            data = path.read_bytes()
            if len(data) == _CSRF_KEY_BYTES:
                return data
            time.sleep(0.01)
        raise ValueError(f"cle CSRF illisible: {path}") from None
    key = secrets.token_bytes(_CSRF_KEY_BYTES)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
        fh.flush()
        os.fsync(fh.fileno())
    return key


def _shared_csrf_key() -> bytes:
    if _redis_sessions():
        from infra.redis import get_sync_redis

        client = get_sync_redis()
        client.set("nws:csrf_key", secrets.token_hex(_CSRF_KEY_BYTES), nx=True)
        value = client.get("nws:csrf_key")
        if isinstance(value, bytes):
            value = value.decode("ascii")
        return bytes.fromhex(value)
    return _load_csrf_key(_CSRF_KEY_FILE)


def _csrf_key() -> bytes:
    global _CSRF_KEY
    if _CSRF_KEY is None:
        with _csrf_key_lock:
            if _CSRF_KEY is None:
                if "pytest" in sys.modules:
                    _CSRF_KEY = secrets.token_bytes(_CSRF_KEY_BYTES)
                else:
                    try:
                        _CSRF_KEY = _shared_csrf_key()
                    except Exception:  # silent-ok: cle locale, jetons limites a ce processus
                        logger.error("cle CSRF partagee indisponible, cle locale", exc_info=True)
                        _CSRF_KEY = secrets.token_bytes(_CSRF_KEY_BYTES)
    return _CSRF_KEY


def generate_csrf_token(session_token: str) -> str:
    """Jeton CSRF stable, lie a la session."""
    return hmac.new(_csrf_key(), session_token.encode(), hashlib.sha256).hexdigest()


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
    # test-pwa.html / diag-pwa.html : diagnostics, derriere la session admin.
    "/admin/app.html",
    "/admin/install.html",
]
ADMIN_API_LOGIN = "/admin/api/login"
ADMIN_API_LOGOUT = "/admin/api/logout"
ADMIN_API_CHECK = "/admin/api/auth/check"
ADMIN_API_LOGIN_INFO = "/admin/api/login-info"
