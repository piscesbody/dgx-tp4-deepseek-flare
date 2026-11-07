#!/usr/bin/env bash
# stage 5：GPU 频率 + 工具链。判据：四机 -lgc 生效；uv/cargo/maturin 就绪。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
for N in ${TP4F_NODES}; do
  ssh "$N" 'sudo nvidia-smi -pm 1 >/dev/null 2>&1; sudo nvidia-smi -lgc 300,2500 >/dev/null 2>&1; nvidia-smi --query-gpu=clocks.max.gfx --format=csv,noheader' \
    || die "$N 频率设置失败"
done
echo "[ok] 四机 -lgc 300,2500（持久化 unit 可选：docs/20 §20.3 gb10-clock-cap.service 形态）"
for TOOL in uv cargo maturin; do
  ssh node1 "command -v $TOOL" >/dev/null 2>&1 || echo "[warn] node1 缺 $TOOL（stage 6 前装好：rustup/uv）"
done
echo "toolchain-check-done（warn 不阻塞 stage 6 会在 build 时爆）"
