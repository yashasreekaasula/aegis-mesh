# AEGIS-MESH development checkpoint

Development branch `dev/aegis-core`. No merge to main, PyPI publication or AWS deployment.

## Verified implementation units

- Existing v1 local LangGraph workflows, bounded registry, verification, PostgreSQL, approval queue, React console and offline BFCL selection study remain available.
- v2 organization bootstrap, per-agent credentials, member roles, rotation, revocation, heartbeats, scoped registry and versioned policy preview. A policy can be restored by submitting an earlier document as a new revision. Database tests exercise scope boundaries, fail-closed key handling and revision conflicts.

## Constraints

Tenant predicates and composite keys protect the new v2 records at the application layer. The local deployment still uses one database role. No independent isolation assessment, OIDC, external compliance certification or live cloud validation. Shared v1 credentials apply to the legacy local workspace only. Risk points are explicit rules, not a calibrated probability. No change to research results.

## Connected run lifecycle

81 local tests passed including disposable PostgreSQL and the pinned BFCL split. The v2 API records parent-child links, metadata-only outcomes, usage, rule points and policy alerts. Approvals support distinct credential votes, expiry, denial and single-use claims. The gateway only runs bounded registry functions and checks outputs independently. Outside that gateway, client reports stay unverified unless a separately authorized verifier supplies an evidence digest. A digest records a reference, it does not prove the quality of a verifier. Call limits count submitted spans over the prior hour.

## SDK 0.2.0

83 local tests passed with PostgreSQL, an actual Uvicorn socket and a nested async LangGraph invocation. The wheel built, installed into a clean target and imported. See [SDK guide](sdk/README.md). Pending work includes automatic discovery, durable delivery, native framework adapters, distributed propagation standards and a public package release.

## Connected console

React, TypeScript, Tailwind utilities, React Flow and authenticated event-stream snapshots power the default console. The v1 workflow and BFCL results remain under Local lab & research. Operators can bootstrap a workspace and issue member and agent keys. Workspace admins can simulate, revise and restore policies, rotate credentials and suspend agents. The browser regression ran on disposable PostgreSQL, FastAPI and Chromium at 1440 and 390 pixels. Two SDK runtimes shared a trace. Approval paused the callback and both unverified outcomes stayed inconclusive. The full local Python suite passed 83 tests. CI now includes a browser step.

## Remaining scope

- Connected agent discovery, native framework adapters, durable delivery and full OpenTelemetry support.
- Hierarchical policy groups, YAML, data boundaries, enforceable monetary and token reservations, escalation and recovery across restarts.
- Isolated verification connectors, external truth sources, client-defined checks and explicit reconciliation of real-world outcomes.
- Calibrated ARAAS for connected traffic, independent review of trace grouping and benchmark replication beyond the limited BFCL pilot. External dataset access and licenses must be checked before use.
- Enterprise SSO, tenant database defenses, retention controls, tamper evidence, production secrets, production recovery and load testing. Snapshots currently show up to 200 operations and 100 administrative events.
- Deployment configurations, rollback and cost monitoring. Cloud resources, paid services, PyPI publishing and production deployment remain disabled.

## Independent verification checkpoint

The SDK now builds as 0.3.0. A verifier credential retrieves the operation's original contract and submits an evidence reference. The client worker supports exact JSON, numeric tolerance and literal source inclusion in a bounded subprocess. Admins assign checks in Policies. These comparisons require independently obtained observations and trusted references. They do not establish the authenticity of those inputs or general factual correctness. The full local suite passed 93 tests, including revision retention and a separately authenticated failure verdict. The installed wheel ran a comparison. Chromium exercised assigning an absolute tolerance check. See [verifier usage](sdk/README.md).

## Connected AEGIS-TRACE export

The scoped research endpoint accepts an explicit trace-to-family manifest. It exports pseudonymous metadata, pre-action context, distinct comparison sources, deterministic grouped partitions, exclusion counts and a reproducibility checksum. 94 tests passed locally including cross-workspace rejection, missing-key handling, unresolved-outcome exclusion and stable grouping. See [study instructions](docs/research.md). A real client cohort and validation on new domains remain outstanding. Previous dashboard and verifier commits passed GitHub's container and Chromium checks.

## BFCL follow-up and current validation

95 tests passed locally with isolated PostgreSQL and the original pinned BFCL wheel. The React production build and separate Chromium regression passed, including the local research view, live approval, linked SDK calls, a policy revision and mobile layout. The [BFCL follow-up](reports/robustness.md) reproduced byte-for-byte on two runs. It compares a matched-budget randomized policy, fixed margin, sigmoid calibration and five ablations on the existing inspected split. The simple margin rule scored 192/200 with 48 checks compared with 191/200 and 49 checks for adaptive selection. This is exploratory. There is no model promotion or production validation.

## Beta recovery checkpoint

The 95-test suite passed again with PostgreSQL and BFCL. The [recovery drill](docs/connected.md#recovery-drill) passed separately on PostgreSQL 16. Readiness now verifies the connected supervision schema. Startup supports an extracted release archive without Git metadata.

## v0.1.0-beta.1 packaging

A local rehearsal extracted the source ZIP, built and installed SDK 0.3.0, verified matching and mismatched evidence and checked SHA-256 digests. The release workflow requires a successful integration job and a designated push to the development branch. It verifies the published tag and downloaded assets. See [release notes](RELEASE_NOTES.md) for startup and limitations.
