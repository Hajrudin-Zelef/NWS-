"""
Routes API principales — /chat, /search, /datasets, /health, /threads.
Extrait de server.py lors du refactoring.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
import unicodedata
import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent import run_agent_async
from clients import log_request
from core import features, llm_budget, model_catalog, plans
from core.events import fire_webhook
from core.opencode import session_id as opencode_session
from core.settings import _get_setting
from core.monitoring import agent_stats, rate_limit_stats
from core.api_calls import note as _note
from core.logging_setup import request_id_var
from core.prompts import _get_refusal_markers
from routes.oauth import extract_and_verify_client, require_scope
from routes.guards import (
    admin_as_client,
    concurrency_slot,
    is_admin_request,
    require_feature,
)
from routes.rate_limit import _check_rate
from sources.datasets import datasets_search
from threads import (
    add_message,
    create_thread,
    delete_thread,
    get_thread,
    get_thread_context,
    list_threads,
)

from routes.rate_limit import get_client_ip
logger = logging.getLogger("websearch-agent")
router = APIRouter(tags=["API"])

# ============================================================================
# RESEARCH RESPONSE CACHE — LRU + Single-Flight + Negative Caching
# ============================================================================

class SearchResponseCache:
    """Cache in-memory pour /search reponses avec single-flight protection."""

    def __init__(self, max_entries: int = 1000, ttl_seconds: int = 60):
        self._cache: dict[str, dict] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self.negative_ttl_seconds = 2  # Cache les echecs 2s
        self.hits = 0
        self.misses = 0
        self.negative_hits = 0

    def _make_key(self, query: str, max_results: int, time_range: str | None) -> str:
        normalized = query.lower().strip()
        return hashlib.md5(f"{normalized}|{max_results}|{time_range or ''}".encode(), usedforsecurity=False).hexdigest()

    def _is_expired(self, entry: dict) -> bool:
        return time.time() > entry.get("expires_at", 0)

    def get(self, key: str) -> tuple[bool, dict | None]:
        """Retourne (hit, data). hit=False si miss ou expired."""
        entry = self._cache.get(key)
        if not entry:
            return False, None
        if self._is_expired(entry):
            self._cache.pop(key, None)
            return False, None
        return True, entry["data"]

    def set(self, key: str, data: dict) -> None:
        """Set positive or negative (empty results with short TTL)."""
        if key in self._cache:
            self._cache.pop(key)
        elif len(self._cache) >= self.max_entries:
            evict_key = next(iter(self._cache))
            self._cache.pop(evict_key, None)
            self._locks.pop(evict_key, None)

        is_negative = not data or len(data.get("sources", [])) == 0
        ttl = self.negative_ttl_seconds if is_negative else self.ttl_seconds
        self._cache[key] = {
            "data": data,
            "expires_at": time.time() + ttl,
        }

    async def acquire(self, key: str) -> asyncio.Lock:
        """Acquire a lock for single-flight caching."""
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    def clear(self) -> int:
        """Vide le cache et retourne le nombre d'entrees supprimees."""
        count = len(self._cache)
        self._cache.clear()
        self._locks.clear()
        return count

    def stats(self) -> dict:
        total = self.hits + self.misses + self.negative_hits
        return {
            "hits": self.hits,
            "misses": self.misses,
            "negative_hits": self.negative_hits,
            "hit_rate": round(self.hits / max(total, 1), 3),
            "entries": len(self._cache),
        }


def _search_cache_key(
    query: str,
    max_results: int,
    time_range: str | None,
    include: str = "",
    exclude: str = "",
    group: str = "",
    enrich: str = "off",
) -> str:
    """Cle de cache de /search : le mode d'enrichissement en fait partie.

    Sans cela, un client enrichi et un client non enrichi se serviraient
    mutuellement leurs reponses mises en cache.
    """
    normalized = query.lower().strip()
    raw = f"{normalized}|{max_results}|{time_range or ''}|{include}|{exclude}|{group}|{enrich}"
    return hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()


search_cache = SearchResponseCache(max_entries=1000, ttl_seconds=60)

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
_DEFAULT_ANON = "false" if ENVIRONMENT == "production" else "true"
PUBLIC_API_ANONYMOUS = os.getenv("PUBLIC_API_ANONYMOUS", _DEFAULT_ANON).lower() == "true"


