"""Contrat HTTP du feedback : vote admin, vote client, propriété, validation."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import api_calls as ac
from core import feedback as fb
from routes import feedback as feedback_module
from routes.feedback import router


@pytest.fixture()
def journal(tmp_path, monkeypatch):
    path = tmp_path / "feedback.jsonl"
    monkeypatch.setattr(fb, "PATH", path)
    return path


@pytest.fixture()
def call_id():
    rid = "req-123456"
    with ac._lock:
        db = ac._conn()
        db.execute("DELETE FROM api_calls WHERE request_id=?", (rid,))
        db.execute(
            "INSERT INTO api_calls (request_id, ts, route, status, ok, client_id, model, sources) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (rid, 1_760_000_000.0, "/chat", 200, 1, "client-a", "eco",
             json.dumps([{"title": "Doc", "url": "https://exemple.fr/a", "path": "corpus/a.md"}])),
        )
        db.commit()
    return rid


@pytest.fixture()
def http(monkeypatch):
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.fixture()
def as_admin(monkeypatch):
    monkeypatch.setattr(feedback_module, "is_admin_request", lambda request: True)


@pytest.fixture()
def as_client(monkeypatch):
    client = {"id": "client-a", "scopes": ["read"]}
    monkeypatch.setattr(feedback_module, "is_admin_request", lambda request: False)
    monkeypatch.setattr(feedback_module, "extract_and_verify_client", lambda request: client)
    monkeypatch.setattr(feedback_module, "require_scope", lambda scope: (lambda c: None))
    return client


def test_admin_vote_is_recorded(http, journal, call_id, as_admin):
    response = http.post("/feedback", json={
        "request_id": call_id, "message_id": "m1", "rating": "down",
        "reason": "off_topic", "comment": "chunk hors sujet",
    })

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["duplicate"] is False
    assert body["id"].startswith("fb_")
    line = json.loads(journal.read_text(encoding="utf-8").strip())
    assert line["comment"] == "chunk hors sujet"
    assert line["route"] == "/chat"
    assert line["model"] == "eco"
    assert line["sources"][0]["path"] == "corpus/a.md"


def test_client_can_vote_on_its_own_call(http, journal, call_id, as_client):
    response = http.post("/feedback", json={
        "request_id": call_id, "message_id": "m1", "rating": "up",
    })

    assert response.status_code == 200
    assert response.json()["duplicate"] is False


def test_client_cannot_vote_on_another_app_call(http, journal, call_id, monkeypatch):
    monkeypatch.setattr(feedback_module, "is_admin_request", lambda request: False)
    monkeypatch.setattr(feedback_module, "extract_and_verify_client",
                        lambda request: {"id": "autre-app", "scopes": ["read"]})
    monkeypatch.setattr(feedback_module, "require_scope", lambda scope: (lambda c: None))

    response = http.post("/feedback", json={"request_id": call_id, "rating": "up"})

    assert response.status_code == 403
    assert not journal.exists()


def test_client_cannot_post_a_free_comment(http, journal, call_id, as_client):
    response = http.post("/feedback", json={
        "request_id": call_id, "rating": "down", "reason": "wrong", "comment": "ma question était…",
    })

    assert response.status_code == 422
    assert not journal.exists()


def test_down_vote_needs_a_reason(http, journal, call_id, as_admin):
    response = http.post("/feedback", json={"request_id": call_id, "rating": "down"})

    assert response.status_code == 422
    assert not journal.exists()


def test_client_unknown_request_is_rejected(http, journal, as_client):
    response = http.post("/feedback", json={"request_id": "inconnu-1234", "rating": "up"})

    assert response.status_code == 404
    assert not journal.exists()


def test_admin_can_vote_without_a_journal_row(http, journal, as_admin):
    """Le deepsearch admin n'est pas journalise dans api_calls (/admin)."""
    response = http.post("/feedback", json={"request_id": "admin-run-1234", "rating": "down",
                                            "reason": "off_topic"})

    assert response.status_code == 200
    assert response.json()["duplicate"] is False
    assert journal.exists()


def test_duplicate_vote_is_reported_once(http, journal, call_id, as_admin):
    first = http.post("/feedback", json={"request_id": call_id, "message_id": "m1", "rating": "up"})
    second = http.post("/feedback", json={"request_id": call_id, "message_id": "m1", "rating": "up"})

    assert first.json()["duplicate"] is False
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 1


def test_anonymous_vote_is_rejected(http, journal, call_id):
    response = http.post("/feedback", json={"request_id": call_id, "rating": "up"})

    assert response.status_code == 401
    assert not journal.exists()


def test_admin_list_and_resolve(http, journal, call_id, as_admin):
    vote = http.post("/feedback", json={
        "request_id": call_id, "message_id": "m1", "rating": "down", "reason": "off_topic",
    }).json()

    listing = http.get("/admin/api/feedback?range=all").json()
    assert listing["summary"]["down"] == 1
    assert listing["items"][0]["request_id"] == call_id

    resolved = http.post(f"/admin/api/feedback/{vote['id']}/resolve", json={
        "status": "fixed", "note": "chunk supprimé",
    })
    assert resolved.status_code == 200
    item = http.get("/admin/api/feedback?range=all").json()["items"][0]
    assert item["status"] == "fixed"
    assert item["note"] == "chunk supprimé"
