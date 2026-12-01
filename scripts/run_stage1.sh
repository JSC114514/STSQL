#!/usr/bin/env bash
# 从已有 Stage 0 的冻结清册构建全量发布，再以独立临时账本验收实际 HTTP/React 入口。
set -euo pipefail
# sbatch 执行的是 spool 中的脚本副本，实际工程由 --chdir 指定；普通 shell 从脚本定位。
runtime="$(dirname "${BASH_SOURCE[0]}")/runtime.sh"
if [[ ! -r "$runtime" && -n "${SLURM_JOB_ID:-}" ]]; then
  runtime="${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"
fi
source "$runtime"
: "${SAFETRAJ_RLDS_DIR:?Set the parent directory of the four read-only RLDS suites}"
: "${SAFETRAJ_PREFLIGHT_DIR:?Set the Stage 0 measurements directory}"
data_dir="${SAFETRAJ_DATA_DIR:-$ROOT/data}"
audit_dir="${SAFETRAJ_QA_DIR:-$ROOT/logs/stage1-${SLURM_JOB_ID:-local}}"
mkdir -p "$audit_dir"
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1 PYTHONDONTWRITEBYTECODE=1
# Chrome 的 Unix socket 有路径长度限制。该临时目录由 Python/Chrome 自行清理。
export TMPDIR="${SLURM_TMPDIR:-/tmp}"
python_bin="$ROOT/.venv/bin/python"
if [[ -z "${NODE:-}" ]]; then
  NODE="$(command -v node || true)"
  if [[ -z "$NODE" ]]; then
    NODE="$("$python_bin" -c 'import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver/node")')"
  fi
  export NODE
fi
"$python_bin" -m safetraj.build_production --data-dir "$data_dir"
"$python_bin" -m safetraj.build_production --verify-only --data-dir "$data_dir"
(cd "$ROOT/frontend" && "$NODE" node_modules/vite/bin/vite.js build)
"$python_bin" "$ROOT/scripts/verify_stage1.py" --data-dir "$data_dir" \
  --preflight-dir "$SAFETRAJ_PREFLIGHT_DIR" --rlds-dir "$SAFETRAJ_RLDS_DIR" \
  --output "$audit_dir/verification.json" --browser
