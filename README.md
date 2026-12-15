<div align="center">

**简体中文** · [English](README_EN.md)

# ⚡ dgx-tp4-deepseek-flare

**四台桌面机 · 四根铜缆 · 零交换机 · 一份权重同时跑原版与无审双入口**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 WARMIND-DUO × Hyperflare TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.3.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214%20DUO-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Dual Mode](https://img.shields.io/badge/dual--port-%3A8100%200.0%20%7C%20%3A8101%201.0-FF4081?style=flat-square&labelColor=0D1117)](tools/boot/uncensored_proxy.py)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Quality](https://img.shields.io/badge/quality%20%26%20stress-ALL%20PASS%20%2820%2F20%29-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.3-warmind-duo/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[快速开始](#-三行起跑--ai-一键托管) · [实测成绩](#-硬核成绩单v230) · [单核双模](#-一核双口原版与无审并发混跑) · [工程决定](#-六个让桌面集群起飞的工程决定) · [并发甜品区](#-32c-集群并发甜品区) · [完整手册](#-九步复刻路线) · [版本收据](releases/CURRENT.json)

</div>

---

> **一句话说透 `v2.3.0`**：不用 InfiniBand 交换机，也不用维护两套 250+ GiB 导出核心反复停服切换。本配方将 **`jcartu/WARMIND-1214-Steering-Sidecar`**（仅 `668 KiB`）编进唯一的 **`DeepSeek-V4.1-Flash-1214`** TP4 闭环核心——**显存仅增 `+0.02 GiB`，一份权重同时对外提供 `:8100` 原版（`steering_scale=0.0`）与 `:8101` 纯 `asyncio` 无审反代（`steering_scale=1.0`）**，跨 scale 前缀缓存密码学严格隔离零串味；配合 **64K UMA 启动前整理 + `vm.min_free_kbytes=262144`**，在 4× NVIDIA DGX Spark 上实测 **10.03M tokens 单卡 GPU KV 池 + 577.2 tok/s C32 高并发 + 12.7K tok/s 冷 Prefill + 20 路极限混合压测 0 错全过**。

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │    MTU 9000 · RoCEv2 GID 3 · 0 Switch    │
                    └──────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · 主控)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 原版 (scale=0.0)  │              │  100G NVMe Prefix Cache  │
        │  :8101 无审 (scale=1.0)  │              │  22G Disk Engram         │
        │  475G HF 权重（仅此单存）  │              │  零原始权重冗余           │
        │  10.03M GPU KV · MemGuard│              │  64K UMA Defrag + sysctl │
        └────────────▲─────────────┘              └────────────▲─────────────┘
                     │ 200G DAC                                │ 200G DAC
                     ▼                                         ▼
        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 4 (Rank 3)         │◄────────────►│  Node 3 (Rank 2)         │
        │  100G NVMe Prefix Cache  │              │  100G NVMe Prefix Cache  │
        │  22G Disk Engram         │              │  22G Disk Engram         │
        │  零原始权重冗余           │              │  零原始权重冗余           │
        └──────────────────────────┘              └──────────────────────────┘
