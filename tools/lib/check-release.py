#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check-release.py — 收据链定版校验（只读）。

用途：替代 docs/80 §"新版本进 main 的检查单"里那段内联 python，把
「CURRENT.json ↔ 收据 ↔ config/recipe.env ↔ tag ↔ README」的一致性做成
可重复执行的只读检查。

用法
    python tools/lib/check-release.py                  # 默认：按脚本位置推导仓库根
    python tools/lib/check-release.py --dry-run        # 显式声明只读（默认已只读，等价）
    python tools/lib/check-release.py --repo <path>    # 指定仓库根（可在任意 cwd 跑）
    python tools/lib/check-release.py --require-strict # 发布断言：CURRENT 收据不允许 legacy 结构

只读保证
    不写任何文件；不调用 git add/commit/tag/push。仅用 git cat-file / rev-parse 读对象。

schema 与路径纪律
    schema 必须 ∈ SUPPORTED_SCHEMAS（当前仅 dgx-tp4-release-v2）；不在白名单按
    EX_RECEIPT 失败并回显实际值。CURRENT.receipt / CURRENT.previous 必须是
    releases/ 下的相对路径，越界（绝对路径、../ 逃逸）按 EX_RECEIPT / EX_PREVIOUS
    失败。

旧代收据降级（P1 决议 · 策略已定：历史版本永久 legacy，按版本线分界）
    分界常量 PRE_STRICT_CUTOFF = "v1.2.0"：低于它的版本一律按 legacy 校验
    （runtime SHA 取 artifacts.runtimeSHA256，缺则取 lineage.runtimeSHA256；打
    [WARN] 并点名缺哪几段）；等于/高于它一律 strict，必须含
    artifacts/quality/perf/environment/promotion 五段，缺段按 EX_RECEIPT 失败。
    不维护「已发版本名单」——名单会漏加，回滚/审计旧收据时会误报；版本线
    只能一次性写死在 PRE_STRICT_CUTOFF 里。
    发布时加 --require-strict：legacy 收据直接失败（退出码 6，并点名缺段）。

退出码
     0  全过（可能有 [WARN]）
     1  环境错误（仓库根不对 / git 不可用 / 不在 git 工作树 / 缺 recipe.env /
         版本号无法解析）
     2  releases/CURRENT.json 缺失或 JSON 解析失败
     3  CURRENT.json 字段缺失或类型不对（version/receipt/tag）
     4  收据文件缺失 / JSON 解析失败 / schema 缺失或不在白名单 / 收据路径越界
     5  CURRENT.version 与收据 version 不一致
     6  收据字段缺失（runtimeSHA256，或 strict 五段——错误信息点名缺哪段）
     7  runtimeSHA256 与 config/recipe.env 的 RUNTIME_SHA256 前 8 位不符
     8  tag 缺失 / 非 annotated / 未指向 commit / 与 CURRENT.tag、version 不一致
     9  README.md 未含当前版本号
    10  previous 指针越界或指向的收据不存在
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

# strict 收据结构的分界版本：低于它一律 legacy（历史版本永久 legacy，名单不递增）
PRE_STRICT_CUTOFF = "v1.2.0"
# strict 收据必含段。promotion 记录授权人/证据指针/tag，发布必须有授权记录，故强制。
STRICT_SECTIONS = ("artifacts", "quality", "perf", "environment", "promotion")
# 支持的收据 schema 白名单（新增 schema 时代时在此扩表 + 改 docs/80）
SUPPORTED_SCHEMAS = frozenset({"dgx-tp4-release-v2"})

EX_OK = 0
EX_ENV = 1
EX_CURRENT = 2
EX_CURRENT_FIELDS = 3
EX_RECEIPT = 4
EX_VERSION_MISMATCH = 5
EX_RECEIPT_FIELDS = 6
EX_RUNTIME_SHA = 7
EX_TAG = 8
EX_README = 9
EX_PREVIOUS = 10

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")


def ok(msg):
    print("[ok] %s" % msg)


def warn(msg):
    print("[WARN] %s" % msg)


