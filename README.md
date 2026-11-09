# dgx-tp4-deepseek-flare

**4×DGX Spark（GB10）集群 · DeepSeek V4.1 Flash 1017 × Flare TP4 · 完整复刻配方库**

> **English quick look**: This repository replicates a production, frozen-baseline deployment of DeepSeek V4.1 Flash 1017 served by Flare with 4-way tensor parallelism across four DGX Spark (GB10) nodes. It carries everything from bare-metal prep (QSFP fabric ring, 64KiB kernel, firmware, GPU clocks) through runtime build, model re-export, serving bootstrap, to reproducible quality gates (qeval 71/75 vs official API, golden 294/300, needle-600k exact-token match) and performance gates (prefill ≈4.4–4.7k tok/s, decode c1 code ≈128 tok/s). Start at [docs/00-overview.md](docs/00-overview.md).

## 当前版本

| | |
|---|---|
| **版本** | **v1.1.0**（当前生产配置：S0 定版 + prefix-cache-disk；见下方特性段与 [CHANGELOG](CHANGELOG.md)） |
| 基座定版 | 2026-11-06 冻结 · **2026-11-08 转正 tier A（正式生产基座）** |
| 上游基线 | flare main `972e28e4` + host64 补丁 + 站点 CX7 补丁（有效源码 `b422c57f`） |
| runtime | `e2ee0ea4…026102`（SHA256） |
| 模型包 | `gb10-tp4-202611051842`（冻结时 tier B；定版后 tier A） |
| 服务 | 端口 8100 · 模型 `deepseek-v4.1-flash` · 4 秩 TP4 · KV ≈21.8M tokens（rank0） |
| 平台 | 内核 7.0.0-1019-nvidia-64k · CX7 28.50.1002 · BIOS 0ACUM028 · GPU 300–2500 MHz |

## 定版成果（S0：2026-11-06 冻结实测；2026-11-08 三线齐备转正 tier A，收据见 [releases/](releases/CURRENT.json)）

**转正判据**：① 质量 P1-v2 = PASS（门子项全过 + eqgate v2 语义门 9/9；逐字 16/18 保留为历史）② 性能 W11 收口（下表）③ 稳定性 soak-20261107T0817 干净跑满 24h（KV 21,277,312 全程 0% 偏差、零 rank exit、探针全绿）。身份不变：runtime `e2ee0ea4` + 包 `051842`。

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
| prefill tok/s | 4679 | 5015 | 5079 | 4933 |

| 指标 | c1 | c2 | c4 |
|---|---|---|---|
| decode code tok/s | 127.9 | 164.5 | 229.8 |
| decode prose tok/s | 77.0 | 109.0 | 158.3 |

C1 四格几何均值 86.5；c8（README 同款工具）210–218 tok/s；已知边界：128K prefill 较官方 README 低 ~10%。

## 特性：prefix-cache-disk 多机纯磁盘前缀缓存（v1.1.0，已转正生产配置）

**一句话**：KV 逐出的前缀 checkpoint 持久落盘本地 NVMe，服务重启后同会话首请求直接从盘恢复上下文，跳过全量 prefill。实测：600K 上下文重启后恢复 394,714 tokens 仅 **1 秒**（冷跑同题约 86 秒）；同款部署社区实证 1,044,058 tokens 恢复 2.98 秒。上限即包契约每请求 1,048,576 tokens。

**配置**（在 S0 argv 后追加三旗标，其余不动）：

```bash
--prefix-cache-memory 0 --prefix-cache-disk ~/.cache/flare/prefix-cache/main --prefix-cache-disk-limit 32GiB

# prefix-cache-disk 路径指向各机本地 NVMe（四机同路径）；limit 建议全池上限 1.5–2×，见 docs/50
```

**四门验收收据**（源集群实测，复刻方按 [docs/60 §四门微套件](docs/60-gates.md) 自验）：
| 门 | 结果 |
|---|---|
| G1 正确性 | qeval 24/25（与 S0 同失败集）；needle 600K 双 PASS；长对话 10/10 health 200 |
| G2 落盘 | 85 条 / 1.6GB 首日（limit 32GiB 用量 5%）；跨重启命中：恢复 394,714 tokens / 墙钟 1s / fetch_failed=0 |
| G3 干扰 | prefill 三档全持平；C1 四格几何 +3.55%（其中 code-nt +11.6% 经三靴分解为基线侧靴间漂移，非本特性收益） |
| G4 稳定性 | KV 21,277,312 → 20,811,264（−1.8%，staging 代价）；staging 常驻 ≈344 MB/机 |

