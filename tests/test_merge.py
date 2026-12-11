"""Tests de la fusion RRF et de la canonicalisation d'URL."""

from __future__ import annotations

from sources.merge import canonical_url, rrf_merge


def test_canonical_url_strips_tracking_and_fragment():
    assert canonical_url("HTTPS://Exemple.COM/a/?utm_source=x&b=2#top") == "https://exemple.com/a?b=2"
    assert canonical_url("https://a.example/page/") == "https://a.example/page"


def test_canonical_url_keeps_meaningful_query():
    assert canonical_url("https://a.example/s?q=fortigate&page=2") == "https://a.example/s?page=2&q=fortigate"


def test_rrf_rewards_consensus():
    results = {
        "tavily_search": [{"title": "A", "url": "https://a"}, {"title": "B", "url": "https://b"}],
        "exa_search": [{"title": "B", "url": "https://b"}],
    }
    merged = rrf_merge(results, k=60)
    assert [r["url"] for r in merged] == ["https://b", "https://a"]
    assert merged[0]["sources"] == ["exa_search", "tavily_search"]
    assert merged[0]["score"] > merged[1]["score"]


def test_rrf_respects_source_weights():
    results = {
        "tavily_search": [{"title": "A", "url": "https://a"}],
        "searxng_search": [{"title": "B", "url": "https://b"}],
    }
    merged = rrf_merge(results, weights={"tavily_search": 2.0, "searxng_search": 1.0})
    assert merged[0]["url"] == "https://a"


def test_rrf_deduplicates_canonical_urls():
    results = {
        "tavily_search": [{"title": "A", "url": "https://a.example/p?utm_source=x"}],
        "brave_search": [{"title": "A", "url": "https://a.example/p"}],
    }
    merged = rrf_merge(results)
    assert len(merged) == 1
    assert merged[0]["sources"] == ["brave_search", "tavily_search"]


def test_rrf_caps_domains():
    results = {
        "tavily_search": [
            {"title": str(i), "url": f"https://same.example/{i}"} for i in range(5)
        ],
        "exa_search": [{"title": "other", "url": "https://other.example/x"}],
    }
    merged = rrf_merge(results, per_domain_cap=2)
    domains = [canonical_url(r["url"]).split("/")[2] for r in merged]
    assert domains.count("same.example") == 2


def test_rrf_keeps_original_fields():
    merged = rrf_merge({"tavily_search": [{"title": "T", "url": "https://t", "snippet": "s"}]})
    assert merged[0]["title"] == "T"
    assert merged[0]["snippet"] == "s"
