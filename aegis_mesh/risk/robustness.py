"""Exploratory follow-up on the already inspected BFCL pilot split."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from aegis_mesh.evaluation.bfcl import FEATURES, WHEEL_SHA, collect
from aegis_mesh.risk.study import SEED, THRESHOLD, candidates, metrics, split


def outcomes(primary, secondary, flag):
    errors = np.where(flag, secondary, primary)
    return dict(
        correct=int(len(errors) - errors.sum()),
        checks=int(flag.sum()),
        flagged_errors=int(primary[flag].sum()),
        missed_errors=int(primary[~flag].sum()),
        flagged_correct=int(flag.sum() - primary[flag].sum()),
        fixed=int(((primary == 1) & (errors == 0)).sum()),
        introduced=int(((primary == 0) & (errors == 1)).sum()),
    )


def reliability(y, p):
    bins = []
    for i in range(5):
        mask = np.minimum((5 * p).astype(int), 4) == i
        if mask.any():
            bins.append(
                dict(
                    lower=i / 5,
                    count=int(mask.sum()),
                    mean_score=float(p[mask].mean()),
                    rate=float(y[mask].mean()),
                )
            )
    return dict(
        bins=bins,
        ece=sum(b["count"] * abs(b["mean_score"] - b["rate"]) for b in bins) / len(y),
    )


def run(path):
    train, valid, test = split(pd.DataFrame(collect(path)))
    y = test.failed.to_numpy()
    second = test.second_failed.to_numpy()

    def model(cols):
        # Frozen winner and hyperparameters from selection.json. Never rank on test.
        m = candidates()["xgboost"]
        m.fit(train[cols], train.failed)
        return m.predict_proba(valid[cols])[:, 1], m.predict_proba(test[cols])[:, 1]

    v, p = model(list(FEATURES))

    def logits(x):
        x = np.clip(x.astype(float), 1e-6, 1 - 1e-6)
        return (np.log(x) - np.log1p(-x)).reshape(-1, 1)

    transform = LogisticRegression().fit(logits(v), valid.failed)
    calibrated = transform.predict_proba(logits(p))[:, 1]
    flags = {
        "none": np.zeros(len(y), bool),
        "always": np.ones(len(y), bool),
        "ties": test.ties.to_numpy() > 1,
        "fixed_margin": test.margin.to_numpy() <= 0.05,
        "adaptive": p >= THRESHOLD,
        "validation_sigmoid": calibrated >= THRESHOLD,
    }
    policies = {k: outcomes(y, second, f) for k, f in flags.items()}
    rng = np.random.default_rng(SEED)
    samples = []
    n = int(flags["adaptive"].sum())
    for _ in range(2000):
        f = np.zeros(len(y), bool)
        f[rng.choice(len(y), size=n, replace=False)] = True
        samples.append(outcomes(y, second, f)["correct"])
    random = dict(
        checks=n,
        repeats=len(samples),
        mean_correct=float(np.mean(samples)),
        central_95_count=np.quantile(samples, [0.025, 0.975]).tolist(),
    )
    ablations = {}
    for omit in [
        ("ties",),
        ("margin",),
        ("ties", "margin"),
        ("best_overlap",),
        ("query_terms", "name_terms"),
    ]:
        _, reduced = model([k for k in FEATURES if k not in omit])
        ablations["+".join(omit)] = {
            **metrics(y, reduced),
            **outcomes(y, second, reduced >= THRESHOLD),
        }
    return dict(
        scope="BFCL V4 function names only, exploratory reuse of inspected test split",
        wheel_sha256=WHEEL_SHA,
        seed=SEED,
        threshold=THRESHOLD,
        test_n=len(y),
        policies=policies,
        uniform_random=random,
        ablations=ablations,
        reliability={
            k: {**metrics(y, scores), **reliability(y, scores)}
            for k, scores in (("raw", p), ("validation_sigmoid", calibrated))
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    result = run(opts.wheel)
    with opts.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
