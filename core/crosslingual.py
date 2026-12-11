"""Traduction cross-lingue des requetes RAG (FR -> EN) pour le corpus anglophone.

Deux etages, chacun avec son sac de modeles (rotation sans repetition) :

  1. OpenRouter free : nemotron-3.5-lightning, particle-1, gemma-4-26b-a4b
  2. LiteLLM (102)   : local-test, glm-5.3-flash

Un modele ne peut pas etre tire deux fois de suite (sac remelange sans reprendre
le dernier servi). Relais intra-etage sur 429/timeout/vide ; un modele en 429
est mis en quarantaine 60 s, et l'etage bascule aussitot si tous le sont.
Cache 24 h, session HTTP reutilisee. Echec total -> None (requete d'origine).
"""

from __future__ import annotations

import logging
import os
import random
import re
import threading
import time
from collections import OrderedDict

import requests

from core.secrets import get_secret

logger = logging.getLogger("websearch-agent.crosslingual")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Surcharger avec LITELLM_URL pour un serveur dédié.
LITELLM_URL_DEFAULT = "http://127.0.0.1:4000/v1/chat/completions"

PROMPT = (
    "Translate French to English for a search engine. Use standard tech-news vocabulary "
    "(prepay, acquire, valuation, release, raise). Keep proper nouns and numbers. "
    "Output only the translation: "
)

TIERS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        (
            "nvidia/nemotron-3.5-lightning:free",
            "particle-ai/particle-1:free",
            "google/gemma-4-26b-a4b-it:free",
        ),
        "openrouter",
    ),
    (("local-test", "glm-5.3-flash"), "litellm"),
)

TIMEOUTS: dict[str, float] = {
    "nvidia/nemotron-3.5-lightning:free": 0.9,
    "particle-ai/particle-1:free": 0.9,
    "google/gemma-4-26b-a4b-it:free": 0.9,
    "local-test": 2.0,
    "glm-5.3-flash": 2.0,
}

# Budget total d'une traduction, tous etages confondus. Sans plafond, le pire
# cas (3 modeles a 0.9 s puis 2 a 2.0 s) depassait le timeout de 4 s des
# consommateurs et provoquait un fail-open silencieux (mesure 2026-12-01).
TRANSLATE_BUDGET_MS = float(os.getenv("RAG_TRANSLATE_BUDGET_MS", "2500"))

# Debit max par etage (requetes/minute) pour ne pas saturer les quotas gratuits.
RATE_PER_MIN: tuple[int, int] = (15, 60)

_FR_STOPWORDS = frozenset(
    "le la les de des du un une en et ou est sont quel quelle quels quelles combien quand "
    "pourquoi comment qui quoi dans sur avec sans ce cette ces leur leurs que a-t-il a-t-elle "
    "developpe annonce lance sortie valorisation rachat modele prix paye payer signe leve".split()
)
_FR_ACCENTS = re.compile(r"[àâçéèêëîïôùûüÿœ]")
_WORD = re.compile(r"[a-z0-9][a-z0-9.+-]{2,}")

_BREAKER_FAILS = 3
_BREAKER_SECONDS = 60.0
_COOLDOWN_429 = 60.0
_COOLDOWN_NET = 15.0
_CACHE_TTL = 24 * 3600.0
_CACHE_MAX = 1000

_lock = threading.Lock()
_bags: list[list[str]] = []
_last: list[str | None] = []
_tier_fails: list[int] = []
_tier_open_until: list[float] = []
_cooldown: dict[str, float] = {}
_hits: list[list[float]] = [[], []]
_cache: "OrderedDict[str, tuple[float, str]]" = OrderedDict()
_local = threading.local()


class HTTPError(RuntimeError):
    def __init__(self, status: int):
        super().__init__(f"http {status}")
        self.status = status


