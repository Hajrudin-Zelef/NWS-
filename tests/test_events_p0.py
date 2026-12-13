"""Webhooks P0 : filtre d'evenements et nombre de tentatives."""

from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import AsyncMock, Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core.events as events


def _run(coro):
    return asyncio.run(coro)


def _prepare(monkeypatch, *, events_list=None, retries: int = 0):
    def fake_setting(section, key, default=None):
        if (section, key) == ("developer", "webhooks_enabled"):
            return True
        if (section, key) == ("developer", "webhook_url"):
            return "https://example.com/hook"
        if (section, key) == ("developer", "webhook_events"):
            return events_list if events_list is not None else default
        if (section, key) == ("developer", "webhook_retries"):
            return retries
        return default

    monkeypatch.setattr(events, "_get_setting", fake_setting)
    monkeypatch.setattr(
        events,
        "validate_url_for_fetch",
        lambda url: {"safe": True, "resolved_ips": ["127.0.0.1"]},
    )
    monkeypatch.setattr(events, "_log_delivery", Mock())
    post = AsyncMock(return_value=(200, ""))
    monkeypatch.setattr(events, "_post_webhook", post)
    return post


def test_event_not_selected_is_not_sent(monkeypatch):
    post = _prepare(monkeypatch, events_list=["chat.completed"])
    _run(events.fire_webhook("search.completed", {}))
    post.assert_not_called()


def test_wildcard_alert_matches(monkeypatch):
    post = _prepare(monkeypatch, events_list=["alert.*"])
    _run(events.fire_webhook("alert.disk", {}))
    post.assert_called_once()


def test_empty_event_list_sends_nothing(monkeypatch):
    post = _prepare(monkeypatch, events_list=[])
    _run(events.fire_webhook("chat.completed", {}))
    post.assert_not_called()


def test_default_events_do_not_include_chat_error(monkeypatch):
    post = _prepare(monkeypatch, events_list=None)
    _run(events.fire_webhook("chat.error", {}))
    post.assert_not_called()
    _run(events.fire_webhook("chat.completed", {}))
    post.assert_called_once()


def test_retries_are_applied(monkeypatch):
    post = _prepare(monkeypatch, events_list=["chat.completed"], retries=1)
    post.return_value = (500, "")
    _run(events.fire_webhook("chat.completed", {}))
    assert post.call_count == 2


def test_zero_retries_means_single_attempt(monkeypatch):
    post = _prepare(monkeypatch, events_list=["chat.completed"], retries=0)
    post.return_value = (500, "")
    _run(events.fire_webhook("chat.completed", {}))
    assert post.call_count == 1


def test_test_webhook_bypasses_event_filter(monkeypatch):
    post = _prepare(monkeypatch, events_list=[])
    result = _run(events.send_test_webhook("https://example.com/hook"))
    assert result["ok"] is True
    post.assert_called_once()
