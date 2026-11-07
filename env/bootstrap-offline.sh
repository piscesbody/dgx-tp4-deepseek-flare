#!/usr/bin/env bash
# bootstrap-offline.sh — 无外网节点的 uv 环境引导（wheelhouse 路径）。
# 用法：bootstrap-offline.sh /path/to/wheelhouse
set -euo pipefail
WH="${1:?用法: bootstrap-offline.sh /path/to/wheelhouse}"
ENV_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

[[ -f "$WH/SHA256SUMS.manifest" ]] || { echo "wheelhouse 缺 SHA256SUMS.manifest：$WH" >&2; exit 1; }

# 清单校验（在 wheelhouse 目录内执行）
if (cd "$WH" && sha256sum -c SHA256SUMS.manifest >/dev/null 2>&1); then
  echo "[ok] wheelhouse 清单校验通过"
else
  (cd "$WH" && sha256sum -c SHA256SUMS.manifest || true) >&2
  echo "wheelhouse 清单校验失败：传输损坏或清单过期" >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  if [[ -x "$WH/uv-installer/uv" ]]; then
    export PATH="$WH/uv-installer:$PATH"
  else
    echo "节点无 uv 且 wheelhouse 未带 uv-installer/（获取方式见 WHEELHOUSE.md）" >&2
    exit 1
  fi
fi

cd "$ENV_DIR"
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --offline --find-links "$WH/wheelhouse" -r <(uv export --format requirements-txt --no-hashes 2>/dev/null || cat requirements.txt)
echo "离线环境就绪：$ENV_DIR/.venv"
