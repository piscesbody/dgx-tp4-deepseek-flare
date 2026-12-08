#!/usr/bin/env python3
"""DGX-Spark GB10 Hyperflare Upstream Radar for Scheduled Tasks (Pure Python 3 stdlib).

Checks GitHub compare API against deployed-pins.json, filters out unrelated
models/GPUs/chores, fetches commit details ONLY for P0 commits, and supports
state deduplication so scheduled agents stay quiet when no new P0 arrived.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

NOISE_MODELS = re.compile(
    r"\b(qwen\d*\.?\d*|glm\d*\.?\d*|mimo\w*|inkling\d*|sm103|b200|b300|h100|h200|"
    r"tp8|dcp8|pcie|windows|dflash2|gdn_recovery|kda|trellismx|nvlink)\b",
    re.I,
)
RELEVANT_KEYWORDS = re.compile(
    r"\b(gb10|sm121|sm120|b12x|deepseek|ds41|dsa|mla|nvfp4|bf16_gemv|engram|"
    r"roce|hairpin|ring|mtp|speculat|deadlock|oom|vram|uma|memory|tool_choice|"
    r"strict tool|prefill|decode|chunk|cache|steering|ignition)\b",
    re.I,
)
P0_KEYWORDS = re.compile(
    r"\b(perf|deadlock|oom|corrupt|wrong|nan|coherency|fence|sync|warp|tma|race|barrier|smem|"
    r"mbarrier|roce|hairpin|ring|engram|bf16_gemv|nvfp4_decode|dsa|mla|deepseek41|deepseek|gb10|"
    r"sm121|mtp|row.shard|strict tool|tool_choice|subspace steering)\b",
    re.I,
)
CHORE_PREFIX = re.compile(
    r"^(update uv\.lock|test\(|docs\(|chore\(|ci\(|style\(|refactor\(.*test)",
    re.I,
)
REEXPORT_HINT = re.compile(
    r"(flashinfer|b12x/|recipes/deepseek41|ignition/|core format|canonical weight|kernel|gemv|moe|mla|dsa)",
    re.I,
)
SITE_PATCH_FILES = frozenset(
    {
        "helios/src/server/request.rs",
        "helios/src/server/inference.rs",
        "helios/src/engram.rs",
        "helios/src/engram/cache.rs",
        "helios/src/engram/reader.rs",
    }
)


def gh_get(url: str) -> dict:
    headers = {"User-Agent": "dgx-tp4-deepseek-flare-radar", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def classify(repo: str, title: str) -> tuple[str, str]:
    if CHORE_PREFIX.search(title):
        return "P2", "锁文件/测试/文档，无运行收益"
    has_rel = bool(RELEVANT_KEYWORDS.search(title))
    has_other = bool(NOISE_MODELS.search(title))
    if has_other and not has_rel:
        return "P2", "仅涉及其它模型或架构"
    if has_rel and P0_KEYWORDS.search(title):
        if has_other and not re.search(
            r"\b(deepseek|ds41|gb10|sm121|sm120|b12x|roce|engram|mla|dsa)\b", title, re.I
        ):
            return "P1", "跨模型通用改动，建议月度攒批"
        return "P0", "直接命中 GB10/SM121/DeepSeek-V4.1/RoCE/Engram"
    if re.search(r"^(fix|perf|feat)\((helios|flare|ignition|selene|b12x|core)", title, re.I):
        return "P1", "通用运行时/内核改进，可攒批升级"
    return "P2", "一般维护改动"


def fetch_commit_detail(repo: str, sha: str) -> dict:
    try:
        d = gh_get(f"https://api.github.com/repos/{repo}/commits/{sha}")
        msg = d.get("commit", {}).get("message", "")
        files = [f.get("filename", "") for f in d.get("files", [])[:12]]
        return {
            "body_excerpt": msg[:650].strip(),
            "files": files,
            "likely_needs_reexport": bool(
                repo.endswith("flashinfer")
                or repo.endswith("hyperflare-recipes")
                or any(REEXPORT_HINT.search(fn) for fn in files)
            ),
            "touches_site_patch": any(fn in SITE_PATCH_FILES for fn in files),
        }
    except Exception as exc:
        return {
            "body_excerpt": f"(detail fetch failed: {exc})",
            "files": [],
            "likely_needs_reexport": False,
            "touches_site_patch": False,
        }


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="DGX-Spark GB10 Hyperflare Upstream Radar")
    ap.add_argument("--pins", type=Path, default=here / "deployed-pins.example.json")
    ap.add_argument("--state", type=Path, default=None, help="Optional dedup state JSON to mark already-reported P0 SHAs")
    ap.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ap.add_argument("--max-p0-details", type=int, default=12)
    ap.add_argument("--exit-code-on-p0", action="store_true", help="Exit 10 if new P0 commits exist")
    args = ap.parse_args()

    pins_doc = json.loads(args.pins.read_text(encoding="utf-8"))
    deployed: dict[str, str] = pins_doc["deployed_commits"]

    seen_p0: set[str] = set()
    if args.state and args.state.is_file():
        try:
            seen_p0 = set(json.loads(args.state.read_text(encoding="utf-8")).get("reported_p0_shas", []))
        except Exception:
            seen_p0 = set()

    p0_new, p0_seen, p1_all, p2_all = [], [], [], []
    repo_summaries = {}

    for repo, base in deployed.items():
        try:
            data = gh_get(f"https://api.github.com/repos/{repo}/compare/{base}...main")
        except urllib.error.HTTPError as exc:
            print(f"ERROR fetching {repo}: HTTP {exc.code} {exc.reason}", file=sys.stderr)
            return 2
        commits = data.get("commits", [])
        head = commits[-1]["sha"][:12] if commits else base[:12]
        repo_summaries[repo] = {"base": base[:12], "head": head, "ahead_by": data.get("ahead_by", 0)}
        for c in commits:
            sha = c["sha"][:12]
            title = c["commit"]["message"].splitlines()[0].strip()
            date = c["commit"]["committer"]["date"]
            tier, reason = classify(repo, title)
            entry = {
                "repo": repo,
                "short_repo": repo.split("/")[-1],
                "sha": sha,
                "date": date,
                "title": title,
                "tier": tier,
                "reason": reason,
            }
            if tier == "P0":
                if sha in seen_p0:
                    p0_seen.append(entry)
                else:
                    p0_new.append(entry)
            elif tier == "P1":
                p1_all.append(entry)
            else:
                p2_all.append(entry)

    for entry in p0_new[: args.max_p0_details]:
        entry["detail"] = fetch_commit_detail(entry["repo"], entry["sha"])

    if p0_new:
        verdict = "UPGRADE_RECOMMENDED"
        verdict_cn = f"🔴 发现 {len(p0_new)} 条新的 P0 实质相关提交，建议评估是否安排升级窗口。"
    elif len(p1_all) >= 12:
        verdict = "BATCH_OPTIONAL"
        verdict_cn = f"🟡 无新增 P0，但已累积 {len(p1_all)} 条 P1 通用改进，可择机做一次月度同步。"
    else:
        verdict = "STAY_PUT"
        verdict_cn = "🟢 无需折腾：无新增 P0 性能/稳定性红利，当前部署仍是本机最佳状态，零性能损失。"

    out = {
        "checked_at": datetime.now().astimezone().isoformat(),
        "cluster_profile": pins_doc.get("cluster_profile", {}),
        "repos": repo_summaries,
        "counts": {
            "p0_new": len(p0_new),
            "p0_already_reported": len(p0_seen),
            "p1": len(p1_all),
            "p2_filtered": len(p2_all),
        },
        "verdict": verdict,
        "verdict_cn": verdict_cn,
        "p0_new": p0_new,
        "p1_sample": p1_all[-10:],
    }

    if args.state:
        args.state.parent.mkdir(parents=True, exist_ok=True)
        merged = sorted(seen_p0 | {e["sha"] for e in p0_new})
        args.state.write_text(
            json.dumps({"updated_at": out["checked_at"], "reported_p0_shas": merged}, indent=2) + "\n",
            encoding="utf-8",
        )

    if args.format == "json":
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"# DGX-Spark GB10 Hyperflare 上游雷达 ({out['checked_at'][:16]})")
        print(f"- **状态结论**：{verdict_cn}")
        print(
            f"- **提交统计**：新增 P0=`{len(p0_new)}` | 历史已报 P0=`{len(p0_seen)}` | P1 攒批=`{len(p1_all)}` | P2 噪音已过滤=`{len(p2_all)}`"
        )
        for repo, info in repo_summaries.items():
            print(f"- `{repo}`: `{info['base']}` → `{info['head']}` (领先 {info['ahead_by']} 提交)")
        if p0_new:
            print("\n## 🔴 新增 P0 提交详情")
            for e in p0_new:
                det = e.get("detail", {})
                reexp = "需重导出核心" if det.get("likely_needs_reexport") else "仅需重编 flare 二进制"
                patch_note = " ⚠️触及本地补丁文件" if det.get("touches_site_patch") else ""
                print(f"- **`[{e['short_repo']}@{e['sha']}]`** ({e['date'][:10]}, {reexp}{patch_note}): {e['title']}")
                if det.get("body_excerpt"):
                    snippet = det["body_excerpt"].replace("\n", " ")[:260]
                    print(f"  - 摘要：{snippet}")
        if p1_all:
            print(f"\n## 🟡 最近 P1 通用改进（共 {len(p1_all)} 条，展示最近 {min(8, len(p1_all))} 条）")
            for e in p1_all[-8:]:
                print(f"- `[{e['short_repo']}@{e['sha']}]` {e['title']}")

    return 10 if (args.exit_code_on_p0 and p0_new) else 0


if __name__ == "__main__":
    raise SystemExit(main())
