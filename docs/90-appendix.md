# 90 — 附录：许可 / 敏感物 / 未复验清单

> 可信级别：✅ 许可与敏感物清单逐项核过（2026-12-27 `v2.7.0` 复核）；⚠️ 未复验清单随设备窗口动态更新。

## A. 第三方许可与数据合规清单

| 组件 | 许可 | 形态 | 核查 |
|---|---|---|---|
| 上游 `NVIDIA/hyperflare-inference` | Apache-2.0 | 上游仓库；`v2.7.0` 生产代码 0 行站点魔改，`patches/v2.7/` 仅存 `#1233` 叠加 `#1503` 的 2 处邻接并集参考 diff | ✅ 源快照 LICENSE 亲读 |
| 上游 `local-inference-lab/flashinfer` & `hyperflare-recipes` | Apache-2.0 系（随上游） | 固定 `main` + 公开 PR 栈（含 `flashinfer#794` 必带救火 PR），git commit pin 引用，不 vendored | ✅ |
| `qeval` 75 题库 | MIT（knapcio, 2026） | vendored 于 `tools/gate/qeval_tasks.py` 与 `tools/eval_v2/fixtures/qeval_tasks.py`，带许可头 | ✅ LICENSE 亲读 |
| Eval v2 冻结官方 1214 云质量评分归档 | 本站测量产物（非原题再分发） | `tools/eval_v2/baselines/official-1214-hf24-t1/`（**刻意剔除含 GSM8K 原题文本的 `http.jsonl`**，仅保留 6 份评分/哈希文件与 `SHA256SUMS`） | ✅ 合规剔除原题文本 |
| Eval v2 无审 62 题集 / `golden` / `canary` / `eqgate` 题集 | 本站自建 | `tools/eval_v2/uncensored.json`、`evals/` | ✅ |
| 官方基线三件套（legacy） | 本站实测产物 | `tools/gate/baseline/`（对官方 API 的测量结果，非官方内容再分发） | ✅ |
| GSM8K 原始测试集 | 微软研究许可（再分发受限） | **不入库不分发**；由 `evals/gsm8k_from_hf.py` 一键自转并核对 SHA256 `3730d312…` | ✅ 决策记录在案 |
| `DeepSeek-V4.1-Flash-1214` 官方权重 | 归属 DeepSeek（你方自行获取并守约） | 不入库不分发 | ✅ |
| `MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`（现役可选无审核权重） | 归属原发布者（你方按需自选并守约） | 不入库不分发；双权重模式可按 `docs/45` 差量重建（公网总计仅 `9.170 GB`）；接棒已退役的 MoonMath | ✅ |
| 本仓库自身 | MIT | LICENSE | ✅ |

## B. 敏感物与开源前剔除政策

**红线（永不入库）**：私钥/密钥对、known_hosts、token/cookie/口令、真实内网 IP 段与主机名、真实账户名/家目录路径、官方 API key、orbit controller.key。

**机制**：
- `site/site.env`（gitignored）承载一切站点真值；入库文件只允许占位符与 RFC 5737 文档地址
- 双层黑名单：`config/banned-strings.txt`（入库：密钥/token 通用模式）+ `config/banned-strings.local.txt`（**gitignored**：站点真实标识），selfcheck 自动合并扫描——开源仓库不携带源集群命名，本机防线不减
- 开源（push）前检查单：① selfcheck 终扫 ② **git 历史重写**（提交署名换中性身份；历史中间提交的源网段旧文字随重写清除）③ 人工复核本节 → 所有者批准

**本仓改造时已做的脱敏**（相对源集群工单原件）：
| 原形态 | 入库形态 |
|---|---|
| /home/<user>/dgx-replica/maintenance/… 绝对路径 | $TP4F_NODE_WORKROOT 布局 + 仓库相对路径 |
| 管理网真实网段、spark-* 真实主机名 | RFC5737 地址 + node1..4 |
| orbit 集群名硬编码 | site.env ORBIT_CLUSTER |
| boot/量具脚本内嵌凭据行 | 变量化（boot 以 template 形态提供） |
| B12X_ROCE_GID_INDEX=3 硬编码 | site.env ROCE_GID_INDEX |

## C. 未复验与待获取清单（随版本更新维护）

### C1. 待设备窗口获取（第二批）

