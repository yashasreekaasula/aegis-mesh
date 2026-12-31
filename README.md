# AEGIS-MESH

**A local research platform for supervising multi-agent tool use.** A LangGraph supervisor routes tasks to bounded roles. An application-level policy checks each tool request. The verifier checks the output before passing it to the next role. PostgreSQL records trace metadata and Streamlit lets an operator inspect the execution.

[Research results](reports/selection.md) · [Experiments and model review](docs/research.md) · [Code and deployment notes](docs/operations.md)

## Run in GitHub Codespaces

Create a fresh Codespace from `dev/aegis-core`. This keeps any uncommitted edits in other Codespaces intact. Use the repository root. The stack requires Git, Python 3, Docker and Docker Compose v2 with `--wait` support.

```bash
bash scripts/local.sh up
```

The startup script generates local credentials, builds the images, migrates the database and runs a smoke check against all three services. The first build needs network access. The smoke check submits the project's own pyproject.toml to count its lines, then finds the four-step trace in PostgreSQL. This run remains in history.

1. In the **Ports** tab, keep ports 8501 and 8000 **private**. Open 8501 for the console. The research results page needs no token.
2. In Explorer, open the ignored file `private/local.env`. Copy only the value after `MESH_OPERATOR_TOKEN=` into the console's password field. Do not post the file or include it in screenshots.
3. Select **Run a task**. Enter an objective and paste your own document. Choose one to three operations. Each later operation consumes the preceding result.
4. Open **Execution history** and select the matching execution ID. Inspect the duration, statuses, verification method and ordered steps. Download metadata if needed.

```bash
bash scripts/local.sh status
bash scripts/local.sh down
```

Stopping preserves the database volume. Keep the local environment file paired with that volume. The Compose configuration has no AWS credentials, cloud calls or public deployment. Codespaces itself can consume your GitHub allowance. Stop it after use.

## How data moves

```mermaid
flowchart TD
  Console[Streamlit] --> API[FastAPI]
  API --> Explicit[Explicit actions]
  CLI[Local CLI] --> Explicit
  CLI -->|Paid opt-in| Planner[Bedrock planner]
  Planner --> Supervisor
  Explicit --> Supervisor
  Supervisor --> Worker[Research, analysis or execution]
  Worker --> Permission{Tool permitted?}
  Permission -->|No| Stop[Fail closed]
  Permission -->|Yes| Policy[Choose a check]
  Policy --> Tool[Run bounded tool]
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

The runtime uses deterministic replay by default. A separate reviewed operational profile can route calls to an alternate check. The BFCL model is incompatible with this profile. Replay checks consistency and cannot guarantee factual correctness.

This branch contains the code and CI configuration. It does not include a public AWS endpoint. The project has no live Bedrock evaluation, production identity provider, general human approval service, persistent semantic memory or publication-level validation yet.
