# 70 — 不达标排障

> **可信级别（按小节）**
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 调试纪律 | ✅ 方法论 | 源集群多窗复盘沉淀的通用纪律 |
> | 70.1 启动类 | ✅ | SETTLE/preseed/orbit 均为源集群实测事故与固化修复 |
> | 70.2 网络/RDMA | ✅ | GID 洞两代实测修复法；Xid 13 为上游 open issue（#137），预案已演练 |
> | 70.3 质量类 | ✅ | GSM8K 失准有同版本重复跑实证；eqgate 有 6 双靴证据 |
> | 70.4 性能类 | ✅ | 同格极差 52% 等 4 项均为源集群实测 |
> | 70.5 稳定性类 | ⚠️ NaN / ✅ KV·OOM | **NaN 根因开放**（源集群亦未解），本节为当前最佳认知（2026-11-04/07）；KV/OOM 有源码级定位与用户红线令 |
> | 70.6 构建/导出类 | ✅ 坑清单 | 十坑为源集群从零重建实录；复刻时应逐坑对照（docs/90 §C2 标注未在第二集群复验） |

---

## 70.0 调试纪律（先读这节再排障）

1. **最简假设优先**：先查量具/配置/协议这些便宜的解释，再查权重/图/内核这些贵的解释。历史教训：qeval 全 FAIL 先怀疑"质量灾难"，真因是鉴权 401；"官方 prefill 高 6–21%"先怀疑部署缺陷，真因是两条腿预热协议不同。
2. **单因子变更**：一次只动一个变量；补丁分件留 diff/SHA 与撤回方法。源集群 NaN 狩猎 6 轮失败的真实根因是**候选基底血统错误**（58 文件差异）——先确认构建基底血统再写补丁。
3. **外部参照先行**：能用外部锚定的先锚定再动手——质量对官方云基线（`tools/gate/baseline/`）、性能对社区冻结量具（合同逐项核对后再比）、部署对 HF 官方包/README 区间。外部参照使"是我坏了还是它本来就这样"变成可测量问题。
4. **原始失败不改写**：排障产出的原始失败、日志、SHA 保留原样；判读错了就追加更正记录，不覆盖原文。
5. **实验窗先停浸泡 logger、摘 autoheal**（见 70.4 条 4 与 60.8）。

---

## 70.1 启动类

### 70.1.1 health 200 但一请求就整组崩（RoCE 握手毒化）

- **症状**：起服后 `GET /health` 已返回 200，首个推理请求触发 `tensor-parallel peer failed: RoCE collective on rank 2 timed out … the transport is poisoned`，四机 rank 全部退出。
- **最快判别**：看 rank 日志——四机都已完成 `Serving rank N of 4` 说明加载正常；崩在**第一个请求**而非加载期 ⇒ 握手毒化而非模型问题。
- **根因**：**rank0 的 HTTP server 先于四机 collective 握手可用**。health 200 只证明 HTTP 层活了，此刻发请求会毒化传输层并拖垮整组。
- **处置**：整组 STOP 后正规重启（见 70.1.3）；重启后等满稳定期再发请求。
- **预防**：任何依赖 health 的自动化（起服链、浸泡探针）必须在 health 200 后**再等稳定期（SETTLE，默认 60s）才发首个请求**。本仓 [`tools/boot/wait_health.sh`](../tools/boot/wait_health.sh) 已内建该语义：首个 200 后持窗 60s 并复验（`SETTLE` 环境变量可调；持窗期翻动则 exit 2）。**health 200 ≠ 全组就绪。**
- 来源：源工单 20261027-flare-v08-cap128/PEER-DIST-PROBE.md §7.4。

### 70.1.2 起服分发暴慢 / node1 磁盘暴涨（preseed 失效）

- **症状**：boot 日志出现大量 `sending` 行（源集群实测 185 行、全部发往 node1 自己），controller 分发阶段十几分钟、起服到 health 200 约 16 分钟（正常 <1 分钟分发 + 50 秒起服），node1 缓存目录从硬链变真拷贝（磁盘多占约 489 GB）。
- **最快判别**：`grep -c sending <boot日志>`——0 为正常；boot 脚本输出 `PRESEED-WARN rc=…` 即预置失败（失败不阻断起服，自动退回全量复制）。
- **根因**：preseed 脚本按 `<deployment id>-<model.safetensors 字节数>` 目标目录 `cp -alT` 硬链预置 orbit 期望的缓存目录。两个失效面：① 调用走 `bash "$(dirname "$0")/preseed-cache.sh"` 相对定位——boot wrapper 被复制/symlink 到别处、或脚本与 boot 不同目录时即失效；② 换包后 deployment id 变 → 目标目录名变，`ENTRY` 变量没跟着算。
- **处置**：停服窗内按新 deployment id 重算 ENTRY，从 boot 脚本同目录调用 preseed，再起服。
- **预防**：换包必换 ENTRY（不写死目录名）；preseed 调用固定走脚本同目录定位；起服后 `grep -c sending` 归零作为 boot 验收项。
- 来源：源工单 20261027-flare-v08-cap128/PEER-DIST-PROBE.md §7（sending 185→0、16min→50s）。

### 70.1.3 orbit 组残留双栈 / 旧代混入

- **症状**：起服后出现两个组或新旧两组并存；或新组起了、旧组进程仍在吃内存/QP；health 抖动。
- **最快判别**：`flare orbit status --cluster "$TP4F_ORBIT_CLUSTER"`（经 `tools/lib/site.sh` 加载）——数运行中的组与 rank 数；`pgrep -af flare` 看是否有上一代 PID 残留。
- **根因**：停服只停了 supervisor 没停 marker / 旧组未精确退出就起新组 / 凭历史 PID 手工操作。
- **处置**：`orbit stop <组名>` 精确停组 → 核 health 000、四机 rank 进程 0 → 再起新组。禁止强删锁、禁止另启第二控制器、禁止裸启旧代、已关闭窗不复用。
- **预防**：起服前先核四租约与控制器身份；整组停止与精确对象退出核验后再释放；唯一生命周期。
- 来源：源工单 20261106-reboot/CLOSEOUT.md（orbit stop rc=0 → health 000 → 四机 rank 进程 0 的标准序列）；集群纪律（AGENTS 铁律）。

---

## 70.2 网络/RDMA 类

### 70.2.1 GID 地雷（RoCEv2 GID index 洞）

- **症状**（三症候任一）：① 通信握手报 `ibv_modify_qp failed with 61 No data available … local GID index 3, local GID ::`；② 起服报 "1 of 2 RoCE rails" 拒绝起服（flare 硬默认 PREFERRED_GID_INDEX=3，洞口被过滤）；③ worker `Exited (247)` 反复重启。**系统层全绿**（IP/link/ethtool 正常）是本病的签名——纯槽位布局问题。
- **最快判别（三步，只读 30 秒）**：

```bash
show_gids | grep -v fe80                      # ① 看表：每口应有 idx3 = RoCE v2
cat /sys/class/infiniband/<hca>/ports/1/gid_attrs/types/3   # ② 逐口断言 = "RoCE v2"
# ③ 判读：正常紧凑形态 idx0 空位/v1、idx1 v2 link-local、idx2 v1-IPv4、idx3 v2-IPv4；
#    缺 idx3（或 v2 落到 idx4）即洞。
```

- **根因**：断电/硬重启后接口初始化乱序，rdma_cm 重建 GID 表出现索引洞；换内核后也曾出现（某口 GID 落 idx4、idx3 空）。
- **处置**（两代实测修复法，按序试）：
  1. **IP 环回**（逼 rdma_cm 重建紧凑表）：对洞口 `ip addr del <现地址> dev <netdev> && ip addr add <同地址> dev <netdev>`。IP 消失窗口毫秒级，**必须停机窗**做；HCA→netdev 名动态查 `gid_attrs/ndevs/`。
  2. **驱动重载**（换内核场景实测有效）：`rmmod mlx5_fwctl mlx5_core && modprobe mlx5_core`（停机窗内安全）。
  3. 修完立即重跑三步断言复审该口。
