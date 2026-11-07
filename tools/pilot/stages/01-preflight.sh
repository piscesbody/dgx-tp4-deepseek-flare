#!/usr/bin/env bash
# stage 1：四机只读体检。判据：四机 SSH 通 + preflight 报告落盘 deploy/。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
OUT="$TP4F_REPO_ROOT/deploy/preflight-$(date +%Y%m%dT%H%M%S)"
for N in ${TP4F_NODES:-node1 node2 node3 node4}; do
  ssh "$N" true || { echo "FAIL: $N SSH 不通（site.env MGMT_IPS / site/ssh-jump-config.sh --write）" >&2; exit 4; }
  ssh "$N" "bash -s" < "$TP4F_REPO_ROOT/site/preflight.sh" --report "/tmp/pf-$N.txt" || true
  scp -q "$N:/tmp/pf-$N.txt" "$OUT-$N.txt" 2>/dev/null || echo "[warn] $N 报告拉取失败（检查 mstflint/perftest）"
done
ls "$OUT"-node*.txt >/dev/null 2>&1 && echo "preflight 报告：$OUT-node*.txt（人工过目 fabric 口名/GID，回填 site.env 后进 stage 2）"
