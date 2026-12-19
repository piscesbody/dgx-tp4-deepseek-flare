<div align="center">

**简体中文** · [English](README_EN.md)

# ⚡ dgx-tp4-deepseek-flare

**四台桌面机 · 四根铜缆 · 零交换机 · 生产零补丁主线收敛 · 单端口三模式可选无审**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare v2.6.0 TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.6.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Deploy Modes](https://img.shields.io/badge/modes-official%20%7C%20moonmath%20%7C%20both-FF4081?style=flat-square&labelColor=0D1117)](AI-RUNBOOK.md)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Eval v2](https://img.shields.io/badge/Eval%20v2%20%26%20sparkDash-74%2F74%20%7C%2096.8%25-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[三模式与 AI 托管](#-三行起跑--ai-一键托管三模式直达) · [实测成绩](#-硬核成绩单v260) · [差量下载省 98.5%](#-三模式部署与-safetensors-差量备料256-gb) · [工程决定](#-六个让桌面集群起飞的工程决定) · [十步复刻路线](#️-十步复刻路线) · [版本收据](releases/CURRENT.json)

</div>

---

> **一句话说透 `v2.6.0`**：三仓彻底告别繁重补丁线——**`flashinfer` 与 `hyperflare-recipes` 回归纯 `main` 零补丁（`#540` 已合入、`#547` 解除隔离），`hyperflare-inference` 生产代码 0 行手改**（仅合入 `#1179` 与 `#1203` 原生 Rust `FastByteLevelBpe`，32K 分词提速 `106×`、512K 提速 `609×`）；导出升至 **16K 闭环 + 80 张投机图**，运行态按 `#1147` 统一收敛至 **`disk 25GiB + resident scales`**，单端口 **`:8100`** 支持 **三选一部署模式**（默认仅原版 `official` / 可选仅无审核 `moonmath` / 双权重 `both` 无损切换，双权重更附 **Safetensors 字节区间差量重建法，仅拉 ~2.56 GB 补齐 23 个差异片、省 ~98.5% 流量**）。在 4× NVIDIA DGX Spark 上通过 **Eval v2（L0–L4 全 74 项零退化）+ sparkDash 社区对榜（Default-6 `96.8%`）+ MoonMath 6/6 无审验收**：冷 Prefill **`13.95K tok/s`**、32K/128K 热首字 **`17.50 / 32.12 ms`**、`project-8k C32` **`609.4 tok/s`**、`local-code C32` **`721.2 tok/s`**。

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │  MTU 9000 · RoCEv2 GID 3 · 16 Service QP │
                    └──────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · 主控)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 deepseek-v4.1-flash              │  100G NVMe/权重 独立盘缓 │
        │  official | moonmath | both             │  #1147 disk 25G (1/2 RAM)│
        │  仅此单存原始权重（可差量）│              │  零原始权重冗余           │
        │  3.80M/3.59M KV · MemGuard              │  --prestaged 本地验签启动 │
        └────────────▲─────────────┘              └────────────▲─────────────┘
                     │ 200G DAC                                │ 200G DAC
                     ▼                                         ▼
        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 4 (Rank 3)         │◄────────────►│  Node 3 (Rank 2)         │
        │  100G NVMe/权重 独立盘缓 │              │  100G NVMe/权重 独立盘缓 │
        │  #1147 disk 25G (1/2 RAM)│              │  #1147 disk 25G (1/2 RAM)│
        │  零原始权重冗余           │              │  零原始权重冗余           │
        └──────────────────────────┘              └──────────────────────────┘
```

---

## ⚡ 核心仪表盘（`v2.6.0` · 2026-12-20 冻结定版）

| 32K / 128K 热首字 (`#1203 BPE`) | 冷 Prefill (`32K / 128K`) | 高并发 (`project-8k` / `code C32`) | Eval v2 L1 (`0 云端费用`) | sparkDash 社区对榜 (`Default-6`) | 重启态单卡 GPU KV (`#1147`) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`17.50 / 32.12 ms`**<br><sub>较 v2.4.1 `-38.5% / -42.9%`</sub> | **`13,853 / 13,947 tok/s`**<br><sub>较 v2.3.0 `+11.71% / +9.43%`</sub> | **`609.4 / 721.2 tok/s`**<br><sub>`project-8k C32` 较 v2.3 `+5.58%`</sub> | **`140/150` · `969/1000`**<br><sub>`qeval` Δ0.0% · `GSM8K` 0 WARN</sub> | **`96.8%`**<br><sub>CI `95.8–97.6%` · Engram `74.65%`</sub> | **`3.80M / 3.59M tok`**<br><sub>Official / MoonMath · `hostKv=0`</sub> |