- **预防**：**每次 reboot/断电后必查 show_gids**，四口 v2 GID 齐 index 3 才起栈（site.env 的 `ROCE_GID_INDEX` 缺省 3，与上游硬默认一致）。注意区分**开机瞬态**：重启后第一次采样可能少一个口（GID 未填充完），约 1 分钟后复采样；持续缺项才按洞处理，瞬态不当作已修复也不当作已复发。
- **兜底**：若四机整体一致地修不回 index 3，可四机**整体**切 `ROCE_GID_INDEX=2`（集群 index 必须一致，绝不单机改）。
- 来源：源工单 GID 修复 runbook（断电事故定谳）、20261102-kernel64k-window（换核附带事故）、20261106-reboot §三（瞬态判例）。

### 70.2.2 MTU / jumbo 失败

- **症状**：QSFP 链路 ping 通但大消息/RDMA 吞吐异常；或起栈报传输错误。
- **最快判别**：`ip link show <fabric口>` 逐口查 MTU——四个 fabric 口（每机）应全为 9000。
- **根因**：netplan/网络配置未生效或被覆盖。**MTU 与 GID 洞相互独立**：断电不伤 MTU（GRUB/配置持久），GID 洞不伤 MTU——别把两个病混诊。
- **处置**：按 [docs/10](10-fabric.md) 的布线与 netplan 渲染重刷该口配置（`FABRIC_MTU=9000`，site.env 键）；复核四边互通。
- 来源：源工单 G0 报告（四口 MTU 9000 全 up 实测）、GID runbook 复核清单（"MTU 十六口全在 ✅"与 GID 洞并列独立项）。

### 70.2.3 Xid 13（导出期 GPU 错误）

- **症状**：导出（图捕获/内核调优）期间 GPU 报 Xid 13；典型伴随日志 `Warm compiled forwards` 阶段 `Illegal Instruction`。
- **最快判别**：`dmesg -T | grep -i xid` 采集原文；定位崩溃发生在哪个导出阶段。
- **根因**：上游 issue #137（GB10 TP4 导出 Xid 13）**未解**；与源码血统相关——某修复提交不在你的树里时，此路径必炸。
- **处置**：**"Warm compiled forwards" 出现 Illegal Instruction 即中止窗口**，勿反复重试（每次重试都是十几分钟 GPU 工作作废）；保留 dmesg 与导出日志；回滚到上一个可用基座；对照上游 #137 与你的源码血统（核对修复提交是否在树内）。
- **预防**：导出前做血统核查（本仓 `patches/` 与 `config/recipe.env` 锚定的源码 commit）；单机先行再推四机；导出期 OOM 苗头（MemAvailable 骤降）同样中止。
- 来源：源工单 20261105-upstream-inventory/INVENTORY-20261105.md（#137 open）、20261031-lux-gap-2/PREREG-V8-B1W4.md §二/§五（中止预案）。

---

## 70.3 质量类

### 70.3.1 GSM8K 判定"失准"（同一版本两次跑在 PASS/FAIL 之间跳）

- **症状**：同一权重同一服务，GSM8K marker 总数 474 vs 480（一次判 FAIL 一次 PASS）；隔一天 486 vs 476（ALIGNED / NOT-ALIGNED 各一次）。
- **最快判别**：看判据用的是不是「marker 总数差 |Δ|≤3」——是，则判读无效。
- **根因**：「|Δ|≤3」是 0.6σ 门限，**误杀率 >50%**——测的是抽样运气不是质量（`tools/gate/align.py` 头注释原文证据）。
- **处置**：走 v2 判据——逐题配对 McNemar（p≥0.05）+ 逐题一致率 ≥0.930 辅判 + **同版本重复臂零分布自检**（重复臂自身 p<0.05 ⇒ 当天 UNSTABLE，判读无效）。`run-gate-v2.sh` 已内置；旧判决按新门重判。
- **预防**：任何 GSM8K 数判必须带重复臂；"p≥0.05 ≠ 等价"（严格非劣需 TOST δ=2pp、n≈1570/臂，500 题功效不足——`quality_gates.gsm8k.method` 注明）。
- 来源：源工单 20261031-lux-gap-2/P0B-GSM8K-PAIRED-GATE.md（证据）、TODOLIST-V6 P0-1（修门决策）。

### 70.3.2 eqgate v1 逐字门翻面

- **症状**：同一冻结基座，eqgate v1 一次 18/18、另一次 16/18；失败题在 `st_pow2`/`st_colors`/`json_sq10`/`st_hex32`/`code_rev_sig` 之间漂移；差异全是大小写/空格/补零/分号/围栏。
- **最快判别**：看 DIFF 行——差异落在表现层（字符风格）还是语义层（值/顺序/结构）。表现层翻面 = v1 门已知物理现象，**不是质量退化信号**。
- **根因**：提示词未约束表现层，模型在这些 token 上概率近均匀；靴间浮点路径差异（图形状/缓存路径/adaptive 宽度）足以翻面；官方 API 同题也翻（`st_pow2` 5 次 2 变体、`st_colors` 3 变体）。**逐字相等不是该模型跨靴的物理量。**
- **处置**：判定走 eqgate v2 语义门（capture 20/20 + verify 3×3 全过）；v1 的逐字判定保留为历史记录不覆盖。
- **预防**：不要因 v1 翻面回滚/重测翻盘；capture 黄金集只在同靴内有效，换基座/改 prompt 必须重新 capture（见 70.3.4）。
- 来源：源工单 20261106-flare-ds-quality-perf-plan/reports/EQGATE-REPRO-REVIEW.md（6 双靴证据）、PREREG-EQGATE-V2.json。

### 70.3.3 needle prompt_tokens 与基线不相等

- **症状**：本地 needle PASS（答中魔码）但 `prompt_tokens` ≠ 394,714（`quality_gates.needle_600k.expected_prompt_tokens`）。
- **最快判别**：`tools/gate/align.py` 会逐位比较 magic 与 prompt_tokens；magic 一致而 token 数不等 ⇒ tokenizer/模板身份不一致。
- **根因**：prompt_tokens 是 **tokenizer 一致性指纹**。同 prompt 两边 token 数不等 = tokenizer/词表/模板与基线不同代——指向**权重或导出包身份问题**（错包、错 revision、模板被改），不是长上下文能力问题。
- **处置**：先核包身份（`PACKAGE_PRIMARY_SHA256` 对 `config/recipe.env` 锚、`flare inspect`）；再核模板文件逐字节；两者都对再查 needle 脚本参数（seed/form 必须与基线一致，align 会校验）。
- **预防**：needle 钉死 `--seed needle-20261030 --form r1`；换包后先跑 needle 当 tokenizer 冒烟。
- 来源：`tools/gate/align.py` check_needle（严格相等断言）；20261030-official-api 工单（双方 394,714 逐 token 相等的基线事实）。

### 70.3.4 黄金集失效 / 想补造黄金集

- **症状**：旧 golden 校验报 `ct=null` / 缺 `finish` / 跨靴来源不明；或想"拿新靴数据补齐旧黄金集"。
- **最快判别**：`run-gate-v2.sh` 前置的 `eqgate validate` 会先离线核黄金集——无效时脚本不发任何推理请求直接退出 2。
- **根因**：黄金集是**捕获时刻**的测量，跨靴/跨基座不可补造（补造 = 用被测物自我证明）。
- **处置**：另开窗重新 capture（eqgate v2：`capture <新label>`，20/20 语义稳定才有效）；capture 出语义不稳定项先修提示词，**不允许把语义不稳定项登记为 golden**。
- **预防**：黄金集文件命名带 label 与日期；组合验收政策原文纪律："无效旧 golden 不得补造"。
- 来源：`tools/gate/run-gate-v2.sh` 行内纪律注释、20261102-performance-window/COMBINATION-POLICY.md。

---

## 70.4 性能类

### 70.4.1 C1 读数低于预期（先拆格再下结论）

