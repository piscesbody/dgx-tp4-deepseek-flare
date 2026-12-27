# 50 — 部署、单端口双权重、加密握手与 `#1147` 运行时架构（v2.7.0）

> **可信级别**：✅ 源集群 2026-12-27 `v2.7.0` Phase 2 双权重正式转正、四机 `2G` 盘缓满容批量淘汰压测 PASS、双核往返与四机按序冷重启（`3→2→1→0`）实测全绿（单端口 `0.0.0.0:8100`、`deepseek-v4.1-flash`、`94820e10` 多机加密握手、`#1147` `disk 25GiB + resident scales` + `100G` 盘缓、Official 久跑 **`3,824,128`** / MOSS 冷启 **`5,024,384`（`5.02M`）** GPU KV、`hostKvPages = 0`、`serviceQPs = 16/0`、`foreignFDs = 0/0/0/0`）。

`v2.7.0` 延续 **4× `systemd` user units + 独立 UMA `MemGuard`** 与**单端口 `0.0.0.0:8100`（`deepseek-v4.1-flash`）三模式设计**（`DEPLOY_MODE=official | moss | both`，由 **MOSS-AI** 接棒已退役的 MoonMath），新增 **`94820e10` 多机强制加密握手**，并经 **`#1233 + #1503` 四机 2G 盘缓满容批量淘汰压测**正式确认 `#1232` 炸服已根治、双权重均可安心启用统一 **`25GiB Engram + 100G 独立盘缓`** 契约。

---

## 50.1 三种部署模式与四机统一目录布局

| `DEPLOY_MODE` | 启用权重 | 端口与模型 ID | 单端口切换（`switch`） | 前缀缓存隔离（100G/机） |
|---|---|---|---|---|
| **`official`**（默认） | 仅 Official | `:8100` / `deepseek-v4.1-flash` | 禁用（fail-closed 拒绝） | `prefix-cache-official` |
| **`moss`** | 仅 MOSS-AI | `:8100` / `deepseek-v4.1-flash` | 禁用（fail-closed 拒绝） | `prefix-cache-moss` |
| **`both`** | Official + MOSS-AI | 共享 `:8100` / `deepseek-v4.1-flash` | 支持无损停服整理切换（约 1–2 分钟，客户端零改配置） | **各自独占** `prefix-cache-official` 与 `prefix-cache-moss`（**严禁混用**） |

四节点保持同路径约定（`$TP4F_V2_ROOT` 默认为 `$TP4F_NODE_WORKROOT/hyperflare-v2`）：

| 路径 | 用途 |
|---|---|
| `$V2/bin/flare` | `v2.7.0` Rust 运行时二进制（四机 SHA256 一致） |
| `$V2/config/{config.toml,development-publisher.json,trust.toml}` | Hyperflare 站点与本地开发签名信任配置 |
| `$V2/config/rendezvous.key` | **`v2.7.0` (`94820e10`) 多机加密握手密钥**（四机完全一致的 `0600` 常规非软链文件，`>= 32 B`，严禁入库） |
| `$V2/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1214/<CORE>/` | Official 16K + 80 图预分发核心 |
| `$V2/cores/models/moss-1214/<CORE>/` | （可选）MOSS-AI 16K + 80 图预分发核心 |
| `$V2/prefix-cache-official/` & `$V2/prefix-cache-moss/` | **按权重绝对隔离**的每节点 `100G` 本地 NVMe 盘缓目录（严禁放 NFS/BeeGFS） |
| `$V2/kernels/` | `b12x` 80 组调优缓存（每机 24–28 GiB，**受保护资产，严禁清理**） |
| `$V2/scripts/prod_memguard.sh` | UMA 内存守护脚本（软阈 4 GiB / 硬阈 2.5 GiB） |
| `~/.config/systemd/user/hyperflare-tp4{,-memguard}.service` | 主服务（`Restart=no`）与绑定 MemGuard 单元 |

---

## 50.2 前置准备：User Linger、`io_uring`、UMA sysctl 与 `0600` 加密握手密钥

在四台节点各执行一次：

