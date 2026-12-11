"""Contrats statiques de l'UI feedback : pouces partagés et onglet de correction."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _js(name: str) -> str:
    return (ROOT / "admin" / "js" / name).read_text(encoding="utf-8")


def _html() -> str:
    return (ROOT / "admin" / "index.html").read_text(encoding="utf-8")


def _css() -> str:
    return (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")


def test_thumbs_are_shared_by_chat_and_deepsearch():
    feedback = _js("feedback.js")
    for name in ("feedbackThumbsHtml", "feedbackPanelHtml", "sendFeedback"):
        assert f"function {name}" in feedback
    assert "feedbackThumbsHtml(" in _js("chat.js")
    assert "feedbackThumbsHtml(" in _js("deepsearch.js")
    assert "request_id" in _js("chat.js")


def test_feedback_tab_lives_in_activity():
    html = _html()
    assert 'data-tab="feedback"' in html
    assert 'id="act-pane-feedback"' in html
    assert "/admin/js/feedback.js" in html
    activity = _js("activity.js")
    assert "'feedback'" in activity
    assert "loadFeedback" in activity


def test_feedback_page_has_list_drawer_and_corpus_link():
    feedback = _js("feedback.js")
    for name in ("loadFeedback", "fbOpen", "fbResolve", "fbOpenCorpus"):
        assert f"function {name}" in feedback
    assert "actEnsureDrawer" in feedback
    assert "corpusOpenChunk" in feedback


def test_thumbs_and_journal_have_sober_styles():
    css = _css()
    for selector in (".msg-thumbs", ".fb-thumb", ".fb-panel", ".fb-row"):
        assert selector in css


def test_deepsearch_has_a_feedback_slot():
    assert 'id="ds-feedback"' in _html()


def test_admin_deepsearch_uses_the_logged_route():
    # /admin/api/deepsearch/run est exclu du journal api_calls : le vote ne
    # pourrait pas retrouver les sources. On passe par /deepsearch (session admin).
    js = _js("deepsearch.js")
    assert "/admin/api/deepsearch/run" not in js
    assert "api('/deepsearch'" in js
