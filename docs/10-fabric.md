# 10 — 环网（QSFP fabric）

> **可信级别（按小节）**
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 10.1 拓扑与寻址 | ✅ 已在源集群验证 | 2026-10-06 重建实测（逐口地址/jumbo 全通/带宽/双 PCIe 视图逐项留证）；布线原则为集群纪律 |
> | 10.2 netplan 渲染 | ⚠️ 从工单转写 | 渲染方法与地址表 ✅ 源集群实测；`site/render-netplan.sh` 为本仓规划件，未在裸机复刻路径复验（用法见正文注记） |
> | 10.3 MTU/jumbo 门 | ✅/⚠️ 混合 | ✅ jumbo 8972 全通为源集群复测门；⚠️ 本节命令形态转写，未在第二集群复跑 |
> | 10.4 GID 核验与修复 | ✅ 已在源集群验证 | 三步判别 30 秒只读；两种修复法均为源集群实测（地址注入演练 + 换核事故） |
> | 10.5 mesh 验证概述 | ✅/⚠️ 混合 | ✅ G1 五轮签判 PASS（源集群真实四秩 RDMA 数据面）；⚠️ mesh 量具未随本仓收录，本节为门表概念性介绍 |

环网是四机 TP4 的通信底座：flare 起服的 RoCE ring（`--roce-ring`）、导出期 checkpoint ring 与包分发全走这张网。本章覆盖布线、寻址、netplan、MTU 与 GID；运行期 GID 病态的三症候判别与地雷清单在 [docs/70](70-troubleshooting.md) §70.2.1。

## 10.1 拓扑与寻址规划

### 10.1.1 布线原则

- 四台 GB10 各两个 QSFP 口，构成**无交换机四边形环**：4 条 DAC 链路、8 个端口。

```
node1 ──链路1── node2
  │               │
链路4           链路2
  │               │
node4 ──链路3── node3
```

- **没有对角线**：node1↔node3、node2↔node4 无直连边。ring 语义（NCCL 环、`--roce-ring`）依赖这个邻接顺序，不要自行加对角线或改接成交换式。
- **管理网与环网分离**：联网点只在 node1（有线管理网）；node2–4 不要求外网。SSH 路径：node1 直连；node2/4 经 node1 一跳（`ssh -J node1`）；node3 经 node1→node2 两跳。一切依赖（deb/cab、venv、权重）由 node1 准备后**沿环网传输**。**禁 Wi-Fi fallback。**
- 环网寻址按 site.env 派生：`FABRIC_NET_BASE=10.100`（`$TP4F_FABRIC_NET_BASE`）→ 链路 i = `10.100.i.0/24`，node4↔node1 计为链路 4。管理网地址在 site.env 用 RFC 5737 文档段（192.0.2.x）占位，加载器 `tools/lib/site.sh` 检测到占位未替换会 fail-closed。
- 每口两件事钉死：**MTU 9000**（`$TP4F_FABRIC_MTU`）、**RoCEv2 GID index 3**（`$TP4F_ROCE_GID_INDEX`，缺省 3 = 上游硬默认）。

### 10.1.2 地址分配表

每机两个 fabric 口（下称 f0/f1 = 第 1/2 个 QSFP 口）各占一条链路地址：

| 节点 | rank | f0 | f1 |
|---|---|---|---|
| node1 | 0 | 10.100.4.1（链路4） | 10.100.1.1（链路1） |
| node2 | 1 | 10.100.1.2（链路1） | 10.100.2.2（链路2） |
| node3 | 2 | 10.100.2.3（链路2） | 10.100.3.3（链路3） |
| node4 | 3 | 10.100.3.4（链路3） | 10.100.4.4（链路4） |

要点：

- **f0/f1 ↔ 物理口的对应在你的机箱上可能不同**。源集群 rank0/2 的接口顺序就相对上游作者反转（硬件适配的结果）。复刻纪律：物理布线决定「哪个口接哪条链路」，`ip -br link` 与 HCA↔netdev 映射（`/sys/class/infiniband/<hca>/device/net/`）逐口实核后填表；地址本身按上表。物理 cage、PCIe、netdev、HCA、GID 分别实核，不凭文档推断。
- node1 在链路 4 上的地址（示例 10.100.4.1）同时是**导出 rendezvous**（site.env `RENDEZVOUS_ADDR` / `RENDEZVOUS_PORT` 缺省 29850）：导出 rank0 与三个 peer join 都走这个环网地址，不走管理网（见 docs/40 §40.1 坑 6/7）。
- netdev 命名在源集群为 `enp1s0f0np0/enp1s0f1np1`（RoCE 设备 `rocep1s0f0/rocep1s0f1`）；复刻集群以实核名为准，不要照抄。

