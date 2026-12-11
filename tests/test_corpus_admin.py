"""
Tests de l'API admin du corpus (montee dans une app FastAPI minimale).

L'authentification admin est assuree par le middleware de `server.py` ;
ces tests couvrent le comportement metier des routes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.corpus_admin import router
from sources import corpus


CHUNK = """---
id: demo/a
title: "Kimi K3"
domain: modeles-ia
role: reference
task: reference
keywords: ["kimi"]
source: docs/RAG/demo.md
source_lines: [1, 20]
---

%s
""" % ("Kimi K3 est un modele de Moonshot AI au contexte long. " * 6)

OTHER = """---
id: demo/b
title: "MikroTik VLAN"
domain: reseau
role: guide
task: guide
keywords: ["mikrotik"]
source: docs/RAG/demo.md
source_lines: [21, 40]
---

%s
""" % ("Configuration des VLAN sur RouterOS avec bridge et trunk. " * 6)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text(CHUNK, encoding="utf-8")
    (base / "demo" / "b.md").write_text(OTHER, encoding="utf-8")
    (base / "manifest.json").write_text(
        json.dumps({"corpora": [{"corpus": "demo", "title": "Demo Corpus", "relationship": "base"}]}),
        encoding="utf-8",
    )
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    corpus.build_index(force=True)

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_stats(client: TestClient):
    data = client.get("/admin/api/corpus/stats").json()
    assert data["chunks"] == 2
    assert data["collections"] == 1
    assert data["layers"]["base"] == 2


def test_collections(client: TestClient):
    data = client.get("/admin/api/corpus/collections").json()
    assert data["collections"][0]["corpus"] == "demo"
    assert data["collections"][0]["title"] == "Demo Corpus"
    assert data["collections"][0]["chunks"] == 2


def test_list_chunks_filters_and_pagination(client: TestClient):
    data = client.get("/admin/api/corpus/chunks", params={"collection": "demo", "page": 1, "size": 1}).json()
    assert data["total"] == 2
    assert len(data["chunks"]) == 1

    filtered = client.get("/admin/api/corpus/chunks", params={"domain": "reseau"}).json()
    assert filtered["total"] == 1
    assert filtered["chunks"][0]["title"] == "MikroTik VLAN"

    searched = client.get("/admin/api/corpus/chunks", params={"q": "kimi"}).json()
    assert searched["total"] == 1

def test_chunks_empty_domain_and_role_sentinel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Le sentinelle __none__ filtre les valeurs absentes (admin « (vide) »)."""
    base = tmp_path / "corpus"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text(CHUNK, encoding="utf-8")
    (base / "demo" / "b.md").write_text(OTHER.replace("domain: reseau\nrole: guide\n", ""), encoding="utf-8")
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    corpus.build_index(force=True)

    app = FastAPI()
    app.include_router(router)
    local = TestClient(app)

    assert local.get("/admin/api/corpus/chunks", params={"domain": "modeles-ia"}).json()["total"] == 1
    empty_domain = local.get("/admin/api/corpus/chunks", params={"domain": "__none__"}).json()
    assert empty_domain["total"] == 1
    assert empty_domain["chunks"][0]["title"] == "MikroTik VLAN"
    empty_role = local.get("/admin/api/corpus/chunks", params={"role": "__none__"}).json()
    assert empty_role["total"] == 1
    assert local.get("/admin/api/corpus/chunks", params={"role": "reference"}).json()["total"] == 1


def test_get_chunk_returns_content_and_layer(client: TestClient):
    data = client.get("/admin/api/corpus/chunks/demo/a.md").json()
    assert data["layer"] == "base"
    assert "Moonshot AI" in data["content"]
    assert data["chunk"]["doc_id"] == "demo/a"


def test_create_and_override_chunk(client: TestClient):
    new_content = CHUNK.replace("Kimi K3 est", "Kimi K3 corrige est")
    created = client.post(
        "/admin/api/corpus/chunks",
        json={"path": "demo/a.md", "content": new_content},
    ).json()
    assert created["layer"] == "override"

    fetched = client.get("/admin/api/corpus/chunks/demo/a.md").json()
    assert fetched["layer"] == "override"
    assert "corrige" in fetched["content"]


def test_optimistic_lock_conflict(client: TestClient):
    fetched = client.get("/admin/api/corpus/chunks/demo/a.md").json()
    good_sha = fetched["sha256"]
    rejected = client.post(
        "/admin/api/corpus/chunks",
        json={"path": "demo/a.md", "content": CHUNK, "sha256": "deadbeef"},
    )
    assert rejected.status_code == 409
    accepted = client.post(
        "/admin/api/corpus/chunks",
        json={"path": "demo/a.md", "content": CHUNK.replace("contexte", "contexte v2"), "sha256": good_sha},
    )
    assert accepted.status_code == 200