**机制与约束**（部署必读，详见 [docs/50 §prefix-cache-disk](docs/50-deploy.md)）：
- 多机包强制 `--prefix-cache-memory 0`（非 0 拒启）；四机必须**同参同路径**（orbit 转发同一 argv，各机 home 同路径即满足）；生效 limit = 各机最小值
- 前提：内核 io_uring 可用（`/proc/sys/kernel/io_uring_disabled` = 0）；记录目录必须在**本地 NVMe**（O_DIRECT 直写，禁放 NFS/BeeGFS 等网络文件系统）
- 写入：前缀 checkpoint 发布即后台流式落盘（io_uring + O_DIRECT、8MiB 分块、不污染 page cache）；正常停服即已提交；极端断电最多退回上一个已 commit 检查点（缺口重算补上，代价几秒，不是错误）
- 命中：逐字节 token 前缀匹配，恢复最深一致点；客户端历史被改写（如 auto-compact）则退到最深一致处
- 命名空间：按“包身份+投机状态模式+布局指纹”隔离——换包/重导出自动换命名空间不误读旧记录；记录目录随包退役同删
- 容量：KV ≈890 B/token/机 ⇒ 全池镜像上限 ≈17.6 GiB/机；记录树有链式重复、占用超线性 ⇒ 建议 limit = 全池上限 1.5–2×（本站取 32GiB/机）；出盘速率实测 ~570 MB/s/机
- 回滚：删三旗标按原 argv 重启即可，无残留（记录目录可留可删）

> 状态备注：S1 已获批准转正为生产配置；其 24h 浸泡（soak-20261108T1030）进行中，2026-11-09 10:52 达标后补正式声明。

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

**升级已部署集群（如 S0 → v1.1.0 启用 prefix-cache-disk）**

```text
本集群已按本仓库旧版部署且服务在线。请照 AI-RUNBOOK.md 升级到当前 main：
git pull 后按 docs/50 整组停服，用更新后的 boot 模板起服（prefix-cache-disk 三旗标已内置），
再按 docs/60 §60.7.5 四门微套件验收。前提不满足（io_uring/本地 NVMe）时按护栏提示处置；
动手前先把回滚路径讲给我听。
```

</details>

## 复刻路线

**8 步**：站点配置 → [10 环网](docs/10-fabric.md) → [20 主机底座](docs/20-host-platform.md) → [30 源码与补丁](docs/30-upstream-patches.md) → [40 构建与导出](docs/40-build-export.md) → [50 部署启动](docs/50-deploy.md) → [60 验收](docs/60-gates.md) → [70 排障](docs/70-troubleshooting.md)。总览：[docs/00](docs/00-overview.md)。

不达标排查调优 → [docs/70](docs/70-troubleshooting.md)（症状→判别→根因→处置）。发新版本走 main 线：[docs/80](docs/80-versioning.md)；定版校验收据链用 `python tools/lib/check-release.py`（只读；旧代收据自动降级，新代收据须含 artifacts/quality/perf/environment/promotion 段）。

## 快速开始（三行）

```bash
cp site/site.env.example site/site.env   # 填你的节点/地址/路径（占位符未替换工具会拒跑）
bash -c 'source tools/lib/site.sh && echo OK'
cd env && bash bootstrap.sh              # 无外网：先按 env/WHEELHOUSE.md 自助生成 wheelhouse 再 bootstrap-offline.sh
```

## 从旧版本升级（已部署集群）

以 S0（≤v1.0.0）→ v1.1.0 启用 prefix-cache-disk 为例——**argv-only 变更：无重导出、无换核、runtime/包身份不变**：

```bash
git pull origin main     # 配方仓库快进（你的 site.env / deploy/ 状态是本地文件，不受影响）
```

1. **整组停服**（STOP 纪律，[docs/50 §50.5](docs/50-deploy.md)——不单独恢复秩）
2. **前提自查**：`cat /proc/sys/kernel/io_uring_disabled` = 0；记录目录（默认 `~/.cache/flare/prefix-cache/main`）在本地 NVMe
3. **用更新后的 boot 模板起服**——三旗标已默认内置，G4 护栏自动检查前提（不满足拒启并指路）
4. **跑 [docs/60 §60.7.5](docs/60-gates.md) 四门微套件验收**
5. 回滚 = 删三旗标按原 argv 重启，无残留；KV −1.8%（staging 常驻）是预期行为不是故障

> 配方仓库**不做本地修改**（要走 [docs/80](docs/80-versioning.md) 定版流程）——因此升级永远是快进 pull，不会遇到冲突/rebase。

## 仓库含什么 / 不含什么

**含**：验收量具全套（含官方 API 冻结基线副本）、导出/构建/启动/观测脚本（站点参数化）、上游补丁（host64/站点CX7/export-econ）、题集与黄金集、十章中文手册、版本收据链。

**不含**：模型权重（你方自备）、489GB 导出包（按 [docs/40](docs/40-build-export.md) 自行重导出）、GSM8K 数据（微软许可，用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一条命令自转）。

## 许可与边界

- 本仓 MIT；上游 flare Apache-2.0（补丁以 patch 文件分发）；qeval 题库 MIT（knapcio）
- 本地维护，**开源推送须经所有者授权**（先过 selfcheck 黑名单终扫）
- 诚实声明：源集群 SOP 未在第二套裸机全链复验（各章有可信级别标注）；NaN 根因仍开放（有部分止损）
