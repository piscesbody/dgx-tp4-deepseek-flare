#!/usr/bin/env bash
# selfcheck.sh — 提交前强制自检。selfcheck 不依赖 site.env（不加载站点配置）。
# 检查项：
#   1. bash 语法（tools/**.sh、site/**.sh）
#   2. Python 语法（py_compile tools/**.py）
#   3. 脱敏黑名单扫描（config/banned-strings.txt，对全部入库文件；黑名单文件自身与 .git 目录除外）
#   4. 行尾检查（入库 .sh/.py 不得含 CRLF）
#   5. README 版本卡 ↔ releases/CURRENT.json 一致性（存在收据时）
# 退出码：0=全过；1=有失败项。

set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
FAIL=0
red() { echo -e "\033[31m[FAIL]\033[0m $*" >&2; FAIL=1; }
ok()   { echo "[ok] $*"; }

# ---- 1. bash 语法 ----
sh_found=0
while IFS= read -r f; do
  [[ -f "$f" ]] || continue
  sh_found=1
  bash -n "$f" 2>/dev/null || red "bash 语法错误：$f"
done < <(git ls-files '*.sh' ; ls site/*.sh 2>/dev/null)
[[ $sh_found -eq 1 ]] && ok "bash 语法检查完成"

# ---- 2. python 语法 ----
py_found=0
while IFS= read -r f; do
  [[ -f "$f" ]] || continue
  py_found=1
  python -m py_compile "$f" 2>/dev/null || { command -v python3 >/dev/null && python3 -m py_compile "$f" 2>/dev/null; } || red "python 语法错误：$f"
done < <(git ls-files '*.py')
[[ $py_found -eq 1 ]] && ok "python 语法检查完成"

# ---- 3. 黑名单扫描（banned-strings.txt + banned-strings.local.txt 合并）----
for BANNED in "$ROOT/config/banned-strings.txt" "$ROOT/config/banned-strings.local.txt"; do
  [[ -f "$BANNED" ]] || continue
  while IFS= read -r pat; do
    pat="${pat%%#*}"; pat="${pat//[$' \t\r']/}"
    [[ -z "$pat" ]] && continue
    # 通配模式（含 * 或 [ ）转 grep -E；普通串字面匹配
    if [[ "$pat" == *"*"* || "$pat" == *"["* ]]; then
      SCAN=(-IlE "$pat")
    else
      SCAN=(-IlF "$pat")
    fi
    while IFS= read -r hit; do
      [[ -z "$hit" ]] && continue
      case "$hit" in
        config/banned-strings*) continue;;
      esac
      red "脱敏黑名单命中：'$pat' @ $hit"
    done < <(git ls-files -z | xargs -0 -r grep "${SCAN[@]}" -- 2>/dev/null || true)
  done < "$BANNED"
done
ok "黑名单扫描完成（banned-strings + local 合并）"

# ---- 4. CRLF 检查（入库 .sh/.py）----
while IFS= read -r f; do
  [[ -f "$f" ]] || continue
  if grep -q $'\r' "$f" 2>/dev/null; then red "CRLF 行尾：$f"; fi
done < <(git ls-files '*.sh' '*.py')
ok "CRLF 检查完成"

# ---- 5. README ↔ CURRENT.json 一致性（有收据时）----
CUR="$ROOT/releases/CURRENT.json"
if [[ -f "$CUR" ]]; then
  ver=$(python -c "import json;print(json.load(open('$CUR',encoding='utf-8'))['version'])" 2>/dev/null \
        || python3 -c "import json;print(json.load(open('$CUR',encoding='utf-8'))['version'])" 2>/dev/null)
  if [[ -n "${ver:-}" && -f "$ROOT/README.md" ]]; then
    grep -qF "$ver" "$ROOT/README.md" || red "README.md 未含当前版本号 $ver"
    ok "README ↔ CURRENT.json 版本一致（$ver）"
  fi
  # 指向的收据必须存在
  rc=$(python -c "import json;print(json.load(open('$CUR',encoding='utf-8'))['receipt'])" 2>/dev/null \
       || python3 -c "import json;print(json.load(open('$CUR',encoding='utf-8'))['receipt'])" 2>/dev/null)
  [[ -n "${rc:-}" ]] && { [[ -f "$ROOT/$rc" ]] || red "CURRENT.json 指向的收据不存在：$rc"; }
else
  echo "[skip] releases/CURRENT.json 尚不存在"
fi

echo "----"
if [[ $FAIL -eq 0 ]]; then echo "selfcheck：全部通过"; exit 0; else echo "selfcheck：存在失败项" >&2; exit 1; fi