```

---

## ⚡ 核心仪表盘（`v2.3.0` · 2026-12-15 冻结定版）

| 高并发极限 (`project-8k C=32`) | 单流思考 (`project-8k C=1`) | 冷 Prefill (`128K`) | 单卡 GPU KV 容量 | `GSM8K`（对齐 1214 官方云） | 20 路混合暗病压测 |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`577.2 tok/s`**<br><sub>官方基准 115.3% · 较 v2.2 +1.5%</sub> | **`99.55 tok/s`**<br><sub>较 v2.2 +5.5% · 编码 C1 `112.4`</sub> | **`12,745 tok/s`**<br><sub>官方基准 109.3% · 0/1 参零损耗</sub> | **`10,034,176 tok`**<br><sub>线上稳态 9.89M + 400G NVMe</sub> | **`96.2–96.4%`**<br><sub>McNemar `p=0.77/1.00` · 0 错</sub> | **`20/20 PASS`**<br><sub>45.32s · 64K+128K+思考+工具</sub> |

---

## 🧬 当前生产配方指纹

<details open>
<summary><b>点击展开 / 折叠完整身份锚（对应 <code>config/recipe.env</code> 与 <code>releases/CURRENT.json</code>）</b></summary>

| 维度 | 冻结锚点 |
|---|---|
| **版本与收据** | **`v2.3.0`**（tier C 定版 · [receipt.json](releases/2026-12-15-v2.3-warmind-duo/receipt.json) · [CHANGELOG](CHANGELOG.md)） |
| **基座与 Sidecar** | **`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`，475.26 GiB，**仅 node1 存放**）+ **`jcartu/WARMIND-1214-Steering-Sidecar`**（`684,164 B`，SHA256 `eef3a7cb…21b3f`，显存增量 `+0.02 GiB`） |
| **上游三仓** | `NVIDIA/hyperflare-inference@c9c0c364` (+6 PR) · `local-inference-lab/flashinfer@03328b4a`（已合入 `#455/#456` +2 PR）· `local-inference-lab/hyperflare-recipes@58c86ad8`（已合入 `#377` `alpha_tensor` +`#299`） |
| **站点补丁** | **`flashinfer` 零补丁**；[patches/v2.3/](patches/v2.3/README.md) 仅 4 件极简补丁：`runtime` 3 件（`FLARE_ENGRAM_IO_DEPTH=1024`、`ToolChoice::Named`、1 行 `#884/#826` 桥接）+ `recipes` 1 件（1 行补 `#429` 漏导 `candidate_inputs`） |
| **构建参考锚** | `flare` SHA256 `b6b19542…f433e9` · 单核 DUO `gb10-tp4-202612150730`（16K 闭环 `ring_rsag_allreduce=True` + `--steering-sidecar`，固定显存 `74.55 GiB`） |
| **双端口入口** | **`:8100`** 原生 `flare`（默认 `steering_scale=0.0` 官方等价）· **`:8101`** [tools/boot/uncensored_proxy.py](tools/boot/uncensored_proxy.py)（纯标准库 `asyncio`，`backlog=256`，自动注入 `steering_scale=1.0`，C32 突发 `32/32 in 3.52s`） |
| **运行与护栏** | 4× `systemd` user units（`Restart=no` · `TimeoutStopSec=120`）+ UMA `MemGuard`（软 4 GiB / 硬 2.5 GiB `SIGKILL`）+ 启动前四机 UMA 整理（[gb10-uma-defrag.sh](tools/system/gb10-uma-defrag.sh)）+ `/etc/sysctl.d/99-gb10-uma.conf`（`vm.min_free_kbytes=262144`） |
| **存储与内存** | `22 GiB` 磁盘 Engram（8 workers）+ 每节点 `100G` NVMe 前缀盘缓（`--prefix-cache-drain-on-shutdown=90s`）· 在线稳态 `MemAvailable = 9.33–9.95 GiB` |
| **硬件底座** | 内核 `7.0.0-1019-nvidia-64k` · 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 一核双口：原版与无审并发混跑

不再需要为了切换无审核模型停服 60 秒、在磁盘保留两份 250+ GiB 导出核。DUO 核心在 `/v1/models` 原生声明 `core_parameters: [{name: "steering_scale", default: 0.0, range: [0.0, 1.0]}]`：

- **常规接入（官方原版等价）**：直接连 **`http://<node1>:8100/v1`**，无需任何额外字段，默认 `steering_scale = 0.0`。
- **零改客户端无缝无审**：连 **`http://<node1>:8101/v1`**（`hyperflare-uncensored-proxy.service`），透明注入 `core_parameters.steering_scale = 1.0` 并支持 SSE 流式透传（若客户端已显式传值则尊重客户端覆盖）。
- **单端口按请求控制**：也可以直接向 `:8100/v1/chat/completions` 传 `"core_parameters": {"steering_scale": 1.0}`。
- **跨 scale 缓存密码学严格隔离**：实测同一运行实例交替请求同一 4K Prompt：`s=0.0` 热命中 `4,017/4,026` → 切 `s=1.0` 跨命中 **`0`** → `s=1.0` 热命中 `4,027` → `s=1.5` 自动 clamp 命中 `4,027` → 回 `s=0.0` 仍命中 `4,027`，**GPU KV 与 NVMe 盘缓零串味**。

> **网关/客户端接入避坑（如 CPAMC / OneAPI）**：Hyperflare 接受 `reasoning_effort` 为 `none / minimal / low / medium / high / xhigh / max`，但传 `"auto"` 会返回 **HTTP 400**（请在网关思考配置中取消勾选 `auto`）；同时生产流量避免非必要传 `top_logprobs`（见 [docs/70 §70.9](docs/70-troubleshooting.md)）。

---

## 📊 硬核成绩单（`v2.3.0`）

> 所有质量基准均已对齐最新 **DeepSeek 官方 1214 云 API（`deepseek-flash`：`qeval 71/75`、`GSM8K 483/500 = 96.6%`）**；性能数据在四机干净重启后实测，原始证据归档于 [releases/2026-12-15-v2.3-warmind-duo/receipt.json](releases/2026-12-15-v2.3-warmind-duo/receipt.json)。

