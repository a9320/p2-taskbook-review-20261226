# 阿里云 Agent 攻防 · **P2 四 Agent 分析流水线（Mock 模型闭环）** 实施任务书 · 给 WorkBuddy · 2026-12-26

> **状态：草案 —— P2 未授权，本稿不得直接开工。** 生效需：① 用户明示「P2 启动」；② 建议先经 GPT 审本稿（尤其 §九 的裁定点）。GPT建议18（2026-12-26）原话：「P2 未授权，仍须另立任务书。」
> **前置**：P0 ACCEPTED（v0.3.0-R3.1）｜P1 ACCEPTED（GPT建议17）｜**P1-RISK-001 CLOSED（GPT建议18，2026-12-26）= 启动 P2 的前置安全门槛已过**。
> **依据**：`Overflow/agent-arena/docs/架构-v0.3.0-总体架构设计-修订稿R3-20261225.md`（下称 R3）+ `…-补充修订R3.1-20261225.md`（下称 R3.1；只替换 R3 的错误枚举 / 停止原因映射 / 不变量三处，其余 R3 原样有效）+ `…-修订稿R2-20261225.md` 的 §7.3–7.4、§10（R3 写「同 R2」处）；GPT建议13（P0 ACCEPTED；R-1～R-4 为 P2 验收点）、GPT建议17（F-1～F-8、`make_bound_tool` 快照语义）、GPT建议18。
> **一句话**：在 `Overflow/agent-arena/` 里把主项目的四 Agent 分析流水线搬进来，接上 P1 的确定性工具和 arena 的限流/预算/账本/证据，用 **Mock 模型**跑通「完整闭环 + 降级 + 出错 + 证据交接」。**零真实模型、零外网、零第三方依赖。**

---

## 〇、基线（开工前必读）

- 工作区现状（2026-12-26 15:30 实测）：agent-arena HEAD `ce9e4dd`，**未 commit**（porcelain 245 = 3 tracked-modified〔12-22/23 历史〕+ 242 untracked）。全量 **498 OK**（= v0 既有 392 + P1 106〔行为回归 58 + 边界 15 + quarantine 边界逃逸 33〕；skipped=1 = R4-4；expected failures=6）；`bash verify-arena.sh` PASS；旧 88 断言集 OK。
- 关键交付件 sha16：`agent/analysis/quarantine.py` `1fb2fd18c736f411`（RISK-001 修复后）｜`tests/test_quarantine_boundary_escape.py` `0168b7808b513bfb`｜`agent/analysis/tools/manifest.py`（5 工具 × 16 字段）。
- **建议开工前先 commit 当前终态**（P1 + RISK-001），使 P2 改动可单独审阅——是否 commit 由用户定。
- `arcanum-spark` master `a96626a` **只读**（搬运来源）；冻结 `docs/架构-v0.2.3e-20261223.md`（sha16 `fda791967c080dc9`）**不改**。
- 先读：R3 §0（五条硬边界）、§2（分层与依赖方向）、§3（完成状态/停止映射）、§4（接口契约）、§5（证据协议）、§7（目录与清单）、§8（降级）、§10（P2 验收）；R3.1 全文（A 错误枚举与处置 / B 停止原因跨层映射 / C 不变量 INV-1～INV-8）；R2 §7.3–7.4、§10 的 P2 行。
- 已知待办（不在本任务书范围、不要顺手改）：测试哨兵 `reports/.qa_verify_running` 残留（v0 测试框架，另立项）；`docs/迁移依赖闭包与来源清单-v0.3.0.md` 第 12 行 29→33 的文档同步（另行处理）。

## 一、目标与范围（仅此）

**做**（R2 §10 + R3 §10 的 P2 行）：

