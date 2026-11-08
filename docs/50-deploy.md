# 50 — 部署与启动

> **可信级别**（按小节标注）：
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 50.1 部署布局 | ✅/⚠️ 混合 | ✅ 目录约定沿用源集群已验证工作区布局与本仓脱敏脚本的路径常量；⚠️ 复刻集群按本节自建后未全链复验 |
> | 50.2 boot 流程 | ✅/⚠️ 混合 | ✅ preseed→起服→health→SETTLE 全链在源集群停服窗实测（起服 16 min→50 s、毒化事故与 SETTLE 均实录）；⚠️ 本仓 boot 入口当前仅 `tools/boot/wait_health.sh`，完整 `boot 模板位于 tools/boot/boot-cluster.sh.template（已内建 SHA 断言/内存等待门/orbit.toml 备份三护栏；promote 产物位统一为 $TP4F_NODE_WORKROOT/package-current/）。

## 50.1 部署布局

四机**同路径**约定（`NODE_WORKROOT` = site.env 的 `$TP4F_NODE_WORKROOT`，每节点各一份，路径逐字相同）。本仓工具（export/boot/observe）都按此布局解析：

| 目录 | 用途 | 产生方 |
|---|---|---|
| `$NODE_WORKROOT/upstream-baseline/source` | 上游源码树 + 站点补丁工作区（导出期 cwd；四机 digest 必须全等） | docs/30 |
| `$NODE_WORKROOT/upstream-baseline/dist` | 导出期 heliopause/ignition Python 包（export-econ 时此处换成 econ dist，见 docs/40 §40.4.2） | docs/30 / docs/40 |
| `$NODE_WORKROOT/upstream-baseline/transport-bin` | peer 侧导出用 `flare` 二进制（checkpoint-connect 需要） | docs/40 §40.1.2 |
| `$NODE_WORKROOT/export-venv` | 导出 venv（6.2 GB，四机同路径，PYTHONPATH 按 site-packages 解析） | docs/40 §40.1.1 |
| `$NODE_WORKROOT/flashinfer-tip` | flashinfer git pin（03de0b66）检出，导出期 PYTHONPATH 前置 | docs/40 §40.1.1 |
| `$NODE_WORKROOT/dist-current` | **服务运行时**权威位：`flare` + `flare_heliopause*`（起服 boot 断言指向它） | docs/40 §40.7.3（`tools/export/build_runtime.py` 产物拷入） |
| `$NODE_WORKROOT/pkg-master/<名>` / 起服位（`pkg-serve/<serve>` 形态） | 包权威副本 / 起服硬链位（promote 语义，docs/40 §40.7.2） | docs/40 |
| `$NODE_WORKROOT/runs/` | 量具与观测产物（golden 输出、soak 数据、validation） | tools/*（`TP4F_RUNS_DIR` 可覆盖） |
| `~/.local/lib/flare-agent/flare` | flare-agent（systemd user service，见 50.4） | `flare agent install` |
| `~/.cache/flare/packages/` | orbit 包缓存 + preseed 预置目录（`<deployment id>-<清单字节数>`） | 运行时 + preseed |
| `~/.cache/flare/models/1017/<rev>` | helios 模型域权重（peer 侧持久，含 `.flare-verified.json`） | 起服分发 |
| `~/.config/flare/orbit.toml` | orbit 控制面配置（配对写入；持久启动会重写它——备份纪律见 50.5.3） | `flare orbit pair` |

`build_runtime.py` 另建 `$NODE_WORKROOT/build-runtime/`（构建工作区：`target/`、`dist/`、各段 `.log`、`build-results.json`），产物手动/脚本同步到 `dist-current`。

## 50.2 boot 流程

### 50.2.1 概念链

```
preseed-cache 注入 → 起服（orbit run）→ wait_health（/health=200）→ SETTLE 60 s → 就绪
```

1. **preseed**（node1，docs/40 §40.5.2 四行）：把包目录硬链预置成 orbit 期望的缓存目录；不做的话 node1 会同盘真拷 489 GB（起服 16 分钟）。
2. **起服**：boot 入口以 `flare orbit run <包>/model.safetensors` 拉起四秩（rank 是 agent 子进程，见 50.4）。
3. **wait_health**：`tools/boot/wait_health.sh`，用法：

   ```bash
   bash tools/boot/wait_health.sh "$TP4F_API_URL"    # 缺省 http://127.0.0.1:8100
   ```

   逐秒轮询 `/health`，200 即返回 `health=200 after Ns`；300 s 超时退出码 1。
4. **SETTLE 60 s**：**health 200 ≠ 全组就绪**。源集群实录：rank0 的 HTTP server 先于四机 collective 握手可用，此刻发请求 → `RoCE collective ... transport is poisoned` → 四机 rank 全部退出。本仓 [`tools/boot/wait_health.sh`](../tools/boot/wait_health.sh) 已内建 SETTLE：首个 200 后持窗 60s 并复验（持窗期翻动 exit 2），返回 0 后才发第一个请求。

起服命令形态（⚠️ 源集群收据 argv 转写，供理解概念；完整可用模板见 50.2.4）：

```bash
# node1 上：包路径、运行时、断言全部走 site/recipe 变量，不硬编码
"$NODE_WORKROOT/dist-current/flare" orbit run \
  "<pkg-serve>/<serve>/model.safetensors" \
  --cluster "$TP4F_ORBIT_CLUSTER" --persistent --detach \
  --gpus 0 --tensor-parallel 4 --roce-ring \
  --max-concurrency 32 --mtp-draft-tokens 5 \
  --mtp-adaptive-verification --mtp-adaptive-verification-alpha 0.75 \
  --embedding-table-storage disk --embedding-table-resident-scales \
  --embedding-table-cache-size 1GiB \
  --host 0.0.0.0 --port "$TP4F_API_PORT" \
  --served-model-name "deepseek-v4.1-flash" \
  --executable "$NODE_WORKROOT/dist-current/flare"
