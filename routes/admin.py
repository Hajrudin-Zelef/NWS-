"""
Routes admin — panneau d'administration.
Extrait de server.py lors du refactoring.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response

import routes.auth as auth_mod
from core.models import MODEL_POOL
from clients import (
    activate_client,
    create_client,
    deactivate_client,
    delete_client,
    get_client,
    list_clients,
    regenerate_api_key,
)
from clients import (
    get_client_logs as _get_client_logs,
)
from clients import (
    get_client_stats as get_global_client_stats,
)
from core.logging_setup import log_event
from core.settings import _load_settings, _save_settings
from sources import SOURCES
from sources.router import (
    _SOURCE_API_KEYS,
    _disabled_source_names,
)

_SOURCE_KEY_OF_TOOL: dict[str, str] = {
    tool: var for tool, var in _SOURCE_API_KEYS.items() if var
}

from routes.rate_limit import get_client_ip
logger = logging.getLogger("websearch-agent")
_audit_logger = logging.getLogger("websearch-agent.audit")
router = APIRouter(tags=["Admin"])

# --- Paths ---
BASE_DIR = Path(__file__).parent.parent
_ADMIN_START = time.time()
ADMIN_DIR = BASE_DIR / "admin"
DOCS_USERS_DIR = BASE_DIR / "docs-users"
ENV_FILE = BASE_DIR / "data" / ".env"




def _read_env() -> dict[str, str]:
    """Lit le fichier .env et retourne un dict."""
    if not ENV_FILE.exists():
        return {}
    from core.envfile import parse_env

    return parse_env(ENV_FILE.read_text(encoding="utf-8"))


def _write_env(data: dict[str, str]):
    """Ecrit les cles dans le fichier .env runtime (data/.env) de maniere atomique.

    Le .env de deploiement est souvent monte en lecture seule (image read_only) :
    le secret 2FA et les valeurs modifiees depuis l'UI vivent donc dans data/,
    qui est persistent et accessible en ecriture.
    """
    import tempfile
    existing = _read_env()
    existing.update(data)
    lines = []
    for key, value in existing.items():
        lines.append(f"{key}={value}")
    content = "\n".join(lines) + "\n"
    # Atomic write: temp file + os.replace
    tmp_path: str | None = None
    try:
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=ENV_FILE.parent, suffix=".tmp")
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w") as tmp:
            tmp.write(content)
            tmp.flush()
            os.fsync(fd)
        os.replace(tmp_path, ENV_FILE)
        os.chmod(ENV_FILE, 0o600)
        # Applique a chaud : sans ca, un reglage ecrit dans data/.env n'a d'effet
        # qu'apres un redemarrage (sources, mot de passe, 2FA).
        os.environ.update({k: str(v) for k, v in data.items()})
    except Exception as e:
        logger.error("Failed to write .env: %s", type(e).__name__)
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


# ============================================================================
# AUTH ENDPOINTS
# ============================================================================

@router.get("/admin/api/login-info", summary="Infos de connexion", description="Indique si la 2FA est exigee par le serveur.")
async def login_info():
    return {"totp_required": bool(auth_mod.ADMIN_TOTP_SECRET)}


def _cookie_secure() -> bool:
    """Cookie admin Secure : production par defaut, surchargeable (HTTP direct)."""
    override = os.getenv("ADMIN_COOKIE_SECURE")
    if override is not None:
        return override.strip().lower() in ("1", "true", "yes", "on")
    return os.getenv("ENVIRONMENT", "development") == "production"


@router.post("/admin/api/login", summary="Connexion admin", description="Authentifie l'admin avec username/password et 2FA, cree une session.")
async def login(req: auth_mod.LoginRequest, request: Request):
    client_ip = get_client_ip(request)

    if not auth_mod._check_login_rate(client_ip):
        log_event(logger, "auth.ratelimit", level=logging.WARNING, msg="trop de tentatives", ip=client_ip)
        raise HTTPException(status_code=429, detail="Trop de tentatives. Reessayez dans 5 minutes.")

    # Constant-time comparison pour username
    username_ok = secrets.compare_digest(req.username, auth_mod.ADMIN_USER)

    # Vérification du mot de passe: hash prioritaire, fallback legacy
    password_ok = False
    if auth_mod.ADMIN_PASSWORD_HASH:
        from core.password import verify_password
        password_ok = verify_password(req.password, auth_mod.ADMIN_PASSWORD_HASH)
    elif auth_mod.ADMIN_PASSWORD:
        password_ok = secrets.compare_digest(req.password, auth_mod.ADMIN_PASSWORD)

    if not username_ok or not password_ok:
        log_event(
            logger, "auth.login.failure", level=logging.WARNING, msg="identifiants invalides",
            ip=client_ip, user=req.username, reason="credentials",
        )
        raise HTTPException(status_code=401, detail="Identifiants incorrects")

    if auth_mod.ADMIN_TOTP_SECRET:
        if not req.totp_code:
            log_event(logger, "auth.login.failure", level=logging.WARNING, msg="code 2FA absent", ip=client_ip, reason="totp_missing")
            raise HTTPException(status_code=401, detail="Code 2FA requis")
        import pyotp
        totp = pyotp.TOTP(auth_mod.ADMIN_TOTP_SECRET)
        if not totp.verify(req.totp_code, valid_window=1):
            log_event(logger, "auth.login.failure", level=logging.WARNING, msg="code 2FA invalide", ip=client_ip, reason="totp_invalid")
            raise HTTPException(status_code=401, detail="Code 2FA invalide")

    token = auth_mod._create_session()
    csrf_token = auth_mod.generate_csrf_token(token)
    response = JSONResponse({"status": "authenticated", "token": token, "csrf_token": csrf_token})
    response.set_cookie(
        "admin_session",
        token,
        httponly=True,
        secure=_cookie_secure(),
        samesite="strict",
        max_age=86400,
    )
    log_event(logger, "auth.login.success", msg="admin connecte", ip=client_ip)
    return response


@router.post("/admin/api/logout", summary="Deconnexion admin", description="Detruit la session et deconnecte l'admin.")
async def logout(request: Request):
    token = request.cookies.get("admin_session")
    if token and auth_mod._delete_session(token):
        log_event(logger, "auth.logout", msg="admin deconnecte")
    response = JSONResponse({"status": "disconnected"})
    response.delete_cookie("admin_session")
    return response


@router.get("/admin/api/auth/check", summary="Verifier authentification", description="Retourne si l'admin est authentifie ou non.")
async def check_auth(request: Request):
    """Verifie si l'admin est authentifie."""
    token = request.cookies.get("admin_session")
    if auth_mod._validate_session(token):
        return {"authenticated": True}
    return {"authenticated": False}


@router.get("/admin/api/2fa/setup")
async def setup_2fa(request: Request):
    """Etat 2FA. L'URI otpauth (qui contient le secret) n'est remise qu'une
    fois, a l'activation (POST /admin/security/2fa)."""
    token = auth_mod.require_admin_session(request)
    if not token:
        raise HTTPException(status_code=401, detail="Non authentifie")
    if not auth_mod.ADMIN_TOTP_SECRET:
        return {"enabled": False, "message": "2FA non configure"}
    return {"enabled": True}


# ============================================================================
# ADMIN UI + CONFIG ENDPOINTS
# ============================================================================

@router.get("/admin")
async def admin_ui():
    """Sert le panneau d'administration."""
    index = ADMIN_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=404, detail="Admin UI not found")
    return FileResponse(index, media_type="text/html")


