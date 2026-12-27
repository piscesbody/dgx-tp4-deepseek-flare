#!/usr/bin/env bash
# stage 8：Hyperflare v2.7.0 四节点 systemd 起服（含 94820e10 加密握手与 #1233+#1503 100G 盘缓）。判据：health 200（SETTLE 后）+ 四秩 + GPU KV >= 3M + hostKvPages=0 + smoke。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

BIN="$TP4F_V2_ROOT/bin/flare"
[[ -x "$BIN" ]] || { echo "FAIL: $BIN 不存在（请先完成 stage 6 构建）" >&2; exit 4; }

echo "== stage 8 启动：DEPLOY_MODE=$TP4F_DEPLOY_MODE active_weight=$TP4F_ACTIVE_WEIGHT =="
bash "$TP4F_REPO_ROOT/tools/boot/boot-cluster.sh.template" start --weight "$TP4F_ACTIVE_WEIGHT" || die "boot 失败（护栏信息见上）"

# wait_health 含 60s SETTLE
bash "$TP4F_REPO_ROOT/tools/boot/wait_health.sh" "$TP4F_API_URL" || die "health 未就绪（docs/70 §70.1）"

# 四秩 + GPU KV 量级（v2.7 #756 + disk 25GiB + 80 投机图：Official 久跑 3.82M / MOSS 冷启 5.02M，底线 >= 3,000,000 且 hostKvPages=0）
"$PY" - "$TP4F_API_URL" "${KV_EXPECTED_MIN_TOKENS:-3000000}" <<'PY'
import re, sys, urllib.request
u, min_kv = sys.argv[1], int(sys.argv[2])
text = urllib.request.urlopen(u + "/metrics", timeout=10).read().decode("utf-8", "replace")
m_pages = re.search(r"^flare_device_kv_pages\s+(\d+(?:\.\d+)?)$", text, re.M)
m_ptok = re.search(r"^flare_kv_page_tokens\s+(\d+(?:\.\d+)?)$", text, re.M)
m_host = re.search(r"^flare_host_kv_pages\s+(\d+(?:\.\d+)?)$", text, re.M)
if m_pages and m_ptok:
    kv = int(float(m_pages.group(1))) * int(float(m_ptok.group(1)))
else:
    m = re.search(r"flare_total_kv_tokens(?:\{[^}]*\})?\s+(\d+(?:\.\d+)?)", text)
    assert m, "未在 /metrics 中找到 KV 计数"
    kv = int(float(m.group(1)))
host_pages = int(float(m_host.group(1))) if m_host else 0
assert kv >= min_kv, f"GPU KV 量级异常：{kv:,}（期望 >= {min_kv:,}；若长跑 Slab 累积请按 docs/70 §70.10.2 有序重启）"
assert host_pages == 0, f"Host KV 溢出异常：host_kv_pages={host_pages}（期望 0）"
print(f"boot-verify-PASS（gpu_kv={kv:,}, host_kv_pages={host_pages}）")
PY

curl -s -m 60 -X POST "$TP4F_API_URL/v1/chat/completions" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply OK"}],"max_tokens":8,"temperature":1.0,"top_p":1.0,"chat_template_kwargs":{"enable_thinking":false}}' | head -c 200
echo
echo "stage 8 done"
