import os
import json
import pytest
from aegis_mesh.database.audit import migrate, recent
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.schemas.tasks import Halt, Task


def task(tool):
    return Task(goal="test", document="private-sentinel", actions=[{"tool": tool}])


def test_required(monkeypatch):
    monkeypatch.setenv("MESH_REQUIRE_DB", "1")
    monkeypatch.delenv("MESH_DATABASE_URL", raising=False)
    with pytest.raises(Halt, match="audit_unavailable"):
        run_task(task("text_stats"))


@pytest.mark.skipif(not os.getenv("TEST_PG_URL"), reason="requires isolated PostgreSQL")
def test_durable_journal(monkeypatch):
    monkeypatch.setenv("MESH_DATABASE_URL", os.environ["TEST_PG_URL"])
    migrate()
    migrate()
    result = run_task(task("text_stats"))
    with pytest.raises(Halt):
        run_task(task("shell"))
    failed, ok = recent(2)
    assert failed["status"] == "failed"
    assert failed["trace"][-1]["status"] == "permission_denied"
    assert ok["execution_id"] == result.execution_id
    assert [s["step"] for s in ok["trace"]] == [1, 2, 3, 4]
    assert "private-sentinel" not in json.dumps(ok["trace"])
