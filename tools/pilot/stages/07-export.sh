#!/usr/bin/env bash
# stage 7：Hyperflare v2.0.0 16K 闭环核心导出（peer join 先起、setsid 防 SIGHUP）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"

read -r -a NODE_ARR <<< "$TP4F_NODES"
KIT="$TP4F_NODE_WORKROOT/replica-kit"

for RANK in 1 2 3; do
  h="${NODE_ARR[$RANK]}"
  remote_bg "$h" "/tmp/hyperflare-export-join-$RANK.log" \
    "bash '$KIT/tools/export/export-join.sh' $RANK"
done
sleep 5

echo "[提示] 已在 peer 节点拉起 export-join.sh 1/2/3；日志位于各机 /tmp/hyperflare-export-join-{1..3}.log"
echo "[动作] 在 ${NODE_ARR[0]} 上执行：bash $KIT/tools/export/export-rank0.sh（前置四断言内置；热缓存约 24 分钟）"
echo "完成后请将生成的核心目录名填入 site/site.env 的 CORE_NAME（或保留默认自动定位）。"
