"""Routes admin des plug-ins code v2 (signes, sandboxed)."""

from __future__ import annotations

import asyncio
import logging
import os

from fastapi import APIRouter, HTTPException, Request

from core import code_plugins
from core.code_plugins import CodePluginError

logger = logging.getLogger("websearch-agent.code_plugins")
router = APIRouter(tags=["Admin"])


def _fail(exc: CodePluginError) -> None:
    raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


def _require_premium() -> None:
    from routes.admin import _plugins_premium

    if not _plugins_premium():
        raise HTTPException(status_code=402, detail="Premium requis pour les plug-ins code.")


@router.get("/admin/code-plugins", summary="Lister les plug-ins code")
async def list_code_plugins():
    return {
        "enabled": code_plugins.enabled(),
        "isolation": code_plugins.isolation(),
        "public_key_configured": bool(os.getenv("CODE_PLUGIN_PUBLIC_KEY", "").strip()),
        "plugins": code_plugins.list_plugins(),
    }


@router.post("/admin/code-plugins/toggle", summary="Activer/desactiver les plug-ins code")
async def toggle_code_plugins(request: Request):
    _require_premium()
    body = await request.json()
    enabled = code_plugins.set_enabled(bool((body or {}).get("enabled", False)))
    return {"status": "ok", "enabled": enabled}


@router.post("/admin/code-plugins/kill", summary="Kill switch des plug-ins code")
async def kill_code_plugins():
    enabled = code_plugins.set_enabled(False)
    logger.warning("kill switch plug-ins code active")
    return {"status": "ok", "enabled": enabled}


@router.post("/admin/code-plugins/install", summary="Installer un plug-in code signe")
async def install_code_plugin(request: Request):
    _require_premium()
    body = await request.json()
    manifest = (body or {}).get("manifest")
    code = (body or {}).get("code")
    if not isinstance(manifest, dict) or not isinstance(code, str):
        raise HTTPException(status_code=400, detail="manifest et code requis")
    try:
        return await asyncio.to_thread(code_plugins.install, manifest, code)
    except CodePluginError as exc:  # silent-ok: converti en HTTPException
        _fail(exc)


@router.delete("/admin/code-plugins/{plugin_id}", summary="Supprimer un plug-in code")
async def delete_code_plugin(plugin_id: str):
    _require_premium()
    try:
        await asyncio.to_thread(code_plugins.delete, plugin_id)
    except CodePluginError as exc:  # silent-ok: converti en HTTPException
        _fail(exc)
    return {"status": "deleted", "plugin": plugin_id}


@router.post("/admin/code-plugins/{plugin_id}/run", summary="Executer un plug-in code")
async def run_code_plugin(plugin_id: str, request: Request):
    _require_premium()
    body = await request.json()
    try:
        # Popen + communicate (<= 15 s) : hors boucle pour ne pas geler le serveur.
        return await asyncio.to_thread(code_plugins.run, plugin_id, (body or {}).get("input"))
    except CodePluginError as exc:  # silent-ok: converti en HTTPException
        _fail(exc)
