"""
Synthese /deepsearch : sources corpus + web, reponse citee via OpenCode.

Le modele ne recoit que des extraits numerotes et doit citer [n]. Si l'appel
echoue, on renvoie une synthese extractive (les meilleurs extraits), jamais une
erreur bloquante.
"""

from __future__ import annotations

import logging
import re

from core import chunk_links, model_catalog
from core.litellm_client import client_for as litellm_client_for
from core.models import _get_async_client
from core.opencode import client_for, reasoning_kwargs, session_id
from core.secrets import get_secret
from sources import corpus

logger = logging.getLogger("websearch-agent.deepsearch")

_SYSTEM = (
    "Tu es un assistant de recherche documentaire. Reponds UNIQUEMENT a partir des "
    "SOURCES fournies. Cite chaque affirmation avec [n] en utilisant uniquement les "
    "numeros presents. Si les sources ne permettent pas de repondre, dis-le "
    "explicitement. N'invente rien. Reponds en francais, de facon concise et structuree."
)

_CITATION = re.compile(r"\[(\d+)\]")


import re as _re
from urllib.parse import urlsplit as _urlsplit

_NOISE = _re.compile(
    r"(skip to (main )?content|accept (all )?cookies|cookie (policy|settings)|subscribe to our newsletter|"
    r"sign up for|all rights reserved|aller au contenu|accepter les cookies|politique de confidentialit)",
    _re.I,
)


def _norm_url(url: str) -> str:
    try:
        u = _urlsplit(url or "")
    except ValueError:  # silent-ok: URL invalide, on renvoie la valeur brute
        return url or ""
    host = (u.netloc or "").lower().removeprefix("www.")
    query = "&".join(
        q for q in (u.query or "").split("&")
        if q and not q.lower().startswith(("utm_", "fbclid", "gclid", "ref="))
    )
    return f"{host}{(u.path or '').rstrip('/')}" + (f"?{query}" if query else "")


def _clean_snippet(text: str, limit: int = 500) -> str:
    text = text or ""
    text = _re.sub(r"^\s*\d+\s+(second|minute|hour|day|week|month|year)s?\s+ago\s*[-–—:]\s*", "", text, flags=_re.I)
    text = _re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = _re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = _re.sub(r"https?://\S+", " ", text)
    parts = [x for x in _re.split(r"(?<=[.!?])\s+|\n+", text) if x and not _NOISE.search(x)]
    text = _re.sub(r"\s+", " ", " ".join(parts)).strip()
    if len(text) > limit:
        cut = text[:limit]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = cut[: end + 1] if end > limit * 0.5 else cut.rsplit(" ", 1)[0] + "…"
    return text


def build_sources(corpus_hits: list[dict], web_results: list[dict], limit: int = 12) -> list[dict]:
    items: list[dict] = []
    seen_url: set[str] = set()
    seen_txt: set[str] = set()

    def _add(entry: dict, key: str) -> None:
        snippet = entry.get("snippet", "")
        sig = _re.sub(r"\W+", "", snippet.lower())[:80]
        if len(snippet) < 40 or (key and key in seen_url) or (sig and sig in seen_txt):
            return
        if key:
            seen_url.add(key)
        if sig:
            seen_txt.add(sig)
        items.append(entry)

    corpus_hits = [h for h in (corpus_hits or []) if isinstance(h, dict)]
    paths = [str(h.get("path")) for h in corpus_hits if h.get("path")]
    try:
        origin_urls = corpus.sources_for_paths(paths)
    except Exception as exc:  # fail-open : le lien signe suffit
        logger.debug("sources_for_paths indisponible (deepsearch): %s", exc)
        origin_urls = {}

    for hit in corpus_hits:
        path = str(hit.get("path") or "")
        url = str(origin_urls.get(path) or "")
        if not (url.startswith("http://") or url.startswith("https://")):
            # Fail-closed (2026-12-06) : pas de lien public vers le brut
            # interne (cf. routes/rag.py).
            url = ""
        _add({
            "type": "corpus",
            "title": (hit.get("title") or _re.sub(r"[-_]+", " ", path.rsplit("/", 1)[-1].rsplit(".", 1)[0])).strip(),
            "path": path,
            "corpus": hit.get("corpus", ""),
            "url": url,
            "snippet": _clean_snippet(hit.get("snippet") or ""),
            "score": hit.get("score"),
        }, "corpus:" + path)

    web = []
    for row in web_results or []:
        url = row.get("url", "")
        web.append({
            "type": "web",
            "title": (row.get("title") or "").strip(),
            "url": url.split("#")[0],
            "domain": _norm_url(url).split("/")[0],
            "snippet": _clean_snippet(row.get("snippet") or ""),
            "origins": row.get("sources", []),
            "score": row.get("score"),
        })
    web.sort(key=lambda r: -(r["score"] if isinstance(r.get("score"), (int, float)) else 0))
    per_domain: dict[str, int] = {}
    for r in web:
        d = r["domain"]
        if per_domain.get(d, 0) >= 3:
            continue
        before = len(items)
        _add(r, _norm_url(r["url"]))
        if len(items) > before:
            per_domain[d] = per_domain.get(d, 0) + 1

    return [dict(item, id=i) for i, item in enumerate(items[:limit], start=1)]


