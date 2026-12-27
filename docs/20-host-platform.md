# 20 — 主机底座（内核 64k / 固件 / GPU 频率）

> **可信级别（按小节）**
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 20.1 内核 64k | ✅/⚠️ 混合 | ✅ 四台真实默认重启验证、+2.1 GiB 内存与 KV 收益实测（2026-11-03 交付）；⚠️ 安装/持久化步骤转写自源集群工单，未在裸机复刻路径复验 |
> | 20.2 固件基线 | ✅/⚠️ 混合 | ✅ 四机固件升级一次通过、版本表实测（2026-10-22 十月更新窗）；⚠️ 无头升级流程为概念转写 |
> | 20.3 GPU 频率策略 | ✅ 已在源集群验证 | 2026-11-04 四机统一 2500 实测（负载下 SM clock 收敛 ±0.8%） |
> | 20.4 平台核验清单 | ✅ 已在源集群验证 | 全部命令为源集群开窗/收窗 checklist 原生项 |

本章把四台裸机底座抬到与源集群冻结基座一致的平台锚（版本锚值全部取自 `config/recipe.env`）：内核 **`7.0.0-1019-nvidia-64k`**、驱动 **`580.178.04`**、CX7 固件 **`28.50.1002`**、BIOS **`0ACUM028`**、GPU 频率 **`300,2500`**。平台与源集群不齐时，导出/起服/验收的任何偏差都失去对照意义——**先对平台，再谈模型**。

> [!CAUTION]
> **🚨 严禁 `apt upgrade` 升级内核至 `7.0.0-1024` 或 `7.0.0-1025`（高危红线）**
> - **`7.0.0-1024`**：DGX Spark 社区已出现大面积无征兆硬重启与 `NVRM: Xid 13` 故障报告；
> - **`7.0.0-1025`**：存在严重内存损坏缺陷（memory corruption）；
> - **唯一推荐生产锁死组合**：**内核 `7.0.0-1019-nvidia-64k` + 驱动 `580.178.04` + CX7 固件 `28.50.1002`**。请在四台节点安装完 `1019` 后立即使用 `apt-mark hold` 锁定内核与驱动元包，并关闭无人值守内核自动更新（详情与恢复排查见 [docs/70 §70.11.1](70-troubleshooting.md)）。

```bash
# 四节点锁定已验证内核与驱动包，禁止 apt upgrade 误升 7.0.0-1024 / 7.0.0-1025：
sudo apt-mark hold linux-image-7.0.0-1019-nvidia-64k linux-headers-7.0.0-1019-nvidia-64k \
  linux-modules-7.0.0-1019-nvidia-64k linux-nvidia-64k linux-image-nvidia-64k linux-headers-nvidia-64k
apt-mark showhold | grep -E 'linux-|nvidia'
```

系统级动作纪律（继承源集群）：内核安装、重启、固件刷写属持久系统变更，**须有当轮明确授权与窗口**；每步留 SHA/收据；重启前核 GID（10.4），重启后必查（20.6）。

## 20.1 内核 64KiB

### 20.1.1 为什么 64k

GB10 是 128 GB LPDDR5X 统一内存（UMA），页大小直接影响内核页表开销与可用内存：

- **实测收益：每机 MemTotal 123.18 → 125.29 GiB（+2.1 GiB）**；换算到 KV 池（公式见 docs/50 §50.3，890 B/token），首靴 KV 从 4KiB 典型约 11.7M 增至 **12,582,912 tokens（+约 0.88M）**。
- 2026-11-06 冻结基座的 KV 参考值（rank0 21,816,192 / peers ~21,029,760 tokens）均在 64k 平台实测——4KiB 平台跑不出这个量级。
- 代价与配套：64KiB 大页 THP 与内核默认水位会吞服务预算，需配套策略（THP=never、min_free_kbytes/watermark 对齐实测基线）；swap 需重建 64KiB 页头的专用文件。这些**必须配套落地**，否则「64k 平台」名义成立、内存账不成立。

### 20.1.2 安装与持久化（`install_persistent_platform` 概念）

内核锚 `KERNEL_VERSION=7.0.0-1019-nvidia-64k`（driver 580.178.04 配套，Secure Boot 保持开启、签名 UVM 原位加载）。源集群走的是「先试靴、后持久化」两段式，复刻可按同一概念执行：

