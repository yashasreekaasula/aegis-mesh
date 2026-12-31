# AEGIS-MESH

**Supervise agent actions before they run.** A React console shows the active LangGraph route, the tool an agent is requesting, the policy that paused it and a countdown. An operator can approve once or deny. PostgreSQL keeps a metadata trail of the decision and the separate output verification. A Python client can also submit requests from another local agent.

[Research results](reports/selection.md) · [Experiments and model review](docs/research.md) · [Code and deployment notes](docs/operations.md)

## Run in GitHub Codespaces

Create a fresh Codespace from `dev/aegis-core`. This keeps any uncommitted edits in other Codespaces intact. Use the repository root. The stack requires Git, Python 3, Docker and Docker Compose v2 with `--wait` support.

```bash
bash scripts/local.sh up
```

The startup script generates local credentials, builds the images, migrates the database and runs a smoke check against the app and database. The first build needs network access. The smoke check submits the project's own pyproject.toml to count its lines, then finds the four-step trace in PostgreSQL. This run remains in history.

1. Open **Ports → 8000** with visibility set to **Private**. Both the console and API use this port.
2. From the ignored file `private/local.env`, copy only the value after `MESH_OPERATOR_TOKEN=` into the access token field. Never share the file or the token.
3. Select **New run**. Supply your goal and data, select up to three operations and leave **Require approval before each tool call** selected. Each later operation consumes the preceding result.
4. Follow **Agent flow**. Select **Approve** or **Deny**, then confirm. Approving releases one tool invocation. Denying stops the run. Requests expire after three minutes.
5. Select the run ID in **Executions** to see the timeline and export metadata. Checked output is visible only in the tab that submitted the run while that session is open. **Connect agent** explains how to supervise an existing local Python function.

```bash
bash scripts/local.sh status
bash scripts/local.sh down
```

Stopping preserves the database volume. Keep the local environment file paired with that volume. The Compose configuration has no AWS credentials, cloud calls or public deployment. Codespaces itself can consume your GitHub allowance. Stop it after use.

## How data moves

```mermaid
flowchart TD
  Console[React console] --> API[FastAPI]
  API --> Explicit[Explicit actions]
  CLI[Local CLI] --> Explicit
  CLI -->|Paid opt-in| Planner[Bedrock planner]
  Planner --> Supervisor
  Explicit --> Supervisor
  Supervisor --> Worker[Research, analysis or execution]
  Worker --> Permission{Tool permitted?}
  Permission -->|No| Stop[Fail closed]
  Permission -->|Yes| Policy[Choose a check]
  Policy --> Gate{Review required?}
  Gate -->|No| Tool[Run bounded tool]
  Gate -->|Yes| Review[Wait for operator]
  Review -->|Denied or expired| Stop
  Review -->|Approved once| Tool
  Review -.-> Audit
  Tool --> Verify{Check output}
  Verify -->|Failed| Stop
  Verify -->|Next assignment| Worker
  Verify -->|Finished| Results[Checked observations]
  Policy -.-> Audit[(PostgreSQL trace)]
  Verify -.-> Audit
  Audit --> History[Execution history]
  Audit --> Export[Grouped trace export]
```

Only the CLI can opt into Bedrock. The dashboard and HTTP API run explicit actions. A goal describes intent, it does not silently trigger an LLM. The current tools operate on supplied data. They cannot issue arbitrary network requests, execute shell commands, modify files or operate enterprise systems.

| Tool | Input | Output |
| --- | --- | --- |
| `find_lines` | Text and query | Up to eight matching lines with line numbers |
| `retrieve_passages` | Text and query | Up to three Qdrant lexical matches with source offsets, available with the retrieval extra |
| `text_stats` | Text | Character, word and line counts |
| `json_field` | JSON object and key | Top-level field |
| `integer_stats` | JSON list of bounded integers | Count, sum, minimum and maximum |

## Evidence and limits

[The BFCL pilot](reports/selection.md) compared five risk estimators. On 200 held-out function-name choices, adaptive checking got 191 correct with 49 second selections. A simple tie rule got 191 with 33. Always checking got 192. The simpler rule used fewer checks for the same observed accuracy as the adaptive policy. This experiment does not establish a production advantage.

Reviewed calls use a separate verification implementation so the tool runs only once. Other calls use deterministic replay by default. A separate reviewed operational profile can route calls to an alternate check. The BFCL model is incompatible with this profile. Replay checks consistency and cannot guarantee factual correctness.

This branch contains the code and CI configuration. It does not include a public AWS endpoint. The project has no live Bedrock evaluation, production identity provider, distributed approval service, persistent semantic memory or publication-level validation yet.
