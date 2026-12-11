"""
API admin du corpus — /admin/api/corpus/*.

Toutes les routes vivent sous /admin : le middleware de `server.py`
applique la session admin et le jeton CSRF sur les mutations.
La base est en lecture seule ; les ecritures vont dans l'overlay.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from sources import corpus, corpus_dedup, corpus_store, corpus_verify

logger = logging.getLogger("websearch-agent.corpus.api")
router = APIRouter(tags=["Corpus admin"])


# ---------------------------------------------------------------------------
# Modeles
# ---------------------------------------------------------------------------


class ChunkWrite(BaseModel):
    path: str = Field(..., min_length=1, max_length=1024)
    content: str = Field(..., min_length=1)
    sha256: str | None = Field(None, description="sha effectif attendu (verrou optimiste)")
    message: str | None = Field(None, max_length=200)


class ChunkDelete(BaseModel):
    reason: str = Field("", max_length=500)


class DedupApply(BaseModel):
    token: str = Field(..., min_length=8, max_length=128)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _collections() -> list[dict[str, Any]]:
    conn = corpus._connect()
    try:
        rows = conn.execute(
            "SELECT c.corpus, c.title, c.description, c.version, c.source, c.relationship, "
            "c.delta_of, c.tags, c.layer, c.chunk_count, c.updated_at, "
            "(SELECT COUNT(*) FROM chunks k WHERE k.corpus = c.corpus) AS live "
            "FROM collections c ORDER BY c.corpus"
        ).fetchall()
        return [
            {
                "corpus": row["corpus"],
                "title": row["title"],
                "description": row["description"],
                "version": row["version"],
                "source": row["source"],
                "relationship": row["relationship"],
                "delta_of": row["delta_of"],
                "tags": row["tags"],
                "layer": row["layer"],
                "chunks": row["live"],
                "chunk_count": row["chunk_count"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


@router.get("/admin/api/corpus/stats", summary="Etat de l'index corpus")
async def corpus_stats():
    status = await run_in_threadpool(corpus.status)
    collections = await run_in_threadpool(_collections)
    status["collections"] = len(collections)
    return status


@router.get("/admin/api/corpus/collections", summary="Collections du corpus")
async def corpus_collections():
    return {"collections": await run_in_threadpool(_collections)}


@router.get("/admin/api/corpus/collections/{name}", summary="Detail d'une collection")
async def corpus_collection(name: str):
    collections = await run_in_threadpool(_collections)
    match = next((item for item in collections if item["corpus"] == name), None)
    if match is None:
        raise HTTPException(status_code=404, detail="Collection inconnue")
    conn = corpus._connect()
    try:
        by_domain = conn.execute(
            "SELECT domain, COUNT(*) AS n FROM chunks WHERE corpus=? GROUP BY domain ORDER BY n DESC",
            (name,),
        ).fetchall()
        by_role = conn.execute(
            "SELECT role, COUNT(*) AS n FROM chunks WHERE corpus=? GROUP BY role ORDER BY n DESC",
            (name,),
        ).fetchall()
    finally:
        conn.close()
    match["by_domain"] = [dict(row) for row in by_domain]
    match["by_role"] = [dict(row) for row in by_role]
    return match


@router.get("/admin/api/corpus/chunks", summary="Lister les chunks")
async def corpus_chunks(
    collection: str | None = None,
    domain: str | None = None,
    task: str | None = None,
    role: str | None = None,
    layer: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
):
    where = ["1=1"]
    params: list[Any] = []
    for column, value in (
        ("corpus", collection),
        ("domain", domain),
        ("task", task),
        ("role", role),
        ("layer", layer),
    ):
        # Sentinelle « (vide) » de l'admin : filtre les valeurs absentes.
        # Sans elle, `domain=` (chaîne vide) serait ignoré et ne filtrerait rien.
        if value == "__none__":
            where.append("(%s IS NULL OR %s = '')" % (column, column))
        elif value:
            where.append("%s = ?" % column)
            params.append(value)
    if q:
        where.append("(title LIKE ? OR body LIKE ? OR keywords LIKE ?)")
        like = "%" + q.replace("%", "") + "%"
        params.extend([like, like, like])
    clause = " AND ".join(where)

    conn = corpus._connect()
    try:
        total = conn.execute("SELECT COUNT(*) AS n FROM chunks WHERE " + clause, params).fetchone()["n"]
        rows = conn.execute(
            "SELECT path, corpus, doc_id, title, domain, task, role, section, actors, dates, "
            "source, source_anchor, layer, body_len, tokens_est FROM chunks WHERE "
            + clause
            + " ORDER BY corpus, path LIMIT ? OFFSET ?",
            params + [size, (page - 1) * size],
        ).fetchall()
    finally:
        conn.close()
    return {
        "total": total,
        "page": page,
        "size": size,
        "chunks": [dict(row) for row in rows],
    }


@router.get("/admin/api/corpus/chunks/{rel:path}", summary="Lire un chunk")
async def corpus_chunk(rel: str):
    try:
        content, layer = await run_in_threadpool(corpus_store.read_effective, rel)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if content is None:
        raise HTTPException(status_code=404, detail="Chunk introuvable")

    conn = corpus._connect()
    try:
        row = conn.execute(
            "SELECT path, corpus, doc_id, title, domain, task, role, section, actors, dates, "
            "source, source_anchor, source_lines, layer, body_len, tokens_est, sha256 "
            "FROM chunks WHERE path=?",
            (rel,),
        ).fetchone()
    finally:
        conn.close()
    parsed = corpus.parse_chunk(content)
    return {
        "path": rel,
        "layer": layer,
        "sha256": _sha(content),
        "content": content,
        "frontmatter": {key: value for key, value in parsed.items() if key != "body"},
        "chunk": dict(row) if row else None,
        "indexed": row is not None,
    }


@router.get("/admin/api/corpus/search", summary="Recherche dans le corpus")
async def corpus_search(
    q: str = Query(..., min_length=1, max_length=2000),
    limit: int = Query(3, ge=1, le=10),
    collection: str | None = None,
):
    return await run_in_threadpool(corpus.search, q, limit, collection)


@router.get("/admin/api/corpus/verify", summary="Verifier la qualite du corpus")
async def corpus_check(fix: bool = False):
    return await run_in_threadpool(corpus_verify.verify, fix)


@router.get("/admin/api/corpus/duplicates", summary="Rapport de doublons (lecture seule)")
async def corpus_duplicates(
    near_threshold: int = Query(3, ge=0, le=8),
    limit: int = Query(200, ge=1, le=500),
):
    return await run_in_threadpool(corpus_dedup.report, near_threshold, limit)


@router.post("/admin/api/corpus/dedup/apply", summary="Supprimer les doublons exacts")
async def corpus_dedup_apply(payload: DedupApply):
    try:
        return await run_in_threadpool(corpus_dedup.apply, payload.token)
    except corpus_dedup.InvalidToken as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/admin/api/corpus/history", summary="Historique de l'overlay")
async def corpus_history(path: str | None = None, limit: int = Query(50, ge=1, le=500)):
    try:
        entries = await run_in_threadpool(corpus_store.list_history, path, limit)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"entries": entries}


@router.post(
    "/admin/api/corpus/history/{entry_id}/restore",
    summary="Restaurer un etat precedent",
)
async def corpus_history_restore(entry_id: str):
    try:
        result = await run_in_threadpool(corpus_store.restore_history, entry_id)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Entree d'historique introuvable")
    result["index"] = await run_in_threadpool(corpus.index_path, result["path"], "restore")
    return result


# ---------------------------------------------------------------------------
# Ecriture
# ---------------------------------------------------------------------------


@router.post("/admin/api/corpus/chunks", summary="Creer ou surcharger un chunk")
async def corpus_write_chunk(payload: ChunkWrite):
    try:
        current, _ = await run_in_threadpool(corpus_store.read_effective, payload.path)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if payload.sha256 and current is not None and _sha(current) != payload.sha256:
        raise HTTPException(status_code=409, detail="Le chunk a change depuis votre lecture")
    try:
        result = await run_in_threadpool(
            corpus_store.write_chunk, payload.path, payload.content, message=payload.message
        )
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.warning("ecriture chunk %s: %s", payload.path, exc)
        raise HTTPException(status_code=500, detail="Ecriture impossible")
    result["index"] = await run_in_threadpool(corpus.index_path, payload.path, "write")
    return result


@router.delete("/admin/api/corpus/chunks/{rel:path}", summary="Supprimer un chunk")
async def corpus_delete_chunk(rel: str, reason: str = ""):
    try:
        result = await run_in_threadpool(corpus_store.delete_chunk, rel, reason=reason)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunk introuvable")
    result["index"] = await run_in_threadpool(corpus.index_path, rel, "delete")
    return result


@router.post("/admin/api/corpus/chunks/{rel:path}/restore", summary="Restaurer un chunk")
async def corpus_restore_chunk(rel: str):
    try:
        result = await run_in_threadpool(corpus_store.restore_chunk, rel)
    except corpus_store.CorpusPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Rien a restaurer")
    result["index"] = await run_in_threadpool(corpus.index_path, rel, "restore")
    return result


@router.post("/admin/api/corpus/reindex", summary="Reindexer le corpus")
async def corpus_reindex(force: bool = False):
    return await run_in_threadpool(corpus.build_index, force, "admin")


@router.post("/admin/api/corpus/verify", summary="Verifier et corriger")
async def corpus_check_fix(fix: bool = True):
    return await run_in_threadpool(corpus_verify.verify, fix)