1. **安装内核包**：装 `7.0.0-1019-nvidia-64k` 内核与模块（含匹配 driver 的构建件）；4KiB 旧内核**保留**，作为回滚锚。
2. **试靴（一次性 grub-reboot）**：`grub-reboot` 选 64k 项重启一次，逐机核验 `uname -r` = 64k 名、`getconf PAGESIZE` = 65536、driver 版本、Secure Boot enabled、KHO off；不过门不进入持久化。
3. **配套平台件**：每机新建 16 GiB swap 文件（**仅此文件** `mkswap` 65536 页头；原 `/swap.img` 不改头、不删除，fstab 原件备份、新旧条目按内核条件启用）；内存策略（THP/水位）按 20.1.1 对齐。
4. **持久化（`install_persistent_platform` 形态）**：写 root 所有的持久资产目录（内核内存策略、签名 UVM 模块、安装收据、**原 GRUB 备份**），落三个系统件——
   - root 开机前置 unit（在用户服务/flare agent 之前校验平台并加载已验 UVM，失败不强制卸模块）；
   - 用户服务 drop-in（依赖上述前置）；
   - **GRUB 默认项 drop-in**（`/etc/default/grub.d/` 下精确 menuID 指向 64k），随后 `update-grub` 并回读实际 default 断言。
5. **真实默认重启验证**：非一次性 grub-reboot，默认启动项重启后逐机复核第 2 步全部门 + swap/THP/水位自动生效 + 前置 unit active。**默认重启不通过不算持久化完成。**

> 64KiB 专用签名 UVM 是平台件的一部分（packed 模式，原位 MOK 签名、私钥不出本机）；它与内核/driver 版本严格绑定（vermagic 核验），**不能跨节点替换、不能在 4KiB 回滚平台上加载**。

### 20.1.3 回滚链（grub-reboot 与持久回退）

回滚分级，按需取用（源集群实测路径，全部依赖 20.1.2 留下的备份）：

```bash
# 级别0：单次临时回 4KiB（不持久）——排除法诊断用
grub-reboot <4KiB menuID> && reboot

# 级别1：平台快速回退（默认项回 4KiB）
#   整组 STOP、GPU/QP 退出、停 flare agent 后：
#   恢复 GRUB 默认到已保存的 4KiB menuID → 逐机重启 → 核 4KiB 门
#   开机前置 unit 对 4KiB 自动只恢复原 swap、不加载 64k 签名模块
# 级别2：完整回原 4KiB 平台
#   同时恢复 GRUB/fstab 备份、原内核与驱动包事务（rollback 脚本逐包执行）
#   禁止卸载共享存储服务、禁止误删原内核；不在默认仍指 64k 时先卸 64k 模块再盲重启
```

三条铁律：① **回退后同样走完整核验**（四机身份/GID/共享存储/health+60s 稳定期），不以命令退出 0 代替服务恢复；② 每次回退先核当前活跃 unit/模块/文件 identity；③ 已进入持久化且前置 unit active 的状态，只允许走平台回退路径，不要绕过它做半截撤回。

版本管理注意（源集群教训）：4KiB 发行版内核包在部分站点被 hold（防自动升级破坏 GRUB 钉选）；换核附带过一次 **GID index 洞**事故——所以 20.6 的 show_gids 断言是重启后的必做步。

## 20.2 固件基线

### 20.2.1 版本表（CX7/BIOS 为 recipe.env 锚；SoC/EC/PD 为源集群十月更新实测值）

| 项 | 锚值 | 说明 |
|---|---|---|
| CX7 固件（每机 2 口） | `CX7_FIRMWARE=28.50.1002` | ConnectX-7；QP 建立/RoCE 生命周期修复波次 |
| SoC FW | `0x2009e0f` | 与 BIOS 同波次（LVFS 官方 capsule） |
| EC FW | `0x3000d07` | 同上 |
| USB-C PD FW | `0x519` | 同上 |
| UEFI BIOS | `BIOS_VERSION=0ACUM028` | 5.36_0ACUM028（2026-09-04） |

升级前先记对照锚：`ethtool -i <fabric口> | grep firmware`（CX7）、`fwupdmgr get-devices`（SoC/EC/PD）、`dmidecode -s bios-version`（BIOS）。

### 20.2.2 无头升级流程（概念）

DGX Spark 无 BMC；升级全部走 OS 层，四机一次通过无回滚（源集群 2026-10-22 停服窗实测）。流程：

1. **node1 联网取件**：接入官方 Spark 源（repo 配置包验 GPG 后接入），取固件管理器 deb 与 LVFS 签名 capsule（SoC/EC/PD 三件）；每件记 SHA256。
2. **沿环网分发**：node1 → node2/3/4 逐件 SHA256 核验（管理网不可达的 peer 走 QSFP 传输）。
3. **逐机刷写**：装 deb → 固件管理器服务立即刷 CX7 → fwupd 临时 unmask 装三件 capsule → **重启**（UEFI 应用 capsule + CX7 激活）→ 核验（四口 fw_ver、fwupd LastAttemptStatus、EC/SoC/PD 版本、链路/GID、SSH 可达）→ 恢复 fwupd mask。
4. **重启顺序：node4 → node3 → node2 → node1，node1 最后**——node1 是跳板链汇聚点，先刷远端保住可达性；每机重启后等 QSFP/SSH 自愈再动下一台（源集群实测最长恢复窗 node1 约 9 分钟，含 capsule 应用）。

