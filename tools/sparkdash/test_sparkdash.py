"""sparkDash 社区对榜工具离线单元测试。

用法：
    python -B -m unittest tools/sparkdash/test_sparkdash.py -v
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eval_v2 import guard  # noqa: E402
from tools.eval_v2.common import MODEL, Invalid, digest  # noqa: E402
from tools.sparkdash import sparkdash_api as api  # noqa: E402
from tools.sparkdash import sparkdash_bench as bench  # noqa: E402
from tools.sparkdash import sparkdash_report as report  # noqa: E402
from tools.sparkdash import sparkdash_site as site  # noqa: E402


def _dummy_nodes(base_url: str, port: int = 8100) -> tuple[dict, list[dict]]:
    entry_sha = "1" * 64
    flare_sha = "2" * 64
    runtime_head = "3" * 40
    argv_hash = "4" * 64
    rank_paths = [
        "/work/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/gb10-tp4-1150/model.safetensors",
        "/work/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/gb10-tp4-1152/model.safetensors",
        "/work/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/gb10-tp4-1152/model.safetensors",
        "/work/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/gb10-tp4-1152/model.safetensors",
    ]
    meta = {
        "weight": "official",
        "version": "2.6",
        "coreId": "gb10-tp4-1150",
        "entrySha256": entry_sha,
        "rankEntryPaths": rank_paths,
        "flareSha256": flare_sha,
        "prefixCacheDir": "/work/prefix-cache-official",
        "runtimeHead": runtime_head,
        "argvHash": argv_hash,
        "model": MODEL,
        "baseUrl": base_url,
        "roceTransport": "proxy",
        "gpuKvTokens": 3801088,
        "hostKvTokens": 0,
        "serviceProfile": {"engram": "disk"},
        "launchOptions": {"--embedding-table-cache-size": "25GiB"},
        "heads": {"runtime": runtime_head, "flashinfer": "5" * 40, "recipes": "6" * 40},
        "sampling": {"temperature": 1.0, "top_p": 1.0, "topKSent": False},
        "noVision": False,
    }
    rows = []
    for i in range(4):
        rows.append({
            "rank": i,
            "host": f"n{i+1}",
            "boot": f"boot-{i}",
            "prefixInode": 1000 + i,
            "logInode": 2000 + i,
            "logBytes": 4096,
            "port": port,
            "model": MODEL,
            "coreId": "gb10-tp4-1150",
            "bind": "0.0.0.0",
            "roceTransport": "proxy",
            "runtimeHead": runtime_head,
            "entryPath": rank_paths[i],
            "prestaged": True,
            "entrySha256": entry_sha,
            "flareSha256": flare_sha,
            "argvHash": argv_hash,
            "prefixCacheDir": "/work/prefix-cache-official",
            "ownFDs": 1,
            "foreignFDs": 0,
            "userTransient": [],
            "systemTransient": [],
            "service": {"active": True, "pid": 100 + i, "swapBytes": 0, "restarts": 0, "restart": "no"},
            "guard": {"active": True, "pid": 200 + i, "swapBytes": 0, "restarts": 0},
            "memAvailableKiB": 10 * 2**20,
            "swapKiB": 0,
            "vmSwapKiB": 0,
            "ports": {f"p{k}": "ACTIVE" for k in range(4)},
            "serviceQPs": 16,
            "otherQPs": 0,
            "kernel": "7.0.0-1019-nvidia-64k",
            "pageSize": 65536,
            "host64": True,
            "clockCap": True,
            "beegfsStorage": True,
            "linger": True,
            "ntpSynced": True,
            "xid": 0,
            "oomLines": 0,
            "oom_kill": 0,
            "pswpin": 0,
            "pswpout": 0,
            "ringTimeouts": 0,
            "compact_fail": 0,
            "faults": {f"p{p}:{f}": 0 for p in range(4) for f in ("crc", "pcs", "link_down")},
            "lanes": {f"p{p}:lane{l}": 0 for p in range(4) for l in range(4)},
        })
    return meta, rows


def _base_metrics(admitted=0, tokens=0) -> dict:
    m = {k: 0 for k in guard.CLAMPS}
    m.update({
        "requests_admitted_total": admitted,
        "requests_completed_total": admitted,
        "requests_cancelled_total": 0,
        "requests_failed_total": 0,
        "active_requests": 0,
        "pending_requests": 0,
        "http_inflight_requests": 0,
        "swapped_requests": 0,
        "uptime_seconds": 100 + admitted,
        "generated_tokens_total": tokens,
        "device_kv_pages": 29696,
        "kv_page_tokens": 128,
        "host_kv_pages": 0,
        "device_kv_pages_demoted_total": 0,
        "device_kv_pages_promoted_total": 0,
        "engram_prefetch_errors_total": 0,
        "engram_row_cache_hits_total": 100 + admitted * 10,
        "engram_row_cache_misses_total": 30 + admitted * 3,
        "engram_row_cache_resident_rows": 5000,
        "engram_disk_reads_total": 10 + admitted,
        "engram_disk_bytes_total": (10 + admitted) * 4096,
        "engram_disk_wait_nanoseconds_total": 100_000_000 + admitted * 1_000_000,
        'http_requests_total{api="chat"}': admitted,
    })
    return m


class TestSparkDashAPI(unittest.TestCase):
    def test_payloads_and_check_config(self):
        p = api.payloads("v2.6-test", port=8100, model=MODEL)
        self.assertEqual(p["prefill"]["contextSizes"], [16384, 32768, 65536, 131072, 262144])
        self.assertEqual(p["quality"]["categories"], ["qa", "reason", "arith", "track", "gsm8k", "mmlupro"])
        self.assertEqual(p["structured"]["concurrencies"], [1, 2, 4, 8, 16, 32])

        item = {"sparkId": "s1", "benchId": "b1", "config": {**p["quality"], "profile": "default", "longSizes": []}}
        api.check_config(item, "quality", p["quality"], "s1")

        bad = {"sparkId": "s1", "benchId": "b1", "config": {**p["quality"], "profile": "custom"}}
        with self.assertRaises(Invalid):
            api.check_config(bad, "quality", p["quality"], "s1")

    def test_sanitized_redacts_text_and_host(self):
        raw = {
            "benchId": "b1",
            "status": "completed",
            "modelId": MODEL,
            "sparkId": "s1",
            "config": {"port": 8100, "categories": api.DEFAULT6},
            "results": {
                "overallPct": 96.8,
                "overallCi": [95.8, 97.6],
                "categories": {"qa": {"passed": 150, "scored": 150, "total": 150, "pct": 100.0, "truncated": 0, "errors": 0}},
                "items": [{"id": "q1", "category": "qa", "status": "pass", "completionTokens": 20, "prompt": "SECRET", "response": "SECRET"}],
            },
            "telemetry": {"host": "private"},
        }
        clean = api.sanitized(raw)
        self.assertNotIn("telemetry", clean)
        self.assertNotIn("prompt", clean["results"]["items"][0])
        self.assertTrue(clean["results"]["items"][0]["response"]["redacted"])
        self.assertEqual(clean["results"]["overallPct"], 96.8)

    def test_until_requires_timezone_and_future(self):
        future = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        self.assertGreater(bench.until(future), 0)
        with self.assertRaises(Invalid):
            bench.until("2026-12-20T05:00:00")

    def test_dashboard_auth_and_check_mock(self):
        dash = api.Dashboard("10.0.0.20", 5555, target_host="10.0.0.1", target_port=8100)
        responses = {
            "/api/health": {"ok": True, "version": "2.91.0"},
            "/api/sparks": {"sparks": [{"id": "node-1", "llmHost": "10.0.0.1", "llmPorts": [8100]}]},
            "/api/sparks/node-1/llm/prefill-bench?port=8100": {
                "active": None,
                "defaults": {"allowedContextSizes": api.SIZES},
            },
            "/api/sparks/node-1/llm/bench?port=8100": {
                "active": None,
                "defaults": {
                    "allowedConcurrencies": api.CONCURRENCY,
                    "promptTypes": list(api.PROMPTS),
                    "minMaxTokens": 1,
                    "maxMaxTokens": 4096,
                    "minTemperature": 0,
                    "maxTemperature": 2,
                },
            },
            "/api/sparks/node-1/llm/quality-bench?port=8100": {
                "active": None,
                "defaults": {"defaultCategories": api.DEFAULT6, "maxConcurrency": 32},
            },
        }
        with mock.patch.object(dash, "request", side_effect=lambda path, *a, **k: responses[path]):
            info = dash.check()
        self.assertEqual(info["sparkId"], "node-1")
        self.assertEqual(info["version"], "2.91.0")


class TestSparkDashReportOffline(unittest.TestCase):
    def _build_valid_snapshot(self, folder: Path, label: str = "v2.6-test", overall: float = 96.8) -> Path:
        base_url = "http://10.0.0.1:8100"
        meta, rows = _dummy_nodes(base_url)
        reqs = api.payloads(label, port=8100, model=MODEL)
        raw_dir = folder / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)

        # Build 5 synthetic valid stage jobs (version 2.92.0 bypasses 2.91.0 exact warmup offset rule except quality)
        admitted = 0
        tokens = 0
        m_start = _base_metrics(admitted, tokens)
        before_doc = {"health": 200, "localConflicts": 0, "metadata": meta, "nodes": rows, "metrics": m_start}
        (folder / "before.json").write_text(json.dumps(before_doc), encoding="utf-8")

        stages = {}
        for idx, name in enumerate(api.ROUTES):
            m_before = _base_metrics(admitted, tokens)
            if name == "prefill":
                job = {
                    "benchId": f"job-{idx}",
                    "status": "completed",
                    "error": None,
                    "durationMs": 1000,
                    "sparkId": "s1",
                    "modelId": MODEL,
                    "config": reqs[name],
                    "results": [
                        {"targetTokens": sz, "promptTokens": sz, "samples": 1, "samplesRequested": 1,
                         "model": MODEL, "error": None, "cachedTokens": 1,
                         "prefillTps": 14000.0, "ttftMs": 1200.0, "method": "server",
                         "sampleMeasurements": [{"completionTokens": 2}]}
                        for sz in api.SIZES
                    ],
                }
                d_adm, d_tok = 10, 20
            elif name in api.PROMPTS:
                job = {
                    "benchId": f"job-{idx}",
                    "status": "completed",
                    "error": None,
                    "durationMs": 2000,
                    "sparkId": "s1",
                    "modelId": MODEL,
                    "config": {**reqs[name], "contextTokens": 0},
                    "results": [
                        {"concurrency": c, "model": MODEL, "error": None, "streamsOk": c, "streamsFailed": 0,
                         "aggregateDecodeTps": 100.0 * c, "meanDecodeTps": 100.0, "meanTtftMs": 20.0,
                         "totalCompletionTokens": 400 * c,
                         "streams": [{"completionTokens": 400, "error": None} for _ in range(c)]}
                        for c in api.CONCURRENCY
                    ],
                }
                d_adm, d_tok = 64, 25600
            else:
                items = [{"id": f"item-{c}", "category": c, "status": "pass", "error": None, "completionTokens": 50}
                         for c in api.DEFAULT6]
                job = {
                    "benchId": f"job-{idx}",
                    "status": "completed",
                    "error": None,
                    "durationMs": 3000,
                    "sparkId": "s1",
                    "modelId": MODEL,
                    "progress": {"total": len(items), "done": len(items)},
                    "config": {**reqs[name], "profile": "default", "longSizes": [], "suiteVersion": 2, "scoringVersion": 4},
                    "results": {
                        "overallPct": overall,
                        "overallCi": [overall - 1.0, overall + 0.8],
                        "categories": {
                            c: {"passed": 1, "scored": 1, "total": 1, "pct": 100.0, "ci": [95.0, 100.0],
                                "budgetedPct": 100.0, "truncated": 0, "errors": 0}
                            for c in api.DEFAULT6
                        },
                        "items": items,
                    },
                }
                d_adm, d_tok = len(items), sum(x["completionTokens"] for x in items)

            admitted += d_adm
            tokens += d_tok
            m_after = _base_metrics(admitted, tokens)
            raw_bytes = json.dumps(job).encode("utf-8")
            (raw_dir / f"{name}.json").write_bytes(raw_bytes)
            (raw_dir / f"{name}-before.json").write_text(json.dumps({"nodes": rows, "metrics": m_before}), encoding="utf-8")
            peers = {"maxPiConnections": 1, "consecutiveOtherSamples": 0}
            (raw_dir / f"{name}-after.json").write_text(json.dumps({"nodes": rows, "metrics": m_after, "peers": peers}), encoding="utf-8")
            stages[name] = {
                "benchId": job["benchId"],
                "durationMs": job["durationMs"],
                "sha256": digest(raw_bytes),
                "peers": peers,
                **site.changes(m_before, m_after),
            }

        m_end = _base_metrics(admitted, tokens)
        after_doc = {"health": 200, "localConflicts": 0, "metadata": meta, "nodes": rows, "metrics": m_end}
        (folder / "after.json").write_text(json.dumps(after_doc), encoding="utf-8")
        (folder / "sampling.json").write_text(json.dumps({
            "model": MODEL,
            "decodeRequestedTemperature": 0,
            "decodeEffectiveTemperature": 1.0,
            "prefillChunkSize": 16384,
            "source": base_url + "/v1/models",
        }), encoding="utf-8")

        snap = {
            "schema": "sparkdash-official/1",
            "tag": label,
            "label": label,
            "startedAt": "2026-12-20T00:00:00+08:00",
            "endedAt": "2026-12-20T00:40:00+08:00",
            "dashboard": {"version": "2.92.0", "sparkId": "s1"},
            "metadata": meta,
            "requests": reqs,
            "stages": stages,
            "counters": site.changes(m_start, m_end),
            **site.health(before_doc, after_doc),
        }
        (folder / "snapshot.json").write_text(json.dumps(snap), encoding="utf-8")
        return folder

    def test_load_summary_compare_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            d1 = self._build_valid_snapshot(Path(td) / "a", "v2.5-ref", overall=97.9)
            d2 = self._build_valid_snapshot(Path(td) / "b", "v2.6-cand", overall=96.8)
            data1 = report.load(d1)
            data2 = report.load(d2)
            md = report.summary(data2)
            self.assertIn("96.8%", md)
            self.assertIn("## Prefill", md)
            cmp_md = report.compare(data1, data2)
            self.assertIn("v2.5-ref", cmp_md)
            self.assertIn("v2.6-cand", cmp_md)

            # Tamper with raw file and verify SHA256 check fails closed
            (d2 / "raw" / "prefill.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(Invalid):
                report.load(d2)


if __name__ == "__main__":
    unittest.main()
