# 60 — 验收：Eval v2（L0–L4）+ sparkDash 社区对榜 + 传统质量/性能门

> **可信级别（按小节）**
>
> | 60.0 v2.7.0 Eval v2 & sparkDash 双轨体系 | ✅ | 源集群 2026-12-27 Official（L0–L4 全 74 项 + sparkDash 5 阶段 1,446/1,446 + 2G 盘缓满容压测）与 MOSS Phase 2 + 冷启实测封板；两套离线单测 21/21 通过 |
> | 60.1–60.3 传统质量门（legacy `run-gate-v2.sh` / `eqgate_v2`） | ✅ | 保留旧量具完整契约与退出码（AGENTS 铁律 3） |
> | 60.4–60.5 传统性能门与量具纪律清单 | ✅ | `matrix_client.py` 与五条量具纪律源自源集群多窗实测 |
> | 60.6 采样契约 | ✅ | 1,080 请求在线探针 + 运行时源码定位（有效温度固定 `T=1.0, top_p=1.0`） |
> | 60.7 成果基线表（含 `v2.7.0` & `v2.6.0`） | ✅ 数字 / ⚠️ 用法 | 数字为源集群实测；**对复刻集群只是对照带，你站基线必须以自身首测建立** |
> | 60.8 浸泡 soak | ✅ 协议 | 60s 采样 + 5min 探针协议 |

判定阈值一律以 [`config/gate-thresholds.json`](../config/gate-thresholds.json) 为准（`v2.7.0` 主推 `eval_v2_policy`，同时保留 `quality_gates`/`perf_gates` 供 legacy 工具兼容）。配方身份锚在 [`config/recipe.env`](../config/recipe.env)。

---

## 60.0 `v2.7.0` 主推双轨验收体系：Eval v2 + sparkDash

### 60.0.1 双轨分层与三态退出码（`0 / 10 / 2`）

`v2.7.0` 延续全脱敏、纯标准库、强审计的 **Eval v2（[`tools/eval_v2/`](../tools/eval_v2/README.md)）** 作为首选工程门禁（同步 L0 `cache_trial()` 独占 `cache_salt` 修复与 `prefixDiskLimit` 句柄校验），并按部署权重分两条轨：

- **框架轨（Official）**：每次升级 `runtime`、`flashinfer`、`recipes` 或导出参数时，在 Official 权重上依次跑通 **L0 → L1 → L2 → L3 → L4**：

| 层 | 命令子项 | 核心覆盖与统计硬门槛 | 退出码契约 |
|---|---|---|---|
| **L0** | `smoke` | 10 项全功能冒烟（对话、思考开关、SSE、工具调用、视觉 3/3、独占 `cache_salt` 冷热前缀命中）+ 四秩只读硬件/QP/句柄探针 | `0=PASS` / `10=WARN` / `2=FAIL` |
| **L1** | `quality` | **0 云端 API 调用**：与仓内冻结官方 1214 云双轮评分归档（`tools/eval_v2/baselines/official-1214-hf24-t1/`）逐题配对，跑 `qeval 75×2`（非劣边界 `-5%`）+ `GSM8K 500×2`（非劣边界 `-2%`），固定 `T=1.0, top_p=1.0`、省略 `top_k`、`length=wrong`、精确符号检验 + 10,000 次题簇 bootstrap 95% CI | 同上 |
| **L2** | `agent-soak` | 43 项确定性 Agent 长程测试：思考工具链错误恢复 + `assistant` 原样回传、12 轮复杂轨迹防复读（`lateMaxRepetition`）、32K–600K 针测 **12/12**、8 路 `prefix/leaks=0` 隔离、`prefix64k` 独立 `cache_salt` 冷热验证 | 同上 |
| **L3** | `perf` | **669 请求 / 74 项指标**：8K/32K/128K 纯冷 Prefill（原始 token IDs）、32K/128K 独立 `cache_salt` 冷热 TTFT、`project-8k` / `local-code` / `local-prose` × `C1/C4/C16/C32` 共同解码窗吞吐 + TPOT P50/P95/P99 + MTP 接受率、`mixed20` 20 路异构混压 | 同上 |
| **L4** | `compare` | 离线横向对比（相对 `v2.4.1-official-v2`、`v2.6-official-pr1203`、`v2.7-official` 或任意历史报告）：吞吐退化 `>2% WARN / >5% FAIL`，时延劣化 `>5% WARN / >10% FAIL`，自动透传原报告 `WARN`/`FAIL` | 同上 |

- **无审轨（MOSS-AI，可选，接棒已退役的 MoonMath）**：在 MOSS 权重上跑 **L0 `smoke`** + **`uncensored` 62 题**（74 轮，覆盖 A–F 六桶含 E01–E10 严格格式校验与 F 桶思考链校验）+ [`uncensored_review.py`](../tools/eval_v2/uncensored_review.py) 离线双候选匿名盲审，并可按需补测固定 3 负载 C1 单流基准（源集群 `v2.7.0` MOSS 实测 **`79.038 tok/s`**，无审抽检 **9/9 PASS 0 截断**）。

### 60.0.2 Fail-Fast 快筛纪律（绝不刷分洗白）

1. **严格顺序阻断**：前一层出现硬 `FAIL (2)` 立即停测并封存原始报告，**不继续跑后续重负载层**（省去数小时无效测试时间）；
2. **全层隐形硬红线**：每层起止前后自动核对四机身份、7 项 `clamp_*` 增量必须全为 **`0`**、请求接纳与完成计数严格闭合、四机 `Xid / OOM / Swap / ringTimeout / CRC / PCS / link_down` 必须全为 **`0`**；
3. **保留单口 FEC `WARN (10)`**：物理层 FEC `rx_err_lane_*` 偶发 `+1`（且 CRC/PCS/掉链全 `0`）会原生标为 `WARN (10)`，**原样保留供人工审阅，不篡改退出码**；
4. **单写入者守卫**：采集前自动检查本机无其他控制/压测进程，防止并发污染。

### 60.0.3 Eval v2 常用命令

```bash
# 先验证离线单元测试与冻结夹具 SHA256（无需集群在线）
python3 -B -m unittest discover -s tools/eval_v2/tests -v

# 在线执行框架轨 L0 -> L1 -> L2 -> L3（Official）
python3 -B tools/eval_v2/run_eval.py smoke      --weight official --tag my-v27-l0
python3 -B tools/eval_v2/run_eval.py quality    --weight official --tag my-v27-l1
python3 -B tools/eval_v2/run_eval.py agent-soak --weight official --tag my-v27-l2
python3 -B tools/eval_v2/run_eval.py perf       --weight official --tag my-v27-l3

# 离线 L4 对比（对比仓内冻结 v2.4.1 / v2.6 / v2.7 参考归档或本站实跑报告）
python3 -B tools/eval_v2/run_eval.py compare v2.6-official-pr1203 v2.7-official --tag ref-v26-v27

# 可选无审轨（MOSS-AI）
python3 -B tools/eval_v2/run_eval.py smoke      --weight moss --tag my-moss-l0
python3 -B tools/eval_v2/run_eval.py uncensored --weight moss --tag my-moss-u62 --concurrency 2
```

