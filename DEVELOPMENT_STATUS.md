# AEGIS-MESH development checkpoint

Development branch `dev/aegis-core`. No merge to main, package publication or AWS deployment.

## Verified implementation units

- Existing v1 local LangGraph workflows, bounded registry, verification, PostgreSQL, approval queue, React console and offline BFCL selection study remain available.
- v2 organization bootstrap, per-agent credentials, member roles, rotation, revocation, heartbeats, scoped registry and versioned policy preview. A policy can be restored by submitting an earlier document as a new revision. Database tests exercise scope boundaries, fail-closed key handling and revision conflicts.

## Constraints

Tenant predicates and composite keys protect the new v2 records at the application layer. The local deployment still uses one database role. No independent isolation assessment, OIDC, external compliance certification or live cloud validation. Shared v1 credentials apply to the legacy local workspace only. Risk points are explicit rules, not a calibrated probability. No change to research results.
