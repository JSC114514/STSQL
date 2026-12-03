#!/usr/bin/env bash
set -euo pipefail
source "${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR="${SAFETRAJ_TMPDIR:-/tmp}"
work="${SAFETRAJ_STAGE35_WORK:-$ROOT/logs/stage35-data}"
py="$ROOT/.venv/bin/python"
id="$(cat "$work/release_id.txt")"
candidate="$ROOT/data/releases/$id"
screens="${SAFETRAJ_STAGE35_SCREENS:-$ROOT/logs/stage35-screenshots}"
mode="${1:-all}"
case "$mode" in all|deploy|browser|publish) ;; *) exit 2 ;; esac
export SAFETRAJ_FRONTEND_DIST="$work/frontend/dist"
if [[ "$mode" != publish ]]; then
  node_bin="${NODE:-$(command -v node || true)}"
  if [[ -z "$node_bin" ]]; then node_bin="$("$py" -c 'from pathlib import Path;import playwright;print(Path(playwright.__file__).parent/"driver/node")')";fi
  (cd frontend && "$node_bin" node_modules/vite/bin/vite.js build --outDir "$SAFETRAJ_FRONTEND_DIST" --emptyOutDir)
fi
deploy_status=0
ui_status=0
if [[ "$mode" == all || "$mode" == deploy ]]; then
  "$py" scripts/package_release.py --source "$candidate" --metadata "$work/data_release.json"
  prior="${SAFETRAJ_SOURCE_RELEASE:-$ROOT/data/current}"
  if [[ "$candidate" -ef "$prior" ]]; then
    prior="$ROOT/data/releases/$("$py" -c 'import json,sys;from pathlib import Path;print("stage1-"+json.loads((Path(sys.argv[1])/"build_report.json").read_text(encoding="utf-8"))["parent_inventory_sha256"][:24])' "$candidate")"
  fi
  "$py" scripts/verify_stage35_deploy.py --release "$candidate" --previous "$prior" \
      --config "$work/data_release.json" --archive "$ROOT/dist_release/safetraj-data-$id.zip" --output "$work/deploy.json" || deploy_status=$?
  "$py" scripts/check_stage35_container.py --config "$work/data_release.json" --release "$candidate" --dist "$SAFETRAJ_FRONTEND_DIST" --output "$work/container.json"
fi
if [[ "$mode" == all || "$mode" == browser ]]; then
  if [[ "${SAFETRAJ_TEST_CHROME:-}" == pinned ]]; then
    CHROME_BIN="$("$py" scripts/get_test_chrome.py "$ROOT/.tools")"
    export CHROME_BIN
  fi
  mkdir -p "$screens"
  browser_check=("$py" scripts/check_stage35_browser.py --release "$candidate" --out "$screens")
  if command -v dbus-run-session >/dev/null; then
    # 批处理节点没有持久桌面会话，给实拍浏览器单独分配 D-Bus。
    SAFETRAJ_PRIVATE_BROWSER_BUS=1 dbus-run-session -- "${browser_check[@]}" || ui_status=$?
  else
    "${browser_check[@]}" || ui_status=$?
  fi
fi
if [[ "${SAFETRAJ_TEST_OCI_VFS:-0}" == 1 ]]; then
  "$py" scripts/check_stage35_container.py --config "$work/data_release.json" --release "$candidate" --dist "$SAFETRAJ_FRONTEND_DIST" --output "$work/container-vfs.json" --single-uid
fi
if [[ "${SAFETRAJ_FRESH_LAUNCH:-0}" == 1 && "$mode" != publish ]]; then
  "$py" scripts/verify_stage35_deploy.py --fresh-launch "$SAFETRAJ_FRONTEND_DIST" \
    --config "$work/data_release.json" --archive "$ROOT/dist_release/safetraj-data-$id.zip" --output "$work/fresh-launch.json"
fi
if (( deploy_status != 0 || ui_status != 0 )); then exit 1; fi
if [[ "$mode" == all || "$mode" == publish ]]; then
  "$py" scripts/publish_stage35.py --release "$candidate" --work "$work" --screens "$screens"
fi
