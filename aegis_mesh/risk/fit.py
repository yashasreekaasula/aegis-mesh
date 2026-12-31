"""Fit an opt-in review candidate. Never replace or activate a deployed model."""

import argparse
import json
import hashlib
from pathlib import Path
from uuid import uuid4
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, average_precision_score, roc_auc_score
from sklearn.preprocessing import StandardScaler
from aegis_mesh.risk.operational import Profile, TARGET, FEATURES, vector


def fit(rows, version, threshold):
    if not rows:
        raise ValueError("No labeled operations")
    keys = set()
    groups = {}
    for r in rows:
        key = (r["execution_id"], r["step"])
        if (
            key in keys
            or r["target"] != TARGET
            or not r["group"]
            or r["failed"] not in (0, 1)
            or groups.setdefault(r["execution_id"], r["group"]) != r["group"]
        ):
            raise ValueError("Invalid label, duplicate or inconsistent group")
        keys.add(key)
    buckets = [
        int(hashlib.sha256(r["group"].encode()).hexdigest(), 16) % 5 for r in rows
    ]
    train = np.array(buckets) != 0
    x = np.asarray([vector(r["context"]) for r in rows])
    y = np.asarray([r["failed"] for r in rows])
    for mask in (train, ~train):
        if (
            len({r["group"] for r, keep in zip(rows, mask, strict=True) if keep}) < 5
            or min(np.bincount(y[mask], minlength=2)) < 5
        ):
            raise ValueError(
                "Insufficient evidence: each partition requires at least five groups and five of each outcome"
            )
    scaler = StandardScaler().fit(x[train])
    model = LogisticRegression(max_iter=1000).fit(scaler.transform(x[train]), y[train])
    profile = Profile(
        target=TARGET,
        version=version,
        features=list(FEATURES),
        threshold=threshold,
        mean=scaler.mean_.tolist(),
        scale=scaler.scale_.tolist(),
        coefficients=model.coef_[0].tolist(),
        intercept=float(model.intercept_[0]),
    )
    pred = model.predict_proba(scaler.transform(x[~train]))[:, 1]
    inferred = [
        profile.decide(r["context"])["risk"]
        for r, keep in zip(rows, train, strict=True)
        if not keep
    ]
    np.testing.assert_allclose(pred, inferred, atol=1e-10)
    truth = y[~train]
    return profile, dict(
        train=int(train.sum()),
        test=len(truth),
        brier=float(brier_score_loss(truth, pred)),
        roc_auc=float(roc_auc_score(truth, pred)),
        average_precision=float(average_precision_score(truth, pred)),
        prevalence_baseline_brier=float(
            brier_score_loss(truth, np.full(len(truth), y[train].mean()))
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--threshold", type=float, required=True)
    args = parser.parse_args()
    with args.input.open() as stream:
        model, metrics = fit(
            [json.loads(line) for line in stream], uuid4().hex, args.threshold
        )
    with args.output.open("x") as f:
        f.write(model.model_dump_json(indent=2))
    print(json.dumps(metrics))
