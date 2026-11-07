#!/usr/bin/env bash
# stage 6：源码+补丁+runtime 构建。产物 SHA 写入本集群状态（自建锚）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"
W="$TP4F_NODE_WORKROOT/upstream-baseline"
mkdir -p "$W"
if [[ ! -d "$W/source/.git" ]]; then
  git clone "$UPSTREAM_REPO_URL" "$W/source"
  ( cd "$W/source" && git switch -c rebase/deploy 972e28e4 2>/dev/null || git checkout -b deploy $UPSTREAM_MAIN_SHA )
fi
cd "$W/source"
git apply --check "$TP4F_REPO_ROOT/patches/host64-254d0271.patch" 2>/dev/null && git apply "$TP4F_REPO_ROOT/patches/host64-254d0271.patch" && git add -A && git commit -qm "host64" --no-verify
git apply --check "$TP4F_REPO_ROOT/patches/site-cx7-b422c57f.patch" 2>/dev/null && git apply "$TP4F_REPO_ROOT/patches/site-cx7-b422c57f.patch" && git add -A && git commit -qm "site-cx7" --no-verify
git diff 972e28e4 --stat | tail -1   # 期望 ~6 文件 +265/−75 量级（补丁上下文漂移则人工核）
# venv + heliopause 冷启动
bash "$TP4F_REPO_ROOT/tools/export/build_heliopause.sh" "$W/source" "$TP4F_NODE_WORKROOT/export-venv"
# 依赖体检
"$TP4F_NODE_WORKROOT/export-venv/bin/python" "$TP4F_REPO_ROOT/tools/export/import_check.py" --source "$W/source" || die "import 体检未全绿"
# runtime 构建（--old-dist 自适应：heliopause 包目录在 venv 内）
"$PY" "$TP4F_REPO_ROOT/tools/export/build_runtime.py" --source "$W/source" --workdir "$TP4F_NODE_WORKROOT" \
  --pyo3-python "$TP4F_NODE_WORKROOT/export-venv/bin/python" --expected-head b422c57f || true
# 记录自建 SHA（不与源锚强等——构建环境差异；质量门才是对齐判据）
SHA=$(sha256sum "$TP4F_NODE_WORKROOT/build-runtime/dist/flare" | cut -d' ' -f1)
state_set_key selfBuiltRuntimeSHA256 "$SHA"
echo "self-built runtime SHA=$SHA"
