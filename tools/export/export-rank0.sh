#!/usr/bin/env bash
# export-rank0.sh — 模型导出 rank0（node1 发起端）。
# 源：ops/changes/20261104-upstream-baseline/export-rank0-03.sh（2026-11-07 脱敏改造）
# 改造面：路径/地址 → site.env + recipe.env；导出 flags 改由 config/recipe.env EXPORT_FLAGS
# 注入（冻结原文含 --markov-head-quantization fp8 --vocabulary-parallel-sampling，
# 与 -03 现场脚本差异即此两项，以 BASE-FREEZE-e2ee0ea4.json rebuild 段为准）。
# 前提：docs/40 §导出环境 已就绪（venv、flashinfer-tip、dist、transport-bin 均在 NODE_WORKROOT 布局下）。
set -euo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

R="$TP4F_NODE_WORKROOT/upstream-baseline"        # 源码树 dist/transport-bin 所在（见 docs/40 布局）
V="$TP4F_NODE_WORKROOT/export-venv"              # 导出 venv（四机同路径）
FI="$TP4F_NODE_WORKROOT/flashinfer-tip"          # flashinfer git pin 检出
export PYTHONPATH="$R/dist:$FI:$V/lib/python3.12/site-packages"
export PATH="$R/transport-bin:$R/dist:$PATH"
export B12X_ROCE_GID_INDEX="$TP4F_ROCE_GID_INDEX"
cd "$R/source"
exec "$V/bin/python" -m ignition export \
  "$TP4F_CHECKPOINT_DIR" \
  --rendezvous "${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT}" \
  $EXPORT_FLAGS
