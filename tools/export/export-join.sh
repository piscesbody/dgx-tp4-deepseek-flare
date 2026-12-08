#!/usr/bin/env bash
# export-join.sh — Hyperflare v2.0.0 模型导出 peer join（node2..4 各自执行；参数=本机 rank 1/2/3）。
set -euo pipefail
umask 077

RANK="${1:?rank (1..3) required}"
[[ "$RANK" =~ ^[1-3]$ ]] || { echo "EXPORT-REFUSED: peer rank 必须为 1/2/3，收到: $RANK" >&2; exit 2; }

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

V2="$TP4F_V2_ROOT"
RECIPES_DIR="$V2/src/recipes"
CONFIG_TOML="$V2/config/config.toml"
RUNNER="$TP4F_REPO_ROOT/tools/export/export_runner.py"

[[ -d "$RECIPES_DIR/.venv" ]] || { echo "EXPORT-REFUSED: 未找到 $RECIPES_DIR/.venv" >&2; exit 2; }

export PATH="$V2/bin:$RECIPES_DIR/.venv/bin:/usr/local/cuda/bin:$PATH"
export TMPDIR="${TMPDIR:-/var/tmp/hyperflare-export}"
mkdir -p -m 700 "$TMPDIR"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export GLOO_SOCKET_IFNAME="$TP4F_FABRIC_IFACES"
export B12X_ROCE_GID_INDEX="$TP4F_ROCE_GID_INDEX"
export OMP_NUM_THREADS=2
export OPENBLAS_NUM_THREADS=2
export PYTHONMALLOC=malloc_debug
export HF_SITE_RING_RSAG_ALLREDUCE="${EXPORT_RING_RSAG_ALLREDUCE:-1}"
unset HF_SITE_RING_FP32_REDUCE || true

cd "$RECIPES_DIR"
exec "$RECIPES_DIR/.venv/bin/python" -B "$RUNNER" join \
  --config "$CONFIG_TOML" \
  "${TP4F_RENDEZVOUS_ADDR}:${TP4F_EXPORT_RENDEZVOUS_PORT}" \
  --rank "$RANK" --ranks 4