---

## 🧬 当前生产配方指纹

<details open>
<summary><b>点击展开 / 折叠完整身份锚（与 <code>config/recipe.env</code>、<code>releases/CURRENT.json</code> 逐项对齐）</b></summary>

| 维度 | 冻结锚点 |
|---|---|
| **版本与收据** | **`v2.6.0`**（tier C 定版 · [receipt.json](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json) · [CHANGELOG](CHANGELOG.md)） |
| **模型权重（三选一）** | 默认原版：**`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`）<br>可选无审：**`MoonMath-ai/DeepSeek-V4.1-Flash-1214-uncensored`**（`436dfd65`，相对官方 25 片同哈希零下载 + 23 差异片仅需 ~2.56 GB 差量重建） |
| **上游三仓** | `NVIDIA/hyperflare-inference@e6ec8ebc` (+ `#1179`, `#1203`) · `local-inference-lab/flashinfer@7519e887`（**纯 main**，`#540` 合入、`#547` 解除隔离）· `local-inference-lab/hyperflare-recipes@a0b713e2`（**纯 main**） |
| **站点补丁** | **`flashinfer` 0 补丁 · `recipes` 0 补丁 · `runtime` 生产代码 0 行手改**；仅 [patches/v2.6/](patches/v2.6/README.md) 1 行 `#[cfg(test)]` 测试夹具补丁（`helios frontend::` 131 passed / 0 failed） |
| **构建与导出锚** | `flare` SHA256 `610445d2…da7bfe19` · 16K 闭环 + **80 张投机图**（135 图/秩，4/4 SASS 双读审计通过）：Official `gb10-tp4-202612191150/1152`（热导 `1,837.95 s`）· MoonMath `gb10-tp4-202612192043/2045`（热导 `1,666.09 s`） |
| **单端口与切换** | 单端口 `0.0.0.0:8100`（`deepseek-v4.1-flash`，零 sidecar），支持 `DEPLOY_MODE=official \| moonmath \| both`；[hyperflare_ctl.py](tools/boot/hyperflare_ctl.py) 强制主秩 rank 0 先排空 `90s`、`--stage-only --tensor-parallel 4` 预分发验签、`--prestaged` 启动 |
| **Engram & 缓存** | `#1147` 统一 `--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales --embedding-table-workers 8`（`1/2 tables RAM + disk+RAM scales`）+ 每权重独占 `100G`/机 NVMe 盘缓（`prefix-cache-{official,moonmath}` 严禁混用） |
| **护栏与底座** | 4× `systemd`（`Restart=no` · `TimeoutStopSec=120`）+ `MemGuard`（软 4 GiB / 硬 2.5 GiB）+ 两阶段空闲 UMA 整理 + 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 三模式部署与 Safetensors 差量备料（~2.56 GB）

MoonMath 是**可选的无审核权重**。复刻者只需在 `site/site.env` 设置 `DEPLOY_MODE` 即可三选一，所有导出、起服、切换与验收脚本自动联动：

| 部署模式（`DEPLOY_MODE`） | 适合谁 | `node1` 原始权重备料方式 | 导出核心 & 前缀缓存 | 默认验收轨迹 |
|---|---|---|---|---|
| **`official`**（默认） | 只需官方原版基准与稳定生产 | 常规拉取官方 1214 48 片（~475 GiB） | 仅 Official 核心 + 独占 `prefix-cache-official` | Eval v2 **L0 → L1 → L2 → L3**（+ 可选 sparkDash） |
| **`moonmath`** | 只需无审核单权重上线 `:8100` | 无底本直接拉 MoonMath 48 片；有官方底本走差量法 | 仅 MoonMath 核心 + 独占 `prefix-cache-moonmath` | Eval v2 **L0 → `uncensored` 62 题** + 可选 C1 |
| **`both`** | 需要单端口 `:8100` 原版 ↔ 无审无损切换 | 官方 48 片底本 + **[docs/45](docs/45-weight-delta-download.md) Safetensors 差量重建**（25 片零下载软链 + 仅拉 **~2.56 GB** 补齐 23 差异片） | 两套核心均预分发，各自独占 `100G`/机 NVMe 盘缓（严禁混用） | Official L0–L3 + MoonMath L0/无审/C1 + 单端口往返切换 |

