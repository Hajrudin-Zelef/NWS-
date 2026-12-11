"""Tests de la telemetrie d'appel source : un resultat vide n'est pas un succes."""

from __future__ import annotations

import pytest

from core import source_telemetry
from core.circuit_breaker import CircuitBreaker


class _Stats:
    def __init__(self):
        self.calls = []

    def record(self, source, success, duration, origin="unknown"):
        self.calls.append({"source": source, "success": success, "duration": duration, "origin": origin})


@pytest.fixture()
def wired(monkeypatch: pytest.MonkeyPatch):
    stats = _Stats()
    breaker = CircuitBreaker(failure_threshold=2, recovery_time=60)
    monkeypatch.setattr(source_telemetry, "source_stats", stats)
    monkeypatch.setattr(source_telemetry, "circuit_breaker", breaker)
    return stats, breaker


def test_results_are_a_success(wired):
    stats, breaker = wired
    outcome = source_telemetry.record_call("tavily_search", [{"url": "u"}], 1.2, origin="search")
    assert outcome == "ok"
    assert stats.calls[-1]["success"] is True
    assert stats.calls[-1]["origin"] == "search"
    assert breaker.allow_request("tavily_search")


def test_empty_results_are_not_a_success(wired):
    stats, _ = wired
    outcome = source_telemetry.record_call("github_search", [], 0.4, origin="search")
    assert outcome == "empty"
    assert stats.calls[-1]["success"] is False


def test_repeated_empty_results_open_the_circuit(wired):
    stats, breaker = wired
    breaker._empty_threshold = 3
    for _ in range(2):
        source_telemetry.record_call("youtube_search", [], 0.1)
    assert breaker.allow_request("youtube_search") is True
    source_telemetry.record_call("youtube_search", [], 0.1)
    assert breaker.allow_request("youtube_search") is False


def test_error_opens_the_circuit_faster(wired):
    stats, breaker = wired
    source_telemetry.record_call("exa_search", [], 0.1, error=True)
    source_telemetry.record_call("exa_search", [], 0.1, error=True)
    assert breaker.allow_request("exa_search") is False


def test_success_resets_empty_streak(wired):
    stats, breaker = wired
    breaker._empty_threshold = 2
    source_telemetry.record_call("ddg", [], 0.1)
    source_telemetry.record_call("ddg", [{"url": "u"}], 0.1)
    source_telemetry.record_call("ddg", [], 0.1)
    assert breaker.allow_request("ddg") is True
