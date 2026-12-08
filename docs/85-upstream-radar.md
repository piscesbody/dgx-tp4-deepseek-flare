# 85 — 上游版本雷达（定时巡检哨兵）

> 可信级别：✅ 已在源集群实战验证（成功识别 `flashinfer#258/#261/#175/#246` 与 `hyperflare-recipes#218` 升级窗口并指导完成 `v2.0.0` 升级）。

Hyperflare 生态由三仓协同演进（`NVIDIA/hyperflare-inference`、`local-inference-lab/flashinfer`、`local-inference-lab/hyperflare-recipes`），每周都有针对不同模型（Qwen/GLM/MiMo）或数据中心 GPU（B200/H200/NVLink）的提交。人工追更费神且容易漏掉真正影响 GB10/SM121 稳定性与吞吐的关键修复。

本仓库内置一套**零外部依赖的纯 Python 3 巡检工具** [`tools/observe/upstream_radar.py`](../tools/observe/upstream_radar.py)，配合你自己的本地集群 API（如 Hermes / cron 定时 Agent），可实现每周自动扫描三仓提交、过滤噪音、仅在出现高价值或高危提交时推送红灯告警。

---

## 85.1 快速使用

```bash
# 1. 复制版本钉死清单（每次集群真正升级后更新其中 3 个 SHA 即可）
cp tools/observe/deployed-pins.example.json /path/to/radar/deployed-pins.json

# 2. 手动或定时执行巡检（--state 自动去重，避免重复播报已处理过的 P0 SHA）
python3 tools/observe/upstream_radar.py \
  --pins /path/to/radar/deployed-pins.json \
  --state /path/to/radar/radar-state.json \
  --format markdown
```

- **可选环境变量**：`GITHUB_TOKEN`（或 `GH_TOKEN`）。未配置时走 GitHub 匿名限速（60 次/小时，单次巡检仅消耗 3–15 次，通常足够）；遇到 HTTP 403 限流时配置 token 即可。
- **静默触发模式**：加上 `--exit-code-on-p0` 参数：
  - 退出码 `0`：无新增 P0，定时任务可静默记日志或发一条简短绿灯通知；
  - 退出码 `10`：命中新增 P0，唤醒本地 Agent 对提交详情做深度研判并推送红灯简报。

---

## 85.2 三档判定与升级代价规则

| 灯号 | 判定条件 | 行动建议 |
|---|---|---|
| 🟢 绿灯（稳跑） | 新增 P0 = 0 且 P1 < 12 | 无需折腾，保持现役稳定运行 |
| 🟡 黄灯（攒批） | 无高危修复，仅边际优化或 P1 累积 ≥ 12 | 记账，待月度维护窗口统一同步 |
| 🔴 红灯（建议升级） | ① GB10/SM121/b12x 明确性能大改（≥5%）；② SM120/SM121 `sync_warp`/`fence`/`mbarrier`/RoCE barrier 等正确性或防挂死修复；③ DeepSeek-V4.1 精度/死锁/UMA OOM 修复；④ 原生合入本地补丁 | 安排停服窗口升级，按 [docs/30](30-upstream-patches.md) 与 [docs/40](40-build-export.md) 执行 |

**升级代价判定铁律**：
- 仅改动 `hyperflare-inference` 的 `helios/`、`flare-cli/`、`selene/` 且核心格式未变 → **只重编 `flare` 二进制（~2 分钟）**，不重导出核心（tier B）；
- 改动 `flashinfer/` 或 `hyperflare-recipes/`（涉及打包进核心的 CUDA/CuTe cubin 或权重布局）→ **必须重导出 16K 核心（~25 分钟）**（tier C）；
- 改动 `ignition/` 或 `core/` 核心格式 → **重编 `flare` + 重导出核心两者皆需**。

---

## 85.3 定时 Agent 推荐提示词（直接指向本地集群 API，零外部额度）

> 推荐频率：每周一上午 09:30（Cron: `30 9 * * 1`）。

```markdown
你是我的 DGX-Spark 集群上游版本哨兵，专门替我盯紧 Hyperflare 生态更新、过滤噪音、消除「追新焦虑」。

### 1. 我的集群固定画像（唯一评判基准）
- **硬件**：4× NVIDIA DGX Spark（GB10 / SM121，每卡 48 SM，128 GiB UMA 统一内存）
- **互联**：无交换机 4×200G ConnectX-7 DAC 单环直连（`--roce-ring`）
- **生产模型**：`DeepSeek-V4.1-Flash-1017`（TP4，16K chunk，22 GiB 磁盘 Engram，MTP drafts=7，100G NVMe 前缀缓存）
- **本地补丁（关注是否被上游原生合入或冲突）**：
  1. `helios/src/server/request.rs` 中 `ToolChoice::Named` 强制工具调用修复；
  2. `helios/src/engram.rs` / `cache.rs` / `reader.rs` / `inference.rs` 的零分配并行 RowCache 探测 + Layer-1 优先门控 + 自适应 lane。

### 2. 执行步骤
1. 运行巡检脚本（纯 Python 标准库）：
   python3 /path/to/upstream_radar.py --pins /path/to/deployed-pins.json --state /path/to/radar-state.json --format markdown
2. 严禁修改集群配置、严禁拉代码编译、严禁重启服务——本任务**纯只读分析**。

### 3. 决策铁律
- **🟢 绿灯（无需折腾，继续稳跑）**：无新增 P0 且 P1 < 12。输出不超过 6 行。
- **🟡 黄灯（记账攒批，月底再升）**：无高危修复，仅边际优化或 P1 ≥ 12。列出 3 条以内要点。
- **🔴 红灯（建议安排升级窗口）**：命中 GB10/SM121/b12x 性能大改（≥5%）、SM120/SM121 同步/barrier 正确性修复（如 sync_warp/fence/mbarrier/min_compute_sms）、DeepSeek-V4.1 死锁/OOM/精度修复、或原生合入本地补丁。

### 4. 固定输出格式（简洁中文）
- **判定灯号**：🟢 稳跑 / 🟡 攒批 / 🔴 建议升级
- **一句话结论**：说明“现在不升有没有稳定性风险或性能损失”
- **核心变化（仅 🟡/🔴 时展开，最多 5 条）**：写清 `[仓库@SHA]`、对 GB10 的收益、以及准确升级代价（仅重编 flare / 需重导出 16K 核心 / 两者皆需）
- **本地补丁影响**：是否冲突或可退役
- **行动建议**：若为 🔴，给出一段可直接发给主控运维 Agent 的升级指令。
```