### 1. 性能门：**7/7 官方 GB10 格全员 `stable_gain: true`**（重启态 vs 长跑态实测）

#### 冷 Prefill 吞吐（tok/s）
| 上下文长度 | 官方 GB10 基准 | `v2.2.0` (独立 1214) | `v2.3.0` (长跑态) | **`v2.3.0` (重启态现役)** | 重启恢复 | 相对官方基准 |
|---:|---:|---:|---:|---:|---:|---:|
| **8K** | 9,710.0 | 10,633.0 | 9,886.2 | **`9,971.4`** | +0.9% | **102.7%** |
| **32K** | 11,337.0 | 13,084.3 | 12,093.1 | **`12,401.0`** | **+2.6%** | **109.4%** |
| **128K** | 11,658.0 | 13,308.3 | 12,319.9 | **`12,745.1`** | **+3.5%** | **109.3%** |

<sub>注：DUO 核心为在 Layer 4–36 注入 steering vector，取消了该段 residual add 融合，冷 Prefill 较独立核低 ~4.2%；`scale=1.0` 与 `scale=0.0` 吞吐差异在 ±0.5% 内。</sub>

#### Decode 吞吐（tok/s，MTP `drafts=7`，`alpha=1.0`）
| 负载场景 | `C=1` | `C=4` | `C=16` | `C=32` | 亮点与对比 |
|---|---:|---:|---:|---:|---|
| **`project-8k`（8K 思考）** | **`99.55`** | **`199.40`** | **`382.08`** | **`577.22`** | C1 较 v2.2 **+5.5%**，较长跑态 **+9.1%**；C32 达 **115.3% 官方基准** |
| **`local-code`（非思考代码）** | **`112.36`** | **`234.90`** | **`464.66`** | — | C1 较长跑态 **+5.1%**；C4 刷新历史新高 **`234.90`** |

### 2. 质量与抗压门：**全绿通过（A/B/C 三臂严控变量 + 1214 官方云基准）**

| 验收门 | DUO `scale=0.0`（原版） | DUO `scale=1.0`（无审） | 官方 1214 云参考 / 判据 |
|---|---|---|---|
| **`qeval`（75 题）** | **`71 / 75`**（一致率 `97.3%`） | **`70 / 75`**（一致率 `96.0%`） | 官方云 `71/75`（94.7%） |
| **`GSM8K`（500 题）** | **`96.2% / 96.4%`**（`481 / 482`） | **`96.0%`**（`480/500`） | 官方云 `483/500 (96.6%)`，McNemar `p = 0.77 / 1.00 / 0.63` |
| **`needle 600k`** | **PASS（`31.54 s`）** | **PASS（`30.44 s`）** | `prompt_tokens = 394,714` 逐位严格一致 |
| **`eqgate_v2 ×3`** | **`20/20 × 3`** | **`20/20 × 3`** | 隔离与公网切流后 100% 语义稳定 |
| **`tool_gate`（20 场景 × 2 温）** | **PASS（`0 脱轨`）** | **`20/20 @ T=0.0 & 0.3`** | 无 `dsml.rs` 补丁，原生严格工具调用 |
| **跨 scale 缓存隔离** | `s=0.0` 热命中 `4,017` | `s=1.0` 跨命中 **`0`** | 同实例混跑零串味，`s=1.5` 正确 clamp 至 `1.0` |
| **20 路极限混合压测** | **`20/20 PASS`（`45.32 s`，0 错）** | 并发含 64K@0.0 + 128K@1.0 + 12× 思考 + 6× 强制 Named Tool | 脚本固化于 [tools/perf/mixed_stress_probe.py](tools/perf/mixed_stress_probe.py) |
| **`:8101` C32 并发突发** | — | **`32/32 PASS`（`3.52 s`）** | 纯 `asyncio` 反代 `backlog=256`，零连接丢弃 |

---

## 🎯 32c 集群并发甜品区

配 `--max-concurrency 32` 的意义不是前台跑满 32 路，而是**顶住突发不拒服、后台批处理能吃满算力**。结合 `v2.3.0` 实测曲线：

