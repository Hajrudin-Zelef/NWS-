"""Le bouton admin doit vider aussi le cache /search."""

from __future__ import annotations

from routes.api import SearchResponseCache


def test_search_cache_clear_removes_entries():
    cache = SearchResponseCache(max_entries=10, ttl_seconds=60)
    cache.set("k", {"sources": [{"url": "https://example.com"}]})
    assert cache.clear() == 1
    assert cache.get("k") == (False, None)
