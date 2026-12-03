#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd -P)"
if [[ "${1:-}" != --dev ]]; then
  py="${BASE_PYTHON:-python3}"
  if [[ -x "$root/.venv/bin/python" ]]; then py="$root/.venv/bin/python"; fi
  exec "$py" "$root/scripts/start_local.py" "$@"
fi
cd "$root"
source scripts/runtime.sh
PORT="${PORT:-8000}"
if [[ ! -x .venv/bin/uvicorn || ! -d frontend/node_modules ]]; then bash scripts/bootstrap.sh; fi
if [[ -z "${SAFETRAJ_DB:-}" ]]; then .venv/bin/python scripts/fetch_data.py; fi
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
