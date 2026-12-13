"""
/deepsearch — recherche consolidee (corpus + web) avec synthese LLM citee.

- `POST /deepsearch` : API publique (cle client, scope `read`, plan deepsearch)
- `POST /admin/api/deepsearch/run` : interface admin (session admin uniquement)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import llm_budget, model_catalog, plans
from core.monitoring import agent_stats
from core.concurrency import TooBusy
from core.logging_setup import log_event, request_id_var
from core.settings import _get_setting
from routes.guards import admin_as_client, concurrency_slot, is_admin_request
from routes.oauth import extract_and_verify_client, require_scope
from routes.premium_license import FEATURE_DEEPSEARCH, require_premium
from sources import corpus
from sources.deepsearch_answer import build_sources, synthesize
from sources.pipeline import retrieve_web

from clients import log_request
from routes.rate_limit import get_client_ip
logger = logging.getLogger("websearch-agent.deepsearch")
router = APIRouter(tags=["Deepsearch"])

CACHE_TTL = 300
_cache: dict[str, tuple[float, dict]] = {}
_REPO = Path(__file__).resolve().parent.parent
USAGE_LOG = _REPO / "data" / "deepsearch_usage.jsonl"


class DeepSearchRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    mode: str = Field("fast", pattern="^(fast|deep)$")
    use_corpus: bool = True
    use_web: bool = True
    include_answer: bool = True
    max_sources: int = Field(8, ge=3, le=15)
    corpus_limit: int = Field(6, ge=1, le=10)
    time_range: str | None = Field(None, pattern="^(day|week|month|year)$")
    include_domains: list[str] | None = None
    exclude_domains: list[str] | None = None
    language: str | None = Field(None, max_length=10)
    model: str | None = Field(None, max_length=120)


def _cache_key(payload: DeepSearchRequest) -> str:
    raw = payload.model_dump_json()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _log_usage(payload: DeepSearchRequest, result: dict, duration: float, cache_hit: bool) -> None:
    try:
        from core import api_calls as _ac
        _u = result.get("usage") or {}
        _ac.note(
            model=result.get("model"),
            tokens_in=_u.get("prompt_tokens") or _u.get("input_tokens") or 0,
            tokens_out=_u.get("completion_tokens") or _u.get("output_tokens") or 0,
            cost=_u.get("cost_usd") or 0,
            cached=cache_hit,
            sources=result.get("sources") or [],
            path="deepsearch/" + str(getattr(payload, "mode", "")),
        )
        if not cache_hit and result.get("model") and (_u.get("prompt_tokens") or _u.get("completion_tokens")):
            _ac.add_llm({
                "kind": "synthesis", "model": result.get("model"), "provider": "default",
                "duration_ms": round(duration * 1000),
                "prompt_tokens": _u.get("prompt_tokens") or 0,
                "completion_tokens": _u.get("completion_tokens") or 0,
                "cost_usd": _u.get("cost_usd") or 0,
            })
    except Exception:
        logger.debug("metadonnees d'appel indisponibles (deepsearch)", exc_info=True)
    entry = {
        "ts": time.time(),
        "q_hash": hashlib.sha256(payload.question.encode("utf-8")).hexdigest()[:16],
        "mode": payload.mode,
        "model": result.get("model"),
        "fallback": result.get("fallback", False),
        "sources": len(result.get("sources", [])),
        "coverage": result.get("coverage", 0),
        "cost_usd": (result.get("usage") or {}).get("cost_usd", 0),
        "duration_ms": round(duration * 1000),
        "cache": cache_hit,
    }
    try:
        USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with USAGE_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.warning("journal d'usage deepsearch indisponible: %s", exc)


async def _run(payload: DeepSearchRequest, client: dict, client_id: str) -> dict:
    plan = plans.for_client(client)
    if not llm_budget.can_spend():
        snap = llm_budget.snapshot()
        raise HTTPException(
            status_code=402,
            detail=f"Budget LLM mensuel atteint ({snap['spent_usd']}$ / {snap['cap_usd']}$).",
        )

    model = (payload.model or _get_setting("deepsearch", "model", None) or model_catalog.DEFAULT_MODEL).strip()
    meta = model_catalog.resolve(model)
    if not plans.allows_model(plan, meta.get("tier", "eco")):
        raise HTTPException(403, f"Modele '{meta['id']}' non autorise par le plan {plan.name}.")

    sources: list[dict] = []
    corpus_hits: list[dict] = []
    web: dict = {"results": [], "tools": []}

    if payload.use_corpus:
        rag = await asyncio.to_thread(corpus.search, payload.question, payload.corpus_limit)
        corpus_hits = rag.get("hits", []) if rag.get("covered") else []

    if payload.use_web:
        web_limit = min(payload.max_sources, plan.max_sources)
        if payload.mode == "deep":
            # Mode deep : elargit la moisson web sans depasser le plan.
            web_limit = min(plan.max_sources, web_limit + 4)
        web = await asyncio.to_thread(
            retrieve_web,
            payload.question,
            web_limit,
            payload.time_range,
            payload.include_domains,
            payload.exclude_domains,
            plan.max_sources,
            "deepsearch",
            multi=True,
        )

    sources = build_sources(corpus_hits, web.get("results", []), limit=payload.max_sources + payload.corpus_limit)

    answer = {"answer": "", "model": None, "usage": {"cost_usd": 0.0}, "fallback": False}
    if payload.include_answer:
        answer = await synthesize(
            payload.question, sources, meta["id"], client_id,
            language=payload.language,
        )
        cost = (answer.get("usage") or {}).get("cost_usd", 0)
        if cost:
            llm_budget.record(cost)

    coverage = 0.0
    if sources:
        coverage = round(min(1.0, len(sources) / max(1, payload.max_sources + payload.corpus_limit)), 2)

    return {
        "question": payload.question,
        "answer": answer.get("answer") or "",
        "sources": sources,
        "queries": [payload.question],
        "coverage": coverage,
        "fallback": bool(answer.get("fallback")),
        "model": answer.get("model") or meta["id"],
        "usage": answer.get("usage") or {"cost_usd": 0.0},
        "tools": web.get("tools", []),
        "budget": llm_budget.snapshot(),
    }


def _log_client(request: Request, client_id: str, payload: DeepSearchRequest,
                result: dict, cached: bool) -> None:
    """Trace l'appel dans `client_logs` (panneau Clients de l'admin)."""
    if not client_id or client_id == "admin":
        return
    try:
        asyncio.create_task(asyncio.to_thread(
            log_request, client_id, "/deepsearch", "POST", 200,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            metadata={"query": payload.question[:100], "path": "deepsearch/" + payload.mode,
                      "tools_used": list(result.get("tools") or []),
                      "models_used": [result.get("model")] if result.get("model") else [],
                      "cached": bool(cached),
                      "response_time_ms": result.get("duration_ms") or 0},
        ))
    except Exception as exc:  # ne jamais bloquer la reponse
        logger.debug("journalisation client /deepsearch indisponible: %s", exc)


async def _handle(payload: DeepSearchRequest, request: Request) -> dict:
    require_premium(FEATURE_DEEPSEARCH)
    from core import features

    if not features.deepsearch():
        raise HTTPException(403, "DeepSearch desactive par l'administrateur.")
    is_admin = is_admin_request(request)
    client = extract_and_verify_client(request) if request else None
    if not is_admin:
        require_scope("read")(client)
        plans_plan = plans.for_client(client)
        if not plans_plan.deepsearch:
            raise HTTPException(403, f"Deepsearch non inclus dans le plan {plans_plan.name}.")
    plan_client = client or admin_as_client(request)
    client_ip = get_client_ip(request)
    client_id = client["id"] if client else "admin"

    key = _cache_key(payload)
    cached = _cache.get(key)
    if cached and time.time() - cached[0] < CACHE_TTL:
        result = dict(cached[1], cached=True)
        _log_usage(payload, result, 0.0, True)
        _log_client(request, client_id, payload, result, True)
        result["request_id"] = request_id_var.get() or ""
        return result

    started = time.time()
    try:
        async with concurrency_slot(plan_client, client_ip):
            result = await _run(payload, plan_client, client_id)
    except HTTPException:
        raise
    except TooBusy as exc:
        raise HTTPException(429, "Trop de requetes simultanees.", headers={"Retry-After": "2"}) from exc
    except Exception:
        agent_stats.record(False, time.time() - started)
        raise

    duration = time.time() - started
    agent_stats.record(True, duration)
    result["cached"] = False
    result["duration_ms"] = round(duration * 1000)
    _cache[key] = (time.time(), result)
    if len(_cache) > 500:
        _cache.pop(next(iter(_cache)))
    _log_usage(payload, result, duration, False)
    _log_client(request, client_id, payload, result, False)
    log_event(
        logger, "deepsearch.end", msg="recherche consolidee",
        sources=len(result["sources"]), model=result.get("model"),
        cost_usd=(result.get("usage") or {}).get("cost_usd", 0),
        duration_ms=result["duration_ms"], fallback=result.get("fallback", False),
    )
    return dict(result, request_id=request_id_var.get() or "")


@router.post("/deepsearch", summary="Recherche consolidee corpus + web avec synthese citee")
async def deepsearch(payload: DeepSearchRequest, request: Request):
    return await _handle(payload, request)


@router.post("/admin/api/deepsearch/run", summary="Deepsearch depuis l'interface admin")
async def deepsearch_admin(payload: DeepSearchRequest, request: Request):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    return await _handle(payload, request)


# ─── Admin : reglages, catalogue de modeles, usage ────────────────────────


@router.get("/admin/api/deepsearch/settings", summary="Reglages deepsearch")
async def get_settings(request: Request):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    from core.settings import _load_settings

    settings = _load_settings()
    return {
        "deepsearch": settings.get("deepsearch", {}),
        "chat": settings.get("chat", {}),
        "budget": llm_budget.snapshot(),
        "default_model": model_catalog.DEFAULT_MODEL,
    }


@router.post("/admin/api/deepsearch/settings", summary="Mettre a jour les reglages deepsearch")
async def update_settings(request: Request):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    from core.settings import _load_settings, _save_settings

    data = await request.json()
    settings = _load_settings()
    section = settings.setdefault("deepsearch", {})
    for key in ("model", "mode", "monthly_budget_usd"):
        if key in data:
            section[key] = data[key]
    if "chat_model" in data:
        settings.setdefault("chat", {})["model"] = data["chat_model"]
    _save_settings(settings)
    return {"status": "ok", "deepsearch": section, "chat": settings.get("chat", {})}


@router.get("/admin/api/models/catalog", summary="Catalogue des modeles OpenCode")
async def models_catalog(request: Request, refresh: bool = False):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    if refresh:
        await asyncio.to_thread(model_catalog.refresh)
    items = await asyncio.to_thread(model_catalog.models)
    summary = {
        "total": len(items),
        "available": sum(1 for m in items if m["available"]),
        "free": sum(1 for m in items if m["tier"] == "free"),
        "tiers": {tier: sum(1 for m in items if m["tier"] == tier)
                  for tier in ("free", "eco", "standard", "high")},
    }
    return {"models": items, "summary": summary, "default": model_catalog.DEFAULT_MODEL}


@router.get("/admin/api/deepsearch/usage", summary="Usage et couts deepsearch")
async def usage(request: Request, limit: int = 50):
    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    entries: list[dict] = []
    if USAGE_LOG.is_file():
        for line in USAGE_LOG.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                logger.debug("ligne d'usage illisible ignoree")
    return {"budget": llm_budget.snapshot(), "entries": entries}