```bash
sudo loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger --value        # 必须 yes
cat /proc/sys/kernel/io_uring_disabled              # 必须 0（NVMe 前缀缓存硬前提）
# 持久化 UMA 后台平滑回收水位（防止长跑直接触发 allocstall）
echo 'vm.min_free_kbytes = 262144' | sudo tee /etc/sysctl.d/99-gb10-uma.conf
sudo sysctl -p /etc/sysctl.d/99-gb10-uma.conf
```

### `94820e10` 多机加密握手密钥准备（`v2.7.0` 必填）

上游 `NVIDIA/hyperflare-inference@94820e10` 起，多机 `--rendezvous` 强制启用加密握手——若不传 `--rendezvous-token-file`，服务会直接拒启。`build-hyperflare-runtime.sh` 已自动生成并同步默认密钥 `$V2/config/rendezvous.key`；如需手动创建或轮换：

```bash
# 在 node1 生成 65 B 十六进制随机密钥并严格设 0600，随后同步至 node2..node4：
source tools/lib/site.sh
umask 077
mkdir -p "$(dirname "$TP4F_RENDEZVOUS_TOKEN_FILE")"
openssl rand -hex 32 > "$TP4F_RENDEZVOUS_TOKEN_FILE"
chmod 600 "$TP4F_RENDEZVOUS_TOKEN_FILE"
for h in $TP4F_NODES; do
  [[ "$h" == "${TP4F_NODES%% *}" ]] && continue
  rsync -a "$TP4F_RENDEZVOUS_TOKEN_FILE" "$h:$TP4F_RENDEZVOUS_TOKEN_FILE"
  ssh "$h" "chmod 600 '$TP4F_RENDEZVOUS_TOKEN_FILE'"
done
# 核验四机非软链、0600 且 SHA256 一致（boot-cluster.sh.template G5 与 hyperflare_ctl.py 启动前也会自动强检）
for h in $TP4F_NODES; do
  ssh "$h" "stat -c '%a %s %F' '$TP4F_RENDEZVOUS_TOKEN_FILE' && sha256sum '$TP4F_RENDEZVOUS_TOKEN_FILE'"
done
```

> **注意**：`--stage-only` 预分发阶段**不传** `--rendezvous-token-file`；正式起服（`start` / `install` / `switch`）自动传入并由 G5 护栏校验四机一致且绝非软链。

---

## 50.3 启停与切换操作（Bash 模板 & Python 控制器二选一）

仓库同时提供面向 Linux 头节点的 [`tools/boot/boot-cluster.sh.template`](../tools/boot/boot-cluster.sh.template) 与支持 Windows/Linux 控制机 + 可选 QSFP 多跳 SSH 的 [`tools/boot/hyperflare_ctl.py`](../tools/boot/hyperflare_ctl.py)：

```bash
# ① 干跑预览 systemd 单元（确认含 --rendezvous-token-file 与 100G 独立盘缓）
bash tools/boot/render-systemd-units.sh --dry-run 0 --weight official --prestaged

# ② 首次上线先预分发（见 docs/40 §40.4），再 --prestaged 启动
bash tools/boot/boot-cluster.sh.template prestage --weight official
bash tools/boot/boot-cluster.sh.template start --weight official --prestaged
bash tools/boot/wait_health.sh "$TP4F_API_URL"

# ③ 查看四机服务态、MemAvailable、GPU、RDMA RTS QPs 与 /metrics KV
python3 -B tools/boot/hyperflare_ctl.py status

# ④ 双权重模式（DEPLOY_MODE=both）无损切换至另一套权重（自动校验 0600 密钥 → 检查队列为 0 → rank0 先排空 → 两阶段 UMA 整理 → 起服 → T=1.0 冒烟验收）
python3 -B tools/boot/hyperflare_ctl.py switch --weight moss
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

## 50.4 `v2.7.0` 统一运行契约与 `#1233+#1503` 满容压测实证

`v2.7.0` 控制面启动参数（Official 与 MOSS 统一采用 `25GiB Engram + 100G 独立盘缓 + 加密握手`）：

