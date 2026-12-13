"""
Socle de journalisation — JSONL structuré, request_id, redaction, rotation.

Principes :
  - un flux JSON par usage (`app`, `access`, `audit`, `corpus`) ;
  - les fichiers texte historiques (`websearch-agent.log`, `audit.log`) restent
    ecrits pour l'interface admin ;
  - tout secret est redige avant ecriture (motifs + noms de champs) ;
  - `request_id` propage par ContextVar depuis le middleware HTTP ;
  - aucune exception non geree ne disparait (hooks FastAPI/asyncio/sys).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import os
import random
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
logger = logging.getLogger("websearch-agent")


request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_BACKUPS = 5
DEFAULT_RETENTION_DAYS = 30

MANAGED_LOGGERS = (
    "websearch-agent",
    "websearch-agent.access",
    "websearch-agent.audit",
    "websearch-agent.corpus",
)

_SECRET_PATTERNS = (
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "***"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "***"),
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "***"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{10,}"), "Bearer ***"),
    (re.compile(r"(?i)sshpass\s+-p\s+\S+"), "sshpass -p ***"),
)

_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

#: Redaction des PII (emails). Les secrets sont toujours masques, quel que
#: soit ce reglage.
_redaction_enabled = True

#: Taux d'echantillonnage des logs INFO/DEBUG (1.0 = tout, 0.0 = rien).
_sampling_rate = 1.0

_SECRET_KEYS = {
    "authorization",
    "cookie",
    "set_cookie",
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "csrf_token",
    "password",
    "passwd",
    "secret",
    "client_secret",
    "api_key",
    "apikey",
    "private_key",
    "pat",
    "totp_secret",
}

_RESERVED = {"ts", "level", "logger", "event", "msg", "request_id", "exc_type", "exc_msg", "stack"}


def redaction_enabled() -> bool:
    return _redaction_enabled


def set_redaction_enabled(enabled: bool) -> None:
    global _redaction_enabled
    _redaction_enabled = bool(enabled)


def redact_text(value: str) -> str:
    text = value if isinstance(value, str) else str(value)
    # Les secrets ne sont jamais desactivables.
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    if _redaction_enabled:
        text = _EMAIL_PATTERN.sub("***", text)
    return text


def _is_secret_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return (
        normalized in _SECRET_KEYS
        or normalized.endswith("_token")
        or normalized.endswith("_secret")
    )


def redact_value(key: str, value: Any) -> Any:
    if _is_secret_key(key):
        return "***"
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {k: redact_value(k, v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(key, item) for item in value]
    return value


def set_sampling_rate(rate: float) -> None:
    global _sampling_rate
    _sampling_rate = max(0.0, min(float(rate), 1.0))


class SamplingFilter(logging.Filter):
    """Echantillonne INFO/DEBUG sans jamais perdre WARNING et au-dela."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        if _sampling_rate >= 1.0:
            return True
        if _sampling_rate <= 0.0:
            return False
        decision = getattr(record, "_nws_sampled", None)
        if decision is None:
            decision = random.random() < _sampling_rate
            record._nws_sampled = decision
        return bool(decision)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", "-"),
            "msg": redact_text(record.getMessage()),
            "request_id": request_id_var.get(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                if key in _RESERVED:
                    continue
                payload.setdefault(key, redact_value(key, value))
        if record.exc_info:
            exc_type, exc_value, _ = record.exc_info
            payload["exc_type"] = exc_type.__name__ if exc_type else ""
            payload["exc_msg"] = redact_text(str(exc_value))[:1000] if exc_value else ""
            stack = self.formatException(record.exc_info)
            payload["stack"] = redact_text(stack)[:8000]
        return json.dumps(payload, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event = getattr(record, "event", "-")
        line = super().format(record)
        if event and event != "-":
            line = "%s [%s]" % (line, event)
        return redact_text(line)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


def log_event(
    logger: logging.Logger,
    event: str,
    level: int = logging.INFO,
    msg: str = "",
    **fields: Any,
) -> None:
    exc_info = fields.pop("exc_info", None)
    stack_info = fields.pop("stack_info", None)
    logger.log(
        level,
        msg,
        exc_info=exc_info,
        stack_info=stack_info,
        extra={"event": event, "fields": fields},
    )


def _rotating(path: Path, formatter: logging.Formatter, level: int) -> RotatingFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        str(path),
        maxBytes=int(os.getenv("LOG_MAX_BYTES", DEFAULT_MAX_BYTES)),
        backupCount=int(os.getenv("LOG_BACKUPS", DEFAULT_BACKUPS)),
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    # Le filtrage par niveau est fait par les loggers (un logger enfant en
    # DEBUG doit pouvoir ecrire malgre un parent en INFO).
    handler.setLevel(logging.NOTSET)
    handler.addFilter(RequestIdFilter())
    handler.addFilter(SamplingFilter())
    return handler


def _active_files() -> set[str]:
    active: set[str] = set()
    for name in MANAGED_LOGGERS:
        for handler in logging.getLogger(name).handlers:
            if isinstance(handler, logging.FileHandler):
                active.add(str(Path(handler.baseFilename).resolve()))
    return active


def purge_old_logs(log_dir: Path | str | None = None, days: int | None = None) -> int:
    directory = Path(log_dir or os.getenv("LOG_DIR", Path(__file__).parent.parent / "data" / "logs"))
    retention = int(days if days is not None else os.getenv("LOG_RETENTION_DAYS", DEFAULT_RETENTION_DAYS))
    cutoff = time.time() - retention * 86400
    active = _active_files()
    removed = 0
    if directory.is_dir():
        for path in directory.glob("*"):
            if not path.is_file():
                continue
            if str(path.resolve()) in active:
                continue  # le flux courant est gere par la rotation
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "core/logging_setup.py:201"}})
                continue
    return removed


