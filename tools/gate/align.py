#!/usr/bin/env python3
"""align.py v2 —— 对齐判定（2026-10-31 W1 窗，TODOLIST-V6 P0-1）。

v1 判据的失效证据（P0B-GSM8K-PAIRED-GATE.md）：
  同一 v0.26 两次跑 marker 474/480（Δ−7 FAIL / Δ−1 PASS），配对 p=0.26；
  同一 v0.23 隔一天 486/476（ALIGNED / NOT ALIGNED），配对 p=0.66。
  「marker 总数差 ≤3」是 0.6σ 门限，误杀 >50% —— 测的是抽样运气，不是质量。

v2 判据：
  qeval / needle：不动（temp=0 硬判据，六版全过）。
  GSM8K：
    主判 = 逐题配对 McNemar（精确二项双侧），p ≥ 0.05 判与官方基线无显著差异；
    辅判 = 逐题一致率 ≥ 0.930（防"整体漂移但两侧恰好对称"的病态解）；
    重复臂 = 必须提供同版本第二次跑（--gsm8k-repeat），其配对 p 作为当次零分布，
             若 repeat 臂自身 p < 0.05，说明当天测量系统不稳定，判决 = UNSTABLE。
  退出码：0=ALIGNED 1=NOT-ALIGNED 2=INPUT_INVALID 3=UNSTABLE（重复臂自检失败）。

用法（run-gate.sh v2 会自动带 --gsm8k-repeat）：
  python3 align.py --qeval X.json --gsm8k Y.raw.jsonl --gsm8k-repeat Y2.raw.jsonl \
      --needle Z.json [--baseline DIR] [--json-out OUT.json]
"""
import argparse, json, math, os, sys

BASE_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "baseline")

THRESH = {
    "gsm8k_min_agree": 0.930,      # 逐题一致率下限（沿用 v1，防对称漂移）
    "gsm8k_p_alpha": 0.05,         # McNemar 显著性水平
    "qeval_min_agree": 0.933,
    "qeval_max_total_delta": 2,
}


class InputInvalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InputInvalid(message)


def load_json(path):
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    require(isinstance(doc, dict), f"{path}: expected JSON object")
    return doc


