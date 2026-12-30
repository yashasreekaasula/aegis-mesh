import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from aegis_mesh.core.config import get_settings


logger = logging.getLogger("aegis_mesh.execution")


def configure_logging() -> None:
    """Configure the application's execution logger."""

    settings = get_settings()

    logger.setLevel(settings.log_level)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)


def _emit_event(
    execution_id: str,
    event: str,
    level: int,
    duration_ms: float | None = None,
    error_type: str | None = None,
) -> None:
    """Write a structured execution event."""

    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": logging.getLevelName(level),
        "execution_id": execution_id,
        "event": event,
    }

    if duration_ms is not None:
        record["duration_ms"] = round(duration_ms, 3)

    if error_type is not None:
        record["error_type"] = error_type

    logger.log(level, json.dumps(record))


@contextmanager
def track_execution() -> Iterator[str]:
    """Track workflow execution, duration and failures."""

    execution_id = str(uuid4())

    start_time = perf_counter()

    _emit_event(
        execution_id=execution_id,
        event="workflow_started",
        level=logging.INFO,
    )

    try:
        yield execution_id

    except Exception as exc:
        duration_ms = (perf_counter() - start_time) * 1000

        _emit_event(
            execution_id=execution_id,
            event="workflow_failed",
            level=logging.ERROR,
            duration_ms=duration_ms,
            error_type=type(exc).__name__,
        )

        raise

    else:
        duration_ms = (perf_counter() - start_time) * 1000

        _emit_event(
            execution_id=execution_id,
            event="workflow_completed",
            level=logging.INFO,
            duration_ms=duration_ms,
        )