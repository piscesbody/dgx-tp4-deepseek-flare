# 50 — 部署与启动（systemd + MemGuard + 100G NVMe 前缀缓存）

> **可信级别**：✅ 源集群 2026-12-08 生产全链实测通过（四机 `43.4 s` 冷启动就绪，权重加载仅 `6.2 s`，稳态 `MemAvailable = 9.63–10.81 GiB`，日志错误 `0/0/0/0`）。

`v2.0.0` 摒弃了 `v1.x` 中容易出现 `orbit.toml` 持久配置漂移和单秩意外重启的 `flare-agent / orbit` 托管模式，改用 **4× `systemd` user units + 独立 UMA `MemGuard` 守护进程**，并通过 `tools/boot/boot-cluster.sh.template` 统一编排四机启停与前置护栏。

## 50.1 四机统一目录布局

四节点保持同路径约定（`$TP4F_V2_ROOT` 默认为 `$TP4F_NODE_WORKROOT/hyperflare-v2`）：

| 路径 | 用途 |
|---|---|
| `$V2/bin/flare` | 打过 `patches/v2/*.patch` 的 Rust 运行时二进制（四机 SHA256 一致） |
| `$V2/config/config.toml` | Hyperflare 站点配置（含可选签名公钥 `development-publisher.json` / `trust.toml`） |
| `$V2/cores/models/.../<CORE_NAME>/` | 16K 闭环导出核心（四机本地 NVMe 同路径） |
| `$V2/prefix-cache/` | 每节点 **100G 本地 NVMe 硬盘前缀缓存**目录（禁止放 NFS/BeeGFS） |
| `$V2/scripts/prod_memguard.sh` | UMA 内存守护脚本（由 `render-systemd-units.sh` 自动部署） |
| `$V2/logs/` | `hyperflare-tp4-rank{0..3}.log` 与 `memguard` 日志 |
| `~/.config/systemd/user/hyperflare-tp4.service` | 主推理服务单元（四机统一 `Restart=no`） |
| `~/.config/systemd/user/hyperflare-tp4-memguard.service` | UMA 内存红线守护单元（`BindsTo=hyperflare-tp4.service`） |

## 50.2 前置准备：开启 User Linger 与确认 `io_uring`

在四台节点各执行一次（确保 SSH 退出后 user systemd 服务持续保活，且本地 NVMe 前缀缓存可用）：

```bash
sudo loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger --value        # 必须输出 yes
cat /proc/sys/kernel/io_uring_disabled              # 必须输出 0
```

## 50.3 一键安装、起服与整组停服

所有启停动作通过 [`tools/boot/boot-cluster.sh.template`](../tools/boot/boot-cluster.sh.template) 统一执行（内建 G1–G4 护栏）：

```bash
# 查看四机将生成的 systemd unit 内容（干跑）
bash tools/boot/render-systemd-units.sh --dry-run 0

# 启动四机（自动校验 G1..G4 → 安装/重载 units → 先起 rank0 → 2s 后并行起 rank1..3）
bash tools/boot/boot-cluster.sh.template start

# 等待 /health=200 并持窗 60s SETTLE（严禁跳过 SETTLE 直接发请求！）
bash tools/boot/wait_health.sh "$TP4F_API_URL"

# 查看四机运行态、MemAvailable 与 GPU PID
bash tools/boot/boot-cluster.sh.template status

# 整组优雅停服（触发 90s 前缀缓存刷盘 drain）
bash tools/boot/boot-cluster.sh.template stop
```

### 内建四道护栏（G1–G4）
- **G1 二进制与核心断言**：校验 `$V2/bin/flare` 与 `model.safetensors` 存在，并比对 `deploy/state.json` 的自建 SHA256；
- **G2 UMA 内存与 GPU 净空门**：四机均需满足 `MemAvailable >= 30 GiB` 且 GPU 计算进程数为 `0`；
- **G3 Linger 校验**：四机均需 `Linger=yes`；
- **G4 NVMe 前缀缓存硬前提**：四机均需 `io_uring_disabled == 0` 且缓存路径位于本地 NVMe（拒绝 NFS/BeeGFS/overlay）。

## 50.4 核心运行参数与为什么 `Restart=no`

`hyperflare-tp4.service` 关键配置（由 `tools/boot/render-systemd-units.sh` 生成）：

