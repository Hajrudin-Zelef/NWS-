"""
Enrichissement corpus de /search (cliente CETAS Lite) et liens de chunk signes.

Regles verifiees ici (calibrees sur le corpus reel du 2026-11-28) :
- injection seulement si `covered` ET `bm25Top >= 9` (le cas « quelle heure
  est-il » a bm25 7.0 et ne doit pas injecter) ;
- plafond de 3 fiches, type « corpus » ;
- URL = source http(s) d'origine si elle existe, sinon chaine vide
  (fail-closed 2026-12-06 : aucun lien public vers le brut interne) ;
- le mode d'enrichissement fait partie de la cle de cache de /search.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import chunk_links, search_enrich
from sources import enrich


# ─── Mode par client ──────────────────────────────────────────────────────


def test_mode_defaults_to_off(monkeypatch, tmp_path):
    monkeypatch.setattr("core.settings._SETTINGS_FILE", tmp_path / "settings.json")
    assert search_enrich.mode_for({"id": "inconnu"}) == "off"
    assert search_enrich.mode_for(None) == "off"


def test_set_mode_persists_and_validates(monkeypatch, tmp_path):
    monkeypatch.setattr("core.settings._SETTINGS_FILE", tmp_path / "settings.json")
    assert search_enrich.set_mode("cid-1", "corpus") == "corpus"
    assert search_enrich.mode_for({"id": "cid-1"}) == "corpus"
    with pytest.raises(ValueError):
        search_enrich.set_mode("cid-1", "turbo")


# ─── Fiches corpus ────────────────────────────────────────────────────────


def _hits(n=3):
    return [{"title": f"Doc {i}", "path": f"corpus/doc{i}.md", "corpus": "demo",
             "snippet": "extrait " * 20, "dates": []} for i in range(n)]


def _patch_search(monkeypatch, *, covered, bm25, hits):
    monkeypatch.setattr(enrich.corpus, "search",
                        lambda query, limit=3, corpus=None: {
                            "corpusVersion": "test", "covered": covered,
                            "bm25Top": bm25, "rerankTop": None, "hits": hits})
    monkeypatch.setattr(enrich.corpus, "sources_for_paths", lambda paths: {})


def test_corpus_rows_drops_uncovered(monkeypatch):
    _patch_search(monkeypatch, covered=False, bm25=30.0, hits=_hits())
    assert enrich.corpus_rows("question") == []


def test_corpus_rows_drops_below_threshold(monkeypatch):
    # Cas reel mesure : « quelle heure est-il » -> covered=True, bm25=7.0
    _patch_search(monkeypatch, covered=True, bm25=7.0, hits=_hits(1))
    assert enrich.corpus_rows("quelle heure est-il") == []


def test_corpus_rows_caps_and_tags(monkeypatch):
    _patch_search(monkeypatch, covered=True, bm25=12.3, hits=_hits(6))
    rows = enrich.corpus_rows("vlan fortigate")
    assert len(rows) == enrich.MAX_CORPUS_ROWS == 3
    assert {r["type"] for r in rows} == {"corpus"}
    assert all(r["title"] for r in rows)
    # Fail-closed (2026-12-06) : sans source publique, pas de lien.
    assert all(r["url"] == "" for r in rows)


def test_corpus_rows_prefers_original_url(monkeypatch):
    _patch_search(monkeypatch, covered=True, bm25=12.0, hits=_hits(2))
    monkeypatch.setattr(enrich.corpus, "sources_for_paths",
                        lambda paths: {"corpus/doc0.md": "https://exemple.test/a"})
    rows = enrich.corpus_rows("vlan")
    assert rows[0]["url"] == "https://exemple.test/a"
    # Fail-closed (2026-12-06) : pas de repli vers un lien signe.
    assert rows[1]["url"] == ""


def test_corpus_rows_no_signed_fallback(monkeypatch):
    _patch_search(monkeypatch, covered=True, bm25=15.0, hits=_hits(1))
    row = enrich.corpus_rows("vlan")[0]
    assert row["url"] == ""


# ─── Jetons de lien ───────────────────────────────────────────────────────


def test_token_roundtrip_and_tamper():
    token = chunk_links.make_token("a/b/c.md")
    assert chunk_links.verify_token(token) == "a/b/c.md"
    payload, sig = token.split(".")
    tampered = payload + "." + ("0" * len(sig))
    assert chunk_links.verify_token(tampered) is None
    assert chunk_links.verify_token("nimportequoi") is None


# ─── Route /c/<token> ─────────────────────────────────────────────────────


def _chunk_app(monkeypatch, content=("Titre", "corps du chunk")):
    from routes import chunk as chunk_route

    monkeypatch.setattr(chunk_route, "read_chunk", lambda path: content)
    app = FastAPI()
    app.include_router(chunk_route.router)
    return TestClient(app), chunk_route


def test_chunk_route_serves_signed_content(monkeypatch):
    client, _ = _chunk_app(monkeypatch)
    token = chunk_links.make_token("a/b.md")
    response = client.get(f"/c/{token}")
    assert response.status_code == 200
    assert "corps du chunk" in response.text
    assert response.headers.get("x-robots-tag") == "noindex"


def test_chunk_route_rejects_bad_token(monkeypatch):
    client, _ = _chunk_app(monkeypatch)
    assert client.get("/c/invalide").status_code == 404


def test_chunk_route_404_when_chunk_missing(monkeypatch):
    client, _ = _chunk_app(monkeypatch, content=None)
    token = chunk_links.make_token("a/b.md")
    assert client.get(f"/c/{token}").status_code == 404


# ─── Cle de cache et integration /search ─────────────────────────────────


def test_cache_key_includes_enrichment_mode():
    from routes import api

    off = api._search_cache_key("q", 8, None, "", "", "payant", "off")
    corpus = api._search_cache_key("q", 8, None, "", "", "payant", "corpus")
    deep = api._search_cache_key("q", 8, None, "", "", "payant", "deep")
    assert len({off, corpus, deep}) == 3


def test_search_injects_corpus_for_enriched_client(monkeypatch):
    from routes import api
    from sources import get_source as real_get_source  # noqa: F401

    import clients
    import sources

    created = clients.create_client("test-enrich", plan="standard")
    try:
        search_enrich.set_mode(created["id"], "corpus")
        monkeypatch.setattr(sources, "get_source",
                            lambda name: (lambda **kw: [
                                {"url": "https://web.test/1", "title": "Web 1",
                                 "snippet": "web", "content": ""}]))
        monkeypatch.setattr(enrich, "corpus_rows", lambda query, limit=3: [
            {"url": "https://nws.test/c/tok1", "title": "Corpus 1",
             "snippet": "corpus", "content": "", "type": "corpus"}])

        app = FastAPI()
        app.include_router(api.router)
        http = TestClient(app)
        response = http.get("/search", params={"q": "vlan fortigate enrich test", "max_results": 5},
                            headers={"X-API-Key": created["api_key"]})
        assert response.status_code == 200
        types = [s["type"] for s in response.json()["sources"]]
        assert "corpus" in types
    finally:
        clients.delete_client(created["id"])


def test_search_keeps_web_only_without_enrichment(monkeypatch):
    from routes import api

    import clients
    import sources

    created = clients.create_client("test-noenrich", plan="standard")
    try:
        search_enrich.set_mode(created["id"], "off")
        monkeypatch.setattr(sources, "get_source",
                            lambda name: (lambda **kw: [
                                {"url": "https://web.test/2", "title": "Web 2",
                                 "snippet": "web", "content": ""}]))
        monkeypatch.setattr(enrich, "corpus_rows",
                            lambda *a, **k: pytest.fail("corpus_rows ne doit pas etre appele"))

        app = FastAPI()
        app.include_router(api.router)
        http = TestClient(app)
        response = http.get("/search", params={"q": "react hooks off test", "max_results": 5},
                            headers={"X-API-Key": created["api_key"]})
        assert response.status_code == 200
        assert all(s["type"] == "web" for s in response.json()["sources"])
    finally:
        clients.delete_client(created["id"])


def test_deep_rows_merges_corpus_and_web(monkeypatch):
    _patch_search(monkeypatch, covered=True, bm25=12.0, hits=_hits(2))
    import sources.pipeline as pipeline

    monkeypatch.setattr(pipeline, "retrieve_web", lambda *a, **k: {
        "results": [{"url": "https://web.test/deep", "title": "Web deep",
                     "snippet": "web"}],
        "tools": ["exa_search"],
    })
    rows = enrich.deep_rows("question complexe", max_results=5)
    assert {r["type"] for r in rows} == {"corpus", "web"}


def test_is_complex_uses_router_thresholds():
    assert enrich.is_complex("meilleur framework ai 2026 et pourquoi") is True
    assert enrich.is_complex("vlan fortigate") is False


def test_admin_sets_and_exposes_enrich_mode():
    from routes.admin import router as admin_router

    import clients

    created = clients.create_client("test-admin-enrich", plan="standard")
    try:
        app = FastAPI()
        app.include_router(admin_router)
        http = TestClient(app)

        response = http.post(f"/admin/clients/{created['id']}/enrich", json={"mode": "deep"})
        assert response.status_code == 200
        assert response.json()["mode"] == "deep"
        assert search_enrich.mode_for({"id": created["id"]}) == "deep"

        assert http.post(f"/admin/clients/{created['id']}/enrich",
                         json={"mode": "turbo"}).status_code == 422
        assert http.post("/admin/clients/inconnu/enrich",
                         json={"mode": "corpus"}).status_code == 404

        listed = http.get("/admin/clients").json()["clients"]
        entry = next(c for c in listed if c["id"] == created["id"])
        assert entry["search_enrich"] == "deep"
    finally:
        clients.delete_client(created["id"])


# ─── Contrat /rag : hits uniformises (url + type) ─────────────────────────


def test_rag_hits_are_decorated(monkeypatch):
    from routes import rag

    hits = [
        {"title": "A", "path": "corpus/a.md", "corpus": "demo", "snippet": "s"},
        {"title": "B", "path": "corpus/b.md", "corpus": "demo", "snippet": "s"},
    ]
    monkeypatch.setattr(rag.corpus, "sources_for_paths",
                        lambda paths: {"corpus/a.md": "https://exemple.test/a"})
    out = rag._decorate_hits(hits)
    assert out[0]["url"] == "https://exemple.test/a"
    assert out[0]["type"] == "corpus"
    # Fail-closed (2026-12-06) : pas de lien signe pour le brut interne.
    assert out[1]["url"] == ""
    # l'entree d'origine n'est pas mutee
    assert "url" not in hits[0]


def test_rag_hits_without_path_are_kept(monkeypatch):
    from routes import rag

    monkeypatch.setattr(rag.corpus, "sources_for_paths", lambda paths: {})
    out = rag._decorate_hits([{"title": "sans chemin", "snippet": "s"}])
    assert out[0]["type"] == "corpus"
    assert out[0]["url"] == ""


# ─── Contrat /deepsearch : sources uniformisees (url pour corpus aussi) ───


def test_deepsearch_corpus_sources_get_url(monkeypatch):
    from sources import deepsearch_answer

    monkeypatch.setattr(deepsearch_answer.corpus, "sources_for_paths",
                        lambda paths: {"corpus/a.md": "https://exemple.test/a"})
    sources = deepsearch_answer.build_sources(
        [{"title": "A", "path": "corpus/a.md", "corpus": "demo",
          "snippet": "extrait suffisamment long pour passer le filtre de quarante caracteres"}],
        [],
        limit=5,
    )
    assert sources and sources[0]["type"] == "corpus"
    assert sources[0]["url"] == "https://exemple.test/a"


def test_deepsearch_corpus_sources_no_signed_fallback(monkeypatch):
    from sources import deepsearch_answer

    monkeypatch.setattr(deepsearch_answer.corpus, "sources_for_paths", lambda paths: {})
    sources = deepsearch_answer.build_sources(
        [{"title": "B", "path": "corpus/b.md", "corpus": "demo",
          "snippet": "un autre extrait assez long pour depasser quarante caracteres ici"}],
        [],
        limit=5,
    )
    assert sources[0]["url"] == ""
