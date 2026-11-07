#!/usr/bin/env bash
# stage 0：site.env 配置。判据：site.sh 加载 rc=0（fail-closed 全过）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
if [[ "${1:-}" == "--verify-only" ]]; then
  bash -c "source '$TP4F_REPO_ROOT/tools/lib/site.sh' && echo site-ok" && exit 0
  echo "verify-fail: site.env 未配好（cp site/site.env.example site/site.env 逐键填写）" >&2; exit 4
fi
bash -c "source '$TP4F_REPO_ROOT/tools/lib/site.sh' && echo 'site.env OK：TP4F_API_URL='$TP4F_API_URL"
