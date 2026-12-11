"""
Tests du contrat public des routes RAG.

Le corpus est en lecture seule cote consommateur : la reconstruction est une
operation admin, exposee sous /admin/api/corpus/reindex.
"""

from __future__ import annotations

from routes.rag import router


def _paths() -> set[str]:
    return {getattr(route, "path", "") for route in router.routes}


def test_public_rebuild_is_not_exposed():
    assert "/rag/rebuild" not in _paths()


def test_read_only_routes_are_kept():
    paths = _paths()
    assert "/rag/search" in paths
    assert "/rag/status" in paths
    assert "/rag/corpora" in paths


def test_rag_routes_are_async():
    for route in router.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            continue
        assert __import__("inspect").iscoroutinefunction(endpoint), endpoint