注意：CX7 固件**官方无降级路径**（升级前确认过）；BIOS 的 Display Reserved Memory 无头设置项在 0ACUM028 上 fwupd 通道不可写，仅剩**现场 UEFI 菜单**操作（接真显示器，Advanced → Display Reserved Memory → Auto 或 0.5GB，逐机 node4→…→node1 顺序）——该设置可再省约 2–3 GB/机，可选不阻塞。

### 20.2.3 分发纪律

- 一切 deb/cab 逐件 SHA256 核验后才刷写；索引签名（gpgv）核验通过才接入源。
- 内核 hold/GRUB 钉选/自动更新面在固件窗**零改动**：升级前后各核一遍 hold 清单与 GRUB default，禁止 dist-upgrade、禁止解 hold。
- 固件管理器服务按官方设计 verify 后自 disabled；复刻时确认它没有留成常驻。

## 20.3 GPU 频率策略（300,2500 统一）

### 20.3.1 背景：锁频只在"一半机器"生效的教训

源集群曾四台同 unit 锁 `300,2400`，负载实测却发现两台 2470/2515 MHz——2400 上限在半数机器上**从未真正落下**（历史遗留、原因未定），四台处于"一半限速一半放开"。排查时逐一排除了第二处 -lgc、persistence mode 等假设后才定位。教训：**频率策略必须以负载下实测 SM clock 收口，不以 unit active 为准。**

### 20.3.2 现行策略（`GPU_CLOCK_RANGE=300,2500`）

四台统一 systemd unit `gb10-clock-cap.service`（boot 时设 persistence + 锁频）：

```ini
# /etc/systemd/system/gb10-clock-cap.service（形态）
[Service]
Type=oneshot
ExecStart=/bin/bash -c 'nvidia-smi -pm 1; for i in 1 2 3 4 5 6; do nvidia-smi -lgc 300,2500 && exit 0; sleep 5; done; exit 1'
```

- 重试 6 次 + 失败 exit 1：防启动早期设备未就绪静默失败。
- 2500 高于源集群此前任何获准上限（历史 2200 为 hard-poweroff mitigation、2400 为用户签字值）；**功率/瞬态余量未做过专门实测**，复刻若保守可先用 2400 并记录偏差。
- 安装后验证 = 负载下 +5 秒采样四台 SM clock（源集群实测收敛 2470–2489，±0.8%）+ `nvidia-smi -q` 无降频原因（throttle reasons active = 0x0）。

### 20.3.3 回滚件

unit 原版（2400）备份在各机固定路径（源集群形态 `clock-rollback/gb10-clock-cap.service.orig`）：

```bash
sudo cp clock-rollback/gb10-clock-cap.service.orig /etc/systemd/system/gb10-clock-cap.service
sudo systemctl daemon-reload && sudo systemctl restart gb10-clock-cap.service
# 回滚后立即核验四台 SM clock 与 clocks_throttle_reasons.active
```

回滚件与 unit 同步保留；换频率上限 = 新配方，走 docs/80 记录。

## 20.4 平台核验清单

每轮开窗前 / 每次重启后 / 平台变更后，四机各跑一遍（全部只读，1 分钟）：

```bash
uname -r                                   # = 7.0.0-1019-nvidia-64k（KERNEL_VERSION）
getconf PAGESIZE                           # = 65536
nvidia-smi -q | grep -A2 'Clocks Event'    # 降频原因 active=0x0（含义见注）
mstflint -d <fabric pci> query | grep FW   # CX7 fw_ver = 28.50.1002（或 ethtool -i）
show_gids | grep -v fe80                   # 四口 RoCE v2 GID 齐 index 3（10.4 三步法）
dmidecode -s bios-version                  # = 0ACUM028
grep MemTotal /proc/meminfo                # ≈ 125.29 GiB（64k 收益到位的旁证）
```

> 注：`Clocks Event` 段下关心 `active` 计数与 `reasons`——持续非零说明频率被压（热/功耗/功耗墙），先于性能问题排查。

清单逐项全绿才进入 docs/30/40 的构建导出链；`show_gids` 是其中的**重启后必做项**（换核附带过 GID 洞事故，见 20.1.3）。开窗 checklist 的完整版（租约/内存账/autoheal 摘除）见 docs/50 §50.2.2 与 docs/70 §70.0。

---

下一章：[docs/30 — 上游源码与补丁线](30-upstream-patches.md)。

来源：源工单 20261102-kernel64k-window（HOST64-DELIVERY-RESULT / HOST64-PERSISTENCE-ROLLBACK / KERNEL-BOOT-CONTRACT / UVM-CONTRACT）、20261022-october-update-firmware-headless（REPORT + PLAN）、20261102-kernel64k-window/CLOCK-POLICY-2500.md；版本锚 config/recipe.env。
