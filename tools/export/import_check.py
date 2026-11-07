#!/usr/bin/env python3
"""import_check.py — 导出环境全量 import 体检（防"缺模块烧 40 分钟 GPU 调优"）。

源集群教训（EXPORT-ENV-RECIPE §7）：venv 装完核心依赖后必须立刻做全量 import 体检——
AST 扫描 ignition/ 与 heliopause/ 树的全部第三方 import，逐个 find_spec 核对，
而不是等导出跑到签名发布步才撞 ModuleNotFoundError（一次烧掉整轮 GPU 调优）。

用法（在 node1，venv 激活后）：
    python3 tools/export/import_check.py --source <source树> [--venv-python <python>]
退出码：0=全部可导入；1=有缺失；2=参数/路径错误。
"""
from __future__ import annotations

import argparse
import ast
import builtins
import importlib.util
import sys
from pathlib import Path

STDLIB = set(sys.stdlib_module_names) | set(dir(builtins))
# 常见本地包名（树内互引用，非第三方）
LOCAL_HINTS = {"ignition", "flare_heliopause", "tools", "evals", "site"}


def third_party_imports(root: Path):
    hits = set()
    for py in root.rglob("*.py"):
        if any(part in {".git", ".venv", "target", "node_modules"} for part in py.parts):
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for n in names:
                top = n.split(".")[0]
                if top in STDLIB or top in LOCAL_HINTS:
                    continue
                hits.add(top)
    return sorted(hits)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="上游源码树（含 ignition/ 与 heliopause/）")
    ap.add_argument("--venv-python", default=sys.executable, help="用哪个 python 核对（缺省当前解释器）")
    a = ap.parse_args()

    src = Path(a.source)
    if not src.is_dir():
        print(f"INPUT_INVALID: source 不存在：{src}", file=sys.stderr)
        return 2

    mods = []
    for sub in ("ignition", "heliopause"):
        d = src / sub
        if d.is_dir():
            mods += third_party_imports(d)
    mods = sorted(set(mods))
    if not mods:
        print("INPUT_INVALID: 未扫描到任何第三方 import（source 路径对吗？）", file=sys.stderr)
        return 2

    print(f"扫描到 {len(mods)} 个第三方顶层包，逐个 find_spec 核对（python={a.venv_python}）")
    missing = []
    for m in mods:
        r = subprocess_run_find_spec(a.venv_python, m)
        if r:
            print(f"  ok    {m}")
        else:
            missing.append(m)
            print(f"  MISS  {m}")

    if missing:
        print(f"\nFAIL: {len(missing)} 个缺失：{' '.join(missing)}", file=sys.stderr)
        print("修复：uv pip install <缺包>（对齐上游 pyproject/uv.lock），重跑本体检直到全绿。", file=sys.stderr)
        return 1
    print("\nPASS: 全部可导入")
    return 0


def subprocess_run_find_spec(python: str, mod: str) -> bool:
    import subprocess
    r = subprocess.run(
        [python, "-c", f"import importlib.util; print(importlib.util.find_spec('{mod}') is not None)"],
        capture_output=True, text=True, timeout=30)
    return r.returncode == 0 and r.stdout.strip().endswith("True")


if __name__ == "__main__":
    sys.exit(main())
