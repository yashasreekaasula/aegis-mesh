# AEGIS-MESH

**Supervise existing agents at the point where they request tools.** Register a runtime, connect its Python or REST boundary, and follow its activity in a React console. Start with passive observation. Require single-use approval for selected operations or let the trusted gateway run and verify supported tools.

[Beta release notes](RELEASE_NOTES.md) · [Integration guide](sdk/README.md) · [Policy and API reference](docs/connected.md) · [Development status](DEVELOPMENT_STATUS.md) · [Research results](reports/selection.md) · [Calibration and ablations](reports/robustness.md) · [Experiments and model review](docs/research.md) · [Code and deployment notes](docs/operations.md)

## Run in GitHub Codespaces

Create a fresh Codespace from `dev/aegis-core`. This keeps any uncommitted edits in other Codespaces intact. Use the repository root. Alternatively extract the release ZIP. The stack requires Python 3, Docker and Docker Compose v2 with `--wait` support.

```bash
bash scripts/local.sh up
```

The startup script generates local credentials, builds the images, migrates the database and runs a smoke check against the app and database. The first build needs network access. The smoke check submits the project's own pyproject.toml to count its lines, then finds the four-step trace in PostgreSQL. This run remains in history.

1. Open **Ports → 8000** with visibility set to **Private**. Both the console and API use this port.
2. From the ignored file `private/local.env`, copy only the value after `MESH_OPERATOR_TOKEN=` into the access token field. Never share the file or the token.
3. For a separate workspace, select **Access → Create workspace**. Save the new admin key securely, sign out and sign in with that key. The local operator is reserved for bootstrap and the existing local lab.
4. Select **Connect agent**. Enter the runtime name and exact operation name. Start in **observe** mode. Save the agent key when it is displayed. Issue separate keys for reviewers and verifiers under **Access**.
5. Install the SDK in the runtime environment with `python -m pip install ./sdk` from this checkout. Follow the [Python instructions](sdk/README.md) to attach a real function. A new registration stays unconnected until the runtime sends data.
6. Inspect **Live supervision** and **Dependencies**. Check **Policies** before changing modes. A passive wrapper cannot enforce a new policy until the client is reconfigured. Test with a non-sensitive workflow before granting access to tools.

The prior built-in workflow UI and benchmark results are under **Local lab & research**, available to local operator and auditor credentials. No v1 data is copied into enterprise workspaces.

```bash
bash scripts/local.sh status
bash scripts/local.sh down
```

Stopping preserves the database volume. Keep the local environment file paired with that volume. The Compose configuration has no AWS credentials, cloud calls or public deployment. Codespaces itself can consume your GitHub allowance. Stop it after use.

## Connected agents

```mermaid
flowchart TD
    Client[Existing runtime] --> SDK[SDK or REST adapter]
    SDK --> Policy{Policy decision}
    Policy -->|Observe| Log[(Scoped PostgreSQL journal)]
    Policy -->|Prohibit| Block[Reject]
    Policy -->|Review| Queue[One or two credential votes]
    Queue -->|Approve| Grant[One-use authorization]
    Queue -->|Reject or expire| Block
    Policy -->|Permit| Grant
    Grant --> Cooperative[Client callback]
    Grant --> Gateway[Bounded server tool]
    Cooperative --> Report[Reported outcome]
    Report --> Log
    Report --> Evidence[Separate verifier]
    Gateway --> Check[Independent calculation]
    Evidence --> Log
    Check --> Log
    Log --> Console[Workspace event stream]
```

The gateway exclusively controls its own tool calls. A wrapper is cooperative. A successful return cannot establish the correctness of external side effects. Scores shown in connected workspaces are rule points. The research models remain separate.

## Local lab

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
