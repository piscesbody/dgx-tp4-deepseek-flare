# 50 — 部署、单端口双权重与 `#1147` 运行时架构（v2.6.0）

> **可信级别**：✅ 源集群 2026-12-20 `v2.6.0` Phase 2 双权重正式转正与往返切换实测全绿（单端口 `0.0.0.0:8100`、`deepseek-v4.1-flash`、`#1147` `disk 25GiB + resident scales`、四机有序重启后 Official **`3,801,088`** / MoonMath **`3,589,888`** GPU KV、`hostKvPages = 0`、`serviceQPs = 16/0`、`foreignFDs = 0/0/0/0`）。

`v2.6.0` 延续了 **4× `systemd` user units + 独立 UMA `MemGuard`** 架构，并将服务层全面收敛为**单端口 `0.0.0.0:8100`（`deepseek-v4.1-flash`）三模式设计**（`DEPLOY_MODE=official | moonmath | both`），彻底移除了 `v2.3.0` 的 `:8101` steering sidecar 代理。

---

## 50.1 三种部署模式与四机统一目录布局

| `DEPLOY_MODE` | 启用权重 | 端口与模型 ID | 单端口切换（`switch`） | 前缀缓存隔离 |
|---|---|---|---|---|
| **`official`**（默认） | 仅 Official | `:8100` / `deepseek-v4.1-flash` | 禁用（fail-closed 拒绝） | `prefix-cache-official`（100G/机） |
| **`moonmath`** | 仅 MoonMath | `:8100` / `deepseek-v4.1-flash` | 禁用（fail-closed 拒绝） | `prefix-cache-moonmath`（100G/机） |
| **`both`** | Official + MoonMath | 共享 `:8100` / `deepseek-v4.1-flash` | 支持无损停服整理切换（约 1–2 分钟，客户端零改配置） | **各自独占** `prefix-cache-official` 与 `prefix-cache-moonmath`（各 100G/机，**严禁混用**） |

四节点保持同路径约定（`$TP4F_V2_ROOT` 默认为 `$TP4F_NODE_WORKROOT/hyperflare-v2`）：

| 路径 | 用途 |
|---|---|
| `$V2/bin/flare` | `v2.6.0` Rust 运行时二进制（四机 SHA256 一致） |
| `$V2/config/{config.toml,development-publisher.json,trust.toml}` | Hyperflare 站点与本地开发签名信任配置 |
| `$V2/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/<CORE>/` | Official 16K + 80 图预分发核心 |
| `$V2/cores/models/moonmath-1214/<CORE>/` | （可选）MoonMath 16K + 80 图预分发核心 |
| `$V2/prefix-cache-official/` & `$V2/prefix-cache-moonmath/` | **按权重绝对隔离**的每节点 100G 本地 NVMe 盘缓目录（严禁放 NFS/BeeGFS） |
| `$V2/kernels/` | `b12x` 83 组调优缓存（每机 24–28 GiB，**受保护资产，严禁清理**） |
| `$V2/scripts/prod_memguard.sh` | UMA 内存守护脚本（软阈 4 GiB / 硬阈 2.5 GiB） |
| `~/.config/systemd/user/hyperflare-tp4{,-memguard}.service` | 主服务（`Restart=no`）与绑定 MemGuard 单元 |

---

## 50.2 前置准备：User Linger、`io_uring` 与 UMA sysctl

在四台节点各执行一次：

```bash
sudo loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger --value        # 必须 yes
cat /proc/sys/kernel/io_uring_disabled              # 必须 0（NVMe 前缀缓存硬前提）
# 持久化 UMA 后台平滑回收水位（防止长跑直接触发 allocstall）
echo 'vm.min_free_kbytes = 262144' | sudo tee /etc/sysctl.d/99-gb10-uma.conf
sudo sysctl -p /etc/sysctl.d/99-gb10-uma.conf
```

---

## 50.3 启停与切换操作（Bash 模板 & Python 控制器二选一）

仓库同时提供面向 Linux 头节点的 [`tools/boot/boot-cluster.sh.template`](../tools/boot/boot-cluster.sh.template) 与支持 Windows/Linux 控制机 + 可选 QSFP 多跳 SSH 的 [`tools/boot/hyperflare_ctl.py`](../tools/boot/hyperflare_ctl.py)：

```bash
# ① 干跑预览 systemd 单元
bash tools/boot/render-systemd-units.sh --dry-run 0 --weight official --prestaged

# ② 首次上线先预分发（见 docs/40 §40.4），再 --prestaged 启动
bash tools/boot/boot-cluster.sh.template prestage --weight official
bash tools/boot/boot-cluster.sh.template start --weight official --prestaged
bash tools/boot/wait_health.sh "$TP4F_API_URL"

# ③ 查看四机服务态、MemAvailable、GPU、RDMA RTS QPs 与 /metrics KV
python3 -B tools/boot/hyperflare_ctl.py status

# ④ 双权重模式（DEPLOY_MODE=both）无损切换至另一套权重（自动检查队列为 0 → rank0 先排空 → 两阶段 UMA 整理 → 起服 → T=1.0 冒烟验收）
python3 -B tools/boot/hyperflare_ctl.py switch --weight moonmath
python3 -B tools/boot/hyperflare_ctl.py switch --weight official

# ⑤ 整组优雅停服（永远主秩 rank 0 先排空 90s，再停 peers）
python3 -B tools/boot/hyperflare_ctl.py stop
```