```

现役形态**无 `--memory-limit`**（KV 池自动放开，见 50.3）；历史锚 v0.23b 曾显式 `--memory-limit=106GiB`，保留为按需复用项而非缺口。收据形态里 boot 脚本对 runtime 做 SHA 断言后才 exec（防指针漂移）。

### 50.2.2 起服前检查（与 docs/40 SOP 共用开窗纪律）

- node1 `MemAvailable ≥ 30 GiB`（等待门，50.3）；涉及 UMA 的动作先停服并等释放。
- GID 断言（reboot/换核后必做）：四机每口 RoCEv2 GID 齐 index 3（docs/70 地雷清单）。
- autoheal 已摘（50.6）；SHA 断言值从 `sha256sum` 实测回填，禁手敲。
- 长常量（hash/key）禁手敲：脚本上传 + 现场读取 + 长度/逐字断言后再执行（源集群四次转录事故教训，其中一次 63-hex key 手敲错导致 boot 失败）。

### 50.2.3 停止

整组停止唯一入口：

```bash
"$NODE_WORKROOT/dist-current/flare" orbit stop "$TP4F_ORBIT_CLUSTER"
```

**不单独恢复秩、不裸启旧代、不凭历史 PID 操作**（docs/00 与源集群纪律）：rank 是 agent 子进程，单秩拉起会绕开同代一致性；要停就 `orbit stop` 整组，要起就新组整起。停止后核四机 rank 进程归零、health 归 000，再继续下一步动作。

### 50.2.4 boot 脚本本体（本仓现状）

本仓**不提供成品 boot 脚本**，`tools/boot/` 现仅含 `wait_health.sh`。完整入口以模板形态规划（`boot-cluster.sh.template`，凭据/路径行全部变量化为 `$TP4F_*`），**随设备窗口完善；当前以本章流程文档为准**，请勿从本章命令块拼凑后直接投入生产——50.2.1 的命令块是概念转写，缺 SHA 断言、SETTLE 与日志落盘等已验证环节。

## 50.3 KV 池公式与内存红线

### 50.3.1 公式与等待门（v0.23b 锚；config/recipe.env 沉淀）

```
KV_tokens = min(MemAvailable, cap) ÷ 890 B/tok
```

- 每秩 KV 页字节成本 ~890 B/tok（`KV_BYTES_PER_TOKEN=890`）。
- **起服等待门**：node1 `MemAvailable ≥ 30 GiB` 才允许起服（`KV_MEM_GATE_GIB=30`）。散布根因是"停服后 15 s 就起服"——前代 rank 的 UVM 归还未落定，KV 池容量每靴漂移；等待门 + 同口径观测才可跨靴比对。
- 历史 v0.23b 锚曾配 `--memory-limit=106GiB` cap；现役基座 boot argv **无 memory-limit**，KV 自动放开（按可用内存顶格）。cap 保留为按需复用项。
- KV 观测指标：`/metrics` 的 `flare_total_kv_tokens`（`tools/observe/soak_logger.sh` 每 60 s 采样该值 + active + uptime）。

### 50.3.2 rank0 与 peers 差异

KV 池是**每秩本地分配**，但四机内存水位不同：

- rank0（node1）受头节点内存限制（orbit 控制器 + 采集/存储角色额外占用约 0.3 GiB 级 + 管理面进程），KV 池小于 peers；
- peers 内存纯净，KV 池顶格。

**参考值（源集群 64k 内核实测）**：

| 场景 | rank0 | peers |
|---|---|---|
| 冻结基座首启（BASE-FREEZE-e2ee0ea4） | 17,869,440 tok（~15.4 GiB） | 21,029,760 tok（~18.0 GiB） |
| 2026-11-06 重启后同配置 | 21,816,192 tok | ~21,029,760 tok |

同一配置两次启动 rank0 相差 ~4 M tok（~3.5 GiB），正是"无等待门时 KV 池散布"的直接证据；`/metrics` 报告的是 rank0 值，跨靴对比以等待门齐备为前提。验收对齐的 KV 量级判据见 50.8。

### 50.3.3 OOM = 断电级红线

统一内存（UMA）架构下 OOM 会**整机死机、需断电重启**。纪律：

- 涉及 UMA 内存的动作（导出/编译/量化/大规模采集）**先停服释放**，等 MemAvailable 回落再动；
- 服务在线期间**必须先算内存账**再启动任何大内存进程；
- 量具跑前 `free -h` + 确认无活动请求（docs/40 纪律 7 同源）；
- agent cgroup 的 memory.current 不能当作完整 UMA 硬上限依据（源集群实测 cgroup 账与 NVML 报告差 ~82 GiB，页归属重叠），不要据此设 cgroup MemoryMax。

## 50.4 flare-agent

flare-agent 是四机常驻的节点代理：四机的 rank 进程是它的子进程，orbit 控制器经它与各节点通信。

### 50.4.1 安装与形态（上游快照文档转写）

```bash
# 各节点执行（四台都装）
/usr/bin/flare agent install          # 源码构建则用 flare/target/release/flare agent install
systemctl --user status flare-agent   # 核验
journalctl --user -u flare-agent      # 日志
```

要点：

- 安装器把 flare 可执行拷到 `~/.local/lib/flare-agent/flare`，启用并重启 `flare-agent` **systemd user service**，并请求 login lingering（用户不登录也保活）。
- 默认监听 `0.0.0.0:29900`（`--listen IP:PORT` 可改）；配对用 one-time join code（24 h 有效），可信网络可用 `--accept-first`（只放行第一个控制器，不重置既有配对）。
- 控制器密钥文件（`controller.key`，位于 `~/.config/flare/orbit/` 下）**mode 0600**（首次 `flare orbit` 命令生成）；节点密钥 `~/.config/flare/agent/node.key` 同为 0600；授权控制器表在 `~/.config/flare/agent/controllers.toml`。指纹 = 公钥 SHA-256 小写 hex。
- **CPUAffinity**：源集群将 agent 服务持久化绑到快核集（`CPUAffinity=5-9 15-19`，十个 X925 快核），rank 继承同核集合；与对照项目的同核同集合判定互证，prose 方向 +4~5%。复刻时按本站快核拓扑设 `systemctl --user edit flare-agent` 并持久化。
- **升级纪律**：替换 agent 必须整组停服再起（rank 是 agent 子进程，热换会把旧 rank 留在旧二进制上）；保留回滚锚（旧二进制 `.bak`）。

## 50.5 orbit 组管理

### 50.5.1 组名约定

组名建议带时间戳与代号，如 `flare-<代号>-<UTC 时间戳>-<短随机>`（源集群现役形如 `flare-upstream-baseline-20261106T070136Z-2ee2`）。**每代起服用新组名**（唯一生命周期原则：不往旧组里续秩，STOP 按组精确退出）。集群名用 site.env 的 `$TP4F_ORBIT_CLUSTER`（配方默认 `tp4`，源集群原值为内部名，复刻自定）。

### 50.5.2 组操作

```bash
"$NODE_WORKROOT/dist-current/flare" orbit status --cluster "$TP4F_ORBIT_CLUSTER"   # 观测（soak_logger 同款用法）
"$NODE_WORKROOT/dist-current/flare" orbit stop  "$TP4F_ORBIT_CLUSTER"             # 整组停止（唯一停止入口）
```

- `orbit status` 输出各秩 holder 与退出状态；`soak_logger.sh` 用它每 5 分钟抓 `held by`/`exited` 计数。
- **STOP 整组纪律**：停止后核四机 rank 进程归零（源集群重启窗实录：`rc=0`、组 stopped、health 000、四机 rank 进程 0）；部分秩存活时不继续。
- **不单独恢复秩**：任何秩退出 = 整组判废，走 STOP → 排障（docs/70）→ 新组整起。

### 50.5.3 orbit.toml 备份纪律（坑实录）

**持久启动（`--persistent`）会重写 `~/.config/flare/orbit.toml`**。源集群 2026-11-06 重启窗实录：持久启动把 orbit.toml 重写为新哈希，控制器侧组块随之变化；从窗内备份恢复原文件（原 `orbit.toml` + 组块）后 health 仍 200。纪律：

- 动 boot/持久化前**先备份** `~/.config/flare/orbit.toml` 与其组块；
- 恢复后必须 health 复验（200 + SETTLE）；
- 收据侧把 orbit.toml SHA256 入档（冻结基座收据即录 `orbitTomlSHA256`），重启窗前后可对账。

## 50.6 autoheal 与 fleet-watchdog

两件都是源集群站点工具（未随本仓收录），复刻按概念自建或先不用（首复刻建议先无 autoheal，见下）。

### 50.6.1 autoheal（cron 自动拉起）

形态：cron 每分钟跑 autoheal 脚本 → 健康判断 → 不健康则调用 boot 入口整组拉起。

- **何时摘**：一切实验窗/重导出/boot 改造**开窗第一件事就是摘 autoheal**（注释 crontab 行并记录回装时刻）——不摘的后果是用旧 runtime 抢起服务：GPU 持有冲突 + 吃掉 MemAvailable（源集群两次抢跑事故）。
- **何时复位**：关窗/新代验收通过后，autoheal 指向**新 boot 入口**再回装（回装后核活跃行数=1）。
- 首次复刻不建议启用 autoheal：它依赖已验证的 boot 链与身份断言，链没立起来前自动拉起只会掩盖问题。

### 50.6.2 fleet-watchdog（分层探测，只告警不拆线）

源集群形态（node1 常驻，60 s timer）：

| 层 | 探测对象 | 判据要点 |
|---|---|---|
| L1 秩状态 | 四机 rank/agent 进程态（经 node1 SSH 跳板） | 状态判据取 `running` 精确值（`paused` 时 Running 仍 true 的教训）；名字实时派生不写死 |
| L2 health | `GET /health` | 3 s 超时，200 才过 |
| L3 金丝雀 | POST `/v1/chat/completions` | 固定 prompt + max_tokens=1，90 s 超时；固定 prompt 使命中前缀缓存、usage 可辨识（实测延迟 0.35–0.48 s） |
| L4 内存水位 | 四机 MemAvailable | YELLOW/RED 阈值告警 |
| L5 GID 守卫 | 四机×每口 RoCEv2 GID | 期望 idx GID 空/非 RoCEv2 = 洞（黄）；地址/netdev 与期望不符 = mismatch（黄）；期望映射由 baseline 配置化生成、禁手改；**yellow-only 不进 overall 判定** |

要点：

- 实战验证过一轮 60 s 内捕捉真实服务中断（检测延迟 = 1 轮）；GID 注入演练闭环（注入 → 60 s 报黄 → heal 真修 → 复绿）。
- **只告警不自动拆线**（fail-safe 而非 fail-closed）——自动拆线守卫是已登记的借鉴缺口，不在复刻最小集里。
- 重启后 GID 层首采样可能见到瞬态缺项（开机早期一个端口 GID 未填充），~1 分钟后自愈为齐；持续缺项才走 GID 洞流程（docs/70）。
- watchdog 与 autoheal 是两层：watchdog 看全局，autoheal 动服务；实验窗摘 autoheal 时 watchdog 可留（只读探测）。

## 50.6.5 prefix-cache-disk（v1.1.0 生产配置）

多机纯磁盘前缀缓存：KV 逐出的前缀 checkpoint 持久落盘本地 NVMe，服务重启后同会话首请求直接从盘恢复上下文，跳过全量 prefill。实测：600K 上下文重启后恢复 394,714 tokens 仅 1 秒（冷跑同题约 86 秒）；同款部署社区实证 1,044,058 tokens 恢复 2.98 秒。上限即包契约每请求 1,048,576 tokens。

**配置**（boot 模板已内建，在 S0 argv 后追加三旗标）：

```bash
--prefix-cache-memory 0 \
--prefix-cache-disk ~/.cache/flare/prefix-cache/main \
--prefix-cache-disk-limit 32GiB
#（路径=四机同路径、本地 NVMe；limit 见下方容量算账）
```

**前提检查**（boot 模板 G4 已内建，人工核对清单）：

- `cat /proc/sys/kernel/io_uring_disabled` = **0**（io_uring 可用是硬前提）
- 记录目录在**本地 NVMe**（O_DIRECT 直写；禁放 NFS/BeeGFS 等网络文件系统）
- 四机**同参同路径**：orbit 转发同一 argv，各机 home 同路径即满足

**机制与约束**（复刻必知）：

| 项 | 语义 |
|---|---|
| 多机强制 | `--prefix-cache-memory 0`（非 0 拒启）；每机本地目录只存自己 rank 的分片，四机文件同名等长；rank0 统一索引；生效 limit = 各机最小值 |
| 写入 | 每轮请求的前缀 checkpoint 发布即后台流式落盘（不等 KV 压力触发）；io_uring + O_DIRECT、8MiB 分块、不污染 page cache；正常停服即已提交 |
| 断电语义 | 极端断电最多退回上一个已 commit 检查点；缺口重算补上（代价几秒，不是错误） |
| 命中 | 逐字节 token 前缀匹配，恢复最深一致点；客户端历史被改写（如 auto-compact）则退到最深一致处 |
| 命名空间 | 按「包身份+投机状态模式+布局指纹」隔离——换包/重导出自动换命名空间不误读旧记录；记录目录随包退役同删 |
| 代价 | staging 常驻 ≈344 MB/机（KV 容量 −1.8%，实测 21,277,312 → 20,811,264）；prefill 三档 ±1% 持平；C1 无格回退；出盘速率 ~570 MB/s/机 |

**容量怎么选 limit**：

```
KV 全池镜像上限 ≈ KV tokens × 890 B/token ≈ 17.6 GiB/机（本集群 20.8M tokens 口径）
记录树有链式重复、占用超线性 ⇒ 建议 limit = 全池上限的 1.5–2×
本站取 32GiB/机（四机盘各 2.4T+ 可用；首日实测 1.6GB，用量 5%）
```

**回滚**：删三旗标按原 argv 重启即可，无残留（记录目录可留可删）。

验收（复刻方）走 [docs/60 §prefix-cache-disk 四门微套件](60-gates.md)。

## 50.7 采样契约提醒

**包契约钉死了采样参数**：`temperature` / `top_p` / `top_k` / `min_p` 全部无效（静默 clamp 到包默认），**只有 `seed` 生效且默认 0**——同一请求重复发送逐字相同。这与官方云 API 相反（每次随机）。客户端要多样性必须**自备随机 seed**。证据与验收含义（含 pr64k 必验 `cached_tokens==0` 的冷口径）见 [docs/60](60-gates.md) §采样契约。

## 50.8 启动后快速验收

按顺序四项，全过才算"组就绪"（对应源集群短验/重启窗流程）：

```bash
# ① health 200 + 60s SETTLE（50.2.1 第 3/4 步；不 SETTLE 就发请求会毒化传输层）
bash tools/boot/wait_health.sh "$TP4F_API_URL" && sleep 60

