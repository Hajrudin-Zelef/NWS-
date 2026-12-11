"""Journal de feedback qualité : votes 👍/👎, résolutions, agrégats."""

from __future__ import annotations

import json

import pytest

from core import feedback as fb


@pytest.fixture(autouse=True)
def journal(tmp_path, monkeypatch):
    path = tmp_path / "feedback.jsonl"
    monkeypatch.setattr(fb, "PATH", path)
    return path


def _lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_vote_is_appended_to_the_journal(journal):
    out = fb.record_vote(
        request_id="r1", message_id="m1", rating="up",
        client_id="client-a", route="/chat", model="eco",
    )

    assert out["duplicate"] is False
    lines = _lines(journal)
    assert len(lines) == 1
    assert lines[0]["type"] == "vote"
    assert lines[0]["rating"] == "up"
    assert lines[0]["request_id"] == "r1"
    assert lines[0]["client_id"] == "client-a"


def test_duplicate_vote_does_not_write_a_second_line(journal):
    fb.record_vote(request_id="r1", message_id="m1", rating="up")
    out = fb.record_vote(request_id="r1", message_id="m1", rating="down", reason="wrong")

    assert out["duplicate"] is True
    assert len(_lines(journal)) == 1


def test_down_vote_requires_a_known_reason(journal):
    with pytest.raises(ValueError):
        fb.record_vote(request_id="r1", rating="down", reason="nimporte-quoi")
    assert _lines(journal) == []


def test_invalid_rating_is_rejected(journal):
    with pytest.raises(ValueError):
        fb.record_vote(request_id="r1", rating="meh")
    assert _lines(journal) == []


def test_corrupt_line_is_skipped(journal):
    journal.write_text(
        '{"type":"vote","id":"fb_a","ts":1,"request_id":"r1","rating":"up"}\n'
        "pas du json\n",
        encoding="utf-8",
    )

    items = fb.list_items("all")

    assert [item["id"] for item in items] == ["fb_a"]


def test_resolve_marks_the_vote_and_keeps_the_note(journal):
    vote = fb.record_vote(request_id="r1", message_id="m1", rating="down", reason="off_topic")

    fb.resolve(vote["id"], "fixed", "chunk supprimé")

    item = fb.list_items("all")[0]
    assert item["status"] == "fixed"
    assert item["note"] == "chunk supprimé"
    assert len(_lines(journal)) == 2


def test_summary_counts_ratings_reasons_and_open_items(journal):
    fb.record_vote(request_id="r1", message_id="m1", rating="up")
    fb.record_vote(request_id="r2", message_id="m2", rating="down", reason="off_topic")
    fb.record_vote(request_id="r3", message_id="m3", rating="down", reason="missing_source")

    summary = fb.summary("all")

    assert summary["votes"] == 3
    assert summary["up"] == 1
    assert summary["down"] == 2
    assert summary["satisfaction"] == 33.3
    assert summary["reasons"] == {"off_topic": 1, "missing_source": 1}
    assert summary["open"] == 2


def test_list_filters_down_votes(journal):
    fb.record_vote(request_id="r1", message_id="m1", rating="up")
    fb.record_vote(request_id="r2", message_id="m2", rating="down", reason="wrong")

    items = fb.list_items("all", rating="down")

    assert [item["request_id"] for item in items] == ["r2"]


def test_journal_never_contains_prompt_or_answer_fields(journal):
    fb.record_vote(request_id="r1", message_id="m1", rating="down", reason="wrong", comment="note admin")
    payload = json.loads(journal.read_text(encoding="utf-8").strip())

    assert not {"question", "answer", "response", "prompt"} & set(payload)
