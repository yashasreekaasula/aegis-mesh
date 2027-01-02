#!/usr/bin/env bash
# Exercise two new loopback-only clusters. Never attach to the caller's database.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
for bin in initdb pg_ctl pg_dump pg_restore; do
    command -v "$bin" >/dev/null || { echo "PostgreSQL server binaries required" >&2; exit 1; }
done
root=$(mktemp -d /tmp/mesh-drill.XXXXXXXX)
export PGHOST=127.0.0.1 PGUSER=drill PGDATABASE=postgres
PGPORT=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export PGPORT
unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGDATABASE_URL MESH_AGENT_TOKEN MESH_AUDITOR_TOKEN
export PGPASSWORD=$(python -c 'import secrets;print(secrets.token_hex(32))')
export MESH_DATABASE_URL="host=$PGHOST dbname=postgres user=drill port=$PGPORT"
export MESH_OPERATOR_TOKEN=$(python -c 'import secrets;print(secrets.token_hex(32))')
export MESH_REQUIRE_DB=1
printf '%s\n' "$PGPASSWORD" > "$root/password"
cluster=""
cleanup() {
    if [[ -n "$cluster" && -e "$cluster/postmaster.pid" ]]; then
        pg_ctl -D "$cluster" -m fast -w stop >/dev/null || return 1
    fi
    rm -rf -- "$root"
}
trap cleanup EXIT
create_cluster() {
    cluster="$root/$1"
    initdb --no-locale --encoding=UTF8 -U drill -D "$cluster" --auth=scram-sha-256 --pwfile="$root/password" > /dev/null
    printf "\nlisten_addresses='127.0.0.1'\nunix_socket_directories=''\nport=%s\n" "$PGPORT" >> "$cluster/postgresql.conf"
    pg_ctl -D "$cluster" -l "$root/$1.log" -w start >/dev/null || { tail -8 "$root/$1.log"; exit 1; }
}
phase() {
    PYTHONPATH="$PWD" .venv/bin/python tests/recovery/probe.py "$1" "$root"
}
create_cluster original
phase pending
pg_ctl -D "$cluster" -m fast -w stop >/dev/null
phase offline
pg_ctl -D "$cluster" -l "$root/original.log" -w start >/dev/null
phase claim
pg_dump --host="$PGHOST" --port="$PGPORT" --username=drill --dbname=postgres --format=custom --file="$root/audit.dump" --no-owner --no-privileges
pg_ctl -D "$cluster" -m fast -w stop >/dev/null
create_cluster restored
pg_restore --host="$PGHOST" --port="$PGPORT" --username=drill --dbname=postgres --single-transaction --exit-on-error --no-owner --no-privileges "$root/audit.dump"
phase restored
