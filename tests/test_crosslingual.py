"""Tests hors ligne de la traduction cross-lingue (FR -> EN)."""

from __future__ import annotations

import pytest

from core import crosslingual


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RAG_CROSSLINGUAL", "1")
    crosslingual.reset()
    yield
    crosslingual.reset()


def test_detection_francais():
    assert crosslingual.looks_french("Combien Alibaba a-t-il prepaye pour du calcul IA ?")
    assert crosslingual.looks_french("Quel est le poids en VRAM de GLM-5.3 ?")
    assert crosslingual.looks_french("Quand Apple vise-t-il la sortie d iOS 27.3 ?")
    assert not crosslingual.looks_french("How much did Alibaba prepay for AI computing?")
    assert not crosslingual.looks_french("GLM-5.3 VRAM requirements")
    assert not crosslingual.looks_french("")


def test_rotation_sans_repetition(monkeypatch: pytest.MonkeyPatch):
    seen: list[str] = []

    def fake_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        seen.append(model)
        return "How much did Alibaba prepay for AI computing?"

    monkeypatch.setattr(crosslingual, "_call", fake_call)
    for i in range(9):
        assert crosslingual.translate(f"Combien Alibaba a-t-il paye {i} ?")
    assert len(seen) == 9
    assert all(a != b for a, b in zip(seen, seen[1:])), seen


def test_relais_intra_etage(monkeypatch: pytest.MonkeyPatch):
    crosslingual._bags[0] = ["m1", "m2", "m3"]
    tried: list[str] = []

    def fake_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        tried.append(model)
        if model == "m1":
            raise RuntimeError("http 429")
        return "What is Sierra's new valuation?"

    monkeypatch.setattr(crosslingual, "_call", fake_call)
    out = crosslingual.translate("Quelle est la valorisation de Sierra ?")
    assert out and out.startswith("What is")
    assert tried[0] == "m1" and tried[1] == "m2"


def test_disjoncteur_apres_trois_echecs(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def fake_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        calls.append(model)
        raise RuntimeError("http 429")

    monkeypatch.setattr(crosslingual, "_call", fake_call)
    for _ in range(3):
        assert crosslingual.translate("Question francaise de test ?") is None
    assert crosslingual.state()["open_until"][0] > 0
    before = len(calls)
    assert crosslingual.translate("Question francaise de test ?") is None
    # l'etage 1 est ouvert : aucun de ses modeles n'est rappele
    tier1_models = set(crosslingual.TIERS[0][0])
    assert not (set(calls[before:]) & tier1_models)


def test_cache_evite_le_second_appel(monkeypatch: pytest.MonkeyPatch):
    calls = {"n": 0}

    def fake_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        calls["n"] += 1
        return "What valuation is Stripe nearing?"

    monkeypatch.setattr(crosslingual, "_call", fake_call)
    first = crosslingual.translate("Quelle valorisation approche Stripe ?")
    second = crosslingual.translate("Quelle valorisation approche Stripe ?")
    assert first == second
    assert calls["n"] == 1


def test_panne_totale_renvoie_none(monkeypatch: pytest.MonkeyPatch):
    def fake_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        raise RuntimeError("down")

    monkeypatch.setattr(crosslingual, "_call", fake_call)
    assert crosslingual.translate("Combien de parametres ?") is None
    assert crosslingual.state()["fails"][0] == 1
    assert crosslingual.state()["fails"][1] == 1


def test_nettoyage_sortie():
    assert crosslingual._clean("</think\nHow much did Alibaba prepay?") == "How much did Alibaba prepay?"
    assert crosslingual._clean("Note: keep entities\n\nHow much did Alibaba prepay?") == "How much did Alibaba prepay?"
    assert crosslingual._clean('"How much did Alibaba prepay?"') == "How much did Alibaba prepay?"


def test_merge_hits_garde_ordre_et_ajoute():
    from routes.rag import _merge_hits

    primary = {"covered": False, "hits": [{"path": "a", "snippet": "A"}]}
    secondary = {"covered": True, "hits": [{"path": "a"}, {"path": "b"}, {"path": "c"}]}
    merged = _merge_hits(primary, secondary, 2)
    assert [h["path"] for h in merged["hits"]] == ["a", "b"]
    assert merged["covered"] is True


def test_mots_cles_retirent_les_mots_interrogatifs():
    assert crosslingual.keywords_en("How much did Alibaba prepay for AI computing?") == "alibaba prepay ai computing"
    assert crosslingual.keywords_en("What is Sierra's new valuation?") == "sierra new valuation"
    assert crosslingual.keywords_en("") == ""


def test_budget_borne_la_traduction(monkeypatch: pytest.MonkeyPatch):
    import time

    def slow_call(tier: int, model: str, query: str, timeout: float | None = None) -> str:
        time.sleep(0.2)
        raise RuntimeError("slow")

    monkeypatch.setattr(crosslingual, "_call", slow_call)
    started = time.monotonic()
    out = crosslingual.translate("Question francaise de test ?", budget_ms=350)
    elapsed = time.monotonic() - started
    assert out is None
    assert elapsed < 1.0, elapsed


def test_traduction_evitee_si_fiche_deja_couverte(monkeypatch: pytest.MonkeyPatch):
    from routes import rag

    monkeypatch.setenv("RAG_CROSSLINGUAL", "1")
    assert rag._should_translate(
        {"covered": True, "bm25Top": 12.0}, "le modele Beam est-il sorti ?"
    ) is False
    assert rag._should_translate(
        {"covered": True, "bm25Top": 5.0}, "le modele Beam est-il sorti ?"
    ) is True
    assert rag._should_translate(
        {"covered": False, "bm25Top": 0.0}, "le modele Beam est-il sorti ?"
    ) is True
    assert rag._should_translate(
        {"covered": True, "bm25Top": 12.0}, "model beam release"
    ) is False
