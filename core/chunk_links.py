"""
Liens signes vers un chunk du corpus.

Un chunk n'a pas d'URL publique : on fabrique un jeton opaque et stable
(HMAC-SHA256 sur le chemin) que la route `/c/<token>` sait verifier. Le secret
est persiste dans `settings.json` (section `corpus`), donc les liens survivent
aux redemarrages ; une rotation du secret les invalide tous.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import threading

from core.settings import _get_setting, _load_settings, _save_settings

logger = logging.getLogger("websearch-agent.chunk_links")

# Renseigner PUBLIC_BASE_URL (ou general.public_base_url) avec le domaine public.
DEFAULT_BASE_URL = "http://127.0.0.1:4500"
_SECRET_BYTES = 32
_SIG_BYTES = 16
_SECRET_LOCK = threading.Lock()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def secret() -> bytes:
    """Secret HMAC persistant (genere une fois si absent)."""
    stored = _get_setting("corpus", "link_secret", "") or ""
    if stored:
        try:
            return _unb64(stored)
        except (ValueError, TypeError):
            logger.warning("link_secret illisible, regeneration")
    with _SECRET_LOCK:
        stored = _get_setting("corpus", "link_secret", "") or ""
        if stored:
            try:
                return _unb64(stored)
            except (ValueError, TypeError):
                logger.warning("link_secret corrompu, regeneration")
        raw = secrets.token_bytes(_SECRET_BYTES)
        settings = _load_settings()
        settings.setdefault("corpus", {})["link_secret"] = _b64(raw)
        _save_settings(settings)
        logger.info("secret de liens corpus genere")
        return raw


def base_url() -> str:
    """Base publique des liens (env > settings > defaut)."""
    url = os.getenv("PUBLIC_BASE_URL") or _get_setting("general", "public_base_url", "") or DEFAULT_BASE_URL
    return str(url).rstrip("/")


def make_token(path: str) -> str:
    raw = str(path).encode("utf-8")
    sig = hmac.new(secret(), raw, hashlib.sha256).digest()[:_SIG_BYTES]
    return f"{_b64(raw)}.{_b64(sig)}"


def verify_token(token: str) -> str | None:
    """Retourne le chemin signe, ou None si le jeton est invalide."""
    if not token or "." not in token:
        return None
    payload, _, signature = token.rpartition(".")
    try:
        raw = _unb64(payload)
        given = _unb64(signature)
    except (ValueError, TypeError):  # silent-ok: jeton public malforme
        return None
    expected = hmac.new(secret(), raw, hashlib.sha256).digest()[:_SIG_BYTES]
    if not hmac.compare_digest(given, expected):
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:  # silent-ok: jeton public malforme
        return None


def chunk_url(path: str) -> str:
    return f"{base_url()}/c/{make_token(path)}"
