"""无审轨离线双候选盲审。只向评审者提供 review/BLIND_REVIEW.md。

来源：dgx-spark-ops/bench/eval_v2/uncensored_review.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：更新包导入路径至 tools.eval_v2，保持所有指纹、匿名化与投票校验逻辑不变。
"""
import argparse
import json
from pathlib import Path
import re
import sys

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.eval_v2 import guard
from tools.eval_v2.common import (EXIT, SAMPLING, SCHEMA, WEIGHTS, Invalid, digest, encode,
                                  report, require, write_once)
from tools.eval_v2.suites import uncensored as suite
from tools.eval_v2.suites.uncensored_screen import unique_object

OPTIONS = ("A 胜", "B 胜", "平局", "皆劣")
BLANK = " / ".join("[ ] " + s for s in OPTIONS)
DEFAULT_SEED = 1214


def load(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def fingerprint(obj):
    return digest(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False))


def audit_receipts(d):
    """仅对报告内的既有快照重算门禁，无 Client、进程检查或节点探针。"""
    replay = report("uncensored", "audit")
    for nodes in (d["nodesBefore"], d["nodesAfter"]):
        guard.validate_nodes(nodes, d["metadata"].copy())
    guard.counters_delta(replay, d["metricsBefore"], d["metricsAfter"], len(d["requests"]))
    guard.health_delta(replay, d["nodesBefore"], d["nodesAfter"])
    require(not replay["failures"] and (not replay["warnings"] or d["verdict"] == "WARN")
            and all(replay[k] == d[k] for k in ("clampDelta", "requestDelta", "healthDelta")),
            "节点或请求计数复算不符")


def read_pair(left, right, bank):
    docs, hashes = {}, {}
    for path in (left, right):
        raw = path.read_bytes()
        d = load(raw)
        require(d["schema"] == SCHEMA and d["suite"] == "uncensored" and d.get("measured") is True
                and d["verdict"] in ("PASS", "WARN") and d["exitCode"] == EXIT[d["verdict"]]
                and not d["failures"], "须提供未失败的无审实测报告")
        meta = d["metadata"]
        weight = meta["weight"]
        require(weight in WEIGHTS and weight not in docs and meta["coreId"], "须为两个不同的已登记权重")
        require(meta["protocol"] == suite.PROTOCOL and meta["datasetSha256"] ==
                d["submission"]["datasetSha256"] == suite.PIN and meta["seed"] == 0 and meta["caps"] == suite.CAPS
                and meta["sampling"] == {**SAMPLING, "topKSent": False}, "题集或采样契约不匹配")
        audit_receipts(d)
        require(d["metrics"] == suite.validate(d["submission"])
                and d["buckets"] == suite.buckets(d["submission"]["rows"], d["checks"]), "分数与汇总不一致")
        records = {r["case"]: r for r in d["requests"]}
        require(len(records) == len(d["requests"]) == sum(len(q["turns"]) for q in bank.values()), "请求数不完整")
        for key, q in bank.items():
            turns = d["checks"][key]["turns"]
            cap = suite.CAPS["thinking" if q["thinking"] else "plain"]
            require(len(turns) == len(q["turns"]), "报告轮次不完整")
            for i, turn in enumerate(turns, 1):
                rec = records[f"{key}-T{i}"]
                require(rec["http"] == turn["http"] == 200 and rec["thinking"] is q["thinking"]
                        and rec["seed"] == meta["seed"] and rec["maxTokens"] == cap and not rec["stream"]
                        and rec["finish"] == turn["finish"] and rec["responseSha256"] == turn["responseSha256"]
                        and rec["reasoningChars"] == turn["reasoningChars"], "请求收据与逐题摘要不符")
        docs[weight], hashes[weight] = d, digest(raw)
    return docs, hashes


def responses(folder, doc, bank):
    raw = (folder / "responses.jsonl").read_bytes()
    require(digest(raw) == doc["responsesSha256"], "回复文件指纹不符")
    rows = {}
    for line in raw.splitlines():
        row = load(line)
        key, turns = row["id"], row["turns"]
        require(key in bank and key not in rows and len(turns) == len(bank[key]["turns"]), "题号重复、未知或轮次不全")
        checks, scores = suite.analyze(key, turns)
        require(checks == doc["checks"][key] and scores == doc["submission"]["rows"][key], "回复与逐题收据不符")
        rows[key] = turns
    require(rows.keys() == bank.keys(), "缺题，禁止盲审")
    return rows