def _prompt(question: str, sources: list[dict], language: str | None = None) -> list[dict]:
    lines = []
    for s in sources:
        origin = s.get("url") or f"{s.get('corpus','corpus')}:{s.get('path','')}"
        lines.append(f"[{s['id']}] ({s['type']}) {s.get('title','')} — {origin}\n{s.get('snippet','')}")
    body = "\n\n".join(lines) if lines else "(aucune source)"
    system = _SYSTEM
    if language:
        system = f"{system}\n\nReponds en langue '{language}'."
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"QUESTION:\n{question}\n\nSOURCES:\n{body}"},
    ]


def _validate_citations(answer: str, sources: list[dict]) -> str:
    valid = {s["id"] for s in sources}

    def _scrub(match):
        return match.group(0) if int(match.group(1)) in valid else ""

    return _CITATION.sub(_scrub, answer).strip()


def _extractive(question: str, sources: list[dict]) -> str:
    if not sources:
        return ""
    parts = [f"**Reponse extraite des sources** (synthese LLM indisponible) :"]
    for s in sources[:3]:
        label = s.get("url") or s.get("path", "")
        parts.append(f"[{s['id']}] {s.get('title','')} — {s.get('snippet','')} ({label})")
    return "\n\n".join(parts)


def _cost(model_id: str, usage) -> float:
    meta = model_catalog.resolve(model_id)
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    return (prompt / 1_000_000) * float(meta.get("input_price", 0)) + \
           (completion / 1_000_000) * float(meta.get("output_price", 0))


async def synthesize(question: str, sources: list[dict], model_id: str | None = None,
                     client_id: str = "anon", thread_key: str = "deepsearch",
                     language: str | None = None) -> dict:
    if not sources:
        return {"answer": "", "model": None, "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0},
                "fallback": False}
    meta = model_catalog.resolve(model_id)
    try:
        provider = meta.get("provider")
        if provider in ("go", "zen"):
            if not get_secret("OPENCODE_API_KEY"):
                raise RuntimeError("OPENCODE_API_KEY absente")
            client = client_for(f"{provider}:{meta['id']}", 45.0, session_id(client_id, thread_key))
        elif provider == "litellm":
            client = litellm_client_for(meta["id"], 45.0)
        else:
            client = _get_async_client(meta["id"], timeout=45.0, provider=provider)
        text = ""
        finish = None
        for budget in (2500, 4000):
            response = await client.chat.completions.create(
                model=meta["id"],
                messages=_prompt(question, sources, language),
                max_tokens=budget,
                timeout=60,
                **reasoning_kwargs(meta["id"]),
            )
            finish = response.choices[0].finish_reason
            text = (response.choices[0].message.content or "").strip()
            if text:
                break
            logger.warning(
                "synthese vide (budget %d, finish %s), nouvel essai", budget, finish,
            )
        if not text:
            raise RuntimeError(f"reponse vide (finish={finish})")
        answer = _validate_citations(text, sources)
        usage = getattr(response, "usage", None)
        cost = _cost(meta["id"], usage)
        return {
            "answer": answer,
            "model": meta["id"],
            "usage": {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "cost_usd": round(cost, 6),
            },
            "fallback": False,
        }
    except Exception as exc:
        logger.warning("synthese deepsearch echouee: %s", exc, exc_info=True)
        return {"answer": _extractive(question, sources), "model": None,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}, "fallback": True}