### 四条不可违反的运维铁律

1. **永远主秩 rank 0 先排空，再停 peers**：从秩若先于主秩停止，会提前断开控制通道并触发 `native replay did not drain`。
2. **永远先 `--stage-only --tensor-parallel 4` 预分发验签，再 `--prestaged` 启动**：杜绝 CX7 在线分发通道冲突。
3. **停服后、起服前四机空闲整理 UMA**：执行 `sync && drop_caches=3 && compact_memory=1`（`switch` 流程执行两阶段空闲整理并核对四机 `MemAvailable >= 118 GiB`）。
4. **`Restart=no`**：TP4 环网是紧耦合集合通信拓扑，任一秩意外退出都必须整组 `stop` → 排障 → 整组 `start`。

---

## 50.4 `v2.6.0` 核心启动参数与 `#1147` 权衡（KV 容量 vs 性能）

`v2.6.0` 控制面启动参数（由 `render-systemd-units.sh` 与 `hyperflare_ctl.py` 统一生成）：

```bash
--roce-ring --roce-proxy --gpus 0 --memory-limit=-10GiB \
--max-concurrency 32 --mtp-draft-tokens 7 --mtp-adaptive-verification \
--embedding-table-storage disk --embedding-table-workers 8 \
--embedding-table-resident-scales --embedding-table-cache-size 25GiB \
--prefix-cache-disk "$PREFIX_DIR" --prefix-cache-disk-limit 100G \
--prefix-cache-memory 0 --lossless-kv-compression off \
--prefix-cache-drain-on-shutdown=90s
```

### 两个必知的上游变更与架构权衡

1. **`#1147`（`hybrid` → `disk 25GiB + resident scales`）的 KV 容量 vs 性能权衡**：
   - 上游 `runtime#1147` 退役了 `--embedding-table-storage hybrid`，将整表晋升统一收敛到 `disk` 路径；传入 `--embedding-table-cache-size 25GiB --embedding-table-resident-scales` 后，服务日志确认 `24.3 GiB · disk (1/2 tables RAM, disk+RAM scales) · 2162 MiB row cache`——直接把一半 Engram 大表与全部 scale 常驻内存，大幅减少磁盘等待，实测 sparkDash 整轮 Engram 行命中率达 **`74.65%`**。
   - **容量权衡**：相较 `v2.3.0`（22 GiB 纯行缓存 + 14 张投机图，GPU KV `~10M` tokens），`v2.6.0` 的 `25 GiB` 半表常驻 + `80` 张投机图将可用 GPU KV 池收敛至 **Official `3.80M` / MoonMath `3.59M` tokens**（约 3.6–3.8 个完整 1M 上下文并发，且零 Host KV 溢出 `hostKvPages = 0`），换来 **32K Prefill `+11.71%`、`project-8k` 全并发 `+3.3% ~ +7.2%`、32K/128K 热首字 `17.50 / 32.12 ms`** 的全面提速。本仓启动验收底线设为 **`gpuKvTokens >= 3,000,000` 且 `hostKvPages == 0`**。
   - **长跑 Slab 注意**：连续运行 25h+ 若主秩不可回收 Slab 累积至 ~845 MiB，可能把 KV 挤到略低于 `3.00M`；此时切勿放宽门限，按 [docs/70 §70.10.2](70-troubleshooting.md) 执行四机有序重启（`3→2→1→0`）即可一键恢复至 `3.59M–3.80M`。
2. **`#1178` 退役 `--mtp-adaptive-verification-alpha`**：
   - 上游 `runtime#1178` 已删除该 CLI 参数（内部默认恒为 `1.0`），若继续沿用旧脚本传入该参数，四秩启动会直接报解析错误退出 `2`。本仓 `v2.6.0` 所有脚本均已移除该参数。

### 50.4.1 按需调节 GPU KV 池大小（`~3.6M – 10.3M+` tokens）

如果你的并发长上下文需求高于默认的 `3.59M – 3.80M` tokens（约 3.6–3.8 个完整 1M 上下文并发），可以按实际负载在三档之间自由权衡。以下严格区分**源集群实测值**与**按 `~1.16M tokens / GiB` 推导的估算值**：

