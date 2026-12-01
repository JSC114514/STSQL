#!/usr/bin/env bash
# Replay the affected query workloads from their frozen inputs and regenerate only Figure 1.
set -euo pipefail
source "${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="${SLURM_TMPDIR:-/tmp}" MPLBACKEND=Agg
export MPLCONFIGDIR="$TMPDIR/safetraj-pruning-mpl-${SLURM_JOB_ID:-$$}"
py="$ROOT/.venv/bin/python"
work="$ROOT/benchmarks/runs/native-semijoin"
base="$ROOT/benchmarks/baselines/stage3-167839"
mode="${1:-measure}"
case "$mode" in measure|figures) ;; *) exit 2 ;; esac
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1
mkdir -p "$work/figures"
if [[ "$mode" == measure ]]; then
  "$py" scripts/run_stage3_benchmarks.py --baseline-dir "$base" --db-dir "$ROOT/benchmarks/dbs" --out "$work"
fi
cp benchmarks/figures/figure_checks.json "$work/figures/figure_checks.json"
"${PLOT_PYTHON:-$py}" scripts/stage3_figures.py "$work" --fig1-only
"$py" scripts/publish_pruning_results.py "$work"