def _init_state() -> None:
    global _bags, _last, _tier_fails, _tier_open_until
    if _bags:
        return
    _bags = [[] for _ in TIERS]
    _last = [None for _ in TIERS]
    _tier_fails = [0 for _ in TIERS]
    _tier_open_until = [0.0 for _ in TIERS]


def reset() -> None:
    global _bags, _last, _tier_fails, _tier_open_until
    with _lock:
        _bags = []
        _last = []
        _tier_fails = []
        _tier_open_until = []
        _cooldown.clear()
        _hits = [[], []]
        _cache.clear()
    _init_state()


def enabled() -> bool:
    return (os.getenv("RAG_CROSSLINGUAL", "") or "").strip().lower() in ("1", "true", "yes", "on")


def looks_french(query: str) -> bool:
    q = (query or "").strip().lower()
    if not q:
        return False
    if _FR_ACCENTS.search(q):
        return True
    words = re.findall(r"[a-zà-ÿ-]+", q)
    return any(w in _FR_STOPWORDS for w in words)


_EN_QWORDS = frozenset(
    "how much many what which when where why who does did do is are was were the a an of in "
    "for to and on with by from that this it its be been has have had about into".split()
)
_WORD2 = re.compile(r"[a-z0-9][a-z0-9.+-]{1,}")


def keywords_en(text: str) -> str:
    """Requete mots-cles : retire les mots interrogatifs de la traduction."""
    toks = [t for t in _WORD2.findall((text or "").lower()) if t not in _EN_QWORDS]
    return " ".join(toks[:12])


def _session() -> requests.Session:
    session = getattr(_local, "session", None)
    if session is None:
        session = requests.Session()
        _local.session = session
    return session


def _available(model: str) -> bool:
    return _cooldown.get(model, 0.0) <= time.time()


def _take_token(tier: int) -> bool:
    """True si le debit de l'etage autorise une requete de plus."""
    now = time.time()
    with _lock:
        recent = [t for t in _hits[tier] if now - t < 60.0]
        if len(recent) >= RATE_PER_MIN[tier]:
            _hits[tier] = recent
            return False
        recent.append(now)
        _hits[tier] = recent
        return True


def _draw(tier: int, tried: set[str]) -> str | None:
    models = TIERS[tier][0]
    with _lock:
        bag = [m for m in _bags[tier] if m not in tried and _available(m)]
        if not bag:
            pool = [m for m in models if m not in tried and _available(m)]
            if not pool:
                return None
            bag = pool[:]
            random.shuffle(bag)
            last = _last[tier]
            if len(bag) > 1 and bag[0] == last:
                bag.append(bag.pop(0))
        model = bag.pop(0)
        _bags[tier] = bag
        _last[tier] = model
        return model


def _clean(text: str) -> str:
    out = (text or "").strip()
    if "</think" in out:
        out = out.split("</think")[-1]
    out = out.lstrip("> \n\t")
    for line in out.splitlines():
        line = line.strip().strip('"').strip("'").strip("`").strip()
        if not line:
            continue
        if re.match(r"^(output|note|translation)\s*:", line, re.I):
            continue
        if line.lower().startswith(("here is", "here's", "the translation")):
            continue
        return line[:400]
    return ""


def _valid(text: str) -> bool:
    return bool(text) and len(text) >= 3 and not looks_french(text)


def _post(url: str, key: str, model: str, query: str, timeout: float) -> str:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 80,
        "reasoning": {"enabled": False},
        "messages": [{"role": "user", "content": PROMPT + query}],
    }
    resp = _session().post(url, json=body, timeout=timeout, headers={
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    })
    if resp.status_code != 200:
        raise HTTPError(resp.status_code)
    data = resp.json()
    choices = data.get("choices") or []
    message = (choices[0] or {}).get("message", {}) if choices else {}
    return _clean(message.get("content") or "")