- **`Restart=no`**：TP4 环网是紧耦合集合通信拓扑，单秩意外崩溃后局部重启必然导致环网死锁或传输层毒化。任何秩退出都应由人工或上层编排执行**整组 `stop` → 排障 → 整组 `start`**。
- **`TimeoutStopSec=120` + `--prefix-cache-drain-on-shutdown=90s`**：正常停服时留足 90 秒将内存 staging 中的前缀 checkpoint 优雅刷盘到 NVMe，避免未提交记录丢失。
- **`MemorySwapMax=0` + `LimitCORE=0`**：严禁统一内存换出到 swap，并禁止百 GB 级核心转储撑爆根盘。
- **`--memory-limit=-10GiB` + `22GiB` 磁盘 Engram**：为每节点宿主机固定预留 `10 GiB` 安全余量；常驻权重 `73.376 GiB` + 22 GiB Engram `RowCache` 后，单卡 GPU KV 池稳定为 **`6.2 GiB`（`7,401,600` tokens，1,752 共享快照槽）**，四机稳态 `MemAvailable` 实测 `9.63–10.81 GiB`。
- **Engram 零分配调优环境变量**：
  ```ini
  Environment=FLARE_ENGRAM_IO_DEPTH=1024
  Environment=FLARE_ENGRAM_IO_WAIT_MIN=8
  Environment=FLARE_ENGRAM_IO_COOP=1
  Environment=FLARE_ENGRAM_PRIORITY_GATE=1
  Environment=FLARE_ENGRAM_WARM_BATCH=2048
  Environment=FLARE_ENGRAM_WARM_LANES=1
  ```

## 50.5 UMA 内存守护（`prod_memguard.sh`）

GB10 是 CPU/GPU 共享物理池的统一内存（UMA）架构，没有传统意义上可靠的进程级 OOM Killer——一旦耗尽整机内存会直接死机失联，只能物理断电重启。

[`tools/boot/prod_memguard.sh`](../tools/boot/prod_memguard.sh) 随 `hyperflare-tp4-memguard.service` 在四节点常驻（内存限额 `64M`），每 2 秒轮询 `/proc/meminfo` 的 `MemAvailable`：
- 连续 3 次低于 **软阈值 `4 GiB`**（`4,194,304 KiB`）：执行 `systemctl --user stop hyperflare-tp4.service`（优雅停服并刷盘）；
- 连续 3 次低于 **硬阈值 `2.5 GiB`**（`2,621,440 KiB`）：执行 `systemctl --user kill --kill-whom=all --signal=KILL hyperflare-tp4.service`（立即止损保住宿主机）。

## 50.6 每节点 100G 本地 NVMe 硬盘前缀缓存

`v2.0.0` 默认开启全量硬盘前缀缓存：

```bash
--prefix-cache-disk "$TP4F_PREFIX_CACHE_DIR" \
--prefix-cache-disk-limit 100G \
--prefix-cache-memory 0 \
--lossless-kv-compression off \
--prefix-cache-drain-on-shutdown=90s
```

- **性能零损耗**：源集群开启前/后冷 Prefill 抽测 8K/32K/128K 完全持平（`9,823.6 / 11,597.5 / 11,657.5 tok/s`），NVMe 实测落盘速率 `~1.52 GB/s`；
- **跨重启复用**：重启服务后长上下文直接从本地 NVMe 恢复前缀，跳过全量 prefill；
- **命名空间隔离**：换核心重导出后自动按核心身份与布局指纹隔离，不会误读旧版本 KV 记录；
- **多机硬约束**：多机 TP4 必须设 `--prefix-cache-memory 0`，且四机同路径同上限（生效上限取四机最小值）。

## 50.7 启动后快速验收

```bash
# ① health 200 + 60s SETTLE
bash tools/boot/wait_health.sh "$TP4F_API_URL"

# ② 四机服务态与 MemAvailable
bash tools/boot/boot-cluster.sh.template status

# ③ 单卡 GPU KV 容量核验（v2.0.0 预期约 7,401,600 tokens，应 >= 6,000,000）
curl -s "$TP4F_API_URL/metrics" | awk '/^flare_total_kv_tokens /{print $2}'

# ④ 单请求流式/非流式冒烟
curl -s -X POST "$TP4F_API_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":16,"temperature":0,"stream":false,"chat_template_kwargs":{"enable_thinking":false}}'
```

---

下一章：[docs/60 — 验收：质量门（含 tool_gate）+ 性能门](60-gates.md)。
