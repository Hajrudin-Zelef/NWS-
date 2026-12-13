"""Logs P0 : format texte/JSON et redaction configurable."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import logging_setup

TOKEN = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _configure(tmp_path: Path, **kwargs) -> dict:
    return logging_setup.configure_logging(
        log_dir=tmp_path / "logs",
        level="INFO",
        console=False,
        force=True,
        **kwargs,
    )


def test_text_disables_app_jsonl_but_keeps_audit(tmp_path: Path):
    paths = _configure(tmp_path, log_format="text")
    logging_setup.log_event(
        logging.getLogger("websearch-agent"), "test.text", msg="bonjour"
    )
    logging_setup.log_event(
        logging.getLogger("websearch-agent.audit"),
        "audit.test",
        level=logging.WARNING,
        msg="action",
    )
    assert not Path(paths["app"]).exists()
    assert "bonjour" in Path(paths["legacy_app"]).read_text(encoding="utf-8")
    assert Path(paths["audit"]).exists()


def test_json_format_writes_jsonl(tmp_path: Path):
    paths = _configure(tmp_path, log_format="json")
    logging_setup.log_event(logging.getLogger("websearch-agent"), "test.json", msg="bonjour")
    assert '"event": "test.json"' in Path(paths["app"]).read_text(encoding="utf-8")


def test_redaction_off_keeps_emails_but_masks_secrets(tmp_path: Path):
    paths = _configure(tmp_path, log_format="json", redaction=False)
    logging_setup.log_event(
        logging.getLogger("websearch-agent"),
        "test.pii",
        msg=f"contact alice@example.com token {TOKEN}",
    )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "alice@example.com" in raw
    assert TOKEN not in raw


def test_redaction_on_masks_emails_and_secrets(tmp_path: Path):
    paths = _configure(tmp_path, log_format="json", redaction=True)
    logging_setup.log_event(
        logging.getLogger("websearch-agent"),
        "test.pii",
        msg=f"contact alice@example.com token {TOKEN}",
    )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "alice@example.com" not in raw
    assert TOKEN not in raw
