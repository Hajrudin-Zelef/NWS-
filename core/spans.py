"""Etapes chronometrees d'un appel HTTP (waterfall) : routage, sources, LLM, synthese."""
from __future__ import annotations

import contextlib
import contextvars
import logging
import time

logger = logging.getLogger("websearch-agent.spans")


def add(name: str, kind: str, start_ts: float, dur_ms: float, ok: bool = True, detail: str | None = None) -> None:
    """Ajoute une etape a l'appel en cours (sans effet hors requete)."""
    try:
        from core.api_calls import call_ctx_var
        ctx = call_ctx_var.get()
        if ctx is None:
            return
        ctx.setdefault("spans", []).append({
            "name": str(name)[:80], "kind": kind, "start": start_ts,
            "dur_ms": round(float(dur_ms), 1), "ok": 1 if ok else 0,
            "detail": str(detail)[:200] if detail else None,
        })
    except Exception:
        logger.debug("span non enregistre", exc_info=True)


@contextlib.contextmanager
def span(name: str, kind: str, detail: str | None = None):
    t0 = time.time()
    ok = True
    try:
        yield
    except BaseException:
        ok = False
        raise
    finally:
        add(name, kind, t0, (time.time() - t0) * 1000, ok, detail)


def submit_with_ctx(executor, fn, *args, **kwargs):
    """executor.submit en propageant le contexte (les threads du pool ne l'heritent pas)."""
    return executor.submit(contextvars.copy_context().run, fn, *args, **kwargs)
