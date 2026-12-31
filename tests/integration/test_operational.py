import json
import os
import secrets
from pathlib import Path
import pytest

from aegis_mesh.database.audit import migrate
from aegis_mesh.evaluation.trace_export import export, samples
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.risk.operational import FEATURES, TARGET, Profile
from aegis_mesh.schemas.tasks import Task, Halt


def task(value):
    return Task(document=value, goal="Measure", actions=[{"tool": "integer_stats"}])


def test_export_pairs(monkeypatch):
    monkeypatch.setenv("MESH_GROUP_KEY", secrets.token_hex(32))
    data = []
    run_task(task("[2]"), sink=data.append)
    (first,) = samples(data)
    assert first["failed"] == 0
    assert set(first["context"]) == {
        "prior_calls",
        "prior_steps",
        "input_chars",
        "tool",
    }
    assert not list(samples(data[:-1]))
    data[-1]["status"] = "verification_failed"
    assert next(samples(data))["failed"] == 1
    data[-1]["execution_id"] = "another"
    assert not list(samples(data))
    data.clear()
    with pytest.raises(Halt):
        run_task(task("private unparseable text"), sink=data.append)
    (failed,) = samples(data)
    assert failed["failed"] == 1
    assert "private" not in json.dumps(failed)


def test_ungrouped(monkeypatch):
    monkeypatch.delenv("MESH_GROUP_KEY", raising=False)
    rows = []
    run_task(task("[2]"), sink=rows.append)
    assert not list(samples(rows))


def test_reject_study_artifact(monkeypatch):
    monkeypatch.setenv("MESH_RISK_PROFILE", str(Path("reports/selection.json")))
    with pytest.raises(Halt, match="policy_unavailable"):
        run_task(task("[2]"))


@pytest.mark.parametrize("threshold,check", [(0.2, "independent"), (0.9, "replay")])
def test_selection(monkeypatch, tmp_path, threshold, check):
    # A test-only constant probability to check both sides of the policy threshold.
    p = Profile(
        target=TARGET,
        version="contract",
        features=list(FEATURES),
        mean=[0.0] * len(FEATURES),
        scale=[1.0] * len(FEATURES),
        coefficients=[0.0] * len(FEATURES),
        intercept=0.0,
        threshold=threshold,
    )
    name = tmp_path / "policy.json"
    name.write_text(p.model_dump_json())
    monkeypatch.setenv("MESH_RISK_PROFILE", str(name))
    rows = []
    result = run_task(task("[2]"), sink=rows.append)
    assert result.observations[0].check == check
    assert rows[2]["risk"] == 0.5
    assert rows[2]["model_version"] == "contract"


def test_fit_contract():
    pytest.importorskip("sklearn")
    from aegis_mesh.risk.fit import fit

    with pytest.raises(ValueError):
        fit([], "test", 0.4)
    # Mathematical contract only. No project metrics or artifacts from test vectors.
    rows = [
        dict(
            execution_id=str(i),
            step=3,
            group=str(i // 2),
            failed=i % 2,
            target=TARGET,
            context=dict(
                tool="text_stats", prior_steps=2, prior_calls=0, input_chars=i + 1
            ),
        )
        for i in range(160)
    ]
    profile, scores = fit(rows, "test", 0.4)
    assert scores["train"] + scores["test"] == len(rows)
    assert profile.model_validate_json(profile.model_dump_json()) == profile
    with pytest.raises(ValueError):
        fit(rows + rows, "test", 0.4)


@pytest.mark.skipif(not os.getenv("TEST_PG_URL"), reason="requires isolated PostgreSQL")
def test_pg_export(monkeypatch, tmp_path):
    monkeypatch.setenv("MESH_DATABASE_URL", os.environ["TEST_PG_URL"])
    monkeypatch.setenv("MESH_GROUP_KEY", secrets.token_hex(32))
    migrate()
    x = run_task(task("[2]"))
    y = run_task(task("[2]"))
    with pytest.raises(Halt):
        run_task(task("incompatible"))
    path = tmp_path / "traces.jsonl"
    assert export(path) >= 3
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    pair = [
        r
        for r in rows
        if r["execution_id"] in {str(x.execution_id), str(y.execution_id)}
    ]
    assert len(pair) == 2 and pair[0]["group"] == pair[1]["group"]
    assert rows[-1]["failed"] == 1
    with pytest.raises(FileExistsError):
        export(path)
