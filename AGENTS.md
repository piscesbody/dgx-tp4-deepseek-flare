# AGENTS.md — agent 入口（dgx-tp4-deepseek-flare）

本仓库是 **4×DGX Spark（GB10）集群上 DeepSeek-V4.1-Flash-1214 × Hyperflare TP4（v2.7.0）部署的复刻配方库**：从裸机基础环境（锁死 `7.0.0-1019-nvidia-64k`）、可选三模式备料（原版 `official` / 无审核 `moss` / 双权重 `both` + MOSS `9.170 GB` 差量下载）到 16K 闭环核心导出、单端口 `:8100` + `94820e10` 加密握手服务部署、Eval v2 / sparkDash 验收与版本治理。不包含模型权重与大二进制。

> **部署任务（无论哪个 agent 工具）**：读 [AI-RUNBOOK.md](AI-RUNBOOK.md) 并只通过 `tools/pilot/pilot.sh` 驱动；退出码 3 = 必须问用户。

## 任务→必读文档表

| 任务 | 必读 |
|---|---|
| 首次了解仓库/复刻路线 | [`docs/00-overview.md`](docs/00-overview.md) |
| 环网/寻址/GID/MTU | [`docs/10-fabric.md`](docs/10-fabric.md) |
| 内核 64k/固件/GPU 频率 | [`docs/20-host-platform.md`](docs/20-host-platform.md) |
| 上游源码与补丁线 | [`docs/30-upstream-patches.md`](docs/30-upstream-patches.md) |
| 构建与模型导出 | [`docs/40-build-export.md`](docs/40-build-export.md) |
| 权重差量下载与字节区间重建 | [`docs/45-weight-delta-download.md`](docs/45-weight-delta-download.md) |
| 部署启动与服务层（三模式/双权重） | [`docs/50-deploy.md`](docs/50-deploy.md) |
| 验收（Eval v2 + sparkDash + 传统门） | [`docs/60-gates.md`](docs/60-gates.md) |
| 不达标排障 | [`docs/70-troubleshooting.md`](docs/70-troubleshooting.md) |
| 版本管理 main 线 | [`docs/80-versioning.md`](docs/80-versioning.md) |
| 上游版本雷达巡检 | [`docs/85-upstream-radar.md`](docs/85-upstream-radar.md) |
| 附录（许可/敏感物/未复验清单） | [`docs/90-appendix.md`](docs/90-appendix.md) |

## 铁律

1. **始终简体中文回复**（英文 README 除外）。
2. **site/site.env 是唯一站点真值**（gitignored）。工具一律 `source tools/lib/site.sh` 加载；禁止在任何入库文件中出现真实内网地址、主机名、用户家目录、凭据。
3. **量具口径不可漂移**：tools/ 内量具脚本的口径注释、判定阈值、退出码契约（0/1/2/3）是不可变区；任何改动必须附与上一版的 diff 说明。
4. **收据不可变**：releases/ 下已定版收据字节不动；勘误以追加 errata 字段处理。README 成果表数字必须与 CURRENT.json 指向的收据一致（selfcheck 强校验）。
5. **提交前必须跑** `tools/lib/selfcheck.sh`（语法+脱敏黑名单+README↔收据一致性）。禁用 GitHub Actions；全部校验本地执行。
6. **性能表述只许**「较上代 +X%」或「距硬件极限差 X%」；不得相加单项百分比充当总增幅。
7. 开源（push GitHub）须用户明示授权；授权前先跑 selfcheck 全库终扫并人工复核 docs/90 敏感物清单。
8. 与 `replica/`（GLM 线 IaC 仓库）互不依赖；cluster.env 语义不通用，勿混用。
9. 本仓库不含也不分发模型权重；导出包按 docs/40 SOP 由复刻集群自行生成。

## 文件改动约定

- 改量具/工具：源文件来自源集群 ops 工单，头部注释标注来源与原版 SHA；脱敏改造只动路径/地址，不动逻辑与口径。
- 改 docs：每章头部维护「可信级别」标注（已在本源集群验证 / 从工单转写未复验）。
- 改版本状态：走 docs/80 五步定版序列，一步不落。