def _is_refusal(text: str) -> bool:
    """Detecte si la reponse est un refus — texte vide, markers, amorces.

    Pas d'heuristique de longueur : une reponse courte et juste ("Oui, c'est
    exact.") n'est pas un refus, et le badge "Reponse refusee" s'affichait sur
    des reponses valides.
    """
    if not text or len(text.strip()) < 10:
        return True  # Trop court = refus implicite

    normalized = unicodedata.normalize("NFKD", text.lower())
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))

    # 1. Check markers de refus
    markers = _get_refusal_markers()
    if any(marker.lower() in normalized for marker in markers):
        return True

    # 2. Reponse qui commence par une amorce de refus
    refusal_starts = [
        "desole", "desolé", "pardonnez", "excusez",
        "sorry", "apologies", "unfortunately",
        "je n'ai pas", "je ne trouve pas", "impossible",
    ]
    if any(normalized.startswith(start) for start in refusal_starts):
        return True

    return False


# ============================================================================
# CHAT
# ============================================================================

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    thread_id: str | None = None
    stream: bool = False
    model: str | None = None
    skill: str | None = None


class ChatResponse(BaseModel):
    response: str
    refused: bool = False
    thread_id: str
    request_id: str = ""


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _chat_stream(req, client, client_id: str, client_ip: str, thread_id: str, req_id: str,
                 model: str | None = None, session: str | None = None,
                 skill_prompt: str | None = None):
    """Reponse en flux (SSE) : meta, delta..., done. Persiste le message a la fin."""
    from agent import run_agent_stream

    chosen_model = model

    async def generator():
        parts: list[str] = []
        model = "unknown"
        async with concurrency_slot(client, client_ip):
            try:
                stream_kwargs = {
                    "thread_id": thread_id, "request_id": req_id,
                    "model_override": chosen_model, "session": session,
                    "max_tools": plans.effective_sources(client),
                    "skill_prompt": skill_prompt,
                }
                if client_id:
                    stream_kwargs["client_id"] = client_id
                async for event in run_agent_stream(req.message, **stream_kwargs):
                    kind = event.get("type")
                    if kind == "meta":
                        model = event.get("model", model)
                        yield _sse("meta", event)
                    elif kind == "delta":
                        parts.append(event.get("text", ""))
                        yield _sse("delta", {"text": event.get("text", "")})
                    elif kind == "done":
                        answer = event.get("response") or "".join(parts)
                        refused = _is_refusal(answer)
                        model = (event.get("metadata") or {}).get("model", model)
                        await asyncio.to_thread(add_message, thread_id, "assistant", answer, {"refused": refused})
                        if client_id:
                            await asyncio.to_thread(
                                log_request, client_id, "/chat", "POST", 200,
                                ip_address=client_ip, user_agent="",
                                metadata={"query": req.message[:100], "stream": True, "models_used": [model]},
                            )
                        yield _sse("done", {
                            "response": answer,
                            "refused": refused,
                            "thread_id": thread_id,
                            "model": model,
                            "request_id": request_id_var.get() or req_id,
                        })
            except asyncio.CancelledError:
                logger.info("[%s] flux interrompu par le client", req_id)
                raise
            except Exception as exc:
                logger.error("[%s] flux en erreur: %s", req_id, exc, exc_info=True)
                yield _sse("error", {"error": type(exc).__name__})

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/chat", response_model=ChatResponse, summary="Envoyer un message", description="Envoie un message a l'agent et retourne la reponse. Cree automatiquement un thread.")
async def chat(req: ChatRequest, request: Request) -> ChatResponse:
    req_id = uuid.uuid4().hex[:8]
    client_ip = get_client_ip(request)
    client_id = ""

    # Auth centralisée (JWT ou API key)
    has_credentials = (
        request.headers.get("Authorization", "").startswith("Bearer ")
        or request.headers.get("X-API-Key")
    )
    client = extract_and_verify_client(request)
    if client:
        require_scope("write")(client)
        client_id = client["id"]
        client_rate_limit = client.get("rate_limit", 30)
        rate_limit_ok, retry_after = _check_rate(f"client:{client_id}", max_requests=client_rate_limit)
        if not rate_limit_ok:
            rate_limit_stats.record(f"client:{client_id}")
            logger.warning("[%s] Rate limit atteint pour client %s (limite: %d)", req_id, client_id, client_rate_limit)
            raise HTTPException(status_code=429, detail=f"Trop de requetes. Limite: {client_rate_limit}/min. Retry dans {retry_after}s.", headers={"Retry-After": str(retry_after)})
        daily_cap = plans.effective_daily_cap(client)
        if daily_cap:
            from core import api_calls as _ac

            used_today = await asyncio.to_thread(_ac.client_calls_today, client_id)
            if used_today >= daily_cap:
                raise HTTPException(
                    status_code=429,
                    detail=f"Plafond quotidien atteint ({daily_cap} appels).",
                    headers={"Retry-After": "3600"},
                )
        request.state.client = client
    elif has_credentials:
        raise HTTPException(status_code=401, detail="Cle d'API ou token invalide.")
    else:
        # Pas de credentials — l'interface admin (cookie de session) reste
        # autorisee meme quand l'acces anonyme est ferme.
        admin_session = is_admin_request(request)
        if not admin_session and not features.anonymous(PUBLIC_API_ANONYMOUS):
            raise HTTPException(status_code=401, detail="Authentification requise en production.")
        if not admin_session:
            rate_limit_ok, retry_after = _check_rate(f"ip:{client_ip}")
            if not rate_limit_ok:
                rate_limit_stats.record(client_ip)
                logger.warning("[%s] Rate limit atteint pour %s", req_id, client_ip)
                raise HTTPException(status_code=429, detail=f"Trop de requetes. Retry dans {retry_after}s.", headers={"Retry-After": str(retry_after)})

    if not llm_budget.can_spend():
        snap = llm_budget.snapshot()
        raise HTTPException(
            status_code=402,
            detail=f"Budget LLM mensuel atteint ({snap['spent_usd']}$ / {snap['cap_usd']}$).",
        )

    logger.info("[%s] Requête reçue: %d chars", req_id, len(req.message[:100]))

    thread_id = req.thread_id
    if not thread_id:
        thread_id = create_thread(req.message, client_id=client_id if client else "")
    else:
        existing = get_thread(thread_id, client_id=client_id if client else "")
        if not existing:
            raise HTTPException(status_code=404, detail="Thread non trouve.")

    plan_client = client or admin_as_client(request)
    plan = plans.for_client(plan_client)
    chosen_model = (req.model or _get_setting("chat", "model", None) or model_catalog.DEFAULT_MODEL).strip()
    meta = model_catalog.resolve(chosen_model)
    allowed_models = client.get("allowed_models") if client else []
    if allowed_models and meta.get("id") not in allowed_models:
        raise HTTPException(
            status_code=403,
            detail=f"Modele '{meta.get('id')}' non autorise pour cette app.",
        )
    if not plans.allows_model(plan, meta.get("tier", "eco")):
        raise HTTPException(
            status_code=403,
            detail=f"Modele '{meta['id']}' (tier {meta.get('tier')}) non autorise par le plan {plan.name}.",
        )
    _note(thread_id=thread_id)
    session = opencode_session(client_id or "admin", thread_id)

    skill_prompt = None
    if req.skill:
        from core.plugin_catalog import SKILL_PROMPTS

        if req.skill not in SKILL_PROMPTS:
            raise HTTPException(status_code=400, detail="Skill inconnu.")
        installed = _get_setting("plugins", "installed", {}) or {}
        state = installed.get(req.skill) if isinstance(installed, dict) else None
        if not state or not state.get("enabled"):
            raise HTTPException(status_code=403, detail="Skill non installe ou desactive.")
        skill_prompt = SKILL_PROMPTS[req.skill]

    if req.stream:
        if not features.streaming():
            raise HTTPException(
                status_code=403,
                detail="Streaming desactive par l'administrateur.",
            )
        require_feature(plan_client, "streaming")
        return _chat_stream(req, plan_client, client_id, client_ip, thread_id, req_id, chosen_model, session, skill_prompt)

    start = time.time()
    try:
        async with concurrency_slot(plan_client, client_ip):
            agent_kwargs = {
                "thread_id": thread_id, "request_id": req_id,
                "model_override": chosen_model, "session": session,
                "max_tools": plans.effective_sources(plan_client),
                "skill_prompt": skill_prompt,
            }
            if client_id:
                agent_kwargs["client_id"] = client_id
            result = await run_agent_async(req.message, **agent_kwargs)
            if (result.get("metadata") or {}).get("error") == "all_models_failed":
                logger.warning("[%s] modele %s indisponible, repli sur le pool", req_id, chosen_model)
                fallback_kwargs = {
                    "thread_id": thread_id, "request_id": req_id,
                    "max_tools": plans.effective_sources(plan_client),
                    "skill_prompt": skill_prompt,
                }
                if client_id:
                    fallback_kwargs["client_id"] = client_id
                result = await run_agent_async(req.message, **fallback_kwargs)
        answer = result["response"]
        agent_metadata = result["metadata"]
        refused = _is_refusal(answer)
        duration = time.time() - start

        request.state.agent_metadata = agent_metadata

        sources = (agent_metadata or {}).get("sources") or []
        asyncio.create_task(asyncio.to_thread(
            add_message, thread_id, "assistant", answer,
            {"refused": refused, "sources": sources},
        ))
        from core.memory import maybe_summarize

        asyncio.create_task(maybe_summarize(thread_id))

        model_used = agent_metadata.get("model", "unknown")
        _note(refused=refused)
        logger.info("[%s] Réponse envoyée en %.1fs (modèle: %s, refusé: %s)", req_id, duration, model_used, refused)
        agent_stats.record(True, duration)
        if client_id:
            asyncio.create_task(asyncio.to_thread(
                log_request, client_id, "/chat", "POST", 200,
                ip_address=client_ip,
                user_agent=request.headers.get("user-agent", ""),
                metadata={"query": req.message[:100], "path": agent_metadata.get("path", ""), "models_used": [model_used], "response_time_ms": int(duration * 1000), "tools_used": agent_metadata.get("tools_used", [])},
            ))
        asyncio.create_task(fire_webhook("chat.completed", {
            "request_id": req_id,
            "thread_id": thread_id,
            "model": model_used,
            "duration": round(duration, 2),
            "refused": refused,
            "message_length": len(req.message),
        }))
        return {"response": answer, "refused": refused, "thread_id": thread_id,
                "request_id": request_id_var.get() or req_id}
    except HTTPException:
        raise
    except Exception as e:
        duration = time.time() - start
        agent_stats.record(False, duration)
        logger.error("[%s] Erreur après %.1fs: %s: %s", req_id, duration, type(e).__name__, e, exc_info=True)
        asyncio.create_task(fire_webhook("chat.error", {
            "request_id": req_id,
            "thread_id": thread_id,
            "error": type(e).__name__,
            "duration": round(duration, 2),
        }))
        raise HTTPException(status_code=500, detail="Erreur interne du serveur.")


