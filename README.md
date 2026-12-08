# dgx-tp4-deepseek-flare

**4×DGX Spark（GB10）集群 · DeepSeek V4.1 Flash 1017 × Hyperflare TP4 · 完整复刻配方库**

> **English quick look**: This repository replicates a production, frozen-baseline **Hyperflare v2 (`v2.0.0`)** deployment of **DeepSeek V4.1 Flash 1017** with 4-way tensor parallelism across four NVIDIA DGX Spark (GB10 / SM121) nodes over a switchless 4×200G ConnectX-7 RoCE closed ring (`--roce-ring`). It covers bare-metal prep (QSFP ring, 64KiB kernel, firmware, GPU clocks), 3-repo upstream build (`hyperflare-inference` + `flashinfer` + `hyperflare-recipes`, **0 recipe patches**, 2 minimal Rust patches), 16K closed-ring canonical LCM export, 4-node systemd + UMA MemGuard + 100G NVMe prefix cache deployment, reproducible quality gates (`qeval` 72/75, `gsm8k ×2` 95.2%/95.0%, `needle-600k` 33.14s exact token match, `eqgate_v2 ×3` 20/20, `tool_gate` 20/20 ×2), performance gates (**7/7 official GB10 cells `stable_gain: true`**, Prefill up to 12,096 tok/s, `project-8k` C1/C32 = 102.2 / 538.1 tok/s), and an upstream radar kit. Start at [docs/00-overview.md](docs/00-overview.md).

## 当前版本

