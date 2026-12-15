#!/usr/bin/env python3
"""20-way mixed stress bug-finder for Hyperflare TP4 WARMIND-DUO.

Concurrently fires:
  - 2x long cold prefills (64K @ steering_scale=0.0, 128K @ steering_scale=1.0)
  - 12x thinking decodes (512 tok each, alternating 0.0 / 1.0)
  - 6x forced ToolChoice::Named calls (alternating 0.0 / 1.0)

Designed to catch latent RoCE ring_bidir timeouts, UMA watermark spikes,
DSML tool-format derailments, and cross-scale batching bugs in ~45 seconds.
"""

import argparse
import concurrent.futures as cf
import json
import random
import sys
import time
import urllib.request


def post_json(base: str, path: str, payload: dict, timeout: int = 240):
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode("utf-8"))
    return r.status, round(time.perf_counter() - t0, 2), body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8100")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--no-steering", action="store_true", help="Omit core_parameters.steering_scale for non-DUO cores")
    ap.add_argument("--seed", type=int, default=77000)
    args = ap.parse_args()

    has_steering = not args.no_steering
    tools = [{
        "type": "function",
        "function": {
            "name": "query_cluster",
            "description": "Query node health metrics.",
            "parameters": {
                "type": "object",
                "properties": {"node": {"type": "string"}},
                "required": ["node"],
            },
        },
    }]

    errors = []
    stats = {"long_prefill": [], "decode_stream": [], "tool_calls": []}

    def run_long_prefill(idx: int):
        n = 65536 if idx % 2 == 0 else 131072
        toks = random.Random(args.seed + idx).choices(range(512, 8192), k=n)
        payload = {"model": args.model, "prompt": toks, "max_tokens": 1, "temperature": 0.0, "seed": 100 + idx}
        if has_steering:
            payload["core_parameters"] = {"steering_scale": 1.0 if idx % 2 else 0.0}
        try:
            _, dt, _ = post_json(args.base, "/v1/completions", payload)
            stats["long_prefill"].append({
                "n": n,
                "scale": payload.get("core_parameters", {}).get("steering_scale"),
                "sec": dt,
                "tok_s": round(n / dt, 1),
            })
        except Exception as exc:
            errors.append(f"long_prefill_{idx}_{n}: {exc}")

    def run_decode(idx: int):
        payload = {
            "model": args.model,
            "messages": [{
                "role": "user",
                "content": f"Write a thorough technical explanation #{idx} of RDMA RoCEv2 congestion control with PFC and ECN, plus a concise Python monitoring script.",
            }],
            "max_tokens": 512,
            "temperature": 0.7,
            "seed": 200 + idx,
        }
        if has_steering:
            payload["core_parameters"] = {"steering_scale": 1.0 if idx % 2 else 0.0}
        try:
            _, dt, body = post_json(args.base, "/v1/chat/completions", payload)
            ct = (body.get("usage") or {}).get("completion_tokens", 0)
            stats["decode_stream"].append({
                "idx": idx,
                "scale": payload.get("core_parameters", {}).get("steering_scale"),
                "ct": ct,
                "sec": dt,
            })
        except Exception as exc:
            errors.append(f"decode_{idx}: {exc}")

    def run_tool(idx: int):
        payload = {
            "model": args.model,
            "messages": [{"role": "user", "content": f"Check cluster health on node-{idx} using query_cluster."}],
            "tools": tools,
            "tool_choice": {"type": "function", "function": {"name": "query_cluster"}},
            "max_tokens": 512,
            "temperature": 0.0,
        }
        if has_steering:
            payload["core_parameters"] = {"steering_scale": 1.0 if idx % 2 else 0.0}
        try:
            _, dt, body = post_json(args.base, "/v1/chat/completions", payload)
            tc = body["choices"][0]["message"].get("tool_calls") or []
            ok = bool(tc and tc[0]["function"]["name"] == "query_cluster")
            if not ok:
                errors.append(f"tool_{idx}: missing query_cluster call")
            stats["tool_calls"].append({"idx": idx, "ok": ok, "sec": dt})
        except Exception as exc:
            errors.append(f"tool_{idx}: {exc}")

    t0 = time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=20) as pool:
        futs = [pool.submit(run_long_prefill, i) for i in range(2)]
        futs += [pool.submit(run_decode, i) for i in range(12)]
        futs += [pool.submit(run_tool, i) for i in range(6)]
        for f in futs:
            f.result()

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "passed": len(errors) == 0,
        "elapsed_s": elapsed,
        "total_requests": 20,
        "error_count": len(errors),
        "errors": errors,
        "stats": stats,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
