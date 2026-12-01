#!/usr/bin/env bash
# 只读挂载当前生产版本，临时账本承担审阅测试。浏览器使用 SwiftShader 软件渲染。
set -euo pipefail
runtime="$(dirname "${BASH_SOURCE[0]}")/runtime.sh"
if [[ ! -r "$runtime" && -n "${SLURM_JOB_ID:-}" ]]; then runtime="${SAFETRAJ_PROJECT_ROOT:-$PWD}/scripts/runtime.sh"; fi
source "$runtime"
export CUDA_VISIBLE_DEVICES="" LIBGL_ALWAYS_SOFTWARE=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="${SLURM_TMPDIR:-/tmp}"
python_bin="$ROOT/.venv/bin/python"
node_bin="${NODE:-$(command -v node || true)}"
if [[ -z "$node_bin" ]]; then
  node_bin="$("$python_bin" -c 'import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent/"driver/node")')"
fi
(cd "$ROOT/frontend" && "$node_bin" node_modules/vite/bin/vite.js build)
"$python_bin" - <<'PY'
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from safetraj.build_production import verify_release

sys.path.insert(0, str(Path("scripts").resolve()))
from verify_stage1 import browser_entry, http_service

data = Path(os.environ.get("SAFETRAJ_DATA_DIR", "data")).resolve()
output = Path(os.environ.get("SAFETRAJ_STAGE2_OUTPUT", "logs/stage2-screenshots")).resolve()
output.mkdir(parents=True, exist_ok=True)
def check_publication():
    release = (data / "safetraj.duckdb").resolve().parent
    report = verify_release(release)
    return {"release": release.name, "inventory_sha256": report["inventory_sha256"],
            "report_sha256": hashlib.sha256((release/"build_report.json").read_bytes()).hexdigest(),
            "bytes": report["bytes"]["total"], "counts": report["counts"]}

before = check_publication()
with TemporaryDirectory(prefix="st2-qa-") as directory:
    scratch = Path(directory)
    with http_service(data,scratch) as client:
        subprocess.run([sys.executable,"scripts/browser_check.py","--stage2","--url",str(client.base_url),
                        "--out-dir",str(output)],check=True)
        legacy_case = browser_entry(str(client.base_url), scratch)
after = check_publication()
if after != before:
    raise RuntimeError("Production asset or current release changed during UI verification")
path = output / "stage2-report.json"
qa = json.loads(path.read_text(encoding="utf-8"))
qa.update(production_before=before,production_after=after,classic_browser_regression=legacy_case,
          slurm_job=os.environ.get("SLURM_JOB_ID"),production_assets_identical=True)
path.write_text(json.dumps(qa,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
print("Validated immutable release",after["release"],after["bytes"],"bytes", flush=True)
PY
