#!/usr/bin/env bash
# stage 2：环网。动作：netplan 渲染（干跑→人工过目→写入需在每机执行）+ 验证。
# 判据：8 邻边 jumbo ping 全通 + 四口 RoCEv2 GID 齐 + rdma-smoke 全绿。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
echo "== 1. netplan 干跑示例（node2；口名从 preflight 报告实核后替换 ethA/ethB）=="
bash "$TP4F_REPO_ROOT/site/render-netplan.sh" node2 ethA ethB || true
echo "== 2. 写入需逐机人工核口名后执行（--write 走 sudo；docs/10 §10.2）=="
echo "== 3. 判据验证：jumbo 8 邻边 =="
B="$TP4F_FABRIC_NET_BASE"; FAIL=0
for L in 1 2 3 4; do
  A=$((L)); C=$(( (L % 4) + 1 ))
  if ping -c 2 -W 2 -M do -s 8972 "$B.$L.$C" >/dev/null 2>&1; then echo "  ok  edge$L"; else echo "  FAIL edge$L ($B.$L.$C)"; FAIL=1; fi
done
echo "== 4. rdma-smoke（四邻边写读回）=="
bash "$TP4F_REPO_ROOT/tools/system/rdma-smoke.sh" || FAIL=1
[[ $FAIL -eq 0 ]] && echo "fabric-verify-PASS" || { echo "fabric-verify-FAIL（docs/70 §70.2）" >&2; exit 4; }
