"""
Tests du rapport de doublons (lecture seule) : exacts + quasi-doublons.

Aucune ecriture : le rapport ne doit modifier ni les fichiers ni l'index.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.corpus_admin import router
from sources import corpus, corpus_dedup, corpus_store

FILLER = "reseau configuration routeur pare-feu vlan trunk interface passerelle "


def _chunk(doc_id: str, title: str, body: str) -> str:
    return (
        "---\n"
        "id: %s\n"
        'title: "%s"\n'
        "domain: reseau\n"
        "role: reference\n"
        "task: guide\n"
        'keywords: ["reseau"]\n'
        "source: docs/RAG/demo.md\n"
        "source_lines: [1, 30]\n"
        "---\n\n"
        "%s\n" % (doc_id, title, body)
    )


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "autre").mkdir(parents=True)
    overlay.mkdir()

    body = " ".join(
        f"reseau{i} configuration{i} routeur{i} pare-feu{i} vlan{i} trunk{i} interface{i} passerelle{i}"
        for i in range(40)
    )
    duplicate = _chunk("demo/a", "Pare-feu FortiGate", body)
    (base / "demo" / "a.md").write_text(duplicate, encoding="utf-8")
    (base / "demo" / "b.md").write_text(duplicate, encoding="utf-8")
    (base / "autre" / "c.md").write_text(duplicate, encoding="utf-8")

    reference = _chunk("demo/ref", "Guide VLAN avance", body + " complement sur les vlans")
    (base / "demo" / "ref.md").write_text(reference, encoding="utf-8")
    near = _chunk("demo/near", "Guide VLAN avance (copie annotee)", body + " complement sur les vlans et le trunk")
    (base / "demo" / "near.md").write_text(near, encoding="utf-8")

    distinct = _chunk(
        "demo/distinct",
        "Recette de cuisine",
        ("tomate basilic huile olive pates cuisine fourchette assiette cuisson " * 20).strip(),
    )
    (base / "demo" / "distinct.md").write_text(distinct, encoding="utf-8")

    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    corpus.build_index(force=True)

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_exact_duplicates_grouped(client: TestClient):
    report = corpus_dedup.report()
    assert report["ok"] is True
    assert report["exact"]["groups"] >= 1
    group = report["exact"]["items"][0]
    assert group["size"] >= 3
    assert set(group["paths"]) >= {"demo/a.md", "demo/b.md", "autre/c.md"}
    assert set(group["collections"]) >= {"demo", "autre"}


def test_near_duplicate_detected(client: TestClient):
    report = corpus_dedup.report(near_threshold=3)
    near_paths = {path for item in report["near"]["items"] for path in item["paths"]}
    assert "demo/near.md" in near_paths
    assert "demo/ref.md" in near_paths


def test_distinct_chunk_not_flagged(client: TestClient):
    report = corpus_dedup.report()
    flagged = {path for section in ("exact", "near") for item in report[section]["items"] for path in item["paths"]}
    assert "demo/distinct.md" not in flagged


def test_report_is_read_only(client: TestClient):
    before = sorted(
        (entry["rel"], hashlib.sha256(entry["path"].read_bytes()).hexdigest())
        for entry in corpus.effective_files()
    )
    conn = corpus._connect()
    chunks_before = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    conn.close()

    corpus_dedup.report()

    after = sorted(
        (entry["rel"], hashlib.sha256(entry["path"].read_bytes()).hexdigest())
        for entry in corpus.effective_files()
    )
    conn = corpus._connect()
    chunks_after = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    conn.close()
    assert before == after
    assert chunks_before == chunks_after


def test_api_duplicates(client: TestClient):
    response = client.get("/admin/api/corpus/duplicates")
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["exact"]["groups"] >= 1


def test_exact_plan_keeps_one_copy_per_group(client: TestClient):
    plan = corpus_dedup.exact_plan()
    assert plan["groups"] >= 1
    group = {"demo/a.md", "demo/b.md", "autre/c.md"}
    assert len(group & set(plan["keep"])) == 1
    assert group - set(plan["keep"]) <= set(plan["remove"])
    assert plan["token"]


def test_apply_rejects_wrong_token(client: TestClient):
    with pytest.raises(corpus_dedup.InvalidToken):
        corpus_dedup.apply("deadbeef")


def test_apply_removes_exact_duplicates_only(client: TestClient):
    plan = corpus_dedup.exact_plan()
    keep = plan["keep"][0]
    removed = list(plan["remove"])
    before = client.get("/admin/api/corpus/stats").json()["chunks"]
    result = corpus_dedup.apply(plan["token"])
    assert result["ok"] is True
    assert result["removed"] >= 2

    after = client.get("/admin/api/corpus/stats").json()["chunks"]
    assert after == before - result["removed"]
    assert client.get("/admin/api/corpus/chunks/" + keep).status_code == 200
    for path in removed:
        assert client.get("/admin/api/corpus/chunks/" + path).status_code == 404
    assert client.get("/admin/api/corpus/chunks/demo/near.md").status_code == 200
    assert client.get("/admin/api/corpus/chunks/demo/distinct.md").status_code == 200

    # Reversible : le tombstone peut etre annule.
    restored = corpus_store.restore_chunk(removed[0])
    assert restored["action"] == "untombstoned"


def test_apply_is_not_idempotent_with_stale_token(client: TestClient):
    plan = corpus_dedup.exact_plan()
    corpus_dedup.apply(plan["token"])
    with pytest.raises(corpus_dedup.InvalidToken):
        corpus_dedup.apply(plan["token"])


def test_api_apply_dedup(client: TestClient):
    plan = client.get("/admin/api/corpus/duplicates").json()["exact"]
    assert plan["token"]
    response = client.post("/admin/api/corpus/dedup/apply", json={"token": plan["token"]})
    assert response.status_code == 200
    assert response.json()["ok"] is True

    stale = client.post("/admin/api/corpus/dedup/apply", json={"token": plan["token"]})
    assert stale.status_code == 409
