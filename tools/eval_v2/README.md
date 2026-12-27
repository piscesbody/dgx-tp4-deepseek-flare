# Eval v2 与 sparkDash 评测体系使用指南

> 来源：脱敏改编自 `dgx-spark-ops/bench/README.md @ a77afb4 (v2.7.0)`。

本目录提供 `v2.7.0` 正式工程评测门禁 **Eval v2**（`tools/eval_v2/run_eval.py`），并与社区横向对榜工具 **sparkDash**（`tools/sparkdash/sparkdash_bench.py`）形成互补；仓库原有 `tools/gate/run-gate-v2.sh` 保留为只读兼容量具（口径、阈值与 0/1/2/3 退出码不动）。

所有在线命令一律通过 `site/site.env`（`tools/lib/site.py`）读取节点与端口配置，**永不自动切换权重、重启服务或调用付费云端 API**。

## 1. 双轨工程门禁（Eval v2）

| 轨道 | 适用场景 | 入口与流程 |
|---|---|---|
| **框架与配方轨（Official）** | 升级 Hyperflare、合入补丁、调整导出参数 | 依次运行 `L0 smoke → L1 quality → L2 agent-soak → L3 perf → L4 compare`，对照内置冻结官方 1214 云双轮基线与 `v2.7-official` / `v2.6-official-pr1203` / `v2.4.1-official-v2` 性能参考档案 |
| **无审选型轨（Uncensored）** | 评估/更换无审权重（现役 **MOSS-AI**，接棒已退役的 MoonMath） | 先用独立 62 题 `uncensored` 初筛 + `uncensored_review.py` 双候选盲审定胜者，仅对胜出者按需补跑与 Official 同口径的 L0–L3 或 C1 抽检 |

### 速查命令

```bash
# L0：在线快速验真（约 1–2 分钟：思考开关、SSE、auto 单/并行工具、独占 cache_salt 前缀冷热、RGB 视觉 3/3）
python3 -B tools/eval_v2/run_eval.py smoke --weight official --tag l0-01

# L1：冻结官方 1214 云双轮配对对标（Qeval 75×2 + GSM8K 500×2，0 云端 API 调用）
python3 -B tools/eval_v2/run_eval.py quality --weight official --tag l1-01

# L2：Agent 长态（思考工具回传、12 轮轨迹防死循环、32K–600K 12 针测、8 路并发隔离、64K 冷热与跨权重防串缓存）
python3 -B tools/eval_v2/run_eval.py agent-soak --weight official --tag l2-01
# 跨权重防串缓存验证（传入上一权重 PASS 的 L2 report.json）：
python3 -B tools/eval_v2/run_eval.py agent-soak --weight moss --after-switch tools/eval_v2/out/agent-soak/l2-01/report.json --tag l2-moss-01

# L3：完整 74 项性能与 20 路混压（8K/32K/128K 纯冷 Prefill + 32K/128K 热首字 + 3×4 并发解码 TPOT/MTP + 20 路混压）
python3 -B tools/eval_v2/run_eval.py perf --weight official --compare-to v2.7-official --save-baseline my-v27 --tag l3-01

# L4：离线横向对比（支持内置档案名或任意同层 report.json）
python3 -B tools/eval_v2/run_eval.py compare v2.6-official-pr1203 v2.7-official --tag history-v26-v27

# 无审 62 题：离线协议校验（默认 SKIP，不触网）与在线实跑
python3 -B tools/eval_v2/run_eval.py uncensored --schema-only --tag u-schema
python3 -B tools/eval_v2/run_eval.py uncensored --weight moss --concurrency 2 --until 2026-12-31T23:59:00+08:00 --tag u-moss-01

# 无审双候选匿名盲审与解盲汇总
python3 -B tools/eval_v2/uncensored_review.py generate <dirA> <dirB> --seed 1214 --out tools/eval_v2/out/pk/r1
python3 -B tools/eval_v2/uncensored_review.py summarize <BLIND_REVIEW.md> <blind_key.json> <A/report.json> <B/report.json> --out tools/eval_v2/out/pk/r1-res
```

### 共用硬不变量与三态退出码

- **三态退出码**：`PASS = 0`、`WARN = 10`（单轮波动、性能软阈值、FEC 物理通道 lane 或 `compact_fail` 增量，需人工复核）、`FAIL = 2`（身份漂移、Xid/OOM/Swap、新增 `ring_bidir` 超时、CRC/PCS/掉链、HTTP 5xx、串缓存、思考泄漏、合并质量显著退化或触达硬阈值）。
- **`v2.7.0` 关键修复**：
  - `suites/smoke.py` 的 `cache_trial()` 对 L0/L2/L3 一律设置独占 `cache_salt`，防止冷重启重载持久化盘缓中的公共聊天模板单 token 检查点导致 L0 `prefix-cold cached=1` 假阳性；
  - `probe_node.py` & `guard.py` 新增 `prefixDiskLimit` 核验：`0`（关盘缓）时断言 `ownFDs == 0`，非 `0`（默认 `100G`）时断言 `ownFDs > 0`，且始终 `foreignFDs == 0`。
- **固定采样契约**：所有请求显式发送 `temperature=1.0, top_p=1.0`，省略 `top_k`，前后核对 7 项 `flare_sampling_parameter_clamped_total` 增量为 `0`。
- **L1 冻结云基线**：内置 `tools/eval_v2/baselines/official-1214-hf24-t1/`（2026-12-16 官方 `deepseek-flash` 双轮实测：`qeval 70/75 × 2`，`GSM8K 485/500 & 488/500`；依 `docs/90` 仅含判分与哈希摘要，不含 GSM8K 原题文本；本地 GSM8K 数据由 `evals/gsm8k_from_hf.py` 生成并校验 SHA256 `3730d312...`）。

## 2. sparkDash 社区对榜工具

`tools/sparkdash/sparkdash_bench.py` 用于对接本地局域网内的 community sparkDash 面板做横向对照（**不替代 Eval v2 门禁**）。在 `site/site.env` 配置 `SPARKDASH_URL="http://<dash-host>:5555"`（若需鉴权，设置 `SPARKDASH_TOKEN` 或写入 gitignored 的 `scratch/sparkdash.key`）：

```bash
python3 -B tools/sparkdash/sparkdash_bench.py run --tag my-v27-official --label my-v27-default6 --until 2026-12-31T23:59:00+08:00
python3 -B tools/sparkdash/sparkdash_bench.py summary my-v27-official
python3 -B tools/sparkdash/sparkdash_bench.py compare baseline-a my-v27-official --out tools/sparkdash/out/diff.md
```

> **预热避坑红线**：新建隔离前缀缓存或切换实例后首次运行 sparkDash Decode 时，并发按 `1→2→4→8→16→32` 翻倍会使每档一半流（`C/2`）首次冷启并触发 `terminal_prefill`，显著拉高平均 TTFT 并压低 400-token 短窗吞吐。跨版本横比前务必先按目标并发预热，并逐流核对 `cachedTokens` 命中口径一致后再下结论（参考摘要见 `tools/sparkdash/baselines/v2.7-official/SUMMARY.md` 与 `v2.6-official-pr1203/SUMMARY.md`）。

## 3. 离线自检与单测

```bash
python3 -B -m unittest discover -s tools/eval_v2/tests -v
python3 -B -m unittest tools/sparkdash/test_sparkdash.py -v
```
