#!/usr/bin/env bash
set -euo pipefail
# 默认在 PORT 提供界面、API 和视频；传入 --dev 时另起支持热更新的 Vite 服务。
source "$(dirname "$0")/scripts/runtime.sh"
PORT="${PORT:-8000}"
if [[ ! -s "${SAFETRAJ_DB:-data/safetraj.duckdb}" ]]; then
  echo "缺少校准库。请先运行 bash scripts/bootstrap.sh，再用 .venv/bin/python -m safetraj.ingest --rlds-dir /path/to/rlds --per-suite 2 导入数据。" >&2
  exit 1
fi
# 已有后端依赖和静态页面时直接启动，便于离线演示。
if [[ ! -x .venv/bin/uvicorn || ! -s frontend/dist/index.html ]]; then
  bash scripts/bootstrap.sh
fi
if [[ "${1:-}" == "--dev" ]]; then
  DEV_PORT="${DEV_PORT:-5173}"
  printf 'Vite 开发入口 http://127.0.0.1:%s/\n' "$DEV_PORT"
  .venv/bin/uvicorn safetraj.api:app --host 127.0.0.1 --port "$PORT" &
  # 一起管理 API 与 Vite 的生命周期，退出开发模式时关闭两个子进程。
  api_pid=$!
  trap 'kill "$api_pid" "${vite_pid:-}" 2>/dev/null || true; wait || true' EXIT
  trap 'exit 130' INT TERM
  SAFETRAJ_API_ORIGIN="http://127.0.0.1:$PORT" ./frontend/node_modules/.bin/vite frontend --config frontend/vite.config.js --host 127.0.0.1 --port "$DEV_PORT" --strictPort &
  vite_pid=$!
  wait -n "$api_pid" "$vite_pid"
else
  printf 'SafeTraj-SQL http://127.0.0.1:%s/\n' "$PORT"
  exec .venv/bin/uvicorn safetraj.api:app --host 127.0.0.1 --port "$PORT"
fi
