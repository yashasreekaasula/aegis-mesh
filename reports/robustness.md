# ARAAS follow-up on BFCL tool selection

A fixed rule that asks for another selection when the gap between the top two overlap scores is at most 0.05 matched the always-check result using 48 of 200 possible checks. The learned gate used 49 checks and got one fewer name right. This is exploratory reuse of the [original pilot](selection.md) test split. These observations need a fresh evaluation before choosing a rule for a new domain.

## Results

| Strategy | Checks | Correct names | Primary errors missed | Primary errors corrected | New errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| First selector | 0 | 175 | 25 | 0 | 0 |
| Always use second selector | 200 | 192 | 0 | 20 | 3 |
| Check ties only | 33 | 191 | 2 | 18 | 2 |
| Check margin ≤ 0.05 | 48 | 192 | 0 | 20 | 3 |
| XGBoost probability ≥ 0.30 | 49 | 191 | 1 | 19 | 3 |
| Validation sigmoid ≥ 0.30 | 59 | 192 | 0 | 20 | 3 |

There were 25 errors among 200 primary choices. The adaptive gate flagged 24 of those and 25 correct answers. The second selector corrected 19 of the 24 and introduced three errors. Flagging a mistake does not guarantee recovery. Sampling 49 tasks uniformly without replacement for each of 2,000 seeded repetitions averaged 179.08 correct. The central 95% of random-policy counts ranged from 175 to 183. This interval describes random selection on this fixed set, not uncertainty across new datasets.

## Calibration and ablations

The validation-only sigmoid fit used the log odds of the frozen training model's scores. On the test split it increased Brier loss from 0.0650 to 0.0835 and five-bin expected calibration error from 0.0914 to 0.1614. Bin counts are uneven. The raw model's highest bin had only three tasks. A single large component accounts for 95 test rows. The validation set was previously used to select the estimator, so this exercise cannot establish general calibration.

Refitting the same XGBoost settings without margin and ties yielded 186 correct with 43 checks and 11 primary errors missed. Removing the query and function name lengths yielded 191 correct with 39 checks. Neither result should drive post-hoc promotion. [All five ablations and calibration bins](robustness.json) are included. No timing, cost, safety, model-provider or enterprise reliability claim follows from this tool-name experiment.

## Reproduction

Use the pinned wheel and locked research environment from [the original pilot](selection.md). Keep the wheel under private/. The program checks its hash and refuses to overwrite a report. Run from the repository root.

```bash
mkdir -p runs
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m aegis_mesh.risk.robustness \
  private/bfcl_eval-2025.12.17-py3-none-any.whl runs/robustness.json
cmp reports/robustness.json runs/robustness.json
```

Two local runs with the pinned wheel and project environment produced byte-identical reports. Different libraries or platforms can affect floating-point output. The SDK and workspace policy engine never load this model.