def fail(code, msg):
    print("[FAIL] %s" % msg, file=sys.stderr)
    print("退出码=%d（对照脚本头部退出码表）" % code, file=sys.stderr)
    sys.exit(code)


def version_tuple(text):
    """把 vX.Y.Z[-pre] 解析成 (X, Y, Z)；解析不了返回 None。预发布后缀不参与比较。"""
    match = _VERSION_RE.match(text.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def releases_path(root, rel, label, code):
    """把收据类相对路径解析并限定在 releases/ 下；越界即失败。"""
    base = (root / "releases").resolve()
    target = (root / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        fail(code, "%s 路径越界：%s 不在 releases/ 下" % (label, rel))
    return target


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root)] + list(args),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def read_json(path, code, label):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 — 统一转成退出码
        fail(code, "%s 解析失败（%s）：%s" % (label, path.as_posix(), exc))


def main():
    ap = argparse.ArgumentParser(description="收据链定版校验（只读，不写盘）")
    ap.add_argument("--repo", default=None, help="仓库根（默认按脚本位置推导）")
    ap.add_argument("--dry-run", action="store_true",
                    help="显式声明只读；本脚本默认即只读，此开关等价无副作用")
    ap.add_argument("--require-strict", action="store_true",
                    help="发布断言：当前收据必须是新结构（不允许 legacy）")
    args = ap.parse_args()

    root = Path(args.repo).resolve() if args.repo else Path(__file__).resolve().parents[2]
    if not (root / "releases").is_dir():
        fail(EX_ENV, "仓库根不对（找不到 releases/）：%s" % root)
    if git(root, "rev-parse", "--is-inside-work-tree").returncode != 0:
        fail(EX_ENV, "git 不可用或不在 git 工作树：%s" % root)

    # 1) CURRENT.json
    cur_path = root / "releases" / "CURRENT.json"
    if not cur_path.is_file():
        fail(EX_CURRENT, "缺失：releases/CURRENT.json")
    cur = read_json(cur_path, EX_CURRENT, "CURRENT.json")

    for key in ("version", "receipt", "tag"):
        val = cur.get(key)
        if not isinstance(val, str) or not val.strip():
            fail(EX_CURRENT_FIELDS, "CURRENT.json 缺字段或类型不对：%s" % key)
    version, receipt_rel, tag = cur["version"], cur["receipt"], cur["tag"]
    ok("CURRENT.json：version=%s tag=%s" % (version, tag))

    # 2) 收据路径限定在 releases/ 下，且存在、可解析
    receipt_path = releases_path(root, receipt_rel, "CURRENT.receipt", EX_RECEIPT)
    if not receipt_path.is_file():
        fail(EX_RECEIPT, "CURRENT.json 指向的收据不存在：%s" % receipt_rel)
    rec = read_json(receipt_path, EX_RECEIPT, "收据")
    schema = rec.get("schema")
    if not isinstance(schema, str) or not schema.strip():
        fail(EX_RECEIPT, "收据缺 schema：%s" % receipt_rel)
    if schema not in SUPPORTED_SCHEMAS:
        fail(EX_RECEIPT,
             "收据 schema 不在白名单：%r（支持：%s）"
             % (schema, "、".join(sorted(SUPPORTED_SCHEMAS))))
    ok("收据存在且可解析：%s（schema=%s）" % (receipt_rel, schema))

    # 3) 版本一致
    if rec.get("version") != version:
        fail(EX_VERSION_MISMATCH,
             "版本不一致：CURRENT=%s 收据=%s" % (version, rec.get("version")))
    ok("版本一致：CURRENT ↔ 收据 = %s" % version)

    # 4) 版本线分档：< PRE_STRICT_CUTOFF → legacy；>= → strict
    cur_tuple = version_tuple(version)
    cutoff_tuple = version_tuple(PRE_STRICT_CUTOFF)
    if cur_tuple is None:
        fail(EX_ENV, "CURRENT.version 无法解析：%s（期望 vX.Y.Z）" % version)
    legacy = cur_tuple < cutoff_tuple

    if legacy:
        missing = [s for s in STRICT_SECTIONS if s not in rec]
        if args.require_strict:
            fail(EX_RECEIPT_FIELDS,
                 "--require-strict 失败：%s 是历史收据结构（低于分界 %s），"
                 "缺 %s；发布断言不接受 legacy"
                 % (version, PRE_STRICT_CUTOFF, "、".join(missing)))
        warn("历史收据结构（%s < 分界 %s）：缺 %s；按 legacy 档位降级校验"
             % (version, PRE_STRICT_CUTOFF, "、".join(missing)))
        sha = ((rec.get("artifacts") or {}).get("runtimeSHA256")
               or (rec.get("lineage") or {}).get("runtimeSHA256"))
    else:
        missing = [s for s in STRICT_SECTIONS if s not in rec]
        if missing:
            fail(EX_RECEIPT_FIELDS,
                 "新结构收据缺段：%s（%s 起必填：%s）"
                 % ("、".join(missing), PRE_STRICT_CUTOFF, "/".join(STRICT_SECTIONS)))
        sha = (rec.get("artifacts") or {}).get("runtimeSHA256")
    if not isinstance(sha, str) or not sha.strip():
        fail(EX_RECEIPT_FIELDS, "收据缺 runtimeSHA256（artifacts 或 lineage 均无）")
    ok("收据 runtimeSHA256 可取：%s…" % sha[:8])

    # 5) runtime 身份与 recipe.env 对账
    recipe = root / "config" / "recipe.env"
    if not recipe.is_file():
        fail(EX_ENV, "缺失：config/recipe.env")
    expected = None
    for line in recipe.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("RUNTIME_SHA256="):
            expected = line.split("=", 1)[1].strip().strip('"').strip("'")[:8]
            break
    if not expected:
        fail(EX_ENV, "config/recipe.env 未找到 RUNTIME_SHA256=")
    if not sha.startswith(expected):
        fail(EX_RUNTIME_SHA,
             "runtime 身份不符：收据=%s… 期望（recipe.env）=%s…" % (sha[:12], expected))
    ok("runtime 身份与 config/recipe.env 一致：%s…" % expected)

    # 6) tag：存在、annotated、指向 commit、与 version 一致
    obj_type = git(root, "cat-file", "-t", "refs/tags/%s" % tag)
    if obj_type.returncode != 0 or obj_type.stdout.strip() != "tag":
        fail(EX_TAG, "tag 缺失或不是 annotated：%s（docs/80：tag 一律 annotated）" % tag)
    peeled = git(root, "rev-parse", "--verify", "refs/tags/%s^{}" % tag)
    if peeled.returncode != 0 or not peeled.stdout.strip():
        fail(EX_TAG, "tag 未指向有效 commit：%s" % tag)
    if tag != version:
        fail(EX_TAG, "CURRENT.tag 与 version 不一致：tag=%s version=%s" % (tag, version))
    ok("tag 为 annotated 且与版本一致：%s → %s" % (tag, peeled.stdout.strip()[:12]))

    # 7) README 版本号
    readme = root / "README.md"
    if not readme.is_file():
        fail(EX_README, "缺失：README.md")
    if version not in readme.read_text(encoding="utf-8"):
        fail(EX_README, "README.md 未含当前版本号 %s" % version)
    ok("README.md 含版本号：%s" % version)

    # 8) previous 指针：同在 releases/ 下且存在
    prev = cur.get("previous")
    if isinstance(prev, str) and prev.strip():
        prev_path = releases_path(root, prev, "CURRENT.previous", EX_PREVIOUS)
        if not prev_path.is_file():
            fail(EX_PREVIOUS, "previous 指向的收据不存在：%s" % prev)
        ok("previous 指针存在：%s" % prev)

    print("----")
    mode = "legacy 降级档位" if legacy else "strict 档位"
    print("[ok] 收据链校验全过（%s；%s）" % (version, mode))
    return EX_OK


if __name__ == "__main__":
    sys.exit(main())