```bash
--roce-ring --roce-proxy --gpus 0 --memory-limit=-10GiB \
--max-concurrency 32 --mtp-draft-tokens 7 --mtp-adaptive-verification \
--embedding-table-storage disk --embedding-table-workers 8 \
--embedding-table-resident-scales --embedding-table-cache-size 25GiB \
--prefix-cache-disk "$PREFIX_DIR" --prefix-cache-disk-limit 100G \
--prefix-cache-memory 0 --lossless-kv-compression off \
--prefix-cache-drain-on-shutdown=90s \
--rendezvous-token-file "$TP4F_RENDEZVOUS_TOKEN_FILE"
```

### 为什么 `v2.7.0` 可以安心统一启用 `100G` 盘缓（`#1232` 根治实证）

旧版多机盘缓在写满容量并触发大批量 LRU 淘汰/过期 unlink 时，曾因未限流打爆 `shard::Sharded` 每秩 64 帧的非阻塞发送通道（`shard::BACKLOG = 64`），触发 `HOST_CACHE_STORE_SUBMIT_ERROR` 导致通道毒化与服务中断（上游 `#1232`）。

`v2.7.0` 叠加 **`#1503` + `#1233`**（将维护 unlink/truncate 并发限流至 `MAINTENANCE_IN_FLIGHT = shard::BACKLOG / 2 = 32`）后，源集群在四机上专门执行了 **`2G` 盘缓满容批量淘汰压测**（`20261227-v27-prefix-overflow-stress`，**PASS**）：

| 压测维度 | 实测读数 | 工程含义 |
|---|---|---|
| 峰值填充率与在盘条目 | **`100.0%`**（`2,147,475,456 B` / `1,257` 条记录 / `1,246` `.ckpt` 文件 = **`19.6× BACKLOG`**） | 远超 64 帧通道深度的满容写穿 |
| 累计换血倍率与写入量 | **`7.60×`**（累计写入 `15,565.0 MiB`） | 连续 7.6 轮全盘重写淘汰 |
| 累计淘汰与 250 ms 瞬时峰值 | 累计 **`5,291`** 条（`82.7× BACKLOG`）；单 `250 ms` 瞬时 **`+231`** 文件（`3.61× BACKLOG`） | 高频批量淘汰完全受控 |
| 限流退让与并发回载 | **`3,561`** 次 `Retry(Budget)`（`2,151` 次重试成功、**`0` 丢弃**）+ 同窗 **24 路 NVMe `FETCH`**（`570.68 MiB` / `498,651` 复用 token，**24/24 校验一致**） | `STORE` / `FETCH` / `UNLINK` 混跑零互相饿死 |
| 错误与稳定性（`3,538` 总请求） | **`0`** `HOST_CACHE_STORE_SUBMIT_ERROR`、**`0`** `Sharded` 断链/毒化、**`0`** 损坏、**`0`** 崩溃、**`0`** 硬件错 | **确认 `#1232` 根治，安心启用 `100G` 盘缓** |

### `#1147` + `#756` 显存与 GPU KV 跃升（冷启 `5.02M`）

- 受益于 `recipes#756`（TP4 共享 decode `wq_b/wo_a`，实省 `371.25 MiB/卡`），单卡常驻显存从 `v2.6.0` 的 `103.80 GiB` 降至 **`102.94 GiB`**（**`-0.86 GiB/卡`**）；
- 7.5 天未重启久跑态下，Official GPU KV 即达 **`3,824,128` tokens**（超 `v2.6.0` 同期 Phase 1 `+27.47%`）；
- 四机按序冷重启（`3→2→1→0`）清空不可回收 Slab（`822–854 → 457–493 MiB`，`compact_fail` 归零 `[0,0,0,0]`，空闲 `MemAvailable` `119.64–120.21 GiB`）后，MOSS 冷启实测达 **`5,024,384` tokens（`5.02M`）**（较重启前 **`+38.56%`**，`hostKvPages = 0`，持久化 `24/24` 条盘缓自动重载）。

### 50.4.1 按需调节 GPU KV 池大小（`~3.8M – 14.25M` tokens）

如果你的并发长上下文需求高于默认高性能档（`3.82M` 久跑 / `5.02M` 冷启），可在四档之间按需权衡。以下严格区分**源集群实测值**与**按 `~1.16M tokens / GiB` 推导的估算值**：

