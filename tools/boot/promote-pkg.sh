#!/usr/bin/env bash
# promote-pkg.sh — 导出包硬链提升（cache → package-current）。
# 源集群纪律（EXPORT-COST-OPTIMIZATION §十）：cp -alT 硬链提升、禁 mv（毁缓存复用）、
# 整组删才释放空间。本仓统一产物位：$TP4F_NODE_WORKROOT/package-current/（boot 模板同源）。
# 用法（node1）：promote-pkg.sh <包目录（gb10-tp4-<ts>）>
# 退出码：0=提升完成；2=参数/前置错误。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"

SRC_PKG="${1:?用法: promote-pkg.sh <导出包目录路径>}"
DEST="$TP4F_NODE_WORKROOT/package-current"

[[ -d "$SRC_PKG" ]] || { echo "REFUSED: 包目录不存在：$SRC_PKG" >&2; exit 2; }
[[ -f "$SRC_PKG/model.safetensors" ]] || { echo "REFUSED: 包目录缺 model.safetensors（导出不完整？）" >&2; exit 2; }

# 旧 current 改名留档（不删——硬链整组才释放；退役按 docs/80 定版流程）
if [[ -e "$DEST" ]]; then
  OLD="$TP4F_NODE_WORKROOT/package-prev-$(date +%Y%m%dT%H%M%S)"
  mv "$DEST" "$OLD"
  echo "[ok] 旧 current 留档为 $(basename "$OLD")"
fi

mkdir -p "$(dirname "$DEST")"
# 硬链提升：零拷贝占用（同文件系统前提；跨 FS 自动降级为拷贝并由 cp 报错提示）
cp -alT "$SRC_PKG" "$DEST"

echo "[ok] 已提升 → $DEST"
echo "primary SHA256: $(sha256sum "$DEST/model.safetensors" | cut -d' ' -f1)"
echo "next: preseed-cache.sh && boot-cluster.sh.template 渲染执行"
