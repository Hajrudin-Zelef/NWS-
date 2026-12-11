"""
Tests de redaction : aucun secret ne doit atteindre les fichiers de log.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from core import logging_setup


def _configure(tmp_path: Path) -> dict:
    return logging_setup.configure_logging(
        log_dir=tmp_path / "logs",
        level="INFO",
        json_mode=True,
        console=False,
        force=True,
    )


def _last(path: str) -> dict:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return json.loads(lines[-1])


def test_github_token_is_redacted(tmp_path: Path):
    paths = _configure(tmp_path)
    token = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    logging_setup.log_event(logging.getLogger("websearch-agent"), "test.secret", msg=f"token={token}")
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert token not in raw
    assert "***" in _last(paths["app"])["msg"]


def test_bearer_and_sk_are_redacted(tmp_path: Path):
    paths = _configure(tmp_path)
    logging_setup.log_event(
        logging.getLogger("websearch-agent"),
        "test.secret",
        msg="Authorization: Bearer abcdef1234567890 et cle sk-or-v1-abcdefghijklmnop",
    )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "abcdef1234567890" not in raw
    assert "sk-or-v1-abcdefghijklmnop" not in raw


def test_sensitive_field_names_are_redacted(tmp_path: Path):
    paths = _configure(tmp_path)
    logging_setup.log_event(
        logging.getLogger("websearch-agent"),
        "test.secret",
        msg="champs",
        authorization="Bearer xyz",
        password="motdepasse",
        nested={"api_key": "secret-value", "ok": "visible"},
    )
    record = _last(paths["app"])
    assert record["authorization"] == "***"
    assert record["password"] == "***"
    assert record["nested"]["api_key"] == "***"
    assert record["nested"]["ok"] == "visible"


def test_exception_message_is_redacted(tmp_path: Path):
    paths = _configure(tmp_path)
    try:
        raise RuntimeError("echec avec ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    except RuntimeError:
        logging_setup.log_event(
            logging.getLogger("websearch-agent"), "test.error", level=logging.ERROR,
            msg="erreur", exc_info=True,
        )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" not in raw
    record = _last(paths["app"])
    assert record["exc_type"] == "RuntimeError"


def test_audit_stream_is_redacted(tmp_path: Path):
    paths = _configure(tmp_path)
    logging_setup.log_event(
        logging.getLogger("websearch-agent.audit"), "audit.test",
        msg="action", token="ghp_ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ",
    )
    raw = Path(paths["audit"]).read_text(encoding="utf-8")
    assert "ghp_ZZZZZZZZ" not in raw