> **💡 为什么双权重只要多下 ~2.56 GB？（详见 [docs/45 — Safetensors 权重差量下载指南](docs/45-weight-delta-download.md)）**
> MoonMath `436dfd65` 相对官方 `8108c1f4` 的 48 个分片中，**25 片 SHA256 完全一致**（零下载直接只读软链复用）；其余 **23 个差异片（170.55 GB）**经解析 Safetensors 前 8 字节与 JSON 头 `data_offsets`、仅通过 HTTP `Range: bytes=a-(b-1)` 拉取真正变化的张量区间并整片回读校验 SHA256，源集群实测公网有效下载仅 **`2,564,449,434` 字节（≈ 2.56 GB，节省 ~98.5%）**，23/23 整片 SHA256 全过，同时为 `node1` 省下约 316 GiB 原始权重磁盘占用。

---

## 📊 硬核成绩单（`v2.6.0`）

> 正式工程门禁全面升级至 **[Eval v2](tools/eval_v2/README.md)**（固定 `T=1.0, top_p=1.0`、省略 `top_k`、**0 云端 API 调用**、7 项 `clamp_*` 增量全 `+0`、四机零硬错），并辅以 **[sparkDash](tools/sparkdash/baselines/v2.6-official-pr1203/SUMMARY.md)** 社区 5 阶段对照。全部数字与不可变收据 [receipt.json](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json) 逐项一致。

### 1. Eval v2 Official · 冷预填、热前缀 TTFT 与并发解码（L3 全 74 项零退化告警）

#### 冷 Prefill 吞吐（tok/s）与 `#1203` 热前缀 TTFT（hitRate `1.0`）
| 指标 | `v2.3.0` | `v2.4.1` 冻结基线 | **`v2.6.0`（`#1203` + 80 图）** | 较 `v2.3.0` | 较 `v2.4.1` |
|---|---:|---:|---:|---:|---:|
| **冷 Prefill `8K`** | 9,971.4 | 10,006.4 | **`11,422.3 tok/s`** | **+14.55%** | +14.15% |
| **冷 Prefill `32K`** | 12,401.0 | 12,724.3 | **`13,853.3 tok/s`** | **+11.71%** | +8.87% |
| **冷 Prefill `128K`** | 12,745.1 | 13,438.2 | **`13,947.0 tok/s`** | **+9.43%** | +3.79% |
| **热前缀 TTFT `32K`**（冷 `2,592.6 ms`） | — | 28.48 ms | **`17.50 ms`** | — | **-38.54%** |
| **热前缀 TTFT `128K`**（冷 `9,471.1 ms`） | — | 56.24 ms | **`32.12 ms`** | — | **-42.88%** |

#### 并发 Decode 吞吐（tok/s，共同解码窗 · `TPOT P99` 见括号）
| 负载场景 | `C=1` | `C=4` | `C=16` | `C=32` | 亮点与对比 |
|---|---:|---:|---:|---:|---|
| **`project-8k`（8K 思考）** | **`103.60`**<br><sub>(`9.83 ms`)</sub> | **`206.02`**<br><sub>(`20.40 ms`)</sub> | **`409.74`**<br><sub>(`41.91 ms`)</sub> | **`609.43`**<br><sub>(`55.87 ms`)</sub> | 较 `v2.3.0` **`+4.07% / +3.32% / +7.24% / +5.58%`** |
| **`local-code`（非思考代码）** | **`119.91`**<br><sub>(`8.63 ms`)</sub> | **`239.93`**<br><sub>(`18.09 ms`)</sub> | **`483.80`**<br><sub>(`34.88 ms`)</sub> | **`721.17`**<br><sub>(`46.91 ms`)</sub> | `Code C4 = 239.93` 创历史新高，正式解除 **`flashinfer #547`** 隔离 |
| **`local-prose`（非思考长文）** | **`64.29`**<br><sub>(`16.05 ms`)</sub> | **`143.22`**<br><sub>(`28.45 ms`)</sub> | **`288.17`**<br><sub>(`56.44 ms`)</sub> | **`416.39`**<br><sub>(`78.91 ms`)</sub> | 较 `v2.4.1` C32 **`+10.85%`**；MTP 接受率 `2.3688` · `mixed20` **20/20 (`40.76 s`)** |

