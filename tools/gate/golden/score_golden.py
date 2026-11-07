"""Score model outputs against the golden v1 rubric.

Inputs:
  --golden   golden JSONL (build_golden.py output)
  --results  result JSONL rows (run_id, kind=quality, item_id, status, output...)
  --out      scored JSONL
  --summary  summary JSON (optional)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

EVAL_ROOT = Path(__file__).resolve().parents[2]
if str(EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(EVAL_ROOT))

from evals.common import schema as schema_lib  # noqa: E402
from evals.quality import qeval_compat, scoring  # noqa: E402

DEFAULT_GOLDEN = EVAL_ROOT / "baselines" / "golden-v1.jsonl"
DEFAULT_QEVAL = (
    EVAL_ROOT.parents[1]
    / "changes"
    / "20261020-dsv41-032-audit"
    / "upstream-ab5a477"
    / "tools"
    / "bench"
    / "qeval_tasks.py"
)
RESULT_SCHEMA = EVAL_ROOT / "evals" / "schemas" / "result.schema.json"


def load_qeval_map(path: Path, compat: bool = False) -> dict[str, Callable[[str], tuple[bool, str]]]:
    if compat:
        return qeval_compat.load_qeval_map(path, compat=True)
    if not path.is_file():
        raise SystemExit(f"qeval task bank not found: {path}")
    spec = importlib.util.spec_from_file_location("qeval_tasks_for_scoring", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load qeval task bank: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    tasks = getattr(module, "TASKS", [])
    mapping = {str(task["id"]): task["checker"] for task in tasks if "checker" in task}
    if not mapping:
        raise SystemExit(f"qeval task bank is empty: {path}")
    return mapping


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{line_number}: invalid JSON: {exc.msg}")
            if not isinstance(row, dict):
                raise SystemExit(f"{path}:{line_number}: expected object")
            rows.append(row)
    return rows


def load_golden(path: Path) -> dict[str, dict[str, Any]]:
    items = {}
    for item in load_jsonl(path):
        item_id = item.get("id")
        if not isinstance(item_id, str):
            raise SystemExit(f"{path}: item without string id")
        if item_id in items:
            raise SystemExit(f"{path}: duplicate golden id {item_id}")
        items[item_id] = item
    return items


def load_results(path: Path) -> dict[str, dict[str, Any]]:
    result_schema = json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
    results: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(load_jsonl(path), 1):
        errors = schema_lib.validate(row, result_schema, path=f"$[{index}]")
        if errors:
            raise SystemExit("invalid result: " + "; ".join(errors))
        if row.get("kind") != "quality":
            continue
        item_id = row["item_id"]
        if item_id in results:
            raise SystemExit(f"{path}: duplicate result for item {item_id}")
        results[item_id] = row
    return results


def score_item(
    item: dict[str, Any],
    row: dict[str, Any] | None,
    qeval_map: dict[str, Callable[[str], tuple[bool, str]]] | None,
    allow_exec: bool = True,
) -> dict[str, Any]:
    item_id = item["id"]
    if row is None:
        return {
            "item_id": item_id,
            "category": item["category"],
            "split": item["split"],
            "pass": False,
            "invalid": True,
            "reason": "INPUT_INVALID: missing result",
        }
    if row["status"] != "ok":
        return {
            "item_id": item_id,
            "category": item["category"],
            "split": item["split"],
            "pass": False,
            "invalid": True,
            "reason": f"INPUT_INVALID: status={row['status']}: {row.get('error') or ''}".strip(),
        }
    rubric = (item.get("labels") or {}).get("rubric") or {}
    ok, reason = scoring.check_output(
        rubric, row.get("output", ""), qeval_tasks=qeval_map, allow_exec=allow_exec
    )
    return {
        "item_id": item_id,
        "category": item["category"],
        "split": item["split"],
        "pass": bool(ok),
        "invalid": False,
        "reason": reason,
    }


def summarize(scored: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, Counter] = defaultdict(Counter)
    by_split: dict[str, Counter] = defaultdict(Counter)
    for row in scored:
        if row.get("invalid"):
            bucket = "invalid"
        else:
            bucket = "pass" if row["pass"] else "fail"
        by_category[row["category"]][bucket] += 1
        by_split[row["split"]][bucket] += 1
    total = len(scored)
    invalid = sum(1 for row in scored if row.get("invalid"))
    valid = total - invalid
    passed = sum(1 for row in scored if row["pass"] and not row.get("invalid"))
    return {
        "total": total,
        "passed": passed,
        "failed": valid - passed,
        "invalid": invalid,
        "valid": valid,
        "pass_rate": (passed / valid) if valid else None,
        "by_split": {split: dict(counts) for split, counts in sorted(by_split.items())},
        "by_category": {
            category: dict(counts)
            for category, counts in sorted(by_category.items())
        },
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    golden = load_golden(Path(args.golden))
    results = load_results(Path(args.results))
    qeval_map = load_qeval_map(Path(args.qeval_tasks), compat=args.qeval_compat) if args.qeval_tasks else {}
    scored = [
        score_item(item, results.get(item_id), qeval_map, allow_exec=not args.no_exec)
        for item_id, item in sorted(golden.items())
    ]
    summary = summarize(scored)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for row in scored:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    if args.summary:
        Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    extra = sorted(set(results) - set(golden))
    if extra:
        summary["unexpected_results"] = extra[:20]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN))
    parser.add_argument("--results", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--summary", default="")
    parser.add_argument("--qeval-tasks", default=str(DEFAULT_QEVAL))
    parser.add_argument("--qeval-compat", action="store_true",
                        help="use the local corrected qeval final-number extractor; does not change node1 gate")
    parser.add_argument("--no-exec", action="store_true", help="disable python_assert execution")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
