"""
Routes RAG — /rag/search, /rag/status, /rag/corpora.

Le retrieval vit ici (une seule implementation pour tous les consommateurs) ;
l'injection dans le prompt reste chez l'application cliente (front, hôte, scripts).

Auth : cle client obligatoire (scope `read`). Le retrieval est fail-open, mais
l'authentification ne l'est pas : un appelant non identifie recoit 401.
"""

from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from clients import log_request
from core import chunk_links
from routes.oauth import extract_and_verify_client, require_scope
from routes.premium_license import FEATURE_RAG, require_premium
from routes.rate_limit import get_client_ip
from sources import corpus
from core.api_calls import note
from core import crosslingual

logger = logging.getLogger("websearch-agent")
router = APIRouter(tags=["RAG"])

_EMPTY = {
    "corpusVersion": "unknown",
    "covered": False,
    "quality": False,
    "bm25Top": 0.0,
    "rerankTop": None,
    "hits": [],
    "query": "",
    "entities": [],
}


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    limit: int = Field(3, ge=1, le=10)
    corpus: str | None = Field(None, max_length=200)


def _require_read(request: Request) -> None:
    """Exige une cle client valide avec le scope `read` (401/403 sinon)."""
    client = extract_and_verify_client(request)
    require_scope("read")(client)
    request.state.client = client
    require_premium(FEATURE_RAG)


def _merge_hits(primary: dict, secondary: dict, limit: int) -> dict:
    """Garde le classement d'origine, ajoute les fiches de la traduction."""
    hits = list(primary.get("hits") or [])
    seen = {h.get("path") for h in hits}
    for hit in secondary.get("hits") or []:
        path = hit.get("path")
        if path in seen:
            continue
        hits.append(hit)
        seen.add(path)
        if len(hits) >= limit:
            break
    merged = dict(primary)
    merged["hits"] = hits[:limit]
    merged["covered"] = bool(primary.get("covered")) or bool(secondary.get("covered"))
    return merged


def _with_quality(res: dict) -> dict:
    """Ajoute `quality` : couverture ET score au-dessus du seuil partage.

    `covered` reste inchange (compatibilite) ; `quality` permet au consommateur
    d'eviter les faux positifs mesures (ex. « quelle heure est-il », bm25 7.0).
    """
    try:
        score = float(res.get("bm25Top") or 0.0)
    except (TypeError, ValueError):  # silent-ok: score non numerique
        score = 0.0
    res["quality"] = bool(res.get("covered")) and score >= corpus.QUALITY_MIN_BM25
    return res


def _decorate_hits(hits: list[dict]) -> list[dict]:
    """Uniformise les fiches : `url` (source http ou lien signe) + `type`.

    Permet au consommateur de reutiliser son panneau de sources sans savoir
    qu'un chunk n'a pas d'URL publique.
    """
    clean = [h for h in (hits or []) if isinstance(h, dict)]
    paths = [str(h.get("path")) for h in clean if h.get("path")]
    try:
        sources = corpus.sources_for_paths(paths)
    except Exception as exc:  # fail-open : le lien signe suffit
        logger.debug("sources_for_paths indisponible (rag): %s", exc)
        sources = {}
    out: list[dict] = []
    for hit in clean:
        row = dict(hit)
        path = str(row.get("path") or "")
        url = str(sources.get(path) or "")
        if not (url.startswith("http://") or url.startswith("https://")):
            # Fail-closed (2026-12-06) : pas de lien public vers le brut
            # interne. Un lien signe serait un acces permanent et anonyme
            # au chunk via /c/<token> (route sans auth).
            url = ""
        row["url"] = url
        row["type"] = "corpus"
        out.append(row)
    return out


def _log_client(request: Request, payload: RagSearchRequest, hits: int, covered: bool | None) -> None:
    """Trace l'appel dans `client_logs` (panneau Clients de l'admin)."""
    client = getattr(request.state, "client", None)
    if not client:
        return
    try:
        asyncio.create_task(asyncio.to_thread(
            log_request, client["id"], "/rag/search", "POST", 200,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            metadata={"query": payload.query[:100], "path": "rag/search",
                      "tools_used": ["corpus"]},
        ))
    except Exception as exc:  # ne jamais bloquer la reponse
        logger.debug("journalisation client /rag indisponible: %s", exc)


def _should_translate(res: dict, query: str) -> bool:
    """Traduit seulement si la recherche FR n'est pas deja une bonne reponse.

    Une fiche deja couverte avec un bm25 au-dessus du seuil qualite n'a pas
    besoin d'un aller-retour de traduction : mesurer 4 s pour rien depassait
    le timeout de 4 s des consommateurs et vidait l'injection.
    """
    if not (crosslingual.enabled() and crosslingual.looks_french(query)):
        return False
    strong = bool(res.get("covered")) and float(res.get("bm25Top") or 0.0) >= corpus.QUALITY_MIN_BM25
    return not strong


