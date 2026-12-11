"""Licence premium NWS — format ``nws-prem-`` v3, signature Ed25519.

Vérificateur **pur** : parsing, signature, expiration, features, empreinte.
La clé privée n'est jamais présente ici ; seule la clé **publique**
(DER/SPKI base64) est utilisée pour vérifier.
"""

from __future__ import annotations

import base64
import binascii
import datetime as _dt
import hashlib
import hmac
import json
import platform
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PREFIX = "nws-prem-"
PRODUCT = "nws"
PAYLOAD_VERSION = 3

_B64URL = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _split(key: str) -> tuple[str, str] | None:
    """Sépare ``<payload_b64url>.<sig_b64url>`` ; ``None`` si mal formé."""
    if not isinstance(key, str):
        return None
    trimmed = key.strip()
    if not trimmed.lower().startswith(PREFIX):
        return None
    rest = trimmed[len(PREFIX) :]
    if "." not in rest:
        return None
    payload_b64, sig_b64 = rest.split(".", 1)
    if not payload_b64 or not sig_b64:
        return None
    if any(char not in _B64URL for char in payload_b64):
        return None
    if any(char not in _B64URL for char in sig_b64):
        return None
    return payload_b64, sig_b64


def parse_payload(key: str) -> dict[str, Any] | None:
    """Décode et valide la forme du payload v3 ; ``None`` si invalide."""
    parts = _split(key)
    if parts is None:
        return None
    payload_b64, _ = parts
    try:
        raw = _b64url_decode(payload_b64)
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError, binascii.Error):  # silent-ok: payload invalide
        return None

    if not isinstance(obj, dict):
        return None
    if obj.get("v") != PAYLOAD_VERSION or obj.get("p") != PRODUCT:
        return None

    client_id = obj.get("id")
    if not isinstance(client_id, str) or not (1 <= len(client_id) <= 128):
        return None
    if obj.get("exp") is not None and not isinstance(obj.get("exp"), str):
        return None
    if not isinstance(obj.get("n"), str):
        return None

    features = obj.get("f")
    if not isinstance(features, list) or not all(
        isinstance(feature, str) for feature in features
    ):
        return None

    fingerprint = obj.get("fp")
    if fingerprint is not None and not isinstance(fingerprint, str):
        return None

    return obj


def _load_public_key(public_key_b64: str) -> Ed25519PublicKey | None:
    try:
        der = base64.b64decode(public_key_b64)
        key = serialization.load_der_public_key(der)
    except Exception:  # silent-ok: clé publique absente/invalide => premium désactivé
        return None
    return key if isinstance(key, Ed25519PublicKey) else None


def verify_signature(key: str, public_key_b64: str) -> bool:
    """Vérifie la signature Ed25519 sur les octets ASCII du payload b64url."""
    parts = _split(key)
    if parts is None:
        return False
    public_key = _load_public_key(public_key_b64)
    if public_key is None:
        return False
    payload_b64, sig_b64 = parts
    try:
        public_key.verify(_b64url_decode(sig_b64), payload_b64.encode("ascii"))
        return True
    except Exception:  # silent-ok: signature invalide => refus (pas d'exception)
        return False


def is_expired(payload: dict[str, Any], now: _dt.datetime | None = None) -> bool:
    """``exp`` absent/``None`` = perpétuel ; date illisible = expiré."""
    exp = payload.get("exp")
    if exp is None:
        return False
    if not isinstance(exp, str):
        return True
    try:
        parsed = _dt.datetime.fromisoformat(exp.replace("Z", "+00:00"))
    except ValueError:  # silent-ok: date illisible => considérée expirée
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    current = now or _dt.datetime.now(_dt.timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=_dt.timezone.utc)
    return parsed < current


def has_feature(payload: dict[str, Any], feature: str) -> bool:
    return feature in (payload.get("f") or [])


def fingerprint_matches(payload: dict[str, Any], fp: str | None) -> bool:
    """``fp`` absent = non lié (toujours vrai) ; sinon comparaison constante."""
    expected = payload.get("fp")
    if expected is None:
        return True
    if not isinstance(expected, str) or fp is None:
        return False
    return hmac.compare_digest(expected, fp)


def hash_key(key: str) -> str:
    """SHA-256 hex de la clé (seule forme destinée à être persistée)."""
    return hashlib.sha256(key.strip().encode("utf-8")).hexdigest()


def instance_fingerprint(salt: str = "nws") -> str:
    """Empreinte stable de l'instance (machine-id, sinon nom d'hôte)."""
    raw = ""
    try:
        with open("/etc/machine-id", encoding="utf-8") as handle:
            raw = handle.read().strip()
    except OSError:  # silent-ok: machine-id absent => repli nom d'hôte
        raw = platform.node()
    return hashlib.sha256(f"{salt}:{raw}".encode("utf-8")).hexdigest()
