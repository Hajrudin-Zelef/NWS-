"""Contrats du module Clés API : tiers free/Premium, clés, logos, DOM."""

from __future__ import annotations

import re
from pathlib import Path

from core.secrets import KNOWN_KEYS

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "admin" / "js" / "apikeys.js").read_text(encoding="utf-8")
BASIC = (ROOT / "admin" / "js" / "apikeys-basic.js").read_text(encoding="utf-8")
INDEX = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "admin" / "provider-logos.css").read_text(encoding="utf-8")

FREE = {
    "NIM_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GROQ_API_KEY",
    "TAVILY_API_KEY", "BRAVE_API_KEY", "EXA_API_KEY", "YOUCOM_API_KEY",
    "PARALLEL_API_KEY", "OXYLABS_API_KEY", "FIRECRAWL_API_KEY",
    "SEARXNG_URL", "SEARXNG_API_KEY",
}
PREMIUM = {
    "FREELLM_API_KEY", "MISTRAL_API_KEY", "OPENCODE_API_KEY", "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY", "XAI_API_KEY", "QWEN_API_KEY", "MIMO_API_KEY",
    "CETAS_URL", "LITELLM_URL", "LITELLM_API_KEY", "LITELLM_MODEL", "CUSTOM_LLM_URL", "CUSTOM_LLM_MODEL",
    "CUSTOM_LLM_API_KEY", "GITHUB_TOKEN", "JINA_API_KEY", "YT_DLP_COOKIES_FILE",
    "TWITTER_COOKIES_FILE", "XIAOHONGSHU_COOKIES_FILE", "LINKEDIN_EMAIL",
    "LINKEDIN_PASSWORD", "BOSSZHIPIN_COOKIES_FILE",
}
NON_SECRET = {
    "SEARXNG_URL", "CETAS_URL", "LITELLM_URL", "LITELLM_MODEL", "CUSTOM_LLM_URL", "CUSTOM_LLM_MODEL",
    "LINKEDIN_EMAIL", "YT_DLP_COOKIES_FILE", "TWITTER_COOKIES_FILE",
    "XIAOHONGSHU_COOKIES_FILE", "BOSSZHIPIN_COOKIES_FILE",
}


def _fields() -> list[tuple[str, str]]:
    return [
        (m.group(1), (re.search(r"tier: '([a-z]+)'", m.group(2)) or [None, "?"])[1])
        for m in re.finditer(r"\{ id: '([A-Z_]+)',([^}]*)\}", JS)
    ]


def test_free_and_premium_tiers():
    fields = _fields()
    free = {fid for fid, tier in fields if tier == "free"}
    premium = {fid for fid, tier in fields if tier == "premium"}
    assert free == FREE
    assert premium == PREMIUM
    assert len(fields) == len(FREE) + len(PREMIUM)


def test_secret_fields_are_known():
    missing = [
        fid for fid, _ in _fields()
        if fid not in KNOWN_KEYS and fid not in NON_SECRET
    ]
    assert not missing, missing
    assert "LINKEDIN_PASSWORD" in KNOWN_KEYS


def test_every_provider_has_a_logo_file():
    logos = dict(re.findall(r"([A-Z_]+): '(/admin/img/providers/[^']+)'", JS))
    for fid, _ in _fields():
        if fid == "GITHUB_TOKEN":
            continue
        path = logos.get(fid)
        assert path, f"logo manquant pour {fid}"
        assert (ROOT / path.lstrip("/")).is_file(), path


def test_no_duplicate_ids_in_apikeys_pages():
    start = INDEX.index('id="page-apikeys"')
    end = INDEX.index('id="page-sources"')
    ids = re.findall(r'id="([^"]+)"', INDEX[start:end])
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    assert not duplicates, duplicates


def test_basic_form_is_restricted_to_free_fields():
    assert "tier === 'free'" in BASIC
    assert "/admin/env" in BASIC
    assert "isMaskedApiValue" in BASIC
    assert "object-fit: contain" in CSS
    assert "overflow: hidden" in CSS


def test_masked_values_are_not_resaved():
    assert "v.indexOf('***')" in JS
