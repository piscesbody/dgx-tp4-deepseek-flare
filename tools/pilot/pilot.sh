#!/usr/bin/env bash
# pilot.sh — 部署编排器唯一入口。AI agent 只允许通过本脚本驱动部署（AI-RUNBOOK 契约）。
#
# 用法：
#   pilot.sh status                    # 状态机全景（阶段表+当前位）
#   pilot.sh next                      # 下一个动作（含需人工确认的提示）
#   pilot.sh run <stage|next>          # 执行某阶段（next=当前阶段）
#   pilot.sh verify <stage>            # 只跑判据（幂等，不执行动作）
#   pilot.sh report                    # 生成部署报告（给用户看的摘要）
# 退出码：0=成功；2=用法/前置；3=CONFIRM-REQUIRED（问人）；4=阶段失败；5=状态文件损坏
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/lib/pilot-lib.sh"
state_init

USAGE="用法: pilot.sh status|next|report | run <stage#|next> | verify <stage#>"

cmd_status() {
  STATE_F="$STATE_FILE" "$PY" <<'PY'
import json, os, sys
st = json.load(open(os.environ['STATE_F'], encoding='utf-8'))
icons = {"passed": "✅", "failed": "❌", "running": "▶", "blocked": "⛔", "pending": "·"}
print(f"pilot 状态：当前阶段 {st['stage']}（{st['status']}）  更新于 {st['updatedAt']}")
print(f"{'#':>2} {'阶段':<14} {'危险':<8} {'状态':<8} attempts")
for n in sorted(st['stages'], key=int):
    s = st['stages'][n]
    mark = "→" if int(n) == st['stage'] else " "
    print(f"{mark}{n:>1} {s['name']:<14} {s['danger']:<8} {icons.get(s['status'],'?')} {s['status']:<7} {s['attempts']}")
if st.get('selfBuiltRuntimeSHA256'): print(f"自建 runtime SHA：{st['selfBuiltRuntimeSHA256'][:16]}…")
if st.get('selfBuiltPackageSHA256'): print(f"自建包 primary SHA：{st['selfBuiltPackageSHA256'][:16]}…")
PY
}

cmd_next() {
  STATE_F="$STATE_FILE" "$PY" <<'PY'
import json, os, sys
st = json.load(open(os.environ['STATE_F'], encoding='utf-8'))
s = st['stages'].get(str(st['stage']))
if not s: print("ALL-DONE：全部阶段已通过（ soak/固件 为可选项）"); sys.exit(0)
print(f"NEXT=run {st['stage']}（{s['name']}，危险档 {s['danger']}）")
if '高' in s['danger']: print(f"注意：本阶段含高危动作——执行时若 exit 3 必须先取得人工确认（CONFIRM_HUMAN 令牌）")
PY
}

run_stage() {
  local N="$1"
  local NAME DANGER
  NAME=$(state_get "['stages']['$N']['name']") || die "阶段 $N 不存在"
  DANGER=$(state_get "['stages']['$N']['danger']")
  log "===== RUN stage $N ($NAME, 危险档 $DANGER) ====="
  state_set_stage "$N" "running"
  local SCRIPT="$HERE/stages/$(printf '%02d' "$N")-${NAME}.sh"
  if [[ ! -f "$SCRIPT" ]]; then
    state_set_stage "$N" "blocked" "缺阶段脚本 $SCRIPT（按 docs/ 对应章人肉执行后 pilot.sh verify）"
    die "阶段脚本缺失：$SCRIPT"
  fi
  if bash "$SCRIPT"; then
    state_set_stage "$N" "passed"
    log "===== stage $N PASSED ====="
  else
    local RC=$?
    if [[ $RC -eq 3 ]]; then state_set_stage "$N" "blocked" "等待人工确认";
    else state_set_stage "$N" "failed"; fi
    exit $RC
  fi
}

cmd_report() {
  echo "======== dgx-tp4-deepseek-flare 部署报告 ========"
  cmd_status
  echo ""
  echo "—— 遇阻排障：docs/70（症状→判别→处置）；确认门：CONFIRM_HUMAN=<nodeN> ——"
}

case "${1:-}" in
  status) cmd_status;;
  next) cmd_next;;
  report) cmd_report;;
  run)
    [[ -n "${2:-}" ]] || { echo "$USAGE" >&2; exit 2; }
    T="${2}"; [[ "$T" == "next" ]] && T="$(state_get "['stage']")"
    run_stage "$T";;
  verify)
    [[ -n "${2:-}" ]] || { echo "$USAGE" >&2; exit 2; }
    SCRIPT_GLOB="$HERE/stages/$(printf '%02d' "$2")-*.sh"
    if bash $SCRIPT_GLOB --verify-only; then echo "verify: PASS"; else log "verify: FAIL（不改变状态；修后重跑）"; exit 4; fi;;
  *) echo "$USAGE" >&2; exit 2;;
esac