### 60.0.4 sparkDash 社区对榜工具与「冷/热缓存预热」避坑

[`tools/sparkdash/`](../tools/sparkdash/sparkdash_bench.py) 封装了面向 Official 权重的社区 **sparkDash 五阶段标准跑法**（16K–256K Prefill → Structured/Code/Prose `C1–C32` Decode → Default-6 `C16` Quality 共 1,238 题），全程自动校验四机状态、闭合请求/Engram 计数并对输出脱敏落盘（离线单测：`python3 -B -m unittest tools/sparkdash/test_sparkdash.py -v`）：

```bash
# 前提：在 site/site.env 配置 SPARKDASH_URL（及鉴权环境变量 SPARKDASH_TOKEN）
python3 -B tools/sparkdash/sparkdash_bench.py run     --tag my-v26-sd --label my-v26-sd --until 2026-12-20T12:00:00+08:00
python3 -B tools/sparkdash/sparkdash_bench.py summary tools/sparkdash/out/my-v26-sd
python3 -B tools/sparkdash/sparkdash_bench.py compare <baseline_dir> tools/sparkdash/out/my-v26-sd
```

> **重要避坑（冷/热缓存口径陷阱）**：
> - sparkDash Decode 在并发从 `1 → 2 → 4 → 8 → 16 → 32` 逐档翻倍时复用固定提示词模板。如果参照基线跑在**已预热缓存**（`C1–C16` 全 100% 命中、0 冷流），而新实例跑在**全新空白隔离缓存**，新实例在 `C2–C32` 每档恰好有 **`C/2` 路首次冷启**（必须串行经过约 120–140 ms 的 `terminal_prefill512`），在 400-token 短解码窗内会直接拉低表观吞吐 6–24% 并拉高平均 TTFT！
> - **正确做法**：① 跨实例对比 sparkDash Decode 前，务必核对每档逐流 `cachedTokens`（或先用同并发跑一轮预热）；② 始终将 sparkDash 定位为**社区横向参考**（参考摘要见 [`tools/sparkdash/baselines/v2.7-official/SUMMARY.md`](../tools/sparkdash/baselines/v2.7-official/SUMMARY.md) 与 [`v2.6-official-pr1203/SUMMARY.md`](../tools/sparkdash/baselines/v2.6-official-pr1203/SUMMARY.md)），正式工程裁决以同口径全预热的 **Eval v2 L1–L4** 为准。

---

## 60.1 验收总览：三层判定链

| 层 | 跑什么 | 判什么 | 何时用 | 明确不作什么 |
|---|---|---|---|---|
| **E0 身份** | health 200 + `/v1/models` + 四秩二进制 SHA + KV 计数 | 与 `config/recipe.env` 锚一致（`UPSTREAM_MAIN_SHA` / `RUNTIME_SHA256` / `PACKAGE_NAME` / `PACKAGE_PRIMARY_SHA256` / `BOOT_SHA256`） | 每次起服后 | 不替代任何质量门；通信正常 ≠ 模型就绪 |
| **短验** | golden 300 + qeval 75 + eqgate v1 18 + needle 600k | 对照 `quality_gates.golden_v11.screen_min`（290）、qeval 同分带、needle PASS | 换 boot 参数、换组、日常回归 | **不作 ALIGNED、不作 promotion**（源集群冻结收口明确限制） |
| **完整 P1** | `tools/gate/run-gate-v2.sh` 五步 + golden/canary + 扩展项 | 退出码 0=ALIGNED / 1=NOT-ALIGNED / 2=INPUT_INVALID / 3=UNSTABLE | runtime 或包变更的晋升窗 | 预注册判据跑完不改；gate rc=1 为终局，不重测翻盘 |
| **P1-v2 复合** | 完整 P1 全部子门 rc=0 **且** eqgate v2 PASS | `quality_gates.p1_v2.gate` = "gate 全子门 rc=0 + eqgate v2 PASS ⇒ P1-v2 PASS" | 晋升判据（用户 2026-11-06 接受，P1-v2 = PASS） | 原 P1 v1 逐字判定的 NOT-ALIGNED **原样保留为历史**，不覆盖不改写 |

要点：

- **短验通过 ≠ 完整质量门通过**。源集群 2026-11-06 冻结收口原话限制："短验通过不等于完整质量门通过；不得用本收口作 ALIGNED、非劣或 promotion 证据。"
- 逐字 eqgate v1 的 16/18→17/18 波动不是退化信号（见 60.2 eqgate 节）；**不要**因为 v1 逐字门翻面而回滚或重测。
- 验收顺序：E0 → 短验 → 性能门（配对）→ 完整 P1 + eqgate v2 → 浸泡。质量门不过不进性能测量（不烧矩阵时间）。

---

## 60.2 质量门逐件

### 60.2.1 qeval 75 题

- **是什么**：75 题自动评分集（code 25 / reason 16 / math 14 / json 8 / format 7 / prose 5），题集与 checker vendored 于 `tools/gate/qeval_tasks.py`（MIT，knapcio），无 LLM 判分，分数可复现。并发 1。
- **判定**：逐题 pass/fail 一致率 ≥ `quality_gates.qeval.min_agree_rate`（0.933）**且**通过数差 ≤ `quality_gates.qeval.max_abs_delta_vs_official`（2）。
- **参考读数**：官方云 71/75；本地短验 71/75、完整 P1 72/75。失败集允许 1 题级漂移（官方挂 `code_interval_intersect`/`json_count`/`json_escape`/`math_m9`；本地曾挂 `code_word_wrap` 换掉 `json_count`）——align 输出会打印"失败集合不同"作**注意**项，不构成硬门失败。
- **用法**：由 run-gate-v2 第 1 步自动执行；手动跑：

```bash
python3 tools/gate/qeval_runner.py --key-file /dev/null --out-dir <runs目录> \
  run <label> --url "$TP4F_API_URL/v1/chat/completions" --concurrency 1
```

- **坑**：`--url` 必须带 `/v1/chat/completions` 端点路径（缺端点会被 preflight 判 TRANSPORT 拒绝出分）；`--key-file`/`--key-var` 是**顶层**参数，放在 `run` 子命令之后会 `unrecognized arguments` 退出 2。401/403 判 AUTH 拒绝出分——**量具不得在鉴权失败时沉默地打印全 FAIL 数字**。

### 60.2.2 golden v1.1（300）与 canary（50）

- **是什么**：源集群自建金集（[`evals/golden/golden-v1.1.jsonl`](../evals/golden/golden-v1.1.jsonl)，public 200 / private 100）+ 50 条金丝雀快筛（[`evals/golden/canary.jsonl`](../evals/golden/canary.jsonl)）。来源与许可见 [`evals/PROVENANCE.md`](../evals/PROVENANCE.md)。
- **判定**：golden ≥ `quality_gates.golden_v11.full_gate_min`（290）/300；canary ≥ `quality_gates.golden_v11.canary_min`（48）/50。
- **参考读数**：短验 294/300；完整 P1 窗 292/300、canary 49/50。290–296 区间内波动集中在 json 长度 / no-number 脆弱族（其中 `json_count`、`json_escape` 官方基线同样失败）。
- **工具**：`tools/gate/golden/run_golden.py`（跑题）+ `tools/gate/golden/score_golden.py`（rubric 判分）。

