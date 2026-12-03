#!/usr/bin/env bash
# Single CPU allocation. All experiment connections use the frozen production data read-only.
set -euo pipefail
source "${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="${SAFETRAJ_TMPDIR:-/tmp}" MPLBACKEND=Agg
: "${SAFETRAJ_RLDS_DIR:?Set the parent of the read-only RLDS suites}"
mkdir -p benchmarks
export MPLCONFIGDIR="$TMPDIR/safetraj-mpl-${SAFETRAJ_RUN_ID:-$$}"
py="$ROOT/.venv/bin/python"
case "${1:-all}" in all|ui|benchmark|figures|presentation) ;; *) echo "Use all, ui, benchmark, figures or presentation" >&2; exit 2 ;; esac
stage="${1:-all}"
ui_status=0
if [[ "$stage" == all || "$stage" == presentation || "$stage" == ui ]]; then
  (
    set -e
    node_bin="${NODE:-$(command -v node || true)}"
    if [[ -z "$node_bin" ]]; then
      node_bin="$("$py" -c 'import pathlib,playwright;print(pathlib.Path(playwright.__file__).parent/"driver/node")')"
    fi
    cd "$ROOT/frontend"
    "$node_bin" node_modules/vite/bin/vite.js build || exit $?
    cd "$ROOT"
    "$py" scripts/stage3_browser.py
  ) || ui_status=$?
fi
if [[ "$stage" == all || "$stage" == benchmark ]]; then
  "$py" scripts/run_stage3_benchmarks.py
fi
if [[ "$stage" != ui ]]; then
  "${PLOT_PYTHON:-$py}" scripts/stage3_figures.py benchmarks
  "$py" scripts/stage3_report.py benchmarks
fi
if (( ui_status == 0 )) && [[ -e benchmarks/figures/figure_checks.json && -e logs/stage3-screenshots-en/stage3-ui-report.json ]]; then
  "$py" scripts/stage3_report.py benchmarks --pack
fi
exit "$ui_status"