- **症状**："decode 只有 XX tok/s"——一个不分格的单值。
- **最快判别**：先问四格拆解（prose/code × 思考/非思考）。此负载最快/最慢差约 **2.08 倍**，不存在"Flare 的 decode 速度"这个单值；最低格（思考 prose ~60）与最高格（非思考 code ~125）是两个不同的量。
- **根因**：C1 波动的合法来源：同格 3 次极差 **5–8%**；Engram readiness 等待占 replay GPU 时间 0.27–2.09%（随格不同）；接受长度随任务类型大幅变化（非思考 code ~0.90 vs 思考 prose ~0.46）。
- **处置**：同靴 ≥3 次取中位 + 记极差；与基线比必须同格、同时段配对；**不可报单值**。若某格显著低于基线带（`perf_gates.decode_c1_tok_s` / `perf_gates.c1_geo`），先查接受率（`accepted/offered`）有没有漂移——接受长度掉了归因在 draft/验证层，不是"引擎变慢"。
- 来源：源工单 20261102-performance-window/C1-DIAGNOSIS.md（四格实测表）。

### 70.4.2 组合调优后"回退"判定

- **症状**：多个小收益项组合后，有人把各单项历史百分比相加宣称总增幅；或组合实测低于相加值判"回退"。
- **最快判别**：问总增幅怎么算的——**直测 S(final)/S(固定基线) − 1** 才是成绩；单项相加/相乘不是。
- **根因**：组合存在收益重叠、资源争用与正负交互，单项百分比不可加。
- **处置**：直接测最终组合对固定基线的总增幅（同场景同口径）；硬失败（错误输出、语义偏离、内存超限、稳定退化、机制在本底座不存在、现役已包含）一票否决，不得以"可叠加"放行；组合出问题时去掉一件或二分拆解定位交互。
- **预防**：每件保留独立 diff/SHA 与撤回方法；单项不设最小百分比硬线（小稳定收益可积累），但质量门不降。
- 来源：源工单 20261102-performance-window/COMBINATION-POLICY.md。

### 70.4.3 热漂移误判（把漂移当回退，或把回退当漂移）

- **症状**：上午/下午同二进制读数差 ~5%；同格连跑三次 65.7 / 79.7 / 99.7（极差 52%）；跨窗对比出现 ±10% "差异"。
- **最快判别**：三次读数是同格连跑吗？间隔多长？有无同时段配对臂？——没有配对臂的判读一律不作数。
- **根因**：GB10 统一内存 + 被动散热，时钟/温度/宿主活动对 DE 的影响靴间 ±5%、单格 ±9%；极端同格连跑极差实测 52%。GSM8K 端到端 ct/s 同服务隔 30 分钟可差 17%。
- **处置**：回退/收益判定必须**同时段配对 + ≥3 次取中位 + 记录极差**；跨窗只比方向不比绝对值；历史 v0.24 因 GSM8K Δ−4 被否的旧判决已按失准门重审——用失效门得出的否决不可直接沿用。
- 来源：源工单热漂移配对纪律（2026-10-22 立、10-30 加严）、TODOLIST-V6、20261105-evaluation-system/PLAN.md §3（温度门 <55°C、同小时交错、null arm）。

### 70.4.4 矩阵跑报 BUSY / CONTAMINATED

- **症状**：`matrix_client.py` 报 `BUSY before burst`（开测时 `flare_active_requests ≠ 0`）或 `CONTAMINATED admissions=N want C`（突发后 admissions ≠ 并发数）。
- **最快判别**：**这是守卫在工作，读数已作废，不要采信任何数字**。查谁在偷请求：浸泡 logger 的 5 分钟探针、autoheal、残留的上一轮量具进程（`pgrep -af "qeval_local|gsm8k_runner|needle_local|matrix_client"`）。
- **根因**：量具窗不独占。源集群真实事故：旧浸泡 logger 探针落入 c4 测量窗 → CONTAMINATED admissions=5 want 4。
- **处置**：停掉污染源（`systemctl --user stop soak-logger` 等）→ 重跑该段（label 目录残留时脚本会拒建，换新 label）。
- **预防**：实验窗/量具窗开窗第一步停 soak-logger、摘 autoheal；`perf_gates.bench_protocol.exclusive_window` 四件套照做。
- 来源：源工单 20261106-flare-ds-quality-perf-plan/reports/W10-RECEIPT.md §4、20261030-official-api（pkill 只杀外壳、子进程孤儿抢服务的守卫起源）。

---

## 70.5 稳定性类

### 70.5.1 NaN / device error 6

> **⚠️ 可信级别：根因开放。** 本条为**当前最佳认知（2026-11-04/07）**，源集群同样未解；上游 NaN 家族 issue（#14、#201–#205）仍 open。以下只写已证实的事实、已知止损与监测点，**不写"已定位根因"**。

- **症状**：解码中个别请求输出 NaN / 服务报 `device error 6`；可能随后 rank exit / 整组退出。
- **已证实的事实（当前认知）**：
  - 频率假设已**推翻**（四机统一 2500 后第一批即复现，频率不是肇因）；
  - 六次捕获形状全同（单行、前缀干净、NaN 后缀、切口随步漂移、error6 同帧）⇒ **图内时序竞态**为当前工作假设（尚未终判，读写时序错位与平台可见性两分支未二分完）；
  - 触发是概率性的（实测约 3 命中/17 批满载），靠满载"撞"NaN 不可靠；
  - NaN 不是权重损坏的证明（扫描无 NaN 编码不证明权重逐字正确，也不证伪）。
- **已知止损（部分有效）**：诊断链逐层消元后，**fence 56270 事件中 NaN 后服务存活**（此前版本同事件整组退出）——请求级降级 + 中毒行 confidence 清零的止损组合在实测中让服务带伤存活。**止损 ≠ 根治**：完整质量门未在止损态复验，不能等同生产可用。
- **处置（发生时）**：① 停浸泡、停止一切测量，**保留原始日志/首错载荷**（不可改写）；② 整组 STOP 后正规重启（唯一生命周期，不裸启旧代、不凭历史 PID 恢复）；③ 记录 fence 号、graph 号、秩、形状四要素；④ 重启后重跑 E0 + 短验再恢复服务。
- **监测点**：浸泡 `probe.jsonl`（探针空回/HTTP 非 200）、orbit status 的 "exited with status"、`/metrics` 无 NaN 计数项时以 probe 兜底、dmesg 的 Xid/device error。浸泡作废条件见 60.8。
- **复刻集群姿态**：遇到 NaN 不必阻塞部署验收——源集群基座冻结与 P1-v2 PASS 均在 NaN 开放的背景下完成（浸泡/晋升窗口里 NaN=0 是硬门，出现即停）。逐层狩猎与上游修复跟踪属源集群持续线，复刻集群记录现象、按上面处置恢复即可。
- 来源：源集群 NaN 狩猎系列工单（2026-11-04 窗 9 为止的认知边界，原文保留不改写）。

### 70.5.2 KV 池缩水（靴间 KV 抖动）

- **症状**：同一包同一机，KV `flare_total_kv_tokens` 靴间明显不同（历史散布 4.93M–15.34M）；拿不同靴的性能数字互比。
- **最快判别**：查起服前等待——停服到起服间隔 <1 分钟，基本就是它；对照 `config/recipe.env` 参考值（rank0 21,816,192 / peers ~21,029,760）。
- **根因**（源码级定位）：KV = min(可用内存路径, cap 路径) ÷ `KV_BYTES_PER_TOKEN`（890 B/tok）。**散布根因 = 停服后 ~15 秒就起下一靴**：旧进程数十 GiB 的 UMA 未释放完，先起的靴吃掉残余内存，可用路径变小。
- **处置**：起服等待门——node1 `MemAvailable ≥ KV_MEM_GATE_GIB`（30 GiB）才允许起服（轮询、超时 ASSERT-FAIL）；cap 路径用 `--memory-limit` 绝对占用钉死。首靴读实际 KV，按偏差调 cap 重启一次。
- **预防**：boot 脚本固化两件套（等待门 + cap）；**不同靴的 KV 不同时，性能数字不可比**——比较前提是 KV 同带。
- 来源：源工单 KV 池公式（源码解出）、`config/recipe.env` KV 段。