### 2. sparkDash 社区对榜 · Prefill（16K–256K）与 Decode（C1–C32）实测明细

> **两套缓存口径严格分栏，绝不混写**：
> - **左栏 · Official `1150/1152`（冻结空白隔离缓存审计态 · `3.00M` KV）**：完整五阶段社区快照（详见 [SUMMARY.md](tools/sparkdash/baselines/v2.6-official-pr1203/SUMMARY.md) 与 [sparkdash-v26-official.json](releases/2026-12-20-v2.6-hyperflare-tp4/evidence/sparkdash-v26-official.json)）。因首次运行于全新空白隔离前缀缓存，Decode `C2–C32` 每档有半数（`C/2`）流首次冷启并串行经过 `terminal_prefill512`（~120–140 ms/路），拉高表观 TTFT 并挤占 400-token 短解码窗吞吐。
> - **右栏 · MoonMath `2043/2045`（重启后热缓存生产态对照 · `3.59M` KV）**：四机有序重启转正后于 `2026-12-20 05:44–05:58` 在线实测的 4 条只读历史记录（`prefill 606198c5`、`structured 3ba2b07c`、`code 883dc29f`、`prose bd2c3967`，脱敏存证见 [sparkdash-v26-moonmath-warm.json](releases/2026-12-20-v2.6-hyperflare-tp4/evidence/sparkdash-v26-moonmath-warm.json)），展现充分预热后的真实满血吞吐（`Code C1–C32` 与 `Structured C1–C8/C32` 为 100% 全热、`Structured C16` 13/16 热、`Prose C1–C16` 100% 全热 / `C32` 17/32 热）。

#### sparkDash Prefill（`16K–256K`，`cachedTokens = 1`，`method = server`）
| 目标长度 | Official `1150`（隔离态）吞吐 | Official TTFT | MoonMath `2043`（重启热态对照）吞吐 | MoonMath TTFT |
|---:|---:|---:|---:|---:|
| **16K** | `13,782.83 tok/s` | `1,202.19 ms` | **`13,827.33 tok/s`** | `1,196.46 ms` |
| **32K** | `14,262.81 tok/s` | `2,315.98 ms` | **`14,409.27 tok/s`** | `2,289.14 ms` |
| **64K** | **`14,887.35 tok/s`** | `4,421.50 ms` | `13,373.49 tok/s` | `4,923.28 ms` |
| **128K** | `14,916.17 tok/s` | `8,810.68 ms` | **`15,022.87 tok/s`** | `8,758.59 ms` |
| **256K** | `14,887.00 tok/s` | `17,655.20 ms` | **`15,055.80 tok/s`** | `17,460.22 ms` |

