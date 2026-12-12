"""
Catalogue des modeles OpenCode (Zen + Go).

Fusionne les deux catalogues OpenAI-compatibles, calcule un tier a partir du
prix, marque les modeles gratuits comme indisponibles hors OpenCode (constat
mesure : 429/403) et met le resultat en cache 6 h.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path

import requests

from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.model_catalog")

PROVIDERS = {
    "zen": "https://opencode.ai/inference/openai/v1",
    "go": "https://opencode.ai/inference/go/openai/v1",
}
LIST_URLS = {
    "zen": "https://opencode.ai/inference/v1/models",
    "go": "https://opencode.ai/inference/go/v1/models",
}
_REPO = Path(__file__).resolve().parent.parent
CACHE_PATH = Path(os.getenv("MODELS_CACHE_PATH", str(_REPO / "data" / "models_catalog.json")))
TTL = 6 * 3600
DEFAULT_MODEL = "deepseek-v4.1-flash"
DEFAULT_PROVIDER = "go"
MAX_OUTPUT_PRICE = 1.20  # $/1M : au-dela, le modele est ecarte du catalogue

# Modeles hors catalogue OpenCode (routage natif ou LiteLLM).
def _static(model_id: str, name: str, provider: str, tier: str = "eco",
            context: int = 128_000, reason: str = "") -> dict:
    return {
        "id": model_id,
        "name": name,
        "provider": provider,
        "tier": tier,
        "context": context,
        "input_price": 0.0,
        "output_price": 0.0,
        "tools": True,
        "available": True,
        "reason": reason,
        "reasoning": False,
        "reasoning_mode": None,
    }


STATIC_MODELS: list[dict] = [
    _static("litellm:custom", "LiteLLM (modele personnalise)", "litellm", "standard"),
    # Mistral via LiteLLM
    _static("litellm:mistral/mistral-large-latest", "Mistral Large 4", "litellm", "standard", 1_000_000),
    _static("litellm:mistral/mistral-small-latest", "Mistral Small 4", "litellm", "eco"),
    _static("litellm:mistral/codestral-latest", "Codestral", "litellm", "standard", 256_000),
    _static("litellm:mistral/devstral-latest", "Devstral", "litellm", "standard"),
    # Groq
    _static("groq:openai/gpt-oss-120b", "Groq - GPT-OSS 120B", "groq", "eco", 131_072),
    _static("groq:openai/gpt-oss-20b", "Groq - GPT-OSS 20B", "groq", "eco", 131_072),
    _static("groq:qwen/qwen3.8-27b", "Groq - Qwen 3.8 27B (preview)", "groq", "eco", 131_072, "preview"),
    # NVIDIA NIM — free endpoint, modeles legers
    _static("nim:nvidia/nemotron-3.5-bolt-e4b", "NIM - Nemotron 3.5 Bolt E4B", "nim", "eco"),
    _static("nim:nvidia/nemotron-3.5-lightning-30b-a3b", "NIM - Nemotron 3.5 Lightning 30B", "nim", "eco"),
    _static("nim:openai/gpt-oss-20b", "NIM - GPT-OSS 20B", "nim", "eco"),
    _static("nim:google/gemma-4-31b-it", "NIM - Gemma 4 31B", "nim", "eco"),
    _static("nim:meta/muse-glimmer-30b", "NIM - Muse Glimmer 30B", "nim", "eco"),
    _static("nim:poolside/laguna-xs-2.1", "NIM - Laguna XS 2.1 (code)", "nim", "eco"),
    _static("nim:minimaxai/minimax-m3.1-flash", "NIM - MiniMax M3.1 Flash", "nim", "eco"),
]


def _price(model: dict) -> tuple[float, float]:
    text = (model.get("cost") or {}).get("text") or {}
    return (
        float((text.get("input") or {}).get("price") or 0.0),
        float((text.get("output") or {}).get("price") or 0.0),
    )


def tier_for(input_price: float, output_price: float) -> str:
    if input_price <= 0 and output_price <= 0:
        return "free"
    if input_price <= 0.20:
        return "eco"
    if input_price <= 1.50:
        return "standard"
    return "high"


def _reasoning_mode(raw: dict) -> str | None:
    cap = (raw.get("capabilities") or {}).get("reasoning") or {}
    if not cap.get("supported"):
        return None
    efforts = cap.get("efforts") or cap.get("effort") or []
    if isinstance(efforts, str):
        efforts = [efforts]
    if "none" in efforts:
        return "none"
    if "minimal" in efforts:
        return "minimal"
    return "low"


def _normalize(provider: str, raw: dict) -> dict:
    cin, cout = _price(raw)
    tier = tier_for(cin, cout)
    return {
        "id": raw.get("id", ""),
        "name": raw.get("name") or raw.get("id", ""),
        "provider": provider,
        "tier": tier,
        "context": (raw.get("limit") or {}).get("context"),
        "input_price": cin,
        "output_price": cout,
        "tools": bool(((raw.get("capabilities") or {}).get("tools") or {}).get("supported")),
        "available": tier != "free",
        "reason": "gratuit refuse hors OpenCode" if tier == "free" else "",
        "reasoning": _reasoning_mode(raw) is not None,
        "reasoning_mode": _reasoning_mode(raw),
    }


def refresh(timeout: float = 20.0) -> dict:
    key = get_secret("OPENCODE_API_KEY")
    if not key:
        raise RuntimeError("OPENCODE_API_KEY absente")
    models: list[dict] = []
    for provider, url in LIST_URLS.items():
        resp = requests.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
        resp.raise_for_status()
        for raw in resp.json().get("data", []):
            if raw.get("type", "chat") != "chat":
                continue
            item = _normalize(provider, raw)
            if item["output_price"] > MAX_OUTPUT_PRICE:
                continue
            models.append(item)
    payload = {"fetched_at": time.time(), "models": models}
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(CACHE_PATH.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, CACHE_PATH)
    logger.info("catalogue modeles: %d modeles", len(models))
    return payload


def _fallback_model() -> dict:
    """Modele par defaut, sans catalogue ni cle (premiere installation)."""
    return {
        "id": DEFAULT_MODEL,
        "name": DEFAULT_MODEL,
        "provider": DEFAULT_PROVIDER,
        "tier": "eco",
        "context": 1_000_000,
        "input_price": 0.0,
        "output_price": 0.0,
        "tools": True,
        "available": True,
        "reason": "",
        "reasoning": False,
        "reasoning_mode": None,
    }


def _fallback_payload() -> dict:
    return {"fetched_at": 0, "models": [_fallback_model()], "fallback": True}


def load() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.info("catalogue modeles absent, rafraichissement")
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("catalogue illisible, rafraichissement: %s", exc)
    try:
        return refresh()
    except Exception as exc:
        logger.warning("catalogue indisponible (%s), repli sur le modele par defaut", exc)
        return _fallback_payload()


def _merge_static(items: list[dict]) -> list[dict]:
    merged = {item["id"]: item for item in items}
    for item in STATIC_MODELS:
        merged.setdefault(item["id"], item)
    return list(merged.values())


def models(ensure_fresh: bool = True) -> list[dict]:
    payload = load()
    if ensure_fresh and time.time() - payload.get("fetched_at", 0) > TTL:
        if payload.get("fallback") and not get_secret("OPENCODE_API_KEY"):
            return _merge_static(payload.get("models", []))
        try:
            payload = refresh()
        except Exception as exc:
            logger.warning("rafraichissement catalogue echoue, cache conserve: %s", exc)
    return _merge_static(payload.get("models", []))


def find(model_id: str, provider: str | None = None) -> dict | None:
    for item in models():
        if item["id"] == model_id and (provider is None or item["provider"] == provider):
            return item
    return None


def resolve(model_id: str | None) -> dict:
    """Modele + provider a utiliser (defaut: Go deepseek-v4.1-flash)."""
    if not model_id:
        found = find(DEFAULT_MODEL, DEFAULT_PROVIDER) or find(DEFAULT_MODEL)
        return found or {"id": DEFAULT_MODEL, "provider": DEFAULT_PROVIDER, "tier": "eco", "context": 1_000_000}
    if ":" in model_id:
        provider, _, bare = model_id.partition(":")
        found = find(bare, provider)
        if found:
            return found
        return {"id": bare, "provider": provider, "tier": "eco", "context": 1_000_000}
    found = find(model_id, DEFAULT_PROVIDER) or find(model_id)
    return found or {"id": model_id, "provider": DEFAULT_PROVIDER, "tier": "eco", "context": 1_000_000}


_PRICE_MAP: dict = {"at": 0.0, "map": {}}


def estimate_cost(model, prompt_tokens, completion_tokens):
    """Cout estime en USD (tokens x prix catalogue $/1M). None si modele inconnu."""
    try:
        now = time.time()
        if now - _PRICE_MAP["at"] > 300:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            _PRICE_MAP["map"] = {
                m["id"]: (m.get("input_price") or 0.0, m.get("output_price") or 0.0)
                for m in data.get("models", [])
            }
            _PRICE_MAP["at"] = now
        pin, pout = _PRICE_MAP["map"].get(model, (None, None))
        if pin is None:
            return None
        return round(((prompt_tokens or 0) * pin + (completion_tokens or 0) * pout) / 1_000_000, 6)
    except (OSError, ValueError, KeyError, TypeError):  # silent-ok: catalogue indisponible, cout non estime
        return None
