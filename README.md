# dgx-tp4-deepseek-flare

**4×DGX Spark（GB10）集群 · DeepSeek V4.1 Flash 1214 × Hyperflare TP4 · 完整复刻配方库**

> **English quick look**: This repository replicates a production, frozen-baseline **Hyperflare v2.2 (`v2.2.0`)** deployment of **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`8108c1f4`) with 4-way tensor parallelism across four NVIDIA DGX Spark (GB10 / SM121) nodes over a switchless 4×200G ConnectX-7 RoCE closed ring (`--roce-ring`). It covers bare-metal prep, gigabit-saturating SHA256-verified weight download (node1 only — peers never need raw HF weights!), 3-repo upstream build (`hyperflare-inference@2b4676da` + `flashinfer@9c1dd0ac` incl. `#469/#502` SM121 decode tuning + `hyperflare-recipes@07fa087d` + 11 PRs, **0 recipe/flashinfer patches**, only 2 minimal Rust patches), 16K closed-ring canonical LCM export, clean-reboot **9.90M-token GPU KV cache** (+25.4% over fragmented UMA), 4-node systemd + UMA MemGuard + 100G/node NVMe prefix cache, reproducible quality gates (`qeval` 71/75 100% match, `gsm8k ×2` **97.2%/95.8%**, `needle-600k` **29.37s**, `eqgate_v2 ×3` 20/20, `tool_gate` 20/20 ×2 without `dsml.rs` workaround), and performance gates (**7/7 official GB10 cells `stable_gain: true`**, Cold Prefill up to **13,426 tok/s**, `project-8k` C4/C32 = **196.4 / 568.8 tok/s**, peak **578.0 tok/s**). Start at [docs/00-overview.md](docs/00-overview.md).

## 当前版本

