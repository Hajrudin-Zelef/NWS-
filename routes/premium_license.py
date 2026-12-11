"""Licence premium NWS — statut, activation, révocation, entitlements.

La licence est vérifiée hors-ligne (Ed25519). Seule une forme signée du corps
est persistée dans ``settings.json`` (section ``license``) ; la clé complète
n'est jamais réécrite en clair.
"""

from __future__ import annotations

import datetime as _dt
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import license as license_core
from core.settings import _get_setting, _update_settings
from routes.guards import is_admin_request

logger = logging.getLogger("websearch-agent.premium")
router = APIRouter(tags=["Premium"])

SECTION = "license"
PUBLIC_KEY_ENV = "NWS_PREMIUM_PUBLIC_KEY"


class ActivateRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=4096)


def _public_key() -> str:
    return os.getenv(PUBLIC_KEY_ENV, "").strip()


def _stored_key() -> str | None:
    payload_b64 = _get_setting(SECTION, "payload_b64", "")
    sig_b64 = _get_setting(SECTION, "sig_b64", "")
    if not payload_b64 or not sig_b64:
        return None
    return license_core.PREFIX + str(payload_b64) + "." + str(sig_b64)


def license_payload() -> dict | None:
    """Payload v3 de la licence active, ou ``None`` si absente/invalide."""
    key = _stored_key()
    if key is None:
        return None
    public_key = _public_key()
    if not public_key or not license_core.verify_signature(key, public_key):
        return None
    payload = license_core.parse_payload(key)
    if payload is None or license_core.is_expired(payload):
        return None
    if not license_core.fingerprint_matches(
        payload, license_core.instance_fingerprint()
    ):
        return None
    return payload


def license_state() -> dict:
    payload = license_payload()
    if payload is None:
        return {"licensed": False, "features": [], "expires": None}
    return {
        "licensed": True,
        "features": list(payload.get("f") or []),
        "expires": payload.get("exp"),
    }


FEATURE_RAG = "rag"
FEATURE_DEEPSEARCH = "deepsearch"


def premium_enabled(feature: str) -> bool:
    """Vrai si une licence valide inclut cette feature."""
    payload = license_payload()
    return payload is not None and license_core.has_feature(payload, feature)


def require_premium(feature: str) -> None:
    """Refuse (402) une fonctionnalité premium non licenciée."""
    if not premium_enabled(feature):
        raise HTTPException(
            status_code=402,
            detail="Premium requis : licence active absente ou fonctionnalité non incluse.",
        )


def _require_admin(request: Request) -> None:
    if not is_admin_request(request):
        raise HTTPException(status_code=401, detail="Session admin requise.")


@router.get("/premium/license/status", summary="Etat de la licence premium")
async def status(request: Request):
    _require_admin(request)
    return license_state()


@router.post("/premium/license/activate", summary="Activer une licence premium")
async def activate(body: ActivateRequest, request: Request):
    _require_admin(request)
    key = body.key.strip()
    public_key = _public_key()
    if not public_key:
        raise HTTPException(status_code=400, detail="Clé publique premium non configurée.")

    payload = license_core.parse_payload(key)
    if payload is None or not license_core.verify_signature(key, public_key):
        raise HTTPException(status_code=400, detail="Clé de licence invalide.")
    if license_core.is_expired(payload):
        raise HTTPException(status_code=400, detail="Licence expirée.")
    if not license_core.fingerprint_matches(
        payload, license_core.instance_fingerprint()
    ):
        raise HTTPException(status_code=400, detail="Licence liée à une autre instance.")

    body_part = key[len(license_core.PREFIX) :]
    payload_b64, sig_b64 = body_part.split(".", 1)
    _update_settings(
        SECTION,
        {
            "payload_b64": payload_b64,
            "sig_b64": sig_b64,
            "key_hash": license_core.hash_key(key),
            "activated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        },
    )
    logger.info(
        "licence premium activée: id=%s features=%s",
        payload.get("id"),
        payload.get("f"),
    )
    return license_state()


@router.post("/premium/license/revoke", summary="Révoquer la licence locale")
async def revoke(request: Request):
    _require_admin(request)
    _update_settings(SECTION, {})
    logger.info("licence premium révoquée localement")
    return license_state()


@router.get("/entitlements", summary="Fonctionnalités premium disponibles")
async def entitlements():
    state = license_state()
    return {"premium": state["licensed"], **state}
