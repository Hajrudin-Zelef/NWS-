"""Échantillonnage des logs INFO/DEBUG."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import logging_setup


def _configure(tmp_path: Path, sampling: float) -> dict:
    return logging_setup.configure_logging(
        log_dir=tmp_path / "logs",
        level="INFO",
        json_mode=True,
        console=False,
        force=True,
        sampling=sampling,
    )


def test_sampling_zero_drops_info_and_keeps_warning(tmp_path: Path):
    paths = _configure(tmp_path, 0.0)
    logger = logging.getLogger("websearch-agent")
    logging_setup.log_event(logger, "test.info", msg="message-info")
    logging_setup.log_event(
        logger, "test.warning", level=logging.WARNING, msg="message-warning"
    )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "message-info" not in raw
    assert "message-warning" in raw


def test_sampling_full_keeps_info(tmp_path: Path):
    paths = _configure(tmp_path, 1.0)
    logging_setup.log_event(
        logging.getLogger("websearch-agent"), "test.info", msg="message-info"
    )
    raw = Path(paths["app"]).read_text(encoding="utf-8")
    assert "message-info" in raw