# ============================================================================
# DATASETS
# ============================================================================

@router.get("/datasets", summary="Rechercher des datasets", description="Recherche dans ~1000 datasets publics (statiques + temps reel).")
async def list_datasets(
    query: str = Query("", max_length=500),
    max_results: int = Query(10, ge=1, le=100),
    request: Request = None,
):
    """Recherche datasets. En production: admin ou scope 'read' requis."""
    client_ip = get_client_ip(request)

    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session") if request else None
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request) if request else None
            if not client or "read" not in client.get("scopes", []):
                raise HTTPException(status_code=401, detail="Non autorisé")

    rate_limit_ok, retry_after = _check_rate(client_ip)
    if not rate_limit_ok:
        raise HTTPException(status_code=429, detail=f"Trop de requetes. Retry dans {retry_after}s.", headers={"Retry-After": str(retry_after)})

    logger.info("Datasets query: %.100s", query)
    try:
        results = datasets_search(query=query, max_results=max_results)
        _note(path="datasets", results=len(results),
              sources=[{"source": str(r.get("source") or r.get("provider") or "datasets")} for r in results[:12] if isinstance(r, dict)])
        return {"query": query, "count": len(results), "datasets": results}
    except Exception as e:
        logger.error("Erreur datasets: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=500, detail="Erreur interne du serveur.")


# ============================================================================
# HEALTH
# ============================================================================

@router.get("/health", summary="Health check", description="Verifie l'etat de la base de donnees et de la memoire.")
async def health():
    """Health check verifie DB + memoire (+ version et sources actives)."""
    from core.version import commit as build_commit, version as app_version

    checks = {"status": "ok", "db": "ok", "version": app_version(), "commit": build_commit()}
    try:
        from sources.registry import REGISTRY
        from sources.router import _has_valid_key, _is_tool_disabled

        tools = set(REGISTRY)
        active = [t for t in tools if not _is_tool_disabled(t) and _has_valid_key(t)]
        checks["sources_active"] = len(active)
        checks["sources_total"] = len(tools)
    except Exception as exc:
        logger.warning("health: inventaire sources indisponible: %s", exc)
        checks["sources_active"] = 0
    try:
        from infra.db import ping as _db_ping
        _db_ping()
    except Exception as e:
        logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "routes/api.py:302"}})
        checks["status"] = "degraded"
        checks["db"] = f"error: {type(e).__name__}"
    return checks