| | |
|---|---|
| **版本** | **v2.2.0**（**DeepSeek-V4.1-Flash-1214** 生产定版，2026-12-15 转正；见 [CHANGELOG](CHANGELOG.md) 与 [收据](releases/CURRENT.json)） |
| **模型权重** | **`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`，475.26 GiB，**仅需下载到 node1**，peer 节点无需存原始权重！） |
| **上游三仓** | `NVIDIA/hyperflare-inference@2b4676da` (+PR `#954,#953,#989,#992,#884,#969`) + `local-inference-lab/flashinfer@9c1dd0ac`（含 `#469/#502` SM121 解码调优 +PR `#355,#403,#455,#456`）+ `local-inference-lab/hyperflare-recipes@07fa087d` (+PR `#299`)（**recipes / flashinfer 零补丁**） |
| **站点补丁** | 仅 2 件极简 Rust 补丁（`patches/v2.2/`）：① `#929` Engram `FLARE_ENGRAM_IO_DEPTH=1024` + `COOP_TASKRUN` 恢复；② `ToolChoice::Named` 强制工具调用修复（`dsml.rs` 去重补丁在 1214 下已移除改为可选） |
| **runtime** | `e927c1e8…c1cae9`（SHA256，源集群自建参考锚） |
| **核心包** | `gb10-tp4-202612141540`（16K 闭环 `ring_rsag_allreduce=True` + canonical LCM MXFP4；可选保留 1 份 MoonMath 导出核心同端口热切） |
| **服务形态** | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard`（软 4GiB / 硬 2.5GiB）· 端口 8100 · `deepseek-v4.1-flash` · 整机干净重启后单卡 GPU KV **`9,903,104` tokens**（77,368 pages / 2,342 snapshots） |
| **存储与缓存** | `22 GiB` 磁盘 Engram（8 workers，`FLARE_ENGRAM_IO_DEPTH=1024`）+ 每节点 **`100G` 本地 NVMe 硬盘前缀缓存**（`--prefix-cache-drain-on-shutdown=90s`） |
| **平台底座** | 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

## 定版成果（v2.2.0：2026-12-15 实测，收据见 [releases/2026-12-15-v2.2-deepseek-v41-1214](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)）

### 质量门（7/7 PASS，无 `dsml.rs` 补丁原生全绿）

| 门 | v2.2.0（1214）实测 | 说明 |
|---|---|---|
| `qeval`（75 题） | **71 / 75（逐题一致率 100.0% 75/75）** | `reason 16/16`、`prose 5/5`、`math 13/14` |
| `GSM8K ×2`（2×500 题） | **97.2% (486/500) / 95.8% (479/500)** | 0 错误，较官方 1017 基准 Δ+5，McNemar `p = 0.3323 / 0.8145` |
| `needle 600k` | **PASS（29.37 s，历史最快）** | `prompt_tokens = 394,714` 与官方逐 token 严格相等 |
| `eqgate_v2 ×3`（语义门） | **20/20 × 3（100.0%）** | 隔离与公网切换后均三轮全过 |
| `align.py` 对齐判定 | **ALIGNED** | 全子门通过 |
| `tool_gate`（20 场景 × 2 温度） | **20/20 @ T=0.0 & T=0.3（0 脱轨）** | 已移除 `dsml.rs` 去重补丁，原生 20/20 严格通过 |
| 公网切流复验 | **43.5 s 就绪** | 60s `12/12` `/health=200`（max 47ms），四机 `MemAvailable = 9.75–10.12 GiB` |

### 性能门（**7/7 官方 GB10 格全员 `stable_gain: true`**，多项指标刷新历史纪录）

| 冷 Prefill（tok/s） | 2K | 8K | 32K | 64K | 128K | 较 v2.1.0 |
|---|---:|---:|---:|---:|---:|---|
| **v2.2.0 实测** | **7,225.9** | **10,633.0**（109.5% 官方） | **13,084.3**（115.4% 官方） | **13,317.9**（峰 **13,423.4**） | **13,308.3**（峰 **13,426.3**，114.1% 官方） | **全段再提速 +3.8% 至 +13.2%** |

| Decode（tok/s） | C1 | C2 | C4 | C8 | C16 | C32 | 说明 |
|---|---:|---:|---:|---:|---:|---:|---|
| **`project-8k`（含思考）** | **94.34** | — | **196.39** | — | **382.40** | **568.80** | C4 峰 **204.68** 追平满血；C32 峰 **577.98**（113.6% 官方） |
| **`local-code`（非思考）** | **112.07** | **160.86** | **232.69** | **313.66** | **466.21** | — | C1 峰 **120.36**；C4 追平满血；C16 创新高 |
| **`local-prose`** | **61.19** | — | — | — | **279.76** | — | MTP drafts=7 + 22GiB 磁盘 Engram |

> **32c 并发甜品区指南**：`--max-concurrency 32` 用于吸收突发与后台批处理（总吞吐最高 **`568.8 tok/s`**）。日常前台交互黄金甜品区是 **`C=2~4`**（单路 `49–82 tok/s`），多子代理并行（Swarm/Agent 协同）甜品区是 **`C=4~8`**（单路 `35–58 tok/s`）。详见 [docs/70 §70.7–70.8](docs/70-troubleshooting.md)。

## v2.2.0 核心升级与实测经验（相对 v2.1.0）

1. **无缝升级 `DeepSeek-V4.1-Flash-1214`**：`config.json` / `tokenizer.json` / `tokenizer_config.json` 与 `1017` 零差异；导出时向 `ignition export` 传入本地 snapshot 路径 + `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214` 即可离线完成 16K 闭环导出，且 **仅 node1 需要存 475 GiB 原始权重，peer 节点零冗余占用**。
2. **拉满千兆国内直连下载（1.2 Gbps / 131.6 MB/s）**：针对海外链路慢的场景，采用 ModelScope 12 并发分片下载直接写入标准 HF Hub 目录，逐片按 **HF 官方 manifest SHA256 强制校验**，并周期调用 `POSIX_FADV_DONTNEED` 防止页缓存挤压在线服务的 GB10 UMA 内存（详见 [docs/70 §70.8](docs/70-troubleshooting.md)）。
3. **升级 `flashinfer@9c1dd0ac` 吃进 `#469` + `#502` SM121 小 batch 解码调优**：直接拉回并反超 `C4`（`project-8k C4 = 196.39`、`local-code C4 = 232.69`），并将 `C16 / C32` 推上 **`382.4 / 568.8 tok/s`**、`Prefill` 推上 **`13.3K–13.4K tok/s`**。
4. **整机干净重启释放 UMA 碎片，GPU KV 暴涨 +25.4%**：导出后、基准/正式上线前将四台 DGX Spark 按环网顺序（`rank 2→3→1→0`）干净重启一次，单卡 GPU KV 容量从 `7.90M` 直接跃升至 **`9,903,104 tokens`**（+200 万 tokens）。
5. **精简至仅 2 件 Rust 补丁（`patches/v2.2/`）**：1214 原生 `tool_gate` 严格 20/20 × 2 零脱轨，默认不再打入 `dsml.rs` 去重补丁（保留于 `patches/v2.1/` 供按需热加）。

