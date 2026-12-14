<div align="center">

**简体中文** · [English](README_EN.md)

# ⚡ dgx-tp4-deepseek-flare

**四台桌面机 · 四根铜缆 · 零交换机 · 把百万上下文前沿模型关进桌面闭环**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.2.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Quality](https://img.shields.io/badge/quality%20gates-7%2F7%20PASS-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)
[![Perf](https://img.shields.io/badge/official%20GB10-7%2F7%20stable__gain-FF4081?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[快速开始](#-三行起跑--ai-一键托管) · [实测成绩](#-硬核成绩单v220) · [架构与工程哲学](#-五个让桌面集群起飞的工程决定) · [并发甜品区](#-32c-集群并发甜品区) · [完整手册](#-九步复刻路线) · [版本收据](releases/CURRENT.json)

</div>

---

> **一句话说透这个仓库**：不用昂贵的 InfiniBand 交换机，也不用忍受“能跑就行”的玩具配置。这里沉淀了一套在 **4× NVIDIA DGX Spark（GB10 · 128 GiB UMA/节点）** 上真刀真枪跑通、经过 7/7 质量门与 7/7 官方性能门双重锤炼的 **`DeepSeek-V4.1-Flash-1214`** 生产级复刻配方——从裸机 64 KiB 内核与无交换机 4×200G ConnectX-7 闭环调优，到三仓源码构建、仅 2 件外科手术式 Rust 补丁、16K 闭环核心导出、`systemd` + UMA `MemGuard` 护栏，直到 **990 万 tokens GPU KV 池 + 13.4K tok/s 冷 Prefill + 568.8 tok/s 高并发吞吐**。

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │    MTU 9000 · RoCEv2 GID 3 · 0 Switch    │
                    └──────────────────────────────────────────┘

        ┌─────────────────────────┐   200G DAC   ┌─────────────────────────┐
        │  Node 1 (Rank 0 · 主控) │◄────────────►│  Node 2 (Rank 1)        │
        │  :8100 OpenAI API       │              │  100G NVMe Prefix Cache │
        │  475G HF 权重（仅此单存） │              │  22G Disk Engram        │
        │  9.90M GPU KV · MemGuard│              │  零原始权重冗余          │
        └────────────▲────────────┘              └────────────▲────────────┘
                     │ 200G DAC                               │ 200G DAC
                     ▼                                        ▼
        ┌─────────────────────────┐   200G DAC   ┌─────────────────────────┐
        │  Node 4 (Rank 3)        │◄────────────►│  Node 3 (Rank 2)        │
        │  100G NVMe Prefix Cache │              │  100G NVMe Prefix Cache │
        │  22G Disk Engram        │              │  22G Disk Engram        │
        │  零原始权重冗余          │              │  零原始权重冗余          │
        └─────────────────────────┘              └─────────────────────────┘
```

---

## ⚡ 核心仪表盘（`v2.2.0` · 2026-12-15 冻结定版）

| 峰值冷 Prefill (`128K`) | 高并发极限 (`project-8k C=32`) | 单卡 GPU KV 容量 | `GSM8K` 准确率 | `needle 600K` | `tool_gate` 严格模式 |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`13,426 tok/s`**<br><sub>中位 13,308 · 官方基准 114.1%</sub> | **`568.8 tok/s`**<br><sub>峰值 578.0 · 官方基准 113.6%</sub> | **`9,903,104 tok`**<br><sub>+ 100G/节点 NVMe 盘缓</sub> | **`97.2%`**<br><sub>486/500 · 0 错 · Δ+5</sub> | **`29.37 s`**<br><sub>394,714 tok 逐位一致</sub> | **`20/20 × 2`**<br><sub>无补丁原生 0 脱轨</sub> |

---

## 🧬 当前生产配方指纹

<details open>
<summary><b>点击展开 / 折叠完整身份锚（对应 <code>config/recipe.env</code> 与 <code>releases/CURRENT.json</code>）</b></summary>

| 维度 | 冻结锚点 |
|---|---|
| **版本与收据** | **`v2.2.0`**（tier C 定版 · [receipt.json](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json) · [CHANGELOG](CHANGELOG.md)） |
| **模型权重** | **`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`，475.26 GiB，**仅 node1 存放**；peer 节点零原始权重） |
| **上游三仓** | `NVIDIA/hyperflare-inference@2b4676da` (+6 PR) · `local-inference-lab/flashinfer@9c1dd0ac`（含 `#469/#502` +4 PR）· `local-inference-lab/hyperflare-recipes@07fa087d` (+`#299`) |
| **站点补丁** | **`recipes` / `flashinfer` 零补丁**；`runtime` 仅保留 **2 件极简 Rust 补丁**（[patches/v2.2/](patches/v2.2/README.md)）：① `#929` Engram `FLARE_ENGRAM_IO_DEPTH=1024`；② `ToolChoice::Named` |
| **构建参考锚** | `flare` SHA256 `e927c1e8…c1cae9` · 核心包 `gb10-tp4-202612141540`（16K 闭环 `ring_rsag_allreduce=True` + canonical LCM MXFP4） |
| **运行与护栏** | 4× `systemd` user units（`Restart=no` · `TimeoutStopSec=120`）+ UMA `MemGuard`（软 4 GiB / 硬 2.5 GiB `SIGKILL`）· `:8100` · `deepseek-v4.1-flash` |
| **存储与内存** | `22 GiB` 磁盘 Engram（8 workers）+ 每节点 `100G` NVMe 前缀盘缓（`--prefix-cache-drain-on-shutdown=90s`）· 在线稳态 `MemAvailable = 9.75–10.12 GiB` |
| **硬件底座** | 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 📊 硬核成绩单（`v2.2.0`）

> 所有数字均在四机干净重启后的真实生产同构环境测得，原始证据归档于 [releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)。

### 1. 性能门：**7/7 官方 GB10 对照格全员 `stable_gain: true`**

#### 冷 Prefill 吞吐（tok/s）
| 上下文长度 | 官方 GB10 基准 | `v2.1.0` (1017) | **`v2.2.0` (1214 现役)** | 较 `v2.1.0` | 相对官方基准 |
|---:|---:|---:|---:|---:|---:|
| **2K** | — | 6,385.6 | **`7,225.9`**（峰 `7,325.9`） | **+13.2%** | — |
| **8K** | 9,710.0 | 10,187.2 | **`10,633.0`**（峰 `10,813.9`） | **+4.4%** | **109.5%** |
| **32K** | 11,337.0 | 12,583.9 | **`13,084.3`**（峰 `13,154.0`） | **+4.0%** | **115.4%** |
| **64K** | — | 12,807.8 | **`13,317.9`**（峰 **`13,423.4`**） | **+4.0%** | — |
| **128K** | 11,658.0 | 12,823.5 | **`13,308.3`**（峰 **`13,426.3`**） | **+3.8%** | **114.1%** |

#### Decode 吞吐（tok/s，MTP `drafts=7`，`alpha=1.0`）
| 负载场景 | `C=1` | `C=2` | `C=4` | `C=8` | `C=16` | `C=32` | 亮点 |
|---|---:|---:|---:|---:|---:|---:|---|
| **`project-8k`（8K 思考）** | **`94.34`** | — | **`196.39`** | — | **`382.40`** | **`568.80`** | C4 峰 `204.68`；C32 峰 **`577.98`**（113.6% 官方） |
| **`local-code`（非思考代码）** | **`112.07`** | **`160.86`** | **`232.69`** | **`313.66`** | **`466.21`** | — | C1 峰 `120.36`；C4–C16 全线新高 |
| **`local-prose`（散文）** | **`61.19`** | — | — | — | **`279.76`** | — | 高并发较上代再涨 +4.8% |

### 2. 质量门：**7/7 全绿（无 `dsml.rs` 补丁原生通过）**

| 验收门 | 实测结果 | 判据与说明 |
|---|---|---|
| **`qeval`**（75 题） | **`71 / 75`** | 与官方云逐题一致率 **`100.0%`（75/75）**，`reason 16/16`、`prose 5/5` |
| **`GSM8K ×2`**（2×500 题） | **`97.2%` / `95.8%`** | `486/500` & `479/500`，**0 错**，较官方 1017 基准 Δ+5，McNemar `p = 0.3323 / 0.8145` |
| **`needle 600k`** | **PASS（`29.37 s`）** | `prompt_tokens = 394,714` 逐位严格相等，历史最快 |
| **`eqgate_v2 ×3`** | **`20/20 × 3`** | 隔离环回与公网切流后均三轮 100.0% 语义稳定 |
| **`align.py`** | **`ALIGNED`** | 全子门绿灯 |
| **`tool_gate`**（20 场景 × 2 温度） | **`20/20 @ T=0.0 & 0.3`** | **0 脱轨**（已移除 `dsml.rs` 重复键兜底补丁，1214 原生全过） |
| **公网 60s 稳态** | **`43.5 s` 就绪** | 12/12 `/health=200`（最大延迟 `47 ms`），`MemAvailable = 9.75–10.12 GiB` |

---

## 🎯 32c 集群并发甜品区

配 `--max-concurrency 32` 的意义不是让你前台跑满 32 路，而是**顶住突发不拒服、后台批处理能吃满算力**。结合实测曲线，你的真实甜品区在这里：

| 并发档位 | `local-code` 单路速度 | `project-8k` 单路速度 | 最佳定位 |
| :---: | :---: | :---: |---|
| **`C = 1`** | `112.1 tok/s` | `94.3 tok/s` | 极致单流（带宽吃满，算力富余） |
| **`C = 2 ~ 4`** | **`58 ~ 80 tok/s`** | **`49 ~ 70 tok/s`** | 🏆 **前台交互黄金甜品区**：总吞吐翻倍，4 个 Agent 并行依然飞快 |
| **`C = 4 ~ 8`** | **`39 ~ 58 tok/s`** | **`35 ~ 49 tok/s`** | 🚀 **多子代理协同甜品区**：Swarm / 代码库并行调研性价比最高 |
| **`C = 16 ~ 32`** | `29.1 tok/s` | `17.8 ~ 23.9 tok/s` | 🏭 **后台批处理档**：总吞吐冲至 `568.8 tok/s`，适合离线评测/批量任务 |

> **日常编码 Agent 优先看什么指标？** 按体感权重排序：① **32K–128K Prefill + 前缀缓存命中率**（决定每轮调工具的 TTFT 等待）；② **`project-8k` & `local-code` 的 `C1/C4`**（决定思考与改 diff 速度）；③ **MTP 接受长度**；④ **`tool_gate` 零脱轨与 `needle 600K`**（决定长链路不翻车）。

---

## 🔥 五个让桌面集群起飞的工程决定

1. **单机存权 + 千兆满速零 OOM 拉取（`1.2 Gbps` / `131.6 MB/s`）**
   Hyperflare TP4 导出只在 Rank 0 读取原始权重，再经 200G CX7 流式分发分片核心，**Peer 节点不需要存一字节原始 HF 权重**（四机立省 1.4+ TiB）。针对国内直连场景，采用 ModelScope 12 并发分片直写标准 HF Hub 结构、逐片按 HF 官方 manifest 校验 SHA256，并用 `POSIX_FADV_DONTNEED` + `2.2 GiB` cgroup 锁死页缓存——**在线服务不停机也能跑满千兆且 `MemAvailable` 纹丝不动**（[docs/70 §70.8](docs/70-troubleshooting.md)）。
2. **`flashinfer@9c1dd0ac` 精准吃进 SM121 解码红利**
   同步上游最新 `#469`（SM121 dense_mla decode 波次对齐）与 `#502`（packed NVFP4 W4A16 小 batch CSF 调优），把 `C=4` 甜品区直接拉回满血（`196.4 / 232.7 tok/s`），同时把 `C=32` 推上 **`568.8 tok/s`**、冷 Prefill 推上 **`13.4K tok/s`**。
3. **整机干净重启释放 UMA 碎片：白捡 `+200 万 tokens` GPU KV**
   长期跑编译与大文件读写后，GB10 统一内存存在页块碎片。按环网顺序（`rank 2 → 3 → 1 → 0`）干净重启一次，单卡 GPU KV 容量直接从 `7.90M` 暴涨至 **`9,903,104 tokens`**（**+25.4%**）。
4. **外科手术级补丁纪律（仅 2 件 Rust 补丁）**
   上游 `#929` 重写 Engram reader 时硬编码 `DEPTH=128`，补回 5 行 `FLARE_ENGRAM_IO_DEPTH=1024` 覆盖（`01-*.patch`）直接把 128K `wait_sum` 打掉 40%；加上 `ToolChoice::Named`（`02-*.patch`），整个集群 `recipes` 与 `flashinfer` **零补丁**。1214 原生 `tool_gate` 零脱轨，不再强绑 `dsml.rs` 去重补丁（保留于 `patches/v2.1/` 供按需 2 分钟热加，免重导核心）。
5. **把 UMA 红线写进制度，而不是靠人肉盯盘**
   GB10 统一内存一旦 OOM 即整机硬锁死。四机统一 `systemd` user units（`Restart=no` 严防单秩自启污染环网，`TimeoutStopSec=120` 配合 `drain=90s` 优雅刷盘）+ 独立 `prod_memguard.sh`（软 4 GiB 优雅停服 / 硬 2.5 GiB `SIGKILL`），在线服务与 100G/节点 NVMe 盘缓双保险。

---

## 🚀 三行起跑 / AI 一键托管

### 方式 A：交给 AI Agent 全自动部署（推荐）

把本仓库交给任意 AI Agent（Claude Code / Codex / Antigravity / …），只需发一句话：

```text
照 AI-RUNBOOK.md 部署到验收
```

Agent 会通过 `tools/pilot/pilot.sh` 11 阶段状态机自动推进（站点配置 → 预检 → 环网 → 64k 内核 → 固件 → 三仓构建 → 16K 导出 → systemd 起服 → 6 步质量门 → 浸泡）；涉及逐机重启或固件刷写等高危动作时自动停在 `exit 3` 人工确认门等你拍板。

### 方式 B：手动三行起跑

```bash
cp site/site.env.example site/site.env          # 填写你的节点/地址/路径（占位符未改会拒绝执行）
bash -c 'source tools/lib/site.sh && echo OK'   # 校验站点配置
bash tools/export/build-hyperflare-runtime.sh   # 停服态：三仓拉取 + 过审PR + patches/v2.2 + 编译 + 分发
```

> **导出 1214 避坑提示**：向 `ignition export` 直接传入本地 snapshot 路径并显式加 `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214`（避免内置别名指向旧 `1017`）；可选同时保留一份 MoonMath 导出核心，共享 `:8100` 与 `deepseek-v4.1-flash` 模型名，仅隔离 `--prefix-cache-disk` 目录即可 45 秒一键热切，下游 Agent 零配置改动。

---

## 🗺️ 九步复刻路线

| 阶段 | 文档 | 核心内容 |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | 架构全景、硬件清单与目录约定 |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | 无交换机 4×200G ConnectX-7 闭环布线、MTU 9000 与 RoCE GID 核验 |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` 内核、时钟上限与主机策略 |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | 三仓源码锁定与 `patches/v2.2/` 极简补丁说明 |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 编译 `flare`、16K 闭环核心导出与签名密钥同步 |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | `systemd` + UMA `MemGuard` + 100G NVMe 前缀盘缓起服 |
| **60** | [docs/60-gates.md](docs/60-gates.md) | 7/7 质量门（含 `tool_gate.py` / `eqgate_v2`）与性能门复现 |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | 真实踩坑档案、千兆零 OOM 下载、整机重启收益与 32c 甜品区 |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | 上游三仓版本雷达（绿灯静默、红灯精准推送升级窗口） |

版本定版规范见 [docs/80-versioning.md](docs/80-versioning.md)；收据链校验用 `python tools/lib/check-release.py --require-strict`。

---

## 📦 仓库边界与许可

- **包含**：三仓构建与 16K 闭环导出脚本、`systemd` + `MemGuard` 部署模板、`patches/v2.2/` 极简 Rust 补丁、全套验收量具（含 `tool_gate.py` 与官方冻结基线）、上游雷达套件、十二章中文手册、strict 版本收据链。
- **不含**：模型权重（仅需下到 node1）、导出核心（按 [docs/40](docs/40-build-export.md) 自行导出）、GSM8K 数据（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一键自转）。
- **质量与隐私承诺**：所有入库文件均通过 `tools/lib/selfcheck.sh`（语法 / CRLF / 脱敏黑名单）与 `check-release.py --require-strict` 双重校验。
- **诚实声明**：本配方在源 4×DGX Spark 生产集群全链实测通过，尚未在第二套独立裸机集群从零复验（各章均标明可信级别）。
- **许可**：本仓 MIT；上游 Hyperflare Apache-2.0（补丁以 patch 分发）；qeval 题库 MIT（knapcio）。
