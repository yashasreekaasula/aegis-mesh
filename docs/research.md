# Research and data handling

## Reproduce a completed study

Follow the [BFCL report](../reports/selection.md). After generating runs/bfcl/report.json, record it in a local MLflow experiment. The tracker runs in an isolated locked environment, writes to runs/tracking and verifies the 26 metrics by reading them back. It does not upload source tasks or embeddings.

```bash
uv run --locked --script scripts/track.py
```

## AEGIS-TRACE operational data

Compose creates a local group key. The journal stores a keyed fingerprint of the original document to keep exact duplicates in one split. It does not persist the document or returned results. Fingerprints are pseudonymous and reveal equality. Keep the key protected and consistent across one study. Changing it can defeat duplicate grouping.

To export completed tool/check pairs using Compose, choose a new file for each run.

```bash
mkdir -p private
umask 077
docker compose --env-file private/local.env exec -T api \
  python -m aegis_mesh.evaluation.trace_export /tmp/trace-01.jsonl
docker compose --env-file private/local.env cp api:/tmp/trace-01.jsonl private/trace-01.jsonl
```

The target `tool_or_check_error_v1` is one for invalid tool input, output overflow or a verification mismatch, and zero for a matched tool and successful verification. Denials and infrastructure errors stay in the audit journal and are excluded from this target. Missing or incomplete pairs are excluded. A successful check does not establish that the user's goal was met. Future work needs task-level external graders.

Only the tool identity, input length, previous node count and previous model call count enter the model. No duration from the current step, final outcome, verification result or identifier enters prediction. A training-only scaler and logistic regression fit a candidate using a deterministic group split. Exact document reuse is controlled, but semantic duplicates, related domains and shared templates require separate review. Do not combine benchmark answer keys with this dataset.

```bash
uv sync --locked --extra research --extra retrieval --group dev
.venv/bin/python -m aegis_mesh.risk.fit private/trace-01.jsonl private/candidate.json --threshold 0.5
```

The threshold is an operator experiment parameter. Choose before inspecting test metrics. The command refuses to fit when either partition has fewer than five distinct groups or fewer than five examples of either outcome. Passing that floor is insufficient for promotion. Validate calibration, false negatives, group composition and costs on fresh data first. The starter traces alone cannot support a reliable fitted model.

Only an operator can set `MESH_RISK_PROFILE` to the local path of a reviewed JSON profile on the API or CLI host. Do not load an untrusted model. Enable the same tool extras as training. Invalid profiles stop execution. Omit the setting to keep replay. The console does not activate profiles. Each scored event reports probability, threshold, version and additive log-odds terms. These are separate from the BFCL SHAP explanation. Scores cannot authorize a denied tool.

## Offline benchmark adapters

Use authorized local files under the ignored private directory. These commands only read inputs and emit aggregate outcomes. They neither run an external agent nor submit leaderboard scores.

```bash
.venv/bin/python -m aegis_mesh.evaluation.adapters bfcl "$BFCL_WHEEL"
.venv/bin/python -m aegis_mesh.evaluation.adapters gaia private/validation.jsonl --answers private/predictions.jsonl
.venv/bin/python -m aegis_mesh.evaluation.adapters agentdojo private/dojo-results
.venv/bin/python -m aegis_mesh.evaluation.adapters agentbench private/runs.jsonl --answers private/grades.jsonl
```

- [BFCL](https://gorilla.cs.berkeley.edu/leaderboard) reads the two pinned V4 collections. The adapter counts all records. Use the study script for held-out results.
- [GAIA](https://huggingface.co/datasets/gaia-benchmark/GAIA) requires approved access. Use validation metadata with task_id and Final answer plus predictions with task_id and model_answer. The diagnostic uses whitespace-trimmed exact matching. It is not the official grader. Never publish questions, answers or attachments.
- [AgentDojo](https://github.com/ethz-spylab/agentdojo) reads existing TaskResults JSON from one run. Utility is counted separately from the raw security flag. Execution errors remain ungraded. Supply only result JSON files in the directory.
- [AgentBench](https://github.com/THUDM/AgentBench) accepts one task and agent folder's runs.jsonl plus trusted evaluator exports with index and a boolean passed field. Missing evaluator outcomes stay ungraded.

Only BFCL was run on real records in this work. Other formats were checked with unit tests. Official benchmark execution, repeated cloud model comparisons, ablations, cost estimates and cross-domain validation remain open.
