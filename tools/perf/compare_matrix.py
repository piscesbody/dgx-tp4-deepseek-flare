#!/usr/bin/env python3
"""Compare two matrix_client matrix.json runs (base vs candidate).

Computes the geometric mean over code/prose for C1/C2/C4, separately for
non-thinking and thinking, and prints deltas as percentages.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def geo(summary: dict, conc: int, kinds=("code", "prose")) -> float | None:
    vals = []
    for kind in kinds:
        key = f"{kind}/c{conc}"
        if key in summary:
            vals.append(float(summary[key]["median"]))
    if not vals:
        return None
    return math.exp(sum(math.log(v) for v in vals) / len(vals))


def collect(path: str) -> dict:
    data = load(path)
    summary = data.get("summary", {})
    return {
        "path": path,
        "meta": data.get("meta", {}),
        "c1": geo(summary, 1),
        "c2": geo(summary, 2),
        "c4": geo(summary, 4),
        "raw_summary": summary,
    }


def delta(cand: float | None, base: float | None) -> float | None:
    if cand is None or base in (None, 0):
        return None
    return (cand / base - 1.0) * 100.0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-nt", required=True)
    ap.add_argument("--base-th", required=True)
    ap.add_argument("--cand-nt", required=True)
    ap.add_argument("--cand-th", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    base_nt, base_th = collect(args.base_nt), collect(args.base_th)
    cand_nt, cand_th = collect(args.cand_nt), collect(args.cand_th)
    result = {
        "base_nt": base_nt,
        "base_th": base_th,
        "cand_nt": cand_nt,
        "cand_th": cand_th,
        "delta_pct": {
            "nt": {c: delta(cand_nt[c], base_nt[c]) for c in ("c1", "c2", "c4")},
            "th": {c: delta(cand_th[c], base_th[c]) for c in ("c1", "c2", "c4")},
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