| 项 | 用途 | 状态 |
|---|---|---|
| uv.lock（aarch64） | env/ 锁定复现 | ✅ 2026-11-07 node1 生成入库（sha256 c5371ab1…） |
| wheelhouse + SHA256 清单 | 无外网集群 | ✅ 生成命令与验证记录固化于 env/WHEELHOUSE.md（自助生成，无分发需求——全套仅 ~60MB） |
| sd_bench_v019.py | perf 矩阵 DE/PR 口径依赖 | ✅ 已入 tools/perf/（TP4F_SD_BENCH 指向它即可） |
| v2 eqgate 黄金集 | eqgate v2 判定基准 | ✅ 已入 evals/golden/（20/20，capture N=3） |
| GSM8K 数据 | 质量门 | ✅ 自转器 evals/gsm8k_from_hf.py 落地（许可所限不分发；生成记录 sha256 3730d312… 供对账） |
| boot 原件审计 | boot 模板 | ✅ 2026-11-07 审计：无明文凭据，仅 3 处站点值；模板已落地 tools/boot/boot-cluster.sh.template |
| 现役量具 SHA 对账 | 消除 drift | ✅ 13 件对账：9 逐字节一致 + 4 已登记改造差异（本地即 canonical）；台账见 evidence/device-window-20261107.json |
| publisher 公钥链（自建信任） | 包签名验证 | ⏳ 待后续窗口（低优先：复刻集群重导出后自建链） |

### C2. 未复验项（docs 可信级别来源）

| 章/小节 | 状态 |
|---|---|
| docs/10 环网全流程 | ⚠️ 概念来自源集群工单，未在第二集群裸机复验 |
| docs/20 内核/固件升级步骤 | ⚠️ 同上（版本锚值 ✅） |
| docs/40 导出环境 10 坑 | ⚠️ 坑清单来自源集群实录；复刻时应逐坑对照 |
| docs/50 boot 模板 | ⚠️ 模板未含完整现场脚本（待 C1 审计后完善） |
| docs/70 NaN 条目 | ⚠️ 根因开放（源集群亦未解）；本仓只记录已知止损 |
| WHEELHOUSE.md 生成命令 | ⚠️ 占位说明，真实命令设备窗口回填 |
| tools/perf/matrix_client.py | ⚠️ 依赖 TP4F_SD_BENCH（C1），缺置时报错 |

### C3. 源集群开放事项（不阻塞复刻，知情即可）

- NaN 根因未解（fence 56270 部分止损；六捕获形状全同=图内时序竞态假设）
- 完整 P1 逐字门 NOT-ALIGNED 为历史（已由 eqgate v2 语义门取代为晋升判据，所有者 2026-11-06 批准）
- 128K prefill 较官方 README 数字低 ~10%（已归档不追）

## D. 源工单映射（致谢与溯源）

本仓各章提炼自源集群运维工单库（内部），主题映射：

| 本仓 | 源工单（脱敏溯源） |
|---|---|
| 10 环网 | 20261015-order9-gid-guard、20261023-flare-hardware-mesh（G1） |
| 20 底座 | 20261102-kernel64k-window、20261022-october-update-firmware-headless |
| 30 补丁线 | 20261227-v27-phase1-official（三仓推进、`#1503/#1233` 2 处邻接并集、`#1292/#1504/#1203` 零补丁、`flashinfer#745/#746/#794`、`recipes#743/#756`） |
| 40 导出 / 45 差量下载 | 20261223-v26-moss-deploy（MOSS 48 片差量重建 `9.170 GB`）、20261227-v27-phase1-official & phase2-promote（16K+80 图热导 + 4/4 双读 SASS 审计） |
| 50 部署 | 20261227-v27-prefix-overflow-stress（`2G` 盘缓 `7.60×` 换血压测 PASS）、20261227-v27-phase2-promote & phase2-reboot（`94820e10` 加密握手、双核往返、冷启 `5.02M` KV） |
| 60 验收 | 20261227-v27-phase1-official（Eval v2 L0–L4 全 74 项 + 32K 热首字 RCA + sparkDash `97.4%`）、20261227-v27-phase2-promote & reboot（MOSS 9/9 无审、C1 `79.04`、L0 `cache_salt` 修复） |
| 70 排障 | 历代 v1–v2.7 实测避坑归因台账（含 `7.0.0-1024/1025` 禁升、`flashinfer#784/#794`、`#1232/#1233/#1503`、`#1287/#1292`、加密握手与 L0 `cache_salt`） |
