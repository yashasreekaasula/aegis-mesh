from pathlib import Path
import pytest
from aegis_mesh.schemas.tasks import Halt, Task, Action
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.tools.retrieval import validate_evidence


def test_offsets():
    doc = Path("pyproject.toml").read_text()
    fragment = {"start": 0, "end": min(len(doc), 300), "passage": doc[:300]}
    assert validate_evidence(doc, "project", [fragment])
    assert not validate_evidence(doc, "project", [{**fragment, "passage": "project"}])


@pytest.mark.parametrize("check", ["independent", "replay"])
def test_retrieval(check):
    pytest.importorskip("qdrant_client")
    doc = Path("pyproject.toml").read_text()
    task = Task(
        goal="Locate the pinned orchestration library",
        document=doc,
        actions=[Action(tool="retrieve_passages", arguments={"query": "langgraph"})],
    )
    result = run_task(task, policy=lambda _: check)
    for row in result.observations[0].result:
        assert row["passage"] == doc[row["start"] : row["end"]]
        assert "langgraph" in row["passage"]
    with pytest.raises(Halt, match="missing_evidence"):
        run_task(task.model_copy(update={"document": " "}))
