"""Feature flags runtime : defauts et kill switches."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import features


def _patch(monkeypatch, flags: dict) -> None:
    def fake_setting(section, key, default=None):
        if (section, key) == ("developer", "feature_flags"):
            return flags
        return default

    monkeypatch.setattr(features, "_get_setting", fake_setting)


def test_defaults_keep_features_enabled(monkeypatch):
    _patch(monkeypatch, {})
    assert features.streaming() is True
    assert features.rag() is True
    assert features.deepsearch() is True
    assert features.debug() is False


def test_flags_override_defaults(monkeypatch):
    _patch(monkeypatch, {"streaming": False, "rag": False, "deepsearch": False, "debug": True})
    assert features.streaming() is False
    assert features.rag() is False
    assert features.deepsearch() is False
    assert features.debug() is True


def test_anonymous_priority(monkeypatch):
    _patch(monkeypatch, {})
    assert features.anonymous(True) is True
    assert features.anonymous(False) is False

    _patch(monkeypatch, {"anonymous": True})
    assert features.anonymous(False) is True

    _patch(monkeypatch, {"anonymous": False})
    assert features.anonymous(True) is False


def test_snapshot_includes_defaults(monkeypatch):
    _patch(monkeypatch, {"rag": False})
    snapshot = features.snapshot()
    assert snapshot["streaming"] is True
    assert snapshot["rag"] is False
    assert "anonymous" in snapshot
