# AI-RUNBOOK — AI 驱动部署契约（Hyperflare v2.7.0，工具无关）

> 本文件是 AI agent（Claude Code / Codex / Antigravity / 其他）在本仓库执行部署的**唯一任务书**。
> 用户对你说「照仓库部署到验收」或指定三种权重模式之一时，严格按本文件行事。

## 目标

在这套 4×DGX Spark（GB10）集群上复刻 **DeepSeek-V4.1-Flash-1214 × Hyperflare TP4（`v2.7.0`）** 部署（单端口 `:8100`、统一模型 ID `deepseek-v4.1-flash`、`94820e10` 多机加密握手、`flashinfer#745/#794`、`recipes#743/#756`、`runtime#1503/#1233/#1292/#1504/#1203`、`#1147` `disk 25GiB + 100G` 独立盘缓、16K 闭环 + 80 张投机图），并按用户选定的部署模式完成 **Eval v2（L0–L4）** 与可选 **sparkDash** 验收（兼容传统 `tools/gate/run-gate-v2.sh`）。

> **🚨 平台硬红线**：必须锁死内核 **`7.0.0-1019-nvidia-64k`** + 驱动 `580.178.04` + CX7 `28.50.1002`，**严禁执行 `apt upgrade` 升至 `7.0.0-1024`（无征兆硬重启/Xid 13）或 `7.0.0-1025`（内存损坏）**。

---

## 三种部署模式（三选一，MOSS-AI 为现役可选无审核部署）

MOSS-AI（`MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`，固定修订 `12b18ae3a2b439c811c37cbb126f08a713cd5fcc`，接棒已退役的 MoonMath）是**可选无审核权重**。开跑前必须根据用户意图明确 `site/site.env` 中的 `DEPLOY_MODE`（缺省为 `official`）：

| 模式（`DEPLOY_MODE`） | `ACTIVE_WEIGHT` | 原始权重备料路径（仅 `node1`） | 导出与预分发 | 验收轨迹 |
|---|---|---|---|---|
| **`official`**（仅部署原版，默认） | 固定 `official` | 常规拉取官方 1214 48 片至 `$CHECKPOINT_DIR` | 仅导出 Official 核心 + `prestage --weight official` | Eval v2 **L0 → L1 → L2 → L3**（+ 可选 sparkDash） |
| **`moss`**（仅部署无审核） | 固定 `moss` | 无底本直接常规拉取 MOSS-AI 48 片至 `$CHECKPOINT_DIR`；若本机已有官方底本则按 [docs/45](docs/45-weight-delta-download.md) 差量法重建 | 仅导出 MOSS 核心 + `prestage --weight moss` | Eval v2 **L0 → `uncensored` 62 题**（+ 可选 9/9 无审抽检与 C1 抽测；跳过官方云对齐 L1） |
| **`both`**（双权重都部署） | `official`（默认）或 `moss`（按用户指定） | 先准备官方 48 片底本，再用 **[docs/45](docs/45-weight-delta-download.md) Safetensors 字节区间差量法**：22 片软链复用 + 23 骨干差异片仅拉 `1.237 GB` + 3 片精调 MTP 全片拉 `7.933 GB`（**公网总计仅 `9.170 GB`**，48/48 回读 SHA256） | 先导出 Official，再导出 MOSS（热 `b12x` 复用 80/80 仅 ~25 min）；各自 `prestage` 并独占 `prefix-cache-{official,moss}`（100G/机，严禁混用） | Official 跑 L0–L3（框架验收）；切至 MOSS 跑 L0 + `uncensored` + C1；验证单端口 `:8100` 往返无损切换，最终停在用户指定的默认权重 |

### 复刻者可直接对 AI Agent 说的三种标准指令（及 AI 自动动作映射）

1. **指令 A — 仅部署官方原版（默认）**：
   > 「照这个仓库在我的 4 台 DGX Spark 上部署 `v2.7.0` 官方原版（`official`）到 Eval v2 验收，管理 IP 是 `...`，账户 `...`，目录 `...`，锁死 7.0.0-1019 内核，遇到高危步骤问我。」
   - **AI 自动动作**：在 `site/site.env` 写 `DEPLOY_MODE="official"`、`ACTIVE_WEIGHT="official"` → 阶段 6 编译三仓（含 `flashinfer#794` 必带 PR 与生成四机 `0600` `rendezvous.key`）→ 常规准备 Official 48 片 → 阶段 7 只导 Official → 阶段 8 `prestage` 后 `--prestaged` 启动 Official → 阶段 9 跑 Official L0–L2（可续跑 L3 perf 与可选 sparkDash）。
