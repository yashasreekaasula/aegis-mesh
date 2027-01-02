#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
if ! docker compose version >/dev/null 2>&1; then
    echo "Docker Compose v2 is required" >&2
    exit 1
fi
unset MESH_AGENT_TOKEN MESH_OPERATOR_TOKEN MESH_DB_PASSWORD MESH_GROUP_KEY
mkdir -p private
if [[ ! -e private/local.env ]]; then
    python3 - <<'PY'
import secrets
with open("private/local.env", "x") as f:
    for name in ("MESH_OPERATOR_TOKEN", "MESH_DB_PASSWORD"):
        print(name + "=" + secrets.token_hex(32),file=f)
PY
fi
if ! grep -q '^MESH_AGENT_TOKEN=' private/local.env; then
    python3 -c 'import secrets; print("MESH_AGENT_TOKEN="+secrets.token_hex(32))' >> private/local.env
fi
if ! grep -q '^MESH_GROUP_KEY=' private/local.env; then
    python3 -c 'import secrets; print("MESH_GROUP_KEY="+secrets.token_hex(32))' >> private/local.env
fi
# Release archives work without a Git repository.
MESH_VERSION=$(sed -n 's/^version = "\([^"]*\)"/\1/p' pyproject.toml | head -n 1)
if [[ -d .git || -f .git ]]; then
    MESH_VERSION="$MESH_VERSION+$(git rev-parse --short HEAD)"
fi
export MESH_VERSION
case "${1:-up}" in
    up) docker compose --env-file private/local.env up --build -d --wait
        python3 scripts/check_stack.py
        echo "Use private port 8000. Copy only MESH_OPERATOR_TOKEN from private/local.env." ;;
    down) docker compose --env-file private/local.env down ;;
    status) docker compose --env-file private/local.env ps ;;
    *) echo "Usage: bash scripts/local.sh [up|down|status]" >&2; exit 2 ;;
esac