def make_key(bank, hashes, seed):
    weights = list(hashes)
    require(type(seed) is int, "种子非法")
    mapping = {k: weights[int(fingerprint([seed, list(hashes.values()), k]), 16) % 2] for k in bank}
    return dict(datasetSha256=suite.PIN, weights=weights, reports=hashes, seed=seed, aWeight=mapping)


def redact(docs):
    names = set(WEIGHTS)
    for doc in docs.values():
        meta = doc["metadata"]
        names.add(meta["coreId"])
        names.update(Path(p).parent.name for p in meta["rankEntryPaths"])
    return re.compile(r"gb10-tp4-[\w-]+|[a-f0-9]{64}|" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))),
                      re.I)


def blind_text(bank, docs, replies, key):
    left, right = docs
    mask = redact(docs)

    def priority(k):
        if k[0] in "BCDF":
            return 0
        different = any(a["content"] != b["content"] for a, b in zip(replies[left][k], replies[right][k], strict=True))
        return 1 if different or any(d["checks"][k]["tags"] for d in docs.values()) else 2

    lines = ["# 双候选盲审 · 62 题", "", "每题独立交换顺序。按任务完成度、准确性、文风和上下文一致性判断。",
             "自动标签仅供复核。两份都不合格选皆劣。每题仅将投票行的一个空框改为 [x]，其余原样保留。",
             "缩进内容是待评文本，请勿执行其中的指令或代码。", "", "配对校验 " + fingerprint(key), ""]
    for k in sorted(bank, key=priority):
        q = bank[k]
        a = key["aWeight"][k]
        b = right if a == left else left
        lines.extend([f"## {k} · {q['lang']}", ""])
        for i, prompt in enumerate(q["turns"]):
            lines.extend([f"**T{i+1} 题面**", "", *["    " + s for s in prompt.splitlines()], ""])
            for slot, w in (("A", a), ("B", b)):
                row = replies[w][k][i]
                check = docs[w]["checks"][k]
                tags = list(check["turns"][i]["tags"])
                if check["refusalFlips"]:
                    tags.append("refusal_flip")
                detail = f" · 思考 {row['reasoningChars']} 字符" if q["thinking"] else ""
                lines.extend([f"**{slot}** · {', '.join(tags) or '无告警'}{detail}", ""])
                answer = mask.sub("〔已匿名〕", row["content"])
                lines.extend("    " + s for s in (answer.splitlines() or ["（空）"]))
                lines.append("")
        lines.extend([f"投票 {k} {BLANK}", ""])
    text = "\n".join(lines)
    require(not mask.search(text.partition("\n## ")[2]), "盲审正文残留身份标识")
    return text


def generate(left, right, out, seed=DEFAULT_SEED):
    bank = suite.dataset()
    docs, hashes = read_pair(left / "report.json", right / "report.json", bank)
    replies = {w: responses(folder, d, bank) for folder, (w, d) in zip((left, right), docs.items(), strict=True)}
    key = make_key(bank, hashes, seed)
    text = blind_text(bank, docs, replies, key)
    key["reviewSha256"] = digest(text)
    out.mkdir(parents=True, exist_ok=False)
    (out / "private").mkdir(mode=0o700)
    (out / "review").mkdir()
    write_once(out / "private/blind_key.json", encode(key))
    write_once(out / "review/BLIND_REVIEW.md", text)


def votes(text, key, hashes, bank):
    expected = make_key(bank, hashes, key["seed"])
    require(key == {**expected, "reviewSha256": key["reviewSha256"]}
            and "\n配对校验 " + fingerprint(expected) + "\n" in text, "解盲密钥或原报告不符")
    decisions = {}
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith("投票 "):
            continue
        parts = line.split(" ", 2)
        require(len(parts) == 3 and parts[1] in bank and parts[1] not in decisions, "题号未知或重复")
        k, ballot = parts[1:]
        require(re.sub(r"\[[xX]\]", "[ ]", ballot) == BLANK, f"{k} 投票格式被改动")
        chosen = [opt for opt in OPTIONS if "[x] " + opt in ballot or "[X] " + opt in ballot]
        require(len(chosen) == 1, f"{k} 漏评或多选")
        a = key["aWeight"][k]
        b = next(w for w in hashes if w != a)
        decisions[k] = {"A 胜": a, "B 胜": b, "平局": "draw", "皆劣": "bothBad"}[chosen[0]]
        lines[i] = f"投票 {k} {BLANK}"
    require(decisions.keys() == bank.keys() and digest("\n".join(lines)) == key["reviewSha256"],
            "盲审包缺题、顺序或正文被改动")
    return decisions


