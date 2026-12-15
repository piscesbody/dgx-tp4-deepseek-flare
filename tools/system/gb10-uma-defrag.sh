#!/usr/bin/env bash
# gb10-uma-defrag.sh — GB10 64 KiB UMA pre-start page-cache flush, high-order compaction, and optional sysctl watermark tuning.
# Run ONLY while serving is stopped (idle nodes).
#
# Usage:
#   bash tools/system/gb10-uma-defrag.sh                # flush Page Cache + compact_memory on current node
#   bash tools/system/gb10-uma-defrag.sh --install-sysctl  # also persist vm.min_free_kbytes=262144 in /etc/sysctl.d/99-gb10-uma.conf

set -euo pipefail

if [[ "${1:-}" == "--install-sysctl" ]]; then
    cat <<'EOF' | sudo tee /etc/sysctl.d/99-gb10-uma.conf >/dev/null
# GB10 128 GiB 64K-page UMA smooth background reclaim watermark (256 MiB = 0.2% RAM)
# Reduces kswapd_low_wmark_hit_quickly & direct allocstall under heavy I/O or core exports.
vm.min_free_kbytes = 262144
EOF
    sudo chmod 644 /etc/sysctl.d/99-gb10-uma.conf
    sudo sysctl -q -p /etc/sysctl.d/99-gb10-uma.conf
    echo "[ok] Installed /etc/sysctl.d/99-gb10-uma.conf (vm.min_free_kbytes=$(sysctl -n vm.min_free_kbytes))"
fi

sync
echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null
echo 1 | sudo tee /proc/sys/vm/compact_memory >/dev/null

awk '/^(MemFree|MemAvailable|Cached|Slab|SUnreclaim):/ {printf "%s=%.2fGiB ", $1, $2/1048576}' /proc/meminfo
echo ""