| 并发档位 | `local-code` 单路速度 | `project-8k` 单路速度 | 最佳定位 |
| :---: | :---: | :---: |---|
| **`C = 1`** | `112.4 tok/s` | `99.6 tok/s` | 极致单流（带宽吃满，思考接近百速） |
| **`C = 2 ~ 4`** | **`59 ~ 80 tok/s`** | **`50 ~ 72 tok/s`** | 🏆 **前台交互黄金甜品区**：总吞吐翻倍，4 个 Agent 并行依然飞快 |
| **`C = 4 ~ 8`** | **`40 ~ 59 tok/s`** | **`36 ~ 50 tok/s`** | 🚀 **多子代理协同甜品区**：Swarm / 代码库并行调研性价比最高 |
| **`C = 16 ~ 32`** | `29.0 tok/s` | `18.0 ~ 23.9 tok/s` | 🏭 **后台批处理档**：总吞吐冲至 **`577.2 tok/s`**，适合离线评测/批量任务 |

> **日常编码 Agent 优先看什么指标？** 按体感权重排序：① **32K–128K Prefill + 前缀缓存命中率**（决定每轮调工具的 TTFT 等待）；② **`project-8k` & `local-code` 的 `C1/C4`**（决定思考与改 diff 速度）；③ **MTP 接受长度**；④ **`tool_gate` 零脱轨 + 20 路混合压测零暗病**（决定长链路不翻车）。

---

## 🔥 六个让桌面集群起飞的工程决定

1. **单核双模（`+0.02 GiB` 省下 250+ GiB 空间与 60s 切服停机）**
   A/B/C 三臂严控变量实测证明：DUO `0.0` 在 `qeval`、`GSM8K`、`needle 600k`、`tool_gate` 上与官方 1214 云与独立原版统计等价，`project-8k` Decode 反而反超独立旧核；配合 `:8101` 纯 `asyncio` 反代（`backlog=256`，替换掉会在 C32 丢包的 Python `ThreadingHTTPServer`），单套权重同时满足合规生产与无审研究，直接清退两份旧核释放 `1.26 TiB`。
2. **定位并根治 GB10 64K UMA 长跑衰退（白捡 `+20.5%` KV 与 `+9.1%` C1）**
   对比长跑态与干净重启态：未重启时 4 节点 `>=1 MiB` 高阶连续物理页碎裂从 `99.9%` 掉到 `80.3–95.2%`（`compact_fail=721`、`allocstall_movable=26792`），内核 `Slab` 膨胀至 `1.67 GiB/节点`，导致 GPU KV 缩水 `11.6–20.5%`、全 10 项吞吐下降 `0.9–9.1%`。**正确治法**：坚持 `64 KiB` 内核（绝不退回 4K、不给 Hyperflare 静态分配器装 vLLM 的第三方 `nvidia-uvm` DKMS），起服前四机自动执行 `drop_caches=3 + compact_memory=1`（[gb10-uma-defrag.sh](tools/system/gb10-uma-defrag.sh)），并持久化 `vm.min_free_kbytes = 262144` 让 `kswapd` 平滑后台回收；跑满 2–4 周如 `SUnreclaim` 累积则花 90s 干净重启。
3. **15 分钟快测 + 20 路极限混合暗病压测**
   把耗时 2+ 小时的旧串行评测精简为 15 分钟快测矩阵（`8K/32K/128K` Prefill + `project-8k C1/C4/C16/C32` + `local-code C1/C4/C16` + C=16 并发 `GSM8K`）外加 45 秒 20 路极限混合探针（[mixed_stress_probe.py](tools/perf/mixed_stress_probe.py)），同时暴露长上下文 OOM、跨 scale 串味、RoCE 环网卡死与工具脱轨暗病。
4. **单机存权 + 千兆满速零 OOM 拉取（`1.2 Gbps` / `131.6 MB/s`）**
   Hyperflare TP4 导出仅 Rank 0 读原始权重，Peer 节点零原始权重（四机立省 1.4+ TiB）。下载脚本配合 `POSIX_FADV_DONTNEED` + `2.2 GiB` cgroup 锁死页缓存，在线服务不停机也能满速拉取 475 GiB（[docs/70 §70.8](docs/70-troubleshooting.md)）。
5. **最小化补丁纪律（[patches/v2.3/](patches/v2.3/README.md)）**
   `flashinfer@03328b4a`（已原生吸收 `#455/#456`）零补丁；`runtime` 仅 3 件极简补丁（`FLARE_ENGRAM_IO_DEPTH=1024`、`ToolChoice::Named`、1 行 `#884/#826` 桥接），`recipes` 仅 1 行补漏导 `candidate_inputs`。无 `dsml.rs` 兜底补丁原生通过严格 `tool_gate`。
