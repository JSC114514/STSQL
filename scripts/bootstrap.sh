#!/usr/bin/env bash
set -euo pipefail
# 在项目虚拟环境中安装 Python 依赖，并构建供 FastAPI 提供的 React 页面。
source "$(dirname "$0")/runtime.sh"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
    # BASE_PYTHON 可指定解释器，默认使用 PATH 中的 python3。
    "${BASE_PYTHON:-python3}" -m venv "$ROOT/.venv"
fi
"$ROOT/.venv/bin/python" -m pip --disable-pip-version-check install --retries 2 --timeout 30 --prefer-binary -r requirements-dev.txt
# 有锁文件时按已记录的依赖版本安装，再生成 frontend/dist。
if [[ -f frontend/package-lock.json ]]; then
    npm --prefix frontend ci --no-audit --no-fund
else
    npm --prefix frontend install --no-audit --no-fund
fi
npm --prefix frontend run build
