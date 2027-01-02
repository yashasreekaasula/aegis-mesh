# Connect a Python agent

Install from this checkout with `python -m pip install ./sdk`. The distribution name is aegis-mesh-sdk. No public package is published. Python 3.10+ is required.

Register an agent in the workspace and allow the exact operation names used by the wrapper. Give the agent process its own AEGIS_AGENT_TOKEN via a secret store. Set AEGIS_URL to a private HTTPS origin without a path or use the loopback default http://127.0.0.1:8000. AEGIS_VERSION is the caller's application version. Only use an operator or admin credential in the control plane.

## Existing agents

Wrap the shared entry point once. The following function accepts the application's existing callable and the operation name registered by the administrator.

```python
from aegis_mesh_sdk import AegisClient


def run_connected(existing_agent, operation_name, task):
    with AegisClient.from_env() as client:
        invoke = client.supervise(operation=operation_name)(existing_agent)
        return invoke(task)
```

For services, open the client once at startup and close it after draining requests. A context manager sends heartbeats every 30 seconds. The online window is 90 seconds. A version change creates an audit event. Optional agent_name on the decorator checks that the key matches the registration. The key alone selects the agent.

| Integration | Where to wrap |
| --- | --- |
| Python or REST worker | The function handling the decoded request |
| LangGraph | A node before graph compilation or the bound graph.ainvoke method |
| LangChain | A runnable's bound invoke or ainvoke method with JSON input |
| CrewAI, AutoGen or MCP host | A shared, application-owned dispatch function with explicit JSON parameters |

LangGraph and Python are exercised in integration tests. The other rows describe generic function boundaries. There is no framework discovery, native MCP server or automatic interception. Do not decorate generators or functions that merely schedule work. Wrap the actual execution boundary.

## Supervision modes

- For a passive deployment, set AEGIS_MODE=observe **and** select observe on the server. This queues metadata without waiting for approval. No argument serialization or payload transmission occurs. Delivery is best effort, with a 256-event in-memory queue. Watch client.dropped and close the client to drain it. Passive calls still run during outages or suspension. Changing server policy alone cannot secure an untrusted caller.
- For cooperative supervision, leave AEGIS_MODE unset and select supervise on the server. Operations use a JSON snapshot of positional and keyword arguments. Only use JSON-native data, with string keys. Wrap a bound method, not a method receiving self. On denial, timeout or unavailable authorization, no callback runs. The approval request contains a digest, not raw input. Verify intended inputs separately before approving.
- For enforce mode use client.execute with a registered built-in tool, document and optional arguments. This sends the actual document to the trusted server for execution and independent verification. The gateway has no arbitrary callback, shell, database or network access. A client with independent access to a tool can bypass cooperative monitoring. Exclusive tool ownership is required for enforcement.

### Traces and reporting

Async functions are awaited. Nested wrappers share trace context via ContextVar. For a cross-process child, forward current_trace() from the parent over your authenticated application channel and set parent on the child's decorator. The parent must already be recorded in the same workspace. Passive queues in different processes can deliver out of order.

Call record_usage(tokens=..., cost_micros=...) within the decorated function when measured provider totals are available. Cost units are millionths of USD. Missing usage is unknown. Reports omit inputs, results and exception text. An independent verifier uses a separate credential and submits a result and SHA-256 evidence reference via POST /api/v2/runs/{id}/verify. Store the evidence in the client's trusted system.

A new call creates a new ID. Never retry an ambiguous callback or gateway action automatically. Reconcile first. The REST API deduplicates identical proposals and matching outcome reports for the same ID. Claims cannot be reused. A process crash after claim may require manual reconciliation.

## Independent reference checks in SDK 0.3.0

In Policies select independent verification and choose a reference check. An authorized verifier process in your environment retrieves the frozen contract for that specific operation. The verifier must obtain the actual result and trusted reference independently of the agent. Send neither payload to the control plane. Use a **verifier** identity with AEGIS_VERIFIER_TOKEN, kept out of the agent environment. The reference identifier stays local. Save the return receipt with your evidence in your own access-controlled journal.

```python
from aegis_mesh_sdk.verifier import EvidenceClient


def reconcile(run_id, actual, trusted_value, source_record_id):
    verifier = EvidenceClient.from_env()
    return verifier.compare(
        run_id,
        observed=actual,
        reference=trusted_value,
        source_id=source_record_id,
    )
```

Use the run ID from current_trace()["id"] captured inside the governed call, or from the trace explorer. Wait for the outcome to reach the journal before checking. The verifier polls no databases and fetches no arbitrary URLs. The caller is responsible for correlating both values with the correct run. The server stores a verdict and evidence digest. The digest alone cannot prove the source was authoritative.

| Comparison v1 | Interpretation |
| --- | --- |
| exact | Compact sorted JSON equality. Types matter. Object key order is ignored |
| absolute | Absolute numeric difference at most the configured tolerance. Booleans are excluded |
| grounding | Nonempty observed string occurs verbatim in the reference string. This does not prove the statement true |

Use only JSON-native values. The combined input is bounded to 64 KiB. Comparisons run in a subprocess with an empty environment, isolated Python startup and a three-second wall timeout. On Linux the CPU limit is one second and virtual memory is capped at 128 MiB. The process runs only the bundled comparisons. This is not a sandbox for untrusted code. No enterprise credentials, operation handlers or client-provided Python code are passed to it. A verifier outage is retriable and never results in a pass. Do not repeat the original operation to obtain a comparison.
