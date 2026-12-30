"""Offline ARAAS pilot. No model trained here is promoted to production."""

import argparse
from pathlib import Path
import json
from importlib.metadata import version

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aegis_mesh.evaluation.bfcl import FEATURES, WHEEL_SHA, collect

SEED = 27
THRESHOLD = 0.30


def split(data):
    test = data[data.partition == "multiple"]
    other = data[(data.partition == "live_multiple") & ~data.group.isin(test.group)]
    sizes = other.groupby("group").size()
    # Keep the giant connected component in training. Choose validation by group, never by label.
    groups = np.random.default_rng(SEED).permutation(
        sizes[sizes <= len(other) * 0.15].index
    )
    chosen = set()
    for group in groups:
        chosen.add(group)
        if sizes.loc[list(chosen)].sum() >= 0.15 * len(other):
            break
    valid = other[other.group.isin(chosen)]
    train = other[~other.group.isin(chosen)]
    if any(frame.failed.nunique() != 2 for frame in (train, valid, test)):
        raise ValueError("Both classes required")
    return train, valid, test


def candidates():
    from catboost import CatBoostClassifier
    from xgboost import XGBClassifier
    from lightgbm import LGBMClassifier

    return {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "forest": RandomForestClassifier(
            n_estimators=100, min_samples_leaf=8, random_state=SEED, n_jobs=1
        ),
        "xgboost": XGBClassifier(
            n_estimators=60,
            max_depth=3,
            learning_rate=0.05,
            random_state=SEED,
            n_jobs=1,
        ),
        "lightgbm": LGBMClassifier(
            n_estimators=60,
            num_leaves=8,
            learning_rate=0.05,
            random_state=SEED,
            n_jobs=1,
            verbosity=-1,
        ),
        "catboost": CatBoostClassifier(
            iterations=60,
            depth=3,
            random_seed=SEED,
            thread_count=1,
            verbose=False,
            allow_writing_files=False,
        ),
    }


def metrics(y, p):
    return {
        "brier": float(brier_score_loss(y, p)),
        "roc_auc": float(roc_auc_score(y, p)),
        "average_precision": float(average_precision_score(y, p)),
    }


def policy_results(test, risk):
    flags = {
        "none": np.zeros(len(test), bool),
        "fixed": np.ones(len(test), bool),
        "rule": test.ties.to_numpy() > 1,
        "adaptive": risk >= THRESHOLD,
    }
    out = {}
    for label, verify in flags.items():
        errors = np.where(verify, test.second_failed, test.failed)
        out[label] = {
            "correct": int(len(errors) - errors.sum()),
            "checks": int(verify.sum()),
        }
        if label == "adaptive":
            diffs = pd.DataFrame(
                {
                    "group": test.group.to_numpy(),
                    "gain": test.failed.to_numpy() - errors,
                }
            )
            groups = diffs.groupby("group").gain.agg(["sum", "size"]).to_numpy()
            rng = np.random.default_rng(SEED)
            sums = groups[rng.integers(0, len(groups), size=(2000, len(groups)))].sum(
                axis=1
            )
            out[label]["accuracy_gain_vs_none_cluster_ci95"] = np.quantile(
                sums[:, 0] / sums[:, 1], [0.025, 0.975]
            ).tolist()
    return out


def study(path, out):
    import shap
    import joblib

    data = pd.DataFrame(collect(path))
    train, valid, test = split(data)
    inputs = list(FEATURES)
    models = candidates()
    scores = {}
    for name, m in models.items():
        m.fit(train[inputs], train.failed)
        scores[name] = metrics(valid.failed, m.predict_proba(valid[inputs])[:, 1])
    winner = min(scores, key=lambda key: scores[key]["brier"])
    model = models[winner]
    # Score the held-out partition only after model selection.
    probs = model.predict_proba(test[inputs])[:, 1]

    def predict(x):
        return model.predict_proba(pd.DataFrame(x, columns=inputs))[:, 1]

    background = train[inputs].sample(24, random_state=SEED)
    explanation = shap.Explainer(predict, background, algorithm="exact")(
        test[inputs].iloc[:1]
    )
    if not np.allclose(
        explanation.values.sum() + explanation.base_values[0], probs[0], atol=1e-5
    ):
        raise ValueError("SHAP additivity check failed")
    result = {
        "scope": "BFCL V4 offline function-name selection only",
        "wheel_sha256": WHEEL_SHA,
        "seed": SEED,
        "threshold": THRESHOLD,
        "features": inputs,
        "split": {
            s: {
                "n": len(d),
                "groups": int(d.group.nunique()),
                "failures": int(d.failed.sum()),
                "largest_group": int(d.group.value_counts().max()),
            }
            for s, d in zip(
                ["train", "validation", "test"], (train, valid, test), strict=True
            )
        },
        "excluded_overlap": len(data) - len(train) - len(valid) - len(test),
        "validation": scores,
        "selected": winner,
        "test": metrics(test.failed, probs),
        "policies": policy_results(test, probs),
        "first_test_explanation": {
            "baseline": float(explanation.base_values[0]),
            "probability": float(probs[0]),
            "contributions": dict(
                zip(inputs, explanation.values[0].tolist(), strict=True)
            ),
        },
        "versions": {
            p: version(p)
            for p in (
                "numpy",
                "scikit-learn",
                "pandas",
                "catboost",
                "xgboost-cpu",
                "lightgbm",
                "shap",
            )
        },
    }
    out.mkdir(parents=True, exist_ok=True)
    pd.concat(
        [
            train.assign(split="train"),
            valid.assign(split="validation"),
            test.assign(split="test", risk=probs),
        ]
    ).to_csv(out / "features.csv", index=False)
    joblib.dump(model, out / "selection-risk.joblib")
    (out / "report.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--out", type=Path, default=Path("runs/bfcl"))
    args = parser.parse_args()
    print(json.dumps(study(args.wheel, args.out), indent=2))
