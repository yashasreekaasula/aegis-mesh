"""Stream labeled tool/check pairs from the operational journal to private JSONL."""

import argparse
import json
from pathlib import Path

from aegis_mesh.database.audit import connect
from aegis_mesh.risk.operational import TARGET, vector


def samples(events):
    """Skip incomplete operations and infrastructure failures instead of guessing."""
    for i, event in enumerate(events):
        if event["agent"] != "invoke_tool" or not event.get("task_group"):
            continue
        if event["status"] in {"output_limit", "invalid_tool_input"}:
            failed = True
        elif event["status"] == "ok" and i + 1 < len(events):
            verification = events[i + 1]
            if (
                verification["agent"] != "verify"
                or verification.get("tool") != event["tool"]
                or verification["step"] != event["step"] + 1
                or verification["execution_id"] != event["execution_id"]
                or verification["status"] not in {"ok", "verification_failed"}
            ):
                continue
            failed = verification["status"] != "ok"
        else:
            continue
        vector(event)
        yield {
            "target": TARGET,
            "execution_id": event["execution_id"],
            "step": event["step"],
            "group": event["task_group"],
            "failed": int(failed),
            "context": {
                k: event[k]
                for k in ("prior_steps", "prior_calls", "input_chars", "tool")
            },
        }


def export(path):
    count = 0
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as db, db.transaction(), db.cursor(name="events") as reader:
        reader.execute("""SELECT jsonb_agg(t.detail ORDER BY t.step) AS events
            FROM agent_traces t JOIN executions e USING(execution_id)
            WHERE e.status IN ('completed','failed') GROUP BY e.execution_id,e.started_at
            ORDER BY e.started_at,e.execution_id""")
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            for record in reader:
                for row in samples(record["events"]):
                    file.write(json.dumps(row, allow_nan=False) + "\n")
                    count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(export(parser.parse_args().output), "eligible operations")
