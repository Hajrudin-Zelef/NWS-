"""Proxy premium — délègue ``/rag`` et ``/deepsearch`` au service ``nws-premium``.

Activé uniquement si ``NWS_PREMIUM_URL`` est défini : sans cette variable, le
routeur est vide et les routes locales (mode monoligne) restent utilisées.
L'authentification d'origine est transmise ; un JWT court ``X-NWS-Entitlement``
est ajouté pour les appels internes.
"""

from __future__ import annotations

import os
import time

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request, Response

from routes.premium_license import (
    FEATURE_DEEPSEARCH,
    FEATURE_RAG,
    license_state,
    require_premium,
)

_FORWARD_HEADERS = ("authorization", "x-api-key", "cookie", "content-type")
_SKIP_RESPONSE_HEADERS = {
    "content-length",
    "transfer-encoding",
    "connection",
    "content-encoding",
}


def _base_url() -> str:
    return os.getenv("NWS_PREMIUM_URL", "").strip().rstrip("/")


def _entitlement_token() -> str | None:
    secret = os.getenv("NWS_PREMIUM_JWT_SECRET", "").strip()
    if not secret:
        return None
    state = license_state()
    payload = {
        "sub": "gateway",
        "features": state["features"],
        "exp": int(time.time()) + 60,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


async def _proxy(request: Request, path: str, base: str) -> Response:
    headers: dict[str, str] = {}
    for name in _FORWARD_HEADERS:
        value = request.headers.get(name)
        if value:
            headers[name] = value
    token = _entitlement_token()
    if token:
        headers["X-NWS-Entitlement"] = token

    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            upstream = await client.request(
                request.method,
                f"{base}{path}",
                params=request.query_params,
                content=body,
                headers=headers,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail="Service premium indisponible.",
        ) from exc

    pass_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in _SKIP_RESPONSE_HEADERS
    }
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=pass_headers,
    )


def build_router(premium_url: str | None = None) -> APIRouter:
    """Construit le routeur proxy ; vide si aucune URL premium n'est fournie."""
    router = APIRouter(tags=["Premium proxy"])
    base = (premium_url if premium_url is not None else _base_url()).strip().rstrip("/")
    if not base:
        return router

    @router.post("/rag/search")
    async def proxy_rag_search(request: Request):
        require_premium(FEATURE_RAG)
        return await _proxy(request, "/rag/search", base)

    @router.get("/rag/status")
    async def proxy_rag_status(request: Request):
        require_premium(FEATURE_RAG)
        return await _proxy(request, "/rag/status", base)

    @router.get("/rag/corpora")
    async def proxy_rag_corpora(request: Request):
        require_premium(FEATURE_RAG)
        return await _proxy(request, "/rag/corpora", base)

    @router.post("/deepsearch")
    async def proxy_deepsearch(request: Request):
        require_premium(FEATURE_DEEPSEARCH)
        return await _proxy(request, "/deepsearch", base)

    return router


router = build_router()
