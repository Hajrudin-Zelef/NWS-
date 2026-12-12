"""Client LiteLLM minimal, compatible avec l'interface OpenAI du projet.

Utilise le SDK LiteLLM (installé) pour router un modele vers son provider :
`mistral/...`, `anthropic/...`, `openai/...`, `groq/...`, `xai/...`,
`dashscope/...`, `nvidia_nim/...`, etc.

Le modele effectif vient de `LITELLM_MODEL` (ex. `mistral/mistral-large-latest`)
ou, pour un endpoint custom, de `CUSTOM_LLM_MODEL` + `CUSTOM_LLM_URL`.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

from core.secrets import get_secret

# Prefixe LiteLLM -> variable de cle NWS.
_KEY_ENV: dict[str, str] = {
    "mistral": "MISTRAL_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "groq": "GROQ_API_KEY",
    "xai": "XAI_API_KEY",
    "dashscope": "QWEN_API_KEY",
    "nvidia_nim": "NIM_API_KEY",
    "nvidia": "NIM_API_KEY",
    "freellmapi": "FREELLM_API_KEY",
    "mimo": "MIMO_API_KEY",
    "xiaomi": "MIMO_API_KEY",
}


def _key_for(model: str) -> str:
    prefix = (model or "").split("/", 1)[0].lower()
    env = _KEY_ENV.get(prefix)
    return get_secret(env) if env else ""


def _base_url(url: str | None) -> str | None:
    if not url:
        return None
    base = url.rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    return base


def _resolve(requested: str) -> tuple[str, str | None, str]:
    """Retourne (modele LiteLLM, api_base, api_key)."""
    litellm_model = (os.getenv("LITELLM_MODEL") or "").strip()
    custom_model = (os.getenv("CUSTOM_LLM_MODEL") or "").strip()
    custom_url = _base_url(os.getenv("CUSTOM_LLM_URL"))
    custom_key = get_secret("CUSTOM_LLM_API_KEY")
    proxy_url = _base_url(os.getenv("LITELLM_URL"))
    proxy_key = get_secret("LITELLM_API_KEY")

    if requested == "custom":
        if litellm_model:
            # Un alias sans prefixe = modele du proxy LiteLLM.
            if proxy_url and "/" not in litellm_model:
                return litellm_model, proxy_url, proxy_key
            return litellm_model, None, _key_for(litellm_model)
        if custom_model:
            model = custom_model
            if "/" not in model:
                model = "openai/" + model
            return model, custom_url, custom_key or _key_for(model)
        raise RuntimeError("LITELLM_MODEL ou CUSTOM_LLM_MODEL non defini.")

    # Modele deja qualifie (ex. mistral/mistral-large-latest).
    if proxy_url and "/" not in requested:
        return requested, proxy_url, proxy_key
    return requested, None, _key_for(requested)


def _params(model_id: str, timeout: float, kwargs: dict) -> dict:
    requested = str(kwargs.pop("model", model_id) or model_id)
    model, api_base, api_key = _resolve(requested)
    params = {**kwargs, "model": model, "timeout": timeout, "drop_params": True}
    if api_base:
        params["api_base"] = api_base
    if api_key:
        params["api_key"] = api_key
    return params


class _Completions:
    def __init__(self, model_id: str, timeout: float):
        self.model_id = model_id
        self.timeout = timeout

    def create(self, **kwargs):
        from litellm import completion

        return completion(**_params(self.model_id, self.timeout, kwargs))


class _AsyncCompletions:
    def __init__(self, model_id: str, timeout: float):
        self.model_id = model_id
        self.timeout = timeout

    async def create(self, **kwargs):
        from litellm import acompletion

        return await acompletion(**_params(self.model_id, self.timeout, kwargs))


class LiteLLMClient:
    def __init__(self, model_id: str, timeout: float = 30.0):
        self.chat = SimpleNamespace(completions=_Completions(model_id, timeout))


class AsyncLiteLLMClient:
    def __init__(self, model_id: str, timeout: float = 30.0):
        self.chat = SimpleNamespace(completions=_AsyncCompletions(model_id, timeout))


def client_for(model_id: str = "custom", timeout: float = 30.0) -> AsyncLiteLLMClient:
    return AsyncLiteLLMClient(model_id, timeout)


def sync_client_for(model_id: str = "custom", timeout: float = 30.0) -> LiteLLMClient:
    return LiteLLMClient(model_id, timeout)