@router.get("/admin/env/{key}/reveal")
async def reveal_env_key(key: str, request: Request):
    """Revele la vraie valeur d'une variable d'env (admin auth uniquement)."""
    token = auth_mod.require_admin_session(request)
    if not token:
        raise HTTPException(status_code=401, detail="Non authentifie")
    # Validate key format
    if not re.match(r'^[A-Z][A-Z0-9_]{0,80}$', key):
        raise HTTPException(status_code=400, detail="Nom de cle invalide")
    # Blacklist: ces secrets ne doivent jamais etre revels
    _NEVER_REVEAL = {"ADMIN_PASSWORD_HASH", "ADMIN_PASSWORD", "ADMIN_TOTP_SECRET", "JWT_SECRET"}
    if key in _NEVER_REVEAL:
        raise HTTPException(status_code=403, detail="Cle protegee — revelation interdite")
    from core.secrets import KNOWN_KEYS, get_secret

    if key in KNOWN_KEYS:
        return {"key": key, "value": get_secret(key)}

    # Pattern blacklist: toute autre cle contenant un mot sensible
    if any(kw in key for kw in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")):
        raise HTTPException(status_code=403, detail="Cle protegee — revelation interdite")
    env = _read_env()
    return {"key": key, "value": env.get(key, "")}


@router.get("/admin/env", summary="Variables d'environnement", description="Liste les variables d'environnement (valeurs masquees).")
async def get_env():
    from core.secrets import KNOWN_KEYS, mask

    env = _read_env()
    for key in KNOWN_KEYS:
        value = mask(key)
        if value:
            env[key] = value
    masked = {}
    for key, value in env.items():
        if key in KNOWN_KEYS:
            masked[key] = value
        elif key.endswith("_ENABLED"):
            masked[key] = value
        elif "KEY" in key or "TOKEN" in key or "SECRET" in key:
            if value and len(value) > 8:
                masked[key] = value[:4] + "..." + value[-4:]
            else:
                masked[key] = "***" if value else ""
        else:
            masked[key] = value
    return masked


@router.post("/admin/env", summary="Mettre a jour l'environnement", description="Ecrit les variables d'environnement dans le fichier .env.")
async def set_env(request: Request):
    from core.envfile import is_protected_key

    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Objet JSON attendu")
    clean = {}
    rejected: list[str] = []
    for key, value in list(data.items()):
        # Validate key format
        if not re.match(r'^[A-Z][A-Z0-9_]{0,80}$', key):
            logger.warning("Invalid env key rejected: %s", key)
            continue
        # Auth/securite/processus : endpoints dedies ou deploiement uniquement.
        if is_protected_key(key):
            logger.warning("Protected env key rejected: %s", key)
            rejected.append(key)
            data.pop(key)
            continue
        # Reject masked values ("***", "...", "abcd***")
        if isinstance(value, str) and ("***" in value or "..." in value):
            continue
        # Reject values with dangerous characters
        if isinstance(value, str) and ("\n" in value or "\r" in value or "\x00" in value):
            logger.warning("Env value with dangerous chars rejected for key: %s", key)
            continue
        if value:
            clean[key] = value
    from core.secrets import KNOWN_KEYS, set_secret

    import re as _re

    family = _re.compile(r"^(TAVILY|YOUCOM)_API_KEY(_[2-9])?$").match
    accepted = [k for k in clean if k in KNOWN_KEYS or family(k)]
    for key in accepted:
        set_secret(key, clean.pop(key))
    # Suppression explicite : valeur vide sur une cle connue = delete
    for key, value in data.items():
        if value == "" and (key in KNOWN_KEYS or family(key)):
            set_secret(key, "")
            clean[key] = ""
            accepted.append(key)
    if clean:
        _write_env(clean)
    saved = [k for k in data if k in KNOWN_KEYS or family(k) or k in clean]
    return {"status": "ok", "saved": saved, "rejected": rejected}


@router.get("/admin/sources")
async def get_sources():
    """Liste les sources avec etat, quota, pool et metadonnees Premium.

    Champs : name, description, requires_key, enabled, group, state,
    last_latency_ms, last_error, quota, remaining, pool_size, pool_base,
    counts, last_seen, canary, priority, next.
    """
    from sources import budget
    from sources.groups import group_of, peek
    from sources.registry import REGISTRY
    from core.source_health import health

    snap = health.snapshot()
    disabled = _disabled_source_names()
    rows = []
    for name, meta in SOURCES.items():
        tool = name if name.endswith("_search") else f"{name}_search"
        st = snap.get(tool, {})
        reg = REGISTRY.get(tool)
        var = _SOURCE_KEY_OF_TOOL.get(tool)
        pool = None
        if var:
            from core.secrets import get_secret_pool

            pool = get_secret_pool(var)
        rows.append(
            {
                "name": name,
                "description": meta["description"],
                "requires_key": meta["requires_key"],
                "enabled": name not in disabled,
                "group": group_of(tool),
                "state": st.get("state", "unknown"),
                "last_latency_ms": st.get("last_duration_ms"),
                "last_error": st.get("last_error"),
                "quota": budget.QUOTAS.get(tool),
                "remaining": budget.remaining(tool),
                "pool_size": len(pool) if pool is not None else None,
                "pool_base": var,
                "counts": dict(st.get("counts") or {}),
                "last_seen": st.get("last_seen"),
                "canary": bool(getattr(reg, "canary", False)),
                "priority": getattr(reg, "priority", 50),
                "next": peek(group_of(tool)) == tool,
            }
        )
    return rows


_POOL_BASES = ("TAVILY_API_KEY", "YOUCOM_API_KEY", "PARALLEL_API_KEY", "OXYLABS_API_KEY")
_TEST_LAST: dict[str, float] = {}


def _provider_of(base: str) -> str:
    return base.lower().replace("_api_key", "")


@router.get("/admin/sources/pools", summary="Pools de cles par provider")
async def get_pools():
    """Pools de cles par provider (valeurs toujours masquees).

    Champs : total, alive, keys (slot, masked, state, until, now).
    """
    import time as _time

    from core.secrets import get_secret, mask
    from sources import _keys

    out = {}
    for base in _POOL_BASES:
        keys = []
        for suffix in [""] + [f"_{i}" for i in range(2, 10)]:
            slot = f"{base}{suffix}"
            if not get_secret(slot):
                continue
            provider = _provider_of(base)
            state = _keys.state_of(provider, get_secret(slot))
            until = _keys.cooldown_until(provider, get_secret(slot))
            keys.append(
                {
                    "slot": slot,
                    "masked": mask(slot),
                    "state": state,
                    "until": until,
                    "now": _time.time(),
                }
            )
        alive = sum(1 for k in keys if k["state"] == "alive")
        out[base] = {"total": len(keys), "alive": alive, "keys": keys}
    return out


@router.post("/admin/sources/{tool}/test", summary="Tester une source (1 appel reel)")
async def test_source(tool: str, request: Request):
    import time as _time

    from sources import get_source
    from sources.groups import group_of
    from sources.registry import REGISTRY

    if tool not in REGISTRY:
        raise HTTPException(status_code=404, detail=f"Source '{tool}' inconnue")
    now = _time.time()
    if now - _TEST_LAST.get(tool, 0) < 10:
        raise HTTPException(status_code=429, detail="1 test / 10 s par source")
    _TEST_LAST[tool] = now
    body = {}
    try:
        body = await request.json()
    except Exception as exc:
        logger.debug("test source: corps illisible, defaut (%s)", exc)
        body = {}
    query = str(body.get("q", "test connectivite") or "test connectivite")[:200]
    start = now
    billed = group_of(tool) == "payant"
    try:
        func = get_source(tool[:-7] if tool.endswith("_search") else tool)
        rows = await run_in_threadpool(lambda: func(query=query, max_results=2))
        rows = rows or []
        first = rows[0] if rows else {}
        return {
            "ok": True,
            "latency_ms": round((_time.time() - start) * 1000.0, 1),
            "count": len(rows),
            "first_title": first.get("title", ""),
            "first_url": first.get("url", ""),
            "billed": billed,
        }
    except Exception as exc:
        logger.warning("test source %s: %s", tool, exc)
        return {
            "ok": False,
            "latency_ms": round((_time.time() - start) * 1000.0, 1),
            "count": 0,
            "first_title": "",
            "first_url": "",
            "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            "billed": billed,
        }


@router.post("/admin/sources/{name}")
async def toggle_source(name: str, request: Request):
    if name not in SOURCES:
        raise HTTPException(status_code=404, detail=f"Source '{name}' inconnue")
    data = await request.json()
    enabled = data.get("enabled", True)
    current = _disabled_source_names()
    if enabled:
        current.discard(name)
    else:
        current.add(name)
    ordered = sorted(current)
    # Une seule source de verite, synchronisee : env runtime (effet immediat +
    # survie au redemarrage) et settings (visible par l'API).
    _write_env({"DISABLED_SOURCES": ",".join(ordered)})
    settings = _load_settings()
    settings.setdefault("plugins", {})["disabled_sources"] = ordered
    _save_settings(settings)
    return {"name": name, "enabled": enabled, "disabled_sources": ordered}


def _last_served_model() -> dict | None:
    """Dernier modele reellement appele, lu dans le journal applicatif.

    Le journal JSONL survit aux redemarrages : c'est plus fiable qu'un etat en
    memoire pour repondre a « quel modele a servi le dernier tour ? ».
    """
    path = BASE_DIR / "data" / "logs" / "app.jsonl"
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            window = min(size, 200_000)
            handle.seek(size - window)
            lines = handle.read().decode("utf-8", "ignore").splitlines()
    except OSError as exc:
        logger.debug("journal applicatif indisponible: %s", exc)
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            logger.debug("ligne de journal invalide ignoree: %s", exc)
            continue
        if entry.get("event") == "llm.call.end" and entry.get("model"):
            return {
                "model": entry["model"],
                "kind": entry.get("kind"),
                "ts": entry.get("ts"),
            }
    return None


@router.get("/admin/models")
async def get_models():
    """Modele de chat courant, budgets reels et catalogue disponible."""
    from core import model_catalog
    from core.models import (
        _get_max_tokens_synthesis,
        _get_max_tokens_tool,
        _get_reasoning_headroom,
        _get_synthesis_timeout,
        _get_tool_timeout,
    )

    settings = _load_settings()
    chat_model = settings.get("chat", {}).get("model") or model_catalog.DEFAULT_MODEL
    try:
        catalog = [
            {
                "id": m["id"],
                "name": m.get("name") or m["id"],
                "provider": m.get("provider"),
                "tier": m.get("tier"),
                "input_price": m.get("input_price"),
                "output_price": m.get("output_price"),
                "reasoning": bool(m.get("reasoning")),
                "tools": bool(m.get("tools")),
                "free": m.get("provider") in {"groq", "nim", "cetas"},
            }
            for m in model_catalog.models(ensure_fresh=False)
            if m.get("available", True) and m.get("tools")
        ]
    except Exception as exc:  # catalogue indisponible : on garde le reste
        logger.warning("catalogue modeles indisponible: %s", exc)
        catalog = []
    return {
        "current": chat_model,
        "default": model_catalog.DEFAULT_MODEL,
        "last_served": _last_served_model(),
        "catalog": sorted(catalog, key=lambda m: (m["tier"] or "", m["id"])),
        "settings": {
            "max_tokens_tool_selection": _get_max_tokens_tool(),
            "max_tokens_synthesis": _get_max_tokens_synthesis(),
            "reasoning_headroom": _get_reasoning_headroom(),
            "tool_timeout": _get_tool_timeout(),
            "synthesis_timeout": _get_synthesis_timeout(),
        },
        "budget": _model_budget(),
    }


def _model_budget() -> dict:
    from core import llm_budget

    try:
        return llm_budget.snapshot()
    except Exception as exc:  # silent-ok: budget indisponible -> etat neutre
        logger.warning("budget LLM indisponible: %s", exc)
        return {"month": "", "spent_usd": 0.0, "cap_usd": 0.0, "remaining_usd": 0.0, "alert": False}


@router.get("/admin/models/providers", summary="Etat des providers LLM")
async def get_model_providers():
    """Providers connus : cle configuree (booleen), endpoint et modeles."""
    from core import model_catalog
    from core.models import PROVIDER_CONFIG, provider_block_remaining
    from core.secrets import get_secret

    try:
        catalog = model_catalog.models(ensure_fresh=False)
    except Exception as exc:  # silent-ok: catalogue indisponible -> compteurs a zero
        logger.warning("catalogue providers indisponible: %s", exc)
        catalog = []

    counts: dict[str, int] = {}
    for item in catalog:
        provider = str(item.get("provider") or "")
        if provider:
            counts[provider] = counts.get(provider, 0) + 1

    labels = {
        "openrouter": "OpenRouter",
        "deepseek": "DeepSeek",
        "groq": "Groq",
        "nim": "NVIDIA NIM",
        "cetas": "Cetas / FreeLLMAPI",
        "go": "OpenCode Go",
        "zen": "OpenCode Zen",
        "litellm": "LiteLLM",
        "custom": "Endpoint custom",
    }
    rows = []
    for provider, cfg in PROVIDER_CONFIG.items():
        env = cfg["api_key_env"]
        endpoint = cfg["base_url"] or os.getenv("CETAS_URL", "")
        rows.append({
            "id": provider,
            "label": labels.get(provider, provider),
            "key_env": env,
            "configured": bool(get_secret(env)),
            "endpoint": endpoint,
            "models": counts.get(provider, 0),
            "blocked_s": provider_block_remaining(provider),
        })

    opencode_key = bool(get_secret("OPENCODE_API_KEY"))
    for provider in ("go", "zen"):
        rows.append({
            "id": provider,
            "label": labels[provider],
            "key_env": "OPENCODE_API_KEY",
            "configured": opencode_key,
            "endpoint": f"https://opencode.ai/inference/{'go/' if provider == 'go' else ''}openai/v1",
            "models": counts.get(provider, 0),
            "blocked_s": provider_block_remaining(provider),
        })

    for provider, key_env, url_env in (
        ("litellm", "LITELLM_API_KEY", "LITELLM_URL"),
        ("custom", "CUSTOM_LLM_API_KEY", "CUSTOM_LLM_URL"),
    ):
        rows.append({
            "id": provider,
            "label": labels[provider],
            "key_env": key_env,
            "configured": bool(get_secret(key_env)),
            "endpoint": os.getenv(url_env, ""),
            "models": counts.get(provider, 0),
            "blocked_s": provider_block_remaining(provider),
        })

    return {"providers": rows}


@router.post("/admin/models/test", summary="Tester un modele reellement")
async def test_model_route(request: Request):
    from core import model_catalog

    data = await request.json()
    model = str((data or {}).get("model") or "").strip()
    if not model:
        raise HTTPException(status_code=400, detail="Modele requis")
    try:
        meta = model_catalog.find(model)
    except Exception as exc:
        logger.warning("catalogue indisponible pour le test: %s", exc)
        meta = None
    if not meta:
        raise HTTPException(status_code=400, detail="Modele inconnu ou indisponible")

    from core.model_probe import test_model

    return await test_model(meta)


@router.post("/admin/models")
async def update_models(request: Request):
    """Enregistre le modele de chat et les budgets (valides et bornes)."""
    from core import model_catalog

    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Payload invalide")

    settings = _load_settings()

    model = data.get("model")
    if model:
        if not isinstance(model, str):
            raise HTTPException(status_code=400, detail="Modele invalide")
        try:
            found = model_catalog.find(model)
        except Exception as exc:
            logger.debug("catalogue modeles indisponible: %s", exc)
            found = None
        if not found or not found.get("available", True) or not found.get("tools"):
            raise HTTPException(
                status_code=400,
                detail="Modele inconnu, indisponible ou sans support des outils",
            )
        settings.setdefault("chat", {})["model"] = model

    models_section = data.get("settings") or {}
    clean = _clean_section("models", models_section) if isinstance(models_section, dict) else {}
    if clean:
        settings["models"] = {**settings.get("models", {}), **clean}

    _save_settings(settings)
    return {"status": "ok", "model": settings.get("chat", {}).get("model")}


@router.get("/admin/router")
async def get_router():
    """Groupe actif, budget payant et etat de chaque groupe.

    Champs : active_group, paid_used, paid_cap, groups (members, tools,
    last_used).
    """
    from sources.groups import GROUPS, active_group, group_of, last_used, members
    from sources.registry import REGISTRY

    from sources import budget

    return {
        "active_group": active_group(),
        "paid_used": budget.paid_used(),
        "paid_cap": budget.paid_cap(),
        "groups": {
            group: {
                "members": members(group),
                "tools": sorted(t for t in REGISTRY if group_of(t) == group),
                "last_used": last_used(group),
            }
            for group in GROUPS
        },
    }


import hashlib as _lg_hl, json as _lg_json, os as _lg_os
from datetime import datetime as _lg_dt, timedelta as _lg_td, timezone as _lg_tz
from pathlib import Path as _LgPath

_LG_STREAMS = ("app", "access", "corpus", "audit")
_LG_KEYWORDS = (
    ("llm", ("modèle", "modele", "essai", "tool calls", "synthese", "http request")),
    ("routing", ("route_query", "score=", "niveau=")),
    ("cache", ("cache",)),
    ("auth", ("auth", "admin", "rate limit", "api key")),
    ("search", ("search", "outil", "source", "circuit breaker")),
)


def _lg_category(stream: str, event: str, msg: str) -> str:
    e = event or ""
    if e.startswith("auth.") or stream == "audit":
        return "auth"
    if e.startswith("llm."):
        return "llm"
    if e.startswith("cache."):
        return "cache"
    if e.startswith(("tool.", "source.", "search.", "sources.", "circuit.", "deepsearch.")):
        return "search"
    if e.startswith("corpus.") or stream == "corpus":
        return "corpus"
    if e.startswith("http.") or stream == "access":
        return "http"
    if e in ("", "-"):
        low = (msg or "").lower()
        for cat, kws in _LG_KEYWORDS:
            if any(k in low for k in kws):
                return cat
    return "system"


def _lg_tail(path, max_bytes: int = 3 * 1024 * 1024):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:  # silent-ok: journal absent
        return []
    lines = data.split("\n")
    if size > max_bytes:
        lines = lines[1:]
    return lines


@router.get("/admin/logs/v2", summary="Logs structures", description="Journaux JSONL fusionnes (app, access, corpus, audit) avec filtres et statistiques.")
def get_logs_v2(
    limit: int = Query(300, ge=1, le=1000),
    level: str = Query(""),
    category: str = Query(""),
    q: str = Query(""),
    minutes: int = Query(0, ge=0, le=43200),
    noise: bool = Query(False),
    event_prefix: str = Query(""),
    ts_from: str = Query(""),
    ts_to: str = Query(""),
):
    log_dir = _LgPath(_lg_os.getenv("LOG_DIR", str(BASE_DIR / "data" / "logs")))
    cutoff = ""
    if minutes:
        cutoff = (_lg_dt.now(_lg_tz.utc) - _lg_td(minutes=minutes)).isoformat(timespec="milliseconds")
    ql = q.strip().lower()
    level = level.strip().lower()
    category = category.strip().lower()

    stats = {"total": 0, "error": 0, "warning": 0, "info": 0, "debug": 0}
    out = []
    pts = []
    for stream in _LG_STREAMS:
        for line in _lg_tail(log_dir / f"{stream}.jsonl"):
            if not line.strip():
                continue
            if ql and ql not in line.lower():
                continue
            try:
                d = _lg_json.loads(line)
            except ValueError:  # silent-ok: ligne JSONL invalide
                continue
            if not isinstance(d, dict):
                continue
            ts = d.get("ts") or ""
            if cutoff and ts < cutoff:
                continue
            route = d.get("route") or d.get("path") or ""
            if not noise and stream == "access" and d.get("method") == "GET" and (d.get("status") or 200) < 400 and (route.startswith("/admin") or route in ("/threads", "/health")):
                continue
            lvl = str(d.get("level", "INFO")).lower()
            if lvl == "critical":
                lvl = "error"
            event = d.get("event") or "-"
            if event == "llm.call.end" and d.get("cost_usd") is None:
                from core import model_catalog as _mc
                _c = _mc.estimate_cost(d.get("model"), d.get("prompt_tokens"), d.get("completion_tokens"))
                if _c:
                    d["cost_usd"] = _c
            if event_prefix and not event.startswith(event_prefix):
                continue
            msg = d.get("msg") or ""
            cat = _lg_category(stream, event, msg)
            if category and cat != category:
                continue
            pts.append((ts, lvl))
            if ts_from and ts < ts_from:
                continue
            if ts_to and ts >= ts_to:
                continue
            stats["total"] += 1
            if lvl in stats:
                stats[lvl] += 1
            if level and lvl != level:
                continue
            dur = d.get("duration_ms")
            if dur is None and d.get("seconds") is not None:
                try:
                    dur = round(float(d["seconds"]) * 1000, 1)
                except (TypeError, ValueError):  # silent-ok: duree illisible
                    dur = None
            out.append({
                "id": _lg_hl.sha1(line.encode("utf-8", "replace"), usedforsecurity=False).hexdigest()[:12],
                "ts": ts,
                "level": lvl,
                "stream": stream,
                "category": cat,
                "event": event,
                "msg": msg,
                "request_id": d.get("request_id"),
                "duration_ms": dur,
                "status": d.get("status"),
                "method": d.get("method"),
                "route": route or None,
                "client": d.get("client") or d.get("ip"),
                "model": d.get("model"),
                "data": d,
            })
    out.sort(key=lambda x: x["ts"], reverse=True)
    buckets, bsec = [], 0
    try:
        ep = [(_lg_dt.fromisoformat(t).timestamp(), l) for t, l in pts if t]
    except ValueError:  # silent-ok: horodatage non ISO ignore pour le graphe
        ep = []
    if ep:
        lo = min(e for e, _ in ep)
        hi = max(e for e, _ in ep)
        bsec = max(1, int(-(-max(hi - lo, 60) // 48)))
        arr = [[0, 0, 0] for _ in range(int((hi - lo) // bsec) + 1)]
        for e, l in ep:
            arr[int((e - lo) // bsec)][0 if l == "error" else 1 if l == "warning" else 2] += 1
        buckets = [
            {"t": _lg_dt.fromtimestamp(lo + k * bsec, _lg_tz.utc).isoformat(timespec="milliseconds"),
             "e": a[0], "w": a[1], "i": a[2]}
            for k, a in enumerate(arr)
        ]
    return {"logs": out[:limit], "stats": stats, "matched": len(out), "buckets": buckets, "bucket_s": bsec}


@router.get("/admin/logs", summary="Logs du serveur", description="Retourne les dernieres lignes de log avec statistiques (error, warning, info).")
async def get_logs(lines: int = Query(200, ge=1, le=1000)):
    log_file = BASE_DIR / "data" / "websearch-agent.log"
    if not log_file.exists():
        return {"logs": [], "stats": {"total": 0, "error": 0, "warning": 0, "info": 0}}

    try:
        raw_lines = []
        try:
            with open(log_file, 'rb') as f:
                f.seek(0, 2)
                file_size = f.tell()
                block_size = min(file_size, lines * 200)
                f.seek(max(0, file_size - block_size))
                tail = f.read().decode('utf-8', errors='replace')
                raw_lines = tail.split('\n')[-lines:]
        except Exception:
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "routes/admin.py:340"}})
            content = log_file.read_text()
            raw_lines = content.strip().split('\n')[-lines:]

        parsed_logs = []
        stats = {"total": 0, "error": 0, "warning": 0, "info": 0}

        log_pattern = re.compile(r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:,\d+)?)\s+\[(\w+)\]\s+(.*)')

        category_keywords = {
            "routing": ["Route", "route_query", "score=", "niveau="],
            "search": ["Search", "search", "Outil", "source", "circuit breaker"],
            "llm": ["Modèle", "modele", "Essai", "Tool calls", "Synthese", "HTTP Request"],
            "cache": ["cache", "Cache"],
            "auth": ["auth", "Admin", "Rate limit", "API key"],
            "thread": ["Thread", "thread"],
            "system": ["startup", "shutdown", "Uvicorn", "Started", "Finished"],
        }

        def _categorize(msg: str) -> str:
            for cat, keywords in category_keywords.items():
                if any(kw.lower() in msg.lower() for kw in keywords):
                    return cat
            return "system"

        def _extract_details(msg: str) -> dict:
            details = {}
            # Extract request ID [xxxxxxxx]
            rid = re.search(r'\[([0-9a-f]{8})\]', msg)
            if rid:
                details["req_id"] = rid.group(1)
            # Extract tool name
            tool = re.search(r'Outil (\w+)', msg)
            if tool:
                details["tool"] = tool.group(1)
            # Extract model name
            model = re.search(r'(?:Modèle|Modele|Essai\S*):\s*(\S+)', msg)
            if model:
                details["model"] = model.group(1)
            # Extract duration
            dur = re.search(r'(\d+\.?\d*)s', msg)
            if dur:
                details["duration"] = f"{dur.group(1)}s"
            # Extract score
            score = re.search(r'score=(\d+)', msg)
            if score:
                details["score"] = score.group(1)
            return details

        for line in raw_lines:
            if not line.strip():
                continue
            match = log_pattern.match(line)
            if match:
                timestamp_str, level, message = match.groups()
                level = level.lower()
                stats["total"] += 1
                if level in stats:
                    stats[level] += 1
                parsed_logs.append({
                    "timestamp": timestamp_str,
                    "level": level,
                    "message": message,
                    "category": _categorize(message),
                    "details": _extract_details(message),
                })

        return {"logs": parsed_logs[-lines:], "stats": stats}
    except Exception as e:
        logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "routes/admin.py:408"}})
        return {"logs": [], "stats": {"total": 0, "error": 0, "warning": 0, "info": 0}, "error": str(e)}


# ============================================================================
# CLIENTS CRUD
# ============================================================================

@router.get("/admin/clients", summary="Lister les clients API", description="Retourne la liste des clients API avec statistiques.")
async def get_clients():
    from core import search_enrich

    clients, stats = await run_in_threadpool(lambda: (list_clients(), get_global_client_stats()))
    for client in clients:
        client["search_enrich"] = search_enrich.mode_for(client)
    return {"clients": clients, "stats": stats}


@router.post(
    "/admin/clients/{client_id}/enrich",
    summary="Regler l'enrichissement corpus du /search d'un client",
    description="off (defaut) | corpus (2-3 fiches quand la couverture est bonne) | "
    "deep (consolidation corpus+web sur les requetes complexes).",
)
async def set_client_enrich(client_id: str, request: Request):
    from core import search_enrich

    data = await request.json()
    mode = str(data.get("mode", "")).strip().lower()
    client = await run_in_threadpool(get_client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client introuvable.")
    try:
        applied = search_enrich.set_mode(client_id, mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    from core import api_calls

    await run_in_threadpool(
        api_calls.log_client_event,
        client_id,
        "client.enrich",
        json.dumps({"mode": applied}),
    )
    return {"client_id": client_id, "client": client.get("name", ""), "mode": applied}


@router.post("/admin/clients", summary="Creer un client API", description="Cree un nouveau client API avec une cle generee automatiquement.")
async def create_new_client(request: Request):
    data = await request.json()
    name = data.get("name", "Unnamed")
    plan = data.get("plan", "basic")
    client = await run_in_threadpool(lambda: create_client(name, plan=plan))
    from core import api_calls

    await run_in_threadpool(
        api_calls.log_client_event,
        client["id"],
        "client.created",
        json.dumps({"name": name, "plan": plan}),
    )
    return client


@router.get("/admin/clients/{client_id}")
async def get_client_detail(client_id: str):
    client = await run_in_threadpool(get_client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    return client


@router.post("/admin/clients/{client_id}/plan")
async def set_client_plan(client_id: str, request: Request):
    from clients import update_client_plan

    data = await request.json()
    plan = str(data.get("plan", "")).strip().lower()
    client = await run_in_threadpool(update_client_plan, client_id, plan)
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    from core import api_calls

    await run_in_threadpool(
        api_calls.log_client_event,
        client_id,
        "client.plan",
        json.dumps({"plan": client["plan"]}),
    )
    return client


@router.post("/admin/clients/{client_id}/deactivate")
async def deactivate(client_id: str):
    await run_in_threadpool(deactivate_client, client_id)
    from core import api_calls

    await run_in_threadpool(api_calls.log_client_event, client_id, "client.deactivated", "")
    return {"status": "deactivated"}


@router.post("/admin/clients/{client_id}/activate")
async def activate(client_id: str):
    await run_in_threadpool(activate_client, client_id)
    from core import api_calls

    await run_in_threadpool(api_calls.log_client_event, client_id, "client.activated", "")
    return {"status": "activated"}


@router.delete("/admin/clients/{client_id}")
async def remove_client(client_id: str):
    await run_in_threadpool(delete_client, client_id)
    from core import api_calls

    await run_in_threadpool(api_calls.log_client_event, client_id, "client.deleted", "")
    return {"status": "deleted"}


@router.post("/admin/clients/{client_id}/regenerate")
async def regenerate(client_id: str):
    from clients import get_client
    result = await run_in_threadpool(regenerate_api_key, client_id)
    if not result:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    client = await run_in_threadpool(get_client, client_id)
    from core import api_calls

    await run_in_threadpool(api_calls.log_client_event, client_id, "client.key_rotated", "")
    return {
        "api_key": result["api_key"],
        "client_secret": result["client_secret"],
        "name": result["name"],
        "scopes": client["scopes"] if client else [],
    }


@router.get("/admin/clients/{client_id}/logs")
async def get_client_logs(client_id: str, limit: int = Query(100, ge=1, le=1000)):
    return await run_in_threadpool(_get_client_logs, client_id, limit=limit)


@router.get("/admin/metrics/history", summary="Historique des metriques", description="Retourne les snapshots de metriques persistes (retention 7 jours).")
async def get_metrics_history(since_seconds: int = Query(3600, ge=60, le=604800)):
    from core.monitoring import get_history
    history = await run_in_threadpool(get_history, since_seconds)
    return {"history": history}


@router.get("/admin/clients/{client_id}/stats")
async def get_single_client_stats(client_id: str):
    from clients import get_client_stats as _get_stats
    return await run_in_threadpool(_get_stats, client_id)


@router.put("/admin/clients/{client_id}/scopes")
async def update_scopes(client_id: str, request: Request):
    """Met à jour les scopes d'un client."""
    from clients import AVAILABLE_SCOPES, update_client_scopes
    body = await request.json()
    scopes = body.get("scopes", [])
    # Validate
    invalid = set(scopes) - set(AVAILABLE_SCOPES.keys())
    if invalid:
        raise HTTPException(status_code=400, detail=f"Scopes invalides: {', '.join(invalid)}")
    try:
        client = update_client_scopes(client_id, scopes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    from core import api_calls

    await run_in_threadpool(
        api_calls.log_client_event,
        client_id,
        "client.scopes",
        json.dumps({"scopes": client["scopes"]}),
    )
    return {"scopes": client["scopes"]}


@router.get("/admin/scopes")
async def list_scopes():
    """Retourne la liste des scopes disponibles."""
    from clients import AVAILABLE_SCOPES
    return {"scopes": AVAILABLE_SCOPES}


@router.put("/admin/clients/{client_id}/rate-limit")
async def update_rate_limit(client_id: str, request: Request):
    """Met à jour le rate limit d'un client (requests par minute)."""
    from clients import update_client_rate_limit
    body = await request.json()
    rate_limit = body.get("rate_limit")
    if not isinstance(rate_limit, int) or rate_limit < 0:
        raise HTTPException(status_code=400, detail="rate_limit doit etre 0 (illimite) ou un entier positif.")
    try:
        client = update_client_rate_limit(client_id, rate_limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    from core import api_calls

    await run_in_threadpool(
        api_calls.log_client_event,
        client_id,
        "client.rate_limit",
        json.dumps({"rate_limit": client["rate_limit"]}),
    )
    return {"rate_limit": client["rate_limit"]}


@router.get("/admin/clients/{client_id}/analytics")
async def get_client_analytics(client_id: str, range: str = Query("24h")):
    """Analytique par app : tokens, cout, latence, erreurs, modeles, sources."""
    from core import api_calls

    seconds = {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}.get(range, 86400)
    data = await run_in_threadpool(api_calls.client_analytics, client_id, time.time() - seconds)
    return {"client_id": client_id, "range": range, **data}


@router.put("/admin/clients/{client_id}/restrictions")
async def update_client_restrictions_route(client_id: str, request: Request):
    """Restreint les modeles et sources autorises pour une app."""
    from clients import update_client_restrictions
    from core import api_calls

    body = await request.json()
    try:
        client = await run_in_threadpool(
            update_client_restrictions,
            client_id,
            body.get("allowed_models"),
            body.get("allowed_sources"),
            body.get("allowed_plugins"),
            body.get("allowed_tools"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    detail = json.dumps({
        "allowed_models": client["allowed_models"],
        "allowed_sources": client["allowed_sources"],
        "allowed_plugins": client["allowed_plugins"],
        "allowed_tools": client["allowed_tools"],
    })
    await run_in_threadpool(api_calls.log_client_event, client_id, "client.restrictions", detail)
    return {
        "allowed_models": client["allowed_models"],
        "allowed_sources": client["allowed_sources"],
        "allowed_plugins": client["allowed_plugins"],
        "allowed_tools": client["allowed_tools"],
    }


@router.put("/admin/clients/{client_id}/quota")
async def update_client_quota_route(client_id: str, request: Request):
    """Quotas personnalises : concurrence et plafond quotidien."""
    from clients import update_client_quota
    from core import api_calls

    body = await request.json()
    concurrency = body.get("concurrency")
    if concurrency in ("", None):
        concurrency = None
    else:
        try:
            concurrency = int(concurrency)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="concurrency invalide") from exc
    try:
        daily_cap = int(body.get("daily_request_cap", 0))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="daily_request_cap invalide") from exc
    try:
        client = await run_in_threadpool(update_client_quota, client_id, concurrency, daily_cap)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    detail = json.dumps({
        "concurrency": client["concurrency"],
        "daily_request_cap": client["daily_request_cap"],
    })
    await run_in_threadpool(api_calls.log_client_event, client_id, "client.quota", detail)
    return {
        "concurrency": client["concurrency"],
        "daily_request_cap": client["daily_request_cap"],
    }


def _client_gdpr_bundle(client_id: str) -> dict | None:
    from sqlalchemy import select

    from clients import get_client, get_client_logs
    from core import api_calls
    from infra.db import session_scope
    from infra.models import Message, Thread

    client = get_client(client_id)
    if not client:
        return None
    threads = []
    with session_scope() as session:
        rows = session.execute(
            select(Thread).where(Thread.client_id == client_id).order_by(Thread.created_at)
        ).scalars()
        for thread in rows:
            messages = session.execute(
                select(Message).where(Message.thread_id == thread.id).order_by(Message.created_at)
            ).scalars()
            threads.append({
                "id": thread.id,
                "title": thread.title,
                "created_at": thread.created_at,
                "updated_at": thread.updated_at,
                "summary": thread.summary,
                "messages": [
                    {
                        "role": message.role,
                        "content": message.content,
                        "created_at": message.created_at,
                        "metadata": message.meta,
                    }
                    for message in messages
                ],
            })
    safe_keys = (
        "id", "name", "description", "created_at", "last_used_at", "active",
        "plan", "scopes", "rate_limit", "concurrency", "daily_request_cap",
        "allowed_models", "allowed_sources", "allowed_plugins", "allowed_tools",
    )
    return {
        "exported_at": time.time(),
        "client": {key: client.get(key) for key in safe_keys},
        "threads": threads,
        "logs": get_client_logs(client_id, 10_000),
        "api_calls": api_calls.export_client_calls(client_id, 20_000),
        "audit": api_calls.client_audit(client_id, 500),
    }


@router.get("/admin/clients/{client_id}/gdpr-export", summary="Export RGPD complet d'une app")
async def client_gdpr_export(client_id: str):
    bundle = await run_in_threadpool(_client_gdpr_bundle, client_id)
    if bundle is None:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    return JSONResponse(
        bundle,
        headers={"Content-Disposition": f'attachment; filename="client-{client_id}-rgpd.json"'},
    )


@router.post("/admin/clients/{client_id}/gdpr-delete", summary="Supprimer les donnees d'une app")
async def client_gdpr_delete(client_id: str, request: Request):
    try:
        body = await request.json()
    except Exception:  # silent-ok: corps absent -> refus
        body = {}
    if str((body or {}).get("confirm", "")).strip() != "SUPPRIMER":
        raise HTTPException(status_code=400, detail="Confirmation requise : SUPPRIMER")
    from sqlalchemy import delete, select

    from clients import delete_client as _delete_client, get_client
    from core import api_calls
    from infra.db import session_scope
    from infra.models import ClientLog, Message, Thread

    if not await run_in_threadpool(get_client, client_id):
        raise HTTPException(status_code=404, detail="Client non trouve.")

    backup = await _danger_backup("client-gdpr-delete")
    with session_scope() as session:
        thread_ids = select(Thread.id).where(Thread.client_id == client_id)
        messages = session.execute(
            delete(Message).where(Message.thread_id.in_(thread_ids))
        ).rowcount
        threads = session.execute(delete(Thread).where(Thread.client_id == client_id)).rowcount
        logs = session.execute(delete(ClientLog).where(ClientLog.client_id == client_id)).rowcount
    calls = await run_in_threadpool(api_calls.delete_client_calls, client_id)
    deleted_client = False
    if bool((body or {}).get("delete_client", False)):
        deleted_client = bool(await run_in_threadpool(_delete_client, client_id))
    _danger_audit("client-gdpr-delete", {
        "client_id": client_id,
        "threads": threads,
        "messages": messages,
        "logs": logs,
        "api_calls": calls,
        "client_deleted": deleted_client,
    })
    return {
        "status": "ok",
        "threads": threads,
        "messages": messages,
        "logs": logs,
        "api_calls": calls,
        "client_deleted": deleted_client,
        "backup": backup.get("name"),
    }


@router.get("/admin/clients/{client_id}/export")
async def export_client_logs(client_id: str, format: str = Query("json")):
    """Exporte les logs d'une app en JSON ou CSV."""
    from clients import get_client, get_client_logs

    client = await run_in_threadpool(get_client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client non trouve.")
    logs = await run_in_threadpool(get_client_logs, client_id, 1000)
    if format.lower() == "csv":
        import csv
        import io

        fields = [
            "timestamp", "endpoint", "method", "status_code", "response_time_ms",
            "cached", "models_used", "tools_used", "query",
        ]
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(logs)
        return Response(
            content=buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="client-{client_id}.csv"'},
        )
    return JSONResponse({"client": client["name"], "logs": logs})


@router.get("/admin/clients/{client_id}/audit")
async def get_client_audit(client_id: str, limit: int = Query(100, ge=1, le=500)):
    """Historique des actions sur une app."""
    from core import api_calls

    return {"events": await run_in_threadpool(api_calls.client_audit, client_id, limit)}


# ============================================================================
# SERVICE CONTROL
# ============================================================================

# Rate limit pour les commandes systemctl dangereuses
SERVICE_RATE_MAX = 3  # max 3 appels
SERVICE_RATE_WINDOW = 300  # par fenêtre de 5 minutes
_service_rate_timestamps: list[float] = []


def _check_service_rate() -> bool:
    """Vérifie le rate limit pour les commandes systemctl."""
    now = time.time()
    # Nettoyer les timestamps expirés
    while _service_rate_timestamps and _service_rate_timestamps[0] < now - SERVICE_RATE_WINDOW:
        _service_rate_timestamps.pop(0)
    if len(_service_rate_timestamps) >= SERVICE_RATE_MAX:
        return False
    _service_rate_timestamps.append(now)
    return True


def _log_service_audit(action: str, request: Request):
    """Écrit un log d'audit pour les commandes systemctl (fichier séparé)."""
    token = request.cookies.get("admin_session", "")
    token_prefix = token[:8] if token else "unknown"
    client_ip = get_client_ip(request)
    _audit_logger.warning(
        "AUDIT: service %s — session=%s ip=%s timestamp=%.0f",
        action, token_prefix, client_ip, time.time(),
        extra={
            "event": "admin.action",
            "fields": {"action": action, "target": "service", "session": token_prefix, "ip": client_ip},
        },
    )


@router.get("/admin/service/status")
async def service_status():
    """Etat du service systemd."""
    import shutil
    if not shutil.which("systemctl"):
        # Conteneur sans systemd : si on repond, le service tourne.
        return {"running": True}
    try:
        proc = await asyncio.create_subprocess_exec(
            "systemctl", "is-active", "websearch-agent",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        running = stdout.decode().strip() == "active"
    except Exception:
        logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "routes/admin.py:576"}})
        running = False
    return {"running": running}


@router.post("/admin/service/restart")
async def service_restart(request: Request):
    """Redemarre le service via systemctl (en background)."""
    if not _check_service_rate():
        raise HTTPException(status_code=429, detail="Trop de redémarrages. Réessayez dans 5 minutes.")
    _log_service_audit("restart", request)
    async def _restart():
        proc = await asyncio.create_subprocess_exec(
            "sudo", "systemctl", "restart", "websearch-agent",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=15)
    asyncio.create_task(_restart())
    return {"status": "restarting"}


@router.post("/admin/service/stop")
async def service_stop(request: Request):
    """Arrete le service via systemctl (en background)."""
    if not _check_service_rate():
        raise HTTPException(status_code=429, detail="Trop d'arrêts. Réessayez dans 5 minutes.")
    _log_service_audit("stop", request)
    async def _stop():
        proc = await asyncio.create_subprocess_exec(
            "sudo", "systemctl", "stop", "websearch-agent",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=15)
    asyncio.create_task(_stop())
    return {"status": "stopped"}


@router.post("/admin/cache/clear")
async def clear_cache():
    """Vide les caches agent et /search."""
    from core.cache import _cache, _cache_lock
    with _cache_lock:
        agent_entries = len(_cache)
        _cache.clear()
    search_entries = 0
    try:
        from routes.api import search_cache
        search_entries = search_cache.clear()
    except Exception:
        logger.debug("cache /search indisponible", exc_info=True)
    return {
        "status": "cleared",
        "agent_entries": agent_entries,
        "search_entries": search_entries,
    }


# ============================================================================
# SETTINGS
# ============================================================================

# Seules ces cles sont modifiables par l'API : le reste (api_keys, secrets) ne
# transite jamais par /admin/settings.
_SETTINGS_SCHEMA: dict[str, dict[str, type]] = {
    "general": {
        "fullname": str,
        "displayname": str,
        "language": str,
        "timezone": str,
    },
    "appearance": {
        "theme": str,
        "font_size": object,
        "animations": bool,
        "wide_messages": bool,
    },
    "ai": {"name": str, "response_style": str, "search_speed": str},
    "agent": {"system_prompt": str, "refusal_markers": str},
    "security": {"two_factor_enabled": bool},
    "plugins": {"disabled_sources": list, "enabled_modules": list},
    "developer": {
        "webhooks_enabled": bool,
        "webhook_url": str,
        "log_level": str,
    },
    "models": {
        "max_tokens_tool_selection": int,
        "max_tokens_synthesis": int,
        "reasoning_headroom": int,
        "tool_timeout": float,
        "synthesis_timeout": float,
    },
    "chat": {"model": str},
    "sources": {
        "paid_daily_cap": int,
    },
    "privacy": {
        "anonymize_ip": bool,
        "retention_days": int,
        "auto_purge": bool,
    },
    "alerts": {
        "error_rate_pct": float,
        "p95_s": float,
        "window_min": int,
        "min_requests": int,
        "budget_pct": float,
        "ip_max_5min": int,
        "cooldown_min": int,
        "interval_s": int,
    },
}
_SETTINGS_SCHEMA["source_groups"] = {}   # section dynamique, validee a part
_SENSITIVE_SECTIONS = {"api_keys"}
_LANGUAGES = {"fr", "en", "es"}
_THEMES = {"dark", "light"}
_FONT_SIZES = {"small", "medium", "large", 14, 16, 18, "14px", "16px", "18px"}
_STYLES = {"balanced", "concise", "detailed"}
_SPEEDS = {"fast", "normal", "deep"}
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}
_BOUNDS = {
    ("models", "max_tokens_tool_selection"): (100, 8000),
    ("models", "max_tokens_synthesis"): (100, 8000),
    ("models", "reasoning_headroom"): (0, 4000),
    ("models", "tool_timeout"): (1.0, 120.0),
    ("models", "synthesis_timeout"): (1.0, 120.0),
    ("alerts", "error_rate_pct"): (1.0, 100.0),
    ("alerts", "p95_s"): (1.0, 300.0),
    ("alerts", "window_min"): (1, 1440),
    ("alerts", "min_requests"): (1, 100000),
    ("alerts", "budget_pct"): (10.0, 100.0),
    ("alerts", "ip_max_5min"): (10, 100000),
    ("alerts", "cooldown_min"): (1, 1440),
    ("alerts", "interval_s"): (15, 3600),
    ("privacy", "retention_days"): (1, 365),
    ("sources", "paid_daily_cap"): (0, 100000),
}
_MAX_STRING = {"system_prompt": 8000, "refusal_markers": 2000, "webhook_url": 500}


def _valid_type(value, expected: type) -> bool:
    if expected is bool:
        return isinstance(value, bool)
    if expected is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if expected is float:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected is object:  # champ libre (font_size accepte str ou int)
        return isinstance(value, (str, int)) and not isinstance(value, bool)
    return isinstance(value, expected)


def _clean_section(section: str, payload: dict) -> dict | None:
    """Valide et borne une section. Retourne None si la section est inconnue."""
    if section == "source_groups":
        from sources.groups import GROUPS
        from sources.registry import REGISTRY

        clean = {}
        for tool, group in payload.items():
            if tool in REGISTRY and group in GROUPS:
                clean[tool] = group
        return clean
    allowed = _SETTINGS_SCHEMA.get(section)
    if allowed is None:
        return None
    clean: dict = {}
    for key, value in payload.items():
        expected = allowed.get(key)
        if expected is None:
            continue
        if not _valid_type(value, expected):
            raise HTTPException(
                status_code=400, detail=f"Type invalide pour {section}.{key}"
            )
        if isinstance(value, str):
            value = value.strip()
            limit = _MAX_STRING.get(key)
            if limit and len(value) > limit:
                raise HTTPException(
                    status_code=400, detail=f"{section}.{key} trop long (max {limit})"
                )
        if (section, key) in _BOUNDS:
            low, high = _BOUNDS[(section, key)]
            value = max(low, min(high, value))
        if section == "general" and key == "language" and value not in _LANGUAGES:
            raise HTTPException(status_code=400, detail="Langue non supportee")
        if section == "appearance" and key == "theme" and value not in _THEMES:
            raise HTTPException(status_code=400, detail="Theme non supporte")
        if (
            section == "appearance"
            and key == "font_size"
            and value not in _FONT_SIZES
        ):
            raise HTTPException(status_code=400, detail="Taille de police invalide")
        if section == "ai" and key == "response_style" and value not in _STYLES:
            raise HTTPException(status_code=400, detail="Style de reponse invalide")
        if section == "ai" and key == "search_speed" and value not in _SPEEDS:
            raise HTTPException(status_code=400, detail="Vitesse invalide")
        if (
            section == "developer"
            and key == "log_level"
            and str(value).upper() not in _LOG_LEVELS
        ):
            raise HTTPException(status_code=400, detail="Niveau de log invalide")
        clean[key] = value
    return clean


@router.get(
    "/admin/settings",
    summary="Lire les settings",
    description="Retourne les settings du panel admin, sans les secrets.",
)
async def get_settings():
    settings = _load_settings()
    return {k: v for k, v in settings.items() if k not in _SENSITIVE_SECTIONS}


@router.post(
    "/admin/settings",
    summary="Mettre a jour les settings",
    description="Fusionne section par section les settings autorisees dans data/settings.json.",
)
async def update_settings(request: Request):
    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Payload invalide")
    existing = _load_settings()
    updated = {k: dict(v) if isinstance(v, dict) else v for k, v in existing.items()}
    changed: list[str] = []
    for section, payload in data.items():
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail=f"Section {section} invalide")
        clean = _clean_section(section, payload)
        if clean is None:
            continue
        merged = {**updated.get(section, {}), **clean}
        if merged != updated.get(section):
            updated[section] = merged
            changed.append(section)
    if "source_groups" in changed:
        from sources import groups

        groups.reset()
    # SSRF : une URL de webhook est verifiee avant toute ecriture.
    webhook = updated.get("developer", {}).get("webhook_url") or ""
    if "developer" in changed and webhook:
        from core.ssrf import validate_url_for_fetch

        validation = await run_in_threadpool(validate_url_for_fetch, webhook)
        if not validation["safe"]:
            raise HTTPException(
                status_code=400,
                detail=f"URL webhook non autorisee: {validation.get('reason', 'URL non sure')}",
            )
    _save_settings(updated)
    if "developer" in changed and "log_level" in data.get("developer", {}):
        level = getattr(logging, str(data["developer"]["log_level"]).upper(), logging.INFO)
        logging.getLogger().setLevel(level)
    return {"status": "ok", "sections": changed}


# ============================================================================
# ACCOUNT
# ============================================================================

@router.get("/admin/account")
async def get_account():
    settings = _load_settings()
    account = settings.get("account", {})
    return {
        "email": account.get("email", "admin@websearch.local"),
    }


@router.post("/admin/account/email")
async def update_account_email(request: Request):
    data = await request.json()
    email = data.get("email", "")
    settings = _load_settings()
    settings.setdefault("account", {})["email"] = email
    _save_settings(settings)
    return {"status": "ok"}


@router.post("/admin/account/password")
async def update_account_password(request: Request):
    data = await request.json()
    current = data.get("current", "")
    new_password = data.get("new", "")
    if not current or not new_password:
        raise HTTPException(status_code=400, detail="Champs manquants")

    # Vérification du mot de passe actuel: hash prioritaire, fallback legacy
    current_ok = False
    if auth_mod.ADMIN_PASSWORD_HASH:
        from core.password import verify_password
        current_ok = verify_password(current, auth_mod.ADMIN_PASSWORD_HASH)
    elif auth_mod.ADMIN_PASSWORD:
        current_ok = secrets.compare_digest(current, auth_mod.ADMIN_PASSWORD)

    if not current_ok:
        raise HTTPException(status_code=400, detail="Mot de passe actuel incorrect")
    if len(new_password) < 6:
        raise HTTPException(status_code=400, detail="Le mot de passe doit faire au moins 6 caractères")
    # Update .env file — hasher le nouveau mot de passe
    from core.password import hash_password
    new_hash = hash_password(new_password)
    # Écriture atomique via _write_env (temp file + os.replace + chmod 600)
    _write_env({"ADMIN_PASSWORD_HASH": new_hash})
    # Update in-memory value
    auth_mod.ADMIN_PASSWORD_HASH = new_hash
    auth_mod.ADMIN_PASSWORD = None  # Plus de password en clair
    # Invalidate all other sessions
    current_token = request.cookies.get("admin_session")
    invalidated = auth_mod._invalidate_all_sessions(keep_token=current_token)
    logger.info("Admin password changed, %d sessions invalidated", invalidated)
    return {"status": "ok", "message": "Mot de passe mis à jour. Sessions invalidées: %d" % invalidated}


@router.get("/admin/account/sessions")
async def get_sessions(request: Request):
    current_token = request.cookies.get("admin_session", "")
    sessions = []
    now = time.time()
    for token, expiry in auth_mod._session_items():
        remaining = expiry - now
        if remaining <= 0:
            continue
        sessions.append({
            "token_prefix": token[:8],
            "is_current": token == current_token,
            "expires_in_hours": round(remaining / 3600, 1),
        })
    return {"sessions": sessions, "current": current_token[:8]}


@router.delete("/admin/account/sessions/{token_prefix}")
async def disconnect_session(token_prefix: str):
    # Require minimum 8 chars prefix for safety
    if len(token_prefix) < 8:
        raise HTTPException(status_code=400, detail="Token prefix trop court (min 8 caractères)")
    to_remove = [t for t, _ in auth_mod._session_items() if t.startswith(token_prefix)]
    for t in to_remove:
        auth_mod._delete_session(t)
    return {"status": "ok"}


# ============================================================================
# SECURITY
# ============================================================================

@router.get("/admin/security")
async def get_security():
    # Source de verite : le secret TOTP effectivement charge par le serveur.
    # `settings.security.two_factor_enabled` n'est qu'un miroir et peut diverger
    # (reset, edition manuelle de l'env).
    return {
        "two_factor_enabled": bool(auth_mod.ADMIN_TOTP_SECRET),
        "active_sessions": auth_mod._session_count(),
    }


@router.post("/admin/security/2fa")
async def toggle_2fa(request: Request):
    data = await request.json()
    enabled = data.get("enabled", False)
    settings = _load_settings()
    settings.setdefault("security", {})["two_factor_enabled"] = enabled
    _save_settings(settings)
    if enabled:
        import pyotp

        # Ne pas regenerer un secret deja actif : cela invaliderait l'application
        # d'authentification de l'utilisateur a chaque clic.
        secret = auth_mod.ADMIN_TOTP_SECRET
        if not secret:
            secret = pyotp.random_base32()
            # Persister AVANT de muter l'etat memoire : si l'ecriture echoue, le
            # serveur ne doit pas afficher un secret qui disparaitra au redemarrage.
            _write_env({"ADMIN_TOTP_SECRET": secret})
            auth_mod.ADMIN_TOTP_SECRET = secret
        totp = pyotp.TOTP(secret)
        return {
            "status": "ok",
            "secret": secret,
            "otpauth": totp.provisioning_uri(
                name=auth_mod.ADMIN_USER, issuer_name="WebSearch Agent"
            ),
        }
    else:
        _write_env({"ADMIN_TOTP_SECRET": ""})
        auth_mod.ADMIN_TOTP_SECRET = ""
        return {"status": "ok"}


# ============================================================================
# MODULES (ex-PLUGINS) + CATALOGUE DE PLUG-INS
# ============================================================================

MODULE_NAMES = [
    "productivity", "design", "marketing", "engineering", "data",
    "finance", "product_management", "pdf_viewer", "sales", "operations",
    "legal", "enterprise_search", "small_business", "human_resources",
    "customer_support", "bio_research",
]


def _module_list() -> list[dict]:
    settings = _load_settings()
    enabled = settings.get("plugins", {}).get("enabled_modules", [])
    return [{"name": m, "enabled": m in enabled} for m in MODULE_NAMES]


@router.get("/admin/modules", summary="Lister les modules metier",
            description="Retourne les modules metier et leur etat.")
@router.get("/admin/plugins", summary="Alias historique des modules",
            description="Alias de /admin/modules.")
async def get_modules():
    return {"modules": _module_list()}


@router.post("/admin/modules/{name}/toggle", summary="Activer/Desactiver un module",
             description="Bascule l'etat enabled/disabled d'un module metier.")
@router.post("/admin/plugins/{name}/toggle", summary="Alias historique des modules")
async def toggle_module(name: str, request: Request):
    if name not in MODULE_NAMES:
        raise HTTPException(status_code=404, detail=f"Module '{name}' inconnu")
    data = await request.json()
    enabled = bool(data.get("enabled", True))
    settings = _load_settings()
    plugins = settings.setdefault("plugins", {})
    enabled_modules = plugins.setdefault("enabled_modules", [])
    if enabled and name not in enabled_modules:
        enabled_modules.append(name)
    elif not enabled and name in enabled_modules:
        enabled_modules.remove(name)
    _save_settings(settings)
    return {"status": "ok", "enabled": enabled}


# ── Catalogue de plug-ins ────────────────────────────────────────────────

def _plugins_premium() -> bool:
    from routes.premium_license import premium_enabled

    return premium_enabled("plugins") or premium_enabled("deepsearch")


def _require_plugins_premium() -> None:
    if not _plugins_premium():
        raise HTTPException(
            status_code=402,
            detail="Premium requis pour installer ou configurer un plug-in.",
        )


def _installed_from(settings: dict) -> dict:
    plugins = settings.setdefault("plugins", {})
    installed = plugins.get("installed")
    if not isinstance(installed, dict):
        installed = {}
        plugins["installed"] = installed
    return installed


def _plugin_view(item: dict, installed: dict) -> dict:
    from core.plugin_catalog import secret_key
    from core.secrets import get_secret, mask

    state = installed.get(item["id"]) or {}
    stored = state.get("config") or {}
    fields = []
    for field in item.get("config", []):
        entry = dict(field)
        if entry.get("type") == "password":
            key = secret_key(item["id"], entry["key"])
            entry["configured"] = bool(get_secret(key))
            entry["value"] = mask(key)
        else:
            entry["value"] = stored.get(entry["key"], "")
            entry["configured"] = bool(entry["value"])
        fields.append(entry)
    return {
        **item,
        "config": fields,
        "installed": bool(state),
        "enabled": bool(state.get("enabled")),
        "install_status": state.get("status", "not_installed"),
        "locked": item.get("tier") == "premium" and not _plugins_premium(),
    }


@router.get("/admin/plugins/catalog", summary="Catalogue des plug-ins",
            description="Retourne le catalogue et l'etat d'installation.")
async def get_plugin_catalog():
    from core.plugin_catalog import catalog

    settings = _load_settings()
    installed = _installed_from(settings)
    return {
        "plugins": [_plugin_view(item, installed) for item in catalog()],
        "premium": _plugins_premium(),
    }


@router.post("/admin/plugins/catalog/{plugin_id}/install",
             summary="Installer un plug-in")
async def install_plugin(plugin_id: str, request: Request):
    from core.plugin_catalog import get as get_plugin, secret_key
    from core.secrets import set_secret

    _require_plugins_premium()
    item = get_plugin(plugin_id)
    if not item:
        raise HTTPException(status_code=404, detail="Plug-in inconnu")
    if item.get("status") == "coming_soon":
        raise HTTPException(status_code=400, detail="Ce plug-in sera disponible en v2.")
    if item.get("tier") == "premium" and not _plugins_premium():
        raise HTTPException(status_code=402, detail="Premium requis pour ce plug-in.")

    data = await request.json()
    values = data.get("config") or {}
    settings = _load_settings()
    installed = _installed_from(settings)
    state = installed.setdefault(plugin_id, {"config": {}})
    stored = state.setdefault("config", {})
    secrets_to_write: list[tuple[str, str]] = []
    for field in item.get("config", []):
        key = field["key"]
        value = values.get(key, "")
        if field.get("type") == "password":
            if value:
                secrets_to_write.append((secret_key(plugin_id, key), str(value)))
        elif value:
            stored[key] = str(value)
    state["enabled"] = True
    state["status"] = "configured"
    state["installed_at"] = state.get("installed_at") or time.time()
    _save_settings(settings)
    for key, value in secrets_to_write:
        set_secret(key, value)
    return _plugin_view(item, installed)


@router.post("/admin/plugins/catalog/{plugin_id}/toggle",
             summary="Activer/Desactiver un plug-in")
async def toggle_catalog_plugin(plugin_id: str, request: Request):
    from core.plugin_catalog import get as get_plugin

    _require_plugins_premium()
    item = get_plugin(plugin_id)
    if not item:
        raise HTTPException(status_code=404, detail="Plug-in inconnu")
    data = await request.json()
    enabled = bool(data.get("enabled", True))
    settings = _load_settings()
    installed = _installed_from(settings)
    if plugin_id not in installed:
        raise HTTPException(status_code=404, detail="Plug-in non installe")
    installed[plugin_id]["enabled"] = enabled
    _save_settings(settings)
    return {"status": "ok", "enabled": enabled}


@router.delete("/admin/plugins/catalog/{plugin_id}",
               summary="Desinstaller un plug-in")
async def uninstall_plugin(plugin_id: str):
    from core.plugin_catalog import get as get_plugin, secret_key
    from core.secrets import set_secret

    _require_plugins_premium()
    item = get_plugin(plugin_id)
    if not item:
        raise HTTPException(status_code=404, detail="Plug-in inconnu")
    settings = _load_settings()
    installed = _installed_from(settings)
    if installed.pop(plugin_id, None) is None:
        raise HTTPException(status_code=404, detail="Plug-in non installe")
    _save_settings(settings)
    for field in item.get("config", []):
        if field.get("type") == "password":
            set_secret(secret_key(plugin_id, field["key"]), "")
    return {"status": "uninstalled"}


@router.post("/admin/plugins/catalog/{plugin_id}/test",
             summary="Tester la configuration d'un plug-in")
async def test_plugin(plugin_id: str):
    from core.plugin_catalog import get as get_plugin, secret_key
    from core.secrets import get_secret

    _require_plugins_premium()
    item = get_plugin(plugin_id)
    if not item:
        raise HTTPException(status_code=404, detail="Plug-in inconnu")
    settings = _load_settings()
    installed = _installed_from(settings)
    state = installed.get(plugin_id) or {}
    stored = state.get("config") or {}
    missing = []
    for field in item.get("config", []):
        if not field.get("required", False):
            continue
        key = field["key"]
        if field.get("type") == "password":
            ok = bool(get_secret(secret_key(plugin_id, key)))
        else:
            ok = bool(stored.get(key))
        if not ok:
            missing.append(field.get("label", key))
    if missing:
        return {
            "ok": False,
            "missing": missing,
            "message": "Champs requis manquants : " + ", ".join(missing),
        }
    if item.get("type") == "connector":
        from core.connectors import ConnectorError, test_connector

        api_key = get_secret(secret_key(plugin_id, "api_key"))
        try:
            result = await asyncio.wait_for(
                test_connector(plugin_id, stored, api_key), timeout=10
            )
        except asyncio.TimeoutError:
            logger.warning("test connecteur %s: delai depasse", plugin_id)
            return {"ok": False, "missing": [], "message": "Delai depasse."}
        except ConnectorError as exc:
            logger.info("test connecteur %s: %s", plugin_id, exc)
            return {"ok": False, "missing": [], "message": str(exc)}
        except Exception as exc:
            logger.warning("test connecteur %s echoue: %s", plugin_id, exc)
            return {"ok": False, "missing": [], "message": f"Erreur: {exc}"}
        result.setdefault("missing", [])
        return result
    if item.get("type") == "mcp":
        from core.mcp_client import MCPClientError, test_server

        endpoint = str(stored.get("base_url", "")).strip()
        if not endpoint:
            return {"ok": False, "missing": ["Endpoint MCP"], "message": "Endpoint MCP requis."}
        api_key = get_secret(secret_key(plugin_id, "api_key"))
        try:
            result = await asyncio.wait_for(test_server(endpoint, api_key), timeout=15)
        except asyncio.TimeoutError:
            logger.warning("test MCP %s: delai depasse", plugin_id)
            return {"ok": False, "missing": [], "message": "Delai depasse."}
        except MCPClientError as exc:
            logger.info("test MCP %s: %s", plugin_id, exc)
            return {"ok": False, "missing": [], "message": str(exc)}
        except Exception as exc:
            logger.warning("test MCP %s echoue: %s", plugin_id, exc)
            return {"ok": False, "missing": [], "message": f"Erreur: {exc}"}
        result.setdefault("missing", [])
        return result
    return {"ok": True, "missing": [], "message": "Configuration complete."}


# ============================================================================
# DEVELOPER
# ============================================================================


def _dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                # silent-ok: fichier illisible ignore dans le calcul de taille
                continue
    return total


def _system_info() -> dict:
    from core.version import commit, version
    from infra.db import database_url, is_sqlite

    url = database_url()
    redis_url = (os.getenv("REDIS_URL") or "").strip()
    redis_ok = False
    if redis_url:
        try:
            import redis

            redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1).ping()
            redis_ok = True
        except Exception:  # silent-ok: Redis optionnel en mode Simple
            redis_ok = False
    return {
        "version": version(),
        "commit": commit(),
        "db_mode": "sqlite" if is_sqlite(url) else "postgresql",
        "redis": bool(redis_url),
        "redis_ok": redis_ok,
        "uptime_s": int(time.time() - _ADMIN_START),
    }


def _cache_stats() -> dict:
    agent = 0
    try:
        from core.cache import _cache, _cache_lock

        with _cache_lock:
            agent = len(_cache)
    except Exception:  # silent-ok: cache agent indisponible
        pass
    search = {}
    try:
        from routes.api import search_cache

        search = search_cache.stats()
    except Exception:  # silent-ok: cache recherche indisponible
        pass
    return {"agent_entries": agent, "search": search}


def _usage_summary(days: int = 30) -> dict:
    import sqlite3

    path = BASE_DIR / "data" / "api_calls.db"
    if not path.exists():
        return {"days": days, "calls": 0, "tokens_in": 0, "tokens_out": 0,
                "cost": 0.0, "llm_calls": 0, "llm_errors": 0, "by_model": []}
    cutoff = time.time() - max(1, int(days)) * 86400
    try:
        conn = sqlite3.connect(path, timeout=10)
        row = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0), "
            "COALESCE(SUM(cost),0), COALESCE(SUM(llm_calls),0), COALESCE(SUM(llm_errors),0) "
            "FROM api_calls WHERE ts>=?",
            (cutoff,),
        ).fetchone()
        by_model = conn.execute(
            "SELECT COALESCE(model,'?'), COUNT(*), COALESCE(SUM(tokens_in+tokens_out),0), "
            "COALESCE(SUM(cost),0) FROM api_calls WHERE ts>=? "
            "GROUP BY model ORDER BY COUNT(*) DESC LIMIT 10",
            (cutoff,),
        ).fetchall()
        conn.close()
    except Exception as exc:
        logger.warning("usage summary indisponible: %s", exc)
        return {"days": days, "error": str(exc)}
    return {
        "days": days,
        "calls": int(row[0] or 0),
        "tokens_in": int(row[1] or 0),
        "tokens_out": int(row[2] or 0),
        "cost": round(float(row[3] or 0), 6),
        "llm_calls": int(row[4] or 0),
        "llm_errors": int(row[5] or 0),
        "by_model": [
            {"model": m, "calls": int(c), "tokens": int(t), "cost": round(float(co or 0), 6)}
            for m, c, t, co in by_model
        ],
    }


def _migrations_status() -> dict:
    from migrations import registry

    applied = sorted(registry.applied())
    pending = [item["version"] for item in registry.pending()]
    alembic = None
    try:
        from sqlalchemy import inspect, text

        from infra.db import get_engine

        engine = get_engine()
        if "alembic_version" in inspect(engine).get_table_names():
            with engine.connect() as conn:
                alembic = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception as exc:  # silent-ok: etat Alembic indisponible
        logger.debug("etat Alembic indisponible: %s", exc)
    return {"applied": applied, "pending": pending, "alembic": alembic}


def _limits_info() -> dict:
    from clients import DEFAULT_RATE_LIMIT
    from core.concurrency import DEFAULT_WAIT, GLOBAL_LIMIT
    from core.models import _get_synthesis_timeout, _get_tool_timeout

    return {
        "max_concurrent_llm": int(GLOBAL_LIMIT),
        "concurrency_wait_s": float(DEFAULT_WAIT),
        "rate_limit_default": int(DEFAULT_RATE_LIMIT),
        "tool_timeout": float(_get_tool_timeout()),
        "synthesis_timeout": float(_get_synthesis_timeout()),
    }


def _api_info(request: Request | None) -> dict:
    docs_url = getattr(getattr(request, "app", None), "docs_url", None)
    openapi_url = getattr(getattr(request, "app", None), "openapi_url", None)
    return {
        "docs_url": docs_url,
        "openapi_url": openapi_url,
        "chat_curl": 'curl -X POST http://localhost:4500/chat -H "X-API-Key: <cle>" '
                     '-H "Content-Type: application/json" -d \'{"message":"Bonjour"}\'',
        "search_curl": 'curl "http://localhost:4500/search?q=exemple" -H "X-API-Key: <cle>"',
    }


def _vacuum_sqlite() -> dict:
    import sqlite3

    from infra.db import database_url

    url = database_url()
    if not url.startswith("sqlite:"):
        raise HTTPException(status_code=400, detail="VACUUM disponible en mode SQLite uniquement.")
    raw = url.split("sqlite:///", 1)[-1]
    path = Path(raw)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Base SQLite introuvable.")
    before = path.stat().st_size
    conn = sqlite3.connect(str(path), timeout=10)
    try:
        conn.execute("VACUUM")
    finally:
        conn.close()
    after = path.stat().st_size
    logger.info("VACUUM SQLite: %s (%d -> %d octets)", path.name, before, after)
    return {
        "ok": True,
        "file": path.name,
        "before_bytes": before,
        "after_bytes": after,
        "saved_bytes": max(0, before - after),
    }


def _developer_payload(request: Request | None = None) -> dict:
    settings = _load_settings()
    dev = settings.get("developer", {})
    from core import features
    from core.secrets import KNOWN_KEYS, get_secret

    keys = {key: bool(get_secret(key)) for key in sorted(KNOWN_KEYS)}
    return {
        "log_level": dev.get("log_level", "INFO"),
        "log_format": dev.get("log_format", "json"),
        "log_redaction": dev.get("log_redaction", True),
        "log_sampling": int(dev.get("log_sampling", 100)),
        "webhook_url": dev.get("webhook_url", ""),
        "webhooks_enabled": dev.get("webhooks_enabled", False),
        "webhook_events": dev.get("webhook_events", ["chat.completed", "search.completed", "alert.*"]),
        "webhook_retries": int(dev.get("webhook_retries", 2)),
        "webhook_secret_set": bool(get_secret("WEBHOOK_SECRET") or dev.get("webhook_secret")),
        "feature_flags": features.snapshot(),
        "api_keys": keys,
        "keys_summary": {
            "configured": sum(1 for value in keys.values() if value),
            "total": len(keys),
        },
        "limits": _limits_info(),
        "migrations": _migrations_status(),
        "api": _api_info(request),
        "cache": _cache_stats(),
        "system": _system_info(),
        "usage": _usage_summary(30),
    }


def _danger_audit(action: str, detail: object = "") -> None:
    from core import api_calls

    try:
        api_calls.log_client_event("admin", f"danger.{action}", json.dumps(detail, ensure_ascii=False)[:1000])
    except Exception as exc:  # silent-ok: audit indisponible ne bloque pas l'action
        logger.warning("audit danger indisponible: %s", exc)


async def _danger_backup(action: str) -> dict:
    backup = await create_backup()
    _danger_audit(action, {"backup": backup.get("name")})
    return backup


async def _confirm(request: Request, expected: str = "SUPPRIMER") -> None:
    try:
        body = await request.json()
    except Exception:  # silent-ok: corps JSON absent -> refus
        body = {}
    if str((body or {}).get("confirm", "")).strip() != expected:
        raise HTTPException(status_code=400, detail=f"Confirmation requise : {expected}")


@router.get("/admin/developer", summary="Settings developpeur", description="Retourne les settings developpeur (webhooks, log level, streaming, RAG).")
async def get_developer(request: Request):
    return _developer_payload(request)


@router.get("/admin/developer/requests", summary="Dernieres requetes API")
async def get_recent_requests(limit: int = Query(50, ge=1, le=200)):
    from clients import list_recent_logs

    return {"requests": await run_in_threadpool(list_recent_logs, limit)}


@router.post("/admin/developer/playground", summary="Playground API en lecture")
async def api_playground(request: Request):
    body = await request.json()
    path = str((body or {}).get("path") or "/health").strip()
    allowed = {"/health", "/search", "/datasets", "/metrics"}
    if path not in allowed:
        raise HTTPException(status_code=400, detail="Endpoint non autorise.")
    params: dict = {}
    if path == "/search":
        query = str((body or {}).get("query") or "").strip()
        if not query:
            raise HTTPException(status_code=400, detail="query requise pour /search.")
        try:
            max_results = max(1, min(int((body or {}).get("max_results") or 5), 10))
        except (TypeError, ValueError):  # silent-ok: valeur invalide -> defaut
            max_results = 5
        params = {"q": query, "max_results": max_results}

    import httpx

    headers = {}
    cookie = request.headers.get("cookie")
    if cookie:
        headers["cookie"] = cookie
    started = time.perf_counter()
    try:
        transport = httpx.ASGITransport(app=request.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://playground") as client:
            response = await client.get(path, params=params, headers=headers, timeout=30.0)
    except Exception as exc:
        logger.warning("playground %s echoue: %s", path, type(exc).__name__)
        raise HTTPException(status_code=502, detail="Playground indisponible.") from exc

    latency = round((time.perf_counter() - started) * 1000)
    log_event(logger, "developer.playground", path=path, status=response.status_code)
    return {
        "ok": response.status_code < 400,
        "status": response.status_code,
        "path": path,
        "latency_ms": latency,
        "body": response.text[:4000],
    }


@router.get("/admin/developer/migrations", summary="Etat des migrations")
async def get_migrations():
    return _migrations_status()


@router.post("/admin/developer/migrations/apply", summary="Appliquer les migrations en attente")
async def apply_migrations(request: Request):
    await _confirm(request, "MIGRER")
    from migrations import registry

    applied = await run_in_threadpool(registry.run_pending)
    logger.warning("migrations appliquees depuis l'admin: %s", applied)
    return {"status": "ok", "applied": applied, **_migrations_status()}


@router.post("/admin/developer/vacuum", summary="Vacuum SQLite")
async def vacuum_database(request: Request):
    await _confirm(request, "VACUUM")
    return await run_in_threadpool(_vacuum_sqlite)


@router.post("/admin/developer", summary="Mettre a jour les settings developpeur", description="Ecrit les settings developpeur (webhooks, log level, streaming, RAG).")
async def update_developer(request: Request):
    data = await request.json()
    settings = _load_settings()
    dev = settings.setdefault("developer", {})
    # SSRF guard: valider l'URL webhook avant sauvegarde
    if data.get("webhook_url"):
        from core.ssrf import validate_url_for_fetch
        validation = await run_in_threadpool(validate_url_for_fetch, data["webhook_url"])
        if not validation["safe"]:
            raise HTTPException(
                status_code=400,
                detail=f"URL webhook non autorisee: {validation.get('reason', 'URL non sure')}"
            )
    for key in ["log_level", "webhook_url", "webhooks_enabled", "log_format", "log_redaction"]:
        if key in data:
            dev[key] = data[key]
    if "log_sampling" in data:
        try:
            dev["log_sampling"] = max(0, min(int(data["log_sampling"]), 100))
        except (TypeError, ValueError):
            # silent-ok: valeur de sampling invalide ignoree
            pass
    if "webhook_events" in data and isinstance(data["webhook_events"], list):
        dev["webhook_events"] = [str(item)[:80] for item in data["webhook_events"]][:20]
    if "webhook_retries" in data:
        try:
            dev["webhook_retries"] = max(0, min(int(data["webhook_retries"]), 5))
        except (TypeError, ValueError):
            # silent-ok: valeur de retries invalide ignoree
            pass
    if "feature_flags" in data and isinstance(data["feature_flags"], dict):
        flags = dev.setdefault("feature_flags", {})
        for key, value in data["feature_flags"].items():
            flags[str(key)[:40]] = bool(value)
    _save_settings(settings)
    if any(key in data for key in ("log_level", "log_format", "log_redaction", "log_sampling", "feature_flags")):
        from core.logging_setup import reconfigure_from_settings

        reconfigure_from_settings()
    # Secrets apres sauvegarde pour ne pas ecraser api_keys.
    if "webhook_secret" in data:
        from core.secrets import set_secret
        set_secret("WEBHOOK_SECRET", str(data.get("webhook_secret") or ""))
    return {"status": "ok"}



@router.post("/admin/developer/webhook/test", summary="Envoyer un webhook de test")
async def test_webhook():
    dev = _load_settings().get("developer", {})
    url = str(dev.get("webhook_url", "")).strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL webhook absente.")
    from core.events import send_test_webhook
    from core.secrets import get_secret

    secret = get_secret("WEBHOOK_SECRET") or str(dev.get("webhook_secret", ""))
    return await send_test_webhook(url, secret)


@router.get("/admin/developer/webhook/deliveries", summary="Journal des webhooks")
async def webhook_deliveries(limit: int = 50):
    path = BASE_DIR / "data" / "webhook_deliveries.jsonl"
    if not path.exists():
        return {"deliveries": []}
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    deliveries = []
    for line in reversed(lines[-max(1, min(limit, 200)):]):
        try:
            deliveries.append(json.loads(line))
        except json.JSONDecodeError:
            # silent-ok: ligne de livraison invalide ignoree
            continue
    return {"deliveries": deliveries}


@router.post("/admin/developer/cache/clear", summary="Vider les caches")
async def clear_developer_cache():
    from core.cache import _cache, _cache_lock

    with _cache_lock:
        agent = len(_cache)
        _cache.clear()
    search = 0
    try:
        from routes.api import search_cache

        search = search_cache.clear()
    except Exception:  # silent-ok: cache recherche indisponible
        pass
    return {"status": "ok", "agent_entries": agent, "search_entries": search}


@router.get("/admin/developer/system", summary="Informations systeme")
async def developer_system():
    return _system_info()


@router.post("/admin/developer/reset", summary="Reinitialiser les reglages developpeur")
async def reset_developer():
    settings = _load_settings()
    settings["developer"] = {}
    _save_settings(settings)
    return {"status": "ok"}


@router.post("/admin/api-keys")
async def update_api_keys(request: Request):
    from core.secrets import KNOWN_KEYS, set_secret

    data = await request.json()
    saved = []
    for key, value in data.items():
        if key in KNOWN_KEYS:
            set_secret(key, value if isinstance(value, str) else "")
            saved.append(key)
    return {"status": "ok", "saved": saved}


# ============================================================================
# DATA
# ============================================================================

@router.get("/admin/data/export", summary="Exporter les conversations", description="Exporte les conversations en JSON ou CSV.")
async def export_data(format: str = Query("json", pattern="^(json|csv|markdown)$"), days: int = Query(0, ge=0)):
    import csv
    import io
    import json

    from fastapi.responses import StreamingResponse

    from infra.repositories.threads import export_threads

    threads = export_threads()
    if days:
        cutoff = time.time() - days * 86400
        threads = [item for item in threads if float(item.get("updated_at") or 0) >= cutoff]

    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["thread_id", "thread_title", "created_at", "updated_at", "role", "content", "metadata"])
        for thread in threads:
            for message in thread["messages"]:
                writer.writerow([
                    thread["id"],
                    thread["title"],
                    thread["created_at"],
                    thread["updated_at"],
                    message["role"],
                    message["content"],
                    json.dumps(message.get("metadata", {})),
                ])
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=conversations.csv"},
        )

    if format == "markdown":
        lines = ["# Conversations NWS", ""]
        for thread in threads:
            lines.append(f"## {thread['title']}")
            lines.append(f"- id: `{thread['id']}` · créé: {thread.get('created_at')} · màj: {thread.get('updated_at')}")
            lines.append("")
            for message in thread["messages"]:
                lines.append(f"**{message['role']}** ({message.get('created_at')})")
                lines.append("")
                lines.append(message["content"])
                lines.append("")
            lines.append("---")
            lines.append("")
        return StreamingResponse(
            iter(["\n".join(lines)]),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=conversations.md"},
        )

    return {"threads": threads, "count": len(threads)}