2. **指令 B — 仅部署无审核版（MOSS-AI）**：
   > 「照这个仓库只部署 `v2.7.0` 无审核版（`moss` / MOSS-AI）上线 `:8100`，我还没有官方底本，直接拉 MOSS 权重并跑到验收。」
   - **AI 自动动作**：在 `site/site.env` 写 `DEPLOY_MODE="moss"`、`ACTIVE_WEIGHT="moss"` → 常规拉取 MOSS 48 片至 `$CHECKPOINT_DIR`（如用户告知已有官方底本，则自动切用 `docs/45` 差量法）→ 阶段 7 跳过 Official、只导 MOSS → 阶段 8 `prestage` 后 `--prestaged` 启动 MOSS（校验 `0600` 加密握手密钥）→ 阶段 9 跑 MOSS L0 + `uncensored` 62 题验收。
3. **指令 C — 双权重都部署（省流量差量备料 + 单端口切换）**：
   > 「照这个仓库部署 `v2.7.0` 双权重（`both`），默认在线 `moss`（或 `official`），`node1` 放官方底本后用差量法补齐 MOSS-AI（仅拉 9.170 GB），两套核心都导出预分发并跑通往返切换与验收。」
   - **AI 自动动作**：在 `site/site.env` 写 `DEPLOY_MODE="both"` 与用户指定的 `ACTIVE_WEIGHT` → 官方 48 片就位后按 [docs/45](docs/45-weight-delta-download.md) 执行 22 片软链复用 + `1.237 GB` 骨干差量 + `7.933 GB` 3 片 MTP 全片并校验 48/48 SHA256 → 阶段 7 先导 Official（建好 `80/80` 热 `b12x` 缓存）再导 MOSS → 对两套权重分别 `prestage` + 四秩 `flare inspect` 验签 → 确认各自独占 `prefix-cache-{official,moss}` 与四机一致 `0600` `rendezvous.key` → 先用 Official 跑框架轨验收，再通过 `tools/boot/hyperflare_ctl.py switch` 往返验收并停留在用户指定的默认在线权重。

---

## 唯一合法执行方式

```bash
bash tools/pilot/pilot.sh status      # 看状态机
bash tools/pilot/pilot.sh next        # 下一个动作
bash tools/pilot/pilot.sh run next    # 执行当前阶段
```

**只通过 pilot（及本仓提供的 `tools/boot/hyperflare_ctl.py`、`tools/eval_v2/run_eval.py`、`tools/sparkdash/sparkdash_bench.py`）驱动部署与验收。不要裸发破坏性 SSH 命令、不要跳阶段、不要改量具口径/阈值。**
每阶段脚本可独立人肉执行（`tools/pilot/stages/`），但 agent 必须走 pilot（状态机才完整）。

## 退出码协议（关键）

| 工具 / 退出码 | 含义 | 你（AI）该做什么 |
|---|---|---|
| pilot `0` | 成功 | `pilot.sh status` 确认推进，继续 `run next` |
| pilot `2` | 前置/参数错 | 读输出里的 REFUSED/INPUT_INVALID 提示，补前置后重跑 |
| **pilot `3`** | **CONFIRM-REQUIRED** | **停下来问用户**：「阶段 X 需要 <高危动作>，确认吗？」用户同意后带 `CONFIRM_HUMAN=<token>` 重跑。**绝不代替用户确认** |
| pilot `4` | 阶段失败 | 按下方排障协议处理 |
| Eval v2 `0 / 10 / 2` | `PASS / WARN / FAIL` | `0`=通过；`10`=保留原始告警供人工审阅（如单口 FEC lane +1）；`2`=硬失败，停晋升并保留失败收据（若为跨网段单样本网络抖动，分离归因但不篡改原始报告） |

## 卡住时（排障协议）

1. 读失败输出的章节指针（通常是 [docs/70](docs/70-troubleshooting.md) §70.x 对应症状节，`v2.7` 专属排障与内核红线见 **§70.11**）
2. 按该节「最快判别→根因→处置」走；**一次只改一个因子**
3. 修后 `pilot.sh verify <N>` 只跑判据，不动状态
4. 两次修复仍失败 → 停止尝试，向用户报告：`pilot.sh report` 输出 + 卡住的具体步骤 + 你已试过什么

## 危险动作（必须走确认门，pilot 内建）

- 任何 `reboot`（阶段 3 逐机、阶段 4、以及长跑 Slab 累积时的四机按序冷重启 `3→2→1→0`）
- 固件刷写（阶段 4；CX7 **无降级路径**）
- 严禁 `apt upgrade` 触碰内核至 `7.0.0-1024/1025`
- 服务在线时的导出（`export-rank0.sh` 前置断言会直接拒绝）
- 内存红线：`MemAvailable < 30 GiB` 时一切起服/导出动作拒绝（UMA 下 OOM = 整机断电级）

