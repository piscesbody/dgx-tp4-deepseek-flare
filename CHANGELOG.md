# Changelog

本文件记录面向复刻者/运维者可感知的变更。格式：Keep-a-Changelog 变体，中文为主。

## Unreleased

（空）

## v1.1.0 — 2026-11-08（本批次后半，见下方 prefix-cache-disk 条目）

## v1.0.0 — 2026-11-08

S0 转正为 tier A 正式生产基座（用户预授权，浸泡满 24h 自动触发）。身份不变：runtime `e2ee0ea4` + 包 `gb10-tp4-202611051842`。

### Changed
- 版本状态 v1.0.0-rc → v1.0.0（tier A）：转正判据三线齐备并落收据（releases/2026-11-08-s0-promoted/）
  - 质量：P1-v2 = PASS（p1full-20261106T2145 门子项全过 + eqgate v2 语义门 9/9；逐字 16/18 保留为历史）
  - 性能：W11 收口——prefill 8/32/64/128K = 4679/5015/5079/4933 tok/s；C1 四格几何 86.5
  - 稳定性：soak-20261107T0817 干净跑满 24h（KV 21,277,312 全程 0% 偏差、零 rank exit）
- README 定版成果表更新为收口口径；rc 收据归档（两代保留规则）

### Added — AI 一次性部署优化（随本版一并发布）
- **pilot 编排器**（tools/pilot/）：11 阶段状态机（status/next/run/verify/report）；CONFIRM_HUMAN 确认门（exit 3）；远端长任务 setsid 防护；自建 SHA 锚策略（复刻对齐判据=质量门数字）
- **AI-RUNBOOK.md**：工具无关 agent 契约（唯一执行方式/退出码协议/排障协议/禁止事项）；CLAUDE.md/AGENTS.md 入口指针
- **部署件补齐**：import 体检（防缺模块烧 GPU 调优）、导出前置四断言、promote-pkg/preseed-cache、heliopause 冷启动自建、内核 64k 安装脚本（高危确认门+回滚锚）、固件 check/刷写分离、rdma-smoke、GSM8K 自转器、SSH 跳板配置生成
- **P0 断链修复**：boot 模板路径+三护栏、量具坏引用、pgrep 守卫现名、RFC5737 行首漏检、**站点 CX7 补丁文件落地**（真实 972e28e4 基底验证过）、上游 clone URL
- **pilot 编排器**（tools/pilot/）：11 阶段状态机（status/next/run/verify/report）；CONFIRM_HUMAN 确认门（exit 3）；远端长任务 setsid 防护；自建 SHA 锚策略（复刻对齐判据=质量门数字）
- **AI-RUNBOOK.md**：工具无关 agent 契约（唯一执行方式/退出码协议/排障协议/禁止事项）；CLAUDE.md/AGENTS.md 入口指针
- **部署件补齐**：import 体检（防缺模块烧 GPU 调优）、导出前置四断言、promote-pkg/preseed-cache、heliopause 冷启动自建、内核 64k 安装脚本（高危确认门+回滚锚）、固件 check/刷写分离、rdma-smoke、GSM8K 自转器、SSH 跳板配置生成
- **P0 断链修复**：boot 模板路径+三护栏、量具坏引用、pgrep 守卫现名、RFC5737 行首漏检、**站点 CX7 补丁文件落地**（真实 972e28e4 基底验证过）、上游 clone URL

## v1.0.0-rc — 2026-11-07

首版候选：把一套已冻结定版的 4×DGX Spark（GB10）DeepSeek V4.1 Flash 1017 × Flare TP4 部署沉淀为可复刻仓库。

### Added

- **复刻配方十章手册**（docs/00–90）：环网（QSFP 环/寻址/MTU/GID3/mesh 验证）、主机底座（64k 内核/CX7 固件/BIOS/GPU 频率 2500）、上游补丁线（972e28e4+host64+站点CX7 的三层身份与 rebase 预案）、构建与导出（导出环境十坑/全量导出/增量重导出/export-econ 四补丁/preseed-cache/tier 语义）、部署启动（boot 流程/KV 公式/服务层/采样契约）、验收（质量门六件套+性能门口径+量具纪律）、排障（六类症状→处置）、版本管理（收据机制/五步定版）。
- **验收量具全套**（tools/gate、tools/perf、tools/observe）：run-gate-v2（qeval/GSM8K×2/needle/eqgate 五步+McNemar 对齐）、eqgate v2 语义门、golden 300 全家桶、soak logger；全部站点参数化（site.env 驱动、占位符 fail-closed）。
- **官方云 API 冻结基线副本**（tools/gate/baseline/）：qeval 71/75、GSM8K 0.962/0.944、needle 394,714——复刻集群第一轮对齐可直接引用。
- **上游补丁**（patches/）：host64、export-econ×4（含 provenance）。
- **版本收据链**（releases/）：首代收据 v1.0.0-rc（dgx-tp4-release-v2 schema），CURRENT.json 指针 + README 版本卡一致性由 selfcheck 强校验。
- **站点配置抽象**（site/）：site.env.example（RFC5737 占位）+ netplan 渲染 + 双语言加载器。
- **uv 环境方案**（env/）：pyproject + 在线/离线 bootstrap；uv.lock 待设备窗口生成（docs/90 §C1 跟踪）。
- **脱敏防线**：config/banned-strings.txt 黑名单 + tools/lib/selfcheck.sh（语法/黑名单/CRLF/README↔收据一致性四检）。

### Known Issues

- uv.lock 未入库（需源集群 node1 生成 aarch64 锁）；wheelhouse 生成命令为占位说明。
- perf 矩阵依赖 sd_bench_v019.py（TP4F_SD_BENCH），文件待设备窗口获取。
- eqgate v2 黄金集在源集群设备端；复刻路径=按 docs/60 capture 自建或等待导出。
- boot-cluster.sh.template 未含完整现场脚本（待 boot 原件凭据审计后完善）。
- 正式 v1.0.0 阻塞于：24h 浸泡达标（2026-11-08 08:14 达标点）+ 所有者 promotion 批准。
