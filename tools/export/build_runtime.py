#!/usr/bin/env python3
"""Build the 972e28e4 rebased runtime (tier B: no re-export).

源：ops/changes/20261106-upstream-rebase-2/build_runtime.py（2026-11-07 脱敏改造）
改造面：路径 → 环境变量/site.env（TP4F_NODE_WORKROOT 布局，见 docs/40）；构建步骤、
断言、SHA 落档逻辑逐字未动。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--source", required=True, help="上游源码树（git 工作区，HEAD 须匹配 --expected-head）")
ap.add_argument("--workdir", default=os.environ.get("TP4F_NODE_WORKROOT", ""), help="构建产物根（默认 site.env NODE_WORKROOT）")
ap.add_argument("--pyo3-python", default="", help="PYO3_PYTHON（venv python；缺省 <workdir>/export-venv/bin/python）")
ap.add_argument("--old-dist", default="", help="旧 dist（取 flare_heliopause/__init__.py；缺省 <workdir>/dist-current）")
ap.add_argument("--expected-head", default="b422c57f", help="期望源码 HEAD 前缀（冻结值见 config/recipe.env）")
a = ap.parse_args()
if not a.workdir:
    raise SystemExit("需 --workdir 或设置 TP4F_NODE_WORKROOT（site.env）")

R = Path(a.workdir) / "build-runtime"
S = Path(a.source)
TARGET = R / "target"
DIST = R / "dist"
OLD_DIST = Path(a.old_dist) if a.old_dist else Path(a.workdir) / "dist-current"
PYO3 = a.pyo3_python or str(Path(a.workdir) / "export-venv/bin/python")
EXPECTED_HEAD = a.expected_head

R.mkdir(exist_ok=True)
mem_kib = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith("MemAvailable:"))
assert mem_kib >= 30 * 1024 * 1024, f"MemAvailable {mem_kib} KiB < 30 GiB"
head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=S, text=True).strip()
assert head.startswith(EXPECTED_HEAD), f"unexpected HEAD {head}"
assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=S, text=True).strip()

cargo = str(Path.home() / ".cargo/bin/cargo")
env = {**os.environ, "CARGO_BUILD_JOBS": "2", "PYO3_PYTHON": PYO3}
commands = [
    ("flare-build", [cargo, "build", "--offline", "--locked", "--release", "--jobs", "2",
                     "--manifest-path", str(S / "flare/Cargo.toml"), "--target-dir", str(TARGET)]),
    ("host-tests", [cargo, "test", "--offline", "--locked", "--release", "--jobs", "2",
                    "--manifest-path", str(S / "helios/Cargo.toml"), "--features", "runtime-package",
                    "--target-dir", str(TARGET), "--lib", "runtime_package::host::tests"]),
    ("phase-ignore-eos", [cargo, "test", "--offline", "--locked", "--release", "--jobs", "2",
                          "--manifest-path", str(S / "helios/Cargo.toml"), "--features", "server",
                          "--target-dir", str(TARGET), "--lib",
                          "ignored_eos_at_the_output_limit_finishes_for_length"]),
    ("heliopause-build", [cargo, "build", "--offline", "--locked", "--release", "--jobs", "2",
                          "--manifest-path", str(S / "heliopause/Cargo.toml"), "--target-dir", str(TARGET)]),
]
results = {}
for label, cmd in commands:
    start = time.time()
    log = R / (label + ".log")
    with log.open("x", encoding="utf-8") as handle:
        proc = subprocess.run(cmd, cwd=S, env=env, stdout=handle, stderr=subprocess.STDOUT, timeout=2400)
    results[label] = {"rc": proc.returncode, "seconds": round(time.time() - start, 2),
                      "log": str(log), "tail": log.read_text(encoding="utf-8", errors="replace")[-2000:]}
    if proc.returncode:
        (R / "build-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise SystemExit(f"{label} rc={proc.returncode}; build stopped")

assert not DIST.exists(), f"{DIST} already exists"
DIST.mkdir(parents=True)
for source, name in [(TARGET / "release/flare", "flare"),
                     (TARGET / "release/libflare_heliopause.so", "flare_heliopause.so")]:
    assert source.is_file(), source
    shutil.copy2(source, DIST / name)
pkg = DIST / "flare_heliopause"
pkg.mkdir()
shutil.copy2(OLD_DIST / "flare_heliopause/__init__.py", pkg / "__init__.py")
shutil.copy2(DIST / "flare_heliopause.so", pkg / "flare_heliopause.so")
results["binaries"] = {
    p.name: {"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    for p in [DIST / "flare", DIST / "flare_heliopause.so"]
}
(R / "build-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({k: v for k, v in results.items() if k != "tail"}, ensure_ascii=False, indent=2))