def _setting(section: str, key: str, default=None):
    try:
        from core.settings import _get_setting

        return _get_setting(section, key, default)
    except Exception:  # silent-ok: une config illisible ne casse pas les logs
        return default


def configure_logging(
    log_dir: Path | str | None = None,
    level: str | int | None = None,
    module_levels: dict[str, str] | None = None,
    json_mode: bool | None = None,
    console: bool | None = None,
    force: bool = True,
    log_format: str | None = None,
    redaction: bool | None = None,
    debug: bool | None = None,
    sampling: float | None = None,
) -> dict[str, str]:
    """Configure les flux de logs et retourne les chemins ecrits.

    ``log_format`` : ``json`` (defaut) active les flux JSONL applicatifs ;
    ``text`` les desactive (l'audit reste toujours structure). ``redaction``
    controle uniquement les PII : les secrets sont toujours masques.
    """
    directory = Path(log_dir or os.getenv("LOG_DIR", Path(__file__).parent.parent / "data" / "logs"))
    directory.mkdir(parents=True, exist_ok=True)
    base_dir = directory.parent
    setting_format = str(_setting("developer", "log_format", "json") or "json").lower()
    format_mode = str(log_format or setting_format).lower()
    if format_mode not in ("json", "text"):
        format_mode = "json"
    json_enabled = bool(json_mode) if json_mode is not None else format_mode == "json"
    redaction_on = (
        bool(redaction)
        if redaction is not None
        else bool(_setting("developer", "log_redaction", True))
    )
    set_redaction_enabled(redaction_on)
    if sampling is not None:
        sampling_value = float(sampling)
    else:
        raw_sampling = _setting("developer", "log_sampling", 100)
        sampling_value = (100.0 if raw_sampling is None else float(raw_sampling)) / 100.0
    set_sampling_rate(sampling_value)
    if debug is None:
        from core import features

        debug = features.debug()
    console_enabled = bool(console) if console is not None else os.getenv("LOG_CONSOLE", "false").lower() in ("1", "true", "yes")
    root_level = "DEBUG" if debug else (level if level is not None else os.getenv("LOG_LEVEL", "INFO"))

    paths = {
        "app": str(directory / "app.jsonl"),
        "access": str(directory / "access.jsonl"),
        "audit": str(directory / "audit.jsonl"),
        "corpus": str(directory / "corpus.jsonl"),
        "legacy_app": str(base_dir / "websearch-agent.log"),
        "legacy_audit": str(base_dir / "audit.log"),
    }

    json_formatter = JsonFormatter()
    text_formatter = TextFormatter("%(asctime)s [%(levelname)s] %(message)s")

    if force:
        for name in MANAGED_LOGGERS:
            logger = logging.getLogger(name)
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)
            logger.propagate = False

    app_logger = logging.getLogger("websearch-agent")
    root_logger = logging.getLogger()
    root_logger.setLevel(root_level if isinstance(root_level, int) else str(root_level).upper())
    app_logger.setLevel(root_level if isinstance(root_level, int) else str(root_level).upper())
    app_logger.propagate = False
    if console_enabled:
        stream = logging.StreamHandler()
        stream.setFormatter(text_formatter)
        stream.addFilter(RequestIdFilter())
        app_logger.addHandler(stream)
    app_logger.addHandler(_rotating(Path(paths["legacy_app"]), text_formatter, app_logger.level))
    if json_enabled:
        app_logger.addHandler(_rotating(Path(paths["app"]), json_formatter, app_logger.level))

    audit_logger = logging.getLogger("websearch-agent.audit")
    audit_logger.setLevel(logging.WARNING)
    audit_logger.propagate = False
    audit_logger.addHandler(_rotating(Path(paths["legacy_audit"]), text_formatter, logging.WARNING))
    # L'audit reste structure meme en mode texte.
    audit_logger.addHandler(_rotating(Path(paths["audit"]), json_formatter, logging.WARNING))

    for name, filename in (("websearch-agent.access", "access"), ("websearch-agent.corpus", "corpus")):
        child = logging.getLogger(name)
        child.setLevel(logging.NOTSET)
        child.propagate = False
        if json_enabled:
            child.addHandler(_rotating(Path(paths[filename]), json_formatter, logging.NOTSET))

    levels = module_levels or {}
    env_levels = os.getenv("LOG_LEVELS", "")
    if env_levels:
        for item in env_levels.split(","):
            if ":" in item:
                mod, value = item.split(":", 1)
                levels.setdefault(mod.strip(), value.strip())
    for module, value in levels.items():
        logging.getLogger(module).setLevel(value.upper() if isinstance(value, str) else value)

    return paths


