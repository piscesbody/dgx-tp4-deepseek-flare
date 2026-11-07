"""Run golden items against a chat endpoint and write result JSONL.

This is the P1 producer.  It is offline-testable with a mock server; it never
prints API keys and does not write request headers to disk.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import http.client
import json
import os
import sys
import time
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any

EVAL_ROOT = Path(__file__).resolve().parents[2]
if str(EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(EVAL_ROOT))

from evals.common import schema as schema_lib  # noqa: E402

RESULT_SCHEMA = EVAL_ROOT / "evals" / "schemas" / "result.schema.json"
DEFAULT_GOLDEN = EVAL_ROOT / "baselines" / "golden-v1.jsonl"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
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


def build_payload(
    model: str,
    item: dict[str, Any],
    temperature: float,
    thinking_style: str,
    seed: int | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": item["messages"],
        "max_tokens": int(item["max_tokens"]),
        "temperature": temperature,
        "stream": False,
    }
    if seed is not None:
        payload["seed"] = int(seed)
    if top_p is not None:
        payload["top_p"] = float(top_p)
    if top_k is not None:
        payload["top_k"] = int(top_k)
    thinking = bool(item.get("thinking", False))
    if thinking_style == "local":
        payload["chat_template_kwargs"] = {"enable_thinking": thinking}
    elif thinking_style == "official":
        payload["thinking"] = {"type": "enabled" if thinking else "disabled"}
    elif thinking_style != "none":
        raise ValueError(f"unknown thinking style {thinking_style!r}")
    return payload


def _request(
    endpoint: str,
    payload: dict[str, Any],
    key: str | None,
    timeout: float,
) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"invalid endpoint: {endpoint}")
    connection_class = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    path = (parsed.path.rstrip("/") or "") + "/v1/chat/completions"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    connection = None
    started = time.perf_counter()
    try:
        connection = connection_class(parsed.hostname, parsed.port, timeout=timeout)
        connection.request("POST", path, body=json.dumps(payload), headers=headers)
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {body[:200]}")
        doc = json.loads(body)
        choices = doc.get("choices") or []
        if not choices:
            raise RuntimeError("no choices in response")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is None:
            content = ""
        reasoning = message.get("reasoning_content") or ""
        usage = doc.get("usage") or {}
        finish = choices[0].get("finish_reason")
        return {
            "status": "ok",
            "output": str(content),
            "error": None,
            "metrics": {
                "reasoning_chars": len(reasoning),
                "finish_reason": finish,
                "usage": usage,
                "elapsed_ms": (time.perf_counter() - started) * 1000.0,
            },
        }
    except Exception as exc:  # noqa: BLE001
        status = "timeout" if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower() else "error"
        return {
            "status": status,
            "output": "",
            "error": str(exc)[:300],
            "metrics": {"elapsed_ms": (time.perf_counter() - started) * 1000.0},
        }
    finally:
        if connection is not None:
            connection.close()


def run_item(
    item: dict[str, Any],
    endpoint: str,
    model: str,
    key: str | None,
    timeout: float,
    temperature: float,
    thinking_style: str,
    run_id: str,
    variant: str,
    seed: int | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
) -> dict[str, Any]:
    payload = build_payload(model, item, temperature, thinking_style, seed=seed, top_p=top_p, top_k=top_k)
    result = _request(endpoint, payload, key, timeout)
    return {
        "run_id": run_id,
        "kind": "quality",
        "variant": variant,
        "item_id": item["id"],
        "status": result["status"],
        "output": result["output"],
        "error": result["error"],
        "metrics": {
            **result["metrics"],
            "sampling": {
                "temperature_requested": temperature,
                "seed": seed,
                "top_p": top_p,
                "top_k": top_k,
                "thinking": bool(item.get("thinking", False)),
                "thinking_style": thinking_style,
                "note": "runtime may force thinking temperature 1.0; requested value is recorded for audit",
            },
        },
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    items = load_jsonl(Path(args.golden))
    if args.limit:
        items = items[: args.limit]
    key = os.environ.get(args.key_env) if args.key_env else None
    if args.require_key and not key:
        raise SystemExit(f"missing API key env {args.key_env}")
    started = time.perf_counter()
    if args.dry_run:
        summary = {"total": len(items), "dry_run": True, "endpoint": args.endpoint, "variant": args.variant}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return {"summary": summary, "rows": []}
    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futures = [
            pool.submit(
                run_item,
                item,
                args.endpoint,
                args.model,
                key,
                args.timeout,
                args.temperature,
                args.thinking_style,
                args.run_id,
                args.variant,
                getattr(args, "seed", None),
                getattr(args, "top_p", None),
                getattr(args, "top_k", None),
            )
            for item in items
        ]
        for future in concurrent.futures.as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda row: row["item_id"])
    result_schema = json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
    for row in rows:
        errors = schema_lib.validate(row, result_schema, path=f"$[{row['item_id']}]")
        if errors:
            raise SystemExit("invalid result: " + "; ".join(errors))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with Path(args.out).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    summary = {
        "total": len(rows),
        "ok": sum(1 for row in rows if row["status"] == "ok"),
        "errors": dict(Counter(row["status"] for row in rows if row["status"] != "ok")),
        "variant": args.variant,
        "thinking_style": args.thinking_style,
        "elapsed_s": time.perf_counter() - started,
    }
    if args.summary:
        Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return {"summary": summary, "rows": rows}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN))
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", default="deepseek-v4.1-flash")
    parser.add_argument("--key-env", default="")
    parser.add_argument("--thinking-style", choices=["local", "official", "none"], default="local")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--top-p", type=float, default=None)
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--run-id", default="golden-run")
    parser.add_argument("--variant", default="local")
    parser.add_argument("--out", required=True)
    parser.add_argument("--summary", default="")
    parser.add_argument("--require-key", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
