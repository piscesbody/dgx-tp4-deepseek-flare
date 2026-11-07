#!/usr/bin/env bash
# rdma-smoke.sh — 环网 RDMA 冒烟（mesh 验证的降级替代：四邻边 ib_write_bw 写读回）。
# 依赖：perftest（ib_write_bw）与 mstflint（show_gids）；缺失时给出安装提示。
# 用法（node1 发起，扫四邻边）：rdma-smoke.sh
# 退出码：0=四邻边全绿；1=有失败边；2=依赖缺失。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"

command -v ib_write_bw >/dev/null || { echo "DEP-MISSING: perftest 未装（sudo apt install perftest）；show_gids 需 mstflint" >&2; exit 2; }
B="$TP4F_FABRIC_NET_BASE"
N=1; FAIL=0
while [[ $N -le 4 ]]; do
  M=$(( (N % 4) + 1 ))    # 邻居：node1↔2、2↔3、3↔4、4↔1
  IP="$B.$N.$M"           # 本链路对端地址（链路 N 上 .M）
  echo -n "edge node$N↔node$M ($IP): "
  # 服务端在对端；客户端 1 秒写带宽测试
  ssh "node$M" "setsid nohup ib_write_bw -d mlx5_\$(grep -l \$(ip -br addr | grep '$B.$N.' | awk '{print \$3}' | cut -d/ -f1) /sys/class/infiniband/*/device/net/* 2>/dev/null | head -1 | cut -d/ -f5) -R >/tmp/bw.log 2>&1 &" 2>/dev/null || true
  sleep 2
  if ib_write_bw -d mlx5_0 -R "$IP" >/tmp/bw-client.log 2>&1; then
    echo "OK $(grep -oE '[0-9]+\.[0-9]+ Gb/s' /tmp/bw-client.log | tail -1)"
  else
    echo "FAIL（docs/70 §70.2：GID/MTU/链路三查）"; FAIL=1
  fi
  N=$((N+1))
done
exit $FAIL