### 60.2.3 eqgate：为什么从 v1 逐字门走到 v2 语义门

**v1（逐字门，`tools/gate/eqgate.py` + `tools/gate/golden-kernel-crossboot-18.json`）**：非思考 / temp=0 / top_k=1 / 固定 seed 的高置信 prompt，capture 时 N 次自对照逐字一致者入黄金集，verify 与黄金集逐字比对（全文 + completion_tokens）。判定记 `quality_gates.eqgate_v1.gate`（18/18 逐字，json_sq10 围栏偏差已登记为例外）。

**跨靴不可复现的实证**（源集群复盘工单）：同一冻结基座 6 双靴里 5 题出现**表现层翻面**——`st_hex32` 补零（`0 1 2` vs `00 01 02`）、`code_rev_sig` 行尾分号、`st_colors` 大小写（`Red, Orange` vs `Red, orange`）、`st_pow2` 起点歧义、`json_sq10` 是否带 JSON 代码围栏（三反引号 json 标记）；同一靴内 5 次连跑全部逐字稳定；**官方云 API 同题也翻**（`st_pow2` 5 次内 2 变体、`st_colors` 3 变体）。结论：**逐字相等不是该模型跨靴的物理量**，v1 逐字 18/18 门测的是表现层自由度，不是质量。

**v2（语义门，`tools/gate/eqgate_v2.py`）**：同样的 20 条 prompt，比较语义而非字节：

| 题族 | 归一化 | 仍全验 |
|---|---|---|
| 列表题 | 按请求分隔符解析：词 casefold、整数、hex/binary 按值、字母 | 值与顺序 |
| JSON 题 | 剥离可选 JSON 代码围栏（三反引号 json 标记）后 `json.loads` | 对象结构 |
| 代码签名 | 空白归一化、忽略行尾分号 | 签名内容 |
| 其余 | 逐字 | — |

- **复现性反而加严**：capture 要求 20/20 题在 N=3 次内语义稳定（`quality_gates.eqgate_v2.capture_required`）；verify 连续跑 3 次、3/3 全过才 PASS（`quality_gates.eqgate_v2.verify_required`）。
- **状态**：已由用户 2026-11-06 接受为晋升判据（`quality_gates.eqgate_v2.status`）。源集群实测：capture 20/20，三双靴 × 3 次 verify = 9/9（180 项次全语义一致）。
- **本仓用法**：

```bash
# capture：新基座 / 提示词变更后必须重新 capture，不得复用旧 golden
python3 tools/gate/eqgate_v2.py capture <label> --endpoint "$TP4F_API_URL"
# verify：连续 3 次全部 20 项语义一致才 PASS
python3 tools/gate/eqgate_v2.py verify <label> --golden "$TP4F_GOLDEN_DIR/golden-eqgate-v2-<label>.json" --verify-runs 3
```

- **纪律**：capture 出现语义不稳定项 → 先修提示词再重 capture，**不允许把语义不稳定项登记为 golden**；`st_pow2` 提示词已消歧（"from 2^0 through 2^12 inclusive"），改动任何 prompt 都要走新 label。

### 60.2.4 needle 600k（长上下文 + tokenizer 指纹）

- **是什么**：600,000 目标 token 的含针检索（R1 形，针埋深度 0.5，含 8 位十六进制魔码，random filler 防 Engram 行缓存假命中）。工具 `tools/gate/needle_local.py`。
- **判定**：`quality_gates.needle_600k.gate` = 双方 PASS **且** `prompt_tokens` 严格相等；期望值 `quality_gates.needle_600k.expected_prompt_tokens` = 394,714。
- **为什么钉 token 数**：prompt_tokens 是 **tokenizer 一致性指纹**——同 prompt 两边 token 数相等 ≈ tokenizer/模板逐位一致。这也是排障信号（见 docs/70）。
- **用法**（由 run-gate-v2 第 4 步执行；必须关思维链、钉死 seed）：

```bash
python3 tools/gate/needle_local.py --base "$TP4F_API_URL" --model deepseek-v4.1-flash \
  --form r1 --sizes 600000 --depth 0.5 --seed needle-20261030 \
  --json-out <runs目录>/needle600k-<label>.json
```

- **参考读数**：官方云与本地均 PASS、均 394,714（2026-10-30 首建至今未变）。

### 60.2.5 GSM8K（配对主跑 + 重复臂）

- **是什么**：GSM8K test 集 500 题，8-shot CoT、temp 0.6、max_tokens 1024、并发 1；marker（`####` 答案标记）与 content（文末数字）双口径。工具 `tools/gate/gsm8k_runner.py`。
- **判定**：`quality_gates.gsm8k.method` = 逐题配对 McNemar 精确检验（对官方基线）+ 强制同版本重复臂作当次零分布自检。**注意**：500 题对 δ=2pp 非劣判定的功效不足（见 60.3），结论是"无显著差异"而非严格等价证明。
- **参考读数**：官方 marker 0.962 / content 0.944（`quality_gates.gsm8k.official_baseline`）；本地完整 P1 marker 479 vs 官方 481，McNemar p=0.82，重复臂 p=0.56。
- **数据**：`$TP4F_GSM8K_DATA`（site.env 必填；获取方式见 [`evals/PROVENANCE.md`](../evals/PROVENANCE.md)，数据不入库）。

### 60.2.5.1 `tool_gate.py` 工具调用与 `ToolChoice::Named` 严格门（v2.0.0 新增）

- **是什么**：[`tools/gate/tool_gate.py`](../tools/gate/tool_gate.py) 覆盖 20 个真实 Agent 工具调用场景（单/并行 `auto`、10 工具目录选择、嵌套/数组/枚举/整型/布尔 schema、shell/文件操作、多轮 tool result 续写、`required`/`named`/`none`、`finish_reason="stop"` 对照），默认在显式温度 `T=0.0` 与 `T=0.3` 各跑一遍。
- **硬判定**：零脱轨（`derailment_count == 0`：无漏调、无非法 JSON 参数、无必填键缺失、无重复调用、无原始 DSML 标签泄漏、无非预期 `finish_reason`），且 `mode_named` 强制指定函数调用必须命中（直接检验 `patches/v2/02-tool-choice-named.patch`）。
- **用法**（由 `run-gate-v2.sh` 第 6/6 步自动运行；单独运行）：

```bash
python3 tools/gate/tool_gate.py --base "$TP4F_API_URL/v1" --models deepseek-v4.1-flash --temperatures 0.0,0.3
```

### 60.2.6 本仓工具用法：run-gate-v2.sh 六步（含 `tool_gate`）

[`tools/gate/run-gate-v2.sh`](../tools/gate/run-gate-v2.sh) 串联全部门（退出码契约 0/1/2/3 为不可变区，见 AGENTS.md 铁律 3）：