@router.delete("/admin/data/history")
async def delete_history():
    backup = await _danger_backup("delete-history")
    from infra.repositories.threads import delete_all
    delete_all()
    _danger_audit("delete-history", {})
    return {"status": "ok", "message": "Historique supprimé", "backup": backup.get("name")}



@router.get("/admin/data/overview", summary="Vue d'ensemble des donnees")
async def data_overview():
    import shutil

    data_dir = BASE_DIR / "data"
    usage = shutil.disk_usage(data_dir if data_dir.exists() else BASE_DIR)
    backups = _all_backups()
    last = None
    if backups:
        stat = backups[0].stat()
        last = {"name": backups[0].name, "ts": int(stat.st_mtime), "size_mb": round(stat.st_size / (1024 * 1024), 1)}
    backups_size = sum(_dir_size(d) for d in _backup_dirs())
    # data/backups est sous data/ : ne pas le compter deux fois.
    inner_backups = sum(
        _dir_size(d) for d in _backup_dirs() if d.resolve().is_relative_to(data_dir.resolve())
    )
    return {
        "sizes": {
            "data_mb": round(max(0, _dir_size(data_dir) - inner_backups) / (1024 * 1024), 2),
            "logs_mb": round(_dir_size(data_dir / "logs") / (1024 * 1024), 2),
            "corpus_mb": round(_dir_size(BASE_DIR / "corpus") / (1024 * 1024), 2),
            "backups_mb": round(backups_size / (1024 * 1024), 2),
        },
        "disk": {"total_mb": usage.total // (1024 * 1024), "free_mb": usage.free // (1024 * 1024)},
        "last_backup": last,
        "usage": await run_in_threadpool(_usage_summary, 30),
    }


@router.get("/admin/data/usage", summary="Usage API et LLM")
async def data_usage(days: int = 30):
    return await run_in_threadpool(_usage_summary, days)


@router.post("/admin/data/import", summary="Importer conversations ou reglages")
async def import_data(request: Request):
    from core.data_transfer import import_conversations

    body = await request.json()
    kind = str((body or {}).get("kind") or "")
    data = (body or {}).get("data")
    dry = bool((body or {}).get("dry_run", True))

    if kind == "conversations":
        try:
            result = await run_in_threadpool(import_conversations, data, dry)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_event(logger, "data.import.conversations", dry_run=dry, threads=result.get("threads", 0))
        return {"kind": kind, **result}

    if kind == "settings":
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="Reglages invalides.")
        allowed = (
            "general", "appearance", "ai", "agent", "models", "chat",
            "privacy", "alerts", "search_enrich", "sources", "source_groups",
        )
        accepted: dict = {}
        rejected: list[str] = []
        for section, payload in data.items():
            if section not in allowed or not isinstance(payload, dict):
                rejected.append(str(section))
                continue
            clean = _clean_section(str(section), payload)
            if clean is None:
                rejected.append(str(section))
                continue
            accepted[str(section)] = clean
        if not dry and accepted:
            settings = _load_settings()
            for section, values in accepted.items():
                settings[section] = {**settings.get(section, {}), **values}
            _save_settings(settings)
        log_event(logger, "data.import.settings", dry_run=dry, sections=len(accepted))
        return {
            "kind": kind,
            "dry_run": dry,
            "sections": sorted(accepted),
            "rejected": sorted(rejected),
            "imported": bool(not dry and accepted),
        }

    raise HTTPException(status_code=400, detail="kind doit etre 'conversations' ou 'settings'.")


