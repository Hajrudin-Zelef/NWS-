"""Test reel d'un modele LLM depuis l'administration.

Un seul appel court (`max_tokens` faible), sans outils. Le resultat contient la
latence, l'usage et le cout estime. Aucun prompt complet ni secret n'est
journalise.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from core import model_catalog

logger = logging.getLogger("websearch-agent.models")

TEST_PROMPT = "Reponds uniquement par: OK"
TEST_MAX_TOKENS = 8
DEFAULT_TEST_TIMEOUT = 15.0


def client_for(meta: dict, timeout: float):
    """Client async adapte au provider du modele (OpenCode, LiteLLM, natif)."""
    provider = meta.get("provider")
    if provider in ("go", "zen"):
        from core.opencode import client_for as opencode_client

        return opencode_client(f"{provider}:{meta['id']}", timeout)
    if provider == "litellm":
        from core.litellm_client import client_for as litellm_client

        return litellm_client(meta["id"], timeout)
    from core.models import _get_async_client

    return _get_async_client(meta["id"], timeout=timeout, provider=provider)


async def _run_completion(meta: dict, timeout: float) -> Any:
    client = client_for(meta, timeout)
    return await client.chat.completions.create(
        model=meta["id"],
        messages=[{"role": "user", "content": TEST_PROMPT}],
        max_tokens=TEST_MAX_TOKENS,
        temperature=0,
    )


def _usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
    completion = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
    return prompt, completion


def _content(response: Any) -> str:
    try:
        choices = getattr(response, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        return str(getattr(message, "content", "") or "")[:120]
    except (IndexError, AttributeError, TypeError):  # silent-ok: reponse sans contenu
        return ""


def _cost(meta: dict, prompt_tokens: int, completion_tokens: int) -> float | None:
    try:
        has_price = meta.get("input_price") is not None or meta.get("output_price") is not None
        if has_price:
            price_in = float(meta.get("input_price") or 0.0)
            price_out = float(meta.get("output_price") or 0.0)
            value = (prompt_tokens * price_in + completion_tokens * price_out) / 1_000_000
            return round(value, 6)
    except (TypeError, ValueError):  # silent-ok: prix catalogue invalide
        pass
    return model_catalog.estimate_cost(meta.get("id"), prompt_tokens, completion_tokens)


def _error_message(exc: Exception) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return "Delai depasse."
    text = str(exc).strip() or type(exc).__name__
    return text[:200]


async def test_model(meta: dict, timeout: float = DEFAULT_TEST_TIMEOUT) -> dict:
    """Teste un modele (meta catalogue) et retourne un resultat structure."""
    meta = dict(meta)
    display_id = meta.get("id")
    provider = meta.get("provider")
    # Les ids statiques sont prefixes (cetas:auto, groq:openai/...) : l'API
    # attend l'id sans le prefixe NWS.
    prefix = f"{provider}:" if provider else ""
    if prefix and str(meta.get("id", "")).startswith(prefix):
        meta["id"] = str(meta["id"])[len(prefix):]

    started = time.perf_counter()
    try:
        response = await asyncio.wait_for(_run_completion(meta, timeout), timeout=timeout)
    except Exception as exc:  # le detail est renvoye a l'admin, jamais un secret
        logger.warning("test modele %s echoue: %s", meta.get("id"), type(exc).__name__)
        return {
            "ok": False,
            "model": display_id,
            "provider": meta.get("provider"),
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "message": _error_message(exc),
        }

    prompt_tokens, completion_tokens = _usage(response)
    logger.info(
        "test modele %s via %s: ok en %d ms",
        meta.get("id"),
        meta.get("provider"),
        round((time.perf_counter() - started) * 1000),
    )
    return {
        "ok": True,
        "model": display_id,
        "provider": meta.get("provider"),
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": _cost(meta, prompt_tokens, completion_tokens),
        "preview": _content(response),
        "message": "Modele operationnel.",
    }
