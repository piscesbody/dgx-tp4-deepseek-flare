#!/usr/bin/env bash
# bootstrap.sh — 节点侧 uv 环境引导（有外网路径）。
# 前提：aarch64 Linux 节点、能访问 PyPI；四机同路径执行。
set -euo pipefail
ENV_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v uv >/dev/null 2>&1; then
  echo "--- 安装 uv 到 ~/.local/bin ---"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || { echo "uv 安装失败" >&2; exit 1; }

cd "$ENV_DIR"
if [[ -f uv.lock ]]; then
  uv sync --locked
else
  echo "[警告] uv.lock 尚未入库（需源集群 node1 生成，见 WHEELHOUSE.md）；退化为 uv sync 无锁" >&2
  uv sync
fi
echo "环境就绪：$ENV_DIR/.venv"
