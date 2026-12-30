import json
import logging
from io import StringIO
from uuid import UUID

import pytest

from aegis_mesh.core.observability import (
    configure_logging,
    logger,
    track_execution,
)


@pytest.fixture(autouse=True)
def log_stream(monkeypatch):
    """Create an isolated in-memory logging stream."""

    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "level", logging.NOTSET)
    monkeypatch.setattr(logger, "propagate", True)
    monkeypatch.setenv("AEGIS_LOG_LEVEL", "INFO")

    configure_logging()

    stream = StringIO()
    logger.handlers[0].setStream(stream)

    return stream


def read_logs(log_stream):
    """Convert JSON log records into dictionaries."""

    output = log_stream.getvalue()

    return [
        json.loads(line)
        for line in output.splitlines()
        if line.strip()
    ]


def test_execution_id():
    with track_execution() as execution_id:
        assert UUID(execution_id).version == 4


def test_unique_execution_ids():
    with track_execution() as first_id:
        pass

    with track_execution() as second_id:
        pass

    assert first_id != second_id


def test_successful_execution(log_stream):
    with track_execution() as execution_id:
        pass

    logs = read_logs(log_stream)

    assert len(logs) == 2
    assert logs[0]["event"] == "workflow_started"
    assert logs[1]["event"] == "workflow_completed"

    assert logs[0]["execution_id"] == execution_id
    assert logs[1]["execution_id"] == execution_id


def test_failed_execution(log_stream):
    with pytest.raises(ValueError):
        with track_execution():
            raise ValueError("Simulated failure")

    logs = read_logs(log_stream)

    assert len(logs) == 2
    assert logs[1]["event"] == "workflow_failed"
    assert logs[1]["level"] == "ERROR"
    assert logs[1]["error_type"] == "ValueError"


def test_execution_duration(log_stream):
    with track_execution():
        pass

    logs = read_logs(log_stream)

    assert logs[1]["duration_ms"] >= 0


def test_sensitive_message_excluded(log_stream):
    with pytest.raises(ValueError):
        with track_execution():
            raise ValueError("FAKE_SECRET_12345")

    output = log_stream.getvalue()

    assert "FAKE_SECRET_12345" not in output
    assert "workflow_failed" in output


def test_no_duplicate_logging(log_stream):
    configure_logging()
    configure_logging()

    with track_execution():
        pass

    logs = read_logs(log_stream)

    assert len(logs) == 2