| | |
|---|---|
| **版本** | **v2.0.0**（Hyperflare TP4 架构升级定版，2026-12-08 生产转正；见 [CHANGELOG](CHANGELOG.md) 与 [收据](releases/CURRENT.json)） |
| **上游三仓** | `NVIDIA/hyperflare-inference@60f01cb2` + `local-inference-lab/flashinfer@36048656` + `local-inference-lab/hyperflare-recipes@e7b4549d`（**recipes / flashinfer 零补丁**） |
| **站点补丁** | 仅 2 件 Rust 补丁（`patches/v2/`）：① 零分配并行 Engram `RowCache` + Layer-1 `PriorityGate` + 自适应 `io_uring`；② `ToolChoice::Named` 强制工具调用修复 |
| **runtime** | `80facb6a…f09406`（SHA256，源集群自建参考锚） |
| **核心包** | `gb10-tp4-202612080912`（16K 闭环 `ring_rsag_allreduce=True` + canonical LCM MXFP4，常驻 `73.376 GiB/rank`，热缓存导出 ~24 分钟） |
| **服务形态** | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard`（软 4GiB / 硬 2.5GiB）· 端口 8100 · `deepseek-v4.1-flash` · 单卡 GPU KV `6.2 GiB`（`7,401,600` tokens） |
| **存储与缓存** | `22 GiB` 磁盘 Engram（8 workers，`FLARE_ENGRAM_*` 调优）+ 每节点 **`100G` 本地 NVMe 硬盘前缀缓存**（`--prefix-cache-drain-on-shutdown=90s`） |
| **平台底座** | 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

## 定版成果（v2.0.0：2026-12-08 实测，收据见 [releases/2026-12-08-v2-hyperflare-tp4](releases/2026-12-08-v2-hyperflare-tp4/receipt.json)）

### 质量门（7/7 PASS，证据见 [quality-align.json](releases/2026-12-08-v2-hyperflare-tp4/evidence/quality-align.json)）

| 门 | 结果 | 说明 |
|---|---|---|
| `qeval`（75 题） | **72 / 75** | 与官方云基线（71/75）逐题一致率 **98.7%** |
| `GSM8K ×2`（500 题配对） | **95.2% / 95.0%**（0 错误） | 配对 McNemar `p = 0.3593 / 0.3075`，复跑自检 `p = 1.0000` |
| `needle 600k` | **PASS（33.14 s）** | `prompt_tokens = 394,714` 与官方云逐 token 严格相等 |
| `eqgate_v2 ×3`（语义门） | **20/20 × 3（100.0%）** | 公网切换前后均三轮全过 |
| `align.py` 对齐判定 | **ALIGNED** | 全子门通过，无不稳定 |
| `tool_gate`（20 场景 × 2 温度） | **20/20 @ T=0.0 & T=0.3** | 覆盖单/并行/10 工具目录/嵌套 schema/多轮/`required`/`named`/`none`，**0 脱轨** |
| 公网切换复验 | **43.4 s 就绪** | 权重加载仅 `6.2 s`；四机稳态 `MemAvailable = 9.63–10.81 GiB`，日志错误 `0/0/0/0` |

### 性能门（首次 **7/7 官方 GB10 对照格全员 `stable_gain: true`**，证据见 [perf-verdict.json](releases/2026-12-08-v2-hyperflare-tp4/evidence/perf-verdict.json)）

| 冷 Prefill（tok/s） | 2K | 8K | 32K | 64K | 128K | 较 v1.1.0 |
|---|---:|---:|---:|---:|---:|---|
| **v2.0.0 实测** | **6,421.7** | **9,968.5** | **12,003.9** | **12,095.6** | **12,010.2** | **8K–128K 提速 +113%–+143%（均超官方双轨基准）** |

| Decode（tok/s） | C1 | C4 | C16 | C32 | 说明 |
|---|---:|---:|---:|---:|---|
| **`project-8k`（官方口径）** | **102.24** | **197.35** | **362.96** | **538.13** | 4/4 全超官方基准（+5.9% 至 +37.2%） |
| **`local-code`** | 112.27 | — | **441.79** | — | 高并发领先对照基线 |
| **`local-prose`** | 59.38 | — | **271.68** | — | MTP drafts=7 + 22GiB 零分配 Engram |

## v2.0.0 核心架构演进（相对 v1.1.0）

1. **三仓上游架构（`hyperflare-inference` + `flashinfer` + `hyperflare-recipes`）**：告别旧 `spark-local-inference` 单仓，原生集成 `flashinfer#175`（SM120 register-recycled MLA prefill）、`#246`（`nvfp4_decode_tc` 内联 CSF scale）、`#258/#259/#261`（SM121 同步与 RoCE barrier 共驻防挂死修复）与 `recipes#218`（canonical LCM MXFP4 布局），**recipes 零补丁**。
2. **16K 闭环 `ring_rsag_allreduce` + MTP 7 草稿**：无交换机 4×200G ConnectX-7 单环直连配合 `tools/export/export_runner.py` 注入 `ring_rsag_allreduce=True`、`prefill-chunk-size=16384`、`budget=14`，冷 Prefill 从 ~5,000 tok/s 跃升至 **12,000+ tok/s**。
3. **仅保留 2 件极简 Rust 补丁（`patches/v2/`）**：零分配并行 Engram `RowCache` + Layer-1 `PriorityGate` + 自适应 `io_uring` lane/batch（`01-*.patch`），以及 `ToolChoice::Named` 强制工具调用修复（`02-*.patch`）。
4. **4× `systemd` user units + UMA `MemGuard` + 100G NVMe 前缀缓存**：告别 `orbit` 持久配置漂移，四机统一 `Restart=no`（严防单秩自启污染环网）、`TimeoutStopSec=120` 配合 `--prefix-cache-drain-on-shutdown=90s` 优雅刷盘；独立 `prod_memguard.sh`（软 4GiB / 硬 2.5GiB `SIGKILL`）守住 GB10 UMA 内存红线。
5. **上游版本雷达（`tools/observe/upstream_radar.py`）**：纯 Python 标准库定时巡检三仓更新、过滤无关模型/架构噪音，配合本地 API 做到绿灯静默、红灯精准推送升级窗口与代价判断（详见 [docs/85-upstream-radar.md](docs/85-upstream-radar.md)）。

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
bash tools/export/build-hyperflare-runtime.sh   # 停服态：三仓拉取 + patches/v2 + cargo release + uv sync
```

## 从 v1.x 升级到 v2.0.0

`v1.x` → `v2.0.0` 属于**主版本架构升级（tier C，必须重新编译并重导出 16K 核心）**：

1. **整组停服旧版**（`flare orbit stop "$TP4F_ORBIT_CLUSTER"`，核对四机 GPU 进程归零且 `MemAvailable >= 30 GiB`，停用旧 `flare-agent` / `autoheal` 防止抢启）
2. **更新仓库与 `site/site.env`**：`git pull origin main`，对照 `site/site.env.example` 补齐 `FABRIC_IFACES` / `RENDEZVOUS_PORT=29800` / `EXPORT_RENDEZVOUS_PORT=29630`
3. **三仓构建与补丁**：`bash tools/export/build-hyperflare-runtime.sh`
4. **16K 闭环重导出**：peer 执行 `export-join.sh 1/2/3`，node1 执行 `export-rank0.sh`（约 24–36 分钟）
5. **systemd + MemGuard 起服**：确认四机 `loginctl enable-linger $SSH_USER` 与 `io_uring_disabled=0`，执行 `bash tools/boot/boot-cluster.sh.template start` + `wait_health.sh`
6. **跑全套 6 步质量门**：`bash tools/gate/run-gate-v2.sh <label>`（含 `tool_gate.py`）与 `eqgate_v2.py`

## 仓库含什么 / 不含什么

**含**：三仓构建与 16K 闭环导出脚本、systemd + MemGuard 部署模板、Hyperflare v2 精简 Rust 补丁（`patches/v2/`）、全套验收量具（含 `tool_gate.py` 与官方 API 冻结基线）、上游版本雷达套件、十二章中文手册、strict 版本收据链。

**不含**：模型权重（你方自备）、导出核心文件（按 [docs/40](docs/40-build-export.md) 自行重导出）、GSM8K 数据（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一条命令自转）。

## 许可与边界

- 本仓 MIT；上游 Hyperflare Apache-2.0（补丁以 patch 文件分发）；qeval 题库 MIT（knapcio）
- 所有入库文件均经过 `tools/lib/selfcheck.sh` 语法/CRLF/脱敏黑名单校验与 `check-release.py --require-strict` 收据链校验
- 诚实声明：源集群 SOP 在 4×DGX Spark 生产环境全链实测，尚未在第二套独立裸机集群从零复验（各章均有可信级别标注）
