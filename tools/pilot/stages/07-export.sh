#!/usr/bin/env bash
# stage 7：Hyperflare v2.7.0 16K 闭环 + 80 张投机图核心导出（支持 DEPLOY_MODE=official|moss|both）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"

read -r -a NODE_ARR <<< "$TP4F_NODES"
KIT="$TP4F_NODE_WORKROOT/replica-kit"

echo "== stage 7 导出计划：DEPLOY_MODE=$TP4F_DEPLOY_MODE（启用权重：$TP4F_ENABLED_WEIGHTS，默认在线：$TP4F_ACTIVE_WEIGHT）=="
for RANK in 1 2 3; do
  h="${NODE_ARR[$RANK]}"
  remote_bg "$h" "/tmp/hyperflare-export-join-$RANK.log" \
    "bash '$KIT/tools/export/export-join.sh' $RANK"
done
sleep 5

echo "[提示] 已在 peer 节点拉起 export-join.sh 1/2/3；日志位于各机 /tmp/hyperflare-export-join-{1..3}.log"
case "$TP4F_DEPLOY_MODE" in
  official)
    echo "[动作] 仅原版模式（official）：在 ${NODE_ARR[0]} 上执行："
    echo "       bash $KIT/tools/export/export-rank0.sh --weight official"
    echo "       完成后填入 OFFICIAL_CORE_NAME，并执行 boot-cluster.sh.template prestage --weight official。"
    ;;
  moss)
    echo "[动作] 仅无审核模式（moss / MOSS-AI）：在 ${NODE_ARR[0]} 上执行："
    echo "       bash $KIT/tools/export/export-rank0.sh --weight moss"
    echo "       完成后填入 MOSS_CORE_NAME，并执行 boot-cluster.sh.template prestage --weight moss。"
    ;;
  both)
    echo "[动作] 双权重模式（both）："
    echo "  1) 先导 Official：bash $KIT/tools/export/export-rank0.sh --weight official"
    echo "  2) 再备齐 MOSS-AI（如已有 Official 48 片底本，推荐按 docs/45-weight-delta-download.md 用差量法：22 片软链 + 1.237 GB 骨干差量 + 3 片 MTP 全片，公网总计仅拉 9.170 GB）并重新拉起 peers 后导出："
    echo "     bash $KIT/tools/export/export-rank0.sh --weight moss"
    echo "  3) 两套核心名分别填入 OFFICIAL_CORE_NAME 与 MOSS_CORE_NAME，并各自执行 prestage 预分发验签。"
    ;;
esac
echo "[参考耗时] 16K + 80 投机图：热 b12x 缓存约 25-34 分钟（MOSS 实测 25m20s），首次冷调优约 1.4-2 小时。"
