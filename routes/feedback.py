"""Feedback qualité : vote 👍/👎 sur les réponses et file de correction.

- `POST /feedback` : session admin ou clé API (l'app ne peut noter que ses
  propres appels, via `api_calls.client_id`).
- `GET /admin/api/feedback` et `POST /admin/api/feedback/{id}/resolve` :
  file de traitement réservée à l'admin.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core import api_calls as ac
from core import feedback
from routes.guards import is_admin_request
from routes.oauth import extract_and_verify_client, require_scope
from routes.rate_limit import _check_rate

logger = logging.getLogger("websearch-agent.feedback")
router = APIRouter(tags=["Feedback"])


class FeedbackRequest(BaseModel):
    request_id: str = Field(..., min_length=4, max_length=64)
    message_id: str | None = Field(None, max_length=128)
    rating: str = Field(..., pattern="^(up|down)$")
    reason: str | None = Field(None, max_length=32)
    comment: str | None = Field(None, max_length=feedback.COMMENT_MAX)


class ResolveRequest(BaseModel):
    status: str = Field(..., pattern="^(fixed|ignored)$")
    note: str | None = Field(None, max_length=feedback.COMMENT_MAX)


@router.post("/feedback", summary="Noter une réponse (👍/👎)")
async def submit(payload: FeedbackRequest, request: Request):
    admin = is_admin_request(request)
    client = None
    if not admin:
        client = extract_and_verify_client(request)
        if not client:
            raise HTTPException(401, "Authentification requise.")
        require_scope("read")(client)
        allowed, retry_after = _check_rate(f"feedback:{client['id']}")
        if not allowed:
            raise HTTPException(429, "Trop de votes.", headers={"Retry-After": str(retry_after)})

    try:
        ac.flush()
    except Exception:  # le vote ne doit pas dependre du flush du journal
        logger.debug("flush api_calls indisponible avant feedback", exc_info=True)

    call = ac.lookup(payload.request_id)
    if not call and not admin:
        raise HTTPException(404, "Appel introuvable.")
    # Le deepsearch admin passe par /admin/api/... (exclu du journal) : on
    # accepte le vote admin sans ligne api_calls, sans sources.
    call = call or {}
    if client and (call.get("client_id") or "") != client["id"]:
        raise HTTPException(403, "Cet appel appartient à une autre application.")
    if payload.comment and not admin:
        raise HTTPException(422, "Le commentaire est réservé à l'admin.")

    try:
        result = feedback.record_vote(
            request_id=payload.request_id,
            message_id=payload.message_id or "",
            rating=payload.rating,
            reason=payload.reason or "",
            comment=payload.comment or "",
            client_id=(client or {}).get("id") or (call.get("client_id") or "admin"),
            route=call.get("route") or "",
            model=call.get("model") or "",
            sources=call.get("sources") or [],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    return {"ok": True, "id": result["id"], "duplicate": result["duplicate"]}


@router.get("/admin/api/feedback", summary="Lister les votes feedback")
async def list_feedback(request: Request, rng: str = Query("7d", alias="range"), rating: str = ""):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    if rng not in feedback.RANGES:
        rng = "7d"
    if rating not in ("",) + feedback.RATINGS:
        rating = ""
    return {"summary": feedback.summary(rng), "items": feedback.list_items(rng, rating)}


@router.post("/admin/api/feedback/{item_id}/resolve", summary="Marquer un vote traité")
async def resolve_feedback(item_id: str, payload: ResolveRequest, request: Request):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    try:
        feedback.resolve(item_id, payload.status, payload.note or "")
    except KeyError as exc:
        raise HTTPException(404, "Vote introuvable.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True}