### 70.5.3 OOM 红线（UMA 整机死机）

- **症状**：整机卡死/失联，SSH 不通，只能断电重启。
- **最快判别**（事前，不是事后）：GB10 是统一内存（CPU/GPU 共享同一物理池），**没有进程级 OOM killer 兜底，OOM = 整机死机**。任何吃内存动作前先看两件事：服务在不在线（`curl "$TP4F_API_URL/health"`）、可用内存多少（`free -g` 的 available）。这一步是义务。
- **根因**："忘了服务还在线，就启动一个吃内存的东西"。实测参考：服务在线时 node1 可用约 25 GiB；停服后约 117 GiB。编译 spike、大导出、新常驻进程、大批量 IO/mmap 都按停服后的水位算预算。
- **处置**（预防性，OOM 后只能断电）：吃内存动作**停服做**，或套上限 `systemd-run --scope -p MemoryMax=…`；停服前摘 autoheal 并复核 crontab 活跃行 0，做完复位复核。
- **预防**：KV 起服等待门（70.5.2）本身就是本红线的服务侧实现；cap 失败模式是启动拒绝（显式报错），不会 OOM——宁要显式拒绝。
- 来源：用户红线令（2026-10-30，含后续澄清）+ 源工单内存账实践。

---

## 70.6 构建/导出类

### 70.6.1 导出环境坑清单（十坑，从零重建实录）

复刻集群第一次搭导出环境时**逐坑对照**；坑 #9 之后新增的全量 import 体检是总闸。

| # | 症状 | 根因 | 处置 |
|---|---|---|---|
| 1 | `ModuleNotFoundError: rich`（错误显示层先炸，掩盖真实错误） | venv 缺 CLI 依赖 | 装 rich，否则任何错误都只看到 rich 缺失 |
| 2 | `--no-weights requires an existing blob cache` | 脚本查 `packages/blobs` 子目录，实际 blob 在 `~/.cache/flare/blobs` | 建符号链接对齐两个路径 |
| 3 | `requires FlashInfer` | `source_identity()` 用 `find_spec("flashinfer")` 探测 | 按上游 pyproject 的 git pin 安装（`FLASHINFER_PIN=03de0b66`，`config/recipe.env`） |
| 4 | `No module named 'flare_heliopause'` | 扩展不在 PyPI/uv 索引 | 从 uv 解包归档（`~/.cache/uv/archive-v0/…`）拷 `flare_heliopause` 包 + dist-info（见 70.6.3） |
| 5 | peer 报 `flare executable is missing` | checkpoint ring 要求 peer 有 flare 二进制 | 往 peer 的源码树 `flare/target/release/flare` 放二进制（拷 agent 附带件） |
| 6 | `no local interface holds 0.0.0.0` | `--rendezvous 0.0.0.0` 被当本地接口名解析 | rank0 绑环网地址 `$TP4F_RENDEZVOUS_ADDR:$TP4F_RENDEZVOUS_PORT` |
| 7 | peer 连不上 rendezvous | join 用了管理网地址，peer 只有 QSFP fabric 路由 | join 一律用 fabric 地址（`RENDEZVOUS_ADDR`，链路 4 上的 node1 地址）；SSH 只走 node1 |
| 8 | `No module named 'transformers'` | Engram 表准备要 tokenizer | 装 transformers |
| 9 | 全部调优跑完（约 40 分钟）后在**签名发布**最后一步 `No module named 'cryptography'` —— GPU 工作作废 | 逐个撞缺失模块 | **装完核心依赖立刻做全量 import 体检**：AST 扫描 ignition/heliopause 全部顶层第三方 import 逐个 `find_spec`（脚本见源工单 §7），MISSING 为空才开导出 |
| 10 | 第二次跑完（约 12 分钟）后组装失败：`--no-weights requires cached payload <hash>` | payload blob 按内容哈希命名，切块边界来自模型布局；**换 plan（并发/chunk/投机宽度/压缩）→ 布局变 → 全部 blob 未命中** | `--no-weights` 只用于**同 plan** 重导出（改 serving 参数/重签）；动图参数必须全量导出 |

- 来源：源工单 20261027-flare-v08-cap128/EXPORT-ENV-RECIPE.md（8 坑 + 2 补记）。复刻命令模板见 [docs/40](40-build-export.md)；flags 冻结原文在 `config/recipe.env EXPORT_FLAGS`。

### 70.6.2 `uv --offline` 装不上（无 wheel 索引）

- **症状**：`uv pip install --offline torch` 报 `not found in the cache`。
- **根因**：uv 缓存里只有**解包归档**，没有 wheel 索引——`--offline` 需要的是索引化 wheel，不是归档。
- **处置**：有外网节点直接联网装（torch + nvidia 全家约 5 GB）；无外网按 [`env/WHEELHOUSE.md`](../env/WHEELHOUSE.md) 自助生成 wheelhouse（+ `env/bootstrap-offline.sh`，逐件 SHA256 校验）。注意 git 依赖（flashinfer fork pin）**无法进 wheelhouse**，需单独以 `git+https://…@<pin>` + SHA256 记录分发。
- 来源：源工单 EXPORT-ENV-RECIPE §1。

### 70.6.3 heliopause 扩展从哪来

- **症状**：venv 里找不到 python 扩展，源码构建又不确定要编哪个 crate。
- **根因**：`helios` crate 是 `rlib`，**不产出 python 扩展**；`flare_helios` 根本不需要——只有 `flare_heliopause`（maturin 包）被 ignition 导入。
- **处置**：从 uv 解包归档 `cp -a <archive>/flare_heliopause <archive>/flare_heliopause-0.1.0.dist-info <venv>/lib/python3.12/site-packages/`；或从既有 venv 直接拷。导出工具链若用 export-econ 变体，包布局为 `dist-export-econ/flare_heliopause/`（见 70.6.4）。
- 来源：源工单 EXPORT-ENV-RECIPE §2。

### 70.6.4 包布局：裸 .so 放顶层 = ImportError

- **症状**：自建/工具链产出的 dist 起包时报 `ImportError`（python 原生扩展子模块布局错误）。
- **根因**：maturin 产出必须是**包目录**形态：`flare_heliopause/__init__.py` + 内层同名 `.so`；裸 `.so` 放顶层不是合法 python 包。源集群 export01 失败的第一事故就是它（原件保留，修正后另起 export02）。
- **处置**：按 `dist-export-econ/flare_heliopause/` 同构布局摆放；PYTHONPATH 指向 dist 根（`PYTHONPATH=<dist>:<flashinfer-tip>:<venv site-packages>`）。
- 来源：源工单 20261105-export-economics/CLOSEOUT.md §二（包布局行）、20261104-upstream-baseline/ACCEPTANCE-STATUS.md（export01 失败如实保留）。

### 70.6.5 flashinfer pin 三代沿革（对齐 pin，别混装）

| 代 | pin | 时期 | 备注 |
|---|---|---|---|
| 1 | `622cec10` | 2026-10-21 调研/首建期 | 早期 fork pin，已过时 |
| 2 | `3563f331` | 2026-10-23 硬件 mesh 窗 | 站点补丁曾针对此 pin |
| 3 | `03de0b66` | 2026-11-06（v1.x） | 旧架构 `v1.0.0 / v1.1.0` pin |
| 4 | **`36048656`** | **现役（v2.0.0）** | `config/recipe.env UPSTREAM_FLASHINFER_SHA=36048656e1ba94e32ddc4fb8c7d52a1a678da2e2`（含 `#175/#246/#258/#259/#261/#272`） |

---

## 70.7 Hyperflare v2.0.0 专项排障

### 70.7.1 `incomplete DeepSeek tool call at end of response`（流式工具调用中途截断）

