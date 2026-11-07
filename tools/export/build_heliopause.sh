#!/usr/bin/env bash
# build_heliopause.sh — flare_heliopause 扩展冷启动自建（首复刻集群必备）。
# 死循环自救（docs/40 §40.1.1 ↔ docs/30 §30.3）：全新集群没有源集群的 uv 归档、
# 没有 dist-current 旧件——首次构建的 flare_heliopause 必须从 heliopause crate 本体编。
# 上游正典（AGENTS.md「Build and run model checkpoints」）：
#   uv sync --locked --extra prepare --extra test
#   uv pip install --python .venv/bin/python --no-deps ./heliopause
# 产物：venv 内 flare_heliopause 包（maturin 目录形态；裸 .so 会 ImportError——上游
# package_storage.py:56 只认目录布局）。
# 用法（node1，source 树根）：build_heliopause.sh <source树> <venv路径>
# 退出码：0=构建安装完成；2=前置错误；其他=cargo/maturin 失败码。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"

SRC="${1:?用法: build_heliopause.sh <source树> <venv路径>}"
VENV="${2:?缺 venv 路径（如 $TP4F_NODE_WORKROOT/export-venv）}"

[[ -d "$SRC/heliopause" ]] || { echo "REFUSED: $SRC/heliopause 不存在（source 树对吗？）" >&2; exit 2; }
[[ -x "$VENV/bin/python" ]] || { echo "REFUSED: $VENV/bin/python 不存在（先建 venv：uv venv --python 3.12）" >&2; exit 2; }
command -v cargo >/dev/null || { echo "REFUSED: 无 cargo（rustup 安装；构建机=node1）" >&2; exit 2; }

cd "$SRC"
# 依赖同步（上游 lock 为准；--locked 保证可复现）
uv sync --locked --extra prepare --extra test
# maturin 构建并安装进 venv（目录形态）
uv pip install --python "$VENV/bin/python" --no-deps ./heliopause

# 验证：目录形态 + 可导入
"$VENV/bin/python" - <<'PY'
import flare_heliopause, pathlib
p = pathlib.Path(flare_heliopause.__file__).parent
assert p.is_dir() and (p / "__init__.py").exists(), f"非目录形态：{p}"
print(f"heliopause-ok: {p}")
PY
echo "[done] flare_heliopause 冷启动构建完成（四机同步：rsync venv 或各机重跑本脚本）"
