# 00 — 总览与复刻路线图

> 可信级别：✅ 基座身份与成果数字已在源集群验证（2026-11-06 冻结，2026-11-07 复核）；⚠️ 复刻路线本身未在第二集群全链验证——你是首批复刻者，遇阻请提 issue/反馈。

## 这是什么

本仓库是 **4×DGX Spark（GB10）集群上 DeepSeek V4.1 Flash 1017 × Flare TP4 推理部署的完整复刻配方**：从裸机基础环境（环网/内核/固件/GPU 频率）到 Flare runtime 构建、模型重导出、服务部署，再到质量门/性能门验收与不达标排障。由一套已冻结定版的四机集群沉淀而来，目标是让另一套同规格集群按图施工、按门验收。

**源集群定版基座**（2026-11-06 冻结）：

| 项 | 值 |
|---|---|
| 上游 flare main | `972e28e4` + host64 补丁 + 站点 CX7 补丁（有效源码 commit `b422c57f`） |
| runtime | SHA256 `e2ee0ea4…`（完整值见 config/recipe.env） |
| 导出包 | `gb10-tp4-202611051842`（tier B） |
| 服务 | 端口 8100 / 模型 `deepseek-v4.1-flash` / 四秩 TP4 |
| 平台 | 内核 7.0.0-1019-nvidia-64k / CX7 固件 28.50.1002 / BIOS 0ACUM028 / GPU 300,2500 |

**定版成果**（详见 [README](../README.md) 版本卡与 releases/ 收据）：

- 质量：golden **294/300**、qeval **71/75**（与官方云 API 同分同失败集）、eqgate v1 **17/18**（json_sq10 围栏偏差已登记；v2 语义门另有 capture 20/20 + verify 9/9）、needle 600k **PASS**（prompt_tokens 394,714 与官方逐 token 相等）、**P1-v2 = PASS**（eqgate v2 语义门判定）
- 性能：prefill 8K/32K/64K/128K ≈ 4679/4667/4630/4394 tok/s；decode c1 code/prose ≈ 128/77 tok/s；C1 四格几何均值 86.5

## 硬件与前提

- 4× NVIDIA DGX Spark（GB10，SM121）本机存储 ≥ 1.5TB 可用/台（导出包 ~489GB 分片 + 权重暂存）
- 四机 QSFP 环网布线（node1↔2↔3↔4↔1，共 4 条链路 8 口）
- 管理网：任一节点可达 SSH（node1 为跳板即可）
- DeepSeek-V4.1-Flash-1017 原始 HF 权重（48 分片，~510GB）自行准备（许可归属你方）
- （推荐）DeepSeek 官方云 API key——质量门对齐判定需要官方基线；本仓库附带我们 2026-10-30 实测的冻结基线副本（tools/gate/baseline/），可直接用作第一轮对照

## 复刻 8 步路线图

| 步 | 内容 | 章节 | 预计 |
|---|---|---|---|
| 1 | 填站点配置 site/site.env + 节点预检 | 本页下方 | 0.5 天 |
| 2 | 环网配置与验证（寻址/MTU/GID/mesh） | [10](10-fabric.md) | 1 天 |
| 3 | 主机底座（内核 64k/固件/频率） | [20](20-host-platform.md) | 0.5–1 天（含一次重启） |
| 4 | 上游源码 + 补丁 + runtime 构建 | [30](30-upstream-patches.md) | 0.5 天 |
| 5 | 导出环境 + 模型全量导出（~36min 起，视缓存） | [40](40-build-export.md) | 1 天（含坑排查余量） |
| 6 | 部署与起服（boot/KV/服务层） | [50](50-deploy.md) | 0.5 天 |
| 7 | 验收：质量门 + 性能门 | [60](60-gates.md) | 0.5–1 天 |
| 8 | 不达标 → 排障调优 → （可选）浸泡 24h | [70](70-troubleshooting.md) | 视情况 |

版本迭代与发新版：[80](80-versioning.md)。附录（许可/敏感物/待获取）：[90](90-appendix.md)。

## 第一步：站点配置

```bash
cd <本仓库>
cp site/site.env.example site/site.env
# 编辑 site/site.env：填 NODES/SSH_USER/MGMT_IPS/MASTER_IP/CHECKPOINT_DIR/NODE_WORKROOT/GSM8K_DATA
bash -c 'source tools/lib/site.sh && echo OK'   # 冒烟：占位符未替换会拒绝执行
```

之后所有工具自动读取该配置。GSM8K 数据获取见 [evals/PROVENANCE.md](../evals/PROVENANCE.md)。

## 仓库结构导览

```
site/      你唯一要改的：站点配置 + netplan 渲染 + 预检
config/    配方默认（导出 flags 冻结原文、门阈值、脱敏黑名单）——一般不动
tools/     量具与运维脚本（gate=验收门, perf=性能, export=构建导出, boot, observe）
evals/     题集与黄金集（golden 300 / canary 50 / eqgate 18 + 官方基线副本）
patches/   上游补丁（host64 / 站点CX7 / export-econ×4）
releases/  版本收据（不可变）+ CURRENT.json 指针
docs/      本手册（本页 + 10..90）
env/       uv 环境（pyproject/uv.lock/bootstrap + 网盘 wheelhouse 说明）
```

## 中英词汇表

| 中文 | English | 说明 |
|---|---|---|
| 质量门 | quality gate | 输出正确性验收（qeval/golden/eqgate/needle/GSM8K） |
| 性能门 | perf gate | 吞吐/延迟验收（decode 矩阵/prefill 阶梯/pr64k） |
| 重导出 | re-export | 按新配方重新生成模型包（tier C） |
| tier B | tier B | runtime 与包异源（包沿用、只换 runtime，不重导出） |
| 黄金集 | golden set | 冻结的期望输出集（跨靴比对基准） |
| 浸泡 | soak | 长时稳定性观测（60s 采样 + 5min 探针） |
| 接受长度 | acceptance length | 投机解码每步被接受的草稿 token 数 |
| 环网 | fabric ring | QSFP 直连四边形拓扑 |
| 租约 | lease | 设备动作授权记录（源集群纪律，见 70 章） |

## 边界与诚实声明

- 本仓库**不含模型权重**，也不分发导出包（489GB）——按 [40](40-build-export.md) 自行重导出。
- 源集群的 SOP 命令大多在"运行中集群"上验证，**未在第二套裸机全链复验**；每章头部有可信级别标注，未复验项集中在 [90](90-appendix.md)。
- NaN 异常根因在源集群仍开放（部分止损有效），见 [70](70-troubleshooting.md) §稳定性。
- 与 GLM 线 IaC 仓库（replica/）无依赖关系，配置语义不通用。