- **症状**：部分 Agent 客户端偶发 `incomplete DeepSeek tool call at end of response`，点击「继续」后恢复正常。
- **最快判别**：核对当次响应的 `finish_reason` 与 `completion_tokens` 是否碰到了客户端设置的 `max_tokens`（或开启思考链后思考内容吃满上限导致 `<｜DSML｜function_calls>` 尚未闭合就被截断），同时查服务日志是否报错。
- **根因**：通常不是服务崩溃，而是输出长度触顶或偶发生成未闭合 DSML 块；若服务侧日志无错且 `tool_gate.py` 20/20 通过，则属于客户端 `max_tokens` 偏紧或模型单次输出截断。
- **处置**：① 适当调大 Agent 客户端的 `max_tokens`（建议 `>= 8192`）；② 确认 `patches/v2/02-tool-choice-named.patch` 已合入并跑一遍 `python3 tools/gate/tool_gate.py --base "$TP4F_API_URL/v1"` 验证 20/20 零脱轨。

### 70.7.2 `hyperflare-tp4-memguard.service` 触发 `soft-stop` 或 `hard-stop`

- **症状**：服务突然下线，查看 `$V2/logs/hyperflare-tp4-memguard-rank*.log` 出现 `soft-stop`（退出码 3）或 `hard-stop`（退出码 4）。
- **最快判别**：读对应节点的 `memguard` 日志与 `journalctl --user -u hyperflare-tp4-memguard.service`，确认 `MemAvailable` 是否连续 3 次跌破 `4 GiB`（软阈）或 `2.5 GiB`（硬阈）。
- **根因**：节点上启动了其它吃内存任务（如大文件编译、缓存未释放、或未设 `--memory-limit=-10GiB`），MemGuard 主动止损避免 GB10 UMA 整机死机。
- **处置**：① 清理该节点额外内存占用；② 执行 `bash tools/boot/boot-cluster.sh.template stop` 彻底停净四机（不可单独拉起被停的单个 rank）；③ 确认四机 `MemAvailable >= 30 GiB` 后执行 `start` 整组拉起。

### 70.7.3 SM121 内核同步与 RoCE barrier 挂死风险（历史坑已在 v2.0.0 修复）

- 若仍停留在早于 `flashinfer@36048656` 的旧版本，SM121（每卡仅 48 SM）存在两类隐患：`PipelineTmaAsync.consumer_release()` 缺少 `sync_warp` 的共享内存竞态（`#258`）与 spin-barrier 未校验 `min_compute_sms` 导致的环网挂死风险（`#261`）。
- 升级至 `v2.0.0` 固定的 `flashinfer@36048656e1ba94e32ddc4fb8c7d52a1a678da2e2` 并重导出 16K 核心即可彻底消除上述隐患。

- **症状**：导出报 flashinfer 缺失/不兼容，或 runtime 加载与导出期内核行为不一致。
- **最快判别**：venv 里实际安装的 flashinfer commit 是否等于 `FLASHINFER_PIN`。
- **处置**：统一到现役 pin 安装（git pin + `find_spec` 探测通过为准）；站点层 flashinfer 工具树（如 flashinfer-tip）与 venv 内 pin 分开放置，PYTHONPATH 顺序明确。
- **预防**：换 pin = 新配方，走 [docs/80](80-versioning.md) 定版流程；pin 前进通常需重导出 + 浸泡（上游 #106 家族经验：pin 变更不便宜）。
- 来源：源工单 flare-line REPORT-PHASE1（pin 1）、hardware-mesh REPORT（pin 2）、`config/recipe.env`（pin 3）。

---

## 70.7 v2.1.0 实战避坑、双模型切换与 32c 并发甜品区（2026-12-13）

### 70.7.1 客户端报 `invalid DeepSeek tool arguments: tool argument names must be nonempty and unique`

- **症状**：在 DSH / PI-AI 等严格校验工具参数的 Agent 客户端中，偶发某轮工具调用失败并报上述错误，点击“继续”可恢复。
- **根因**：模型在复杂上下文下偶发在同一 DSML `<invoke>` 块内重复输出同名参数键或空键名，服务端原样透传给严格校验的客户端 JSON 解析器导致当轮失败。
- **处置**：应用 `patches/v2.1/03-dsml-tool-args-dedup.patch`（`helios/src/output/dsml.rs`），服务端解析时自动跳过空键并按 last-key-wins 去重，仅在发生修改时重新序列化，零正常路径开销。

### 70.7.2 上游 `#929` 重写 Engram 后 64K/128K Prefill 与高并发变慢

- **症状**：升级到包含 `hyperflare-inference#929` 的版本后，环境变量明明设置了 `FLARE_ENGRAM_IO_DEPTH=1024`，但 64K/128K 冷 Prefill 与 C32 吞吐比预期低 3%–5%。
- **根因**：`#929` 重写 `helios/src/engram/reader.rs` 时将 `const DEPTH: usize = 128` 硬编码（8 worker 分摊每 lane 仅 16 槽位），不再读取 `FLARE_ENGRAM_IO_DEPTH`。
- **处置**：应用 `patches/v2.1/01-engram-io-depth-and-coop.patch` 恢复环境变量覆盖；实测 128K `wait_sum` 下降 40%，64K/128K Prefill 恢复至 `12.8K–13.0K tok/s`，`project-8k C=32` 达 `547.04 tok/s`。

### 70.7.3 上游移除 `uv.lock` 与导出后签名密钥同步

- **症状**：执行旧版 `uv sync --frozen` 报错找不到 `uv.lock`；或重导出核心后 peer 节点起服报签名/公钥不匹配。
- **根因**：上游 `recipes#296` / `inference#943` 已移除 `uv.lock`；此外全新目录首次 `ignition export` 会自动生成新的 `development-publisher.json`。
- **处置**：同步脚本改用 `uv sync --extra test || uv sync`；首次导出完成后务必将 rank 0 的 `config/development-publisher.json` `rsync` 到 rank 1–3 并核对四机 SHA256 与 `--dangerously-approve-key` 指纹一致。

### 70.7.4 CX7 切换核心偶发 `invalid or duplicate core source channel`

- **症状**：在同一 `--core-cache` 目录切换两个已缓存核心（如 Official ↔ MoonMath）时，偶发 rank 0 在 `Distribute rank cores over CX7` 末尾报 `invalid or duplicate core source channel`，peer 报 `failed to fill whole buffer`。
- **处置**：确保四机旧进程完全退出并 `systemctl --user reset-failed` 后重新整组启动即可恢复（次轮热启动约 30–45 秒就绪）。

### 70.7.5 同端口同模型名双版本热切（Official ↔ MoonMath）

- **做法**：两套权重分别导出至同一 `cores/` 目录下不同核心 ID，启动时共享 `--served-model-name deepseek-v4.1-flash` 与 `--port 8100`，**唯一必须隔离的是 `--prefix-cache-disk`**（分别指向 `prefix-cache-official` 与 `prefix-cache-moonmath`，每节点各限 100G），切模型前先优雅停服等待 `drain=90s` 完成并核对四机 `MemAvailable >= 110 GiB`。这样所有下游 Agent 无需改任何 API 配置。

### 70.7.6 32c 集群并发甜品区与 Agent 核心指标

- **甜品区实测**（4×GB10 TP4 `--max-concurrency 32`）：
  - **前台交互甜品区 `C = 2 ~ 4`**：单路 `47–82 tok/s`，总吞吐 `165–222 tok/s`（比 C1 翻倍且零卡顿）；
  - **多子代理并行甜品区 `C = 4 ~ 8`**：单路 `33–55 tok/s`，总吞吐 `220–304 tok/s`；
  - **后台批处理上限 `C = 16 ~ 32`**：总吞吐冲至 `355–547 tok/s`，但单路降至 `17–27 tok/s`，仅适合离线批处理/评测。
- **日常 Agent 优先关注的测试指标**：① 长上下文冷 Prefill（32K–128K）+ 前缀缓存命中率（决定每轮 TTFT）；② `project-8k` `C=1 / C=4` 与 `local-code` `C=1 / C=4`（决定思考+改代码速度）；③ MTP 接受率（`tok/step`）；④ `tool_gate` 20/20 零脱轨与 `needle 600k` 稳定性。

---

