"""
Modeles LLM — pool, selection aleatoire, clients OpenAI.
Extrait de agent.py lors du refactoring.
"""

import logging
import os
import random
import threading
import time

from openai import AsyncOpenAI, OpenAI

from core.secrets import get_secret
from core.settings import _get_setting

logger = logging.getLogger("websearch-agent.models")

# ============================================================================
# CONFIG — provider et pool de modeles
# ============================================================================

PROVIDER = os.getenv("PROVIDER", "openrouter")

PROVIDER_CONFIG: dict[str, dict[str, str]] = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_env": "OPENROUTER_API_KEY",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "api_key_env": "GROQ_API_KEY",
    },
    "nim": {
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_key_env": "NIM_API_KEY",
    },
    "cetas": {
        "base_url": "",
        "api_key_env": "FREELLM_API_KEY",
    },
}

_FAST_PATH_TOOL_TIMEOUT = 5.0
_SYNTHESIS_TIMEOUT = 6.0

# Pool de modeles — 3 tiers + special, selectionnes par complexite de la requete.
# IDs verifies le 2026-11-21 sur le catalogue OpenRouter : generation 2026
# (hy4, ling 3.1, minimax m3.1, gpt-6-luna, haiku 5.5, nex-n2.6…), outils
# supportes, prix bas. Les anciens ling-2.6 / granite / laguna / mimo-v2 /
# step-3.5 n'existent plus dans le catalogue.
MODEL_POOL: list[dict] = [
    # Tier 1 : Rapide (ultra-economiques, infERENCE tres rapide) —requete simple
    {"model": "tencent/hy4-flash",                   "timeout": 8.0,  "weight": 4, "tier": 1},
    {"model": "inclusionai/ling-3.1-flash",          "timeout": 8.0,  "weight": 4, "tier": 1},
    {"model": "minimax/minimax-m3.1-flash",          "timeout": 8.0,  "weight": 3, "tier": 1},

    # Tier 2 : Standard (bon equilibre performance/prix) —requete moyenne
    {"model": "deepseek/deepseek-v4.1-flash-1017",   "timeout": 10.0, "weight": 4, "tier": 2},
    {"model": "openai/gpt-6-luna",                   "timeout": 10.0, "weight": 4, "tier": 2},
    {"model": "anthropic/claude-haiku-5.5",          "timeout": 10.0, "weight": 3, "tier": 2},
    {"model": "upstage/solar-mini4",                 "timeout": 10.0, "weight": 3, "tier": 2},

    # Tier 3 : Elite (plus puissants) —requete complexe
    {"model": "nex-agi/nex-n2.6",                    "timeout": 12.0, "weight": 5, "tier": 3},
    {"model": "thinkingmachines/inkling-2-mini",     "timeout": 12.0, "weight": 4, "tier": 3},
    {"model": "meta/muse-ember",                     "timeout": 12.0, "weight": 3, "tier": 3},

    # Special : Le plus puissant —requete tres complexe
    {"model": "nex-agi/nex-n2.6",                    "timeout": 15.0, "weight": 5, "tier": "special"},
]


# ============================================================================
# DISJONCTEUR D'AUTHENTIFICATION
# ============================================================================
# Un provider qui repond 401 (cle invalide, compte ferme) est saute pendant
# _AUTH_BLOCK_SECONDS au lieu d'etre retente a chaque requete : sans ca, un
# provider mort ajoute un aller-retour et une erreur par tour (constat du
# 2026-11-19 : 10 x « 401 User not found » sur trois modeles de secours).

_AUTH_BLOCK_SECONDS = float(os.getenv("PROVIDER_AUTH_BLOCK_SECONDS", "600"))
_blocked_until: dict[str, float] = {}
_block_lock = threading.Lock()


def provider_name(provider: str | None) -> str:
    """Nom normalise du provider effectif (None = PROVIDER global)."""
    name = (provider or PROVIDER or "").strip().lower()
    return name or "default"


def provider_block_remaining(provider: str | None) -> float:
    """Secondes restantes de blocage (0 = provider disponible)."""
    name = provider_name(provider)
    now = time.time()
    with _block_lock:
        until = _blocked_until.get(name, 0.0)
        if until <= now:
            _blocked_until.pop(name, None)
            return 0.0
        return round(until - now, 1)


def block_provider(provider: str | None, reason: str = "") -> float:
    """Desactive un provider apres une erreur d'authentification."""
    name = provider_name(provider)
    with _block_lock:
        _blocked_until[name] = time.time() + _AUTH_BLOCK_SECONDS
    logger.warning(
        "provider %s desactive %ds (auth: %s)",
        name,
        int(_AUTH_BLOCK_SECONDS),
        (reason or "-")[:120],
    )
    return _AUTH_BLOCK_SECONDS


def reset_provider_blocks() -> None:
    """Vide le disjoncteur (tests, rotation de cle)."""
    with _block_lock:
        _blocked_until.clear()


def _get_tool_timeout() -> float:
    return _get_setting("models", "tool_timeout", _FAST_PATH_TOOL_TIMEOUT)


def _get_synthesis_timeout() -> float:
    return _get_setting("models", "synthesis_timeout", _SYNTHESIS_TIMEOUT)


def _get_max_tokens_tool() -> int:
    return _get_setting("models", "max_tokens_tool_selection", 300)