1. **契约** `contracts.py`：`AnalysisRequest` / `TaskInput` / `ConfigSnapshot`、`AnalysisResult` / `StageDetail`、`AnalysisError`（kind 唯一枚举 `input_limit|contract|internal|port_unavailable`，R3.1 A.1）、`ModelCallRequest` / `ModelResponse`、`SubmissionPayload`（信封 only）。
2. **端口** `ports.py`：`AnalysisEngine`、`ModelGatewayPort`、`ToolPort`、`RunContextPort`、`RunJournalPort`（只放 Protocol 定义；实现在适配层）。
3. **Mock 模型网关** `adapters/model_gateway.py`：确定性 `MockModel` + 三身份（`request_id` / `attempt` / `operation_id`）+ 每 attempt 一条账本 + 可注入故障（结构化输出非法、超时、429、响应丢失、额度耗尽、端口不可用）。
4. **阶段日志**（`AnalysisRunJournal`：`{data_dir}/analysis_runs/<run_id>/journal.jsonl`，append-only，write-ahead + fsync，`run_persisted` 是唯一完成标记）。
5. **证据桥** `evidence_bridge.py`：分析结果与阶段产物 → arena `EvidenceStore` 索引行（`operation_id = run_id:kind:local_key` 幂等；稳定 ID 规则照 R3 §5.5）。
6. **引擎与四 Agent**：`agents/{agent0,scout,verify,deepen,arbiter,report}.py`、`graph/pipeline.py`、`engine.py`（`CodeRiskGraphEngine`）、`redact.py`；流水线 Agent0 PITAX → quarantine → Scout → Verify（逐条拆分不可改）→ Deepen → Arbiter → Report。
7. **TaskRunner 接入**：`ARENA_ANALYSIS_MODE`（默认 `mock`，现有路径与断言不变）；新增 `engine` 分支，含 R3.1 A.2 的 T-11 / T-32 处置与 R3.1 B 的 `task.stop_reason` 映射。

**不做**（属 P3/P4 或永不）：真实模型、真实网关、真实赛事接入；K1 评测；官方协议适配；`SubmissionPayload` 的 body；R2 §7.4 不搬迁清单（`factory.py` 整体、laya gate、azure、memory、office、dashboard、cli、eval/scripts/data、skills、vuln-auto-scanner）；类别 2/3 工具与目录扫描；改主项目；改冻结文档。

## 二、允许新增 / 修改的文件（严格清单）

**新增**（R2 §7.1 + R3 §7.1；带 ★ 的是 ZCode 建议补充，GPT 可删）：

- `agent/analysis/`：`contracts.py`、`ports.py`、`engine.py`、`evidence_bridge.py`、`redact.py`、`graph/__init__.py`、`graph/pipeline.py`、`agents/__init__.py`、`agents/{agent0,scout,verify,deepen,arbiter,report}.py`
- `adapters/`：`model_gateway.py`、`analysis_journal.py`★（`RunJournalPort` 的 arena 侧实现——R3 §4.7 规定「外层实现/持有，经端口注入」）
- `tests/`：`test_analysis_contracts.py`、`test_analysis_engine_mock.py`、`test_evidence_bridge.py`、`test_architecture_imports.py`、`test_journal_resume.py`、`test_model_gateway_ledger.py`、`test_evidence_store_conflict.py`、`test_analysis_input_boundary.py`★、`test_task_runner_engine_mode.py`★
- `docs/P2-实施说明与依赖闭包-v0.3.0.md`（每个新增/搬运文件：来源 @ a96626a、源 sha16、改动原因、许可/署名、测试覆盖；格式沿用 P1 的闭包清单）
- `reports/p2-实施回执-<日期>.md`、`reports/p2-测试输出-<日期>.txt`

**允许修改（仅此两处；只能加，不能改既有行为）**：

- `agent/task_runner.py`：只加 `engine` 分支（入口在 T-07 进入 RUNNING 处，`ARENA_ANALYSIS_MODE=engine` 时调用 `AnalysisEngine.analyze`）及其所需的 T-11 / T-32、`task.stop_reason` 写入；`mock` 路径逐行不变。
- `agent/evidence_store.py`：只加内容冲突检测。现状是 `append(item)` 在 `(operation_id, kind)` 命中时直接返回既有行、不比对内容（F-1）。P2 要求：命中且内容哈希不同 → 抛 `EvidenceConflictError` 拒绝；完全相同 → 保持现有的幂等返回；既有调用方行为不变。

其余既有文件（含 `agent/budget.py`、`limiter.py`、`checkpoint.py`、`gates.py`、`retry_protocol.py`、`tool_registry.py`、`agent/analysis/tools/**`、`quarantine.py`、全部既有测试、`verify-arena.sh`）**不得改**；确需改 → 停手上报。

## 三、实现规则（照已批准设计，不自行发明）

### 3.1 分层与依赖方向（R3 §2.2，硬规则）