### 10.1.3 双 PCIe 视图（知情项，不启用）

GB10 的同一物理口会在第二 PCIe Gen5 x4 树上呈现第二组 netdev/HCA（源集群形态 `enP2p1s0f0np0/…` ↔ `roceP2p*`）：链路 UP、MTU 9000，但**无 fabric IP、不参与 NCCL/flare**。本配方只用第一视图（P1）；双域联合是未验证配置，出现"P2 口也 UP"属正常，不要往上面配地址。

## 10.2 netplan 渲染

本仓规划在 `site/` 提供 netplan 渲染脚本（`site/render-netplan.sh`，从 site.env 派生四链路地址与 MTU，逐节点渲染 `/etc/netplan/`）。用法：

```bash
source tools/lib/site.sh             # 加载 TP4F_*；占位符未替换会拒绝执行
bash site/render-netplan.sh node1    # 逐节点渲染（node1..node4 各跑一次）
netplan generate                     # 语法自检
netplan apply                        # 每节点生效；随后 ip -br addr 逐口核对
```

> **注记**：早期检出版本可能只含 `site/site.env.example`、尚无该脚本——此时按 10.1.2 地址表手写等价 netplan，语义不变。模板骨架（node2 示例，其余节点替换地址与口名）：

```yaml
# /etc/netplan/90-fabric.yaml（node2 示例）
network:
  version: 2
  ethernets:
    <fabric口1>:                    # 实核 netdev 名，勿照抄源集群名
      mtu: 9000
      addresses: [10.100.1.2/24]
    <fabric口2>:
      mtu: 9000
      addresses: [10.100.2.2/24]
```

纪律：

- 管理网配置与 fabric 配置**分文件**（fabric 用高序号文件如 `90-fabric.yaml`，只写 fabric 口），避免 netplan 按文件序合并时覆盖管理网口。
- 手写完成后逐口核：`ip link show <口>` MTU=9000；地址与 10.1.2 表逐位一致。
- 70 章 §70.2.2 的 MTU 病态处置（重刷该口配置）指向本节。

## 10.3 MTU / jumbo 验证（8 邻边全通门）

布线与 netplan 生效后，先过 jumbo 门再谈 RDMA。`FABRIC_MTU=9000` → 探测负载 8972 B（9000 减 IP/ICMP 头 28 B）。四条链路 × 双向 = **8 个有向邻边全通才算过门**：

```bash
# 每台机上对两个环网对端各测（示例 node2 视角；地址换成该机实际对端）
ping -M do -s 8972 -c 3 10.100.1.1     # 链路1 → node1
ping -M do -s 8972 -c 3 10.100.2.3     # 链路2 → node3
```

门清单：

1. `ip link show <fabric口>`：每机 2 口 × 4 机 = 8 口全为 MTU 9000。
2. 8 个有向邻边 jumbo ping 全通（0% packet loss，无 "message too long"）。
3. 任一边不过 → 查该口 netplan 是否生效、对端口 MTU、DAC 物理插合。**MTU 与 GID 洞相互独立**（断电不伤 MTU、GID 洞不伤 MTU），别把两个病混诊——见 docs/70 §70.2.1/§70.2.2。

参考量级（源集群实测，仅供复刻对照，不作验收门）：单 P1 视图逐边单向 RDMA 8 MiB × 5 s ≈ 97.5 Gbit/s；链路标称 200G，单视图受 PCIe Gen5 x4 ceiling（约 100.8G）限制；双口并行聚合是另一形态，本配方未采用。

## 10.4 GID 核验（RoCEv2 GID index 3）

RoCEv2 通信钉死在 GID index 3：site.env `ROCE_GID_INDEX` 缺省 3，与上游硬默认一致；上游 #143 曾把 index 3 硬编码进导出路径（`B12X_ROCE_GID_INDEX` 环境变量可覆盖），本仓导出脚本已改为注入 site.env 值（`tools/export/export-rank0.sh` / `export-join.sh` 的 `B12X_ROCE_GID_INDEX="$TP4F_ROCE_GID_INDEX"`）。

