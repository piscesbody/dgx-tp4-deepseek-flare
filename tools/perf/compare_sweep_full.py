#!/usr/bin/env python3
"""Full W2/W3 sweep table: per-cell agg / tokens_per_round / gpu_ms_per_round /
accept_rate for each arm, delta vs reference, for nt and th matrices."""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path


def load_cells(path: Path) -> dict[str, dict]:
    d = json.loads(path.read_text(encoding="utf-8"))
    by = defaultdict(list)
    for r in d.get("de", []):
        by[f"{r['kind']}/c{r['c']}"].append(r)
    out = {"__meta__": d.get("meta", {})}
    for key, reps in by.items():
        agg = [r["agg"] for r in reps if r.get("agg") is not None]
        acc = sum(r["metrics"].get("flare_speculative_accepted_drafts_total", 0) for r in reps)
        off = sum(r["metrics"].get("flare_speculative_offered_drafts_total", 0) for r in reps)
        out[key] = {
            "agg": statistics.median(agg) if agg else None,
            "agg_min": min(agg) if agg else None,
            "agg_max": max(agg) if agg else None,
            "tok_round": statistics.median([r["tokens_per_round"] for r in reps if r.get("tokens_per_round") is not None]),
            "gpu_ms": statistics.median([r["gpu_ms_per_round"] for r in reps if r.get("gpu_ms_per_round") is not None]),
            "accept": (acc / off) if off else None,
        }
    return out


def pct(a, b):
    if a is None or not b:
        return None
    return (a / b - 1.0) * 100.0


def fmt(v, nd=2, signed=False):
    if v is None:
        return "-"
    return f"{v:+.{nd}f}" if signed else f"{v:.{nd}f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs-root", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--arms", nargs="+", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    root = Path(args.runs_root)
    res = {}
    for arm in [args.base] + args.arms:
        for suffix in ("nt", "th"):
            p = root / f"{arm}-{suffix}" / "matrix.json"
            if p.is_file():
                res[f"{arm}-{suffix}"] = load_cells(p)
    lines = []
    for suffix in ("nt", "th"):
        base = res.get(f"{args.base}-{suffix}")
        if not base:
            continue
        lines.append(f"### {suffix} (base={args.base})")
        header = f"{'cell':10s} " + " ".join(f"{a:>18s}" for a in [args.base] + args.arms)
        lines.append(header)
        cells = sorted(k for k in base if k != "__meta__")
        for cell in cells:
            row = [f"{cell:10s}"]
            b = base.get(cell, {})
            row.append(f"{fmt(b.get('agg'))} {fmt(b.get('tok_round'),2)}/{fmt(b.get('gpu_ms'),1)}")
            for arm in args.arms:
                a = res.get(f"{arm}-{suffix}", {}).get(cell)
                if not a:
                    row.append(f"{'MISSING':>18s}")
                    continue
                row.append(f"{fmt(a['agg'])} {fmt(pct(a['agg'], b.get('agg')),1,True)}% {fmt(a['tok_round'],2)}/{fmt(a['gpu_ms'],1)}")
            lines.append(" ".join(row))
        lines.append("")
    text = "\n".join(lines)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