- `agent/analysis/**` 不得 import `agent.task_runner` / `gate` / `checkpoint` / `budget` / `limiter` / `clock` / `evidence_store`；只依赖 `contracts.py` 与注入端口。不得 import `codeark`，不得 import 模型/网络 SDK（`openai` / `strands` / `httpx` / `requests` 等）。
- `task_runner.py` 只依赖 `agent.analysis.contracts` + `AnalysisEngine` 协议；`adapters/*` 可依赖两边公开接口（单向）。
- `agent/analysis/**` 内不得有文件读写、网络、子进程（P1 边界测试的审计口径同样适用于 P2 新文件）。
- 引擎不碰 TaskRunner / Checkpoint / SubmitGate / ledger；不直接网络或模型 API；不决定提交；不写 EvidenceStore（只经 EvidenceBridge 与注入端口）。VerifyStage ≠ `RunState.VERIFYING`；FinalReport ≠ `SubmissionPayload`。

### 3.2 模型调用：只经 `ModelGatewayPort`（R3 §4.4）

- 三身份照 R3 的定义表：`request_id` = 逻辑调用身份（**不含 attempt**，重试不变）；`attempt` ≥ 1，重试 +1；`operation_id` = 每个 attempt 一条账本记录的身份。
- 账本每个 attempt：`REQUESTED` → `SUCCEEDED` / `FAILED` / `UNKNOWN` / `RATE_LIMITED` / `QUOTA_EXCEEDED`。`UNKNOWN` 标 `billing_state="possibly_billed"`，**不记零费用**；响应丢失抛 `ModelCallUnknownError`，**默认禁止自动重发**。
- 发出前查 `remaining_budget()`，不足则不发出；重试与退避由端口统一管理，引擎只看最终结果。模型调用经 arena 的 `ConcurrencyLimiter`（初始并发 1）与预算；用量以 arena 账本为准，`AnalysisResult.usage` 只是汇总。
- `MockModel` 必须**确定性**（同输入同输出），并能按阶段或 `request_id` 注入 §一.3 所列故障。

### 3.3 阶段日志与恢复（R3 §4.7）

- 事件集与字段照 R3 的事件表。`model_call_requested` 必须在请求离开进程**之前**、`tool_call_started` 必须在工具执行**之前**持久化并 fsync。
- 崩溃后：requested 无 settled = UNKNOWN，不重发；`tool_call_started` 无 completed = `interrupted_unknown`，默认不重放（仅 `side_effects="none"` 且 `idempotent=true` 的类别 1 工具允许同 `tool_call_id` 重放）。
- 阶段级 resume 支持但**默认关闭**（fail-closed）；新 `run_id` = 新的一次运行，可能产生新费用。

### 3.4 错误、停止与不变量（R3.1 A / B / C）

- `AnalysisError.kind` 只有 4 个合法值。处置照 A.2：`input_limit`、`contract` → T-32，**不重试**；`internal` → 默认允许 1 次新 run_id 重试，耗尽 → T-32；`port_unavailable` → 先走 T-11（释放 permit → 退避 → 重入闸重试，题状态保持 RUNNING），耗尽 → T-32。任何重试都不得重发 UNKNOWN 模型调用。
- 两套 stop 字段不得混用：`AnalysisResult.stop_reason` / `stop_detail` 只属于分析结果对象；`task.stop_reason` 只由 TaskRunner 在执行转移时按 B 表写入（10 个场景逐条实现；`platform_expired` → `task.stop_reason=platform_settled`，ledger 记 `expired`，两者分别保留）。
- INV-1～INV-8 是契约不变量：引擎产出的每个 `AnalysisResult` 都必须满足，含 INV-5（任何 degraded 必有 `reason`，且 `node_errors` 或 `degradation_notes` 有对应条目）。
- 提交资格：只有 `completion_state == "complete"` 才 eligible（R3 §3.3.3，无开关）；该判定在 VERIFYING 由 TaskRunner 做，引擎不参与；判定结果要作为 gate 决策写入 audit / checkpoint（F-4）。

### 3.5 工具与输入（R3 §4.5、§4.1.1）