6. **把 UMA 红线写进制度，而不是靠人肉盯盘**
   四机统一 `systemd` user units（`Restart=no` 严防单秩自启污染环网，`TimeoutStopSec=120` 配合 `drain=90s` 优雅刷盘）+ 独立 `prod_memguard.sh`（软 4 GiB 优雅停服 / 硬 2.5 GiB `SIGKILL`），`:8101` 通过 `BindsTo=hyperflare-tp4.service` 随主服务联动启停。

---

## 🚀 三行起跑 / AI 一键托管

### 方式 A：交给 AI Agent 全自动部署（推荐）

把本仓库交给任意 AI Agent（Claude Code / Codex / Antigravity / …），只需发一句话：

```text
照 AI-RUNBOOK.md 部署到验收
```

Agent 会通过 `tools/pilot/pilot.sh` 11 阶段状态机自动推进（站点配置 → 预检 → 环网 → 64k 内核 → 固件 → 三仓构建 → 16K 导出 → systemd 起服 → 质量门 → 浸泡）；涉及逐机重启或固件刷写等高危动作时自动停在 `exit 3` 人工确认门等你拍板。

### 方式 B：手动三行起跑

```bash
cp site/site.env.example site/site.env                  # 填写你的节点/地址/路径（占位符未改会拒绝执行）
bash tools/system/gb10-uma-defrag.sh --install-sysctl   # 四机一次性持久化 vm.min_free_kbytes=262144 并整理 UMA
bash tools/export/build-hyperflare-runtime.sh           # 停服态：三仓拉取 + 过审PR + patches/v2.3 + 编译 + 分发
```

> **导出 WARMIND-DUO 提示**：向 `ignition export` 传入本地 `1214` snapshot 路径、显式加 `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214` 与 `--steering-sidecar /path/to/warmind-1214-steering.safetensors`；导出后在 Rank 0 拉起 [tools/boot/uncensored_proxy.py](tools/boot/uncensored_proxy.py) 监听 `:8101`，并用 [tools/perf/mixed_stress_probe.py](tools/perf/mixed_stress_probe.py) 45 秒一键体检全栈暗病。

---

## 🗺️ 九步复刻路线

| 阶段 | 文档 | 核心内容 |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | 架构全景、硬件清单与目录约定 |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | 无交换机 4×200G ConnectX-7 闭环布线、MTU 9000 与 RoCE GID 核验 |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` 内核、时钟上限、UMA 防碎裂策略 |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | 三仓源码锁定与 `patches/v2.3/` 极简补丁说明 |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 编译 `flare`、16K 闭环 DUO 核心导出与签名密钥同步 |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | `systemd` + UMA `MemGuard` + 100G NVMe 前缀盘缓 + `:8101` 双口起服 |
| **60** | [docs/60-gates.md](docs/60-gates.md) | 质量门（对齐官方 1214 云、`tool_gate`、`eqgate_v2`）与 20 路混合压测 |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | 真实踩坑档案：单核双模、64K UMA 碎裂根治、CPAMC `auto` 避坑与 32c 甜品区 |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | 上游三仓版本雷达（绿灯静默、红灯精准推送升级窗口） |

版本定版规范见 [docs/80-versioning.md](docs/80-versioning.md)；收据链校验用 `python tools/lib/check-release.py --require-strict`。

---

## 📦 仓库边界与许可

- **包含**：三仓构建与 16K 闭环导出脚本、`systemd` + `MemGuard` + `:8101` 纯 `asyncio` 无审反代模板、`gb10-uma-defrag.sh` 内存整理与 sysctl 工具、`patches/v2.3/` 极简补丁、全套验收量具（含 `tool_gate.py` 与 20 路 `mixed_stress_probe.py`）、上游雷达套件、十二章中文手册、strict 版本收据链。
- **不含**：模型权重（仅需下到 node1）、Sidecar 权重文件（从 HuggingFace `jcartu/WARMIND-1214-Steering-Sidecar` 拉取校验 SHA256）、导出核心（按 [docs/40](docs/40-build-export.md) 自行导出）、GSM8K 数据（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一键自转）。
- **质量与隐私承诺**：所有入库文件均通过 `tools/lib/selfcheck.sh`（语法 / CRLF / 脱敏黑名单）与 `check-release.py --require-strict` 双重校验。
- **诚实声明**：本配方在源 4×DGX Spark 生产集群全链实测通过，尚未在第二套独立裸机集群从零复验（各章均标明可信级别）。
- **许可**：本仓 MIT；上游 Hyperflare Apache-2.0（补丁以 patch 分发）；qeval 题库 MIT（knapcio）。
