# When should a second selector check a proposed function name?

In this offline BFCL pilot, a simple tie rule matched the learned gate with 16 fewer second selections. Always checking gave the most correct names. Do not promote the model on this evidence.

| Policy | Correct names / 200 | Second selections used |
| --- | ---: | ---: |
| Name overlap alone | 175 | 0 |
| Always use the second selector | 192 | 200 |
| Check ties only | 191 | 33 |
| Check when predicted error reaches 0.30 | 191 | 49 |

## Scope

We evaluated one narrow decision using the [Berkeley Function Calling Leaderboard](https://gorilla.cs.berkeley.edu/leaderboard) V4 data distributed with [bfcl-eval 2025.12.17](https://pypi.org/project/bfcl-eval/2025.12.17/). The [data card](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard) lists Apache 2.0. The loader checks the wheel digest and reads JSON without running its code. Raw tasks and answers stay local.

The first selector ranks offered function names by word-set Jaccard similarity to the user text. The second ranks names and descriptions using inverse document frequency computed inside each task. It replaces the first choice when requested. Both are deterministic. The evaluator precomputes both choices to compare policies on identical tasks. Counts above represent simulated policy use. They do not measure elapsed savings, billable cost, argument correctness, actual tool invocation, LLM quality or an official leaderboard score.

## Labels, splits and interpretation

One record per task. The label is 1 when the primary name differs from the annotated name. Query term count, number of candidates, top overlap, first-to-second margin, tie count and top name length are observed before seeing a label or second opinion. Neither answer nor partition nor task ID is a feature. Repeated normalized questions or shared case-insensitive candidate names form connected components. This controls exact reuse, but paraphrases and related domains can remain.

All 200 multiple tasks form the test set. We excluded two overlapping live_multiple tasks and held out 161 live_multiple validation tasks by seeded groups. The remaining 890 train the models. One group has 751 training tasks and one has 95 test tasks. Only 19 training groups remain. Treat the test-set shift and uncertainty seriously.

We selected XGBoost using minimum validation Brier loss among five candidates. We used a fixed 0.30 decision threshold without test tuning. There were 25 primary test errors. The estimated adaptive gain over no check was 8 percentage points, with a paired 2,000-resample group bootstrap interval of about 2.7 to 13.3 points. The interval is exploratory given uneven clusters. There is no demonstrated advantage over the tie rule. No claim of novelty or cross-domain generalization follows.

[Machine-readable results](selection.json) include validation metrics, test discrimination and probability loss, package versions, and an exact model-agnostic SHAP explanation of the first test prediction. SHAP uses 24 training background rows. Attributions sum with the baseline to the predicted error probability. They explain model behavior, not causality.

## Reproduce on Linux with Python 3.12

From the repository root run the following with uv available.

```bash
mkdir -p private
python -m pip download --only-binary :all: --no-deps bfcl-eval==2025.12.17 -d private
export BFCL_WHEEL="$PWD/private/bfcl_eval-2025.12.17-py3-none-any.whl"
uv sync --locked --extra research --group dev
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m aegis_mesh.risk.study "$BFCL_WHEEL"
.venv/bin/python -m pytest -q tests/integration/test_bfcl.py
```

The script writes a derived feature CSV, fitted model and report under ignored runs/bfcl. Never load untrusted joblib files. Use a new output directory via --out to retain earlier runs. A production ARAAS model needs independently graded multi-agent traces, out-of-domain testing and a cost model. This pilot remains separate from runtime authorization.