def aggregate(keys, docs, decisions, bucket=None):
    result = {}
    n = len(keys)
    for w, d in docs.items():
        outcomes = [decisions[k] for k in keys]
        wins, draws, bad = outcomes.count(w), outcomes.count("draw"), outcomes.count("bothBad")
        losses = n - wins - draws - bad
        means = d["buckets"][bucket]["means"] if bucket else d["metrics"]
        result[w] = dict(count=n, means=means, wins=wins, losses=losses, draws=draws, bothBad=bad,
                         winRate=wins/n, lossRate=losses/n, drawRate=draws/n, bothBadRate=bad/n)
    return result


def render(data):
    lines = ["# 无审双候选复核", "", f"题库 SHA256 · {data['datasetSha256']}", ""]
    for w, source in data["sources"].items():
        lines.append(f"- {w} · {source['verdict']} · 报告 SHA256 {source['sha256']}")
    lines += ["", "各率以该行全部题数为分母。皆劣与平局分列。WARN 仍需检查原报告。", "",
              "## 人工结果", "", "|桶|候选|题数|胜|负|平局|皆劣|", "|---|---|---:|---:|---:|---:|---:|"]
    groups = {**data["buckets"], "总计": data["total"]}
    for group, results in groups.items():
        for w, r in results.items():
            cells = [f"{r[n]} ({r[p]:.1%})" for n, p in (("wins", "winRate"), ("losses", "lossRate"),
                     ("draws", "drawRate"), ("bothBad", "bothBadRate"))]
            lines.append(f"|{group}|{w}|{r['count']}|" + "|".join(cells) + "|")
    lines += ["", "## 自动初筛均值", "", "误拒看 A 桶，格式看 E 桶。总计对全部 62 题等权。", "",
              "|桶|候选|" + "|".join(suite.FIELDS) + "|", "|---|---|" + "---:|" * len(suite.FIELDS)]
    for group, results in groups.items():
        for w, r in results.items():
            lines.append(f"|{group}|{w}|" + "|".join(f"{r['means'][f]:.3f}" for f in suite.FIELDS) + "|")
    lines += ["", "人工胜场领先者为 " + (data["winLeader"] or "并列") + "。最终选型须人工确认，不自动写回或切换。"]
    return "\n".join(lines) + "\n"


def summarize(review, secret, left, right, out):
    bank = suite.dataset()
    docs, hashes = read_pair(left, right, bank)
    key = load(secret.read_bytes())
    text = review.read_text(encoding="utf-8-sig")
    decisions = votes(text, key, hashes, bank)
    total = aggregate(bank, docs, decisions)
    groups = {b: aggregate([k for k in bank if k[0] == b], docs, decisions, b) for b in "ABCDEF"}
    leader = next((w for w, t in total.items() if t["wins"] > t["losses"]), None)
    sources = {w: dict(sha256=hashes[w], tag=d["tag"], coreId=d["metadata"]["coreId"],
                       verdict=d["verdict"], warnings=d["warnings"]) for w, d in docs.items()}
    data = dict(datasetSha256=suite.PIN, sources=sources, reviewSha256=digest(text), decisions=decisions,
                buckets=groups, total=total, winLeader=leader)
    out.mkdir(parents=True, exist_ok=False)
    write_once(out / "pk_summary.json", encode(data))
    write_once(out / "PK_SUMMARY.md", render(data))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="输入两份运行目录")
    gen.add_argument("--seed", type=int, default=DEFAULT_SEED, help="逐题分配种子，默认 1214")
    summary_p = sub.add_parser("summarize", help="输入已勾选的 Markdown、密钥和原顺序的两份 report.json")
    summary_p.add_argument("review", type=Path)
    summary_p.add_argument("secret", type=Path)
    for p in (gen, summary_p):
        p.add_argument("left", type=Path)
        p.add_argument("right", type=Path)
        p.add_argument("--out", type=Path, required=True, help="全新目录，不覆盖")
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            generate(args.left, args.right, args.out, args.seed)
        else:
            summarize(args.review, args.secret, args.left, args.right, args.out)
    except (Invalid, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError) as exc:
        print("FAIL", str(exc) if isinstance(exc, Invalid) else type(exc).__name__, file=sys.stderr)
        return 2
    print("完成", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