## 70.8 v2.2.0 DeepSeek-V4.1-Flash-1214 升级实战经验（2026-12-15）

### 70.8.1 千兆满速下载 475 GiB 权重且不触发在线服务 UMA OOM

- **要点 1（仅 node1 需要原始权重）**：Hyperflare TP4 导出只在 rank 0 读取原始 HF 权重，随后通过 200G CX7 将分片核心流式分发给 rank 1–3；**peer 节点完全不需要存放 475 GiB 原始权重**，四机合计可省 1.4+ TiB 空间。
- **要点 2（国内直连满带宽 + HF 官方 SHA256 校验）**：若 `huggingface.co` 直连受限于代理或海外链路，可直接从 `modelscope.cn` 并发拉取（实测 12 并发分片可跑满 1.2 Gbps / 131.6 MB/s，61 分钟下完 475 GiB），同时按官方 `huggingface.co/api/models/...` manifest 逐分片校验 SHA256 并按标准 HF Hub `blobs/` + `snapshots/<rev>/` 软链结构落盘。
- **要点 3（零页缓存膨胀）**：如果下载期间线上推理服务仍在运行（`MemAvailable` 仅 ~9–10 GiB），必须在下载脚本中每写入 16–64 MiB 调用一次 `os.posix_fadvise(fd, off, len, POSIX_FADV_DONTNEED)` 并将下载进程放入 `systemd-run --user -p MemoryMax=2200M -p MemorySwapMax=0` cgroup，实测全程 `MemAvailable` 稳在 `9.1+ GiB`，零 MemGuard 误触发。

### 70.8.2 离线导出 `DeepSeek-V4.1-Flash-1214`（避免别名指向旧 1017）

- `1214` 的 `config.json`、`tokenizer.json`、`tokenizer_config.json` 与 `1017` 完全一致，但 `ignition export deepseek-v4.1-flash` 内置别名默认指向旧 `1017`。
- **正确做法**：直接传入本地 HF snapshot 路径并显式指定 `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214`，即可在 `HF_HUB_OFFLINE=1` 模式下一次通过导出。

### 70.8.3 跑基准/正式上线前整机干净重启（GPU KV +25.4%）

- 长期运行（十余天 + 大规模编译/下载/导出）后，GB10 统一内存存在页块碎片。按环网顺序（`rank 2 → 3 → 1 → 0`）干净重启四机，并核验 `7.0.0-1019-nvidia-64k`、`dgx-flare-host64-platform`、`gb10-clock-cap`、`beegfs-storage` 与 16 口 RoCE GID 0–3 后再起服：实测单卡 GPU KV 从 `7.90M` 直接跃升至 **`9,903,104 tokens`**（+200 万 tokens），冷 Prefill 与高并发吞吐同步再涨 4%–8%。

### 70.8.4 `1214` 移除 `dsml.rs` 补丁的观察策略

- `v2.2.0` 默认仅保留 `patches/v2.2/` 下的 2 件 Rust 补丁（`FLARE_ENGRAM_IO_DEPTH=1024` 与 `ToolChoice::Named`），移除 `dsml.rs` 重复键兜底以实测 `1214` 模型原生表现（`tool_gate` 20/20 × 2 零脱轨通过）。因为 `dsml.rs` 仅在 Rust `flare` 运行时内，后续若业务侧仍偶发重复键，只需补打 `patches/v2.1/03-dsml-tool-args-dedup.patch` 并重编 `flare`（~2 分钟），**无需重导 `.core`**。

---

## 70.9 v2.3.0 WARMIND-DUO 单核双模、64K UMA 碎片根治与 15 分钟快测压测经验（2026-12-15）

### 70.9.1 单核双模（`:8100` 原版 + `:8101` 无审）与跨 scale 缓存隔离

- **为什么合并成单核**：A/B/C 三臂严控变量对比证明，在 `DeepSeek-V4.1-Flash-1214` 导出时加上 `--steering-sidecar warmind-1214-steering.safetensors`（仅 `684,164 B`），单卡固定显存仅增加 **`+0.02 GiB`**（`74.53 → 74.55 GiB`）；`steering_scale=0.0` 在 `qeval`、`GSM8K`、`needle 600k`、`tool_gate` 上与官方 1214 云及独立原版统计等价，且 `project-8k` Decode 吞吐反而略高；仅冷 Prefill 因 Layer 4–36 取消 residual-add 融合略低 ~4.2%。代价极小，却立省一套 250+ GiB 导出核心与 60s 切服停机。
- **零改客户端的双端口方案**：`:8100` 对外提供默认 `steering_scale=0.0` 官方等价入口；Node 1 本机另起 `hyperflare-uncensored-proxy.service`（[tools/boot/uncensored_proxy.py](../tools/boot/uncensored_proxy.py)，`BindsTo=hyperflare-tp4.service`）监听 `0.0.0.0:8101` 并透明注入 `core_parameters.steering_scale=1.0`。
- **切忌用 Python `ThreadingHTTPServer` 当高并发反代**：标准库 `ThreadingHTTPServer` 默认 `request_queue_size = 5`，在 `C=32` 瞬间建连时会导致客户端 `httpx.ReadError` / 连接被重置。务必使用纯 `asyncio` 版本（`backlog=256`，实测 `:8101` C32 突发 `32/32 PASS in 3.52s`）。
- **跨 scale 缓存隔离核验**：Hyperflare 将 `steering_scale` 纳入前缀缓存 key，同实例交替请求 4K 同前缀实测：`s=0.0` 热命中 `4,017/4,026` → `s=1.0` 跨命中 **`0`** → `s=1.0` 热命中 `4,027` → `s=1.5` clamp 命中 `4,027` → 回 `s=0.0` 仍命中 `4,027`，GPU KV 与 NVMe 盘缓均无串味。

### 70.9.2 GB10 64K UMA 长跑衰退根因与根治方案（不要退回 4K！）

- **现象（长跑态 vs 重启态同口径实测）**：同一二进制与核心，集群长跑多日叠加编译/导出后再启动，对比四机干净重启后启动：
  - 单卡 GPU KV 缩水 **`-11.6% ~ -20.5%`**（`8.33M / 8.99M` vs **`10.03M tokens`**）；
  - 全 10 项性能格全线下滑 **`-0.9% ~ -9.1%`**（其中 `project-8k C=1` 差 `+9.08%`，`local-code C=1` 差 `+5.07%`，`128K Prefill` 差 `+3.45%`）。
- **根因排查（读取 `/proc/buddyinfo`、`/proc/vmstat`、`/proc/meminfo`）**：
  1. **64 KiB UMA 高阶连续物理页碎裂**：空闲 `>=1 MiB`（order ≥ 4）高阶连续页占比从重启态的 `99.9–100.0%` 碎裂至 `80.3–95.2%`，内核触发 `compact_fail=721`、`allocstall_movable=26792`；
  2. **内核不可回收 Slab 膨胀**：长跑后 `Slab` 从 `0.52 GiB` 涨到 `1.08–1.67 GiB/节点`；
  3. **热平衡差**：冷重启后首测 GPU 温区低 `8–11°C`，boost 频段更稳。
- **工程定论（不要盲抄 vLLM 的 4K 或第三方 UVM DKMS）**：
  - **保持 `64 KiB` 内核**（Hyperflare 与 DGX OS 7.0 官方基座均面向 64K 页优化，退回 4K 会损失 TLB/UMA 效率）；
  - **不要给 Hyperflare 装 vLLM 社区的第三方 `nvidia-uvm` DKMS 补丁**（Hyperflare 使用启动期一次性静态显存池分配而非动态按需 UVM 页迁移）；
  - **三层根治**：① 每次起服前在四机自动执行 `sync; echo 3 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory`（固化在 [tools/system/gb10-uma-defrag.sh](../tools/system/gb10-uma-defrag.sh)）；② 四机持久化 `/etc/sysctl.d/99-gb10-uma.conf` 写入 `vm.min_free_kbytes = 262144`（256 MiB，让 `kswapd` 在水位紧张前平滑后台回收而非直接 stall）；③ 连续运行 2–4 周若观察到 `SUnreclaim` 显著累积，花 90 秒按环网顺序干净重启即可满血恢复。

