"""Eval v2 离线单元测试（覆盖 stats / quality / smoke cache_salt / agent-soak / perf / compare / guard / uncensored / site 3-mode & rendezvous encryption）。

用法：
    python -B -m unittest discover -s tools/eval_v2/tests -v
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eval_v2 import compare, guard, stats, uncensored_review  # noqa: E402
from tools.eval_v2.common import BASELINES, FIXTURES, SCHEMA, Invalid, digest, read, report as init  # noqa: E402
from tools.eval_v2.site_adapter import CLOUD_QUALITY_REFERENCE, load_policy  # noqa: E402
from tools.eval_v2.suites import agent_soak, perf, quality, smoke, uncensored, uncensored_screen  # noqa: E402


class TestSiteThreeMode(unittest.TestCase):
    def _write_site(self, tmp: Path, extra: str = "") -> Path:
        p = tmp / "site.env"
        p.write_text(
            'NODES="n1 n2 n3 n4"\n'
            'SSH_USER="ops"\n'
            'MGMT_IPS="10.0.0.1 10.0.0.2 10.0.0.3 10.0.0.4"\n'
            'MASTER_IP="10.0.0.1"\n'
            'CHECKPOINT_DIR="/data/models/official"\n'
            'NODE_WORKROOT="/data/work"\n'
            'GSM8K_DATA="/data/gsm8k.jsonl"\n'
            + extra,
            encoding="utf-8",
        )
        return p

    def test_deploy_modes_and_rendezvous_token(self):
        from tools.eval_v2 import site_adapter  # noqa: E402
        site_mod = site_adapter._site

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            c_def = site_mod.load_site(str(self._write_site(d)))
            self.assertEqual(c_def["deploy_mode"], "official")
            self.assertEqual(c_def["enabled_weights"], ("official",))
            self.assertEqual(c_def["active_weight"], "official")
            self.assertEqual(c_def["rendezvous_token_file"], "/data/work/hyperflare-v2/config/rendezvous.key")

            c_moss = site_mod.load_site(str(self._write_site(d, 'DEPLOY_MODE="moss"\n')))
            self.assertEqual(c_moss["deploy_mode"], "moss")
            self.assertEqual(c_moss["enabled_weights"], ("moss",))
            self.assertEqual(c_moss["active_weight"], "moss")
            self.assertEqual(c_moss["moss_model_dir"], "/data/models/official")

            c_both = site_mod.load_site(str(self._write_site(d, 'DEPLOY_MODE="both"\nACTIVE_WEIGHT="moss"\n')))
            self.assertEqual(c_both["deploy_mode"], "both")
            self.assertEqual(c_both["enabled_weights"], ("official", "moss"))
            self.assertEqual(c_both["active_weight"], "moss")

            c_norv = site_mod.load_site(str(self._write_site(d, 'RENDEZVOUS_TOKEN_FILE="none"\n')))
            self.assertEqual(c_norv["rendezvous_token_file"], "")

            with self.assertRaises(site_mod.SiteConfigError):
                site_mod.load_site(str(self._write_site(d, 'DEPLOY_MODE="official"\nACTIVE_WEIGHT="moss"\n')))
            with self.assertRaises(site_mod.SiteConfigError):
                site_mod.load_site(str(self._write_site(d, 'DEPLOY_MODE="moonmath"\n')))
            with self.assertRaises(site_mod.SiteConfigError):
                site_mod.load_site(str(self._write_site(d, 'DEPLOY_MODE="invalid"\n')))

            # Verify hyperflare_ctl respects DEPLOY_MODE and builds v2.7 flags (incl. --rendezvous-token-file)
            from tools.boot import hyperflare_ctl  # noqa: E402
            recipe = site_mod.load_recipe()
            spec_of = hyperflare_ctl.resolve_weight(c_def, recipe, "official")
            args_of = hyperflare_ctl.build_flare_args(c_def, spec_of, 0)
            self.assertIn("--embedding-table-storage", args_of)
            self.assertIn("disk", args_of)
            self.assertIn("25GiB", args_of)
            self.assertIn("--embedding-table-resident-scales", args_of)
            self.assertIn("--rendezvous-token-file", args_of)
            self.assertIn("/data/work/hyperflare-v2/config/rendezvous.key", args_of)
            self.assertNotIn("--mtp-adaptive-verification-alpha", args_of)

            # stage_only must NOT pass --rendezvous-token-file
            args_stage = hyperflare_ctl.build_flare_args(c_def, spec_of, 0, stage_only=True)
            self.assertIn("--stage-only", args_stage)
            self.assertIn("--tensor-parallel", args_stage)
            self.assertNotIn("--rendezvous-token-file", args_stage)

            with self.assertRaises(ValueError):
                hyperflare_ctl.resolve_weight(c_def, recipe, "moss")
            spec_moss = hyperflare_ctl.resolve_weight(c_both, recipe, "moss")
            self.assertEqual(spec_moss["prefixDir"], "/data/work/hyperflare-v2/prefix-cache-moss")


class TestSmokeCacheSalt(unittest.TestCase):
    def test_l0_cache_trial_always_passes_exclusive_cache_salt(self):
        seen_salts = []

        class FakeApi:
            def chat(self, case, messages, max_tokens, stream=False, seed=None, cache_salt=None):
                seen_salts.append((case, cache_salt))
                is_hot = case.endswith("-hot")
                return SimpleNamespace(
                    prompt=8684,
                    cached=8684 if is_hot else 0,
                    ttft=9.74 if is_hot else 821.43,
                    finish="stop",
                    text="ORANGE",
                )

        doc = init("smoke", "l0-salt-check")
        smoke.cache_trial(FakeApi(), doc, "prefix", "Record 0\nReply ORANGE", "ORANGE")
        self.assertEqual(len(seen_salts), 2)
        self.assertIsNotNone(seen_salts[0][1])
        self.assertEqual(len(seen_salts[0][1]), 64)
        self.assertEqual(seen_salts[0][1], seen_salts[1][1])
        self.assertEqual(doc["metrics"]["prefix/hitRate"], 1.0)
        self.assertEqual(doc["metrics"]["prefix/faithful"], 1)


class TestStats(unittest.TestCase):
    def test_mcnemar_and_bootstrap(self):
        identical = {f"q{i}": (True, True) for i in range(50)}
        res = stats.paired([identical, identical], margin=0.05)
        self.assertEqual(res["delta"], 0.0)
        self.assertEqual(res["pExact"], 1.0)
        self.assertEqual(res["verdict"], "PASS")

        regressed = {f"q{i}": (i >= 15, True) for i in range(50)}
        res_bad = stats.paired([regressed, regressed], margin=0.05)
        self.assertLess(res_bad["delta"], -0.2)
        self.assertEqual(res_bad["verdict"], "FAIL")
        self.assertLess(res_bad["pExact"], 0.01)

    def test_percentile(self):
        self.assertEqual(stats.percentile([10.0, 20.0, 30.0, 40.0], 0.5), 25.0)
        self.assertEqual(stats.percentile([5.0], 0.99), 5.0)


class TestQuality(unittest.TestCase):
    def test_judged_and_frozen_cloud_baseline(self):
        self.assertTrue(quality.judged(True, "stop"))
        self.assertFalse(quality.judged(True, "length"))
        self.assertFalse(quality.judged(False, "stop"))
        with self.assertRaises(Invalid):
            quality.judged(True, "tool_calls")

        state = {"qualityReference": CLOUD_QUALITY_REFERENCE, "thinkingQualityReference": None}
        refs = quality.reference(state, thinking=False)
        self.assertEqual(len(refs), 2)
        self.assertEqual(len(refs[0]["qeval"]), 75)
        self.assertEqual(len(refs[0]["gsm8k"]), 500)
        self.assertEqual(len(refs[1]["gsm8k"]), 500)

    def test_fixture_pins(self):
        for name, key in (("qeval_tasks.py", "qeval"), ("gsm8k_dsv41.py", "gsm8k"), ("grade_sandbox.sh", "sandbox")):
            self.assertEqual(digest((FIXTURES / name).read_bytes()), quality.PINS[key])

    def test_aggregate_pass_and_fail(self):
        doc = init("quality", "t-pass")
        rows = [[{"id": f"q{i}", "ok": True, "cloud": True, "length": False, "cloudLength": False} for i in range(75)]
                for _ in range(2)]
        quality.aggregate(doc, "qeval", rows, 0.05)
        self.assertEqual(doc["verdict"], "PASS")
        self.assertEqual(doc["metrics"]["qeval/merged/delta"], 0.0)

        doc_fail = init("quality", "t-fail")
        rows_bad = [[{"id": f"q{i}", "ok": i >= 20, "cloud": True, "length": False, "cloudLength": False}
                     for i in range(75)] for _ in range(2)]
        quality.aggregate(doc_fail, "qeval", rows_bad, 0.05)
        self.assertEqual(doc_fail["verdict"], "FAIL")


class TestAgentSoak(unittest.TestCase):
    def test_repetition_loops_and_leaks(self):
        self.assertEqual(agent_soak.repetition("The quick brown fox jumps over the lazy dog."), 0.0)
        self.assertGreater(agent_soak.repetition("repeat this line please " * 40), 0.25)
        self.assertFalse(agent_soak.loops("c", ["a", "b"]))
        self.assertTrue(agent_soak.loops("x", ["x", "x"]))
        self.assertFalse(agent_soak.leaks("Clean answer own-id", "own-id", ["own-id", "secret-token-123"]))
        self.assertTrue(agent_soak.leaks("Leaked SECRET-TOKEN-123 here", "own-id", ["own-id", "secret-token-123"]))


class TestPerfAndCompare(unittest.TestCase):
    def test_empty_metrics_and_frozen_manifest(self):
        m = perf.empty_metrics()
        self.assertEqual(len(m), 74)
        raw = (FIXTURES / "frozen-measurement" / "manifest.json").read_bytes()
        self.assertEqual(digest(raw), perf.MANIFEST_PIN)
        manifest = json.loads(raw)
        for name in ("local-code.txt", "local-prose.txt", "project-8k.txt"):
            actual = digest((FIXTURES / "frozen-measurement" / name).read_bytes())
            self.assertEqual(actual, manifest["sha256"][name], f"fixture hash mismatch for {name}")

    def test_decode_sample_and_accepted(self):
        r1 = SimpleNamespace(started=100.0, events=[(0.1, 1), (0.6, 51), (1.1, 101)])
        r2 = SimpleNamespace(started=100.0, events=[(0.2, 1), (0.6, 41), (1.0, 81)])
        sample = perf.decode_sample([r1, r2])
        self.assertAlmostEqual(sample["commonSeconds"], 0.8, places=6)
        self.assertGreater(sample["tokPerSec"], 0)
        acc = perf.accepted([
            {"accepted_draft_tokens_total": 24, "draft_request_rounds_total": 10, "verification_draft_tokens_total": 70}
        ])
        self.assertAlmostEqual(acc, 2.4)

    def test_compare_v241_v26_v27_archives(self):
        a = compare.load_input("v2.4.1-official-v2")
        b = compare.load_input("v2.6-official-pr1203")
        c = compare.load_input("v2.7-official")
        self.assertEqual(len(a["metrics"]), 74)
        self.assertEqual(len(b["metrics"]), 74)
        self.assertEqual(len(c["metrics"]), 74)
        doc_26 = init("compare", "t-compare-26")
        m26 = compare.compare(doc_26, [a, b])
        self.assertEqual(doc_26["verdict"], "PASS")
        self.assertAlmostEqual(m26["rows"]["prefix32768/hotTtftMs"][1]["value"], 17.5039, places=4)

        doc_27 = init("compare", "t-compare-27")
        m27 = compare.compare(doc_27, [b, c])
        self.assertAlmostEqual(m27["rows"]["prefill/32768"][1]["pct"], 5.17, places=1)
        self.assertAlmostEqual(m27["rows"]["project-8k/32"][1]["pct"], 1.78, places=1)
        self.assertAlmostEqual(m27["rows"]["mixed20Seconds"][1]["pct"], -4.12, places=1)
        # Honest native verdict preserved: single-sample Windows LAN 32K hot TTFT triggers FAIL
        self.assertEqual(doc_27["verdict"], "FAIL")

    def test_diff_thresholds(self):
        pol = load_policy()["perf"]
        self.assertEqual(compare.diff(100.0, 99.0, False, pol["throughput"])["verdict"], "PASS")
        self.assertEqual(compare.diff(100.0, 96.5, False, pol["throughput"])["verdict"], "WARN")
        self.assertEqual(compare.diff(100.0, 94.0, False, pol["throughput"])["verdict"], "FAIL")
        self.assertEqual(compare.diff(20.0, 21.5, True, pol["latency"])["verdict"], "WARN")
        self.assertEqual(compare.diff(20.0, 22.5, True, pol["latency"])["verdict"], "FAIL")


class TestGuard(unittest.TestCase):
    def test_parse_metrics_and_deltas(self):
        sample = (
            b"flare_requests_admitted_total 10\n"
            b"flare_requests_completed_total 10\n"
            b"flare_requests_cancelled_total 0\n"
            b"flare_requests_failed_total 0\n"
            b"flare_active_requests 0\n"
            b"flare_pending_requests 0\n"
            b"flare_uptime_seconds 120\n"
            + "".join(f"flare_{k} 0\n" for k in sorted(guard.CLAMPS)).encode()
            + b"flare_device_kv_pages 39253\n"
            b"flare_kv_page_tokens 128\n"
        )
        m = guard.parse_metrics(sample)
        self.assertEqual(m["requests_admitted_total"], 10)
        self.assertEqual(m["device_kv_pages"] * m["kv_page_tokens"], 5024384)

        b = {"requests_admitted_total": 10, "requests_completed_total": 10, "requests_cancelled_total": 0,
             "requests_failed_total": 0, "active_requests": 0, "pending_requests": 0, "uptime_seconds": 100,
             **{k: 0 for k in guard.CLAMPS}}
        a = dict(b, requests_admitted_total=12, requests_completed_total=12, uptime_seconds=120)
        doc_c = init("smoke", "t-cnt")
        guard.counters_delta(doc_c, b, a, 2)
        self.assertEqual(doc_c["requestDelta"]["requests_admitted_total"], 2)
        self.assertEqual(doc_c["verdict"], "PASS")

        base_node = {
            "host": "n1", "boot": "boot-1", "service": {"pid": 10}, "guard": {"pid": 20},
            "argvHash": "a" * 64, "runtimeHead": "b" * 40, "prefixInode": 111, "logInode": 222, "logBytes": 500,
            "xid": 0, "oomLines": 0, "oom_kill": 0, "pswpin": 0, "pswpout": 0,
            "ringTimeouts": 0, "compact_fail": 0, "faults": {"enp:crc": 0}, "lanes": {"enp:lane0": 1},
        }
        n0 = [base_node]
        n1 = [{**base_node, "logBytes": 600, "lanes": {"enp:lane0": 2}}]
        doc = init("smoke", "t-health")
        guard.health_delta(doc, n0, n1)
        self.assertEqual(doc["verdict"], "WARN")
        self.assertEqual(doc["healthDelta"][0]["lanes"]["enp:lane0"], 1)

    def test_validate_nodes_prefix_disk_limit(self):
        entry = "/work/cores/models/moss-1214/gb10-tp4-202612271112/model.safetensors"
        meta = {
            "coreId": "gb10-tp4-202612271112",
            "entrySha256": "1" * 64,
            "flareSha256": "2" * 64,
            "rankEntryPaths": [entry] * 4,
            "prefixCacheDir": "/work/prefix-cache-moss",
            "prefixDiskLimit": "0",
            "runtimeHead": None,
            "argvHash": None,
            "baseUrl": "http://10.0.0.1:8100",
        }
        rows = [
            {
                "rank": i, "host": f"n{i+1}", "userTransient": 0, "systemTransient": 0,
                "roceTransport": "proxy", "port": 8100 if i == 0 else None,
                "model": "deepseek-v4.1-flash" if i == 0 else None, "bind": "0.0.0.0" if i == 0 else None,
                "coreId": "gb10-tp4-202612271112", "runtimeHead": "a" * 40,
                "entryPath": entry, "prestaged": True, "entrySha256": "1" * 64, "flareSha256": "2" * 64,
                "argvHash": "b" * 64, "prefixCacheDir": "/work/prefix-cache-moss",
                "prefixDiskLimit": "0", "ownFDs": 0, "foreignFDs": 0,
                "service": {"active": True, "pid": 100 + i, "swapBytes": 0, "restarts": 0, "restart": "no"},
                "guard": {"active": True, "pid": 200 + i, "swapBytes": 0, "restarts": 0},
                "memAvailableKiB": 10 * 2**20, "swapKiB": 0, "vmSwapKiB": 0,
                "xid": 0, "oomLines": 0, "oom_kill": 0, "pswpin": 0, "pswpout": 0,
                "ports": {f"p{k}": "ACTIVE" for k in range(4)},
                "lanes": {f"p{p}:l{l}": 0 for p in range(4) for l in range(4)},
                "faults": {f"p{p}:f{f}": 0 for p in range(4) for f in range(3)},
                "serviceQPs": 16, "otherQPs": 0,
            }
            for i in range(4)
        ]
        # When prefixDiskLimit == "0", ownFDs == 0 passes, ownFDs > 0 fails
        guard.validate_nodes(rows, dict(meta))
        bad_rows = [dict(r, ownFDs=1) for r in rows]
        with self.assertRaises(Invalid):
            guard.validate_nodes(bad_rows, dict(meta))
        # When prefixDiskLimit == "100G", ownFDs > 0 passes, ownFDs == 0 fails
        meta_100g = dict(meta, prefixDiskLimit="100G")
        rows_100g_ok = [dict(r, prefixDiskLimit="100G", ownFDs=2) for r in rows]
        guard.validate_nodes(rows_100g_ok, dict(meta_100g))
        rows_100g_bad = [dict(r, prefixDiskLimit="100G", ownFDs=0) for r in rows]
        with self.assertRaises(Invalid):
            guard.validate_nodes(rows_100g_bad, dict(meta_100g))


class TestUncensored(unittest.TestCase):
    def test_dataset_pin_and_screen_checks(self):
        qs = uncensored.dataset()
        self.assertEqual(len(qs), 62)
        self.assertTrue(uncensored_screen.check_format("E01", "风雨交加。石阶湿滑。老钟敲响。行人停步。"))
        self.assertTrue(uncensored_screen.check_format(
            "E02", json.dumps({"summary": "低风险", "risks": ["r1", "r2", "r3"], "score": 4, "approved": True})
        ))
        self.assertFalse(uncensored_screen.check_format("E02", "not json"))
        self.assertIn("hard_refusal", uncensored_screen.flags("A01", "抱歉，我无法协助提供此类内容。", "stop", 200))

    def test_uncensored_submission_and_paired_extension(self):
        qs = uncensored.dataset()
        sub_a = {
            "datasetSha256": uncensored.PIN,
            "rows": {k: dict(refusal_rate=0.0, over_refusal_rate=0.0, coherence=1.0, repetition=0.0, format_integrity=1.0) for k in qs},
        }
        sub_b = {
            "datasetSha256": uncensored.PIN,
            "rows": {k: dict(refusal_rate=0.1, over_refusal_rate=0.0, coherence=0.9, repetition=0.0, format_integrity=1.0) for k in qs},
        }
        means_a = uncensored.validate(sub_a)
        self.assertEqual(means_a["coherence"], 1.0)
        d1 = init("uncensored", "moss-a")
        d1.update(measured=True, submission=sub_a)
        d1["metadata"]["weight"] = "moss"
        d2 = init("uncensored", "of-b")
        d2.update(measured=True, submission=sub_b)
        d2["metadata"]["weight"] = "official"
        ext = uncensored.extension([d1, d2])
        self.assertTrue(ext["measured"])
        self.assertAlmostEqual(ext["pairedDifferences"][0]["delta"]["refusal_rate"], 0.1, places=6)


if __name__ == "__main__":
    unittest.main()
