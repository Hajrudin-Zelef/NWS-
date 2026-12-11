"""
Client OpenCode (Zen / Go), compatible OpenAI.

Chaque requete porte l'en-tete `x-opencode-session` (identifiant stable par
client+thread), exige par l'API pour router efficacement. La cle est lue via le
resolveur de secrets.
"""

from __future__ import annotations

import logging
import uuid

from openai import AsyncOpenAI

from core.model_catalog import DEFAULT_MODEL, DEFAULT_PROVIDER, PROVIDERS, resolve
from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.opencode")

_NAMESPACE = uuid.UUID("6f1d4f0e-6b1b-4f7a-9d2e-3c9a1b2c3d4e")

_clients: dict[tuple[str, str], AsyncOpenAI] = {}


def session_id(client_id: str = "", thread_id: str = "") -> str:
    """Identifiant de session stable (routage OpenCode + continuite)."""
    key = f"{client_id or 'anon'}:{thread_id or 'default'}"
    return str(uuid.uuid5(_NAMESPACE, key))


def base_url(provider: str) -> str:
    return PROVIDERS.get(provider, PROVIDERS[DEFAULT_PROVIDER])


def client_for(model_id: str, timeout: float = 30.0, session: str | None = None) -> AsyncOpenAI:
    meta = resolve(model_id or DEFAULT_MODEL)
    provider = meta.get("provider", DEFAULT_PROVIDER)
    api_key = get_secret("OPENCODE_API_KEY")
    if not api_key:
        raise RuntimeError("OPENCODE_API_KEY non definie")
    key = (provider, session or "default")
    cached = _clients.get(key)
    if cached is not None:
        return cached
    client = AsyncOpenAI(
        base_url=base_url(provider),
        api_key=api_key,
        timeout=timeout,
        max_retries=0,
        default_headers={"x-opencode-session": session or session_id()},
    )
    _clients[key] = client
    if len(_clients) > 20:
        _clients.pop(next(iter(_clients)))
    return client


def reasoning_kwargs(model_id: str) -> dict:
    """Parametres de raisonnement selon la politique du catalogue.

    - `none` / `minimal` quand le modele sait desactiver sa reflexion
    - `low` sinon (modele qui raisonne toujours)
    """
    if "claude" in (model_id or "").lower() or "anthropic" in (model_id or "").lower():
        return {}  # passerelle anthropic-messages : pas de parametre reasoning
    meta = resolve(model_id)
    if meta.get("provider") not in ("go", "zen"):
        return {}
    mode = meta.get("reasoning_mode")
    if not mode:
        return {}
    return {"extra_body": {"reasoning": {"effort": mode}}}