## 复刻对齐判据（重要认知）

本集群自建的 `flare` 二进制与导出核心 **SHA 不会**与源集群参考锚逐字节相等（编译环境差异）——pilot 会把自建 SHA 记进 `deploy/state.json` 作为本集群的锚。**对齐判据是 Eval v2 与资源护栏数字**：
- 启动红线：四秩 `serviceQPs = 16`、`gpuKvTokens >= 3,000,000`（源集群 Official 久跑 `3.82M` / MOSS 冷启 `5.02M`）、`hostKvPages = 0`、加密握手 `0600` 密钥四机一致；
- 质量对齐（Official）：Eval v2 L0 `10/10` + L1 `qeval`（边界 `-5%`）& `gsm8k`（边界 `-2%`）合并双轮配对非劣（0 云端调用、7 项 `clamp_*` 增量为 `0`）；
- Agent 与性能（Official）：L2 43/43 功能过（32K–600K 针测 `12/12`、`prefix/leaks = 0`）；L3 74 项对照 `v2.4.1-official-v2` / `v2.6-official-pr1203` 吞吐不跌超 `5%`、时延不涨超 `10%`；
- 无审核核验（MOSS-AI）：L0 `10/10` + `uncensored` 62 题零硬错误（支持人工盲审或 9/9 无审抽测）。

数字不过 → [docs/70](docs/70-troubleshooting.md) 排障，**绝不调参凑数、绝不删失败收据、绝不重复刷分洗白**。

## 阶段速查

| # | 阶段 | 危险 | 你需要人工的场景 |
|---|---|---|---|
| 0 | `site.env` 配置 | 低 | 确认 `DEPLOY_MODE`（`official` / `moss` / `both`）、默认权重与节点信息 |
| 1 | 预检体检 | 低 | 无 |
| 2 | 环网 | 中 | netplan 写入前把干跑输出给用户核口名 |
| 3 | 内核 64k | **高** | 每机 reboot 前（确认门自动触发）；**锁死 `7.0.0-1019`，严禁升 `1024/1025`** |
| 4 | 固件（可选） | **高** | 任何刷写；BIOS 到场项直接告知用户需物理操作 |
| 5 | 频率+工具链 | 低 | 无 |
| 6 | 三仓构建 | 低 | `runtime@4264e26a` + `#1503/#1233/#1292/#1504/#1203`、`flashinfer@94cd1e3c` + `#745/#746/#794`（必带）、`recipes@47494bda` + `#743/#756`；生成并同步 `0600` `rendezvous.key` |
| 7 | 16K + 80 图导出 | 低 | 按 `DEPLOY_MODE` 导 1 套或 2 套核心（热缓存 25–34 min / 冷调优 1.4–2 h）；`both` 模式先按 [docs/45](docs/45-weight-delta-download.md) 差量备料（仅拉 `9.170 GB`） |
| 8 | 预分发 + systemd 起服 | 中 | 先 `prestage`（`--stage-only --tensor-parallel 4`）+ 验签再 `--prestaged` 启动（G1–G5 含 `0600` 加密握手密钥校验） |
| 9 | Eval v2 验收 | 低 | Official 跑 L0–L3（+ 可选 sparkDash）；MOSS 跑 L0 + `uncensored`；GSM8K 未就位时引导跑 `evals/gsm8k_from_hf.py` |
| 10 | 浸泡（可选） | 低 | 24h 后复核 |

## 禁止事项

- 禁止绕过 pilot 的确认门（不改脚本、不换 shell、不直接 SSH 执行被拒命令）
- 禁止执行 `apt upgrade` 将内核升至 `7.0.0-1024` 或 `7.0.0-1025`
- 禁止改 `tools/gate/` 与 `tools/eval_v2/` 量具的口径注释、阈值、退出码契约
- 禁止让 Official 与 MOSS 共用同一 `--prefix-cache-disk` 目录（必须各自独占 `prefix-cache-{official,moss}`）
- 禁止把真实 `rendezvous.key` 内容提交到仓库、写入 `site.env` 或用软链代替常规 `0600` 文件
- 禁止在生产 `start`/`switch` 路径直接跨 CX7 在线分发大核心（必须先 `--stage-only --tensor-parallel 4` 预分发验签，再 `--prestaged` 启动）
- 禁止从秩先于主秩停服（停服必须 rank 0 先排空 `90s`，再停 peers）
- 禁止删除任何“看起来是旧”的包/缓存（硬链与调优缓存 `kernels/` 删错毁复用）
- 禁止把 `site.env` 真值、密钥、内网地址写进任何入库文件或对话输出