# ② 四秩核验（orbit status：四秩 running、无 exited）
"$NODE_WORKROOT/dist-current/flare" orbit status --cluster "$TP4F_ORBIT_CLUSTER"

# ③ KV 量级（/metrics 的 flare_total_kv_tokens；有等待门时 rank0 ~21–22 M tok 量级，
#    peers ~21 M；无等待门/内存未回落时会更低——先查 MemAvailable 再下结论）
curl -s "$TP4F_API_URL/metrics" | awk '/^flare_total_kv_tokens /{print $2}'

# ④ smoke：单请求 HTTP 200 + content 正常 + finish_reason=stop
curl -s -X POST "$TP4F_API_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":16,"temperature":0,"stream":false,"chat_template_kwargs":{"enable_thinking":false}}'
```

再往后（可选）：

- **浸泡**：`tools/observe/soak_logger.sh <label>` 后台跑（60 s 采样 health/KV/uptime，5 分钟探针 + rank-state 检查；停止 = 在产物目录创建 `STOP` 文件）。24–72 h 浸泡是稳定性观察，不作 promotion 声明。
- **短验/质量门**：`tools/export/validate-runtime.sh`（runtime 换新后的五步短验）；完整质量门与性能门见 [docs/60](60-gates.md)。

---

下一章：[docs/60 — 验收门](60-gates.md)。
