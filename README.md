# dgx-tp4-deepseek-flare

**4×DGX Spark（GB10）集群 · DeepSeek V4.1 Flash 1017 × Hyperflare TP4 · 完整复刻配方库**

> **English quick look**: This repository replicates a production, frozen-baseline **Hyperflare v2.1 (`v2.1.0`)** deployment of **DeepSeek V4.1 Flash 1017** with 4-way tensor parallelism across four NVIDIA DGX Spark (GB10 / SM121) nodes over a switchless 4×200G ConnectX-7 RoCE closed ring (`--roce-ring`). It covers bare-metal prep (QSFP ring, 64KiB kernel, firmware, GPU clocks), 3-repo upstream build (`hyperflare-inference` + `flashinfer` + `hyperflare-recipes` + 11 ready-to-merge PRs, **0 recipe/flashinfer patches**, 3 minimal Rust patches including `dsml.rs` tool-arg dedup & `#929` Engram depth=1024 override), 16K closed-ring canonical LCM export, dual-variant hot-switching (Official + MoonMath uncensored sharing the same model ID & `:8100` port with isolated 100G/node NVMe prefix caches), 4-node systemd + UMA MemGuard deployment, reproducible quality gates (`qeval` 72/75, `gsm8k ×2` 95.6%/95.6%, `needle-600k` 29.61s PASS, `eqgate_v2 ×3` 20/20, `tool_gate` 20/20 ×2), performance gates (**7/7 official GB10 cells `stable_gain: true`**, Cold Prefill up to **13,015 tok/s**, `project-8k` C32 = **547.04 tok/s**), and an upstream radar kit. Start at [docs/00-overview.md](docs/00-overview.md).

## 当前版本