def _get_max_tokens_synthesis() -> int:
    return _get_setting("models", "max_tokens_synthesis", 500)


def _get_reasoning_headroom() -> int:
    """Marge de tokens accordee aux modeles qui raisonnent."""
    return int(_get_setting("models", "reasoning_headroom", 1200))


def completion_budget(base: int, model_id: str | None) -> int:
    """Budget de completion reel pour un modele donne.

    Un modele qui raisonne consomme sa reflexion dans le meme budget que la
    reponse : avec 300 tokens, deepseek-v4.1-flash part entierement en
    raisonnement et rend un contenu vide (`finish_reason=length`). On ajoute
    donc une marge, sans jamais reduire le budget demande.
    """
    try:
        from core.model_catalog import resolve

        if resolve(model_id or "").get("reasoning"):
            return max(base, base + max(0, _get_reasoning_headroom()))
    except Exception as exc:  # catalogue indisponible : on garde le budget nu
        logger.debug("marge de raisonnement indisponible: %s", exc)
    return base


def _get_search_speed_config() -> dict:
    """Retourne la config basée sur search_speed (fast/normal/deep)."""
    speed = _get_setting("ai", "search_speed", "normal")
    configs = {
        "fast": {"model_count": 1, "timeout_multiplier": 0.7},
        "normal": {"model_count": 2, "timeout_multiplier": 1.0},
        "deep": {"model_count": 3, "timeout_multiplier": 1.5},
    }
    return configs.get(speed, configs["normal"])


# ============================================================================
# SELECTION PAR TIER — basee sur la complexite de la requete
# ============================================================================

def _pick_random_models(count: int = 3, tier: int = None) -> list[dict]:
    """Selectionne des modeles aleatoirement avec poids, filtre par tier.

    - tier=None : melange de tous les tiers (fallback)
    - tier=1,2,3 : modeles du tier specifie
    - tier="special" : uniquement le special
    """
    if tier is not None:
        pool = [m for m in MODEL_POOL if m["tier"] == tier]
    else:
        pool = list(MODEL_POOL)

    if not pool:
        pool = list(MODEL_POOL)  # Fallback sur tout le pool

    # Déduplique par nom de modèle : le pool peut contenir plusieurs entrées
    # pointant vers le même modèle. Sans cela, la boucle bornée peut renvoyer
    # moins que `count` (sélection aléatoire instable).
    by_name: dict[str, dict] = {}
    for model in pool:
        by_name.setdefault(model["model"], model)
    pool = list(by_name.values())

    if not pool:
        return []

    selected: list[dict] = []
    for _ in range(min(count, len(pool))):
        weights = [m["weight"] for m in pool]
        chosen = random.choices(pool, weights=weights, k=1)[0]
        selected.append(chosen)
        pool = [m for m in pool if m["model"] != chosen["model"]]
    return selected


# ============================================================================
# CLIENT SINGLETON — connection pooling agressif
# ============================================================================

_clients: dict[str, tuple[OpenAI, float]] = {}
_async_clients: dict[str, tuple[AsyncOpenAI, float]] = {}
_client_lock = threading.Lock()
_CLIENT_TTL = 3600  # Recreate clients every hour


def _get_client(model: str, timeout: float = 30.0, provider: str = None) -> OpenAI:
    """Cree ou reutilise un client OpenAI pour un model/provider donne."""
    provider = provider or PROVIDER
    cache_key = f"{provider}:{model}"
    now = time.time()
    with _client_lock:
        if cache_key in _clients:
            client, created_at = _clients[cache_key]
            if now - created_at < _CLIENT_TTL:
                return client
        provider_cfg = PROVIDER_CONFIG.get(provider, PROVIDER_CONFIG[PROVIDER])
        api_key = get_secret(provider_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"Variable {provider_cfg['api_key_env']} non definie.")
        base_url = provider_cfg["base_url"]
        if provider == "cetas":
            base_url = os.getenv("CETAS_URL", "").strip()
            if not base_url:
                raise RuntimeError("CETAS_URL non definie.")
        client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            max_retries=0,
        )
        _clients[cache_key] = (client, now)
        if len(_clients) > 20:
            oldest_key = min(_clients, key=lambda k: _clients[k][1])
            del _clients[oldest_key]
        return client


def _get_async_client(model: str, timeout: float = 30.0, provider: str = None) -> AsyncOpenAI:
    """Cree ou reutilise un client AsyncOpenAI pour un model/provider donne."""
    provider = provider or PROVIDER
    cache_key = f"{provider}:{model}"
    now = time.time()
    with _client_lock:
        if cache_key in _async_clients:
            client, created_at = _async_clients[cache_key]
            if now - created_at < _CLIENT_TTL:
                return client
        provider_cfg = PROVIDER_CONFIG.get(provider, PROVIDER_CONFIG[PROVIDER])
        api_key = get_secret(provider_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"Variable {provider_cfg['api_key_env']} non definie.")
        base_url = provider_cfg["base_url"]
        if provider == "cetas":
            base_url = os.getenv("CETAS_URL", "").strip()
            if not base_url:
                raise RuntimeError("CETAS_URL non definie.")
        client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            max_retries=0,
        )
        _async_clients[cache_key] = (client, now)
        if len(_async_clients) > 20:
            oldest_key = min(_async_clients, key=lambda k: _async_clients[k][1])
            del _async_clients[oldest_key]
        return client