@router.post("/admin/data/purge", summary="Purger les donnees anciennes")
async def purge_data(request: Request):
    body = await request.json()
    days = max(1, min(int(body.get("days", 30)), 3650))
    dry = bool(body.get("dry_run", False))
    from core.retention import purge_older_than

    return await run_in_threadpool(purge_older_than, days, dry)


_BACKUP_ITEMS = ("data/settings.json", "data/threads.db", "data/api_calls.db", "data/logs", "data/corpus-overlay")


def _backups_dir() -> Path:
    """Dossier d'ecriture des sauvegardes : dans data/ (seul volume inscriptible
    en Docker read_only et sous systemd ProtectSystem=strict)."""
    custom = os.getenv("NWS_BACKUP_DIR", "").strip()
    return Path(custom) if custom else BASE_DIR / "data" / "backups"


def _backup_dirs() -> list[Path]:
    """Dossiers lus : le courant, puis l'ancien BASE_DIR/backups (compatibilite)."""
    dirs = [_backups_dir()]
    legacy = BASE_DIR / "backups"
    if legacy.resolve() != dirs[0].resolve():
        dirs.append(legacy)
    return [d for d in dirs if d.is_dir()]


def _sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_snapshot(src: Path, dest: Path) -> None:
    """Copie coherente d'une base vivante (WAL inclus) via l'API backup."""
    import sqlite3

    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    try:
        target = sqlite3.connect(dest)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def _create_backup_sync() -> dict:
    import tarfile
    import tempfile

    backups_dir = _backups_dir()
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    name = f"backup-{stamp}.tar.gz"
    n = 1
    while (backups_dir / name).exists():  # deux sauvegardes dans la meme seconde
        n += 1
        name = f"backup-{stamp}-{n}.tar.gz"
    path = backups_dir / name
    tmp_archive = backups_dir / f".{name}.part"
    with tempfile.TemporaryDirectory(prefix="nws-backup-") as staging:
        try:
            with tarfile.open(tmp_archive, "w:gz") as tar:
                for rel in _BACKUP_ITEMS:
                    item = BASE_DIR / rel
                    if not item.exists():
                        continue
                    if item.suffix == ".db" and item.is_file():
                        snap = Path(staging) / item.name
                        _sqlite_snapshot(item, snap)
                        tar.add(snap, arcname=rel)
                    else:
                        tar.add(item, arcname=rel)
            os.replace(tmp_archive, path)
        finally:
            if tmp_archive.exists():
                tmp_archive.unlink()
    os.chmod(path, 0o600)
    digest = _sha256_file(path)
    (backups_dir / f"{name}.sha256").write_text(digest, encoding="utf-8")
    return {"status": "ok", "name": name,
            "size_mb": round(path.stat().st_size / (1024 * 1024), 1), "sha256": digest}


