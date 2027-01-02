#!/usr/bin/env bash
# Package committed files only. An optional tree lets maintainers rehearse staged changes.
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(realpath -m "${1:?Supply a new output directory}")
mkdir "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
name=aegis-mesh-0.1.0-beta.1
git archive --format=zip --prefix="$name/" -o "$out/$name.zip" "${2:-HEAD}"
unzip -tq "$out/$name.zip"
unzip -q "$out/$name.zip" -d "$work"
cd "$work/$name"
test ! -e private
test ! -e .env
test ! -e .venv
test -f RELEASE_NOTES.md
grep -Fxq 'version = "0.1.0b1"' pyproject.toml
bash -n scripts/local.sh
python -m pip wheel --no-deps --wheel-dir "$out" ./sdk
python -m pip install --no-index --no-deps --target "$work/installed" "$out/aegis_mesh_sdk-0.3.0-py3-none-any.whl"
cd "$work"
PYTHONPATH="$work/installed" python - <<'PY'
from aegis_mesh_sdk.verifier import evaluate
assert evaluate(1, 1, {"kind": "exact"}) == "PASSED"
assert evaluate(1, 2, {"kind": "exact"}) == "FAILED"
PY
cd "$out"
sha256sum *.zip *.whl > SHA256SUMS
sha256sum -c SHA256SUMS
