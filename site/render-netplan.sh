#!/usr/bin/env bash
# render-netplan.sh — 从 site.env 渲染单节点 fabric netplan（90-fabric.yaml）。
# 寻址约定（docs/10 §10.1.2）：链路 i（node_i ↔ node_{i+1}，链路 4 = node4↔node1）= $FABRIC_NET_BASE.i.0/24；
# 节点 j 在链路 i 上的地址 = $FABRIC_NET_BASE.i.j（例：node1 在链路 4 = 10.100.4.1 = RENDEZVOUS_ADDR）。
# 用法：render-netplan.sh <node1..node4> <链路低号口netdev> <链路高号口netdev> [--write]
#   node2 例：bash site/render-netplan.sh node2 eth5 eth7            # 干跑打印
#             bash site/render-netplan.sh node2 eth5 eth7 --write    # 写 /etc/netplan/90-fabric.yaml（需 sudo）
# 退出码：0=成功；2=参数/配置错误。
set -euo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../tools/lib" && pwd)"
source "$LIB/site.sh"

NODE="${1:?用法: render-netplan.sh <node1..node4> <ifaceA> <ifaceB> [--write]}"
IFA="${2:?缺链路低号口 netdev 名（ip -br link 实核）}"
IFB="${3:?缺链路高号口 netdev 名}"
WRITE=0
[[ "${4:-}" == "--write" ]] && WRITE=1

case "$NODE" in
  node1) LO=1; HI=4;;
  node2) LO=1; HI=2;;
  node3) LO=2; HI=3;;
  node4) LO=3; HI=4;;
  *) echo "节点名须为 node1..node4" >&2; exit 2;;
esac
N="${NODE#node}"
B="$TP4F_FABRIC_NET_BASE"
LO_ADDR="$B.$LO.$N/24"
HI_ADDR="$B.$HI.$N/24"

YAML=$(cat <<EOF
# 由 site/render-netplan.sh 生成（$NODE：链路$LO 口=$IFA / 链路$HI 口=$IFB）。勿手改；重渲染覆盖。
network:
  version: 2
  ethernets:
    $IFA:
      mtu: $TP4F_FABRIC_MTU
      addresses: [$LO_ADDR]
    $IFB:
      mtu: $TP4F_FABRIC_MTU
      addresses: [$HI_ADDR]
EOF
)

if [[ $WRITE -eq 1 ]]; then
  DEST=/etc/netplan/90-fabric.yaml
  printf '%s\n' "$YAML" | sudo tee "$DEST" >/dev/null
  echo "[ok] 已写 $DEST；执行 netplan generate 自检 + netplan apply 生效，随后 ip -br addr 逐口核对"
else
  printf '%s\n' "$YAML"
  echo "#（干跑；加 --write 写入 /etc/netplan/90-fabric.yaml）" >&2
fi
