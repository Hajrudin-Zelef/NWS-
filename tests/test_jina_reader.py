"""Tests de sources/jina_reader.py (sans reseau)."""

from __future__ import annotations

import pytest

from sources import jina_reader


class _FakeResp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def test_cle_absente_leve_runtimeerror(monkeypatch):
    monkeypatch.setattr(jina_reader, "get_secret", lambda name: "")
    with pytest.raises(RuntimeError):
        jina_reader.jina_read("https://example.com/x")


def test_url_privee_levee_valueerror(monkeypatch):
    monkeypatch.setattr(jina_reader, "get_secret", lambda name: "jina_test")
    with pytest.raises(ValueError):
        jina_reader.jina_read("http://127.0.0.1/rss")


def test_parsing_title(monkeypatch):
    monkeypatch.setattr(jina_reader, "get_secret", lambda name: "jina_test")
    monkeypatch.setattr(jina_reader, "validate_url_for_fetch", lambda url: {"safe": True})

    def fake_get(url, timeout=None, headers=None):
        assert url == "https://r.jina.ai/https://example.com/x"
        assert headers["Authorization"] == "Bearer jina_test"
        return _FakeResp("Title: Hello World\n\nContenu de la page.")

    monkeypatch.setattr(jina_reader.requests, "get", fake_get)
    page = jina_reader.jina_read("https://example.com/x", max_chars=50)
    assert page["url"] == "https://example.com/x"
    assert page["title"] == "Hello World"
    assert "Contenu" in page["content"]