| 档位 | 配置方式 | 是否重导 | GPU KV 容量（实测 / 估算） | 性能与适用场景 |
|---|---|---|---|---|
| **默认高性能档**（默认） | `ENGRAM_CACHE_SIZE="25GiB"` + `80` 张投机图 | 否 | **`3.59M – 3.80M`（实测）**<br><sub>MoonMath `3.59M` / Official `3.80M`</sub> | 触发 `#1147` `1/2` Engram 整表常驻内存（`24.3 GiB`），预填、解码与 Engram 行命中率（`74.65%`）全面最优 |
| **零重导大 KV 档**（推荐免重导扩容） | 在 `site/site.env` 将 `ENGRAM_CACHE_SIZE` 调低至整表晋升阈值（`24.3 GiB`）以下后重启：<br>• 设为 **`22GiB`**：退回纯盘读行缓存<br>• 设为 **`16GiB` / `8GiB`**：进一步释放常驻缓存 | **否（改参重启即生效）** | • `22GiB`：**`7.41M`（同核实测）**<br><sub>相对同核 `3.60M` 直接翻倍</sub><br>• `16GiB` / `8GiB`：**`~10M+`（按 `~1.16M tok/GiB` 推导估算）** | 免重导即可获得 2× 至 3× 大 KV 池，适合超长多路 Agent 上下文；代价是 Engram 行命中率下降，部分冷预填与高并发解码吞吐小幅回落 |
| **极限大 KV 档** | 重导核心时将 `--speculative-graph-budget` 从 `80` 回调至 `14`（或 `32`），配合运行时 `ENGRAM_CACHE_SIZE="22GiB"` | **是（需重导）** | **`10.03M – 10.35M`（同机实测参考）** | 最大化单卡 GPU KV 上限，同时保留 22 GiB Engram 盘读行缓存 |

- **免重导快速切换示例（以 `22GiB` 档为例）**：
  ```bash
  # 1. 在 site/site.env 中修改或取消注释：
  #    ENGRAM_CACHE_SIZE="22GiB"   # 或 "16GiB" / "8GiB"
  # 2. 优雅停服并重新安装单元 + 重启（无需重新导出核心）：
  python3 -B tools/boot/hyperflare_ctl.py stop
  python3 -B tools/boot/hyperflare_ctl.py start --weight official
  python3 -B tools/boot/hyperflare_ctl.py status   # 核对 gpu_kv_tokens 与 host_kv_pages=0
  ```
- **精确向下封顶（可选）**：如需在物理可用上限内精确锁定 KV 池大小（例如跨版本对比时锁齐同一 KV 容量），可在启动参数附加 `--kv-cache-limit <TOKENS>`（**只支持向下钳制**，无法突破物理剩余内存上限）。

#### 调节 KV 池的三条安全红线

1. **不要把 `--memory-limit` 压薄到 `-8GiB` 以内**：默认 `-10GiB` 为每节点宿主机与 64K UMA 预留安全垫；继续压薄（如 `-6GiB`）极易在并发分配或内核页缓存波动时撞上 128 GiB UMA 的 `MemGuard` 软线（`4 GiB` 触发优雅停服）甚至硬线（`2.5 GiB` `SIGKILL`）。
2. **GB10 UMA 下严禁开启 `--kv-cache-extend ram`**：统一内存平台上 `Host KV` 与 GPU 共享同一块 128 GiB 物理内存池，不仅无法真正“扩出”额外内存，还引入上游换入换出与稳定性风险；生产环境始终保持 **`hostKvPages = 0`**。
3. **长跑 25h+ 后 KV 缩水先有序重启清 Slab，再调参数**：若发现实际分配 KV 异常偏低，先按 [docs/70 §70.10.2](70-troubleshooting.md) 执行一次四机有序重启（`rank 3 → 2 → 1 → 0`）释放累积的不可回收 `SUnreclaim` Slab 碎片，再以干净重启态读数判断是否需要下调 `ENGRAM_CACHE_SIZE`。

---

## 50.5 UMA 内存守护（`prod_memguard.sh`）

GB10 是 CPU/GPU 共享物理池的统一内存架构，没有进程级 OOM Killer 兜底——耗尽内存等于整机锁死断电。[`tools/boot/prod_memguard.sh`](../tools/boot/prod_memguard.sh) 随 `hyperflare-tp4-memguard.service` 在四机常驻（`MemoryMax=64M`），每 2 秒检查 `/proc/meminfo`：
- 连续 3 次 `MemAvailable < 4 GiB`：优雅 `systemctl --user stop hyperflare-tp4.service` 并触发 90s 刷盘；
- 连续 3 次 `MemAvailable < 2.5 GiB`：立即 `SIGKILL` 止损保住宿主机。

---

## 50.6 启动后快速验收（E0 身份门）

```bash
# ① health 200 + 60s SETTLE
bash tools/boot/wait_health.sh "$TP4F_API_URL"

# ② 四机状态、serviceQPs=16、GPU KV >= 3,000,000 且 hostKvPages=0
python3 -B tools/boot/hyperflare_ctl.py status

# ③ T=1.0 对齐采样契约冒烟（注意：1214 有效采样固定 T=1.0 / top_p=1.0，勿传 top_k）
curl -s -X POST "$TP4F_API_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":16,"temperature":1.0,"top_p":1.0,"stream":false,"chat_template_kwargs":{"enable_thinking":false}}'
```

---

下一章：[docs/60 — 验收：Eval v2（L0–L4）+ sparkDash 社区对榜 + 传统门](60-gates.md)。
