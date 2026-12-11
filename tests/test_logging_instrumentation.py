"""
Preuves d'instrumentation : les evenements cles sont bien emis.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import logging_setup
from routes.admin import router as admin_router
from sources import corpus, corpus_store


CHUNK = """---
id: demo/a
title: "Kimi K3"
domain: modeles-ia
role: reference
task: reference
keywords: ["kimi"]
source: docs/RAG/demo.md
---

%s
""" % ("Kimi K3 est un modele de Moonshot AI au contexte long. " * 6)


def _configure(tmp_path: Path) -> dict:
    return logging_setup.configure_logging(
        log_dir=tmp_path / "logs", level="INFO", json_mode=True, console=False,
        force=True, module_levels={"websearch-agent.router": "DEBUG"},
    )


def _events(path: str, name: str) -> list[dict]:
    if not Path(path).is_file():
        return []
    records = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return [record for record in records if record.get("event") == name]


@pytest.fixture()
def corpus_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text(CHUNK, encoding="utf-8")
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    return base, overlay


def test_corpus_index_event(tmp_path: Path, corpus_tree):
    paths = _configure(tmp_path)
    corpus.build_index(force=True)
    events = _events(paths["corpus"], "corpus.index.end")
    assert events and events[-1]["chunks"] == 1


def test_store_write_event(tmp_path: Path, corpus_tree):
    paths = _configure(tmp_path)
    corpus_store.write_chunk("demo/a.md", CHUNK.replace("Kimi K3 est", "Kimi K3 corrige est"))
    events = _events(paths["corpus"], "corpus.mutation.write")
    assert events and events[-1]["path"] == "demo/a.md"
    assert events[-1]["layer"] == "override"


def test_router_decision_event(tmp_path: Path):
    from sources.router import route_query

    paths = _configure(tmp_path)
    logging_setup.log_event(logging.getLogger("websearch-agent.router"), "router.warmup", msg="x")
    route_query("python")
    events = _events(paths["app"], "router.decision")
    assert events and events[-1]["level_num"] >= 1


def test_auth_login_failure_event(tmp_path: Path):
    paths = _configure(tmp_path)
    app = FastAPI()
    app.include_router(admin_router)
    client = TestClient(app)
    response = client.post(
        "/admin/api/login",
        json={"username": "admin", "password": "mauvais-mot-de-passe", "totp_code": "000000"},
    )
    assert response.status_code in (401, 429)
    events = _events(paths["app"], "auth.login.failure")
    assert events
    assert "password" not in json.dumps(events[-1]).lower()