- 只用 P1 已验收的类别 1 工具（进程内直调，输入仅 `TaskInput.files`）；每次调用记录 `tool_call_id`、`status`、`result_sha256`、`output_bytes`、`elapsed_ms`。
- **`make_bound_tool` 快照语义（本稿的默认做法，见 §九）**：P1 的四个 `make_bound_tool(files)` 绑定的是字典引用，不是快照。P2 由引擎在入口把 `TaskInput.files` 固化为不可变快照（复制后用 `types.MappingProxyType` 包裹，或等价手段），此后任何一方都不得再改；P1 的 `make_bound_tool` 代码不改。必须有测试：绑定后再改调用方的原始字典，不影响工具结果；对快照赋值会失败。
- 输入边界照 §4.1.1 实现（max_files、单文件大小、`prompt_text` 上限、路径合法性与重复、值必须为 str 等）；超限归 `input_limit`，形态非法归 `contract`。
- **quarantine 消费边界（RISK-001 关闭范围的约束）**：送入模型的 prompt 副本只能由 `agent/analysis/quarantine.py` 的渲染函数产生；**不得在数据块之外拼接任何文件内容、路径或标签文本**；prompt 总量受输入上限约束（残余风险「超长内容无硬性上限」在此落地）。不得使用主项目的 `codeark/graph/quarantine.py`——上游同类缺陷**未修**，主项目只读。

### 3.6 搬运保真（R2 §7.3）

- 来源：`arcanum-spark/codeark` @ `a96626a`（只读）。`models/schemas.py` → `contracts.py`；`agents/{agent0_pitax,scout_agent,verify_agent,deepen_agent,arbiter_agent,report_agent}.py` → `agents/{agent0,scout,verify,deepen,arbiter,report}.py`；`graph/pipeline.py` → `graph/pipeline.py`；`models/routing.py` 的 `redact_error` → `redact.py`；`CodeRiskGraphEngine`（`engine.py`）包装 pipeline，把 `GraphResult` 转为 `AnalysisResult`。
- 节点职责、提示词、降级语义（R3 §8：Scout → 规则基线假设；Verify → 规则证实 + `verify_degraded`；Deepen → 占位链 + `deepen_failures`；Arbiter → 确定性兜底；`severity_floor`、`node_errors`、`refuted_on_intended` 保留）不得改变；Verify 逐条拆分不可改。
- **已知的改写点（只读盘点所得；盘点文件为《主项目搬运来源-只读盘点》，随审核包一并提交）**：四个 LLM Agent（scout / verify / deepen / arbiter）现为 `async` 写法，直接使用 `strands` 的模型接口与 `codeark.models.factory`；R3 §4.3 要求引擎「同步单次、LLM 只经 `ModelGatewayPort`」，所以这些调用点**无论如何都要改写**成经端口的同步调用。`models/schemas.py` 是 pydantic（10 个 `BaseModel` 加 `field_validator`）。`graph/pipeline.py` 另依赖 `codeark.azure.preflight`（R2 §7.4 不搬迁）与 `codeark.provenance`（两份清单都没列）。
- 模型调用点统一改走 `ModelGatewayPort`。pydantic 的去留见 §九.2：本稿默认 P2 用等价的手写校验、不引入 pydantic / strands / openai；另一选项是保留 pydantic 以贴近主项目。无论取哪种，校验失败的分类须与主项目一致。
- R3 新增字段（`attack_chains.chain_id` / `source_hypothesis_id`、`tool_calls`、`agent0.finding_id` 等）只在 P2 的移植层生成，主项目原字段不变（F-5）；契约测试须覆盖「主项目对象与新增字段并存、原字段不变」。
- 主项目代码若依赖不搬迁模块（R2 §7.4）或 strands 运行时，无法在纯 stdlib 下保真 → **停手上报**，附最小差异清单，不得静默改写语义。

### 3.7 分四步交付（ZCode 建议，见 §九）

| 步 | 内容 | 步末必须全绿 |
|---|---|---|
| P2-1 | 契约 + 端口 + import 方向测试 | `test_analysis_contracts.py`、`test_architecture_imports.py` |
| P2-2 | 阶段日志 + Mock 网关与调用账本 + 证据桥 + EvidenceStore 冲突检测 | `test_journal_resume.py`、`test_model_gateway_ledger.py`、`test_evidence_bridge.py`、`test_evidence_store_conflict.py` |
| P2-3 | 引擎 + 四 Agent + 输入边界 + quarantine 消费边界 | `test_analysis_engine_mock.py`、`test_analysis_input_boundary.py` |
| P2-4 | TaskRunner `engine` 分支 + 全量回归 | `test_task_runner_engine_mode.py` + 既有 498 全过 + `verify-arena.sh` |