## AI 驱动部署（推荐路径）

把仓库交给任意 AI agent（Claude Code / Codex / Antigravity / …），对它说一句：

> 照 AI-RUNBOOK.md 部署到验收

agent 会通过 `tools/pilot/pilot.sh` 状态机自主推进 11 个阶段（站点配置→预检→环网→内核 64k→固件→工具链→三仓构建→16K 导出→systemd 起服→6 步质量门→浸泡）；高危动作（逐机重启/固件刷写）内置人工确认门（exit 3 = agent 必须先问你）。

## 复刻路线

**9 步**：站点配置 → [10 环网](docs/10-fabric.md) → [20 主机底座](docs/20-host-platform.md) → [30 源码与补丁](docs/30-upstream-patches.md) → [40 构建与导出](docs/40-build-export.md) → [50 部署启动](docs/50-deploy.md) → [60 验收](docs/60-gates.md) → [70 排障](docs/70-troubleshooting.md) → [85 上游雷达](docs/85-upstream-radar.md)。总览：[docs/00](docs/00-overview.md)。

发新版本走 main 线：[docs/80](docs/80-versioning.md)；定版校验收据链用 `python tools/lib/check-release.py --require-strict`。

## 快速开始（三行）

```bash
cp site/site.env.example site/site.env   # 填你的节点/地址/路径（占位符未替换工具会拒跑）
bash -c 'source tools/lib/site.sh && echo OK'
bash tools/export/build-hyperflare-runtime.sh   # 停服态：三仓拉取 + 过审PR + patches/v2.2 + cargo release + uv sync
```

## 仓库含什么 / 不含什么

**含**：三仓构建与 16K 闭环导出脚本、systemd + MemGuard 部署模板、Hyperflare v2.2 极简 Rust 补丁（`patches/v2.2/`）、全套验收量具（含 `tool_gate.py` 与官方 API 冻结基线）、上游版本雷达套件、十二章中文手册、strict 版本收据链。

**不含**：模型权重（仅需下载到 node1，peer 不需要）、导出核心文件（按 [docs/40](docs/40-build-export.md) 自行重导出）、GSM8K 数据（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一条命令自转）。

## 许可与边界

- 本仓 MIT；上游 Hyperflare Apache-2.0（补丁以 patch 文件分发）；qeval 题库 MIT（knapcio）
- 所有入库文件均经过 `tools/lib/selfcheck.sh` 语法/CRLF/脱敏黑名单校验与 `check-release.py --require-strict` 收据链校验
- 诚实声明：源集群 SOP 在 4×DGX Spark 生产环境全链实测，尚未在第二套独立裸机集群从零复验（各章均有可信级别标注）
