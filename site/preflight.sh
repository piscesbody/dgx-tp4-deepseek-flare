#!/usr/bin/env bash
# preflight.sh — 节点只读体检（在四节点各自执行；不改任何状态）。
# 产出：接口/MTU/地址、RoCE GID、内核页大小、驱动、GPU、内存——复刻 docs/20 §20.4 核验清单的原始输入。
# 用法：bash site/preflight.sh [--report <path>]   # 缺省打印到 stdout
set -uo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../tools/lib" && pwd)"
source "$LIB/site.sh"

OUT="${2:-/dev/stdout}"
[[ "${1:-}" == "--report" ]] || { echo "用法: preflight.sh --report <path>" >&2; exit 2; }
mkdir -p "$(dirname "$OUT")" 2>/dev/null || true

{
echo "===== preflight @ $(hostname) $(date '+%F %T') ====="
echo "--- 内核/页大小 ---"
uname -r
getconf PAGESIZE
echo "--- 网络接口（名/状态/MTU/地址）---"
ip -br link
ip -br addr
echo "--- fabric 链路连通自检（jumbo）---"
# 邻接 ping 由 docs/10 §10.3 的 8 邻边门执行；此处只列本机 fabric 地址供对端配置参照
echo "--- RoCE GID（期待 RoCE v2 行、index $TP4F_ROCE_GID_INDEX 有值）---"
show_gids 2>/dev/null | grep -v '^$' || echo "show_gids 不可用（需 mlx5_core）"
echo "--- NVIDIA 驱动/GPU ---"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv 2>/dev/null || echo "nvidia-smi 不可用"
echo "--- GPU 锁频现状 ---"
nvidia-smi -q -d CLOCK 2>/dev/null | grep -A3 'Clocks Event Reasons' | head -5 || true
echo "--- 内存 ---"
grep -E 'MemTotal|MemAvailable' /proc/meminfo
echo "===== end ====="
} | tee "$OUT"