每步交一份步回执 → ZCode 复核通过后再做下一步；四步全过 → 整包交 GPT 终审（P2 ACCEPTED）。

## 四、测试要求

**R2 六项 + R3 新增四项 + R-1～R-4 + 本稿补充。逐项都要有对应测试，回执里给「验收项 → 测试名」对照表。**

| # | 验收项 | 至少覆盖 |
|---|---|---|
| A | import 方向（整包自动化） | 遍历 `agent.analysis` 全部模块，违反即失败；不 import 模型/网络 SDK 与 `codeark` |
| B | `AnalysisResult` 契约等价 | 字段齐全；枚举合法；INV-1～INV-8 每条 1 个正例 + ≥1 个反例；`stages_*` 严格派生；7 阶段各出现一次；主项目对象与新增字段并存、原字段不变（F-5） |
| C | EvidenceBridge 完整性 / 幂等 / 恢复 | 同 `operation_id` 重放不产生重复行；父引用完整；崩溃重启后索引与产物哈希一致 |
| D | 模型调用超时 / 429 / 响应丢失 | 三类各一；每次 attempt 都有账本；响应丢失 → UNKNOWN、`possibly_billed`、不自动重发、不记 0 |
| E | 四 Agent 完整降级路径 | Scout / Verify / Deepen / Arbiter 各自的降级分支及组合；`node_errors` / `degradation_notes` 可追溯（INV-5，R-4） |
| F | 契约 / 状态字段 | R3.1 B 表 10 个场景逐一断言四层字段（`AnalysisResult` / `task.stop_reason` / checkpoint / ledger·audit） |
| G | 既有回归 | 既有 498 项不改、全过；`verify-arena.sh` PASS；旧 88 OK |
| H | tool_call 中断 UNKNOWN | `tool_call_started` 无 completed → `interrupted_unknown`；类别 1 幂等工具可重放，其余不重放 |
| I | 三身份与重试账本 | 重试时 `request_id` 不变、`attempt` 递增、`operation_id` 每 attempt 唯一 |
| J | `run_persisted` 崩溃窗口 | R3 §5.4 的 W1–W5 每个窗口一测；只有 `run_persisted` 算完成 |
| K | EvidenceStore 冲突检测 | 同 id 不同内容被拒；同内容幂等；既有行为不变 |
| L | AnalysisError 处置 | 四个 kind 各一；`input_limit` / `contract` 不重试（R-2）；`port_unavailable` 的 T-11 耗尽判据（R-1） |
| M | 停止原因映射（mock 平台） | R-3：用 `LocalMockScheduler` 驱动 10 场景 |
| N | 输入边界与 quarantine 消费边界 | 超限 / 非法输入的分类；prompt 中攻击者可控文本不出现在数据块之外（复用 RISK-001 的恶意载荷） |
| O | `make_bound_tool` 快照语义 | 见 §3.5 |

- ZCode 复核时会做**负控**（例如去掉 write-ahead、放开 kind 枚举、去掉冲突检测），对应测试必须失败——请先自己做一遍。
- 默认数值（超时、退避、上限）不得凭空写：能实测的给实测依据，不能的标「待实测」并集中列出（F-8）。
- Linux/amd64：本机无可用环境则标 **NOT TESTED**，Windows 结果不得冒充。

## 五、交付文档

1. `docs/P2-实施说明与依赖闭包-v0.3.0.md`：逐文件来源 / 哈希 / 改动原因 / 许可署名 / 测试覆盖；`THIRD_PARTY_NOTICES.md` 如需补署名则同步。
2. `reports/p2-实施回执-<日期>.md`：四步各自的改动摘要、验收项 → 测试名对照表、偏差、NOT TESTED、残余风险（沿用 RISK-001 的五项，加本阶段新增）。
3. `reports/p2-测试输出-<日期>.txt`：全量**带 `-v`** 的原始输出 + `verify-arena.sh` 原始输出（RISK-001 那轮的教训：只有末 4 行无法区分跳过项）。

## 六、验收（ZCode 独立复核 → GPT 终审）