@router.post("/admin/data/backup", summary="Creer une sauvegarde")
async def create_backup():
    return await run_in_threadpool(_create_backup_sync)


def _backup_path(name: str) -> Path:
    if not name.endswith(".tar.gz") or "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="Nom de sauvegarde invalide.")
    for directory in _backup_dirs():
        root = directory.resolve()
        target = (root / name).resolve()
        if target.parent != root:
            raise HTTPException(status_code=400, detail="Nom de sauvegarde invalide.")
        if target.is_file():
            return target
    raise HTTPException(status_code=404, detail="Sauvegarde introuvable.")


def _all_backups() -> list[Path]:
    items = [p for d in _backup_dirs() for p in d.glob("*.tar.gz")]
    return sorted(items, key=lambda p: p.stat().st_mtime, reverse=True)


@router.get("/admin/data/backups/{name}", summary="Telecharger une sauvegarde")
async def download_backup(name: str):
    path = _backup_path(name)
    return FileResponse(path, media_type="application/gzip", filename=name)


def _stage_restore_sync(path: Path) -> tuple[Path, list[str]]:
    import tarfile

    sidecar = path.with_name(f"{path.name}.sha256")
    if sidecar.is_file():
        expected = sidecar.read_text(encoding="utf-8").strip()
        if expected and _sha256_file(path) != expected:
            raise HTTPException(status_code=400, detail="Checksum de sauvegarde invalide.")
    dest = BASE_DIR / "data" / f"restore-{time.strftime('%Y%m%d-%H%M%S')}"
    with tarfile.open(path, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            parts = Path(member.name).parts
            if member.name.startswith("/") or ".." in parts:
                raise HTTPException(status_code=400, detail="Archive non sure.")
        dest.mkdir(parents=True, exist_ok=True)
        tar.extractall(dest, members=members, filter="data")
    return dest, [member.name for member in members]


@router.post("/admin/data/backups/{name}/restore", summary="Preparer une restauration")
async def stage_backup_restore(name: str, request: Request):
    await _confirm(request, "RESTAURER")
    path = _backup_path(name)
    dest, members = await run_in_threadpool(_stage_restore_sync, path)
    log_event(logger, "data.restore.staged", backup=name, dest=str(dest.relative_to(BASE_DIR)))
    return {
        "status": "staged",
        "backup": name,
        "path": str(dest.relative_to(BASE_DIR)),
        "files": members[:50],
        "message": "Restauration preparee hors ligne. Arreter le service avant de remplacer data/.",
    }


@router.get("/admin/data/backups", summary="Lister les sauvegardes")
async def list_backups():
    out = []
    for path in _all_backups()[:50]:
        stat = path.stat()
        sidecar = path.with_name(f"{path.name}.sha256")
        out.append({
            "name": path.name,
            "ts": int(stat.st_mtime),
            "size_mb": round(stat.st_size / (1024 * 1024), 1),
            "sha256": sidecar.read_text(encoding="utf-8").strip() if sidecar.exists() else "",
        })
    return {"backups": out}


# ============================================================================
# DANGER ZONE
# ============================================================================

@router.post("/admin/danger/disconnect-all")
async def disconnect_all(request: Request):
    current_token = request.cookies.get("admin_session", "")
    removed = auth_mod._invalidate_all_sessions(keep_token=current_token)
    return {"status": "ok", "disconnected": removed}


@router.post("/admin/danger/reset")
async def reset_settings():
    """Remet les preferences a zero sans detruire les secrets du compte.

    `api_keys` et `security` sont conserves : les effacer coupait l'acces aux
    modeles (OPENCODE_API_KEY) et pouvait laisser la 2FA dans un etat incoherent.
    """
    settings_file = BASE_DIR / "data" / "settings.json"
    preserved: dict = {}
    if settings_file.exists():
        try:
            current = _load_settings()
            preserved = {
                key: current[key]
                for key in ("api_keys", "security")
                if key in current
            }
        except Exception as exc:
            logger.warning("reset: settings illisibles, secrets non conserves: %s", exc)
            preserved = {}
    _save_settings(preserved)
    return {"status": "ok", "message": "Paramètres réinitialisés"}



@router.post("/admin/danger/purge-logs", summary="Purger les journaux")
async def purge_logs(request: Request):
    await _confirm(request)
    backup = await _danger_backup("purge-logs")
    from sqlalchemy import delete

    from infra.db import session_scope
    from infra.models import ClientLog

    with session_scope() as session:
        removed = session.execute(delete(ClientLog)).rowcount
    files = 0
    logs_dir = BASE_DIR / "data" / "logs"
    if logs_dir.exists():
        for path in logs_dir.glob("*.jsonl"):
            path.write_text("", encoding="utf-8")
            files += 1
    _danger_audit("purge-logs", {"client_logs": removed, "files": files})
    return {"status": "ok", "client_logs": removed, "files": files, "backup": backup.get("name")}


def _clear_api_usage() -> int:
    """Vide api_calls/api_spans (bloquant : appeler hors boucle)."""
    import sqlite3

    path = BASE_DIR / "data" / "api_calls.db"
    if not path.exists():
        return 0
    conn = sqlite3.connect(path, timeout=10)
    try:
        removed = conn.execute("DELETE FROM api_calls").rowcount
        conn.execute("DELETE FROM api_spans")
        conn.commit()
        return removed
    finally:
        conn.close()


@router.post("/admin/danger/reset-usage", summary="Reinitialiser l'usage")
async def reset_usage(request: Request):
    await _confirm(request)
    backup = await _danger_backup("reset-usage")
    removed = await run_in_threadpool(_clear_api_usage)
    deepsearch = BASE_DIR / "data" / "deepsearch_usage.jsonl"
    if deepsearch.exists():
        deepsearch.write_text("", encoding="utf-8")
    _danger_audit("reset-usage", {"api_calls": removed})
    return {"status": "ok", "api_calls": removed, "backup": backup.get("name")}


@router.post("/admin/danger/delete-clients", summary="Supprimer toutes les apps")
async def delete_all_clients(request: Request):
    await _confirm(request)
    backup = await _danger_backup("delete-clients")
    import clients as clients_mod
    from sqlalchemy import delete

    from infra.db import session_scope
    from infra.models import ClientLog

    with session_scope() as session:
        session.execute(delete(ClientLog))
    removed = 0
    for item in clients_mod.list_clients(include_inactive=True):
        if clients_mod.delete_client(item["id"]):
            removed += 1
    _danger_audit("delete-clients", {"clients": removed})
    return {"status": "ok", "clients": removed, "backup": backup.get("name")}


@router.post("/admin/danger/rotate-keys", summary="Regenerer les cles API")
async def rotate_keys(request: Request):
    await _confirm(request)
    backup = await _danger_backup("rotate-keys")
    import clients as clients_mod

    rotated = []
    for item in clients_mod.list_clients(include_inactive=True):
        updated = clients_mod.regenerate_api_key(item["id"])
        if updated:
            rotated.append({"id": updated["id"], "name": updated["name"],
                            "api_key": updated["api_key"], "client_secret": updated["client_secret"]})
    _danger_audit("rotate-keys", {"count": len(rotated)})
    return {"status": "ok", "rotated": rotated, "backup": backup.get("name")}


@router.post("/admin/danger/reset-2fa", summary="Desactiver la 2FA")
async def reset_2fa(request: Request):
    import hmac

    try:
        body = await request.json()
    except Exception:  # silent-ok: corps absent -> refus
        body = {}
    if str((body or {}).get("confirm", "")).strip() != "SUPPRIMER":
        raise HTTPException(status_code=400, detail="Confirmation requise : SUPPRIMER")
    expected = os.getenv("ADMIN_RECOVERY_CODE", "").strip()
    if not expected:
        raise HTTPException(
            status_code=400,
            detail="ADMIN_RECOVERY_CODE non configure : reinitialisation 2FA refusee.",
        )
    code = str((body or {}).get("recovery_code", "")).strip()
    if not hmac.compare_digest(code, expected):
        raise HTTPException(status_code=403, detail="Code de recuperation invalide.")
    auth_mod.ADMIN_TOTP_SECRET = ""
    os.environ.pop("ADMIN_TOTP_SECRET", None)
    settings = _load_settings()
    settings.setdefault("security", {})["two_factor_enabled"] = False
    _save_settings(settings)
    _danger_audit("reset-2fa", {})
    return {"status": "ok", "warning": "2FA desactivee pour ce processus ; retirez ADMIN_TOTP_SECRET de l'environnement pour la desactiver durablement."}


@router.get("/admin/danger/audit", summary="Journal d'audit de la zone danger")
async def danger_audit(limit: int = Query(50, ge=1, le=200)):
    from core import api_calls

    return {"events": await run_in_threadpool(api_calls.recent_audit, limit)}


@router.post("/admin/danger/vacuum", summary="Vacuum SQLite")
async def danger_vacuum(request: Request):
    await _confirm(request, "VACUUM")
    result = await run_in_threadpool(_vacuum_sqlite)
    _danger_audit("vacuum", result)
    return result


@router.post("/admin/danger/reset-db", summary="Reinitialiser le schema (gated)")
async def danger_reset_db(request: Request):
    if os.getenv("ALLOW_DB_RESET", "").strip().lower() not in ("1", "true", "yes", "on"):
        raise HTTPException(status_code=403, detail="ALLOW_DB_RESET non active.")
    await _confirm(request, "RESET")
    from infra.db import get_engine
    from infra.models import Base

    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    _danger_audit("reset-db", {})
    return {"status": "ok", "message": "Schema recree ; donnees applicatives supprimees."}


@router.post("/admin/danger/factory-reset", summary="Reinitialisation usine")
async def factory_reset(request: Request):
    await _confirm(request)
    backup = await _danger_backup("factory-reset")
    import clients as clients_mod
    from sqlalchemy import delete

    from infra.db import session_scope
    from infra.models import ClientLog
    from infra.repositories.threads import delete_all

    def _wipe() -> int:
        delete_all()
        with session_scope() as session:
            session.execute(delete(ClientLog))
        removed = 0
        for item in clients_mod.list_clients(include_inactive=True):
            if clients_mod.delete_client(item["id"]):
                removed += 1
        _clear_api_usage()
        return removed

    removed_clients = await run_in_threadpool(_wipe)
    deepsearch = BASE_DIR / "data" / "deepsearch_usage.jsonl"
    if deepsearch.exists():
        deepsearch.write_text("", encoding="utf-8")
    settings = _load_settings()
    preserved = {key: settings[key] for key in ("license", "api_keys", "security") if key in settings}
    _save_settings(preserved)
    _danger_audit("factory-reset", {"clients": removed_clients})
    return {"status": "ok", "clients": removed_clients, "backup": backup.get("name"),
            "message": "Donnees applicatives supprimees ; licence, cles et securite conservees."}


@router.post("/admin/danger/wipe-corpus-overlay", summary="Vider l'overlay corpus")
async def wipe_corpus_overlay(request: Request):
    await _confirm(request)
    backup = await _danger_backup("wipe-corpus-overlay")
    import shutil

    overlay = BASE_DIR / "data" / "corpus-overlay"
    removed = 0
    if overlay.exists():
        for child in overlay.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
            removed += 1
    _danger_audit("wipe-corpus-overlay", {"removed": removed})
    return {"status": "ok", "removed": removed, "backup": backup.get("name")}


@router.get("/admin/docs", summary="Documentation interactive")
async def docs_ui():
    """Sert la documentation interactive."""
    docs = ADMIN_DIR / "docs.html"
    if not docs.exists():
        raise HTTPException(status_code=404, detail="Docs not found")
    return FileResponse(docs, media_type="text/html")


@router.get("/admin/docs/file/{filename:path}", summary="Document public de documentation")
async def docs_file(filename: str):
    """Sert un document Markdown de docs-users/ pour la page Documentation."""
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


# ============================================================================
# STATIC FILES — doit etre EN DERNIER pour ne pas intercepter les routes API
# ============================================================================

@router.get("/admin/api/diagnostic", summary="Diagnostic de l'installation")
async def diagnostic(request: Request):
    """Version, schéma, espace disque et dernière sauvegarde (session admin)."""
    from routes.guards import is_admin_request

    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    import shutil

    from core.version import commit as build_commit, version as app_version
    from migrations import registry

    data_dir = BASE_DIR / "data"
    usage = shutil.disk_usage(data_dir if data_dir.is_dir() else BASE_DIR)
    backups = _all_backups()
    last = None
    if backups:
        newest = backups[0]
        stat = newest.stat()
        last = {"name": newest.name, "ts": int(stat.st_mtime),
                "size_mb": round(stat.st_size / (1024 * 1024), 1)}
    return {
        "version": app_version(),
        "commit": build_commit(),
        "schema": {
            "applied": sorted(registry.applied()),
            "pending": [item["version"] for item in registry.pending()],
        },
        "disk": {
            "total_mb": usage.total // (1024 * 1024),
            "free_mb": usage.free // (1024 * 1024),
        },
        "last_backup": last,
        "docs": "/guides",
    }


@router.get("/admin/api/system/health", summary="Santé système du conteneur")
async def system_health(request: Request):
    """CPU/RAM/disque/température, dépendances et saturation (session admin)."""
    from routes.guards import is_admin_request

    if not is_admin_request(request):
        raise HTTPException(401, "Session admin requise.")
    from core.system_health import get_health

    return get_health()


@router.get("/admin/{filename:path}")
async def serve_admin_static(filename: str):
    """Sert les fichiers statiques du dossier admin (CSS, JS, images, etc.)."""
    # Racine /admin → redirect vers login
    if not filename or filename == "/":
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/admin/login.html", status_code=302)

    # Securite : empecher les traversées de répertoire
    if ".." in filename or filename.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid path")

    # Try exact path first, then with .html extension
    file_path = ADMIN_DIR / filename
    if not file_path.exists() or not file_path.is_file():
        file_path = ADMIN_DIR / (filename + ".html")
        if not file_path.exists() or not file_path.is_file():
            raise HTTPException(status_code=404, detail="File not found")

    # Determiner le type MIME
    _MIME_TYPES = {
        ".css": "text/css",
        ".js": "application/javascript",
        ".json": "application/json",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".html": "text/html",
    }
    suffix = file_path.suffix.lower()
    media_type = _MIME_TYPES.get(suffix, "application/octet-stream")

    return FileResponse(file_path, media_type=media_type)