def test_delete_and_restore_base_chunk(client: TestClient):
    deleted = client.delete("/admin/api/corpus/chunks/demo/a.md").json()
    assert deleted["action"] == "tombstone"
    assert client.get("/admin/api/corpus/chunks/demo/a.md").status_code == 404

    restored = client.post("/admin/api/corpus/chunks/demo/a.md/restore").json()
    assert restored["action"] == "untombstoned"
    assert client.get("/admin/api/corpus/chunks/demo/a.md").status_code == 200


def test_reindex_and_verify(client: TestClient):
    reindexed = client.post("/admin/api/corpus/reindex", params={"force": True}).json()
    assert reindexed["ok"] is True

    report = client.get("/admin/api/corpus/verify").json()
    assert report["ok"] is True
    assert report["checked"] == 2


def test_search_endpoint(client: TestClient):
    data = client.get("/admin/api/corpus/search", params={"q": "Kimi K3", "limit": 3}).json()
    assert data["covered"] is True
    assert data["hits"]


def test_rejects_unsafe_path(client: TestClient):
    response = client.post(
        "/admin/api/corpus/chunks",
        json={"path": "../escape.md", "content": CHUNK},
    )
    assert response.status_code in (400, 422)


def test_create_updates_index_without_full_reindex(client: TestClient):
    content = CHUNK.replace("id: demo/a", "id: demo/z").replace('title: "Kimi K3"', 'title: "Zeta article"')
    response = client.post("/admin/api/corpus/chunks", json={"path": "demo/z.md", "content": content})
    assert response.status_code == 200

    listing = client.get("/admin/api/corpus/chunks", params={"q": "Zeta"}).json()
    assert listing["total"] == 1
    assert client.get("/admin/api/corpus/stats").json()["chunks"] == 3


def test_delete_and_restore_update_index(client: TestClient):
    client.delete("/admin/api/corpus/chunks/demo/a.md")
    assert client.get("/admin/api/corpus/chunks", params={"q": "Kimi"}).json()["total"] == 0
    assert client.get("/admin/api/corpus/stats").json()["chunks"] == 1

    client.post("/admin/api/corpus/chunks/demo/a.md/restore")
    assert client.get("/admin/api/corpus/chunks", params={"q": "Kimi"}).json()["total"] == 1
    assert client.get("/admin/api/corpus/stats").json()["chunks"] == 2


def test_server_mounts_corpus_routes_before_admin_catchall():
    """Le catch-all /admin/{filename:path} ne doit pas masquer /admin/api/corpus/*."""
    from server import app as server_app

    client = TestClient(server_app)
    # Sans session admin, le middleware repond 401 ; un 404 signifierait que
    # le catch-all du routeur admin a intercepte la requete.
    response = client.get("/admin/api/corpus/stats")
    assert response.status_code == 401


def test_history_and_restore(client: TestClient):
    original = client.get("/admin/api/corpus/chunks/demo/a.md").json()
    edited = original["content"].replace("Moonshot AI", "Moonshot AI v2")
    client.post("/admin/api/corpus/chunks", json={"path": "demo/a.md", "content": edited})
    assert "Moonshot AI v2" in client.get("/admin/api/corpus/chunks/demo/a.md").json()["content"]

    history = client.get("/admin/api/corpus/history", params={"path": "demo/a.md"}).json()
    assert history["entries"]
    entry_id = history["entries"][0]["id"]

    restored = client.post(f"/admin/api/corpus/history/{entry_id}/restore")
    assert restored.status_code == 200
    assert "Moonshot AI v2" not in client.get("/admin/api/corpus/chunks/demo/a.md").json()["content"]


def test_history_restore_unknown_entry(client: TestClient):
    assert client.post("/admin/api/corpus/history/0/restore").status_code == 404


def test_index_path_refreshes_version(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(corpus, "_version", "unknown")
    monkeypatch.setattr(corpus, "_ready", True)
    content = CHUNK.replace("Kimi K3 est", "Kimi K3 version test est")
    client.post("/admin/api/corpus/chunks", json={"path": "demo/a.md", "content": content})
    assert corpus._version != "unknown"


def test_restore_added_then_deleted_via_api(client: TestClient):
    content = CHUNK.replace("id: demo/a", "id: demo/new").replace('title: "Kimi K3"', 'title: "Nouveau"')
    client.post("/admin/api/corpus/chunks", json={"path": "demo/new.md", "content": content})
    assert client.delete("/admin/api/corpus/chunks/demo/new.md").status_code == 200
    assert client.get("/admin/api/corpus/chunks/demo/new.md").status_code == 404

    restored = client.post("/admin/api/corpus/chunks/demo/new.md/restore")
    assert restored.status_code == 200
    assert restored.json()["action"] == "history_restored"
    assert client.get("/admin/api/corpus/chunks/demo/new.md").status_code == 200