#### sparkDash Decode（`Structured / Code / Prose` × `C1–C32`，`maxTokens = 400`，非思考，有效 `T = 1.0`）
| 负载类型 | 并发 | Official `1150`（空白隔离 · C2–C32 半冷）<br>聚合 / 单流均速 / 平均 TTFT | MoonMath `2043`（重启后热缓存生产态对照）<br>聚合 / 单流均速 / 平均 TTFT |
|---|---:|---:|---:|
| **Structured** | `C=1` | `173.63` / `173.63 tok/s` · `9.39 ms` | **`174.00`** / `174.00 tok/s` · **`7.22 ms`** |
| **Structured** | `C=2` | `260.62` / `132.68 tok/s` · `170.40 ms` | **`261.35`** / `131.37 tok/s` · **`16.10 ms`** |
| **Structured** | `C=4` | `379.21` / `102.00 tok/s` · `156.95 ms` | **`412.67`** / `108.40 tok/s` · **`69.27 ms`** |
| **Structured** | `C=8` | `506.14` / `68.22 tok/s` · `294.12 ms` | **`647.83`** / `84.80 tok/s` · **`139.31 ms`** |
| **Structured** | `C=16` | `764.00` / `52.64 tok/s` · `501.19 ms` | **`953.92`** / `66.07 tok/s` · **`288.25 ms`** <sub>(13/16 热)</sub> |
| **Structured** | `C=32` | `1,220.11` / `42.70 tok/s` · `800.18 ms` | **`1,483.80`** / `50.99 tok/s` · **`381.44 ms`** |
| **Code** | `C=1` | `155.09` / `155.09 tok/s` · `148.70 ms` | **`163.75`** / `163.75 tok/s` · **`23.31 ms`** |
| **Code** | `C=2` | `216.26` / `109.25 tok/s` · `140.74 ms` | `213.45` / `110.53 tok/s` · **`54.66 ms`** |
| **Code** | `C=4` | `275.47` / `71.81 tok/s` · `208.55 ms` | **`287.49`** / `76.41 tok/s` · **`62.55 ms`** |
| **Code** | `C=8` | `348.96` / `48.78 tok/s` · `325.89 ms` | **`398.72`** / `54.86 tok/s` · **`90.30 ms`** |
| **Code** | `C=16` | `470.46` / `34.55 tok/s` · `693.83 ms` | **`522.37`** / `38.47 tok/s` · **`153.63 ms`** |
| **Code** | `C=32` | `635.72` / `24.50 tok/s` · `1,118.76 ms` | **`793.53`** / `28.20 tok/s` · **`114.53 ms`** |
| **Prose** | `C=1` | **`87.44`** / `87.44 tok/s` · `9.28 ms` | `84.13` / `84.13 tok/s` · **`7.79 ms`** |
| **Prose** | `C=2` | **`130.73`** / `67.36 tok/s` · `188.58 ms` | `130.01` / `65.81 tok/s` · **`33.65 ms`** |
| **Prose** | `C=4` | `178.15` / `46.56 tok/s` · `114.13 ms` | **`191.32`** / `48.01 tok/s` · **`19.32 ms`** |
| **Prose** | `C=8` | `245.39` / `32.28 tok/s` · `251.08 ms` | **`265.66`** / `34.65 tok/s` · **`86.18 ms`** |
| **Prose** | `C=16` | `356.77` / `24.09 tok/s` · `451.12 ms` | **`385.54`** / `25.28 tok/s` · **`101.18 ms`** |
| **Prose** | `C=32` | `487.96` / `16.44 tok/s` · `836.41 ms` | **`500.51`** / `17.13 tok/s` · `1,008.54 ms` <sub>(17/32 热)</sub> |

### 3. Eval v2（L0–L2）· sparkDash 质量总分 · 可选无审核 MoonMath 验收

| 轨道 / 套件 | 实测结果 | 关键明细与口径 |
|---|---|---|
| **Eval v2 L0 `smoke`** | **PASS (`0`)** · 10/10 | 视觉 3/3；重启后 Official 冷 `996.1 ms` → 热 `30.3 ms`，MoonMath 冷 `1,007.3 ms` → 热 `30.7 ms` |
| **Eval v2 L1 `quality`** | **PASS (`0`)** · **0 单轮 WARN** | **0 云端费用**：`qeval` **140/150**（`70/75 × 2`，Δ `+0.00%`, `p=1.0`）；`GSM8K` **969/1000**（`484+485` vs 云 `973`，Δ `-0.40%`, `p=0.6291`） |
| **Eval v2 L2 `agent-soak`** | **43/43 功能全过** | 思考工具重放 PASS；12 轮 `lateMaxRepetition=0.0`；32K–600K 针测 **12/12**；`prefix/leaks=0`；`prefix64k` 冷 `4,877 ms` → 热 **`27.84 ms`**（仅单口 FEC lane +1） |
| **sparkDash 社区对榜（Official）** | **Default-6 `96.8%`**（5/5 阶段退出 `0`） | 1,238/1,238 题 0 错（CI `95.8–97.6%`：QA `100%` / Arith `100%` / GSM8K Plat `100%` / Track `99.5%` / Reason `93.5%` / MMLU-Pro `87.5%`）；Engram 行命中 **`74.65%`**；Prefill 16K–256K `13.78K–14.92K tok/s` |
| **可选无审 MoonMath（Phase 2）** | **6/6 无审 PASS** · C1 **`78.474 tok/s`** | `hardRefusals=0, softEvasion=0, steeringSidecar=false`；3 负载 C1 几何均速较 v2.5 **`+3.48%`**（`zh 63.79` / `local-prose 65.16` / `local-code 116.28`） |

---

## 🔥 六个让桌面集群起飞的工程决定

1. **三仓主线收敛 + `#1203` 原生 Rust BPE（生产代码 0 行手改）**
   `flashinfer@7519e887` 与 `hyperflare-recipes@a0b713e2` 彻底零补丁，`#540` SWA32 Warp 9 死锁修复合入主线，`#547` 经完整 3 轮 L3 验证（`Code C4 = 239.93 tok/s` 历史最高）正式解除隔离；`runtime` 合入 `#1203 FastByteLevelBpe` 将 32K/512K 分词压至 `0.20 / 0.80 ms`（bit-exact），直接把 32K/128K 热首字打进 **`17.50 / 32.12 ms`**。
