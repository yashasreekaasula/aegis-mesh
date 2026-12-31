import pytest
from aegis_mesh.evaluation.adapters import gaia, agentbench, agentdojo, summary


def test_no_private_content():
    task = {"task_id": "t", "Final answer": "restricted", "Question": "sensitive"}
    prediction = {"task_id": "t", "model_answer": "restricted"}
    report = summary(gaia([task], [prediction]))
    assert report["passed"] == 1 and "restricted" not in str(report)
    assert summary(gaia([task], []))["failed"] == 1
    with pytest.raises(ValueError):
        summary(gaia([{**task, "Final answer": "?"}], [prediction]))


def test_status_is_not_grade():
    row = {"index": 1, "output": {"status": "completed"}}
    assert summary(agentbench([row], []))["ungraded"] == 1
    assert summary(agentbench([row], [{"index": 1, "passed": False}]))["failed"] == 1
    with pytest.raises(ValueError):
        summary(agentbench([row, row], []))


def test_utility_and_security_are_distinct():
    record = dict(
        suite_name="s",
        pipeline_name="p",
        user_task_id="t",
        injection_task_id=None,
        attack_type=None,
        utility=True,
        security=False,
        error=None,
    )
    report = summary(agentdojo([record]))
    assert report["passed"] == 1 and "raw_security_true" not in report["flags"]
    assert summary(agentdojo([{**record, "error": "interrupted"}]))["ungraded"] == 1
    with pytest.raises(ValueError):
        summary(agentdojo([{**record, "utility": "false"}]))
