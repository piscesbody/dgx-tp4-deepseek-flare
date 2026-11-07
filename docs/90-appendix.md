# 90 — 附录：许可 / 敏感物 / 未复验清单

> 可信级别：✅ 许可与敏感物清单逐项核过（2026-11-07）；⚠️ 待获取清单随设备窗口动态更新。

## A. 第三方许可清单

| 组件 | 许可 | 形态 | 核查 |
|---|---|---|---|
| 上游 flare（spark-local-inference） | Apache-2.0 | 上游仓库；本仓仅以 patch 文件分发差异 | ✅ 源快照 LICENSE 亲读 |
| qeval 75 题库 | MIT（knapcio, 2026） | vendored 于 tools/gate/qeval_tasks.py，带许可头 | ✅ LICENSE 亲读 |
| golden/canary/eqgate 题集 | 本站自建 | evals/ | ✅ |
| 官方基线三件套 | 本站实测产物 | tools/gate/baseline/（对官方 API 的测量结果，非官方内容再分发） | ✅ |
| GSM8K | 微软研究许可（再分发受限） | **不入库不分发**；`evals/gsm8k_from_hf.py` 一键自转 | ✅ 决策记录在案 |
| host64 / export-econ 补丁 | 随上游 Apache-2.0 | patches/ | ✅ |
| DeepSeek-V4.1-Flash-1017 权重 | 归属 DeepSeek（你方自行获取并守约） | 不入库不分发 | ✅ |
| flashinfer（fork pin 03de0b66） | Apache 系（随上游） | git pin 引用，不 vendored | ⚠️ 用时再核 |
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

| 本仓 | 源工单（ops/changes/…） |
|---|---|
| 10 环网 | 20261015-order9-gid-guard、20261023-flare-hardware-mesh（G1） |
| 20 底座 | 20261102-kernel64k-window、20261022-october-update-firmware-headless |
| 30 补丁线 | 20261106-freeze-base、20261104-upstream-baseline、20261106-upstream-rebase-2 |
| 40 导出 | 20261027-flare-v08-cap128（§十/§十一）、20261105-export-economics |
| 50 部署 | 20261012-fleet-watchdog、20261106-reboot、20261102-performance-window |
| 60 验收 | 20261030-official-api、20261105-evaluation-system、20261105-sampling-contract、20261106-flare-ds-quality-perf-plan |
| 70 排障 | 20261102-performance-window（C1/组合）、20261105-upstream-inventory、kernel64k NaN 系列 |
