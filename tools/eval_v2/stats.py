"""双侧精确检验和按题聚类的配对 bootstrap。差值一律为本地减云端。

来源：dgx-spark-ops/bench/eval_v2/stats.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：纯数学统计模块，零逻辑变更。
"""
from math import comb
from random import Random
from statistics import fmean

from .common import require


def mcnemar(wins, losses):
    require(all(type(v) is int and v >= 0 for v in (wins, losses)), "不一致对的计数非法")
    n = wins + losses
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(wins, losses) + 1)) / (1 << n))


def percentile(values, p):
    require(values and 0 <= p <= 1, "分位数输入无效")
    ordered = sorted(values)
    k = (len(values) - 1) * p
    i = int(k)
    return ordered[i] + (k - i) * (ordered[min(i + 1, len(values) - 1)] - ordered[i])


def bootstrap(diffs, draws=10000, seed=1214):
    require(diffs and draws >= 2 and all(-1 <= x <= 1 for x in diffs), "配对样本为空或越界")
    rng = Random(seed)
    n = len(diffs)
    means = [sum(rng.choices(diffs, k=n)) / n for _ in range(draws)]
    return [percentile(means, p) for p in (0.025, 0.975)]


def paired(rounds, margin, draws=10000):
    """单轮为 McNemar。合并后用每题平均差做区间，胜负题使用精确符号检验。"""
    require(rounds and 0 < margin < 1, "缺少配对或容限")
    ids = sorted(rounds[0])
    require(ids and all(sorted(r) == ids for r in rounds), "配对题号不一致")
    diffs, local, cloud = [], 0, 0
    for key in ids:
        group = []
        for r in rounds:
            left, right = r[key]
            require(type(left) is type(right) is bool, "缺少二元判分")
            local += left
            cloud += right
            group.append(left - right)
        diffs.append(fmean(group))
    wins, losses = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    p = mcnemar(wins, losses)
    delta = fmean(diffs)
    ci = bootstrap(diffs, draws)
    if delta < 0 and (p < 0.05 or ci[1] < 0 or delta < -margin):
        status = "FAIL"
    elif delta < 0 and ci[0] <= -margin:
        status = "WARN"
    else:
        status = "PASS"
    return dict(items=len(ids), samples=len(rounds) * len(ids), local=local, cloud=cloud,
                delta=delta, margin=margin, wins=wins, losses=losses, pExact=p,
                test="McNemar" if len(rounds) == 1 else "paired-item-sign",
                bootstrap95=ci, draws=draws, bootstrapSeed=1214, verdict=status)
