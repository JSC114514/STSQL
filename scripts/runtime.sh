#!/usr/bin/env bash
# 供构建、启动和验收脚本共同载入，从本脚本位置确定项目根目录。
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
# 使用项目虚拟环境；Node 和 npm 由调用方的 PATH 提供。
export PATH="$ROOT/.venv/bin:$PATH"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
# 缓存、浏览器文件和临时文件集中放在本地 .tools 目录。
export PIP_CACHE_DIR="$ROOT/.tools/pip-cache" npm_config_cache="$ROOT/.tools/npm-cache"
export TMPDIR="$ROOT/.tools/tmp" XDG_CACHE_HOME="$ROOT/.tools/cache" XDG_CONFIG_HOME="$ROOT/.tools/config"
export PLAYWRIGHT_BROWSERS_PATH="$ROOT/.tools/browsers"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export NO_PROXY="localhost,127.0.0.1,::1${NO_PROXY:+,$NO_PROXY}" no_proxy="localhost,127.0.0.1,::1${no_proxy:+,$no_proxy}"
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME"
cd "$ROOT"
