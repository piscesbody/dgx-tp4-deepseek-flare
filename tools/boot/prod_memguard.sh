#!/usr/bin/env bash
# prod_memguard.sh — DGX Spark (GB10 UMA) 节点级内存守护脚本。
# GB10 统一内存架构下 OOM 会导致整机死机；本守护进程每 2 秒巡检 /proc/meminfo MemAvailable：
#   - 连续 3 次低于 soft_kib（默认 4 GiB）：触发 systemctl --user stop（允许 90s 前缀缓存优雅刷盘）
#   - 连续 3 次低于 hard_kib（默认 2.5 GiB）：触发 SIGKILL 强制止损，防止整机失联
set -euo pipefail

unit="${1:?unit name required}"
soft_kib="${2:-4194304}"
hard_kib="${3:-2621440}"
warn_kib=6291456

case "$unit" in
  hyperflare-tp4) ;;
  *) echo "unsupported unit: $unit" >&2; exit 64 ;;
esac

low=0
hard=0
iter=0

while :; do
  if systemctl --user is-active --quiet "${unit}.service"; then
    mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    if (( iter % 150 == 0 || mem < warn_kib )); then
      printf '%s %s MemAvailable=%sKiB (soft=%s hard=%s)\n' \
        "$(date -Is)" "$unit" "$mem" "$soft_kib" "$hard_kib"
    fi
    iter=$((iter + 1))

    if (( mem < hard_kib )); then (( hard += 1 )); else hard=0; fi
    if (( mem < soft_kib )); then (( low += 1 )); else low=0; fi

    if (( hard >= 3 )); then
      printf '%s hard-stop %s mem=%sKiB\n' "$(date -Is)" "$unit" "$mem"
      systemctl --user kill --kill-whom=all --signal=KILL "${unit}.service"
      exit 4
    fi
    if (( low >= 3 )); then
      printf '%s soft-stop %s mem=%sKiB\n' "$(date -Is)" "$unit" "$mem"
      systemctl --user stop "${unit}.service"
      exit 3
    fi
  else
    low=0
    hard=0
    iter=0
  fi
  sleep 2
done