@router.get("/metrics", summary="Metriques detaillees", description="Retourne les metriques : sources, cache, agent, circuit breaker.")
async def metrics(request: Request):
    """Metriques detaillees — protection admin ou scope admin/read en production."""
    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session")
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request)
            if not client or ("admin" not in client.get("scopes", []) and "read" not in client.get("scopes", [])):
                raise HTTPException(status_code=401, detail="Non autorisé")
    from core.cache import _cache_stats
    from core.circuit_breaker import circuit_breaker
    from core.monitoring import get_all_metrics

    all_metrics = get_all_metrics()
    all_metrics["cache"]["size"] = _cache_stats()["size"]
    all_metrics["cache"]["max_size"] = _cache_stats()["max_size"]
    all_metrics["circuit_breaker"] = circuit_breaker.stats()
    return all_metrics


# ============================================================================
# SEARCH — endpoint structure pour DSH
# ============================================================================

class SearchSource(BaseModel):
    url: str
    title: str = ""
    snippet: str = ""
    content: str = ""
    type: str = "web"   # "web" | "corpus" (enrichissement CETAS Lite)


class SearchResponse(BaseModel):
    sources: list[SearchSource]
    query: str
    count: int
    truncated: bool = False


@router.get("/search", response_model=SearchResponse, summary="Recherche web", description="Recherche web multi-sources avec deduplication et tri par pertinence.")
async def search(
    q: str = Query(..., min_length=1, max_length=500),
    max_results: int = Query(10, ge=1, le=30),
    time_range: str | None = Query(None, description="Filtrer par fraicheur: day, week, month, year"),
    include_domains: str | None = Query(None, description="Domaines a inclure (separes par virgule)"),
    exclude_domains: str | None = Query(None, description="Domaines a exclure (separes par virgule)"),
    read_top: int = Query(0, ge=0, le=3, description="Lit le contenu des N premiers resultats"),
    request: Request = None,
):
    """Endpoint de recherche structuree pour providers externes (DSH)."""
    # Parser les domaines avec validation
    def _parse_domains(raw: str | None, max_count: int = 20) -> list[str] | None:
        if not raw:
            return None
        domains = [d.strip().lower() for d in raw.split(",") if d.strip()]
        if len(domains) > max_count:
            domains = domains[:max_count]
        return domains if domains else None

    parsed_include = _parse_domains(include_domains)
    parsed_exclude = _parse_domains(exclude_domains)

    client_ip = get_client_ip(request)
    client_id = ""
    allowed_sources: list[str] = []

    # Auth centralisée (JWT ou API key)
    has_credentials = (
        request and (
            request.headers.get("Authorization", "").startswith("Bearer ")
            or request.headers.get("X-API-Key")
        )
    )
    client = extract_and_verify_client(request) if request else None
    if client:
        require_scope("read")(client)
        client_id = client["id"]
        allowed_sources = client.get("allowed_sources") or []
        client_rate_limit = client.get("rate_limit", 30)
        rate_limit_ok, retry_after = _check_rate(f"client:{client_id}", max_requests=client_rate_limit)
        if not rate_limit_ok:
            rate_limit_stats.record(f"client:{client_id}")
            logger.warning("Rate limit atteint pour client %s (limite: %d)", client_id, client_rate_limit)
            raise HTTPException(status_code=429, detail=f"Trop de requetes. Limite: {client_rate_limit}/min. Retry dans {retry_after}s.", headers={"Retry-After": str(retry_after)})
        daily_cap = plans.effective_daily_cap(client)
        if daily_cap:
            from core import api_calls as _ac

            used_today = await asyncio.to_thread(_ac.client_calls_today, client_id)
            if used_today >= daily_cap:
                raise HTTPException(
                    status_code=429,
                    detail=f"Plafond quotidien atteint ({daily_cap} appels).",
                    headers={"Retry-After": "3600"},
                )
    elif has_credentials:
        raise HTTPException(status_code=401, detail="Cle d'API ou token invalide.")
    else:
        # Pas de credentials — l'interface admin (cookie de session) reste
        # autorisee meme quand l'acces anonyme est ferme.
        admin_session = is_admin_request(request)
        if not admin_session and not features.anonymous(PUBLIC_API_ANONYMOUS):
            raise HTTPException(status_code=401, detail="Authentification requise en production.")
        if not admin_session:
            rate_limit_ok, retry_after = _check_rate(f"ip:{client_ip}")
            if not rate_limit_ok:
                rate_limit_stats.record(client_ip)
                raise HTTPException(status_code=429, detail=f"Trop de requetes. Retry dans {retry_after}s.", headers={"Retry-After": str(retry_after)})

    logger.info("Search query (%d chars): %.100s", len(q), q)

    # Groupe avant le cache (la cle est par groupe). Le tirage a lieu
    # apres le miss, ci-dessous : les hits ne consomment pas la rotation.
    from sources.router import route_query

    routing = route_query(q, pick_tool=False)

    # ——— Cache recherche (Lru + single-flight + negative caching) ———
    from core import search_enrich
    from routes.premium_license import premium_enabled

    enrich_mode = search_enrich.effective_mode(client, premium_enabled("rag") and features.rag())
    parsed_include_str = ",".join(parsed_include) if parsed_include else ""
    parsed_exclude_str = ",".join(parsed_exclude) if parsed_exclude else ""
    cache_key_full = _search_cache_key(
        q + (("|src:" + ",".join(allowed_sources)) if allowed_sources else ""),
        max_results, time_range, parsed_include_str, parsed_exclude_str,
        routing["group"], enrich_mode,
    )

    # Hit cache → retour immédiat
    hit, cached_data = search_cache.get(cache_key_full)
    if hit:
        search_cache.hits += 1
        logger.debug("[Cache HIT] %s", q[:60])
        from core import api_calls as _ac; _ac.note(cached=True, path="search/cache")
        return JSONResponse(
            content=cached_data,
            status_code=200,
            headers={"X-Cache": "HIT"},
        )

    # Miss cache → slot de concurrence + single-flight
    async with concurrency_slot(client, client_ip):
        lock = await search_cache.acquire(cache_key_full)
        async with lock:
            # Double-check après acquisition du lock
            hit, cached_data = search_cache.get(cache_key_full)
            if hit:
                search_cache.hits += 1
                logger.debug("[Cache HIT post-lock] %s", q[:60])
                from core import api_calls as _ac; _ac.note(cached=True, path="search/cache")
                return JSONResponse(
                    content=cached_data,
                    status_code=200,
                    headers={"X-Cache": "HIT"},
                )

            search_cache.misses += 1
            logger.info("[Cache MISS] %s", q[:60])

            try:
                import concurrent.futures

                from sources import get_source

                from sources.router import route_multi

                max_tools = plans.effective_sources(client)
                routing = (
                    route_multi(q, max_tools=max_tools)
                    if max_tools > 1 else route_query(q)
                )
                tools = routing["tools"]
                if allowed_sources:
                    tools = [tool for tool in tools if tool in allowed_sources]
                    if not tools:
                        raise HTTPException(
                            status_code=403,
                            detail="Aucune source autorisee pour cette app.",
                        )
                logger.info("Search routing: group=%s tools=%s", routing["group"], tools)

                by_source: dict[str, list[dict]] = {}
                from core.circuit_breaker import circuit_breaker
                from core.source_telemetry import record_call
                from sources import budget
                from sources._base import validate_results

                def _run_source(tool_name: str) -> list[dict]:
                    # Circuit breaker : skip si trop d'echecs recents
                    if not circuit_breaker.allow_request(tool_name):
                        logger.info("Circuit breaker: %s skip (trop d'echecs)", tool_name)
                        return []
                    # Budget : ne jamais depasser le quota quotidien d'une source payante
                    if not budget.try_consume(tool_name):
                        logger.warning("Budget epuise: %s ignoree", tool_name)
                        return []

                    start = time.time()
                    try:
                        func = get_source(tool_name.replace("_search", "") if tool_name.endswith("_search") else tool_name)
                        # Params de base pour toutes les sources
                        call_kwargs: dict = {"query": q, "max_results": min(max_results, 5)}
                        if time_range:
                            call_kwargs["time_range"] = time_range
                        # Tavily : support natif des filtres domaine
                        if tool_name == "tavily_search":
                            if parsed_include:
                                call_kwargs["include_domains"] = parsed_include
                            if parsed_exclude:
                                call_kwargs["exclude_domains"] = parsed_exclude
                        result = validate_results(func(**call_kwargs))
                        record_call(tool_name, result, time.time() - start, origin="search")
                        return result
                    except Exception as e:
                        record_call(
                            tool_name, [], time.time() - start,
                            origin="search", error=True, exc=e,
                        )
                        logger.warning("Search source %s failed: %s", tool_name, e)
                        return []

                def _execute(tool_list: list[str]) -> dict[str, list[dict]]:
                    out: dict[str, list[dict]] = {}
                    executor = concurrent.futures.ThreadPoolExecutor(max_workers=6)
                    futures = {executor.submit(_run_source, t): t for t in tool_list}
                    try:
                        for future in concurrent.futures.as_completed(futures, timeout=12):
                            try:
                                results = future.result(timeout=10)
                                source_name = futures[future]
                                if results:
                                    rows = [dict(r, _source=source_name) for r in results]
                                    out[source_name] = rows
                            except concurrent.futures.TimeoutError:
                                logger.warning("Source timeout (10s), skipping")
                            except Exception:
                                logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "routes/api.py:490"}})
                                pass
                    except TimeoutError:
                        logger.warning("Overall search timeout (12s), returning partial results")
                    finally:
                        executor.shutdown(wait=False, cancel_futures=True)
                    return out

                by_source = _execute(tools)
                if not by_source and routing.get("group") == "payant":
                    from sources import groups

                    fallback = groups.pick("gratuit")
                    if fallback and fallback not in tools:
                        logger.info("Search fallback payant->gratuit: %s", fallback)
                        tools = [fallback]
                        by_source = _execute(tools)

                # Filtrage par domaine (centralise), puis fusion RRF multi-sources
                from core.tools import _filter_by_domains
                from sources.merge import rrf_merge

                filtered = {
                    source: _filter_by_domains(rows, parsed_include, parsed_exclude)
                    for source, rows in by_source.items()
                }
                unique_results = rrf_merge(filtered, limit=max(max_results * 3, 10))

                # Enrichissement corpus (client CETAS Lite) : ajoute des fiches
                # du corpus local, dedupliquees par URL canonique avec le web.
                enrich_applied = "off"
                if enrich_mode != "off":
                    from sources import enrich

                    try:
                        if enrich_mode == "deep" and enrich.is_complex(q):
                            merged_rows = await asyncio.wait_for(
                                asyncio.to_thread(enrich.deep_rows, q, max_results),
                                timeout=15,
                            )
                            if merged_rows:
                                unique_results = merged_rows
                                enrich_applied = "deep"
                        else:
                            corpus_rows = await asyncio.wait_for(
                                asyncio.to_thread(enrich.corpus_rows, q),
                                timeout=2,
                            )
                            if corpus_rows:
                                unique_results = rrf_merge(
                                    {"web": unique_results, "corpus": corpus_rows},
                                    weights={"corpus": 0.9},
                                    limit=max(max_results * 3, 10),
                                )
                                enrich_applied = "corpus"
                        if enrich_applied != "off":
                            logger.info(
                                "Enrichissement %s: %d fiche(s) corpus",
                                enrich_applied,
                                sum(1 for r in unique_results if r.get("type") == "corpus"),
                            )
                    except asyncio.TimeoutError:
                        logger.warning("Enrichissement %s: delai depasse", enrich_mode)
                    except Exception:
                        logger.warning("enrichissement /search ignore", exc_info=True)

                if read_top:
                    from sources.content_extractor import extract_content_async

                    urls = [
                        r["url"] for r in unique_results[:read_top]
                        if r.get("url") and r.get("type") != "corpus"
                    ]
                    pages = await extract_content_async(urls)
                    page_by_url = {p["url"]: p["text"] for p in pages if p.get("url")}
                    for row in unique_results:
                        if row.get("url") in page_by_url:
                            row["content"] = page_by_url[row["url"]][:3000]

                from sources.clean import clean_results
                unique_results = clean_results(unique_results, snippet_limit=300, content_limit=3000)

                try:
                    from core import api_calls as _ac
                    _ac.note(
                        path="search/" + str(routing.get("group", "")),
                        tools_used=(list(filtered.keys()) or list(tools))
                        + ([f"enrich:{enrich_applied}"] if enrich_applied != "off" else []),
                        sources=[{"tool": n, "title": f"{len(r)} résultats"} for n, r in filtered.items()]
                                or [{"tool": t, "title": "aucun résultat"} for t in tools],
                    )
                except Exception:
                    logger.debug("metadonnees d'appel indisponibles (search)", exc_info=True)
                from core.logging_setup import log_event
                log_event(
                    logger, "search.sources", msg="sources consultees",
                    query_len=len(q),
                    per_source={name: len(rows) for name, rows in filtered.items()},
                    candidates=len(tools),
                    merged=len(unique_results),
                    enrich=enrich_applied,
                    corpus=sum(1 for r in unique_results if r.get("type") == "corpus"),
                )

                sources = [
                    SearchSource(
                        url=r.get("url", ""),
                        title=r.get("title", ""),
                        snippet=r.get("snippet", "")[:300],
                        content=r.get("content", ""),
                        type=r.get("type") or "web",
                    )
                    for r in unique_results[:max_results]
                ]

                search_cache.set(cache_key_full, {
                    "sources": [s.model_dump() for s in sources],
                    "query": q,
                    "count": len(sources),
                    "truncated": len(unique_results) > max_results,
                })

                asyncio.create_task(fire_webhook("search.completed", {
                    "query": q,
                    "result_count": len(sources),
                    "truncated": len(unique_results) > max_results,
                }))

                if client_id:
                    asyncio.create_task(asyncio.to_thread(
                        log_request, client_id, "/search", "GET", 200,
                        ip_address=client_ip,
                        user_agent=request.headers.get("user-agent", "") if request else "",
                        metadata={"query": q[:100], "response_time_ms": 0},
                    ))

                return JSONResponse(
                    content={
                        "sources": [s.model_dump() for s in sources],
                        "query": q,
                        "count": len(sources),
                        "truncated": len(unique_results) > max_results,
                    },
                    headers={"X-Cache": "MISS"},
                )
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Search error: %s: %s", type(e).__name__, e, exc_info=True)
                raise HTTPException(status_code=500, detail="Erreur interne du serveur.")


