"""Tests des nouvelles sources (youcom, parallel, oxylabs) et du pool de cles."""

from __future__ import annotations

import pytest
import requests

from core import secrets as secrets_mod
from sources import oxylabs as ox_mod
from sources import parallel as par_mod
from sources import youcom as you_mod


class _Resp:
    def __init__(self, payload=None, status=200):
        self._payload = payload or {}
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"HTTP {self.status_code}")
            err.response = self
            raise err

    def json(self):
        return self._payload


def _no_key(monkeypatch, module):
    monkeypatch.setattr(module, "get_secret", lambda name: "")


def test_youcom_parsing(monkeypatch):
    monkeypatch.setattr(you_mod, "get_secret_pool", lambda name: ["k1"])
    monkeypatch.setattr(
        you_mod.requests, "post",
        lambda url, json=None, timeout=None, headers=None: _Resp(
            {"results": {"web": [
                {"title": "T", "url": "https://x.example", "description": "d" * 400},
            ]}}),
    )
    rows = you_mod.youcom_search("q", max_results=5)
    assert rows[0]["url"] == "https://x.example"
    assert len(rows[0]["snippet"]) == 300


def test_youcom_401_passe_a_la_cle_suivante(monkeypatch):
    monkeypatch.setattr(you_mod, "get_secret_pool", lambda name: ["morte", "bonne"])

    def fake_post(url, json=None, timeout=None, headers=None):
        if headers["X-API-Key"] == "morte":
            return _Resp(status=401)
        return _Resp({"results": {"web": [
            {"title": "T", "url": "https://ok.example", "description": "d"}]}})

    monkeypatch.setattr(you_mod.requests, "post", fake_post)
    rows = you_mod.youcom_search("q")
    assert rows[0]["url"] == "https://ok.example"


def test_youcom_sans_cle(monkeypatch):
    monkeypatch.setattr(you_mod, "get_secret_pool", lambda name: [])
    with pytest.raises(RuntimeError):
        you_mod.youcom_search("q")


def test_parallel_parsing_et_sans_cle(monkeypatch):
    monkeypatch.setattr(par_mod, "get_secret", lambda name: "k1")
    monkeypatch.setattr(
        par_mod.requests, "post",
        lambda url, json=None, headers=None, timeout=None: _Resp(
            {"results": [{"title": "T", "url": "https://p.example",
                          "excerpts": ["un", "deux"]}]}),
    )
    rows = par_mod.parallel_search("q")
    assert rows == [{"title": "T", "url": "https://p.example", "snippet": "un deux"}]
    _no_key(monkeypatch, par_mod)
    with pytest.raises(RuntimeError):
        par_mod.parallel_search("q")


def test_oxylabs_ne_transmet_pas_time_range(monkeypatch):
    monkeypatch.setattr(ox_mod, "get_secret", lambda name: "k1")
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.update(json)
        return _Resp({"results": [{"title": "T", "url": "https://o.example",
                                   "outline": ["a", "b"]}]})

    monkeypatch.setattr(ox_mod.requests, "post", fake_post)
    rows = ox_mod.oxylabs_search("q", time_range="week")
    assert "time_range" not in seen and "freshness" not in seen
    assert rows == [{"title": "T", "url": "https://o.example", "snippet": "a b"}]
    _no_key(monkeypatch, ox_mod)
    with pytest.raises(RuntimeError):
        ox_mod.oxylabs_search("q")


def test_get_secret_pool_ordre_dedup(monkeypatch):
    store = {"YOUCOM_API_KEY": "k1", "YOUCOM_API_KEY_2": "k2",
             "YOUCOM_API_KEY_3": "k2", "YOUCOM_API_KEY_4": ""}
    monkeypatch.setattr(secrets_mod, "get_secret", lambda name: store.get(name, ""))
    assert secrets_mod.get_secret_pool("YOUCOM_API_KEY") == ["k1", "k2"]


def test_get_secret_pool_vide(monkeypatch):
    monkeypatch.setattr(secrets_mod, "get_secret", lambda name: "")
    assert secrets_mod.get_secret_pool("YOUCOM_API_KEY") == []

def test_tavily_status_attr_dabord():
    from sources import tavily as tav_mod

    class FakeResp:
        status_code = 429

    class FakeErr(Exception):
        def __init__(self):
            self.response = FakeResp()

    assert tav_mod._status_of(FakeErr()) == 429
    assert tav_mod._status_of(RuntimeError("tavily 403")) == 403
    assert tav_mod._status_of(RuntimeError("boom")) is None
