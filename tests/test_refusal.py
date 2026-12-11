"""
Detection de refus : une reponse courte et juste n'est pas un refus.

Constate dans l'UI : le badge "Reponse refusee" apparaissait sur des reponses
valides de moins de 15 mots sans citation.
"""

from routes.api import _is_refusal


def test_short_valid_answer_is_not_a_refusal():
    assert _is_refusal("Oui, c'est exact.") is False


def test_empty_answer_is_a_refusal():
    assert _is_refusal("") is True
    assert _is_refusal("   ") is True


def test_explicit_refusal_is_detected():
    assert _is_refusal("Je ne trouve pas cette information dans mes sources.") is True
    assert _is_refusal("Desole, je ne peux pas repondre a cette demande.") is True


def test_good_answer_with_citations_is_not_a_refusal():
    assert _is_refusal("Fable 5.1 est sorti le 1er septembre 2026 [1].") is False