@router.post(
    "/rag/search",
    summary="Recherche dans le corpus local",
    description="Recherche hybride (FTS5 + rerank optionnel) dans les chunks du corpus. "
    "Renvoie les extraits et l'etat de couverture ; le consommateur decide de l'injection.",
)
async def rag_search(payload: RagSearchRequest, request: Request):
    _require_read(request)
    try:
        retrieval_started = time.perf_counter()
        res = await run_in_threadpool(
            corpus.search_multi, payload.query, payload.limit, payload.corpus
        )
        retrieval_ms = round((time.perf_counter() - retrieval_started) * 1000)
        translation_ms = 0
        translation_state = "skipped"
        if isinstance(res, dict) and _should_translate(res, payload.query):
            original = res
            translation_started = time.perf_counter()
            translation = await run_in_threadpool(crosslingual.translate, payload.query)
            if translation:
                wide = max(payload.limit, 8)
                translated_res = await run_in_threadpool(
                    corpus.search, translation, wide, payload.corpus
                )
                keywords = crosslingual.keywords_en(translation)
                keyword_res = None
                if keywords and keywords != translation.lower():
                    keyword_res = await run_in_threadpool(
                        corpus.search, keywords, wide, payload.corpus
                    )
                # L'original garde la tete (fiches FR deja pertinentes), puis la
                # phrase traduite, puis les mots-cles (recall large).
                merged = original
                if isinstance(translated_res, dict):
                    merged = _merge_hits(merged, translated_res, wide)
                if isinstance(keyword_res, dict):
                    merged = _merge_hits(merged, keyword_res, wide)
                merged["hits"] = (merged.get("hits") or [])[: max(payload.limit, 5)]
                # La couverture d'origine fait foi, sauf si une recherche
                # traduite est franchement meilleure (evite les faux positifs
                # sur les questions hors corpus).
                best_en = max(
                    float((translated_res or {}).get("bm25Top") or 0.0),
                    float((keyword_res or {}).get("bm25Top") or 0.0),
                )
                merged["covered"] = bool(original.get("covered")) or (
                    best_en >= 25.0 and bool(merged["hits"])
                )
                merged["queryEn"] = translation
                if keywords:
                    merged["queryKw"] = keywords
                res = merged
                translation_state = "ok"
            else:
                translation_state = "none"
            translation_ms = round((time.perf_counter() - translation_started) * 1000)
        labels = corpus.entity_labels(payload.query)
        if isinstance(res, dict):
            res["hits"] = _decorate_hits(res.get("hits") or [])
            _with_quality(res)
            res["query"] = payload.query[:200]
            res["entities"] = labels
            res["retrievalMs"] = retrieval_ms
            res["translationMs"] = translation_ms
            res["translation"] = translation_state
        _ok = isinstance(res, dict)
        hits = (res.get("hits") if _ok else None) or []
        covered = bool(res.get("covered")) if _ok else None
        note(path="rag/search", results=len(hits), covered=covered,
             quality=res.get("quality") if _ok else None,
             bm25=res.get("bm25Top") if _ok else None,
             entities=len(labels),
             sources=[{"source": str(h.get("corpus") or h.get("source") or payload.corpus or "corpus"),
                       "title": h.get("title") or h.get("path") or h.get("id")}
                      for h in hits if isinstance(h, dict)])
        _log_client(request, payload, len(hits), covered)
        return res
    except Exception as exc:  # fail-open
        logger.warning("rag_search: %s", exc)
        note(path="rag/search", results=0)
        _log_client(request, payload, 0, None)
        return dict(_EMPTY, query=payload.query[:200])


@router.get(
    "/rag/status",
    summary="Etat de l'index corpus",
    description="Version du corpus, nombre de chunks, age de l'index, seuils actifs.",
)
async def rag_status(request: Request):
    _require_read(request)
    try:
        return await run_in_threadpool(corpus.status)
    except Exception as exc:  # fail-open
        logger.warning("rag_status: %s", exc)
        return {"corpusVersion": "unknown", "chunks": 0, "error": str(exc)}


@router.get(
    "/rag/corpora",
    summary="Liste des corpus indexes",
    description="Nom de chaque corpus et nombre de chunks, pour le filtre de recherche.",
)
async def rag_corpora(request: Request):
    _require_read(request)
    try:
        return {"corpora": await run_in_threadpool(corpus.corpora)}
    except Exception as exc:  # fail-open
        logger.warning("rag_corpora: %s", exc)
        return {"corpora": []}