def load_jsonl_by_i(path):
    m = {}
    with open(path, encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError as exc:
                raise InputInvalid(f"{path}:{lineno}: invalid JSON: {exc.msg}") from exc
            where = f"{path}:{lineno}"
            require(isinstance(r, dict), f"{where}: expected question object")
            require(type(r.get("i")) is int and r["i"] >= 0, f"{where}: invalid question id")
            require(r["i"] not in m, f"{where}: duplicate question id {r['i']}")
            require("err" in r and r["err"] in (None, ""),
                    f"{where}: request error or missing request status")
            require(type(r.get("ct")) is int and r["ct"] > 0,
                    f"{where}: ct must be a positive integer from a valid response")
            require(type(r.get("gold")) is int, f"{where}: gold must be integer")
            require("pred_marker" in r and (r["pred_marker"] is None or type(r["pred_marker"]) is int),
                    f"{where}: pred_marker must be integer or null")
            require(type(r.get("ok_content")) is bool and type(r.get("ok_marker")) is bool,
                    f"{where}: ok_content/ok_marker must be boolean")
            require(r["ok_marker"] == (r["pred_marker"] is not None and r["pred_marker"] == r["gold"]),
                    f"{where}: ok_marker contradicts marker/gold")
            m[r["i"]] = r
    require(len(m) == 500, f"{path}: expected 500 unique questions, got {len(m)}")
    return m


def binom_two_sided(b, c):
    """精确二项双侧检验（H0: p=0.5），b+c 次试验。与 gsm8k-paired.py 逐位一致。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def mcnemar(a_rows, b_rows, field="ok_marker"):
    ids = sorted(set(a_rows) & set(b_rows))
    require(len(ids) == 500, f"mcnemar: common questions = {len(ids)}, want 500")
    both_ok = both_bad = a_only = b_only = 0
    for i in ids:
        x = bool(a_rows[i].get(field))
        y = bool(b_rows[i].get(field))
        if x and y:
            both_ok += 1
        elif not x and not y:
            both_bad += 1
        elif x:
            a_only += 1
        else:
            b_only += 1
    n = len(ids)
    return {
        "n": n,
        "both_ok": both_ok, "both_bad": both_bad,
        "a_only": a_only, "b_only": b_only,
        "agree": both_ok + both_bad,
        "agree_rate": (both_ok + both_bad) / n if n else None,
        "a_ok": both_ok + a_only, "b_ok": both_ok + b_only,
        "delta": a_only - b_only if n else None,
        "delta_acc": ((a_only - b_only) / n) if n else None,
        "discordant": a_only + b_only,
        "p_mcnemar": binom_two_sided(a_only, b_only),
    }


def check_gsm8k(local_path, base_path, repeat_path):
    require(bool(repeat_path), 'GSM8K: 必须提供 --gsm8k-repeat 同版本重复臂')
    # Reject aliases/hardlinks, not equal bytes from two independently recorded runs.
    # Distinct files alone do not prove independent execution; verify run receipts externally.
    require(not os.path.samefile(local_path, repeat_path),
            'GSM8K: 主臂和重复臂不能是同一文件（含路径别名）')
    loc = load_jsonl_by_i(local_path)
    bas = load_jsonl_by_i(base_path)
    require(set(loc) == set(bas), "GSM8K: local/baseline question id sets differ")
    for i in bas:
        require(loc[i]["gold"] == bas[i]["gold"], f"GSM8K: question {i} gold differs")
    vs_base = mcnemar(loc, bas)
    ok_main = (vs_base["p_mcnemar"] >= THRESH["gsm8k_p_alpha"]
               and vs_base["agree_rate"] >= THRESH["gsm8k_min_agree"])

    # 重复臂：同版本第二次跑，两两配对（重复 vs 官方、主跑 vs 重复）构成当次零分布
    rep = load_jsonl_by_i(repeat_path)
    require(set(rep) == set(bas), "GSM8K: repeat/baseline question id sets differ")
    for i in bas:
        require(rep[i]["gold"] == bas[i]["gold"], f"GSM8K: repeat question {i} gold differs")
    repeat = {"vs_base": mcnemar(rep, bas), "vs_main": mcnemar(loc, rep)}
    # 零分布自检：同版本主跑 vs 重复若显著分裂，当天测量系统不稳定
    unstable = repeat["vs_main"]["p_mcnemar"] < THRESH["gsm8k_p_alpha"]

    return {"ok": bool(ok_main and not unstable), "main": vs_base, "repeat": repeat,
            "unstable": unstable, "no_repeat": False,
            "threshold": {"min_agree": THRESH["gsm8k_min_agree"],
                          "p_alpha": THRESH["gsm8k_p_alpha"]}}


def load_qeval(path):
    rows = load_json(path).get("results")
    require(isinstance(rows, list), f"{path}: results must be a list")
    tasks = {}
    for r in rows:
        require(isinstance(r, dict), f"{path}: expected task object")
        require(isinstance(r.get("id"), str) and r["id"].strip(), f"{path}: invalid task id")
        require(r["id"] not in tasks, f"{path}: duplicate task id {r['id']}")
        require(isinstance(r.get("category"), str) and r["category"].strip(),
                f"{path}: task {r['id']} missing category")
        require(type(r.get("pass")) is bool, f"{path}: task {r['id']} pass must be boolean")
        why = r.get("why", "")
        require(isinstance(why, str) and not why.lstrip().lower().startswith("request failed"),
                f"{path}: task {r['id']} has a request failure, not a model result")
        require(r.get("err") in (None, "") and r.get("error") in (None, ""),
                f"{path}: task {r['id']} has a request error")
        tasks[r["id"]] = r
    require(len(tasks) == 75, f"{path}: expected 75 unique tasks, got {len(tasks)}")
    return tasks


def check_qeval(local_path, base_path):
    loc, bas = load_qeval(local_path), load_qeval(base_path)
    require(set(loc) == set(bas), "qeval: local/baseline task id sets differ")
    common = sorted(loc)
    for i in common:
        require(loc[i]["category"] == bas[i]["category"], f"qeval: task {i} category differs")
    lo = {i: loc[i]["pass"] for i in common}
    ba = {i: bas[i]["pass"] for i in common}
    agree = sum(1 for i in common if lo[i] == ba[i])
    rate = agree / len(common)
    loc_ok, bas_ok = sum(lo[i] for i in common), sum(ba[i] for i in common)
    delta = loc_ok - bas_ok
    ok = rate >= THRESH["qeval_min_agree"] and abs(delta) <= THRESH["qeval_max_total_delta"]
    return {"ok": ok, "n": len(common), "agree": agree, "agree_rate": round(rate, 4),
            "local_pass": loc_ok, "baseline_pass": bas_ok, "delta": delta,
            "local_fail_ids": sorted(i for i in common if not lo[i]),
            "baseline_fail_ids": sorted(i for i in common if not ba[i]),
            "threshold": {"min_agree": THRESH["qeval_min_agree"],
                          "max_total_delta": THRESH["qeval_max_total_delta"]}}


def load_needle(path):
    doc = load_json(path)
    require(isinstance(doc.get("seed"), str) and doc["seed"].strip(), f"{path}: missing seed")
    require(isinstance(doc.get("form"), str) and doc["form"].strip(), f"{path}: missing form")
    require(type(doc.get("form_limit")) is int and doc["form_limit"] > 0, f"{path}: invalid form_limit")
    require(isinstance(doc.get("rows"), list) and doc["rows"], f"{path}: rows must be nonempty list")
    rows = {}
    for r in doc["rows"]:
        require(isinstance(r, dict), f"{path}: expected needle row object")
        target = r.get("target_tokens")
        require(type(target) is int and 0 < target <= doc["form_limit"], f"{path}: invalid target_tokens")
        require(target not in rows, f"{path}: duplicate target_tokens {target}")
        magic = r.get("magic")
        require(isinstance(magic, str) and len(magic) == 8
                and all(c in "0123456789abcdefABCDEF" for c in magic),
                f"{path}: target {target} missing or invalid magic")
        require(type(r.get("prompt_tokens")) is int and r["prompt_tokens"] > 0,
                f"{path}: target {target} prompt_tokens must be positive integer")
        require(type(r.get("pass")) is bool and r.get("status") in ("PASS", "FAIL", "SKIP"),
                f"{path}: target {target} invalid pass/status")
        require(r["pass"] == (r["status"] == "PASS"), f"{path}: target {target} pass/status contradict")
        rows[target] = r
    return doc, rows


def check_needle(local_path, base_path):
    local, lr = load_needle(local_path)
    baseline, br = load_needle(base_path)
    require(local["form"] == baseline["form"] and local["form_limit"] == baseline["form_limit"],
            "needle: local/baseline form configuration differs")
    require(local["seed"] == baseline["seed"], "needle: local/baseline seed differs")
    require(set(lr) == set(br), "needle: local/baseline target_tokens sets differ")
    rows = []
    for target in sorted(lr):
        a, b = lr[target], br[target]
        require(a["magic"] == b["magic"], f"needle: target {target} magic differs")
        same_tok = a["prompt_tokens"] == b["prompt_tokens"]
        pas = a["pass"] is True and b["pass"] is True
        rows.append({"target": a.get("target_tokens"), "local": a.get("status"),
                     "baseline": b.get("status"), "local_ptok": a.get("prompt_tokens"),
                     "baseline_ptok": b.get("prompt_tokens"),
                     "same_prompt_tokens": same_tok, "same_verdict": a["pass"] == b["pass"],
                     "both_pass": pas,
                     "ok": same_tok and pas})
    return {"ok": all(r["ok"] for r in rows), "rows": rows}


def fmt_gsm8k(g):
    if "error" in g:
        return f"GSM8K    INPUT_INVALID  {g['error']}"
    m = g["main"]
    line = (f"GSM8K    配对 McNemar p={m['p_mcnemar']:.4f} (门 ≥{g['threshold']['p_alpha']})  "
            f"不一致 {m['discordant']} (仅本地对 {m['a_only']} / 仅官方对 {m['b_only']})  "
            f"marker {m['a_ok']} vs {m['b_ok']} (Δ{m['delta']:+d})  "
            f"一致率 {m['agree_rate']:.1%} (门 ≥{g['threshold']['min_agree']:.1%})  ")
    r = g["repeat"]
    line += (f"\n         重复臂: 主vs重复 p={r['vs_main']['p_mcnemar']:.4f} "
             f"(Δmarker {r['vs_main']['delta']:+d})  重复vs官方 p={r['vs_base']['p_mcnemar']:.4f}"
             + ("  ⟂ 零分布正常" if not g["unstable"] else "  ⚠ 零分布分裂=UNSTABLE"))
    return line + f"  {'PASS' if g['ok'] else 'FAIL'}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qeval", required=True)
    ap.add_argument("--gsm8k", required=True)
    ap.add_argument("--gsm8k-repeat", default=None,
                    help="必须提供同版本第二次 GSM8K 跑；缺省判 INPUT_INVALID")
    ap.add_argument("--needle", required=True)
    ap.add_argument("--baseline", default=BASE_DEFAULT)
    ap.add_argument("--json-out")
    a = ap.parse_args()

    out = {"gate_version": 2, "baseline_dir": a.baseline, "gates": {}}
    for name, check, path, base_name, extra in (
        ("gsm8k", check_gsm8k, a.gsm8k, "gsm8k-official.raw.jsonl", a.gsm8k_repeat),
        ("qeval", check_qeval, a.qeval, "qeval-official.json", None),
        ("needle", check_needle, a.needle, "needle600k-official.json", None),
    ):
        try:
            out["gates"][name] = check(path, os.path.join(a.baseline, base_name)) \
                if name != "gsm8k" else check(path, os.path.join(a.baseline, base_name), extra)
        except (InputInvalid, OSError, UnicodeError, json.JSONDecodeError) as exc:
            out["gates"][name] = {"ok": False, "error_type": "INPUT_INVALID", "error": str(exc)}
    out["input_valid"] = not any("error" in g for g in out["gates"].values())
    gsm = out["gates"].get("gsm8k", {})
    out["unstable"] = bool(gsm.get("unstable"))
    out["aligned"] = (out["input_valid"]
                      and all(g.get("ok") for g in out["gates"].values())
                      and not out["unstable"])

    print("=" * 62)
    g = out["gates"]["gsm8k"]
    print(fmt_gsm8k(g) if "error" not in g else f"GSM8K    INPUT_INVALID  {g['error']}")
    q = out["gates"]["qeval"]
    if "error" in q:
        print("qeval    INPUT_INVALID ", q["error"])
    else:
        print(f"qeval    逐题一致 {q['agree']}/{q['n']} = {q['agree_rate']:.1%} "
              f"(门 ≥{q['threshold']['min_agree']:.1%})   通过 {q['local_pass']} vs "
              f"{q['baseline_pass']} (Δ{q['delta']:+d}, 门 |Δ|≤{q['threshold']['max_total_delta']})  "
              f"{'PASS' if q['ok'] else 'FAIL'}")
        if q["local_fail_ids"] != q["baseline_fail_ids"]:
            print(f"         注意：失败集合不同\n           本地 {q['local_fail_ids']}\n           官方 {q['baseline_fail_ids']}")
    n = out["gates"]["needle"]
    if "error" in n:
        print("needle   INPUT_INVALID ", n["error"])
    else:
        for r in n["rows"]:
            print(f"needle   {r['target']}  本地 {r['local']} / 官方 {r['baseline']}  "
                  f"prompt_tokens {r['local_ptok']} vs {r['baseline_ptok']} "
                  f"{'一致' if r['same_prompt_tokens'] else '不一致'}  {'PASS' if r['ok'] else 'FAIL'}")
    print("=" * 62)
    verdict = ("INPUT_INVALID，见上" if not out["input_valid"] else
               "⚠ UNSTABLE（重复臂自检失败，当天测量不可判" if out["unstable"] else
               "✅ 与官方云对齐" if out["aligned"] else "❌ 未对齐，见上")
    print("判定：", verdict)

    if a.json_out:
        os.makedirs(os.path.dirname(a.json_out) or ".", exist_ok=True)
        json.dump(out, open(a.json_out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("写出", a.json_out)
    return 2 if not out["input_valid"] else 3 if out["unstable"] else 0 if out["aligned"] else 1


if __name__ == "__main__":
    sys.exit(main())
