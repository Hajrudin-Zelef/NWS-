"""Documentation client publique (`/guides`), accessible sans session admin.

Sert le même lecteur que `/admin/docs` et les Markdown de `docs-users/`, avec
les mêmes garde-fous de chemin. C'est la porte d'entrée documentation d'un
acheteur qui n'a pas encore de compte admin.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parent.parent
DOCS_USERS_DIR = ROOT / "docs-users"
DOCS_HTML = ROOT / "admin" / "docs.html"

router = APIRouter(tags=["Documentation"])


@router.get("/guides", summary="Documentation client")
def guides():
    """Page de documentation publique."""
    if not DOCS_HTML.is_file():
        raise HTTPException(status_code=404, detail="Documentation indisponible")
    return FileResponse(DOCS_HTML, media_type="text/html")


@router.get("/guides/file/{filename:path}", summary="Document client")
def guide_file(filename: str):
    """Sert un Markdown de docs-users/ (lecture seule, sans authentification)."""
    if not filename or not filename.endswith(".md"):
        raise HTTPException(status_code=404, detail="Document introuvable")
    if ".." in Path(filename).parts or Path(filename).is_absolute():
        raise HTTPException(status_code=400, detail="Chemin invalide")

    root = DOCS_USERS_DIR.resolve()
    target = (root / filename).resolve()
    if root not in target.parents and target != root:
        raise HTTPException(status_code=400, detail="Chemin invalide")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Document introuvable")

    return FileResponse(target, media_type="text/markdown; charset=utf-8")