def _call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
    limit = TIMEOUTS.get(model, 1.0)
    if timeout is not None:
        limit = min(limit, max(0.1, timeout))
    if TIERS[tier][1] == "openrouter":
        key = get_secret("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY absente")
        return _post(OPENROUTER_URL, key, model, query, limit)
    key = get_secret("LITELLM_API_KEY")
    if not key:
        raise RuntimeError("LITELLM_API_KEY absente")
    return _post(os.getenv("LITELLM_URL", LITELLM_URL_DEFAULT), key, model, query, limit)


def _cache_get(key: str) -> str | None:
    with _lock:
        hit = _cache.get(key)
        if not hit:
            return None
        stamp, value = hit
        if time.time() - stamp > _CACHE_TTL:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return value


def _cache_put(key: str, value: str) -> None:
    with _lock:
        _cache[key] = (time.time(), value)
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)


def _norm(query: str) -> str:
    return " ".join((query or "").lower().split())


def _cooldown_model(model: str, exc: Exception) -> None:
    seconds = 0.0
    if isinstance(exc, HTTPError) and exc.status == 429:
        seconds = _COOLDOWN_429
    elif isinstance(exc, requests.Timeout):
        seconds = _COOLDOWN_429
    elif isinstance(exc, requests.RequestException):
        seconds = _COOLDOWN_NET
    elif isinstance(exc, HTTPError) and 500 <= exc.status < 600:
        seconds = _COOLDOWN_NET
    if seconds:
        with _lock:
            _cooldown[model] = time.time() + seconds


def translate(query: str, budget_ms: float | None = None) -> str | None:
    _init_state()
    key = _norm(query)
    cached = _cache_get(key)
    if cached:
        return cached

    budget = TRANSLATE_BUDGET_MS if budget_ms is None else float(budget_ms)
    deadline = time.monotonic() + max(0.0, budget) / 1000.0

    for tier in range(len(TIERS)):
        if time.monotonic() >= deadline:
            break
        if time.time() < _tier_open_until[tier]:
            continue
        if not _take_token(tier):
            logger.info("rag.translate tier=%d debit atteint, etage ignore", tier + 1)
            continue
        tried: set[str] = set()
        for attempt in range(1, len(TIERS[tier][0]) + 1):
            if time.monotonic() >= deadline:
                break
            model = _draw(tier, tried)
            if model is None:
                break
            tried.add(model)
            started = time.time()
            remaining = deadline - time.monotonic()
            try:
                text = _call(tier, model, query, timeout=remaining)
            except Exception as exc:
                _cooldown_model(model, exc)
                logger.info("rag.translate model=%s tier=%d attempt=%d err=%s",
                            model, tier + 1, attempt, str(exc)[:70])
                continue
            elapsed = round((time.time() - started) * 1000)
            if not _valid(text):
                logger.info("rag.translate model=%s tier=%d attempt=%d invalid=%r",
                            model, tier + 1, attempt, text[:40])
                continue
            _tier_fails[tier] = 0
            _cache_put(key, text)
            logger.info("rag.translate model=%s tier=%d attempt=%d ms=%d cached=no",
                        model, tier + 1, attempt, elapsed)
            return text
        if not tried:
            # Tous les modeles sont en quarantaine : ce n'est pas une panne d'etage.
            continue
        _tier_fails[tier] += 1
        if _tier_fails[tier] >= _BREAKER_FAILS:
            _tier_open_until[tier] = time.time() + _BREAKER_SECONDS
            logger.warning("rag.translate tier=%d disjoncteur ouvert %ds", tier + 1,
                           int(_BREAKER_SECONDS))
    if time.monotonic() >= deadline:
        logger.info("rag.translate budget epuise budget_ms=%d", int(budget))
    return None


def state() -> dict:
    _init_state()
    with _lock:
        return {
            "bags": [list(b) for b in _bags],
            "last": list(_last),
            "fails": list(_tier_fails),
            "open_until": list(_tier_open_until),
            "cooldown": dict(_cooldown),
            "cache": len(_cache),
        }