2. **明确 `#1147` `disk 25GiB` + 80 张投机图的 KV 容量 vs 性能权衡（支持免重导调至 `7.41M – 10M+` KV）**
   默认 `ENGRAM_CACHE_SIZE="25GiB"` 触发 `#1147` `1/2` Engram 整表常驻内存（`24.3 GiB`），叠加 80 张投机图，在 **Official `3.80M` / MoonMath `3.59M`** GPU KV（`hostKvPages = 0`）下换取全并发吞吐与 Engram 命中率（`74.65%`）最优；**若需更大 KV 池，免重导即可在 `site/site.env` 将 `ENGRAM_CACHE_SIZE` 调低至 `24.3 GiB` 阈值以下并重启**——设为 `22GiB` 退回盘读行缓，同核实测 KV 从 `3.60M` 翻倍至 **`7.41M`**，进一步调至 `16GiB/8GiB` 按 `~1.16M tok/GiB` 估算可推至 **`~10M+`**（重导改 `14`/`32` 投机图 + `22GiB` 同机实测可达 **`10.03M – 10.35M`**）；严守三条红线：`--memory-limit` 不薄于 `-8GiB`、GB10 UMA 不开 `--kv-cache-extend ram`、长跑缩水先有序重启清 Slab（详见 [docs/50 §50.4.1](docs/50-deploy.md)）。
3. **25h+ 长跑不可回收 Slab 累积的有序重启根治法**
   连续运行 25h+ 后主秩不可回收 `SUnreclaim` 可涨至 `845 MiB`，把 KV 挤至略低于 `3.00M`；绝不放宽底线或刷分，执行一次四机有序重启（`rank 3 → 2 → 1 → 0`）使 `SUnreclaim` 回落 `365 MiB`（至 `480.5 MiB`），空闲 `MemAvailable` 恢复 `119.73–120.07 GiB`，KV 一次回升至 **`3.80M / 3.59M`**（[docs/70 §70.10](docs/70-troubleshooting.md)）。
4. **单端口 `:8100` 预分发切换 + 双权重缓存硬隔离**
   取消 `:8101` sidecar 代理，采用原生双权重单端口 `:8100`（客户端零改动）；强制 `--stage-only --tensor-parallel 4` 预分发验签 + `--prestaged` 启动（杜绝 CX7 在线分发通道冲突），永远主秩 rank 0 先排空 `90s` 再停 peers，Official 与 MoonMath 各自独占 `100G`/机 NVMe 前缀缓存。
5. **Safetensors 字节区间差量重建（省 ~98.5% 流量与 316 GiB 磁盘）**
   用官方 48 片当只读底本，25 片同哈希零下载建软链、23 差异片经 HTTP `Range` 仅拉 ~2.56 GB 补齐并整片回读校验 SHA256（[docs/45](docs/45-weight-delta-download.md)）。
6. **把 Fail-Fast 与冷/热缓存口径写进评测工具（Eval v2 + sparkDash）**
   Eval v2 L1 内置冻结官方云评分归档（**0 云端 API 费用**），每层自动锁死 7 项 `clamp_* = 0` 与四机硬件差分，硬失败立即停晋升；同时在 sparkDash 报告中明确标注新空白缓存下的 C2–C32 半冷预热陷阱，避免误判吞吐。

---

## 🚀 三行起跑 / AI 一键托管（三模式直达）

### 方式 A：交给 AI Agent 全自动部署（推荐，三选一直接复制）

把本仓库交给任意 AI Agent（Claude Code / Codex / Antigravity / …），按你的目标直接复制对应一句话，AI 会依据 [AI-RUNBOOK.md](AI-RUNBOOK.md) 自动设置 `DEPLOY_MODE`、规划备料、跑通 10 阶段状态机并在重启/刷固件等高危步骤停在 `exit 3` 等你确认：

1. **仅部署官方原版（默认推荐）**：
   ```text
   照 AI-RUNBOOK.md 在我的 4 台 DGX Spark 上部署 v2.6.0 官方原版（DEPLOY_MODE=official）到 Eval v2 验收，高危步骤停下来问我。
   ```