def install_exception_hooks(app: Any) -> None:
    """Toute erreur non gérée finit en log `error` avec stack."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    logger = logging.getLogger("websearch-agent")

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        route = getattr(request.scope.get("route"), "path", request.url.path)
        log_event(
            logger,
            "http.request.error",
            level=logging.ERROR,
            msg="exception non geree",
            route=route,
            method=request.method,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        return JSONResponse(status_code=500, content={"detail": "Erreur interne"})

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.error(
            "exception non geree",
            exc_info=(exc_type, exc_value, exc_tb),
            extra={"event": "process.exception", "fields": {}},
        )

    sys.excepthook = _sys_hook

    import threading

    def _thread_hook(args):
        logger.error(
            "exception non geree (thread)",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            extra={"event": "thread.exception", "fields": {"thread": getattr(args.thread, "name", "")}},
        )

    threading.excepthook = _thread_hook

    try:
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()

        def _async_handler(loop, context):
            exc = context.get("exception")
            log_event(
                logger,
                "asyncio.exception",
                level=logging.ERROR,
                msg=context.get("message", "exception asyncio"),
                exc_info=(type(exc), exc, exc.__traceback__) if exc else None,
            )
            if previous:
                previous(loop, context)

        loop.set_exception_handler(_async_handler)
    except RuntimeError:  # silent-ok: pas de boucle asyncio active (script synchrone)
        pass


class RequestContextMiddleware:
    """Middleware ASGI minimal : request_id, acces structure, header de reponse."""

    def __init__(self, app: Any):
        self.app = app
        self.logger = logging.getLogger("websearch-agent.access")

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        provided = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = provided if re.fullmatch(r"[A-Za-z0-9._-]{8,64}", provided or "") else uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        from core import api_calls as _ac
        ctx = _ac.new_ctx()
        ctx_token = _ac.call_ctx_var.set(ctx)
        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_wrapper(message):
            if message.get("type") == "http.response.start":
                status_holder["status"] = message.get("status", 500)
                headers_list = message.setdefault("headers", [])
                headers_list.append((b"x-request-id", request_id.encode("latin-1")))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as _exc:
            ctx["error"] = type(_exc).__name__
            log_event(
                self.logger,
                "http.request.error",
                level=logging.ERROR,
                msg="exception pendant la requete",
                method=scope.get("method"),
                path=scope.get("path"),
                exc_info=True,
            )
            raise
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or scope.get("path", "")
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            fields: dict[str, Any] = {
                "method": scope.get("method"),
                "route": path,
                "status": status_holder["status"],
                "duration_ms": duration_ms,
            }
            client = scope.get("client")
            if client:
                fields["client"] = client[0]
            if os.getenv("LOG_QUERIES", "false").lower() in ("1", "true", "yes"):
                fields["query"] = scope.get("query_string", b"").decode("latin-1")
            log_event(
                self.logger,
                "http.request.end",
                level=logging.DEBUG if path in ("/health",) else logging.INFO,
                msg="requete servie",
                **fields,
            )
            try:
                _ac.record_http(scope, request_id, ctx, status_holder["status"], duration_ms)
            except Exception:
                logger.debug("metriques http indisponibles", exc_info=True)
            _ac.call_ctx_var.reset(ctx_token)
            request_id_var.reset(token)


def reconfigure_from_settings() -> dict[str, str]:
    """Reapplique format, redaction, niveau et flag debug sans redemarrage."""
    level = _setting("developer", "log_level", "INFO")
    return configure_logging(level=level, force=True)