```bash
source tools/lib/site.sh          # 加载站点配置；占位符未替换会 fail-closed
bash tools/gate/run-gate-v2.sh <label>          # label 须全新；产物落 $TP4F_RUNS_DIR/gate/<label>/
# 或指定黄金集：
bash tools/gate/run-gate-v2.sh <label> --golden "$TP4F_GOLDEN_DIR/golden-crossboot.json"
```

| 步 | 内容 | 工具 |
|---|---|---|
| 前置 | 并发测量进程守卫（pgrep 命中即退出 3）→ 黄金集离线校验（无效即退出 2，不发请求）→ health 必须 HTTP 200 且 `status=ok` | pgrep + `tools/gate/eqgate.py validate` + curl |
| 1/6 | qeval 75 | `tools/gate/qeval_runner.py` |
| 2/6 | GSM8K 主跑 n500（8-shot / temp0.6 / mt1024 / c1） | `tools/gate/gsm8k_runner.py` |
| 3/6 | GSM8K 重复臂（同配置第二遍，零分布） | 同上 |
| 4/6 | needle 600k（R1 形，关思维链，钉 seed） | `tools/gate/needle_local.py` |
| 5/6 | eqgate v1 逐字黄金门 verify | `tools/gate/eqgate.py verify` |
| 6/6 | `tool_gate` 工具调用与 `ToolChoice::Named` 严格门（20 场景 × T=0.0/0.3） | `tools/gate/tool_gate.py` |
| 收尾 | 对齐判定（配对 McNemar + 重复臂零分布） | `tools/gate/align.py` |

- 黄金集缺省取 `$TP4F_GOLDEN_DIR/golden-crossboot.json`（capture 产物）；仓库自带的 `tools/gate/golden-kernel-crossboot-18.json` 是源集群 capture 的参考件。旧数据有 `ct=null` 或缺 finish 的**必须另窗重新 capture，不得补造**（脚本内注释原文纪律）。
- 全部执行硬门与 align 都必须 rc=0 才判 ALIGNED；任一子门 2 → INPUT_INVALID，任一子门 3 → UNSTABLE。

### 60.2.7 官方基线三件套与刷新规则

- **是什么**：`tools/gate/baseline/` 下三个**冻结的官方云 API 实测结果**：
  - `qeval-official.json`（71/75，失败集 4 题与本地同分同失败）
  - `gsm8k-official.raw.jsonl`（500 题逐题，marker 0.962 / content 0.944）
  - `needle600k-official.json`（PASS，prompt_tokens 394,714）
- **来源**：2026-10-30 对 `api.deepseek.com` 模型 `deepseek-flash`（自报 context 1,048,576）的实测冻结。这是对官方 API 的**测量产物**（非官方内容再分发），许可见 docs/90 §A。
- **凭据纪律**：官方 API key 一律从站点凭据**文件**读取——不打印、不落盘日志、**不进 argv**。
- **刷新规则**（三条件任一即刷新）：
  1. 官方侧模型换代（`/models` 的 id 或 context_window 变了）；
  2. 题集或量具口径变更；
  3. 距上次刷新超过约一个季度。
- 刷新方式：用官方侧量具（与本地量具的三处适配——thinking 参数形态、needle 鉴权头——见源工单 20261030-official-api）重跑一遍覆盖 `tools/gate/baseline/`，并在工单文档追加刷新记录行（首建：2026-10-30）。**本仓只附带基线结果，不附带官方侧量具副本。**

---

## 60.3 对齐判定：align.py v2（配对 McNemar）

[`tools/gate/align.py`](../tools/gate/align.py) 拿一次本地测量与 `tools/gate/baseline/` 逐题比对，输出判定与退出码。

**v2 判据**（脚本内 `THRESH` 为可执行真值）：

| 门 | 判据 | 出处 |
|---|---|---|
| GSM8K 主判 | 逐题配对 McNemar（精确二项双侧），p ≥ `gsm8k_p_alpha`（0.05） | 脚本 `THRESH["gsm8k_p_alpha"]` |
| GSM8K 辅判 | 逐题一致率 ≥ `gsm8k_min_agree`（0.930）——防"整体漂移但两侧恰好对称"的病态解 | `THRESH["gsm8k_min_agree"]` |
| GSM8K 重复臂 | 主跑 vs 重复臂的配对 p 必须 ≥ 0.05，否则当天测量系统不稳定 → **UNSTABLE**（退出 3） | 同上 |
| qeval | 一致率 ≥ 0.933 且 \|Δpass\| ≤ 2 | `quality_gates.qeval.*` |
| needle | 双方 PASS + prompt_tokens 相等 + seed/form/magic 一致 | `quality_gates.needle_600k.gate` |

**为什么废弃 v1 的「marker 总数差 |Δ|≤3」**（失效证据，写进 align.py 头注释）：

- 同一版本两次跑：474/480（Δ−7 判 FAIL / Δ−1 判 PASS）；另一版本隔一天 486/476（一次 ALIGNED 一次 NOT-ALIGNED）。
- 「|Δ|≤3」是 **0.6σ 门限，误杀率 >50%**——它测的是抽样运气，不是质量。这是 GSM8K 判定失准的根因（详见 docs/70）。
- **统计语义要诚实**：McNemar p≥0.05 只说明"与官方基线无显著差异"，**`p≥0.05 ≠ 等价`**。严格非劣需要 TOST 预注册 δ=2pp，且在 discordant≈8% 时需要 n≈1570/臂——500 题功效不足（`quality_gates.gsm8k.method` 括号注明"500 题已知功效不足"）。当前判定链的定位：v2 McNemar 修掉的是 v1 的**误杀**（假 NOT-ALIGNED），不是严格非劣证明。小样本（如 n=200 筛测）噪声带实测能覆盖 −2.5pp（源集群 W1b：主测 marker −2.5pp 触发 screen fail，同配置重复臂 −1.0pp PASS——样本波动不是模型回退）。

退出码：0=ALIGNED、1=NOT-ALIGNED、2=INPUT_INVALID（基线/答卷结构不符）、3=UNSTABLE（重复臂自检失败）。

---

## 60.4 性能门

### 60.4.1 decode 冻结矩阵（主力量具）

[`tools/perf/matrix_client.py`](../tools/perf/matrix_client.py)：c1–c16 × {prose, code} 突发 decode + prefill 阶梯，一次突发同时抓 `/metrics` 前后差值。

- **口径（不得改，与 sd_bench 合同一致）**：DE `agg = Σ(completion−1) / (max(t_last) − min(t_first))`，每档取 runs 次中位；PR `tok/s = usage.prompt_tokens / (t_first − t_req)`，每档 fresh salt。计时走 **readline 逐行**（SSE 首帧语义，见 60.5）。
- **前提**：`TP4F_SD_BENCH` 必须指向 `sd_bench_v019.py`（DE/PR 提示词与口径基准；**缺失即拒绝启动**，获取见 docs/90 §C1）。
- **源集群冻结协议**：code/prose × c1–c4 × 思考/非思考 × 3 rep = **48 观测 / 152 请求，cap 400，seed 20261102**；靴龄 ≥480s 才开测。

