#!/usr/bin/env bash
# Offline, CPU-only: extract the common robot, then check every original observation.
set -euo pipefail
source "${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"
: "${LIBERO_PYTHON:?Set the Python executable in the existing LIBERO/MuJoCo environment}"
: "${SAFETRAJ_RLDS_DIR:?Set the parent directory of the four read-only RLDS suites}"
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1 MUJOCO_GL=glx PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="$ROOT/.tools/numba" MPLCONFIGDIR="$ROOT/.tools/matplotlib"
if [[ -n "${LIBERO_SOURCE_ROOT:-}" ]]; then export PYTHONPATH="$LIBERO_SOURCE_ROOT:$PYTHONPATH"; fi
out="${SAFETRAJ_STAGE35_WORK:-$ROOT/logs/stage35-data}"
release="${SAFETRAJ_SOURCE_RELEASE:-$ROOT/data/current}"
if [[ -z "${SAFETRAJ_SOURCE_RELEASE:-}" ]]; then
  release="$("$ROOT/.venv/bin/python" - "$release" <<'PYTHON'
import json,sys
from pathlib import Path
current=Path(sys.argv[1])
base=json.loads((current/"build_report.json").read_text(encoding="utf-8")).get("parent_inventory_sha256")
if base:
    prior=current.parent/"releases"/("stage1-"+base[:24])
    if not prior.is_dir():raise SystemExit("Set SAFETRAJ_SOURCE_RELEASE to the Stage 1 source release.")
    current=prior
print(current)
PYTHON
)"
fi
mkdir -p "$out/robot"
node_bin="${NODE:-$(command -v node || true)}"
if [[ -z "$node_bin" ]]; then node_bin="$("$ROOT/.venv/bin/python" -c 'from pathlib import Path;import playwright;print(Path(playwright.__file__).parent/"driver/node")')";fi
"$LIBERO_PYTHON" -m safetraj.panda_export --release "$release" --out "$out/robot" --node "$node_bin"
"$LIBERO_PYTHON" scripts/verify_panda_fk.py --rlds-dir "$SAFETRAJ_RLDS_DIR" --tree "$out/robot/panda_kinematics.json" --rows "$out/joint_rows.csv" --report "$out/fk.json"
"$ROOT/.venv/bin/python" -m safetraj.robot_release --source "$release" --data "$ROOT/data" --work "$out"