# ============================================================================
# THREADS
# ============================================================================

class ThreadSummary(BaseModel):
    id: str
    title: str
    created_at: float
    updated_at: float


class ThreadDetail(BaseModel):
    id: str
    title: str
    messages: list[dict]
    created_at: float
    updated_at: float


@router.get("/threads", response_model=list[ThreadSummary], summary="Lister les threads", description="Retourne la liste de tous les threads de conversation.")
async def get_threads(request: Request):
    """Liste les threads. En production: admin ou scope 'read' requis."""
    client_id = ""
    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session")
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request)
            if not client or "read" not in client.get("scopes", []):
                raise HTTPException(status_code=401, detail="Non autorisé")
            client_id = client["id"]
    return list_threads(client_id=client_id)


@router.get("/threads/{thread_id}", response_model=ThreadDetail, summary="Detail d'un thread", description="Retourne un thread avec tous ses messages.")
async def get_thread_detail(thread_id: str, request: Request):
    """Detail d'un thread. En production: admin ou scope 'read' requis."""
    if len(thread_id) > 128:
        raise HTTPException(status_code=400, detail="thread_id trop long")
    client_id = ""
    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session")
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request)
            if not client or "read" not in client.get("scopes", []):
                raise HTTPException(status_code=401, detail="Non autorisé")
            client_id = client["id"]
    thread = get_thread(thread_id, client_id=client_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread non trouve.")
    return thread


@router.delete("/threads/{thread_id}", summary="Supprimer un thread", description="Supprime un thread et tous ses messages.")
async def remove_thread(thread_id: str, request: Request):
    """Supprime un thread. En production: admin ou scope 'write' requis."""
    if len(thread_id) > 128:
        raise HTTPException(status_code=400, detail="thread_id trop long")
    client_id = ""
    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session")
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request)
            if not client or "write" not in client.get("scopes", []):
                raise HTTPException(status_code=401, detail="Non autorisé")
            client_id = client["id"]
    delete_thread(thread_id, client_id=client_id)
    return {"status": "deleted"}


@router.get("/threads/{thread_id}/context", summary="Contexte d'un thread", description="Retourne le contexte resume d'un thread pour les LLMs.")
async def get_thread_ctx(thread_id: str, request: Request):
    """Contexte d'un thread. En production: admin ou scope 'read' requis."""
    if len(thread_id) > 128:
        raise HTTPException(status_code=400, detail="thread_id trop long")
    client_id = ""
    if ENVIRONMENT == "production":
        from routes.auth import _validate_session
        token = request.cookies.get("admin_session")
        is_admin = _validate_session(token)
        if not is_admin:
            client = extract_and_verify_client(request)
            if not client or "read" not in client.get("scopes", []):
                raise HTTPException(status_code=401, detail="Non autorisé")
            client_id = client["id"]
    context = get_thread_context(thread_id, client_id=client_id)
    return {"thread_id": thread_id, "context": context}
