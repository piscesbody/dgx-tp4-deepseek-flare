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

# ---- 前置断言（历史坑→护栏；任一失败拒绝导出）----
# A1 内存门：UMA 下 OOM=整机断电级（docs/70 §70.5.3）
AVAIL_KIB=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
[[ "$AVAIL_KIB" -ge $((30*1024*1024)) ]] || { echo "EXPORT-REFUSED: MemAvailable $((AVAIL_KIB/1024/1024))GiB < 30GiB（先停旧组/查占用）" >&2; exit 2; }
# A2 磁盘门：发布段峰值 ~750G + 起服 ingest 476G（源集群实录）
AVAIL_G=$(df --output=avail -BG "$TP4F_NODE_WORKROOT" | tail -1 | tr -dc '0-9')
[[ "$AVAIL_G" -ge 750 ]] || { echo "EXPORT-REFUSED: NODE_WORKROOT 可用 ${AVAIL_G}G < 750G（发布段峰值；清理指引 docs/40 §40.3.4）" >&2; exit 2; }
# A3 僵尸 rank 占卡：任一 GPU 已用 >10MiB 即拒（须先整组停净）
GPU_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -rn | head -1)
[[ "${GPU_USED:-0}" -le 10 ]] || { echo "EXPORT-REFUSED: GPU 已用 ${GPU_USED}MiB（疑似僵尸 rank/残留进程；按 docs/70 §70.1.3 整组停净后重试）" >&2; exit 2; }
# A4 服务不在线：health 200 说明现役组在跑，导出必须先停服（同内存账理由）
if curl -s -o /dev/null -m 3 "$TP4F_API_URL/health"; then
  echo "EXPORT-REFUSED: $TP4F_API_URL health 有响应——服务在线时禁止导出（内存账+量具独占纪律）" >&2; exit 2
fi

cd "$R/source"
exec "$V/bin/python" -m ignition export \
  "$TP4F_CHECKPOINT_DIR" \
  --rendezvous "${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT}" \
  $EXPORT_FLAGS