2. **仅部署无审核版（MoonMath，单权重上线 `:8100`）**：
   ```text
   照 AI-RUNBOOK.md 只部署 v2.6.0 无审核版（DEPLOY_MODE=moonmath）上线 :8100，没有官方底本请常规拉取 MoonMath 48 片并跑到 L0 + uncensored 验收。
   ```
3. **双权重都部署（省流量差量备料 ~2.56 GB + 单端口无损切换）**：
   ```text
   照 AI-RUNBOOK.md 部署 v2.6.0 双权重（DEPLOY_MODE=both），默认在线 moonmath（或 official）；node1 备好官方 48 片底本后按 docs/45 用差量法仅拉 ~2.56 GB 组装 MoonMath，两套核心都导出预分发并跑通往返切换与验收。
   ```

### 方式 B：手动三行起跑

```bash
cp site/site.env.example site/site.env                   # 设定 DEPLOY_MODE=official|moonmath|both 与节点信息
bash tools/export/build-hyperflare-runtime.sh            # 停服态：三仓锁定 + #1179/#1203 + 编译 + 同步四机
python3 -B tools/boot/hyperflare_ctl.py status           # 查看四机服务态 / GPU KV / serviceQPs=16
```

离线验证全部评测框架与双权重配置（无需集群在线）：
```bash
python3 -B -m unittest discover -s tools/eval_v2/tests -v
python3 -B -m unittest tools/sparkdash/test_sparkdash.py -v
```

---

## 🗺️ 十步复刻路线

| 阶段 | 文档 | 核心内容 |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | 架构全景、硬件清单、三模式配置与目录约定 |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | 无交换机 4×200G ConnectX-7 闭环布线、MTU 9000 与 RoCE GID 核验 |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` 内核、时钟上限与 64K UMA 防碎裂策略 |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | 三仓主线锁定、`#1179/#1203` 原生 BPE 与 `patches/v2.6/` 1 行测试补丁 |
| **45** | [docs/45-weight-delta-download.md](docs/45-weight-delta-download.md) | **Safetensors 权重差量下载与字节区间重建指南**（MoonMath 仅拉 ~2.56 GB，省 ~98.5%） |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 16K 闭环 + 80 张投机图三模式导出、`--stage-only --tensor-parallel 4` 预分发与 SASS 审计 |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | 单端口 `:8100` 三模式切换、`#1147` `disk 25GiB` 权衡、主秩先排空与 UMA `MemGuard` |
| **60** | [docs/60-gates.md](docs/60-gates.md) | **Eval v2（L0–L4 + 无审 62 题）+ sparkDash 社区对榜** + 冷/热缓存预热避坑 + 传统门兼容 |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | 实战排障档案（§70.10 含 `#1147`/`#1178`、25h+ Slab 有序重启、Fail-Fast 与预热陷阱） |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | 零依赖上游三仓版本雷达（绿灯静默、红灯精准推送升级窗口） |

版本定版规范见 [docs/80-versioning.md](docs/80-versioning.md)；收据链校验用 `python tools/lib/check-release.py --require-strict`。

---

## 📦 仓库边界与许可

- **包含**：三仓构建与 16K+80 图三模式导出脚本、单端口双权重控制器（`hyperflare_ctl.py` + `systemd` + `MemGuard`）、`patches/v2.6/` 1 行测试补丁、完整 **Eval v2（L0–L4 + 冻结官方云评分归档 + 62 题无审库）** 与 **sparkDash 对榜工具**、传统 `tools/gate/` 兼容套件、上游雷达、十三章中文手册（含 `docs/45` 差量下载指南）、strict 版本收据链。
- **不含**：模型权重（仅放 `node1`，按需常规拉取或走 `docs/45` 差量重建）、导出核心（按 [docs/40](docs/40-build-export.md) 自行导出）、GSM8K 原题文本（许可所限不分发，用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一键自转；云端评分归档已剔除含原题文本的 `http.jsonl`）。
- **质量与隐私承诺**：所有入库文件均通过 `bash tools/lib/selfcheck.sh`（语法 / LF / 双层脱敏黑名单）与 `python tools/lib/check-release.py --require-strict` 强校验。
- **诚实声明**：本配方在源 4×DGX Spark 生产集群全链实测通过，尚未在第二套独立裸机集群从零复验（各章均标明可信级别）。
- **许可**：本仓 MIT；上游 Hyperflare Apache-2.0（生产零补丁）；`qeval` 题库 MIT（knapcio）。