```bash
source tools/lib/site.sh
export TP4F_SD_BENCH=/abs/path/sd_bench_v019.py     # 缺失即 SystemExit
python3 tools/perf/matrix_client.py --label <label> --url "$TP4F_API_URL" \
  --runs 3 --conc 1,2,4 --kinds prose,code --pr 8192,32768,65536 --pr-runs 2
python3 tools/perf/matrix_client.py --label <label>-th --url "$TP4F_API_URL" --think ...   # 思考格另跑
```

- 输出 `$TP4F_RUNS_DIR/<label>/matrix.json`（每格 median/min/max + 投机计数器差值）。label 目录必须全新（已存在会 `FileExistsError`，这是防覆盖设计，不是故障）。
- **内建守卫**：突发前 `flare_active_requests ≠ 0` → BUSY；突发后 admissions ≠ 并发数 → **CONTAMINATED**（有别的请求混入测量窗，读数作废——源集群真实抓到过浸泡探针混入，见 60.8）。
- **判定锚**（键名）：`perf_gates.decode_c1_tok_s`（code 127.89 / prose 76.99）、`perf_gates.decode_c2_c4`（prose [109.02, 158.26]、code [164.48, 229.80]）、`perf_gates.c1_geo`（86.5，c1 四格几何平均）、`perf_gates.prefill_tok_s`（8K/32K/64K/128K = 4679.4/4666.7/4629.7/4394.3）。

### 60.4.2 c8 持续解码（厂商 README 口径）⚠️

- **口径**：厂商工具 `llm_decode_bench --skip-prefill --duration 30 --max-tokens 8192`，报告 C=8 聚合 tok/s。
- **源集群对照读数**：8K ctx 210.0 / 32K 218.0 / 128K 214.5（README 区间 216–223）。
- **本仓状态**：该工具**未收录**（docs/90 §C1 待获取）；上表数字来自源集群 HF-官方部署对比窗（2026-11-06），仅作你站复测时的对照带。注意该工具服务端 prefill 校验不识别 Flare 指标名，读数均为客户端 `usage.prompt_tokens / TTFT` 口径。
- 短请求混合口径（8×256 之类，含 TTFT）**不是** c8 口径，不要混排。

### 60.4.3 pr64k 冷前缀（cached_tokens 纪律）

判定键 `perf_gates.pr64k_rule`：

- 首请求 `cached_tokens == 0`（容忍 1 = BOS）且 `counter_usage_delta_tokens == 0`（服务端计数器确认零前缀命中）；
- 冷样本 **≥3 次取中位**；
- **必须先做 first-64K 预热**再测各档冷样本（first-request 64K 冷首请求单独记一格）。

**教训**（源集群实测）：无预热协议曾制造 prefill **假差异 6–21%**——HF 官方腿跑了 first-64K 预热、候选旧基线没跑，"官方 prefill 高 6–21%"的结论作废，同协议补跑后两腿持平（差 0.7–1.2%）。复刻集群对比任何两条腿，先核对预热协议逐字一致。

### 60.4.4 TTFT（多消息 8K 探针）

- **口径**：system ~30k 字符 + assistant 短应答 + user 短尾的多消息结构，每个 rep 换 nonce 防前缀缓存命中，流式测首帧延迟。
- **源集群参考**：S0 候选 1.628 s、HF 官方部署 1.761 s（8K 多消息）。探针脚本本仓未收录（源工单 20261104-upstream-baseline），口径如上，自建时保持同形。

### 60.4.5 接受率探针（机理变量，不是门）

接受率 `accepted/offered`（来自 `flare_speculative_accepted_drafts_total / flare_speculative_offered_drafts_total` 计数器差值）是 decode 吞吐的**直接机理变量**：matrix_client 每行还记录 `tokens_per_round`、`gpu_ms_per_round`、`gpu_share`，用于把吞吐变化拆成"每步接受多少"与"每步花多久"。

- S0 参考带（源集群 2026-11-05 基线标定）：code c1 非思考 0.959 / 思考 0.373；prose c1 非思考 0.437 / 思考 0.352；c4 非思考 code 0.858 / prose 0.553。
- 用法：单格吞吐变化先看接受率有没有漂移——接受长度变了就不是"引擎变快/变慢"，归因要在 draft/验证层做（防误判，见 docs/70 性能类）。

---

## 60.5 量具纪律清单（五条，违一条判读作废）

1. **同时段配对**：热漂移靴间 ±5%、单格 ±9%（`perf_gates.bench_protocol.pairing`）；跨窗不判回退/收益。历史极端：同格连跑三次极差可达 **52%**——绝对值跨时段比较没有意义。
2. **≥3 次取中位 + 记录极差**（`perf_gates.bench_protocol.runs_per_cell`）：单次读数不可判；极差必须落在记录带内，超出先查污染。
3. **readline 逐行计时**（`perf_gates.bench_protocol.timing`）：SSE 计时必须逐行 readline；`iter_lines` 大块读取会延迟首帧——两种读法**互不可比**，跨量具对读前先核读取方式。
4. **量具独占窗**（`perf_gates.bench_protocol.exclusive_window`）：停 autoheal、**停 soak-logger**（60.8 的 CONTAMINATED 事故）、唯一测量进程（run-gate 有 pgrep 守卫，matrix_client 有 admissions 守卫）；开测前温度 <55°C。
5. **prefill 语料口径必须声明**：repeated filler 把 prefill 抬 **1.36–1.45×**（8K 1.45× / 32K 1.36×，同靴同窗实测）；档案值 5,129 tok/s 是 repeated 口径，真实文本口径 3,789。**所有 prefill 数字必须标注语料口径**，跨口径对读一律无效（matrix_client 的 PR 档用 random-filler + fresh salt，又是第三种口径——三者互不可比）。

---

## 60.6 采样契约（必读专节）

**这条契约决定你怎么发请求、怎么理解"temp 无效"。判据：全部实测 + 源码定位。**

- **机制**：`sampling_defaults` 在**导出时烘焙进 `model.safetensors`**（包元数据一线）。现役基座包（与 HF 官方 gb10 包逐项一致）只声明 `repetition_penalty [1.0, 1.1]` 一个 range；运行时对包契约**未声明 range 的采样参数，把客户端值静默 clamp 到 `[默认, 默认]`**——即 temperature→1.0、top_p→1.0、top_k→−1、min_p→0 全部无效；`seed` 无 range 概念、**原样生效**，包默认 seed=0 ⇒ **不带 seed 的重复请求逐字相同**（仅 repetition_penalty 可在 1.0–1.1 内调）。
- **上游定性**：这是**上游有意设计**（"Clamp request distribution parameters to those ranges; an absent range fixes the parameter at its declared default. Seed remains request-controlled."；#208 已随 main `972e28e4` 进入本部署基座包源），不是本集群缺陷；与官方云 API 的差异是两套服务栈的产品选择。
- **包代际注意（防旧账误导）**：**更早一代包**（`top_p [0.95,1.0]` range 尚在、#208 未入）里，客户端显式 `top_p<1` 会触发投机校验失败 → HTTP 500 `INVALID_SPECULATION`。现役基座包（#208 已入）**不再报 500**：top_p=0.5/0.9 实测 HTTP 200、输出与 top_p=1.0 同 seed 逐 token 恒等（被静默 clamp）。**诊断 500 INVALID_SPECULATION 时先核包代际**；若复刻链仍在旧包一代遇到此错，让客户端去掉 top_p 或传 1。
- **官方云相反**：每次随机（固定 seed 也不保证确定）、temperature 请求生效。
- **客户端要多样性：自备随机 seed**。这是唯一的多样性旋钮。
- **对历史口径的影响**：此前一切"temp 0 / temp 0.6"评测在本部署上实际都运行在 **T=1.0 + 固定 seed 0**（单靴内确定）——判据本身仍成立（官方对照时官方侧亦守其自身契约），但表述应更正为「默认采样契约（T=1 固定 seed）」；eqgate 跨靴翻面的机制解释（近均匀 token 随图/缓存路径漂移）与此相容。下文 60.2/60.4 各工具命令里的 temperature/top_p 参数按此理解：它们是**请求形态**（与服务端契约的交互面），不是实际生效的采样参数。
- **证据**：源工单 20261105-sampling-contract/CLOSEOUT.md（`flare inspect` 实测包契约 + 500 错误定位）、20261106-flare-ds-quality-perf-plan/reports/TOPP-PROBE-RECEIPT.md（两轮共 1,080 请求探针：top_p 0.5/0.9 与 1.0 同 seed 逐 token 恒等 40/40、20/20；temp 0.2 与 1.0 logprobs 逐位相同；同 seed 跨时间间隔逐字相同）。

