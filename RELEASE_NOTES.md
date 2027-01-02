# AEGIS-MESH v0.1.0-beta.1

This first beta supervises tool requests from connected agents. Register an agent, attach the Python SDK or REST interface, and inspect real calls in the React console. Observe calls, apply versioned policies, review specific requests and inspect independent verification results.

## Run locally or in a private Codespace

1. Extract `aegis-mesh-0.1.0-beta.1.zip` and open the extracted directory. Use Python 3 and Docker Compose v2 with support for `--wait`.
2. Run `bash scripts/local.sh up`. Open [the local console](http://localhost:8000) or open private port 8000 in Codespaces.
3. Sign in with the operator token generated in `private/local.env`. Create a workspace under **Access** and follow the [integration guide](https://github.com/yashasreekaasula/aegis-mesh/blob/v0.1.0-beta.1/sdk/README.md). Keep credentials private.
4. In the agent's Python 3.10+ environment, install the separately versioned SDK using `python -m pip install ./sdk` from the source directory or install the attached wheel.
5. Run `bash scripts/local.sh down` to stop the stack. The database volume persists.

To verify downloads, place the named ZIP, wheel and SHA256SUMS together and run `sha256sum -c SHA256SUMS` on Linux.

## Scope and limitations

- Instrumentation is required. Observation records calls. Enforcement depends on routing execution through the governed boundary. The gateway executes only supported tools.
- The recovery drill covers PostgreSQL outages, restarts and a completed checkpoint restore. External callbacks require reconciliation.
- Connected risk scores use rules. The BFCL experiments and AEGIS-TRACE export support research. The pilot did not establish an advantage for adaptive supervision.
- This is a private, single-instance evaluation build. Enterprise SSO, production isolation and AWS hosting remain outstanding. No hosted endpoint is included.