- **ZCode**：读码 + 实跑全量 / verify / 旧 88；自写探针（整包 import 方向、INV 不变量 property 测试、三身份与账本、崩溃窗口注入、prompt 边界复跑）；负控；核对未改既有文件 / 冻结 / 主项目；核对闭包文档逐文件覆盖。
- 通过后交 GPT 终审 → **P2 ACCEPTED**。
- **P2 通过 ≠ 四 Agent 真实能力**（全程 Mock），也 ≠ 与主项目行为等价已验证（需 P3 真实模型）；P3 须另行授权。

## 七、停止条件 / 红线（任一触发 → 停手并在回执说明）

- 需要改 `arcanum-spark`、冻结 `v0.2.3e`、本稿未列的既有文件或既有测试 → 停。
- 需要引入第三方依赖（pydantic / strands / openai 等）、真实模型、外网、子进程、赛事 → 停。
- R3 与 R3.1 条款冲突，或与主项目代码无法在纯 stdlib 下对齐 → 记录差异与依据，交 ZCode / GPT 裁定，不得静默改弱。
- 发现主项目 agent / pipeline 在 quarantine 块外拼接不可信文本，或依赖未修的上游 quarantine → 不照搬，上报。
- 任何无法实测项 → NOT TESTED，不得伪造 PASS。
- 不 commit / 不 push。

## 八、交付格式

每步回一盘：① 文件清单 + sha16；② 该步测试与全量的真实输出摘要（`tests_ran`）；③ 验收项 → 测试名对照表的更新；④ 偏差 / NOT TESTED / 待实测的默认值；⑤ 声明（未 commit/push、未改主项目与冻结）。

## 九、请 GPT 裁定的点（本稿新做的决定，均非 R3/R3.1 原文）

1. **分四步交付（§3.7）**：R3 未规定拆分。拆分的目的是每步有可复核的落点，避免一次性大交付。是否采纳，或改为两步 / 不拆？
2. **第三方依赖的去留（§3.6）**：R3 §6 写「pydantic 先契约语义、运行时后定；strands P2 按 5 项标准决策」。只读盘点的事实（盘点文件为《主项目搬运来源-只读盘点》）：四个 LLM Agent 依赖 `strands` 与 `codeark.models.factory`；`models/schemas.py` 依赖 pydantic。本稿默认 **P2 不引入 strands / openai**（R3 已规定模型只经端口，调用点本来就要改；Mock 阶段用不到 SDK），**pydantic 也先不引入**、用等价的手写校验——代价是要为 10 个模型手写校验，存在与主项目语义走偏的风险。另一选项：P2 保留 pydantic（MIT）做 contracts，换取与主项目 schema 一致。请裁定取哪一个。
3. **`make_bound_tool` 快照语义（§3.5）**：在引擎入口固化不可变快照，不改 P1 代码（GPT建议17 非阻断事项 4）。
4. **`graph/pipeline.py` 与 `engine.py` 的分工（§3.6）**：R2 §7.3 写「pipeline → engine.py」，R3 §7.1 同时列了 `graph/pipeline.py`。本稿的解释：前者是移植的流水线编排，后者是实现 `AnalysisEngine` 协议的包装。请确认。
5. **允许修改的范围（§二）**：R2 §7.1 只点名 `task_runner.py`「只加入口分支」；本稿另开 `evidence_store.py` 加冲突检测（依据 F-1）。其余既有文件一律不动。
6. **★ 号新增文件**：`adapters/analysis_journal.py`、`test_analysis_input_boundary.py`、`test_task_runner_engine_mode.py`。
7. **P2 的题目输入来源**：真实题目 → `TaskInput.files` 的输入适配要等官方协议（P4）。P2 默认用测试夹具 / mock 提供者构造 `TaskInput`。请确认这样不越界，也不掩盖缺口。
8. **是否先做只读可行性调查**：本稿写时只对主项目 9 个相关文件做了 import 层面的盘点，没有读它们的逻辑。「改写后能否保真」没有核实，目前只靠 §七 的「停手上报」兜底。是否应在开工前由 ZCode 先读这些源码、列出改写点与不可保真项，再定稿本任务书？
9. **pipeline 的两处清单外依赖**：`codeark.azure.preflight`（R2 §7.4 列为不搬迁）与 `codeark.provenance`（两份清单都没列）。剥离、用占位替代，还是另议？

---
*ZCode 主会话，2026-12-26；P2 任务书草案（P2 未授权；待 GPT 审与用户授权）。*