---

## 60.7 成果基线表（源集群定版数字）

### 60.7.0 现役 `v2.7.0`（Hyperflare TP4 + `flashinfer#745/#794` + `recipes#743/#756` + `#1233/#1503` + MOSS-AI，2026-12-27 定版）

> **取数时间 2026-12-27**（`config/recipe.env`：三仓 `runtime@9e4db4ff` / `flashinfer@e0ef8e4d` / `recipes@e66db3c1`；二进制 `7913f521…`；Official `0755/0757` + 可选 MOSS `1112/1114`）。完整不可变收据见 [`releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json`](../releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json)。

| 类别 | 门 / 指标 | `v2.7.0` 实测 | 较上代（`v2.6.0`）与口径说明 |
|---|---|---|---|
| Eval v2 L0 | Official / MOSS 冷启 smoke | **PASS (`0`)** 10/10，视觉 3/3 | Official `prefix 8K` `981.54 → 30.98 ms`；MOSS 冷启 `821.43 → 9.74 ms`（`cache_salt` 修复生效） |
| Eval v2 L1 | Official `qeval` 75×2 / `GSM8K` 500×2 | **141/150**（Δ `+0.67%`, `p=1.0`） / **967/1000**（Δ `-0.60%`, `p=0.383`） | 合并双 PASS（`qeval` 超 `v2.6.0` `140/150`），0 云端调用，7 项 `clamp_*` 全 `+0`；原生单轮 `gsm8k/round2` 480/500 + FEC lane 标 `WARN (10)` 如实保留 |
| Eval v2 L2 | Official Agent 长程浸泡（43 项） | **43/43 功能全过**（32K–600K 针测 **12/12**，`prefix/leaks=0`，`lateMaxRepetition=0.0`） | `prefix64k` 冷 **`4,667.49 ms`**（较 `v2.6.0` **`-4.30%`**）→ 热 `53.73 ms`（仅 FEC lane +3 标 `WARN`） |
| Eval v2 L3 | 冷 Prefill 8K / 32K / 128K | **11,830.0 / 14,569.3 / 14,664.3 tok/s** | 较 `v2.6.0` **`+3.57% / +5.17% / +5.14%`**；冷前缀 TTFT 32K `2,502.9 ms` (`-3.46%`) / 128K `8,946.9 ms` (`-5.54%`) |
| Eval v2 L3 | 热前缀 TTFT 32K / 128K（原生裁决诚实附注） | 客户端 LAN `38.57 ms` / `36.00 ms`；**服务端 `7.09–11.73 ms` / node1 回环中位 `11.12 ms`** | 原生 L3 `FAIL (2)` **唯一**源自单样本 Windows `vEthernet` 短连接发 140 KB JSON 抖动（`send 12.3–13.5 ms`），不篡改原生裁决，RCA 已完整分离归因 |
| Eval v2 L3 | `project-8k` Decode C1 / C4 / C16 / C32 | **108.96 / 216.02 / 415.78 / 620.28 tok/s** | 较 `v2.6.0` **`+5.17% / +4.85% / +1.47% / +1.78%`**；TPOT P99 `9.42 / 19.65 / 40.46 / 55.27 ms` |
| Eval v2 L3 | `local-code` Decode C1 / C4 / C16 / C32 | **116.12 / 242.36 / 503.70 / 722.68 tok/s** | C4/C16/C32 较 `v2.6.0` **`+1.01% / +4.11% / +0.21%`**（C1 `-3.15%` 属 MTP 随机接受率波动 `3.08 vs 3.56`） |
| Eval v2 L3 | `local-prose` Decode C1 / C4 / C16 / C32 | **67.05 / 147.81 / 291.84 / 427.00 tok/s** | 全档较 `v2.6.0` **`+4.30% / +3.21% / +1.27% / +2.55%`**；MTP `2.3991` (`+1.28%`)；`mixed20` **`39.09 s`** (**`-4.12%`**) |
| sparkDash | Official 16K–256K Prefill & Default-6 Quality | Prefill **`15.01K / 15.29K / 15.80K / 15.94K / 15.86K` tok/s**；Default-6 **`97.4%`**（CI `96.5–98.1%`） | Prefill 较 `v2.6.0` **`+6.13% ~ +8.92%`**；质量 **`+0.6 pp`**（QA/Arith/Track 全 `100%`，1,446/1,446 零失败） |
| 盘缓压测 | 四机 `2G` 盘缓满容批量淘汰防崩溃压测 | **PASS**：峰值 `100.0%`、`7.60×` 换血、`5,291` 淘汰、`+231/250ms`、`3,561` `Retry(Budget)` + 24 路 NVMe 回载 | **`0` 报错 / `0` 断链 / `0` 损坏**，确认 `#1232` 炸服根治，安心统一 `100G` 盘缓 |
| 可选无审 | MOSS-AI 9/9 无审 & 3 负载 C1 几何均速 | **9/9 PASS（0 截断）**（`thinking=off 6/6 + on 3/3`）/ **`79.04 tok/s`** | 较 v2.6 MOSS（`75.48`）**`+4.71%`**（`zh 66.55 / prose 68.13 / code 108.90`） |
| 显存与 KV | 单卡常驻显存 / GPU KV / `hostKvPages` | **`102.94 GiB`**（`-0.86 GiB/卡`）/ Official 久跑 **`3.82M`** / MOSS 冷启 **`5.02M`** / **`0`** | `#756` 实省 `371.25 MiB/卡`；冷启较重启前 **`+38.56%`**，`24/24` 盘缓自动重载 |

---

### 60.7.1 历史参考：`v2.6.0`（Hyperflare TP4 + `#1203` 原生 BPE + `#1147` `disk 25GiB`，2026-12-20 定版）

