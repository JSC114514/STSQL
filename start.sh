#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
python="$root/.venv/bin/python"
if [[ ! -x "$python" ]]; then
  "${BASE_PYTHON:-python3}" -m venv "$root/.venv"
fi
"$python" -m pip install --disable-pip-version-check --quiet -r "$root/requirements-demo.txt"
exec "$python" "$root/run_demo.py" "$@"
