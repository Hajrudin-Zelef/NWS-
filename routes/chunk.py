"""
Route publique des chunks du corpus : `/c/<token>`.

Le jeton est signe (cf. `core.chunk_links`), donc aucune cle d'API n'est
necessaire cote navigateur : un lien de citation reste consultable sans
exposer le reste du corpus (pas d'enumeration, revocation par rotation du
secret). Lecture seule, `noindex`, rate-limit par IP.
"""

from __future__ import annotations

import html
import logging
import sqlite3

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from core import chunk_links
from routes.rate_limit import _check_rate, get_client_ip
from sources import corpus

logger = logging.getLogger("websearch-agent.chunk")
router = APIRouter(tags=["Chunk"])

_MAX_BODY = 200_000
_RATE_MAX = 120


def read_chunk(path: str) -> tuple[str, str] | None:
    """(titre, corps) du chunk, ou None s'il est introuvable."""
    try:
        conn = sqlite3.connect(f"file:{corpus.INDEX_PATH}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT title, body FROM chunks WHERE path = ? LIMIT 1", (path,)
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.warning("lecture chunk impossible (%s): %s", path, exc)
        return None
    if not row:
        return None
    return (row[0] or path, row[1] or "")


def _page(title: str, path: str, body: str) -> str:
    corpus_name = path.split("/", 1)[0] if "/" in path else ""
    return (
        "<!DOCTYPE html><html lang=\"fr\"><head><meta charset=\"utf-8\">"
        "<meta name=\"robots\" content=\"noindex,nofollow\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{html.escape(title)}</title></head>"
        "<body style=\"margin:0;background:#09090b;color:#e4e4e7;"
        "font:15px/1.6 ui-sans-serif,system-ui,-apple-system,sans-serif\">"
        "<main style=\"max-width:860px;margin:0 auto;padding:32px 20px 64px\">"
        "<header style=\"border-bottom:1px solid #27272a;padding-bottom:16px;margin-bottom:24px\">"
        f"<div style=\"font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#71717a\">"
        f"Corpus externe · {html.escape(corpus_name)}</div>"
        f"<h1 style=\"font-size:22px;margin:6px 0 0\">{html.escape(title)}</h1>"
        f"<div style=\"font-size:12px;color:#52525b;margin-top:6px\">{html.escape(path)}</div>"
        "</header>"
        "<pre style=\"white-space:pre-wrap;word-wrap:break-word;font:inherit;margin:0\">"
        f"{html.escape(body)}</pre>"
        "</main></body></html>"
    )


@router.get("/c/{token}", summary="Consulter un chunk du corpus via un lien signe")
async def get_chunk(token: str, request: Request):
    path = chunk_links.verify_token(token)
    if not path:
        raise HTTPException(status_code=404, detail="Lien invalide ou expire.")
    allowed, retry_after = _check_rate(
        f"chunk:{get_client_ip(request)}", max_requests=_RATE_MAX
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Trop de requetes.",
            headers={"Retry-After": str(retry_after)},
        )
    data = read_chunk(path)
    if not data:
        raise HTTPException(status_code=404, detail="Document introuvable.")
    title, body = data
    return HTMLResponse(
        _page(title, path, body[:_MAX_BODY]),
        headers={
            "X-Robots-Tag": "noindex",
            "Cache-Control": "private, max-age=3600",
        },
    )
