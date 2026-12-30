"""Small allowlisted telemetry. Task and tool contents stay out of events."""

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from collections.abc import Callable
from aegis_mesh.core.observability import logger
from aegis_mesh.schemas.tasks import Halt


@dataclass
class Run:
    execution_id: str
    sink: Callable | None = None
    events: list = field(default_factory=list)
    calls: int = 0

    def record(self, agent, start, status, **meta):
        row = dict(
            event="agent_step",
            execution_id=self.execution_id,
            step=len(self.events) + 1,
            agent=agent,
            status=status,
            timestamp=datetime.now(UTC).isoformat(),
            duration_ms=round((perf_counter() - start) * 1000, 3),
            **meta,
        )
        self.events.append(row)
        logger.log(logging.INFO if status == "ok" else logging.ERROR, json.dumps(row))
        if self.sink:
            try:
                self.sink(row)
            except Exception as exc:
                raise Halt("audit_unavailable") from exc


def traced(run, name, fn):
    def wrapped(state):
        start = perf_counter()
        meta = {"prior_steps": len(run.events), "prior_calls": run.calls}
        status = "internal_error"
        try:
            result = fn(state, meta)
            status = "ok"
            return result
        except Halt as exc:
            status = str(exc)
            raise
        finally:
            run.record(name, start, status, **meta)

    return wrapped