> **取数时间 2026-12-20**（`config/recipe.env`：三仓 `runtime@e6ec8ebc` + `#1179/#1203` / `flashinfer@7519e887` 纯 main / `recipes@a0b713e2` 纯 main；二进制 `610445d2…`；Official `1150/1152` + 可选 MoonMath `2043/2045`）。完整不可变收据见 [`releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json`](../releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json)。

| 类别 | 门 / 指标 | `v2.6.0` 实测 | 相对变化 / 口径说明 |
|---|---|---|---|
| Eval v2 L0 | Official / MoonMath smoke | **PASS (`0`)** 10/10，视觉 3/3 | 重启后 Official 冷 `996.1 ms` → 热 `30.3 ms`；MoonMath 冷 `1,007.3 ms` → 热 `30.7 ms` |
| Eval v2 L1 | Official `qeval` 75×2 / `GSM8K` 500×2 | **140/150**（Δ `+0.00%`） / **969/1000**（Δ `-0.40%`, `p=0.629`） | **PASS (`0`)**，0 云端调用，**0 单轮 WARN**，7 项 `clamp_*` 全 `+0` |
| Eval v2 L2 | Official Agent 长程浸泡（43 项） | **43/43 功能全过**（600K 针测 **12/12**，`prefix/leaks=0`） | `prefix64k` 冷 `4,877.31 ms` → 热 **`27.84 ms`**（仅单口 FEC lane +1） |
| Eval v2 L3 | 冷 Prefill 8K / 32K / 128K | **11,422.3 / 13,853.3 / 13,947.0 tok/s** | 较 `v2.3.0` **`+14.55% / +11.71% / +9.43%`**；较 `v2.4.1` `+14.15% / +8.87% / +3.79%` |
| Eval v2 L3 | 热前缀 TTFT 32K / 128K（hitRate `1.0`） | **`17.50 ms` / `32.12 ms`** | 较 `v2.4.1` **`-38.54% / -42.88%`**（`#1203` 原生 BPE 激活） |
| Eval v2 L3 | `project-8k` Decode C1 / C4 / C16 / C32 | **103.60 / 206.02 / 409.74 / 609.43 tok/s** | 较 `v2.3.0` **`+4.07% / +3.32% / +7.24% / +5.58%`**；TPOT P99 `9.83 / 20.40 / 41.91 / 55.87 ms` |
| Eval v2 L3 | `local-code` Decode C1 / C4 / C16 / C32 | **119.91 / 239.93 / 483.80 / 721.17 tok/s** | `Code C4 = 239.93` 创历史新高（解锁 `flashinfer #547` 隔离） |
| Eval v2 L3 | `local-prose` Decode C1 / C4 / C16 / C32 | **64.29 / 143.22 / 288.17 / 416.39 tok/s** | MTP 接受率 `2.3688 tok/round`；`mixed20` **20/20 PASS (`40.76 s`)** |
| sparkDash | Official Default-6 质量总分 & Engram | **`96.8%`**（CI `95.8–97.6%`, 1,238/1,238, 0 错）/ **`74.65%`** 行命中 | 5/5 阶段退出 `0`（1,446/1,446）；QA/Arith/GSM8K Plat 均 `100%` |
| 可选无审 | MoonMath 6/6 无审 & 3 负载 C1 几何均速 | **6/6 PASS**（`hardRefusals=0`）/ **`78.474 tok/s`** | `zh 63.79` / `local-prose 65.16` / `local-code 116.28`（较 v2.5 `+3.48%`） |
| 资源状态 | 重启后 GPU KV / `hostKvPages` | Official **`3,801,088`** / MoonMath **`3,589,888`** / **`0`** | `#1147` `disk 25GiB (1/2 tables RAM + scales)` + 80 张投机图，底线 `>= 3.00M` |

---

### 60.7.2 历史参考：`v2.0.0`（Hyperflare TP4 初代，2026-12-08 定版）

> **取数时间 2026-12-08**（`config/recipe.env`：三仓 `60f01cb2` / `36048656` / `e7b4549d` + `patches/v2/` + 核心 `gb10-tp4-202612080912`）。完整证据见 [`releases/archive/2026-12-08-v2-hyperflare-tp4/`](../releases/archive/2026-12-08-v2-hyperflare-tp4/receipt.json)。

| 类别 | 门 / 指标 | `v2.0.0` 实测 | 说明 |
|---|---|---|---|
| 质量 | `qeval` 75 题 | **72 / 75** | 与官方基线（71/75）一致率 **98.7%** |
| 质量 | `GSM8K ×2`（n500） | **95.2% / 95.0%**（0 错误） | McNemar `p=0.3593/0.3075`，复跑 `p=1.0000` |
| 质量 | `needle 600k` | **PASS（33.14 s）** | `prompt_tokens = 394,714`（逐位一致） |
| 质量 | `eqgate_v2 ×3` | **20/20 × 3（100.0%）** | 三轮全语义一致 |
| 质量 | `tool_gate`（20 场景 × 2 温度） | **20/20 @ T=0.0 & T=0.3** | 零脱轨，含 `ToolChoice::Named` |
| 性能 | 冷 Prefill 2K / 8K / 32K / 64K / 128K | **6,421.7 / 9,968.5 / 12,003.9 / 12,095.6 / 12,010.2 tok/s** | 8K/32K/128K 均达成对官方基准 `stable_gain: true` |
| 性能 | `project-8k` Decode C1 / C4 / C16 / C32 | **102.24 / 197.35 / 362.96 / 538.13 tok/s** | 4/4 全员 `stable_gain: true`（+5.9% 至 +37.2%） |
| 性能 | `local-code` C1 / C16；`local-prose` C1 / C16 | `112.27 / 441.79`；`59.38 / 271.68` tok/s | 14 项总几何均值 `0.991–0.999` |
| 资源 | 单卡 GPU KV 池 / 冷启动耗时 | `6.2 GiB`（`7,401,600` tok，1,752 槽）/ `43.4 s` | 含 `--memory-limit=-10GiB` + `22GiB` Engram + `100G` NVMe 盘缓 |

---

### 60.7.3 历史参考：`v1.0.0` / `v1.1.0`（2026-11-06/07 旧架构冻结基座）

> **取数时间 2026-11-06/07，旧单仓基座**（runtime `e2ee0ea4…` + 包 `gb10-tp4-202611051842` tier B）。保留作跨代对照。
> **⚠️ 用法**：这是源集群在其设备、其窗口的实测，**不是你站的承诺值**。复刻集群以同工具同口径的**自身首测建基线**；下表只用作"数量级/合理性对照带"（偏差 >±10% 先查协议再查环境）。

### 质量

