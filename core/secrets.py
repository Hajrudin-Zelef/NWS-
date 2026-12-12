"""
Resolveur unique de secrets.

Ordre de lecture :
1. variable d'environnement (override d'exploitation, ex. docker compose)
2. section `api_keys` de `data/settings.json` (magasin canonique, non versionne)

Les valeurs d'exemple (`***`, `your-...`, vides) sont considerees comme absentes.
L'ecriture passe toujours par `set_secret`, qui met a jour le fichier de facon
atomique et l'environnement du processus courant.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

logger = logging.getLogger("websearch-agent.secrets")

_REPO = Path(__file__).resolve().parent.parent
_SETTINGS_PATH = _REPO / "data" / "settings.json"
_SECTION = "api_keys"

KNOWN_KEYS: frozenset[str] = frozenset({
    "OPENROUTER_API_KEY",
    "OPENCODE_API_KEY",
    "LITELLM_API_KEY",
    "DEEPSEEK_API_KEY",
    "NIM_API_KEY",
    "GROQ_API_KEY",
    "FREELLM_API_KEY",
    "MISTRAL_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "XAI_API_KEY",
    "QWEN_API_KEY",
    "MIMO_API_KEY",
    "CUSTOM_LLM_API_KEY",
    "LINKEDIN_PASSWORD",
    "FIRECRAWL_API_KEY",
    "TAVILY_API_KEY",
    "TAVILY_API_KEY_2",
    "YOUCOM_API_KEY",
    "YOUCOM_API_KEY_2",
    "YOUCOM_API_KEY_3",
    "PARALLEL_API_KEY",
    "OXYLABS_API_KEY",
    "BRAVE_API_KEY",
    "EXA_API_KEY",
    "JINA_API_KEY",
    "QUERIT_API_KEY",
    "LANGSEARCH_API_KEY",
    "GITHUB_TOKEN",
    "SEARXNG_API_KEY",
})

_PLACEHOLDER_PREFIXES = ("your", "exemple", "example", "change", "placeholder", "xxx")
_PLACEHOLDER_VALUES = frozenset({"***", "none", "null", "-"})

_cache: dict[str, str] = {}
_cache_mtime: float = 0.0


def _is_placeholder(value: str) -> bool:
    text = (value or "").strip()
    if not text or text.lower() in _PLACEHOLDER_VALUES:
        return True
    # Valeur masquee renvoyee par l'UI : "abcd***" / "***".
    if text.endswith("***"):
        return True
    return text.lower().startswith(_PLACEHOLDER_PREFIXES)


def _load_store() -> dict[str, str]:
    global _cache, _cache_mtime
    try:
        mtime = _SETTINGS_PATH.stat().st_mtime
    except OSError:
        # Fichier absent ou inaccessible : on garde les secrets deja charges.
        logger.warning("settings.json inaccessible, secrets en cache conserves")
        return _cache
    if mtime != _cache_mtime:
        try:
            data = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
            raw = data.get(_SECTION) or {}
            _cache = {k: v for k, v in raw.items() if isinstance(v, str)}
            _cache_mtime = mtime
        except (OSError, json.JSONDecodeError) as exc:
            # Idem : une lecture transitoire ratee ne doit pas vider les cles
            # (sinon /chat repond 500 alors que la cle etait deja en memoire).
            logger.warning("settings.json invalide, secrets en cache conserves: %s", exc)
    return _cache


def get_secret(name: str) -> str:
    """Retourne le secret, ou une chaine vide s'il est absent ou factice."""
    env_value = os.getenv(name, "")
    if not _is_placeholder(env_value):
        return env_value.strip()
    value = _load_store().get(name, "")
    if _is_placeholder(value):
        return ""
    return value.strip()


def has_secret(name: str) -> bool:
    return bool(get_secret(name))


def get_secret_pool(name: str) -> list[str]:
    """Cles multiples : NAME, NAME_2 ... NAME_9, ordre stable, sans doublon."""
    out: list[str] = []
    for suffix in [""] + [f"_{i}" for i in range(2, 10)]:
        value = get_secret(f"{name}{suffix}")
        if value and value not in out:
            out.append(value)
    return out


def mask(name: str) -> str:
    """Representation masquee, sure pour les logs et l'API."""
    value = get_secret(name)
    if not value:
        return ""
    if len(value) <= 6:
        return "***"
    return value[:4] + "***"


def _atomic_write(payload: dict) -> None:
    _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(_SETTINGS_PATH.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, _SETTINGS_PATH)
    except BaseException:
        with contextlib_suppress():
            os.unlink(tmp)
        raise


class contextlib_suppress:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return True


def set_secret(name: str, value: str) -> None:
    """Ecrit (ou supprime si vide) un secret dans settings.json + environnement."""
    global _cache, _cache_mtime
    try:
        payload = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("settings.json illisible, reecriture complete: %s", exc)
        payload = {}
    section = payload.setdefault(_SECTION, {})
    if not isinstance(section, dict):
        section = {}
        payload[_SECTION] = section

    clean = (value or "").strip()
    if clean:
        section[name] = clean
        os.environ[name] = clean
    else:
        section.pop(name, None)
        os.environ.pop(name, None)

    _atomic_write(payload)
    _cache = {k: v for k, v in section.items() if isinstance(v, str)}
    _cache_mtime = _SETTINGS_PATH.stat().st_mtime if _SETTINGS_PATH.exists() else 0.0