### 70.9.3 客户端/网关接入避坑：`reasoning_effort="auto"` 与 `top_logprobs`

- **CPAMC / OneAPI / 聚合网关报错 HTTP 400**：Hyperflare OpenAI 兼容层接受 `reasoning_effort` 取值 `none / minimal / low / medium / high / xhigh / max`（均返回 HTTP 200），但传入 `"auto"` 会直接返回 **HTTP 400**。在网关自定义模型思考档位时务必**取消勾选 `auto`**。
- **避免生产流量非必要传 `top_logprobs`**：在长跑未重启重压测试中曾偶发 1 次显式带 `logprobs: true, top_logprobs: 5` 触发 `ring_bidir` RoCE proxy 超时（重启后零复现）；日常 Agent 对话与网关透传不需要开启 `top_logprobs`。

### 70.9.4 15 分钟精简基准 + 45 秒 20 路极限混合暗病探针

- **为什么精简评测**：旧版全矩阵串行测试耗时长达 2+ 小时，且以往对照的官方云锚点停留在旧 `1017`；`v2.3.0` 起统一以最新官方 1214 云（`deepseek-flash`：`qeval 71/75`、`GSM8K 483/500 = 96.6%`）为质量锚点，性能聚焦真实体验最敏感的 10 格（`8K/32K/128K` Prefill + `project-8k C1/C4/C16/C32` + `local-code C1/C4/C16`）与 `C=16` 并发 `GSM8K`。
- **上线前必跑 45 秒暗病探针**：[tools/perf/mixed_stress_probe.py](../tools/perf/mixed_stress_probe.py) 单轮并发拉起 `64K@0.0 + 128K@1.0 + 12× 思考解码 + 6× 强制 ToolChoice::Named` 共 20 路异构流量，专门在上线前 1 分钟内把长上下文 UMA 溢出、跨 scale 串味、RoCE 环网死锁与工具调用崩溃一次性炸出来（`v2.3.0` 实测 `20/20 PASS in 45.32s, 0 errors`）。

---

## 70.10 `v2.6.0` 专项排障与运维避坑（2026-12-20）

### 70.10.1 `#1147` 退役 `hybrid` 与 `disk 25GiB` 的 GPU KV 容量 vs 性能权衡

- **症状**：升级到 `v2.6.0` 二进制后若沿用旧 `--embedding-table-storage hybrid` 参数，启动直接报错退出；切换为 `--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales` 后，单卡 GPU KV 落于 `3.59M–3.80M`（低于 `v2.3.0` 的 `~10M`）。
- **根因**：上游 `runtime#1147` 折叠整表晋升进 `disk` 路径，`25GiB` 配置会将 `1/2` Engram 大表与全部 scale 常驻内存（日志可见 `24.3 GiB · disk (1/2 tables RAM, disk+RAM scales) · 2162 MiB row cache`），再叠加 80 张 packed-speculative 图占用，有意把部分富余 KV 容量让渡给常驻 Engram 与高并发投机图，换取冷预填、全并发解码与 Engram 行命中率（`74.65%`）全面跃升。
- **判别与处置**：只要 **`gpuKvTokens >= 3,000,000` 且 `hostKvPages == 0`** 即完全达标（相当于 3.6–3.8 个完整 1M 上下文并发）；禁止把 `--embedding-table-storage` 退回已退役的 `hybrid`，也不要盲目调小 `--memory-limit` 侵占宿主机 10 GiB 安全余量。

### 70.10.2 长跑 25h+ 不可回收 Slab 累积致 GPU KV 略低于 `3.00M`（四机有序重启根治）

- **症状**：同启动连续运行 25 小时以上并经历多轮导出/切换后，空闲 `drop_caches + compact_memory` 已执行，但新启服务的 `gpuKvTokens` 落于 `2.91M–2.99M`（仅差 `7–25 MiB` 触不到 `3,000,000` 底线）。
- **最快判别**：在 `node1`（承载主秩与元数据服务）查看 `awk '/^(MemAvailable|SUnreclaim):/' /proc/meminfo`——若 `SUnreclaim` 累积至 `~800–900 MiB`（正常干净态约 `480 MiB`）且空闲 `MemAvailable` 落于 `118.8 GiB` 左右，即为内核不可回收 Slab 累积叠加 `v2.6` 稍高基线占用所致。
- **处置**：**绝不放宽 `3.00M` 底线，也不要反复重载刷分**；先优雅 `stop` 整组，经人工确认后按 **`rank 3 → 2 → 1 → 0`** 顺序对四机执行一次有序重启（源集群实测：`node1` `SUnreclaim` 从 `845 MiB` 回落至 **`480.5 MiB`**，四机空闲 `MemAvailable` 恢复至 **`119.73–120.07 GiB`**），重启后核对 `7.0.0-1019-nvidia-64k`、RoCE 4 链 16 口、clock cap 与 linger 全绿，再直接复用已预分发核心上线，GPU KV 一次回升至 **Official `3,801,088` / MoonMath `3,589,888`**。

### 70.10.3 `#1178` 退役 `--mtp-adaptive-verification-alpha` 致四秩启动退出 `2`

- **症状**：用旧版 systemd 模板或脚本启动 `v2.6.0` `flare` 时，四秩启动瞬间退出码 `2`，报不识别 `--mtp-adaptive-verification-alpha`。
- **根因**：上游 `runtime#1178` 已移除该参数（运行时内部默认即 `1.0`）。
- **处置**：重新运行本仓 `v2.6.0` 的 `tools/boot/render-systemd-units.sh` 或 `tools/boot/hyperflare_ctl.py install` 刷新四机单元文件即可。

### 70.10.4 CX7 `--stage-only` 预分发必须显式传 `--tensor-parallel 4`

- **症状**：执行 `--stage-only` 预分发大核心时，rank 0 报仅有 TP4 部署、找不到 1-GPU 部署并退出 `1`；或跳过预分发直接在线 `start`/`switch` 时触发 `invalid or duplicate core source channel`。
- **根因**：非 `--prestaged` 的 `rank 0` 未显式指定 TP 时，上游部署选择器会按本机 1 张 GPU 过滤掉 TP4 核心；而在线直接跨 CX7 分发大核心存在偶发通道冲突。
- **处置**：预分发阶段保留每机 `--gpus 0` 并强制追加 **`--stage-only --tensor-parallel 4`**（本仓 `boot-cluster.sh.template prestage` 与 `hyperflare_ctl.py prestage` 已内置），随后四秩逐机 `flare inspect` 验签，正式起服一律带 **`--prestaged`**。

### 70.10.5 Fail-Fast 快筛纪律与 `#540` cubin 审计

- **原则**：① 任何导出产物上线前先核四秩 cubin（`135` 图/秩、`#540` 单生产者 SWA32 在首次 wait 前分流）；② Eval v2 按 L0 → L1 → L2 → L3 顺序执行，任一层硬 `FAIL (2)`（或 `7 项 clamp_*` 非零、硬件硬错非零）立即停止后续重负载层并封存失败收据，禁止重跑洗白。

### 70.10.6 sparkDash Decode 对比出现「表观吞吐偏低 6–24%」（冷/热缓存半冷陷阱）

- **症状**：同一套在 Eval v2 L3 全部 PASS 的新实例，在全新空白隔离前缀缓存上首次跑 sparkDash Decode，C2–C32 表观吞吐比预热过的旧基线低 6–24%、平均 TTFT 高出数倍，而 Structured C1 / Prose C1 却完全持平或领先。
- **最快判别**：核对 `raw/{structured,code,prose}.json` 中每档逐流的 `cachedTokens`——若旧基线 `C1–C16` 为 `100%` 全热命中，而新实例 `C2–C32` 恰有一半（`C/2`）流 `cachedTokens` 接近 0（半冷），即为缓存预热口径不一致所致（每路冷流必须串行过 `terminal_prefill512` 约 120–140 ms，严重挤压 400-token 短解码窗）。
- **处置**：跨实例用 sparkDash 对比 Decode 前，务必先对新实例跑一轮对应并发的预热或直接核对同命中率档位；正式工程性能裁决统一以全预热共同解码窗的 **Eval v2 L3** 为准。

