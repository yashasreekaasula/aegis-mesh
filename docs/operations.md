# Operator guide

## Components and boundaries

| Path | Responsibility |
| --- | --- |
| aegis_mesh/schemas/tasks.py | Input, action, assignment, plan and response contracts |
| aegis_mesh/orchestration/tasks.py | Per-run LangGraph and checked observation memory |
| aegis_mesh/tools/registry.py | Pure tools, role allowlist and limits |
| aegis_mesh/tools/retrieval.py | In-memory Qdrant collection per request, with word-frequency cosine ranking |
| aegis_mesh/verification/checks.py | Replay or alternate implementation checks |
| aegis_mesh/governance/access.py | Operator and auditor access, rate limits, request size bound |
| aegis_mesh/database | PostgreSQL schema and durable step journal |
| aegis_mesh/risk | Offline benchmark study and separate operational profile trainer |
| dashboard/app.py | Streamlit client and research report |
| scripts/local.sh | Compose lifecycle and local secrets |

Only pure in-process functions are available. There is no arbitrary code execution, shell tool, URL fetcher or general sandbox. The registry authorizes each tool again at the execution boundary. The model cannot supply credentials, change policy, enable billing or declare its work verified. The verification method called independent uses a different calculation or evidence check, but shares libraries and input with the original tool. Do not treat it as an external fact checker.

The application accepts a maximum of three operations. An action consumes three nodes and planning consumes one. The step limit defaults to ten. This workflow stops on failures. No automatic retries occur in this graph. The earlier configuration field for retry count remains available for future work.

The console shows a static research page without credentials. The API requires a random operator bearer token of at least 32 characters. A separate optional MESH_AUDITOR_TOKEN on the API host allows reads only. The local limiter permits 30 submissions and 120 reads per role per minute per process. It is unsuitable as a shared distributed quota. Tasks require a Content-Length up to 65,536 bytes. Keep the local endpoints private.

PostgreSQL is mandatory under Compose. If the journal cannot be reached, submissions fail and readiness returns 503. The standalone CLI only persists when configured with MESH_DATABASE_URL. Set MESH_REQUIRE_DB=1 to require it. Only use a database you control. The Compose database account handles initial schema creation. Separate migration and runtime roles, tenant isolation, TLS, managed secrets, centralized quotas, signed approvals and retention controls are still required before production use.

## Local development

Use Python 3.12 and uv 0.13.15. From the repository root install the local extras and test the API.

```bash
uv sync --locked --group dev --extra ui --extra retrieval
.venv/bin/ruff check .
.venv/bin/python -m pytest -q
```

The PostgreSQL integration tests require TEST_PG_URL pointing to an isolated, disposable PostgreSQL database. Set it only in your shell. They create tables and insert records. The benchmark isolation check also requires BFCL_WHEEL and the research extra. Use uv sync --locked --all-extras --group dev when running the entire suite. The tests use a fake transport for Bedrock and never require AWS credentials.

To run the CLI without model calls, use the actual repository configuration as input.

```bash
.venv/bin/python - <<'PY' | .venv/bin/python -m aegis_mesh.cli
import json
from pathlib import Path
print(json.dumps({
    "goal": "Locate the LangGraph dependency",
    "document": Path("pyproject.toml").read_text(),
    "actions": [{"tool": "retrieve_passages", "arguments": {"query": "langgraph"}}],
}))
PY
```

The API accepts the same body at POST /api/v1/tasks. Authorize through Swagger at /docs on private port 8000 using only the operator token. GET /api/v1/tools lists the current tools and schemas. GET /api/v1/executions returns the last 50 executions. Replay verifies consistency only. A tool with missing evidence stops the workflow. Do not submit confidential data.

## Optional cloud path

This is a separate opt-in operation that can incur charges and send the supplied document, goal and prior checked observations to a third party. The local startup script does not enable it. The adapter has only been tested with a simulated transport.

After the account owner reviews access, model availability and pricing, configure short-lived AWS credentials outside the repository, AWS_REGION and a Bedrock model ID in MESH_MODEL_ID. Choose a Converse model supporting required tool calls. Install the bedrock extra alongside retrieval. The CLI requires both --bedrock and --allow-paid plus JSON with goal and document only. It asks for one structured plan and one tool call per assignment. The output token cap is 512 per call. This is not a spending cap. Never paste credentials into the dashboard, repository or chat.

See [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) and [LiteLLM Bedrock documentation](https://docs.litellm.ai/docs/providers/bedrock). Public AWS deployment and paid experiments are outside the local setup.

## Troubleshooting

- If a port is busy, stop earlier manually started Uvicorn or Streamlit processes before starting Compose.
- Check service status with bash scripts/local.sh status. Use docker compose --env-file private/local.env logs --tail 50 api locally. Avoid sharing raw logs.
- If authentication fails, check the token from the same local environment file used at startup. Keep the database credentials paired with the existing volume.
- If the full suite cannot find optional packages, rerun the locked sync with the extras together. Installing a different extra alone can remove packages from the previous environment.