| 档位 | 配置方式 | 是否重导 | GPU KV 容量（实测 / 估算） | 性能与适用场景 |
|---|---|---|---|---|
| **默认高性能档**（默认推荐） | `ENGRAM_CACHE_SIZE="25GiB"` + `PREFIX_CACHE_LIMIT="100G"` + `80` 张投机图 | 否 | **`3.82M`（Official 久跑）– `5.02M`（MOSS 冷启，实测）**<br><sub>`#756` 省显存 + 冷启清 Slab；`hostKvPages=0`</sub> | 触发 `#1147` `1/2` Engram 整表常驻内存（`24.3 GiB`），同时享 100G 跨重启盘缓，预填与解码综合最优 |
| **零重导大 KV 档（`22GiB`）** | 在 `site/site.env` 将 `ENGRAM_CACHE_SIZE` 降至整表晋升阈值（`24.3 GiB`）以下，设为 **`22GiB`** 后重启 | **否（改参重启即生效）** | **`7.41M`（同核实测）**（v2.7 含 `#756` 更高） | 退回纯盘读行缓，免重导即获 ~2× 大 KV 池，保留 100G 盘缓 |
| **零重导超大 KV 档（`16GiB + 0`）** | 在 `site/site.env` 设 `ENGRAM_CACHE_SIZE="16GiB"` + `PREFIX_CACHE_LIMIT="0"`（关盘缓，省去 staging 与 8.3 GiB 缓冲）后重启 | **否（改参重启即生效）** | **`14.25M`（源集群实测：`14,248,192` tok on MOSS；`14,592,640` on MoonMath，`hostKvPages=0`）** | 极大并发超长上下文（~14 个完整 1M 上下文并发）；牺牲跨重启盘缓复用与部分 Engram 命中率（如保留 `100G` 仅设 `16GiB`/`8GiB` 估算约 `~10M+`） |
| **极限大 KV 档（重导）** | 重导核心时将 `--speculative-graph-budget` 从 `80` 回调至 `14`（或 `32`），配合运行时 `ENGRAM_CACHE_SIZE="22GiB"` | **是（需重导）** | **`10.03M – 10.35M+`（同机实测参考）** | 在保留 22 GiB Engram 与 100G 盘缓的前提下最大化 GPU KV |

- **免重导快速切换示例**：
  ```bash
  # 1. 在 site/site.env 中修改（例如大 KV 档）：
  #    ENGRAM_CACHE_SIZE="22GiB"   # 或 "16GiB"（如需 14.25M 可同步设 PREFIX_CACHE_LIMIT="0"）
  # 2. 优雅停服并重新安装单元 + 重启（无需重新导出核心）：
  python3 -B tools/boot/hyperflare_ctl.py stop
  python3 -B tools/boot/hyperflare_ctl.py start --weight official
  python3 -B tools/boot/hyperflare_ctl.py status   # 核对 gpu_kv_tokens 与 host_kv_pages=0
  ```
- **精确向下封顶（可选）**：如需在物理可用上限内精确锁定 KV 池大小，可在启动参数附加 `--kv-cache-limit <TOKENS>`（**只支持向下钳制**）。

#### 调节 KV 池的三条安全红线

1. **不要把 `--memory-limit` 压薄到 `-8GiB` 以内**：默认 `-10GiB` 为每节点宿主机与 64K UMA 预留安全垫；继续压薄极易在并发分配或内核页缓存波动时撞上 128 GiB UMA 的 `MemGuard` 软线（`4 GiB`）甚至硬线（`2.5 GiB` `SIGKILL`）。
2. **GB10 UMA 下严禁开启 `--kv-cache-extend ram`**：统一内存平台上 `Host KV` 与 GPU 共享同一块 128 GiB 物理内存池，生产环境始终保持 **`hostKvPages = 0`**。
3. **长跑后 KV 缩水先有序重启清 Slab，再调参数**：若发现实际分配 KV 偏低，先按 [docs/70 §70.10.2](70-troubleshooting.md) 执行一次四机有序重启（`rank 3 → 2 → 1 → 0`）清空不可回收 `SUnreclaim` Slab（源集群实测冷启可把 MOSS KV 从 `3.63M` 直接抬回 **`5.02M`**，**`+38.56%`**），再判断是否需要下调 `ENGRAM_CACHE_SIZE`。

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
