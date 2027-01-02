# AEGIS-MESH development checkpoint

Development branch `dev/aegis-core`. No merge to main, package publication or AWS deployment.

## Verified implementation units

- Existing v1 local LangGraph workflows, bounded registry, verification, PostgreSQL, approval queue, React console and offline BFCL selection study remain available.
- v2 organization bootstrap, per-agent credentials, member roles, rotation, revocation, heartbeats, scoped registry and versioned policy preview. A policy can be restored by submitting an earlier document as a new revision. Database tests exercise scope boundaries, fail-closed key handling and revision conflicts.

## Constraints

Tenant predicates and composite keys protect the new v2 records at the application layer. The local deployment still uses one database role. No independent isolation assessment, OIDC, external compliance certification or live cloud validation. Shared v1 credentials apply to the legacy local workspace only. Risk points are explicit rules, not a calibrated probability. No change to research results.

## Connected run lifecycle

81 local tests passed including disposable PostgreSQL and the pinned BFCL split. The v2 API records parent-child links, metadata-only outcomes, usage, rule points and policy alerts. Approvals support distinct credential votes, expiry, denial and single-use claims. The gateway only runs bounded registry functions and checks outputs independently. Outside that gateway, client reports stay unverified unless a separately authorized verifier supplies an evidence digest. A digest records a reference, it does not prove the quality of a verifier. Call limits count submitted spans over the prior hour.

## SDK 0.2.0

83 local tests passed with PostgreSQL, an actual Uvicorn socket and a nested async LangGraph invocation. The wheel built, installed into a clean target and imported. See [SDK guide](sdk/README.md). Pending work includes automatic discovery, durable delivery, native framework adapters, distributed propagation standards and a public package release.