---

## 70.11 `v2.7.0` 专项排障与平台红线（2026-12-27）

### 70.11.1 🚨 严禁 `apt upgrade` 升至 `7.0.0-1024` 或 `7.0.0-1025`（高危平台红线）

- **症状**：执行常规 `apt upgrade` 后节点升级至 `7.0.0-1024-nvidia-64k` 或 `7.0.0-1025-nvidia-64k`，在线推理或满载导出期间出现无征兆整机硬重启、`NVRM: Xid 13` 或静默内存损坏。
- **最快判别**：四机执行 `uname -r && nvidia-smi --query-gpu=driver_version --format=csv,noheader && ethtool -i enp1s0f0np0 | grep firmware`，核对是否严格等于 **`7.0.0-1019-nvidia-64k`** + **`580.178.04`** + **`28.50.1002`**。
- **根因**：DGX Spark 社区已广泛实证 `7.0.0-1024` 存在无征兆硬重启 / Xid 13、`7.0.0-1025` 存在内存损坏缺陷。
- **处置与预防**：
  1. 尚未升级的集群立即在四机 `apt-mark hold` 锁死 `1019` 内核与驱动元包（命令见 [docs/20](20-host-platform.md)）；
  2. 已误升的集群通过 GRUB 菜单回退并重新钉选 `7.0.0-1019-nvidia-64k`，重启后按 `docs/20 §20.6` 全检 `PAGESIZE=65536`、RoCE GID index 3 与 GPU 锁频。

### 70.11.2 `flashinfer#784` 导致 Vision AOT 导出 `varlen_attention_out` `SymInt` 崩溃（必带 `#794`）

- **症状**：使用 `flashinfer main@94cd1e3c`（含 `#784`）执行 `--image-concurrency 4` 导出时，文本主干编译完成后在 Vision 导出阶段抛出 `TypeError: plan handle must be an integer, got SymInt` 并中止。
- **最快判别**：在 `$V2/src/flashinfer` 执行 `git log -n 5 --oneline`，核对是否已合入救火 PR **`#794`**（`6697ea12ce`）。
- **根因**：`flashinfer#784` 收紧了 `varlen_attention_out` fake op 的类型校验，未放行 `torch.export` 符号追踪期间传入的 `SymInt` plan handle。
- **处置**：确认 `config/recipe.env` 中 `UPSTREAM_FLASHINFER_PRS="745 746 794"` 并重新运行 `build-hyperflare-runtime.sh`（或单独在 `$V2/src/flashinfer` cherry-pick `#794` 并执行 `uv pip install --no-build-isolation --no-deps -e "$V2/src/flashinfer"`，再同步至四机）；可用 `pytest tests/attention/test_varlen_contracts.py` 验 `42/42 PASS`。注意：若首次导出在 Vision 阶段才崩溃，前期已完成的 `80/80` `b12x` 调优缓存已落盘，合入 `#794` 后重跑导出可直接全热复用（约 25–34 分钟完成）。

### 70.11.3 `#1232/#1233/#1503` 多机盘缓满容淘汰防崩溃与验证

- **症状**：在旧版运行时（不含 `#1233 + #1503`）启用 `--prefix-cache-disk-limit 100G` 长跑写满盘缓后，集中淘汰/过期 unlink 瞬时塞满 `shard::Sharded` 64 帧对端非阻塞通道，日志出现 `HOST_CACHE_STORE_SUBMIT_ERROR`、对端连接关闭/通道毒化，甚至需要临时把盘缓关为 `0` 止损。
- **根因**：服务期淘汰、64 条过期扫描、退役 unlink 与无边界的祖先级联删除未受 `MAINTENANCE_IN_FLIGHT = shard::BACKLOG / 2 = 32` 限流；同时 `#1503` 修复前存在复制体积计账与 `O(N^2)` 溢出停顿。
- **处置与确认**：升级至 `v2.7.0`（含 `#1503` + `#1233`，四机 `2G` 满容压测已实测峰值 `100.0%`、`7.60×` 换血、`5,291` 条淘汰、单 250 ms `+231` 文件、`3,561` 次 `Retry(Budget)` 退让 + 24 路并发 NVMe 回载，零报错零断链零损坏）。若曾为规避 `#1232` 将 `PREFIX_CACHE_LIMIT` 临时改为 `0`，升级后可安心恢复为 `100G`；如仍需超大 GPU KV（`14.25M` 档），可按 [docs/50 §50.4.1](50-deploy.md) 主动选择 `16GiB + 0`（`Eval v2 guard.py` 已原生支持 `prefixDiskLimit="0"` 对应 `ownFDs==0` 校验）。

### 70.11.4 `#1287/#1292/#1504` GB10 UMA 长跑通信超时与错误静默挂死

- **症状**：旧版在 GB10 UMA 长跑或对端/HCA 发生异常时，`poll_ranks` 偶发长时间卡死或超时统计未按墙钟触发，掩盖真实 peer/HCA 错误。
- **根因**：对端轮询未严格以墙钟截止（`#1287`），且在检查截止前未先消费已完成队列。
- **处置**：`v2.7.0` 已同步抢跑 **`#1292`**（强制墙钟超时并显式上浮 peer/HCA 错）与 **`#1504`**（`poll_ranks` 先轮询本机与对端完成队列再判截止）。若线上日志出现显式 peer/HCA 报错，直接按 [docs/10](10-fabric.md) 与 §70.2 排查物理环网链路/GID，勿盲目重启掩盖。

### 70.11.5 `94820e10` 多机强制加密握手密钥报错（拒启 / 权限不符）

- **症状**：升级至 `v2.7.0` 二进制后启动失败，报缺少 `--rendezvous-token-file`、`rendezvous token file permissions too open`、软链被拒或对端握手鉴权失败。
- **根因**：上游 `94820e10` 强制多机 `--rendezvous` 加密握手，并严查密钥文件必须为常规非软链文件、权限 `0600`、四机逐字节一致。
- **处置**：按 [docs/50 §50.2](50-deploy.md) 生成 `0600` 常规文件 `$V2/config/rendezvous.key` 并同步至四机；核对 `boot-cluster.sh.template`（G5 护栏）与 `hyperflare_ctl.py` 校验通过，且切记 `--stage-only` 预分发阶段**不要**传入该参数。

### 70.11.6 冷启后 Eval v2 L0 `prefix-cold cached=1` 假阳性 & Windows LAN 32K 热首字网络抖动鉴别

- **L0 `prefix-cold cached=1` 假阳性**：冷重启重新加载持久化 `100G` 盘缓后，旧版 `smoke.py` 的 L0 `prefix` 试验未传 `cache_salt`，公共聊天模板起始 1 个 BOS/前缀 token 命中了旧盘缓检查点，触发 `cold.cached == 0` 断言误报。`v2.7.0` 已同步 `tools/eval_v2/suites/smoke.py` 修复，为 L0/L2/L3 所有 `cache_trial()` 统一生成独占 `cache_salt` 彻底根治。
- **跨网段单样本热首字 `hotTtftMs` 抖动鉴别**：若从 Windows 控制机经局域网跑 Eval v2 L3 时仅单个 `prefix32768/hotTtftMs` 偏高（如 `38.57 ms` 触发原生 FAIL），而 128K 热首字与全部 Prefill/Decode 全面提速，**请勿修改或删改原生 L3 报告**，可按以下两步分离归因：① 查服务端 `/metrics` 的 Prometheus TTFT 直方图与队列深度（源集群实证仅 `7.09–11.73 ms`、`queue 0.56–0.87 ms`）；② 在 `node1` 本机 `127.0.0.1:8100` 发同等 32K 热请求核对回环 TTFT（源集群实证中位 **`11.12 ms`**），即可证实额外 ~20 ms 源自 Windows `vEthernet` 短连接 TCP 突发发送 140 KB JSON。
