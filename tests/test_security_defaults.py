"""Garde-fous des défauts de sécurité et des webhooks signés."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_production_defaults_are_closed():
    server = (ROOT / "server.py").read_text(encoding="utf-8")
    api = (ROOT / "routes" / "api.py").read_text(encoding="utf-8")
    assert '_PUBLIC_DOCS_DEFAULT = "false" if ENVIRONMENT == "production"' in server
    assert '_DEFAULT_ANON = "false" if ENVIRONMENT == "production"' in api
    assert 'if ENVIRONMENT == "production":\n        _cors_origins = []' in server


def test_webhooks_are_signed_and_retried():
    events = (ROOT / "core" / "events.py").read_text(encoding="utf-8")
    assert "X-NWS-Signature" in events
    assert "hmac.new" in events
    assert "for attempt in range(max_attempts)" in events
    assert "_webhook_events()" in events
    assert "_webhook_retries()" in events
    assert "WEBHOOK_SECRET" in events
