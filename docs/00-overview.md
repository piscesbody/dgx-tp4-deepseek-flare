# 00 — 总览与复刻路线图

> 可信级别：✅ `v2.0.0`（Hyperflare TP4 三仓架构）身份与全套质量/性能数字已在源集群全链实测并生产转正（2026-12-08）；⚠️ 复刻脚本在第二套独立裸机集群上的首次执行尚未闭环验证——遇阻请对照 [docs/70](70-troubleshooting.md) 或提 issue。

## 这是什么

本仓库是 **4×DGX Spark（GB10 / SM121）集群上 DeepSeek V4.1 Flash 1017 × Hyperflare TP4 推理部署的完整复刻配方**：覆盖裸机底座（无交换机 QSFP 环网 / 64KiB 内核 / CX7 固件 / GPU 锁频）、三仓上游源码与精简 Rust 补丁构建、16K 闭环 `ring_rsag_allreduce` + canonical LCM 核心导出、4× `systemd` user units + UMA `MemGuard` + 每节点 100G NVMe 前缀缓存部署、7/7 质量门与性能门验收，以及自动巡检上游版本雷达。

**源集群定版基座（`v2.0.0`，2026-12-08 冻结转正）**：

| 项 | 值 |
|---|---|
| 上游三仓 | `NVIDIA/hyperflare-inference@60f01cb2` + `local-inference-lab/flashinfer@36048656` + `local-inference-lab/hyperflare-recipes@e7b4549d` |
| 站点补丁 | 仅 2 件 Rust 补丁（`patches/v2/`）：Engram 零分配 RowCache/Layer-1 优先门控 + `ToolChoice::Named` 修复；**recipes/flashinfer 零补丁** |
| runtime | SHA256 `80facb6a…f09406`（完整值见 `config/recipe.env`） |
| 核心包 | `gb10-tp4-202612080912`（16K 闭环 `ring_rsag_allreduce=True`，常驻 `73.376 GiB/rank`） |
| 服务形态 | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard` · 端口 `8100` · 模型 `deepseek-v4.1-flash` · 单卡 GPU KV `6.2 GiB`（`7,401,600` tokens） |
| 缓存配置 | `22 GiB` 磁盘 Engram（8 workers）+ 每节点 `100G` 本地 NVMe 硬盘前缀缓存（`--prefix-cache-drain-on-shutdown=90s`） |
| 平台底座 | 内核 `7.0.0-1019-nvidia-64k` / 驱动 `580.178.04` / CX7 固件 `28.50.1002` / BIOS `0ACUM028` / GPU `300,2500` MHz |

**定版成果（详见 [README](../README.md) 与 [v2.0.0 收据](../releases/2026-12-08-v2-hyperflare-tp4/receipt.json)）**：

- **质量（7/7 PASS）**：`qeval` **72/75**（与官方云 API 一致率 98.7%）、`GSM8K ×2` **95.2%/95.0%**（McNemar `p=0.3593/0.3075`，复跑 `p=1.0000`）、`needle 600k` **33.14s PASS**（`prompt_tokens=394,714` 逐位一致）、`eqgate_v2 ×3` **20/20 × 3**、`tool_gate @ T=0.0 & 0.3` **严格 20/20、0 脱轨**、`align.py` **ALIGNED**。
- **性能（7/7 官方 GB10 对照格 `stable_gain: true`）**：冷 Prefill 2K/8K/32K/64K/128K = **`6,421.7 / 9,968.5 / 12,003.9 / 12,095.6 / 12,010.2` tok/s**；`project-8k` Decode C1/C4/C16/C32 = **`102.24 / 197.35 / 362.96 / 538.13` tok/s**；冷启动 `43.4s`（权重加载 `6.2s`）。

## 硬件与前提

- 4× NVIDIA DGX Spark（GB10 / SM121，128 GiB UMA/台），本机 NVMe 可用空间建议 ≥ 1.2 TB/台（导出核心 + 100G 前缀缓存 + 暂存）
- 四机无交换机 200G QSFP DAC 环网布线（node1↔2↔3↔4↔1，共 4 条链路 8 口）
- 管理网：四机互通 SSH，部署账户开启 `sudo loginctl enable-linger <user>`
- `DeepSeek-V4.1-Flash-1017` 原始 HF 权重（~510 GB）自行准备
- （推荐）DeepSeek 官方云 API 基线：本仓库已内置 2026-10-30 冻结基线副本（`tools/gate/baseline/`），可直接用于首轮对齐校验

## 复刻 9 步路线图

| 步 | 内容 | 章节 |
|---|---|---|
| 1 | 填站点配置 `site/site.env` + 节点预检 | 本页下方 |
| 2 | 环网配置与验证（寻址/MTU 9000/RoCEv2 GID 3/mesh） | [10](10-fabric.md) |
| 3 | 主机底座（内核 64k/CX7 固件/BIOS/GPU 锁频） | [20](20-host-platform.md) |
| 4 | 上游三仓源码 + `patches/v2/` 补丁 + Rust 编译与 `uv sync` | [30](30-upstream-patches.md) |
| 5 | 16K 闭环 `ring_rsag_allreduce` + canonical LCM 核心导出（~24–36 min） | [40](40-build-export.md) |
| 6 | 4× `systemd` user units + UMA `MemGuard` + 100G NVMe 前缀缓存起服 | [50](50-deploy.md) |
| 7 | 验收：6 步质量门（含 `tool_gate`）+ `eqgate_v2` + 性能门 | [60](60-gates.md) |
| 8 | 不达标排障调优 + （可选）24h 浸泡观测 | [70](70-troubleshooting.md) |
| 9 | 配置定时上游版本雷达（零追新焦虑） | [85](85-upstream-radar.md) |

版本迭代与 strict 收据定版：[80](80-versioning.md)。附录（许可/敏感物）：[90](90-appendix.md)。

## 第一步：站点配置

```bash
cd <本仓库>
cp site/site.env.example site/site.env
# 编辑 site/site.env：填 NODES/SSH_USER/MGMT_IPS/MASTER_IP/CHECKPOINT_DIR/NODE_WORKROOT/GSM8K_DATA
bash -c 'source tools/lib/site.sh && echo OK'   # 冒烟：占位符未替换会 fail-closed 拒绝执行
```

## 仓库结构导览

```text
site/       你唯一要改的：站点配置 + netplan 渲染 + 预检
config/     配方默认（v2.0.0 三仓 SHA、16K 导出 flags、Engram/MemGuard 阈值、脱敏黑名单）
patches/
  v2/       Hyperflare v2 仅存的 2 件 Rust 补丁（Engram 零分配 + ToolChoice::Named）
  legacy-v1/ 历史 v1.x 单仓补丁归档（v2.0.0 不使用）
tools/      构建(export/)、systemd+MemGuard 起服(boot/)、6步质量门(gate/)、性能(perf/)、上游雷达(observe/)
evals/      题集与黄金集（golden 300 / canary 50 / eqgate 20 + 官方基线副本）
releases/   不可变版本收据链（v2.0.0 strict + v1.1.0，更早在 archive/）+ CURRENT.json 指针
docs/       全套中文手册（00..90，含 85 上游雷达）
```
