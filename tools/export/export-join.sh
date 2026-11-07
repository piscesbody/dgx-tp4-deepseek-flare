#!/usr/bin/env bash
# export-join.sh — 模型导出 peer join（node2..4 各自执行；参数=本机 rank 1/2/3）。
# 源：ops/changes/20261104-upstream-baseline/export-join-03.sh（2026-11-07 脱敏改造）
# 改造面：路径/地址 → site.env； rendezvous 与 GID 从 site.env 注入。
set -euo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"

R="$TP4F_NODE_WORKROOT/upstream-baseline"
V="$TP4F_NODE_WORKROOT/export-venv"
FI="$TP4F_NODE_WORKROOT/flashinfer-tip"
export PYTHONPATH="$R/dist:$FI:$V/lib/python3.12/site-packages"
export PATH="$R/transport-bin:$R/dist:$PATH"
export B12X_ROCE_GID_INDEX="$TP4F_ROCE_GID_INDEX"
cd "$R/source"
exec "$V/bin/python" -m ignition join "${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT}" --rank "$1" --ranks 4 --gpu 0
