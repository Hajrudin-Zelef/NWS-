"""
Contrat et robustesse de /rag (consomme par NevaDots) et /deepsearch.

Ce fichier fige ce qui ne doit pas casser en silence :
- les cles minimales d'une fiche `/rag` (URL/type sont des ajouts optionnels) ;
- l'isolation des journaux en test (aucune ecriture dans data/logs) ;
- la trace des appels /rag et /deepsearch dans `client_logs` (panneau Clients) ;
- l'absence de 500 si le secret de liens est indisponible.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import chunk_links
from routes import rag


MIN_HIT_KEYS = {"title", "path", "corpus", "snippet", "url", "type"}


# ─── Contrat des fiches /rag ──────────────────────────────────────────────


def test_rag_hit_contract_is_stable(monkeypatch):
    monkeypatch.setattr(rag.corpus, "sources_for_paths", lambda paths: {})
    hits = [{"title": "T", "path": "c/a.md", "corpus": "demo", "snippet": "s"}]
    row = rag._decorate_hits(hits)[0]
    assert MIN_HIT_KEYS <= set(row), MIN_HIT_KEYS - set(row)


def test_rag_survives_missing_link_secret(monkeypatch):
    """Un secret de liens indisponible ne doit jamais produire un 500."""
    monkeypatch.setattr(rag.corpus, "sources_for_paths", lambda paths: {})

    def boom(path):
        raise OSError("settings.json en lecture seule")

    monkeypatch.setattr(chunk_links, "chunk_url", boom)
    row = rag._decorate_hits([{"title": "T", "path": "c/a.md", "corpus": "d", "snippet": "s"}])[0]
    assert row["url"] == ""
    assert row["type"] == "corpus"


def test_deepsearch_survives_missing_link_secret(monkeypatch):
    from sources import deepsearch_answer

    monkeypatch.setattr(deepsearch_answer.corpus, "sources_for_paths", lambda paths: {})
    monkeypatch.setattr(chunk_links, "chunk_url", lambda path: (_ for _ in ()).throw(OSError("x")))
    sources = deepsearch_answer.build_sources(
        [{"title": "T", "path": "c/a.md", "corpus": "d",
          "snippet": "un extrait suffisamment long pour passer le filtre des quarante caracteres"}],
        [], limit=5,
    )
    assert sources and sources[0]["url"] == ""


# ─── Journaux : isolation en test + tracabilite client ────────────────────


def test_log_dir_is_isolated_in_tests():
    import server

    assert "corpus-tests-" in str(server.LOG_DIR), server.LOG_DIR


def _client_log_row(client_id: str, endpoint: str):
    from infra.repositories.clients import get_last_client_log

    return get_last_client_log(client_id, endpoint)


def test_rag_call_is_recorded_in_client_logs(monkeypatch):
    import clients

    created = clients.create_client("test-rag-log", plan="standard")
    try:
        monkeypatch.setattr(rag.corpus, "search", lambda *a, **k: {
            "corpusVersion": "t", "covered": True, "bm25Top": 12.0,
            "rerankTop": None,
            "hits": [{"title": "A", "path": "c/a.md", "corpus": "d", "snippet": "s"}],
        })
        monkeypatch.setattr(rag.corpus, "sources_for_paths", lambda paths: {})
        monkeypatch.setattr(rag.crosslingual, "enabled", lambda: False)

        app = FastAPI()
        app.include_router(rag.router)
        http = TestClient(app)
        response = http.post("/rag/search", json={"query": "vlan", "limit": 3},
                             headers={"X-API-Key": created["api_key"]})
        assert response.status_code == 200
        row = _client_log_row(created["id"], "/rag/search")
        assert row is not None
        assert row["query"] == "vlan"
        assert row["tools_used"] == "corpus", row["tools_used"]
    finally:
        clients.delete_client(created["id"])


def test_deepsearch_call_is_recorded_in_client_logs(monkeypatch):
    import clients
    from routes import deepsearch

    created = clients.create_client("test-deep-log", plan="standard")
    try:
        fake = {
            "question": "q", "answer": "", "sources": [], "queries": ["q"],
            "coverage": 0.0, "fallback": False, "model": "m",
            "usage": {"cost_usd": 0.0}, "tools": ["exa_search"], "budget": {},
            "cached": False, "duration_ms": 5,
        }

        async def fake_run(payload, client, client_id):
            return dict(fake)

        monkeypatch.setattr(deepsearch, "_run", fake_run)
        monkeypatch.setattr(deepsearch, "is_admin_request", lambda request: False)

        app = FastAPI()
        app.include_router(deepsearch.router)
        http = TestClient(app)
        response = http.post("/deepsearch", json={"question": "test log"},
                             headers={"X-API-Key": created["api_key"]})
        assert response.status_code == 200
        row = _client_log_row(created["id"], "/deepsearch")
        assert row is not None
        assert row["tools_used"] == "exa_search", row["tools_used"]
        assert row["models_used"] == "m", row["models_used"]
    finally:
        clients.delete_client(created["id"])


# ─── Qualite : /rag expose `quality` (seuil bm25 partage avec /search) ────


def _rag_client(monkeypatch, result):
    import clients
    from routes import rag as rag_module

    monkeypatch.setattr(rag_module.corpus, "search", lambda *a, **k: result)
    monkeypatch.setattr(rag_module.corpus, "sources_for_paths", lambda paths: {})
    monkeypatch.setattr(rag_module.crosslingual, "enabled", lambda: False)
    created = clients.create_client("test-rag-quality", plan="standard")
    app = FastAPI()
    app.include_router(rag_module.router)
    return created, TestClient(app)


def _payload(covered, bm25):
    return {
        "corpusVersion": "t", "covered": covered, "bm25Top": bm25, "rerankTop": None,
        "hits": [{"title": "A", "path": "c/a.md", "corpus": "d", "snippet": "s"}],
    }


def test_rag_quality_false_on_low_bm25(monkeypatch):
    """Cas mesure « quelle heure est-il » : covered=true mais bm25=7.0."""
    import clients

    created, http = _rag_client(monkeypatch, _payload(True, 7.011))
    try:
        body = http.post("/rag/search", json={"query": "quelle heure est-il", "limit": 3},
                         headers={"X-API-Key": created["api_key"]}).json()
        assert body["covered"] is True
        assert body["quality"] is False
    finally:
        clients.delete_client(created["id"])


def test_rag_quality_true_on_solid_match(monkeypatch):
    import clients

    created, http = _rag_client(monkeypatch, _payload(True, 12.3))
    try:
        body = http.post("/rag/search", json={"query": "vlan fortigate", "limit": 3},
                         headers={"X-API-Key": created["api_key"]}).json()
        assert body["quality"] is True
    finally:
        clients.delete_client(created["id"])


def test_rag_quality_false_when_not_covered(monkeypatch):
    import clients

    created, http = _rag_client(monkeypatch, _payload(False, 30.0))
    try:
        body = http.post("/rag/search", json={"query": "bonjour", "limit": 3},
                         headers={"X-API-Key": created["api_key"]}).json()
        assert body["quality"] is False
    finally:
        clients.delete_client(created["id"])


def test_rag_failure_response_has_quality_false(monkeypatch):
    import clients
    from routes import rag as rag_module

    def boom(*a, **k):
        raise RuntimeError("index indisponible")

    monkeypatch.setattr(rag_module.corpus, "search", boom)
    monkeypatch.setattr(rag_module.crosslingual, "enabled", lambda: False)
    created = clients.create_client("test-rag-quality-err", plan="standard")
    try:
        app = FastAPI()
        app.include_router(rag_module.router)
        body = TestClient(app).post("/rag/search", json={"query": "test", "limit": 3},
                                    headers={"X-API-Key": created["api_key"]}).json()
        assert body["quality"] is False
        assert body["hits"] == []
    finally:
        clients.delete_client(created["id"])


def test_quality_threshold_is_shared_with_search_enrichment():
    from sources import enrich

    assert enrich.MIN_BM25 == rag.corpus.QUALITY_MIN_BM25


# ─── Diagnostic d'authentification (empreinte non reversible) ─────────────


def _rag_http():
    app = FastAPI()
    app.include_router(rag.router)
    return TestClient(app)


def test_rejected_api_key_is_logged_with_fingerprint(caplog):
    import logging as _logging

    with caplog.at_level(_logging.WARNING, logger="websearch-agent.oauth"):
        response = _rag_http().post("/rag/search", json={"query": "x", "limit": 2},
                                    headers={"X-API-Key": "ws_mauvaisecle000000"})
    assert response.status_code == 401
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "kind=ws_" in text
    assert "len=20" in text
    assert "sha8=" in text
    assert "ws_mauvaisecle000000" not in text   # jamais la valeur en clair


def test_rejected_secret_is_identified_as_secret(caplog):
    import logging as _logging

    with caplog.at_level(_logging.WARNING, logger="websearch-agent.oauth"):
        _rag_http().post("/rag/search", json={"query": "x", "limit": 2},
                         headers={"X-API-Key": "cs_abcdef0123456789abcdef0123456789"})
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "kind=cs_" in text


def test_alternative_header_name_is_reported(caplog):
    import logging as _logging

    with caplog.at_level(_logging.WARNING, logger="websearch-agent.oauth"):
        _rag_http().post("/rag/search", json={"query": "x", "limit": 2},
                         headers={"api-key": "ws_quelquechose"})
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "api-key" in text          # nom de l'en-tete presente
    assert "kind=none" in text or "x-api-key=no" in text


def test_no_credential_does_not_log(caplog):
    import logging as _logging

    with caplog.at_level(_logging.WARNING, logger="websearch-agent.oauth"):
        _rag_http().post("/rag/search", json={"query": "x", "limit": 2})
    assert not [r for r in caplog.records if "credential" in r.getMessage()]


# ─── P2 : echo de la requete, entites et metadonnees d'activite ───────────


def test_rag_echoes_query_and_entities(monkeypatch):
    import clients

    created, http = _rag_client(monkeypatch, _payload(True, 12.3))
    try:
        body = http.post("/rag/search", json={"query": "que vaut GPT-6.2 Astra ?", "limit": 3},
                         headers={"X-API-Key": created["api_key"]}).json()
        assert body["query"] == "que vaut GPT-6.2 Astra ?"
        assert body["entities"] == ["gpt 6 2"]
    finally:
        clients.delete_client(created["id"])


def test_rag_failure_echoes_query_without_entities(monkeypatch):
    import clients
    from routes import rag as rag_module

    def boom(*a, **k):
        raise RuntimeError("index indisponible")

    monkeypatch.setattr(rag_module.corpus, "search", boom)
    monkeypatch.setattr(rag_module.crosslingual, "enabled", lambda: False)
    created = clients.create_client("test-rag-echo-err", plan="standard")
    try:
        app = FastAPI()
        app.include_router(rag_module.router)
        body = TestClient(app).post("/rag/search", json={"query": "vaut gpt astra", "limit": 2},
                                    headers={"X-API-Key": created["api_key"]}).json()
        assert body["query"] == "vaut gpt astra"
        assert body["entities"] == []
    finally:
        clients.delete_client(created["id"])


def test_rag_note_carries_quality_and_entities(monkeypatch):
    import clients
    from routes import rag as rag_module

    captured: dict = {}
    monkeypatch.setattr(rag_module, "note", lambda **kw: captured.update(kw))
    created, http = _rag_client(monkeypatch, _payload(True, 12.3))
    try:
        http.post("/rag/search", json={"query": "GPT-6.2 Astra", "limit": 2},
                  headers={"X-API-Key": created["api_key"]})
        assert captured.get("quality") is True
        assert captured.get("bm25") == 12.3
        assert captured.get("entities") == 1
    finally:
        clients.delete_client(created["id"])


def test_rag_uses_multi_family_search(monkeypatch):
    import clients
    from routes import rag as rag_module

    seen: list[str] = []
    monkeypatch.setattr(rag_module.corpus, "search_multi",
                        lambda q, limit=3, corpus_name=None: (seen.append(q) or _payload(True, 12.0)))
    monkeypatch.setattr(rag_module.corpus, "sources_for_paths", lambda paths: {})
    monkeypatch.setattr(rag_module.crosslingual, "enabled", lambda: False)
    created = clients.create_client("test-rag-multi", plan="standard")
    try:
        app = FastAPI()
        app.include_router(rag_module.router)
        body = TestClient(app).post("/rag/search", json={"query": "compare gpt astra et qwen4", "limit": 4},
                                    headers={"X-API-Key": created["api_key"]}).json()
        assert seen == ["compare gpt astra et qwen4"]
        assert body["quality"] is True
    finally:
        clients.delete_client(created["id"])
