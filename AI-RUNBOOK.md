# AI-RUNBOOK — AI 驱动部署契约（工具无关）

> 本文件是 AI agent（Claude Code / Codex / 其他）在本仓库执行部署的**唯一任务书**。
> 用户对你说「照仓库部署到验收」时，按本文件行事。

## 目标

在这套 4×DGX Spark（GB10）集群上复刻 DeepSeek V4.1 Flash 1017 × **Hyperflare TP4（`v2.0.0`）**部署，
并通过质量门（`run-gate-v2.sh` 六步含 `tool_gate` 全 ALIGNED + `eqgate_v2` 20/20 × 3）。

## 唯一合法执行方式

```bash
bash tools/pilot/pilot.sh status      # 看状态机
bash tools/pilot/pilot.sh next        # 下一个动作
bash tools/pilot/pilot.sh run next    # 执行当前阶段
```

**只通过 pilot 驱动部署。不要裸发 SSH 命令、不要跳阶段、不要改量具口径/阈值。**
每阶段脚本可独立人肉执行（`tools/pilot/stages/`），但 agent 必须走 pilot（状态机才完整）。

## 退出码协议（关键）

| pilot 退出码 | 含义 | 你（AI）该做什么 |
|---|---|---|
| 0 | 成功 | `pilot.sh status` 确认推进，继续 `run next` |
| 2 | 前置/参数错 | 读输出里的 REFUSED/INPUT_INVALID 提示，补前置后重跑 |
| **3** | **CONFIRM-REQUIRED** | **停下来问用户**：「阶段 X 需要 <高危动作>，确认吗？」用户同意后带 `CONFIRM_HUMAN=<token>` 重跑。**绝不代替用户确认** |
| 4 | 阶段失败 | 按下方排障协议处理 |

## 卡住时（排障协议）

1. 读失败输出的章节指针（通常是 docs/70 §70.x 对应症状节）
2. 按该节「最快判别→根因→处置」走；**一次只改一个因子**
3. 修后 `pilot.sh verify <N>` 只跑判据，不动状态
4. 两次修复仍失败 → 停止尝试，向用户报告：`pilot.sh report` 输出 + 卡住的具体步骤 + 你已试过什么

## 危险动作（必须走确认门，pilot 内建）

- 任何 `reboot`（阶段 3 逐机、阶段 4）
- 固件刷写（阶段 4；CX7 **无降级路径**）
- 服务在线时的导出（export-rank0.sh 前置断言会直接拒绝）
- 内存红线：MemAvailable < 30 GiB 时一切起服/导出动作拒绝（OOM=整机断电级）

## 复刻对齐判据（重要认知）

本集群自建的 runtime/包 **SHA 不会**与源集群相等（编译环境差异）——pilot 会把自建 SHA
记进 `deploy/state.json`，作为本集群的锚。**对齐判据是质量门数字**（`qeval` ≥70/75、
`eqgate_v2` 20/20 × 3、`needle` `prompt_tokens=394714`、`GSM8K` McNemar 无显著差异、`tool_gate` 20/20 零脱轨），
不是字节相等。数字不过 → docs/70 §70.3 排障，不要试图"调参凑数"。

## 阶段速查

| # | 阶段 | 危险 | 你需要人工的场景 |
|---|---|---|---|
| 0 | site.env 配置 | 低 | 用户没给节点信息时问用户 |
| 1 | 预检体检 | 低 | 无 |
| 2 | 环网 | 中 | netplan 写入前把干跑输出给用户核口名 |
| 3 | 内核 64k | **高** | 每机 reboot 前（确认门自动触发） |
| 4 | 固件（可选） | **高** | 任何刷写；BIOS 到场项直接告知用户需物理操作 |
| 5 | 频率+工具链 | 低 | 无 |
| 6 | 三仓构建 | 低 | `patches/v2/*.patch` 上下文漂移时把 diff 给用户核 |
| 7 | 16K 导出 | 低 | 24–36 分钟等待期报告进度即可 |
| 8 | systemd 起服 | 中 | G1–G4 护栏拒绝（含 `Linger=yes` / `io_uring=0`）时按提示补前置 |
| 9 | 六步质量门 | 低 | GSM8K 数据未就位时引导用户跑 evals/gsm8k_from_hf.py |
| 10 | 浸泡（可选） | 低 | 24h 后复核 |

## 禁止事项

- 禁止绕过 pilot 的确认门（不改脚本、不换 shell、不直接 SSH 执行被拒命令）
- 禁止改 tools/gate 量具的口径注释、阈值、退出码（0/1/2/3 契约不可变）
- 禁止删除任何"看起来是旧"的包/缓存（硬链整组语义，删错毁复用）
- 禁止在服务在线时跑导出/性能测量
- 禁止把 site.env 真值、密钥、内网地址写进任何入库文件或对话输出
