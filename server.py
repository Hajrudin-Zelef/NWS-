"""
Serveur FastAPI — bootstrap et montage des routes.
Ecoute sur 127.0.0.1:4500 (interne uniquement).

Refactore : les routes ont ete extraites dans routes/
- routes/auth.py : authentification, sessions, 2FA
- routes/rate_limit.py : rate limiting
- routes/api.py : endpoints /chat, /search, /datasets, /health, /threads
- routes/admin.py : endpoints /admin/*
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Environnement runtime ecrit par l'UI admin (data/.env). Il prime sur le .env
# de deploiement pour que mot de passe, 2FA et sources survivent au redemarrage,
# et il est charge AVANT les imports qui lisent os.getenv (routes/auth.py).
if "pytest" not in sys.modules:
    _runtime_env = Path(__file__).resolve().parent / "data" / ".env"
    if _runtime_env.is_file():
        from core.envfile import is_process_key, parse_env

        for _key, _value in parse_env(_runtime_env.read_text(encoding="utf-8")).items():
            if is_process_key(_key):  # jamais LD_PRELOAD, PYTHONPATH, PATH...
                continue
            os.environ[_key] = _value

# JWT_SECRET stable : sans lui, chaque redemarrage invalide les tokens OAuth.
if "pytest" not in sys.modules and not os.getenv("JWT_SECRET"):
    import fcntl
    import secrets as _secrets

    from core.envfile import parse_env as _parse_env

    _runtime_env = Path(__file__).resolve().parent / "data" / ".env"
    _runtime_env.parent.mkdir(parents=True, exist_ok=True)
    # Verrou inter-processus : avec plusieurs workers, un seul genere le secret,
    # les autres relisent celui deja ecrit (sinon jetons refuses d'un worker a l'autre).
    with open(_runtime_env.with_name(".env.lock"), "a") as _lock_fh:
        fcntl.flock(_lock_fh, fcntl.LOCK_EX)
        _existing = _runtime_env.read_text(encoding="utf-8") if _runtime_env.is_file() else ""
        _jwt_secret = _parse_env(_existing).get("JWT_SECRET", "")
        if not _jwt_secret:
            _jwt_secret = _secrets.token_hex(32)
            _runtime_env.write_text(
                _existing.rstrip("\n") + f"\nJWT_SECRET={_jwt_secret}\n", encoding="utf-8"
            )
        try:
            os.chmod(_runtime_env, 0o600)
        except OSError:  # silent-ok: le fichier existe deja en 600 sur ce deploiement
            pass
    os.environ["JWT_SECRET"] = _jwt_secret
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
ADMIN_ALLOW_DOCS = os.getenv("ADMIN_ALLOW_DOCS", "false").lower() == "true"
_PUBLIC_DOCS_DEFAULT = "false" if ENVIRONMENT == "production" else "true"
PUBLIC_DOCS = os.getenv("PUBLIC_DOCS", _PUBLIC_DOCS_DEFAULT).lower() == "true"
_DOCS_PUBLIC = PUBLIC_DOCS or ADMIN_ALLOW_DOCS
ADMIN_ALLOW_LOCAL_CORS = os.getenv("ADMIN_ALLOW_LOCAL_CORS", "false").lower() == "true"

# Routes extraites
from routes.admin import router as admin_router
from routes.code_plugins import router as code_plugins_router
from routes.api import router as api_router
from routes.auth import _cleanup_sessions
from routes.chunk import router as chunk_router
from routes.corpus_admin import router as corpus_admin_router
from routes.deepsearch import router as deepsearch_router
from routes.oauth import router as oauth_router
from routes.premium_license import router as premium_license_router
from routes.premium_proxy import router as premium_proxy_router
from routes.rag import router as rag_router
from routes.sources_admin import router as sources_admin_router
from routes.rate_limit import _cleanup_rate_history


from core.logging_setup import (
    RequestContextMiddleware,
    configure_logging,
    install_exception_hooks,
    log_event,
    purge_old_logs,
)

LOG_DIR = Path(os.getenv("LOG_DIR") or (Path(__file__).parent / "data" / "logs"))
LOG_PATHS = configure_logging(log_dir=LOG_DIR)
logger = logging.getLogger("websearch-agent")
audit_logger = logging.getLogger("websearch-agent.audit")

# Format, redaction, niveau et flag debug sont des preferences persistantes :
# on les reapplique au boot.
try:
    from core.logging_setup import reconfigure_from_settings

    LOG_PATHS = reconfigure_from_settings()
except Exception as exc:  # une config illisible ne doit pas empecher le demarrage
    logger.debug("preferences de logs non appliquees: %s", exc)

_docs_url = "/docs"
_redoc_url = "/redoc"
if ENVIRONMENT == "production" and not _DOCS_PUBLIC:
    _docs_url = None
    _redoc_url = None
    _openapi_url = None
else:
    _openapi_url = "/openapi.json"

from core.version import version as app_version

app = FastAPI(
    title="WebSearch Agent",
    description="Agent de recherche web multi-sources avec interface admin.",
    version=app_version(),
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    openapi_url=_openapi_url,
)

install_exception_hooks(app)

# --- Proxy headers (X-Forwarded-For derriere Nginx) ---
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=["127.0.0.1", "localhost"])

# --- GZip compression ---
app.add_middleware(GZipMiddleware, minimum_size=2048)

# --- CORS ---
# API publique : auth par en-tete (Authorization/X-API-Key), pas par cookie.
# Donc `*` est sur et n'exige pas de credentials (interdit avec `*` par les navigateurs).
_env_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
if not _env_origins:
    if ENVIRONMENT == "production":
        _cors_origins = []
        _cors_credentials = False
    else:
        _cors_origins = ["*"]
        _cors_credentials = False
elif "*" in _env_origins:
    _cors_origins = ["*"]
    _cors_credentials = False
else:
    _cors_origins = _env_origins
    _cors_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type", "Authorization", "X-API-Key", "X-CSRF-Token",
        "X-Request-ID", "Accept",
    ],
    expose_headers=["X-Request-ID", "X-Cache", "Retry-After"],
)

# --- Body size limit (10 KB max, plus pour quelques routes admin) ---
MAX_BODY_SIZE = 10 * 1024
# Un plug-in code (<= 64 Kio de source) arrive en JSON echappe avec son manifeste.
_BODY_LIMITS = {"/admin/code-plugins/install": 512 * 1024}


def _body_limit(path: str) -> int:
    return _BODY_LIMITS.get(path, MAX_BODY_SIZE)


def _too_large() -> JSONResponse:
    return JSONResponse(status_code=413, content={"error": "Request body too large."})


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        limit = _body_limit(request.url.path)
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > limit:
                    return _too_large()
            except (ValueError, TypeError):
                logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "server.py:BodySizeLimitMiddleware"}})
                return JSONResponse(
                    status_code=400,
                    content={"error": "Invalid Content-Length header."},
                )
        elif request.method in ("POST", "PUT", "PATCH"):
            # Pas de Content-Length (chunked) : lecture en flux, coupee des que
            # la limite est depassee (jamais tout le corps en memoire).
            body = bytearray()
            async for chunk in request.stream():
                body += chunk
                if len(body) > limit:
                    return _too_large()
            request._body = bytes(body)
        return await call_next(request)


app.add_middleware(BodySizeLimitMiddleware)


# --- Security headers ---
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "0"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if ENVIRONMENT == "production":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'"
        )
        # HSTS: forcer HTTPS (activer quand TLS est configure en amont)
        if os.getenv("ENABLE_HSTS", "false").lower() == "true":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
    return response


# --- Block API docs in production ---
@app.middleware("http")
async def block_docs_in_production(request: Request, call_next):
    path = request.url.path
    if ENVIRONMENT == "production":
        if path in ("/docs", "/redoc", "/openapi.json"):
            if PUBLIC_DOCS:
                return await call_next(request)
            if not ADMIN_ALLOW_DOCS:
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            # ADMIN_ALLOW_DOCS=true (sans PUBLIC_DOCS): auth admin requise
            token = request.cookies.get("admin_session")
            if not _validate_session(token):
                return JSONResponse(status_code=401, content={"detail": "Non authentifie"})
    return await call_next(request)


# --- Admin auth middleware ---
from routes.auth import (
    ADMIN_API_CHECK,
    ADMIN_API_LOGIN,
    ADMIN_API_LOGIN_INFO,
    ADMIN_API_LOGOUT,
    ADMIN_STATIC_PATHS,
    _validate_session,
)


@app.middleware("http")
async def admin_auth(request: Request, call_next):
    """Protege les routes admin avec authentification."""
    path = request.url.path

    if not path.startswith("/admin"):
        return await call_next(request)

    # Endpoints auth (login/logout/check) — toujours accessibles
    if path in (ADMIN_API_LOGIN, ADMIN_API_LOGOUT, ADMIN_API_CHECK, ADMIN_API_LOGIN_INFO):
        return await call_next(request)

    # Fichiers statiques — toujours accessibles (CSS, JS, images, etc.)
    # Check strict: path == prefix ou path.startswith(prefix + "/")
    if any(path == p or path.startswith(p + "/") for p in ADMIN_STATIC_PATHS):
        return await call_next(request)

    # Racine /admin : sert le dashboard si la session est valide (le controle
    # ci-dessous redirige vers login sinon).

    # Documentation — protégée en production
    if path == "/admin/docs":
        if ENVIRONMENT == "production" and not ADMIN_ALLOW_DOCS:
            return RedirectResponse(url="/guides", status_code=302)
        token = request.cookies.get("admin_session")
        if not _validate_session(token):
            return RedirectResponse(url="/admin/login.html", status_code=302)
        return await call_next(request)

    # Verification session pour toutes les autres routes admin
    token = request.cookies.get("admin_session")
    if not _validate_session(token):
        # Si c'est une page HTML → redirect vers login
        if path.endswith(".html") or path == "/admin":
            return RedirectResponse(url="/admin/login.html", status_code=302)
        # Sinon (API JSON) → retourner 401
        return JSONResponse(status_code=401, content={"detail": "Non authentifie"})

    return await call_next(request)


# --- CSRF protection middleware ---
from routes.auth import generate_csrf_token, validate_csrf_token


@app.middleware("http")
async def csrf_protection(request: Request, call_next):
    """Vérifie le token CSRF sur les routes admin mutantes (POST/PUT/DELETE).
    Après chaque mutation réussie, retourne un nouveau token dans X-CSRF-Token."""
    path = request.url.path
    method = request.method

    # Only check mutating methods on admin routes
    if path.startswith("/admin") and method in ("POST", "PUT", "DELETE"):
        # Exclude login/logout/check (token not yet available or being destroyed)
        if path not in (ADMIN_API_LOGIN, ADMIN_API_LOGOUT, ADMIN_API_CHECK, ADMIN_API_LOGIN_INFO):
            # Exclude static files and non-API routes
            if not any(path == p or path.startswith(p + "/") for p in ADMIN_STATIC_PATHS):
                token = request.cookies.get("admin_session")
                csrf_token = request.headers.get("X-CSRF-Token")
                if not token or not csrf_token or not validate_csrf_token(token, csrf_token):
                    return JSONResponse(status_code=403, content={"detail": "CSRF token invalide"})

    response = await call_next(request)

    # After a successful mutating admin request, issue a fresh CSRF token
    if path.startswith("/admin") and method in ("POST", "PUT", "DELETE"):
        session_token = request.cookies.get("admin_session")
        if session_token:
            new_csrf = generate_csrf_token(session_token)
            response.headers["X-CSRF-Token"] = new_csrf

    return response


app.add_middleware(RequestContextMiddleware)

# --- Montage des routes ---
app.include_router(api_router)
from routes.docs_public import router as docs_public_router
app.include_router(docs_public_router)
# corpus_admin AVANT admin : le routeur admin termine par un catch-all
# /admin/{filename:path} qui intercepterait /admin/api/corpus/*.
app.include_router(corpus_admin_router)
app.include_router(sources_admin_router)
# Proxy premium AVANT les routes locales : si NWS_PREMIUM_URL est défini, il
# prend le pas sur /rag et /deepsearch ; sinon le routeur est vide.
app.include_router(premium_proxy_router)
app.include_router(deepsearch_router)
from routes.activity import router as activity_router
app.include_router(activity_router)
from routes.feedback import router as feedback_router
app.include_router(feedback_router)
app.include_router(code_plugins_router)
app.include_router(admin_router)
app.include_router(oauth_router)
app.include_router(premium_license_router)
app.include_router(rag_router)
app.include_router(chunk_router)
from routes.mcp import router as mcp_router
app.include_router(mcp_router)


# --- Index public de l'API (decouverte pour les apps externes) ---
_API_PREFIXES = ("/search", "/chat", "/threads", "/rag", "/deepsearch", "/feedback", "/health")


@app.get("/api", tags=["meta"], summary="Index public de l'API")
async def api_index():
    """Liste les endpoints publics, sans authentification."""
    schema = app.openapi()
    endpoints = []
    for path, methods in schema.get("paths", {}).items():
        if not path.startswith(_API_PREFIXES) or path.startswith("/admin"):
            continue
        for method, operation in methods.items():
            if method.lower() not in ("get", "post", "delete", "put", "patch"):
                continue
            endpoints.append({
                "path": path,
                "method": method.upper(),
                "summary": operation.get("summary"),
                "tags": operation.get("tags", []),
            })
    endpoints.sort(key=lambda item: (item["path"], item["method"]))
    return {
        "name": app.title,
        "version": app.version,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "health": "/health",
        "auth": "Authorization: Bearer ws_... (ou X-API-Key)",
        "endpoints": endpoints,
    }


# --- Root redirect ---
@app.get("/")
async def root():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/admin/login.html", status_code=302)


@app.get("/admin/")
async def admin_root():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/admin/login.html", status_code=302)


# --- Digital Asset Links (coquille Android TWA) ---
@app.get("/.well-known/assetlinks.json", include_in_schema=False)
async def assetlinks():
    """Statement list pour la Trusted Web Activity.

    Source unique : data/assetlinks.json (volume monte en ecriture), pour
    pouvoir faire tourner l'empreinte de signature sans reconstruire l'image.
    """
    import json
    from fastapi.responses import Response

    path = Path(__file__).resolve().parent / "data" / "assetlinks.json"
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        logger.warning("assetlinks.json absent: %s", path)
        return JSONResponse({"error": "assetlinks not configured"}, status_code=404)
    try:
        json.loads(raw)
    except ValueError:
        logger.error("assetlinks.json invalide: %s", path)
        return JSONResponse({"error": "assetlinks invalid"}, status_code=500)
    return Response(
        content=raw,
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=300"},
    )


# --- Lifecycle events ---
@app.on_event("shutdown")
async def shutdown_event():
    global _cleanup_running
    _cleanup_running = False
    from sources.content_extractor import close_session
    await close_session()
    # Don't close SQLite connections here — background threads may still
    # be writing.  The connections are cleaned up automatically on process exit.


_cleanup_running = True


def _run_sqlite_migrations() -> None:
    """Migrations SQLite historiques (mode Simple uniquement)."""
    # Migration: supprimer les colonnes api_key/client_secret en clair
    try:
        import importlib.util
        _mig_spec = importlib.util.spec_from_file_location(
            "migration_002",
            Path(__file__).parent / "migrations" / "002_drop_plaintext_keys.py",
        )
        _mig_mod = importlib.util.module_from_spec(_mig_spec)
        _mig_spec.loader.exec_module(_mig_mod)
        _mig_mod.migrate_002_drop_plaintext_keys()
        try:
            from migrations import registry as _migrations
            _migrations.mark(2)
        except Exception as _reg_exc:  # silent-ok: registre optionnel
            logger.warning("registre de migrations indisponible: %s", _reg_exc)
    except Exception:
        logger.critical(
            "CRITICAL: database security migration failed. Refusing to start."
        )
        raise SystemExit(1)

    try:
        import importlib.util as _ilu
        _mig3_spec = _ilu.spec_from_file_location(
            "migration_003",
            Path(__file__).parent / "migrations" / "003_client_plan.py",
        )
        _mig3_mod = _ilu.module_from_spec(_mig3_spec)
        _mig3_spec.loader.exec_module(_mig3_mod)
        _mig3_mod.migrate_003_client_plan()
        try:
            from migrations import registry as _migrations
            _migrations.mark(3)
        except Exception as _reg_exc:  # silent-ok: registre optionnel
            logger.warning("registre de migrations indisponible: %s", _reg_exc)
    except Exception as exc:
        logger.error("migration 003 (plan client) echouee: %s", exc)

    # Migrations SQLAlchemy restantes (004 : permissions de plug-ins).
    try:
        from migrations import registry as _migrations

        applied = _migrations.run_pending(start_version=4)
        if applied:
            logger.info("migrations appliquees: %s", applied)
    except Exception as exc:  # silent-ok: ne bloque pas le demarrage
        logger.error("migrations applicatives echouees: %s", exc)


@app.on_event("startup")
async def startup_event():
    """Start background cleanup task."""
    # Garde-fou de déploiement : refuse plusieurs workers sans backends partagés
    # (mode Simple = SQLite + mémoire). Basculez en mode Échelle ou repassez à
    # un seul worker. Voir infra/mode.py.
    from infra.mode import validate as _validate_deployment

    _validate_deployment()

    try:
        from core.doctor import security_warnings

        for warning in security_warnings(Path(__file__).resolve().parent):
            logger.warning("securite: %s", warning)
    except Exception as exc:  # silent-ok: le demarrage ne depend pas de ce controle
        logger.debug("verification des permissions indisponible: %s", exc)
    # Schema : migrations SQLite historiques, puis Alembic (bootstrap inclus),
    # puis filet de securite create_all.
    from infra.db import database_url as _db_url
    from infra.db import init_db as _init_db
    from infra.db import is_sqlite as _is_sqlite

    if _is_sqlite(_db_url()):
        _run_sqlite_migrations()
    else:
        logger.info("migrations SQLite 002/003 ignorees (backend non SQLite)")

    from infra.alembic_runner import run_migrations as _run_alembic

    _run_alembic()
    _init_db()

    try:
        purge_old_logs(log_dir=LOG_DIR)
    except Exception as exc:
        logger.warning("purge des logs impossible: %s", exc)

    # Journal des appels API : purge de la retention au demarrage (en plus du
    # declenchement horaire a l'ecriture).
    try:
        from core import api_calls as _api_calls

        _api_calls.purge_now()
        _api_calls.maybe_backfill()
    except Exception as exc:
        logger.warning("purge du journal d'appels impossible: %s", exc)

    from infra.locks import get_leader_lock

    _leader = get_leader_lock()

    async def _leader_loop(name: str, loop_fn, ttl: int = 60):
        """N'exécute la boucle que sur l'instance leader (no-op en Simple)."""
        if not await _leader.acquire(name, ttl=ttl):
            logger.info("%s: instance non leader, boucle non demarree", name)
            return
        stop = asyncio.Event()

        async def _renew():
            while not stop.is_set():
                await asyncio.sleep(max(1, ttl // 2))
                if not await _leader.renew(name, ttl):
                    break

        renew_task = asyncio.create_task(_renew())
        try:
            await loop_fn()
        finally:
            stop.set()
            renew_task.cancel()
            await _leader.release(name)

    async def _cleanup_loop():
        while _cleanup_running:
            try:
                await asyncio.sleep(60)
                _cleanup_rate_history()
                _cleanup_sessions()
                from core.retention import maybe_run_scheduled

                await asyncio.to_thread(maybe_run_scheduled)
            except Exception as e:
                logger.error("Cleanup error: %s", e)

    asyncio.create_task(_leader_loop("cleanup", _cleanup_loop))
    from core.alerts import run_loop as _alerts_loop
    app.state.alerts_task = asyncio.create_task(_leader_loop("alerts", _alerts_loop))

    # Agregation horaire (active seulement au-dela du seuil de volume).
    from core.activity_rollup import run_loop as _rollup_loop
    app.state.rollup_task = asyncio.create_task(_leader_loop("rollup", _rollup_loop))

    from core.monitoring import start_snapshot_thread
    start_snapshot_thread()
    from core.system_health import start_sampler
    start_sampler()

    # Overlay du corpus : initialise le depot git de la couche modifiable.
    try:
        from sources import corpus_store
        corpus_store.ensure_git()
    except Exception as exc:
        logger.warning("initialisation overlay corpus: %s", exc)

    # Inventaire des sources : trace l'etat attendu au demarrage.
    try:
        import os as _os

        from sources.router import _has_valid_key, _is_tool_disabled
        from sources.registry import REGISTRY

        tools = sorted(REGISTRY)
        active = [
            tool for tool in tools
            if not _is_tool_disabled(tool) and _has_valid_key(tool)
        ]
        disabled = sorted({s.strip() for s in (_os.getenv("DISABLED_SOURCES", "") or "").split(",") if s.strip()})
        log_event(
            logger, "sources.ready", msg="inventaire des sources",
            active=len(active), total=len(tools), disabled=disabled,
        )
    except Exception as exc:
        logger.warning("inventaire des sources indisponible: %s", exc)

    # Prechauffe l'index corpus de facon BLOQUANTE : le service ne sert aucune
    # requete tant que l'index n'est pas pret. Evite la fenetre « corpus vide »
    # apres un restart ou un rebuild (les premieres questions perdaient le corpus).
    try:
        from sources import corpus
        corpus.ensure_index()
        logger.info("index corpus pret (%s chunks)", corpus.status().get("chunks"))
    except Exception as exc:
        logger.warning("prechauffage corpus: %s", exc)


# --- Main ---
if __name__ == "__main__":
    import uvicorn
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "4500"))
    uvicorn.run(app, host=HOST, port=PORT)
