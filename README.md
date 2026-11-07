# dgx-tp4-deepseek-flare

**4×DGX Spark（GB10）集群 · DeepSeek V4.1 Flash 1017 × Flare TP4 · 完整复刻配方库**

> **English quick look**: This repository replicates a production, frozen-baseline deployment of DeepSeek V4.1 Flash 1017 served by Flare with 4-way tensor parallelism across four DGX Spark (GB10) nodes. It carries everything from bare-metal prep (QSFP fabric ring, 64KiB kernel, firmware, GPU clocks) through runtime build, model re-export, serving bootstrap, to reproducible quality gates (qeval 71/75 vs official API, golden 294/300, needle-600k exact-token match) and performance gates (prefill ≈4.4–4.7k tok/s, decode c1 code ≈128 tok/s). Start at [docs/00-overview.md](docs/00-overview.md).

## 当前版本

| | |
|---|---|
| **版本** | **v1.0.0-rc**（正式 v1.0.0 待 24h 浸泡达标与所有者 promotion 批准） |
| 基座冻结 | 2026-11-06（rc 收据定版 2026-11-07） |
| 上游基线 | flare main `972e28e4` + host64 补丁 + 站点 CX7 补丁（有效源码 `b422c57f`） |
| runtime | `e2ee0ea4…026102`（SHA256） |
| 模型包 | `gb10-tp4-202611051842`（tier B：包沿用、runtime 混合源码不重导出） |
| 服务 | 端口 8100 · 模型 `deepseek-v4.1-flash` · 4 秩 TP4 · KV ≈21.8M tokens（rank0） |
| 平台 | 内核 7.0.0-1019-nvidia-64k · CX7 28.50.1002 · BIOS 0ACUM028 · GPU 300–2500 MHz |

## 定版成果（2026-11-06 冻结基座实测，收据见 [releases/](releases/CURRENT.json)）

**质量门**

| 门 | 结果 | 说明 |
|---|---|---|
| golden v1.1（300 题） | **294 / 300** | 完整门阈值 ≥290 |
| qeval（75 题） | **71 / 75** | 与官方云 API 同分同失败集；一致率 98.7% |
| eqgate v2（语义门） | **17 / 18**（v1 口径）· **P1-v2 = PASS** | capture 20/20 + verify 9/9；json_sq10 围栏偏差已登记（夹具偏差非模型错误） |
| needle 600k | **PASS** | prompt_tokens 394,714 与官方云逐 token 相等（tokenizer 指纹） |
| GSM8K | p = 0.8238（479 vs 481） | 配对 McNemar，无显著差异 |

**性能门**（源集群参考值；复刻集群以自身首测建基线）

| 指标 | 8K | 32K | 64K | 128K |
|---|---|---|---|---|
| prefill tok/s | 4679 | 4667 | 4630 | 4394 |

| 指标 | c1 | c2 | c4 |
|---|---|---|---|
| decode code tok/s | 127.9 | 164.5 | 229.8 |
| decode prose tok/s | 77.0 | 109.0 | 158.3 |

C1 四格几何均值 86.5；c8（README 同款工具）210–218 tok/s；已知边界：128K prefill 较官方 README 低 ~10%。

## AI 驱动部署（推荐路径）

把仓库交给任意 AI agent（Claude Code / Codex / …），对它说一句：

> 照 AI-RUNBOOK.md 部署到验收

agent 会通过 `tools/pilot/pilot.sh` 状态机自主推进 11 个阶段（站点配置→预检→环网→内核 64k→固件→工具链→构建→导出→起服→质量门→浸泡）；高危动作（逐机重启/固件刷写）内置人工确认门（exit 3 = agent 必须先问你）；卡住时按 docs/70 排障树自愈，两次失败即向你求助。你只需要：填一次 `site/site.env`，以及回应确认门。

<details>
<summary>📋 参考启动提示词（复制即用；按需裁剪）</summary>

**标准全流程（推荐）**

```text
请阅读本仓库的 AI-RUNBOOK.md，然后按它部署到验收：
用 tools/pilot/pilot.sh 驱动（status → next → run next 循环），
退出码 3 时停下来向我确认，两次修不好就报告 deploy/state.json 摘要求助。
集群信息在 site/site.env（已填好）。
```

**首次部署（我还没填 site.env）**

```text
请阅读 AI-RUNBOOK.md 帮我完成部署。第一步先带我填 site/site.env：
从四台机的实际信息（SSH 地址/主机名/路径）逐键确认后再继续。
之后照 pilot 状态机推进到质量门验收。
```

**只跑部分阶段（例如只验收）**

```text
服务已经在线。请照 AI-RUNBOOK.md 用 pilot 只跑阶段 9（质量门），
GSM8K 数据路径在 site/site.env。结果 ALIGNED 才算完成。
```

**断点续跑（上次中途断了）**

```text
请照 AI-RUNBOOK.md 先 pilot.sh status 看进度，从当前阶段继续部署到验收。
```

</details>

## 复刻路线

**8 步**：站点配置 → [10 环网](docs/10-fabric.md) → [20 主机底座](docs/20-host-platform.md) → [30 源码与补丁](docs/30-upstream-patches.md) → [40 构建与导出](docs/40-build-export.md) → [50 部署启动](docs/50-deploy.md) → [60 验收](docs/60-gates.md) → [70 排障](docs/70-troubleshooting.md)。总览：[docs/00](docs/00-overview.md)。

不达标排查调优 → [docs/70](docs/70-troubleshooting.md)（症状→判别→根因→处置）。发新版本走 main 线：[docs/80](docs/80-versioning.md)。

## 快速开始（三行）

```bash
cp site/site.env.example site/site.env   # 填你的节点/地址/路径（占位符未替换工具会拒跑）
bash -c 'source tools/lib/site.sh && echo OK'
cd env && bash bootstrap.sh              # 或 bootstrap-offline.sh <wheelhouse>（网盘）
```

## 仓库含什么 / 不含什么

**含**：验收量具全套（含官方 API 冻结基线副本）、导出/构建/启动/观测脚本（站点参数化）、上游补丁（host64/站点CX7/export-econ）、题集与黄金集、十章中文手册、版本收据链。

**不含**：模型权重（你方自备）、489GB 导出包（按 [docs/40](docs/40-build-export.md) 自行重导出）、GSM8K 数据（微软许可，网盘/自转，见 [evals/PROVENANCE.md](evals/PROVENANCE.md)）、uv.lock（待设备窗口生成，见 [docs/90 §C1](docs/90-appendix.md)）。

## 许可与边界

- 本仓 MIT；上游 flare Apache-2.0（补丁以 patch 文件分发）；qeval 题库 MIT（knapcio）
- 本地维护，**开源推送须经所有者授权**（先过 selfcheck 黑名单终扫）
- 诚实声明：源集群 SOP 未在第二套裸机全链复验（各章有可信级别标注）；NaN 根因仍开放（有部分止损）
