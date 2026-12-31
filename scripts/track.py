# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["mlflow-skinny==3.19.0", "sqlalchemy>=2,<3", "alembic>=1.14,<2"]
# ///
"""Record an offline selection study in a local SQLite-backed MLflow experiment."""

import os
import json
import hashlib
from pathlib import Path


def record(report, root):
    os.environ["MLFLOW_ENABLE_TELEMETRY"] = "false"
    from mlflow.tracking import MlflowClient

    content = report.read_bytes()
    results = json.loads(content)
    if results.get("scope") != "BFCL V4 offline function-name selection only":
        raise ValueError("Expected a selection-study report")
    root = root.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    uri = "sqlite:///" + str(root / "mlflow.db")
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    name = "AEGIS-MESH-BFCL-selection"
    experiment = client.get_experiment_by_name(name)
    eid = (
        experiment.experiment_id
        if experiment
        else client.create_experiment(
            name, artifact_location=(root / "artifacts").as_uri()
        )
    )
    run = client.create_run(
        eid, tags={"report_sha256": hashlib.sha256(content).hexdigest()}
    )
    rid = run.info.run_id
    try:
        for param in ("selected", "seed", "threshold", "wheel_sha256"):
            client.log_param(rid, param, results[param])
        metrics = {f"test.{k}": v for k, v in results["test"].items()}
        for model, scores in results["validation"].items():
            metrics.update({f"validation.{model}.{k}": v for k, v in scores.items()})
        for policy, info in results["policies"].items():
            metrics.update(
                {f"policy.{policy}.{k}": info[k] for k in ("correct", "checks")}
            )
        for metric, value in metrics.items():
            client.log_metric(rid, metric, value)
        client.log_artifact(rid, str(report))
        if client.get_run(rid).data.metrics != metrics:
            raise RuntimeError("MLflow read-back mismatch")
        client.set_terminated(rid)
    except Exception:
        client.set_terminated(rid, status="FAILED")
        raise
    return rid, len(metrics)


if __name__ == "__main__":
    print(record(Path("runs/bfcl/report.json"), Path("runs/tracking")))
