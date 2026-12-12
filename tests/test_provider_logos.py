"""Logos fournisseurs : présence des fichiers et intégration UI."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXPECTED = [
    "llm/nim.svg", "llm/openrouter.svg", "llm/deepseek.svg", "llm/groq.png",
    "llm/freellmapi.svg", "llm/mistral.svg", "llm/opencode-go.png", "llm/opencode-zen.png",
    "llm/anthropic.svg", "llm/openai.png", "llm/grok.png", "llm/qwen.svg",
    "llm/xiaomi-mimo.svg", "llm/endpoint-custom.svg",
    "web-search/tavily.png", "web-search/brave.svg", "web-search/exa.png",
    "web-search/you-com.png", "web-search/parallel.png",
    "web-search/oxylabs.png", "web-search/firecrawl.png",
    "web-search/wikipedia.svg", "web-search/wikipedia-en.svg",
    "web-search/news.svg", "web-search/research.svg",
    "web-search/wikipedia-blanc.svg", "web-search/wikipedia-en-blanc.svg",
    "a-part/searxng.svg", "a-part/litellm.svg",
    "connecteurs/jina.png", "connecteurs/youtube.svg",
    "connecteurs/twitter-x.svg", "connecteurs/xiaohongshu.svg",
    "connecteurs/linkedin.png", "connecteurs/linkedin-password.png",
    "connecteurs/bosszhipin.png",
]


def test_provider_logo_files_exist():
    base = ROOT / "admin" / "img" / "providers"
    for rel in EXPECTED:
        path = base / rel
        assert path.is_file(), rel
        assert path.stat().st_size > 0, rel


def test_sources_logos_cover_free_sources():
    sources = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    for name in ("wikipedia", "wikipedia_en", "news", "research"):
        assert f"{name}: '/admin/img/providers/web-search/" in sources


def test_provider_logos_are_wired():
    apikeys = (ROOT / "admin" / "js" / "apikeys.js").read_text(encoding="utf-8")
    assert "PROVIDER_LOGOS" in apikeys
    assert "apikeys-provider-logo" in apikeys
    sources = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    assert "SOURCE_LOGOS" in sources
    css = (ROOT / "admin" / "provider-logos.css").read_text(encoding="utf-8")
    assert "object-fit: contain" in css
    assert "overflow: hidden" in css
    index = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    assert "provider-logos.css" in index
