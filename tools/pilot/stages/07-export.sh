#!/usr/bin/env bash
# stage 7：模型全量导出（peer join 先起、setsid 防 SIGHUP）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
R=1
for RANK in 1 2 3; do
  remote_bg "node$((RANK+1))" "/tmp/join-$RANK.log" "$TP4F_NODE_WORKROOT/upstream-baseline/source/tools/deploy/export-join.sh $RANK" \
    || remote_bg "node$((RANK+1))" "/tmp/join-$RANK.log" "bash $TP4F_NODE_WORKROOT/export-join-wrapper.sh $RANK"
done
sleep 5
ssh node1 "bash $TP4F_REPO_ROOT_STUB 2>/dev/null; cd $TP4F_NODE_WORKROOT && bash -c 'source $TP4F_REPO_ROOT/tools/lib/site.sh 2>/dev/null; NOOP=1' " >/dev/null 2>&1 || true
# rank0 导出（node1 本机执行；前置断言在脚本内）
ssh node1 "REPO=$TP4F_REPO_ROOT; rsync -q -r --exclude .git --exclude deploy --exclude _staging /tmp/replica-repo/ /dev/null 2>/dev/null; true"
echo "[提示] export-rank0.sh 需仓库tools在node1可达：rsync 本仓 tools/ site/ config/ 到 node1:\$TP4F_NODE_WORKROOT/replica-kit/ 后执行"
echo "[动作] 人工/AI 执行：node1 上 bash <kit>/tools/export/export-rank0.sh（前置四断言内置；约 20-40 分钟）"
echo "完成后：promote-pkg.sh <包目录> && preseed-cache.sh，并把 primary SHA 填进 state（见 run 后提示）"
