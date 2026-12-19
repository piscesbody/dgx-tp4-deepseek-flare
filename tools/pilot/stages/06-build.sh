#!/usr/bin/env bash
# stage 6：Hyperflare v2.6.0 三仓源码（flashinfer/recipes 纯 main + runtime #1179/#1203 + 1 行 #[cfg(test)] 补丁）+ Rust flare 构建 + recipes uv sync。
# 产物 SHA 写入本集群状态（自建锚）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

bash "$TP4F_REPO_ROOT/tools/export/build-hyperflare-runtime.sh"

SHA=$(sha256sum "$TP4F_V2_ROOT/bin/flare" | awk '{print $1}')
state_set_key selfBuiltRuntimeSHA256 "$SHA"
echo "self-built Hyperflare v2.6 runtime SHA=$SHA"
