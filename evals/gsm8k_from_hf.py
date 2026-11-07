#!/usr/bin/env python3
"""gsm8k_from_hf.py — 从 openai/gsm8k 官方 test 集生成本仓 gsm8k_runner.py 消费格式。

消除网盘依赖：有外网的复刻者可自助生成 gsm8k_test.jsonl（微软许可下使用方自守条款，
产物不入 git——site.env GSM8K_DATA 指向即可）。

用法：
    pip install datasets  # 或手动下载 test.jsonl
    python3 gsm8k_from_hf.py --out <路径>/gsm8k_test.jsonl [--hf-token <token>]
退出码：0=生成完成；2=参数/数据错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--hf-token", default=None)
    ap.add_argument("--from-local", default=None, help="已下载的 test.jsonl 路径（免 datasets 依赖）")
    a = ap.parse_args()

    rows = []
    if a.from_local:
        for line in Path(a.from_local).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    else:
        try:
            from datasets import load_dataset
        except ImportError:
            print("DEP-MISSING: pip install datasets（或用 --from-local 指向手动下载的 test.jsonl）", file=sys.stderr)
            return 2
        ds = load_dataset("openai/gsm8k", "main", split="test", token=a.hf_token)
        rows = list(ds)

    if not rows:
        print("DATA-EMPTY: 未取得任何行", file=sys.stderr)
        return 2

    # gsm8k_runner.py 消费字段（见其头注释）：qid/question/answer（answer=最终数值行）
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for i, r in enumerate(rows):
            ans = r["answer"]
            final = ans.split("####")[-1].strip().replace(",", "") if "####" in ans else ""
            fh.write(json.dumps({
                "qid": r.get("qid", f"gsm8k-test-{i}"),
                "question": r["question"],
                "answer": final,
            }, ensure_ascii=False) + "\n")
    print(f"OK: {len(rows)} 行 → {out}")
    print("下一步：site/site.env 的 GSM8K_DATA 指向该文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