断电、硬重启、**换内核**后 GID 表可能出洞（index 3 空缺、RoCE v2 落到别的槽位）——系统层全绿（IP/link/ethtool 正常）是本病的签名。**每次 reboot/断电/换核后必查**（docs/20 §20.6 与 docs/50 开窗检查都含此项）。

### 10.4.1 三步核验（只读，每机 30 秒）

```bash
show_gids | grep -v fe80                                    # ① 看表
cat /sys/class/infiniband/<hca>/ports/1/gid_attrs/types/3   # ② 逐口断言类型 = RoCE v2
# ③ 判读：正常紧凑形态 idx2 = RoCE v1 IPv4、idx3 = RoCE v2 IPv4；
#    缺 idx3（或 v2 落到 idx4）即洞
```

- 每机两个 fabric HCA 口都应 **idx3 = RoCE v2**，四机 8 口全绿才起栈/起导出。
- **开机瞬态**：重启后第一次采样可能少一个口（GID 尚未填充完），约 1 分钟后复采样再判；持续缺项才按洞处理——瞬态既不当已修复、也不当已复发。
- 期望映射应配置化生成（从一次健康 baseline 的 fabric check 生成逐口期望表），不要手抄硬编码；源集群 watchdog 的 GID 守卫层即此思路（docs/50 §50.6）。

### 10.4.2 洞修复（停机窗内做，按序试）

```bash
# 法一：IP 环回重铺——逼 rdma_cm 重建紧凑 GID 表。
# 地址消失窗口毫秒级，必须停机窗做；netdev 归属动态查 gid_attrs/ndevs/
ip addr del <现地址> dev <netdev> && ip addr add <同地址> dev <netdev>

# 法二：驱动重载——换内核场景实测有效
rmmod mlx5_fwctl mlx5_core && modprobe mlx5_core
```

修完立即重跑 10.4.1 三步断言复审该口。集群 GID index 必须一致：若四机整体修不回 index 3，可四机**整体**切 `ROCE_GID_INDEX=2`，绝不单机改。完整症状/根因/三症候判别见 docs/70 §70.2.1。

## 10.5 mesh 验证概述（G1 门表）

jumbo + GID 只证明"链路活着"；起服前更强的证据是"四秩 RDMA 数据面真的对"。源集群用一套**无 CUDA 的真实 RDMA 四秩 mesh 量具**（G1）验证数据面，五轮 retry 后签判 PASS。其门表共 11 项，验收语义如下（概念性介绍；量具本身是源集群站点件，未随本仓收录）：

| 门 | 验证什么 |
|---|---|
| wiring | 物理邻接与预期布线一致 |
| flow-labels | 流标签按规划分布 |
| real-qp-attributes | QP 属性来自真实 RDMA 建链（非模拟值） |
| orchestration | 四秩编排/时序正确 |
| coverage | 缓冲区遍历覆盖完整（one-shot/two-shot/变长/尾部/空贡献/skew/缓冲复用/多轮） |
| byte-verification | 字节级全等比较 |
| hairpin-counters | 发夹（回环）推进计数正确 |
| zero-cpu-relay | 零 CPU 中转（数据全程走 HCA） |
| no-rdma-errors | 无 RDMA 错误计数 |
| write-count | 写计数 expected == reported，逐秩域恰等 |
| passive-port-check | 被动端口状态检查 |

复刻含义：

- **最低门**：10.3 jumbo 全通 + 10.4 GID 8 口全绿，即可进入 docs/30/40 的构建与导出链；首次起服（docs/50）本身就是数据面的端到端检验。
- **强烈建议**（全新布线时）：在 489 GB 级导出/起服前，至少做一次四秩 RDMA 写读回冒烟（字节比对）。源集群 G1 首签前曾五轮 retry，其中一轮假阳性的根因是**量具校验模型缺陷**而非硬件——自建量具时先怀疑量具，再怀疑网。
- G1 的判定边界照搬：它证明无 CUDA 的 RDMA 数据面，**不**证明 GPU/服务路径与性能（那是起服与 docs/60 的事）。

---

下一章：[docs/20 — 主机底座](20-host-platform.md)。

来源：源集群环网重建实测（intel/facts/cluster-topology.md 快照口径）、源工单 20261015-order9-gid-guard/REPORT.md（GID 守卫与修复法）、20261023-flare-hardware-mesh/G1-SIGNED.md（G1 门表与签判边界）、ops/MAINTENANCE-HYGIENE.md §9a 开窗 checklist（GID 断言）。