| | |
|---|---|
| **版本** | **v2.1.0**（Hyperflare TP4 Beta-v2 定版，2026-12-13 生产转正；见 [CHANGELOG](CHANGELOG.md) 与 [收据](releases/CURRENT.json)） |
| **上游三仓** | `NVIDIA/hyperflare-inference@2b4676da` (+PR `#954,#953,#989,#992,#884,#969`) + `local-inference-lab/flashinfer@1d11f96b` (+PR `#355,#403,#455,#456`) + `local-inference-lab/hyperflare-recipes@1620b075` (+PR `#299`)（**recipes / flashinfer 零补丁**） |
| **站点补丁** | 仅 3 件极简 Rust 补丁（`patches/v2.1/`）：① `#929` Engram `FLARE_ENGRAM_IO_DEPTH=1024` + `COOP_TASKRUN` 恢复；② `ToolChoice::Named` 强制工具调用修复；③ **`dsml.rs` 工具参数空键跳过与重复键去重**（根治 Agent 侧 `invalid DeepSeek tool arguments` 报错） |
| **runtime** | `99423238…cf0370`（SHA256，源集群自建参考锚） |
| **核心包（双版本热切）** | 官方版 `gb10-tp4-202612131154`（常驻在线） + 可选 MoonMath 无审核版 `gb10-tp4-202612131411`（同模型 ID `deepseek-v4.1-flash` 与同端口 `:8100`，各自独立 NVMe 前缀盘缓） |
| **服务形态** | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard`（软 4GiB / 硬 2.5GiB）· 端口 8100 · 单卡 GPU KV **`7,895,040` tokens**（61,680 pages / 1,869 snapshots） |
| **存储与缓存** | `22 GiB` 磁盘 Engram（8 workers，`FLARE_ENGRAM_IO_DEPTH=1024`）+ 每节点 **`100G` 本地 NVMe 硬盘前缀缓存**（`--prefix-cache-drain-on-shutdown=90s`） |
| **平台底座** | 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

## 定版成果（v2.1.0：2026-12-13 实测，收据见 [releases/2026-12-13-v2.1-hyperflare-tp4-beta-v2](releases/2026-12-13-v2.1-hyperflare-tp4-beta-v2/receipt.json)）

### 质量门（7/7 PASS，Official & MoonMath 双验）

| 门 | Official v2.1.0 | MoonMath v2.1.0（待命） | 说明 |
|---|---|---|---|
| `qeval`（75 题） | **72 / 75（Δ+1 超官方云）** | **71 / 75 (94.7%)** | math 14/14、reason 16/16、prose 5/5 |
| `GSM8K ×2`（2×500 题） | **95.6% / 95.6%**（478/500，0 错） | — | 配对 McNemar `p = 0.6476 / 0.6636`，复跑 `p = 1.0000` |
| `needle 600k` | **PASS（29.61 s，首次 <30s）** | **PASS（29.52 s）** | 600K 上下文检索 ~13.3K tok/s |
| `eqgate_v2 ×3`（语义门） | **20/20 × 3（100.0%）** | **20/20 × 3（100.0%）** | 隔离与公网切换后均三轮全过 |
| `align.py` 对齐判定 | **ALIGNED** | — | 与官方云基线对齐 |
| `tool_gate`（20 场景 × 2 温度） | **20/20 @ T=0.0 & T=0.3** | **20/20 @ T=0.0 & T=0.3** | 0 脱轨 + 新增 `dsml.rs` 重复/空键去重防护 |
| 公网切流复验 | **45.4 s 就绪**（热启动 `30.5 s`） | — | 60s `12/12` `/health=200`（max 63ms），四机 `MemAvailable = 9.81–10.63 GiB` |

### 性能门（**7/7 官方 GB10 格全员 `stable_gain: true`**）

| 冷 Prefill（tok/s） | 2K | 8K | 32K | 64K | 128K | 较 v2.0.0 |
|---|---:|---:|---:|---:|---:|---|
| **v2.1.0 Official** | **6,385.6** | **10,187.2**（峰 10,419.9） | **12,583.9** | **12,807.8**（峰 **13,015.4**） | **12,823.5** | **32K–128K 再提速 +4.8% 至 +6.8%** |
| **v2.1.0 MoonMath** | — | 10,006.9 | 12,428.7 | 12,827.2 | 12,739.9 | 与官方原版基本持平 |

| Decode（tok/s） | C1 | C2 | C4 | C8 | C16 | C32 | 说明 |
|---|---:|---:|---:|---:|---:|---:|---|
| **`project-8k`（含思考）** | **94.92** | — | **187.30** | — | **354.64** | **547.04** | C32 刷新历史新高（109.2% 官方基准）；C1 较官方 74.5 快 +27.4% |
| **`local-code`（非思考）** | **110.22** | **164.82** | **222.17** | **303.59** | **428.36** | — | 日常编码/Agent 交互甜品区 **`C=2..4`**（单路 `55–82 tok/s`） |
| **`local-prose`** | — | — | — | — | **267.01** | — | MTP drafts=7 + 22GiB 磁盘 Engram |

> **32c 并发甜品区指南**：`--max-concurrency 32` 用于吸收突发与后台批处理（总吞吐最高 `547 tok/s`、单路 `17 tok/s`）。日常前台交互黄金甜品区是 **`C=2~4`**（单路 `47–82 tok/s`），多子代理并行（Swarm/Agent 协同）甜品区是 **`C=4~8`**（单路 `33–55 tok/s`）。详见 [docs/70 §70.7](docs/70-troubleshooting.md)。

## v2.1.0 核心升级与实测避坑（相对 v2.0.0）

1. **根治 Agent 重复工具参数键崩溃（`patches/v2.1/03-dsml-tool-args-dedup.patch`）**：部分客户端（如 DSH / PI-AI）遇到模型偶发输出重复或空参数键时会直接报错 `invalid DeepSeek tool arguments: tool argument names must be nonempty and unique`；该补丁在服务端 DSML 解析层按 last-key-wins 自动去重并跳过空键，彻底消除中断。
2. **修复上游 `#929` Engram 队列深度硬编码回退（`patches/v2.1/01-engram-io-depth-and-coop.patch`）**：上游 `#929` 重写 Engram reader 时硬编码了 `const DEPTH: usize = 128`（8 worker 分摊每 lane 仅 16 槽位），覆盖了 `FLARE_ENGRAM_IO_DEPTH=1024`。打回 5 行环境变量覆盖补丁后，128K `wait_sum` 降 40%，64K/128K Prefill 冲上 `12.8K–13.0K tok/s`，`project-8k C=32` 刷新 `547.04 tok/s`。
3. **适配上游移除 `uv.lock`（`recipes#296` / `inference#943`）**：`tools/export/build-hyperflare-runtime.sh` 已取消 `uv sync --frozen`，改用 `pyproject.toml` + `uv sync --extra test || uv sync`，避免拉新仓时构建报错。
4. **GPU KV 容量显著扩大**：同 `-10GiB` 与 `22GiB` Engram 下，Official 单卡 GPU KV 从 `7,401,600` 提升至 **`7,895,040 tokens`**（`+493K tokens`），配合每节点 100G NVMe 前缀盘缓进一步压低多轮 Agent TTFT。
5. **同端口同模型名双版本热切模式**：支持同时导出 Official 与 MoonMath 两套 ABI 15 核心，共享 `deepseek-v4.1-flash` 模型名与 `:8100` 端口，只需给两个变体分配各自独立的 NVMe 前缀缓存目录（`prefix-cache-official` / `prefix-cache-moonmath`），切模型无需修改任何下游 Agent 配置。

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
bash tools/export/build-hyperflare-runtime.sh   # 停服态：三仓拉取 + 过审PR + patches/v2.1 + cargo release + uv sync
```

## 从 v2.0.0 升级到 v2.1.0

`v2.0.0` → `v2.1.0` 属于**tier C 升级（需重编 `flare` 并重导出 16K 核心，保留旧代目录作为两代回退锚点）**：

1. **优雅停服旧版**（等待 `--prefix-cache-drain-on-shutdown=90s` 刷盘完成，核对四机 GPU/port/QP 归零且 `MemAvailable >= 110 GiB`）
2. **拉取最新配方**：`git pull origin main`
3. **三仓构建 + 补丁**：`bash tools/export/build-hyperflare-runtime.sh`（自动拉取锁定 SHA + 合并 11 过审 PR + 打 `patches/v2.1/01..03*.patch` + 编译 + 同步四机）
4. **16K 闭环重导出**：peer 执行 `export-join.sh 1/2/3`，node1 执行 `export-rank0.sh`（首次导出会自动生成 `development-publisher.json`，务必 `rsync` 到 4 节点并核对 SHA256 一致）
5. **systemd + MemGuard 起服与验收**：启动服务后跑 `bash tools/gate/run-gate-v2.sh <label>`（含 `tool_gate.py`）与 `eqgate_v2.py ×3`，确认全绿后按两代保留策略清退更早一代释放空间。

## 仓库含什么 / 不含什么

**含**：三仓构建与 16K 闭环导出脚本、systemd + MemGuard 部署模板、Hyperflare v2.1 精简 Rust 补丁（`patches/v2.1/`）、全套验收量具（含 `tool_gate.py` 与官方 API 冻结基线）、上游版本雷达套件、十二章中文手册、strict 版本收据链。

**不含**：模型权重（你方自备）、导出核心文件（按 [docs/40](docs/40-build-export.md) 自行重导出）、GSM8K 数据（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一条命令自转）。

## 许可与边界

- 本仓 MIT；上游 Hyperflare Apache-2.0（补丁以 patch 文件分发）；qeval 题库 MIT（knapcio）
- 所有入库文件均经过 `tools/lib/selfcheck.sh` 语法/CRLF/脱敏黑名单校验与 `check-release.py --require-strict` 收据链校验
- 诚实声明：源集群 SOP 在 4×DGX Spark 生产环境全链实测，尚未在第二套独立裸机集群从零复验（各章均有可信级别标注）
