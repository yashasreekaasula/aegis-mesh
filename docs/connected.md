# Connected workspace operations

Use the v2 console at the root of the private API origin. Run `bash scripts/local.sh up` in a fresh development Codespace. For manual development use `(cd web && npm ci && npm run build)` before starting Uvicorn. Keep port 8000 private. Open /docs for request schemas. All v2 requests require an Authorization header with a bearer credential. POST bodies require Content-Length and are capped at 65,536 bytes. Empty actions take an empty JSON object.

## Identity and onboarding

The local operator creates a workspace in Access. The first admin key is displayed once. Switch identities by signing out, then enter that key. Store all credentials in a private secret manager. Record only non-sensitive labels. Create another admin before rotation because the current identity cannot disable itself. Each agent gets its own key. New keys are returned only in the issuance response. The database stores digests.

| Principal | Capabilities |
| --- | --- |
| Local operator | Create organizations, administer the local workspace and operate the v1 lab |
| Workspace admin | Register agents, manage keys, revise policies, suspend and review |
| Reviewer | Read workspace metadata and cast one vote per request |
| Auditor | Read activity, audit events and policy versions |
| Verifier | Read workspace activity and attest to non-gateway outcomes |
| Agent | Send its own heartbeat, proposals and outcomes. Claim or execute its own operations |

Two votes require two distinct credential identities. There is no enterprise identity provider binding those keys to two distinct people. Administrative controls should remain in a trusted environment. Credential rotation revokes the old key immediately for subsequent requests. Activity already underway may still complete. Store evidence externally and keep sensitive details out of names, labels and vote reasons.

## Policy precedence

Policies are constrained JSON. Define a default mode, a review threshold in points, an hourly operation limit and one or more named operations. A rule may strengthen the mode, specify access (allow, review or deny), assign 0–70 sensitivity points, require one or two votes and select a verification expectation. Two votes always trigger review unless blocked. Unregistered operations, explicit prohibition and the rolling call limit override any permission. The risk total adds 5 points per failed operation or verification up to 20 and 5 per denied state up to 10 over the previous hour. These are operator rules with no learned probability interpretation.

Observe mode records hypothetical decisions. Supervise mode checks cooperative callers. Enforce mode accepts only the bounded server registry. The gateway always independently checks its result and cannot delegate execution to a callback. Suspension cancels pending requests and unused grants. Passive processes cannot be stopped by a server they do not depend on. A version change invalidates outstanding authorizations. To restore a version, load it from history, preview the first rule and save it as a new revision. The REST simulation endpoint can preview any operation.

## REST lifecycle

| Path under /api/v2 | Contract |
| --- | --- |
| POST /organizations, /members, /agents | Create workspace, member or agent. Save the returned token once |
| POST /keys/{id}/rotate or /revoke | Replace or disable an identity |
| POST /agents/{id}/simulate or /policy | Preview a proposal or submit a complete document with expected_revision |
| GET /agents/{id}/policies | Retrieve up to 100 revisions |
| POST /agents/{id}/suspend or /resume | Stop new grants or permit new proposals |
| POST /heartbeat | Report version. Discover registered identity and current rules |
| POST /runs | Supply id, trace, optional parent, operation and binding. Use 32 lowercase hexadecimal characters for IDs |
| POST /runs/{id}/review | Approve or reject with a non-sensitive reason. Pending grants expire after 180 seconds |
| POST /runs/{id}/claim | Present the matching binding. Only running from this single-use endpoint releases the cooperative action |
| POST /runs/{id}/execute | Gateway only. Present document and arguments. A pending response requires waiting for review |
| POST /runs/{id}/finish | Record callback success, duration, optional tokens and micro-USD. Matching reports are idempotent |
| POST /runs/{id}/verify | A separate verifier provides a verdict and a 64-hex evidence digest after completion |
| GET /fleet or /stream | Read scoped records once or stream snapshots using authenticated server-sent events |

For proposal binding, follow the exact compact sorted-key JSON serialization in [the SDK](../sdk/aegis_mesh_sdk/__init__.py). A gateway binds a list of the operation ID, tool name, and input object with document and arguments. Cooperative code binds the ID, operation and frozen arguments. A cooperative digest cannot independently establish what the client actually executed. Passive monitoring omits arguments. An external success stays inconclusive, requires human review or signals verifier unavailable according to policy. Separate attestation records a reference and a result. It does not reconcile real-world side effects automatically.

## Limits and checks

The stream refreshes from PostgreSQL every two seconds and reconnects each minute. Credentials are rechecked on refresh. Results include up to 200 operations with pending requests prioritized and 100 audit entries. Counts, graph links, risk bands, time filters and export reflect that bounded window. Unreported cost and tokens stay unknown. This is not an accounting system. Event delivery can be lost during outages. Investigate stale running operations against the external system before retrying.

Use a disposable database and the commands in [the local guide](operations.md) for unit and integration tests. The browser test creates an isolated workspace and credentials and exercises the deployed containers in CI. Never run it against a shared environment. Install the SDK and Playwright 1.62.0, set BROWSER_BIN to a Chromium executable, set MESH_OPERATOR_TOKEN for the disposable instance and run `AEGIS_DISPOSABLE_STACK=1 python tests/browser/connected.py`. It checks heartbeat, two linked runtimes, the approval barrier, a policy revision and mobile layout. This test is separate from performance benchmarks.

## Recovery drill

In a disposable Linux checkout with the development dependencies synced, run as a non-root user with PostgreSQL 16 server and client binaries on PATH.

```bash
uv sync --locked --group dev
PATH="/usr/lib/postgresql/16/bin:$PATH" bash tests/recovery/drill.sh
```

The drill creates two temporary loopback clusters and generates its own credentials. It verifies that readiness fails before migration and during an outage, authorization stops during the outage, a pending proposal survives a restart, and a completed operation's audit history and spent grant survive a dump and restore. The final message ends with `Consumed grant rejected.`

A restored snapshot can predate an external action. Keep execution paused after a real restore, reconcile external effects, invalidate stale grants and rotate credentials before reconnecting runtimes. This drill does not replay client callbacks or establish exactly-once execution outside the gateway.
