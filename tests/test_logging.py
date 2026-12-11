"""
Tests du socle de journalisation : JSONL, request_id, niveaux, rotation, purge.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from core import logging_setup


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _configure(tmp_path: Path, **kwargs):
    return logging_setup.configure_logging(
        log_dir=tmp_path / "logs",
        level="INFO",
        json_mode=True,
        console=False,
        force=True,
        **kwargs,
    )


def test_json_formatter_emits_expected_fields(tmp_path: Path):
    paths = _configure(tmp_path)
    logger = logging.getLogger("websearch-agent")
    logging_setup.log_event(logger, "test.event", msg="bonjour", foo="bar")
    records = _read(Path(paths["app"]))
    assert records, "aucune ligne JSON ecrite"
    record = records[-1]
    for key in ("ts", "level", "logger", "event", "msg", "request_id"):
        assert key in record
    assert record["event"] == "test.event"
    assert record["msg"] == "bonjour"
    assert record["foo"] == "bar"


def test_request_id_propagates(tmp_path: Path):
    paths = _configure(tmp_path)
    token = logging_setup.request_id_var.set("req-abc123")
    try:
        logging_setup.log_event(logging.getLogger("websearch-agent"), "test.request", msg="ok")
    finally:
        logging_setup.request_id_var.reset(token)
    record = _read(Path(paths["app"]))[-1]
    assert record["request_id"] == "req-abc123"


def test_module_levels_are_applied(tmp_path: Path):
    _configure(tmp_path, module_levels={"websearch-agent.corpus": "DEBUG"})
    assert logging.getLogger("websearch-agent").level == logging.INFO
    assert logging.getLogger("websearch-agent.corpus").level == logging.DEBUG


def test_reconfigure_does_not_duplicate_handlers(tmp_path: Path):
    _configure(tmp_path)
    count_first = len(logging.getLogger("websearch-agent").handlers)
    _configure(tmp_path)
    count_second = len(logging.getLogger("websearch-agent").handlers)
    assert count_first == count_second


def test_corpus_has_its_own_stream(tmp_path: Path):
    paths = _configure(tmp_path)
    logging_setup.log_event(logging.getLogger("websearch-agent.corpus"), "corpus.test", msg="index")
    corpus_records = _read(Path(paths["corpus"]))
    assert corpus_records[-1]["event"] == "corpus.test"
    app_events = [record["event"] for record in _read(Path(paths["app"]))]
    assert "corpus.test" not in app_events


def test_legacy_text_logs_are_kept(tmp_path: Path):
    paths = _configure(tmp_path)
    logging_setup.log_event(logging.getLogger("websearch-agent"), "legacy.test", msg="lisible")
    logging_setup.log_event(logging.getLogger("websearch-agent.audit"), "audit.test", level=logging.WARNING, msg="action")
    legacy = Path(paths["legacy_app"]).read_text(encoding="utf-8")
    audit_legacy = Path(paths["legacy_audit"]).read_text(encoding="utf-8")
    assert "legacy.test" in legacy
    assert "audit.test" in audit_legacy


def test_purge_old_logs(tmp_path: Path):
    paths = _configure(tmp_path)
    active = Path(paths["app"])
    logging_setup.log_event(logging.getLogger("websearch-agent"), "purge.test", msg="x")

    rotated = Path(str(active) + ".1")
    rotated.write_text("{}\n", encoding="utf-8")
    stale = time.time() - (40 * 86400)
    os.utime(rotated, (stale, stale))

    removed = logging_setup.purge_old_logs(log_dir=tmp_path / "logs", days=30)
    assert removed >= 1
    assert not rotated.exists()
    # Le flux actif n'est jamais coupe par la purge.
    assert active.exists()


def test_thread_exception_is_logged(tmp_path: Path):
    import threading
    import time

    from fastapi import FastAPI

    paths = _configure(tmp_path)
    previous = threading.excepthook
    try:
        logging_setup.install_exception_hooks(FastAPI())
        worker = threading.Thread(target=lambda: (_ for _ in ()).throw(RuntimeError("thread boom")), name="test-worker")
        worker.start()
        worker.join()
        time.sleep(0.05)
    finally:
        threading.excepthook = previous
    events = [record["event"] for record in _read(Path(paths["app"]))]
    assert "thread.exception" in events
