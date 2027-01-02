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

## AEGIS-TRACE v2 for connected agents

This opt-in path is distinct from the v1 tool-error target. Use only traces authorized for research. As workspace admin, export recent metadata in Live supervision. Review the trace IDs and group repeated problems, paraphrases and related variants into families before looking at any labels. Store the study manifest and mapping privately. Never commit either one.

POST /api/v2/research/export with a JSON object containing a families mapping. Keys are trace UUIDs in 32-character lowercase hex form without dashes. Values are stable opaque family codes in 64-character lowercase hex form. Generate a random code once per semantic family and reuse it for every related trace and future export. The following local script expects private/families.json containing just this mapping. It prompts for the workspace admin key. No credential appears in shell history.

```bash
umask 077
python - <<'PY'
from pathlib import Path
from http.client import HTTPConnection
import getpass
import json

families = json.loads(Path("private/families.json").read_text())
token = getpass.getpass("Workspace admin key ")
conn = HTTPConnection("127.0.0.1", 8000, timeout=15)
try:
    conn.request("POST", "/api/v2/research/export", json.dumps({"families": families}),
                 {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    response = conn.getresponse()
    if response.status != 200:
        raise RuntimeError(response.status)
    report = json.load(response)
    with Path("private/cohort.json").open("x") as f:
        json.dump(report, f)
    print(len(report["samples"]), "eligible", report["excluded"])
finally:
    conn.close()
PY
```

- Up to 500 selected traces and 5,000 operations. Missing or cross-workspace trace IDs reject the request. A server-side MESH_GROUP_KEY is mandatory. HMAC pseudonyms distinguish workspaces, agents, operations, samples, traces and families. Keep the key stable. Pseudonyms still reveal equality.
- Target reference disagreement equals 1 for FAILED, 0 for PASSED. Only completed successful operations checked by the trusted gateway or by a verifier with an assigned comparison contract and recorded evidence qualify. A failed callback, denied call, empty outcome, unavailable verifier or unsupported attestation cannot establish this target. The exclusion counts are part of the report.
- Only the three context fields listed in features are eligible predictors. These capture configured sensitivity, child status and required reviewer count before execution. Other fields are grouping, provenance and labels. Never use outcomes, duration, evidence, partition or identifiers as features. The export contains no source text, results, raw identifiers, names, tokens, digests of client evidence or review notes.
- Families are assigned to train, validation or test by stable hash buckets with expected proportions 70/10/20. No balance is guaranteed. Verify group identity, source consistency, label coverage, domain and time shift before fitting. Keep different reference types separate. Independently sampled verification is needed to assess selection bias. A wrong family mapping, changing group keys or merging incompatible manifests can reintroduce leakage. The checksum supports reproducibility, not authenticity.
- This is a collection interface, not a populated enterprise dataset or a certified ground-truth source. No connected-agent model is fitted or promoted here.