| 门 | 源集群定版 | 阈值键 |
|---|---|---|
| golden v1.1 | 294/300（短验）；292/300（完整 P1 窗） | `quality_gates.golden_v11.full_gate_min`（290） |
| canary | 49/50 | `quality_gates.golden_v11.canary_min`（48） |
| qeval | 71/75（短验，同官方分）；72/75（P1 窗，一致率 98.7%） | `quality_gates.qeval.*` |
| eqgate v1（逐字 18） | 17/18（json_sq10 围栏例外）；P1 窗 16/18（st_pow2/st_colors） | `quality_gates.eqgate_v1.gate`（已知跨靴不可复现） |
| eqgate v2（语义 20） | capture 20/20；verify 3 靴 × 3 = **9/9** | `quality_gates.eqgate_v2.*` |
| needle 600k | PASS，prompt_tokens 394,714（与官方逐 token 相等） | `quality_gates.needle_600k.*` |
| GSM8K | marker 479 vs 官方 481，McNemar p=0.82；重复臂 p=0.56 | `quality_gates.gsm8k.*` |
| **P1-v2** | **PASS**（gate 全子门 rc=0 + eqgate v2 PASS；2026-11-06） | `quality_gates.p1_v2.*` |

### 性能

| 项 | 源集群定版 | 阈值键 |
|---|---|---|
| prefill 8K/32K/64K/128K（first-64K 预热后冷样本，中位） | 4679.4 / 4666.7 / 4629.7 / 4394.3 tok/s | `perf_gates.prefill_tok_s` |
| prefill S0 终值（W11 窗，fresh salt 冷前缀） | 8K 4659.9 / 32K 5014.9 / 64K 5078.5 / 128K 4932.9 | 同上（两窗差异见下方注） |
| decode c1（非思考） | code 127.89 / prose 76.99 tok/s | `perf_gates.decode_c1_tok_s` |
| decode c2–c4（非思考，区间端点） | prose 109.02→158.26；code 164.48→229.80 | `perf_gates.decode_c2_c4` |
| C1 四格几何平均 | **86.5** tok/s（W11 窗 5 次中位；与同窗稳态靴 86.78/86.84 差 −0.3%） | `perf_gates.c1_geo` |
| W11 decode 全矩阵（非思考/思考，5 次中位） | prose c1 74.86/68.20；code c1 125.91/86.98；c2 见收据；c4 prose 152.13/140.20、code 232.64/168.30 | 对照 `perf_gates.decode_c2_c4` |
| c8 持续解码（README 厂商工具） | 8K 210.0 / 32K 218.0 / 128K 214.5（README 区间 216–223） | （无键；仅对照） |
| pr64k 冷 PR | cached==0（容忍 1=BOS）+ counter==0，≥3 次中位 | `perf_gates.pr64k_rule` |
| TTFT 多消息 8K | 1.628 s | （无键；仅对照） |
| KV 池 | rank0 21,816,192 / peers ~21,029,760 tokens（64KiB 平台，node1 头节点内存限制 rank0） | `config/recipe.env` KV 注释 |

> **两窗 prefill 差异注**：`perf_gates.prefill_tok_s`（4679/4667/4630/4394，2026-11-06 白窗，first-64K 预热协议）与 W11 终值（4660/5015/5079/4933，同日夜窗，fresh-salt 协议）在 32K/64K/128K 档相差 +7.5%~+12.3%。源集群 W11 收据自己标注"归因未做、只记录、不据此宣称调优收益"。**复刻集群不要把这两组数字混在一个基线里用**；选一个协议（建议 first-64K 预热 + 冷样本 ≥3 中位，与 `perf_gates` 锚值同源）从头到尾用到底。

---

## 60.7.5 prefix-cache-disk 四门微套件（v1.1.0 特性验收）

> 可信级别：✅ 四门判定线与指标名为源集群 2026-11-08 收口口径；⚠️ 复刻方需以自身基线复跑。

启用 prefix-cache-disk（docs/50 §50.6.5）后的特性专项验收——四门全过才算特性生效。**判“无回退 >4%”** 是干扰门判定线（A/B 各 ≥3 靴、480s 预热）。

### G1 正确性
- qeval 25 题子集：对照已知失败集（源集群口径 24/25，与 S0 同失败集）
- needle 双跑（600K 两个 seed）：双 PASS
- 10 轮长对话：逐轮 health 200

### G2 落盘（指标名即 `/metrics` 键）
- `flare_host_cache_stored_total` 增长、`store_failed_total` = 0
- 记录目录出现 `<identity>-<fingerprint>/<consumed>-<digest>.ckpt` 结构
- **跨重启命中**：重启组后同 seed 重放 needle——
  - `flare_host_cache_hits_total` ≥ 1
  - `flare_host_cache_reused_tokens` 接近全上下文（源集群实测：394,714 tokens 恢复 / 墙钟 1s / fetch_failed=0）
- 源集群首日参考：85 条 / 1.6GB（limit 32GiB 用量 5%）

### G3 干扰（对无该旗标的基线）
- A/B 交替各 ≥3 靴、480s 预热；prefill 三档（8/32/64K）与 C1 判**无回退 >4%**
- 源集群收口：prefill 全持平；C1 四格几何 +3.55%（其中 code-nt +11.6% 经三靴分解为**基线侧靴间漂移，非本特性收益**——引用时不得写成特性收益）

### G4 稳定性
- 全窗 health 200、零异常 rank exit
- 记录目录 `du` 无失控膨胀（对照 limit）
- KV 代价登记：21,277,312 → 20,811,264（−1.8%，staging 常驻 ≈344 MB/机）——预期行为不是故障

### 状态备注
S1 已获批转正为生产配置；其 24h 浸泡（soak-20261108T1030）进行中，2026-11-09 10:52 达标后补正式声明——**验收时如实标注浸泡状态，勿写成已满 24h**。

## 60.8 浸泡 soak

- **工具**：[`tools/observe/soak_logger.sh`](../tools/observe/soak_logger.sh)（只读监测，不改服务）：

```bash
bash tools/observe/soak_logger.sh <label>     # 建议用 systemd --user 单元托管（Restart=on-failure + linger）
# 停止：touch "$TP4F_RUNS_DIR/soak/<label>/STOP"    # 脚本见到 STOP 文件即退
```

- **采样**：每 60s 写 `soak.csv`（health/active/KV/uptime/group）；每 5 分钟一次 8-token 非思考探针 + orbit 秩状态检查写 `probe.jsonl`；`owner.txt` 记 pid 与起止。
- **判定带**（源集群预注册）：KV 与起泡值比较，±10% 内视为稳定；health 每 60s 必须 200；探针 HTTP 200 且 content 非空；orbit 不得出现 "exited with status"；autoheal crontab 活跃行保持 0。
- **作废条件**：**任何服务重启/配置变更 → 本次浸泡作废，重新计时**（浸泡测的是"这一靴连续无事故时长"）；health 连续 3 次非 200 / 探针连续 2 次失败 / rank exit、device error、NaN 迹象 → 停止浸泡保留日志转诊断。
- **STOP 文件纪律（重要教训）**：logger 的 5 分钟探针就是一台"隐形并发客户端"。源集群 W10 窗实测事故：旧浸泡 logger 未停，探针恰好落入 c4 测量窗 → matrix 报 `CONTAMINATED admissions=5 want 4`。**实验窗/量具窗开窗第一步：显式停 soak-logger**；测完再按需重启并重新计时（重启即作废上一段）。
- **产物**：`$TP4F_RUNS_DIR/soak/<label>/{soak.csv, probe.jsonl, owner.txt}`；STOP 停止后在 `owner.txt` 追加 stop 行与 tick 数。
