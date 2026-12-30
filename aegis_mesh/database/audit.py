"""PostgreSQL audit journal. Only structured metadata is stored."""

import os
from contextlib import contextmanager
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row
from aegis_mesh.schemas.tasks import Halt


def connect():
    url = os.getenv("MESH_DATABASE_URL")
    if not url:
        raise Halt("audit_unavailable")
    return psycopg.connect(
        url,
        connect_timeout=5,
        autocommit=True,
        row_factory=dict_row,
        options="-c statement_timeout=5000",
    )


def migrate():
    with connect() as db:
        with db.transaction():
            db.execute(Path(__file__).with_name("schema.sql").read_text())


@contextmanager
def journal(execution_id, sink):
    if (
        "MESH_DATABASE_URL" not in os.environ
        and os.getenv("MESH_REQUIRE_DB", "0") == "0"
    ):
        yield sink
        return
    try:
        with connect() as db:
            db.execute(
                "INSERT INTO executions(execution_id,status,version) VALUES (%s,'running',%s)",
                (execution_id, os.getenv("MESH_VERSION", "development")),
            )

            def save(row):
                db.execute(
                    "INSERT INTO agent_traces VALUES (%s,%s,%s,%s,%s,%s)",
                    (
                        execution_id,
                        row["step"],
                        row["agent"],
                        row["status"],
                        row["duration_ms"],
                        Jsonb(row),
                    ),
                )
                if sink:
                    sink(row)

            error = None
            try:
                yield save
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                db.execute(
                    "UPDATE executions SET finished_at=clock_timestamp(),status=%s,error_type=%s WHERE execution_id=%s",
                    ("failed" if error else "completed", error, execution_id),
                )
    except psycopg.Error as exc:
        raise Halt("audit_unavailable") from exc


def recent(limit=50):
    try:
        with connect() as db:
            return db.execute(
                """SELECT e.*,
                 EXTRACT(EPOCH FROM (finished_at-started_at))*1000 AS elapsed_ms,
                 COALESCE((SELECT jsonb_agg(t.detail ORDER BY t.step) FROM agent_traces t
                 WHERE t.execution_id=e.execution_id),'[]'::jsonb) AS trace
                 FROM executions e ORDER BY started_at DESC LIMIT %s""",
                (limit,),
            ).fetchall()
    except psycopg.Error as exc:
        raise Halt("audit_unavailable") from exc


if __name__ == "__main__":
    migrate()
