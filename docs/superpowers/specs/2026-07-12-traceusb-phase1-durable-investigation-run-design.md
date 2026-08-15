# TraceUSB Phase 1 Durable InvestigationRun Core 设计

## 1. 文档状态

本文档记录 2026-07-12 与用户逐节确认的 TraceUSB Phase 1 设计。用户已批准：

- 采用 Durable Core Strangler，而不是继续 artifact-only 或一次性建设完整 Agent Platform。
- 保留现有 `POST /api/agent/chat` 兼容入口，并以 additive field 返回 `run_id`。
- 使用项目内置的 forward-only SQLite migration runner，不引入 Alembic。
- 在 Phase 1 建立 durable Run/Step/ToolCall、状态机、Planner Port、typed Tool Registry、CaseSnapshot 和 Evidence Gate。
- 不提前实现 SSE、新 AI Console 页面、完整公开 Run API、AI Direct Command conversational execution 或全量业务 Tool。

本文档是 Phase 1 的设计来源。后续 implementation plan 必须只覆盖本文档范围；任何超出范围的能力必须另行设计和批准。

## 2. 背景与问题

Phase 0 已在 `codex/phase0-integration-baseline@0faeb87` 建立可信基线。当前 Agent Chat 已具备：

- `POST /api/agent/chat` 同步接口。
- deterministic Plan。
- 六个已有 Agent Tool wrapper。
- Agent Turn JSON artifact 与 Audit。
- Evidence/Artifact refs、secret sanitization 和 advisory/not-confirmed 边界。

但当前 `backend/app/services/agent_coordinator.py` 在单个请求中临时构建 Plan 并顺序调用 Tool，Run、Step 和 Tool Call 不在 SQLite 中持久化。页面刷新、后端重启或调用结果不明确时，系统不能可靠回答：

- 调查运行到了哪一步。
- 哪些 Tool Call 已确定完成。
- 哪些调用可以重试，哪些禁止自动重试。
- waiting input 应恢复哪个 Run 和 Step。
- MiniMax Plan 是否通过了 typed validation。
- confirmed fact 是否真的引用当前 Case 的 Evidence。

Phase 1 的目标是解决这些 durable core 问题，不扩张 Phase 2/3 的 UI 和工具链范围。

## 3. 目标与非目标

### 3.1 目标

1. 为每个现有 Case 数据库增加 `InvestigationRun`、`InvestigationStep`、`ToolCall` 和 migration ledger。
2. 使用确定性状态机驱动合法状态变化。
3. 使用 typed Planner Port 和 Plan Validator 隔离 MiniMax 输出。
4. 使用 typed Tool Registry 调用现有 Application Use Case，而不是 HTTP 回调或 UI macro。
5. 生成同一数据库时间点的 CaseSnapshot。
6. 使用 Evidence Gate 阻止虚构、跨 Case 或不可恢复 Evidence 支撑 confirmed fact。
7. 保持 `/api/agent/chat` 的现有响应字段，额外返回 `run_id`。
8. 提供 application-level `resume_run()` 和 recovery service，用测试证明 completed Tool Call 不重复执行。
9. 安全升级 Phase 0 `case.db`，升级失败时不留下半升级数据库。
10. 保持 Initial Full-Access Prototype、Evidence ID、Audit、secret 和 portable path 不变量。

### 3.2 非目标

Phase 1 不实现：

- SSE、WebSocket 或后台任务队列。
- 新 AI Console 页面、Run history UI 或恢复 UI。
- `GET/POST /api/agent/runs/...` 完整公开 API。
- 全量 Tool Registry、Graph/Task/Blocker/Command 全链路接入。
- AI Direct Command conversational execution 或 Process Supervisor。
- Artifact/Audit Outbox 和跨文件/数据库 exactly-once transaction。
- external `cases_root`、默认脱敏、命令白名单、危险命令阻断或审批 gate。
- downgrade migration。
- 真实 SSD / Windows 10/11 跨主机验证、code signing 或防篡改签名。

## 4. 已评估方案

### 4.1 方案 A：Artifact-only 演进

继续保存 `AGTURN-*.json`，不增加数据库模型。改动小，但无法可靠恢复、维护幂等或证明 completed Tool Call 不重复，不能支撑完整调查闭环，因此不采用。

### 4.2 方案 B：Durable Core Strangler

保留 `/api/agent/chat`，以 Compatibility Facade 调用新 application core；新 core 持久化 Run/Step/ToolCall，并通过 Ports 调用 Planner、Store、Snapshot、Registry、Evidence Gate 和 Audit adapter。现有 UI/API 继续工作，Phase 2 可以在同一 core 上增加 Run API 与 SSE。

这是批准方案。

### 4.3 方案 C：Full Platform Leap

一次引入 Run API、SSE、worker、新 UI 和完整工具链。范围跨越 Phase 2/3，故障面过大，难以形成可信基线，因此不采用。

## 5. 架构与依赖方向

```text
FastAPI /api/agent/chat
        |
        v
AgentChatFacade (compatibility adapter)
        |
        v
InvestigationCoordinator (application service)
        |
        +--> RunStateMachine / PlanValidator / IdempotencyPolicy / EvidenceGate
        |
        +--> RunStore Port ----------> SQLiteRunStore Adapter
        +--> PlannerPort ------------> MiniMaxPlanner / DeterministicPlanner
        +--> SnapshotReader Port ----> CaseSnapshotBuilder
        +--> ToolRegistry Port ------> Existing Service Tool Handlers
        +--> AuditPort --------------> Current Audit Service Adapter
```

### 5.1 依赖规则

1. `InvestigationCoordinator` 不直接 import FastAPI route、SQLModel model、文件系统或 subprocess。
2. Domain/Application Core 只依赖协议、Pydantic domain schema 和纯状态转换。
3. SQLite、MiniMax、现有 services、Audit 和路径处理位于 adapters。
4. Tool handler 调用 Application Use Case 或现有 service function，不 HTTP 回调 TraceUSB 自身。
5. `backend/app/services/agent_coordinator.py` 逐步缩成 compatibility facade；Phase 1 不做无关目录重排。
6. 现有 Agent Turn artifact 继续生成，但它是 Run 的便携投影，不再是 Run 状态权威来源。

### 5.2 建议文件边界

实施计划应按以下职责拆分；若当前仓库模式要求小幅调整文件名，必须保持职责不变：

```text
backend/app/domain/investigation_runs.py       # 状态、transition、domain schema
backend/app/application/investigation.py       # Coordinator 与 use cases
backend/app/application/ports.py               # RunStore/Planner/Snapshot/Registry/Audit ports
backend/app/services/investigation_store.py    # SQLModel store adapter
backend/app/services/investigation_planner.py  # MiniMax/Deterministic adapters + validation
backend/app/services/investigation_tools.py    # typed definitions 与 existing-service handlers
backend/app/services/case_snapshot.py          # 一致读模型
backend/app/services/evidence_gate.py          # Claim/Evidence validation
backend/app/db/migrations/                     # migration registry、runner、v1 migration
```

## 6. 持久化模型

SQLite 继续是权威状态。每个模型都带 `case_id`，任何读取或更新必须同时验证 Case 归属。

### 6.1 `schema_migrations`

| 字段 | 语义 |
|---|---|
| `version` | 递增整数主键；Phase 0 无 ledger 视为 v0，Phase 1 为 v1 |
| `name` | 不可变 migration 名称 |
| `checksum` | migration 内容 SHA256，防止已发布 migration 被改写 |
| `applied_at` | UTC aware timestamp |

### 6.2 `investigation_runs`

| 字段 | 语义 |
|---|---|
| `run_id` | `AGRUN-...` 主键 |
| `case_id` | 当前 Case，索引 |
| `goal` | 有界用户目标；持久化前执行 secret sanitization |
| `status` | Run durable status |
| `planner_mode` | `minimax`、`deterministic_no_key` 或 `deterministic_test` |
| `fallback_reason` | 未使用 MiniMax 时的明确原因；默认空 |
| `plan_revision` | 从 1 开始；Phase 1 单轮通常为 1 |
| `max_steps` | 固定上限 10 |
| `completed_step_count` | 已完成 Step 数；由 Store 事务更新 |
| `owner_instance_id` | 当前运行实例标识 |
| `lease_expires_at` | 防止活跃请求被误判为遗留 Run |
| `created_at/updated_at/started_at/finished_at` | UTC aware timestamps |
| `error_code/error_detail` | 有界、已清理的错误分类和摘要 |

索引至少覆盖 `(case_id, status)` 和 `(case_id, updated_at)`。

### 6.3 `investigation_steps`

| 字段 | 语义 |
|---|---|
| `step_id` | `AGSTEP-...` 主键 |
| `run_id/case_id` | Run 和 Case 归属 |
| `plan_revision/sequence` | Plan 内稳定顺序；组合唯一 |
| `title` | 有界步骤说明 |
| `tool_name/tool_version` | Registry 中的 exact tool identity |
| `arguments_json` | 通过 Pydantic validation 后的有界参数 |
| `depends_on_json` | Step ID 列表；Phase 1 执行为线性 DAG |
| `status` | Step 状态 |
| `idempotency_key` | 由 Case、Run、Step、Tool version 和 canonical input hash 生成 |
| `created_at/updated_at/started_at/finished_at` | UTC aware timestamps |
| `result_summary/error_code/error_detail` | 有界结果或错误 |

`(run_id, plan_revision, sequence)` 唯一；`(case_id, idempotency_key)` 唯一。

### 6.4 `agent_tool_calls`

Step 表示稳定计划节点；Tool Call 表示一次执行 attempt。

| 字段 | 语义 |
|---|---|
| `tool_call_id` | `AGTC-...` 主键 |
| `run_id/step_id/case_id` | 完整归属 |
| `attempt_no` | 同一 Step 从 1 开始；`(step_id, attempt_no)` 唯一 |
| `tool_name/tool_version/category` | 执行时 Registry identity |
| `status` | Tool Call durable status |
| `idempotency_key` | 复制 Step 的稳定 key，便于查询 |
| `input_json/input_sha256` | canonical validated input 与 SHA256 |
| `result_summary_json` | 有界结构化摘要，不保存大 stdout/stderr |
| `evidence_refs_json` | 有序去重 Evidence ID |
| `artifact_refs_json` | kind、相对路径、SHA256；绝对路径运行时重算 |
| `audit_refs_json` | Audit ID |
| `side_effects_json` | writes DB/files/audit、calls LLM、executes command |
| `evidence_gate_status` | `not_applicable`、`passed`、`downgraded` 或 `rejected` |
| `started_at/finished_at` | UTC aware timestamps |
| `error_code/error_detail` | 有界错误 |

JSON 字段只保存有界参数、摘要和引用。原始大输出继续写入当前 Case 的 Artifact 路径。

## 7. 状态机

### 7.1 Run durable status

```text
created -> planning -> running -> completed
              |          |----> waiting_input -> running
              |          |----> interrupted ---> running
              |          |----> max_steps_reached
              |          |----> failed
              |          `----> cancelled
              `---------------> planning_failed
```

`resumed` 是 Audit Event，不是 durable status。恢复事务把 `waiting_input` 或 `interrupted` 原子转换为 `running`，避免再次崩溃时卡在瞬态状态。

`waiting_input -> running` 只有在 required Evidence 已进入当前 Case 且 blocked Step 已原子转回 `ready` 后允许。`interrupted -> running` 只有在遗留 Tool Call 已完成 reconciliation，或 policy 明确允许为 read Tool 创建新 attempt 后允许；仍有未决 write/command `outcome_unknown` 时不得恢复执行。

终止状态：`completed`、`planning_failed`、`max_steps_reached`、`failed`、`cancelled`。

### 7.2 Step status

```text
planned -> ready -> running -> completed
                   |-------> blocked
                   |-------> failed
                   |-------> cancelled
                   `-------> outcome_unknown

blocked -------------------> ready
outcome_unknown -----------> ready | completed | failed
```

`blocked -> ready` 由 `resume_run()` 在验证新 Evidence 后执行。`outcome_unknown` 不能由普通 resume 直接跳转：reconciliation 证明原调用已完成时转 `completed`，证明未产生副作用且 policy 允许重试时转 `ready`，证明失败时转 `failed`；无法判断时保持 `outcome_unknown`。

### 7.3 Tool Call status

```text
planned -> validated -> running -> completed
                          |----> blocked
                          |----> failed
                          |----> timed_out
                          |----> cancelled
                          `----> outcome_unknown
```

Tool Call attempt 的 terminal status 不再变化；reconciliation 结果写入新的 Audit Event，并更新所属 Step。若允许重试，则创建 attempt number 递增的新 Tool Call。`timed_out` 仅用于 adapter 能证明调用未产生副作用的超时；write/command 在超时后无法确定结果时必须记录为 `outcome_unknown`。

### 7.4 恢复和幂等规则

1. Step 已 `completed`：按 idempotency key 返回保存结果，绝不重跑。
2. 遗留 `running` Tool Call：转为 `outcome_unknown`。
3. read Tool 的旧 attempt 为 `outcome_unknown` 时，只有 policy 明确允许才创建新 attempt。
4. write/command Tool 的结果不明确时禁止自动重复；必须先 reconciliation。
5. Run 的 owner 不同且 lease 已过期时，Run 转为 `interrupted`；活跃 lease 不得被其他请求抢占。
6. Blocked Step 使 Run 进入 `waiting_input`。新资料必须先成为当前 Case 的 Evidence，再调用 application-level `resume_run()`。
7. 单个 Run 最多持久化并执行 10 个计划 Step；attempt 重试不创建新 Step，也不能绕过此上限。达到上限且仍需更多计划 Step 时进入 `max_steps_reached`，保存阶段摘要，不静默创建新 Run。
8. Phase 1 只暴露 application-level recovery/resume，用集成测试调用；公开 API 留到 Phase 2。

## 8. Planner Port 与 Plan Validation

### 8.1 Port

```python
class PlannerPort(Protocol):
    def plan(
        self,
        snapshot: CaseSnapshot,
        goal: str,
        registry_manifest: list[ToolManifest],
        max_steps: int,
    ) -> PlanDraft: ...
```

`PlanDraft` 至少包含：`goal_summary`、`steps`、`stop_reason`。每个 `PlanStepDraft` 包含 client-local step key、title、tool name/version、arguments 和 dependencies。

### 8.2 Planner 选择策略

1. 配置 `MiniMax_API_KEY` 时使用 `MiniMaxPlanner`。
2. MiniMax timeout、invalid JSON、schema error、未知 Tool 或非法 Plan 时，Run 进入 `planning_failed`；不静默 fallback，也不执行 Tool。
3. 未配置 Key 时，为保持现有 `/api/agent/chat` no-key 能力，可以使用显式 `deterministic_no_key` Planner；响应必须记录 `fallback_reason=minimax_not_configured`。
4. tests/smoke 通过 dependency injection 使用 `deterministic_test`，不得依赖真实云端调用。
5. 系统不得把 deterministic Plan 表述为 MiniMax 已完成规划。

### 8.3 Plan Validator

Validator 在任何 Tool side effect 前检查：

- Step 数为 1–10。
- Tool name/version 在当前 Registry 中存在。
- arguments 通过对应 Pydantic input model。
- dependency 引用存在、无环且满足 Phase 1 线性执行约束。
- `case_id`、路径、Evidence ID 等可信上下文来自服务端 Snapshot，不信任 LLM 或客户端覆盖。
- Tool category 与当前 Phase 1 allow-set 一致。这里的 allow-set 是产品阶段能力边界，不是 AI Direct Command 命令白名单。
- Plan 文本和参数经过 secret sanitization 与大小限制。

## 9. Typed Tool Registry

### 9.1 Tool definition

每个 Tool 必须声明：

- `name` 与 semantic `version`。
- Pydantic input/output model。
- `category`: `read`、`write_artifact`、`write_case` 或 `command`。
- side-effects metadata。
- idempotency policy。
- Evidence policy。
- Audit policy。
- Application Use Case handler。

Registry 不对 PowerShell/cmd 内容建立白名单。Phase 1 不接入 command Tool；未来 command Tool 仍遵守 Initial Full-Access Prototype，但必须经过相同的状态、证据和审计记录。

### 9.2 Phase 1 durable 验证工具

Phase 1 使用以下已有能力证明 core：

- `case_status_read`
- `evidence_search`
- `notebook_summary`
- `investigation_review_generate`
- `final_report_draft_generate`

`scenario_load` 继续保留现有 demo/bootstrap 能力，但不作为 Planner 可选择的 durable Tool。若 `/api/agent/chat` 收到明确的 built-in scenario 导入目标且 Case 尚不存在，Compatibility Facade 先调用现有、已审计的 Case bootstrap use case；Case 创建成功后再迁移数据库并创建 durable Run。Bootstrap refs 作为 Run 的 `bootstrap_refs` 保存，但 bootstrap 不伪装成 Run 内 ToolCall，也不进入 durable idempotency 完成声明。

该 compatibility seam 必须有测试证明：

- 只有明确、有效的 built-in scenario 目标可以创建缺失 Case；普通分析目标仍返回 404。
- bootstrap 与 Run 使用同一 `case_id`，Run 创建后返回 `run_id`。
- bootstrap 后、Run 创建前崩溃只留下已审计 Case；重试不得重复导入同一 scenario Evidence。

Durable core tests/smoke 默认先通过现有 scenario/import service 准备 Case，再创建 Run，使幂等与恢复验收不依赖 bootstrap seam。

### 9.3 ToolOutcome

统一输出包含：

- `status` 与 bounded `summary`。
- `claims`。
- Evidence refs。
- Artifact refs。
- Audit refs。
- blockers。
- side effects。
- bounded error。

现有 service adapter 负责把旧 dict result 转换为 ToolOutcome；不要求一次性重写现有 services。

## 10. CaseSnapshot

CaseSnapshot 是单一 SQLite read transaction 中构建的不可变读模型，至少包含：

- Case metadata。
- Evidence metadata 与可用 Artifact refs。
- Graph nodes/edges。
- Tasks 和 blockers。
- Command summaries。
- Notebook/Investigation status 的有界摘要。
- 当前 Run、Steps 和 Tool Calls。

要求：

1. Snapshot 构建器只读，不产生 Audit 或 Artifact。
2. Snapshot 有明确 schema version 和最大条目/文本长度。
3. 绝对路径不是可迁移身份；传给 Planner 的 Artifact 以相对 `TRACEUSB_HOME` 路径和 SHA256 为主。
4. Planner context 不包含 `MiniMax_API_KEY`、环境变量值或不受控原始大日志。
5. Phase 1 只让新 Coordinator 使用 CaseSnapshot；旧 Status/Timeline/Report 全面迁移留给后续 vertical slices。

## 11. Evidence Gate

### 11.1 Claim schema

每个 Claim 包含：`claim_id`、`text`、`classification`、`evidence_ids` 和 `source_tool_call_id`。

`classification` 允许：`advisory`、`hypothesis`、`confirmed`。

### 11.2 Gate 规则

1. LLM claim 默认是 `advisory` 或 `hypothesis`。
2. `confirmed` 至少引用一个当前 Case 中真实存在的 Evidence ID。
3. Evidence 必须属于当前 Case，stored relative path 可在当前 `TRACEUSB_HOME` 下恢复，且 metadata 完整。
4. 虚构、跨 Case 或路径不可恢复 Evidence 使 claim 降级或拒绝；不能产生 confirmed case mutation。
5. Gate decision、warning code 和 Evidence refs 写入 ToolCall/Audit。
6. Phase 1 limited tools 主要返回 Evidence refs 和 deterministic summaries；不存在 claim 时 `evidence_gate_status=not_applicable`。

## 12. 单轮执行数据流

1. Compatibility Facade 验证 Case 已存在。若是明确的 built-in scenario bootstrap 目标，可先使用现有 audited bootstrap use case 创建 Case；durable Run 自身不负责创建 Case。
2. 按需运行 case DB migration；失败则不创建 Run。若 bootstrap 已成功，Case 和其 Audit/Evidence 保留，不伪造 Run。
3. 创建 `InvestigationRun(status=created)`，返回值最终必须包含 `run_id`。
4. 获取一致 CaseSnapshot。
5. Run 转为 `planning`，Planner 返回 PlanDraft。
6. Plan Validator 完成全部校验；失败则 `planning_failed`，Tool side effects 为 0。
7. 在一个 Store transaction 中保存 Steps 和稳定 idempotency keys。
8. Run 转为 `running`，按线性顺序 claim ready Step。
9. 执行前保存 ToolCall `planned/validated/running` 和 attempt number。
10. Handler 调用现有 Application Use Case。
11. Evidence Gate 校验 ToolOutcome claims 和 refs。
12. Store 保存 bounded result、Evidence/Artifact/Audit refs 和 terminal ToolCall status。
13. Step 转为 completed、blocked、failed、cancelled 或 outcome_unknown。
14. completed 后重新构建 Snapshot；blocked 使 Run 进入 waiting_input；失败使线性 Phase 1 Run 停止。
15. 全部 Step 完成后 Run 转为 completed，并生成现有 Agent Turn artifact。
16. `/api/agent/chat` 返回原有 `traceusb.agent_chat.v1` 字段，并 additive 返回 `run_id`、Run status 和 planner mode。

## 13. 兼容 API 和错误契约

### 13.1 `POST /api/agent/chat`

Request 保持：

- `case_id`
- `message`
- optional `conversation_context`

Response 保持现有字段，并新增：

- `run_id`
- `run_status`
- `planner.mode`
- optional `planner.fallback_reason`

旧前端忽略新增字段时仍能工作。Phase 1 不增加公开 resume/cancel/events endpoint。

### 13.2 结构化错误

兼容 route 将 domain/application error 映射为 bounded detail：

| Error code | HTTP | 语义 |
|---|---:|---|
| `case_not_found` | 404 | Case 或 case.db 不存在 |
| `case_db_busy` | 409 | migration/执行写锁超时 |
| `case_db_migration_failed` | 503 | backup 或 migration 失败，Case 被阻断 |
| `planner_unavailable` | 503 | MiniMax timeout/transport failure |
| `plan_invalid` | 422 | Planner 输出未通过 typed validation |
| `run_conflict` | 409 | 非法状态 transition 或 lease 冲突 |

Error detail 不显示 Key、完整 prompt、原始环境变量或不受控 exception repr。

Migration/bootstrap 失败发生在 Run 创建前，因此错误不返回伪造的 `run_id`。Planner 或 Plan validation 失败发生在 Run 创建后，bounded error detail 必须返回真实 `run_id` 和 `run_status=planning_failed`，便于关联 durable record；Phase 1 即使没有公开 Run API，也必须能从 SQLite 和 Audit 追溯该 Run。

## 14. SQLite Migration 设计

### 14.1 选择

采用项目内置 forward-only runner。原因：

- 每个 Case 独立 SQLite，而不是单一中心数据库。
- Phase 1 只需要线性、受控的 additive migration。
- 避免 Alembic 配置、依赖和 PyInstaller hidden-import 复杂度。
- 可以把 Case path containment、backup、SHA256、Audit 和 archive restore 规则作为一等约束。

### 14.2 Runner 协议

对已有数据库按案件首次访问运行：

1. Resolve 并验证 `case.db` 位于当前 Case 允许目录。
2. 打开 SQLite guard connection，设置 bounded timeout。
3. `BEGIN IMMEDIATE`，取得写保留锁。
4. 在锁内重新读取 ledger、校验已应用 migration checksum 和目标版本。
5. 若无 pending migration，结束事务并返回。
6. 在保持 guard lock、且尚未写入任何 migration 数据时，用独立只读 source connection 调用 SQLite Backup API 创建一致性副本；`BEGIN IMMEDIATE` 允许该 reader 读取最后 committed 状态，同时阻止其他 writer 在 backup 与 migration 之间进入。
7. Backup 先写到 `cases/<case_id>/backups/schema/` 内的新临时文件，完成 SQLite integrity check、flush/close 和 SHA256 后再原子改名；记录 source/target version、相对路径、绝对 observed path 和 SHA256。不得覆盖已有 backup。
8. Backup 失败则 rollback/abort；不执行任何 migration。
9. 使用单条 `execute()` 运行有序 DDL/DML；禁止使用可能隐式 commit 的 `executescript()`。
10. 每个 migration 完成后写 ledger version/name/checksum/applied_at。
11. 在同一数据库事务插入预分配 `audit_id` 的 migration Audit record；它与 ledger/schema 一起 commit 或 rollback。
12. 全部成功后 commit；任何异常 rollback，保留 backup，并把当前请求置为 migration blocked。
13. Commit 后把同一 `audit_id` 的 sanitized event 镜像追加到 `audit.log`。文件 append 与 SQLite 不能原子提交；若镜像失败，不回滚已成功的 schema migration，而是写 `migration_audit_mirror_pending` diagnostic sidecar，并在后续案件访问时按 `audit_id` 幂等补写。该窄化 reconciliation 只服务 migration audit，不代表实现通用 Outbox。

Migration blocked 不是 `CaseRecord.status`，因为失败时数据库可能不可写。Runner 在 `cases/<case_id>/logs/migrations/` 写一个有界、已清理的诊断 sidecar，包含 error code、source/target version、migration name、backup relative path/SHA256 和 UTC timestamp；不得包含 Key、完整 SQL、环境变量或原始 exception repr。后续成功 migration 追加新的 success sidecar，不删除历史失败记录。

锁不得在 backup 和 migration 之间释放。外部审查示例曾在 backup 前后 commit；本设计明确修正该竞态，避免 backup 后出现未包含的并发写入。

### 14.3 新数据库

全新 Case 通过 `SQLModel.metadata.create_all()` 创建当前 schema，然后在同一初始化流程写入 v1 ledger。新数据库不需要 pre-v1 backup。

### 14.4 Backup 生命周期

- Migration backup 是 operational recovery file，不是 Evidence。
- Case Archive exporter 默认排除 `backups/schema/*.db`，避免 archive 嵌套数据库副本和体积膨胀；manifest 记录排除策略。
- Backup 不自动删除。后续 retention policy 另行设计。
- Phase 1 不自动用 backup 覆盖原数据库；失败时提供明确恢复路径，避免错误恢复覆盖诊断证据。

## 15. Case Archive / Restore 协调

当前 `case_archive.py` 使用 `same_version_only` restore policy。Phase 1 将它升级为明确的 forward-compatible policy：

1. Archive manifest 记录 case DB schema version。
2. 比当前 app 更新的 archive 被拒绝，并提示需要的最小 schema version。
3. 旧 archive 先恢复到 staging 目录。
4. 在 staging 中验证 manifest、case_id、Evidence chain 和 path containment。
5. 在 staging 数据库执行 migration；失败则不激活 Case。
6. migration 成功后才 atomic activate/rename 到目标 Case。
7. restore/migration 行为写 Audit，返回 backup 和 migration summary。

这不是 external `cases_root` 或跨主机 handoff；它只保证当前 portable home 内旧 archive 可以由新版本安全恢复。

## 16. Artifact 与 Audit 一致性边界

Phase 1 复用现有 service 的 Artifact/Audit 写入方式，不实现 Outbox。Coordinator 的顺序是：

1. 先保存 running ToolCall。
2. handler 调用现有 service。
3. handler 成功返回 Evidence/Artifact/Audit refs 后，才保存 completed ToolCall。

如果进程在 2 和 3 之间崩溃，ToolCall 进入 `outcome_unknown`，不能自动重复 write/command Tool。Phase 1 不宣称跨 SQLite 与 filesystem exactly-once；Artifact/Audit reconciliation 和 Outbox 保留到后续 Phase。

## 17. 故障处理

| 故障 | Phase 1 行为 |
|---|---|
| DB busy / lock timeout | 不迁移、不创建新 Run，返回 `case_db_busy` |
| Backup 失败 / 磁盘空间不足 | 原 DB 不变，拒绝升级，返回所需空间和非敏感路径 |
| Migration SQL 失败 | rollback，保留 backup，Case migration blocked |
| Migration checksum mismatch | 拒绝继续，防止已发布 migration 被改写 |
| MiniMax timeout/transport failure | Run `planning_failed`，0 Tool side effects |
| MiniMax invalid JSON/Plan | `plan_invalid`，Run `planning_failed`，0 Tool side effects |
| Tool blocked | Step blocked，Run waiting_input，记录 required Evidence |
| Tool failure | 保存失败与此前 completed calls，线性 Phase 1 Run 停止 |
| Backend crash | 过期 lease 的 running Run → interrupted；running ToolCall → outcome_unknown |
| Cross-case/fake Evidence | Gate 拒绝 confirmed，bounded warning + Audit |
| 达到 10 steps | Run `max_steps_reached`，保存阶段总结 |

`case_db_migration_failed` 的响应和 migration diagnostic sidecar 是数据库不可写时的权威诊断入口；失败 sidecar 属于 operational evidence，不得由后续成功升级覆盖或删除。

## 18. 测试策略

### 18.1 Migration tests

- 从真实 Phase 0 schema fixture 升级 v0→v1。
- 旧 Case/Evidence/Command/Task/Graph/Audit 数据逐行保持。
- 新 DB 直接处于 v1。
- 第二次运行 migration 不产生重复表、ledger 或 Audit side effect。
- checksum mismatch 被拒绝。
- backup SHA256、相对路径和 source/target version 正确。
- backup 完成后、migration commit 前其他 writer 不能进入；backup integrity check 通过且不会覆盖已有文件。
- backup failure、DB busy 和 DDL failure 不改变原 schema/data。
- migration Audit record 与 schema/ledger 同事务提交；`audit.log` 镜像失败会留下 pending sidecar，并按同一 `audit_id` 幂等补写。
- 旧 archive staging migration 成功后才激活。
- 新 schema archive 被旧 app 明确拒绝。

### 18.2 Domain unit tests

- 每个合法/非法 Run、Step、ToolCall transition。
- max steps 固定为 10。
- idempotency key canonicalization。
- completed Step/ToolCall 不创建新 attempt。
- blocked Step 只有在 required Evidence 验证后才能恢复为 ready。
- unresolved write/command outcome_unknown 禁止 resume；read retry 创建递增 attempt，不创建新 Step。
- Tool timeout 只有在能证明无副作用时记录 timed_out，否则记录 outcome_unknown。
- expired lease recovery；活跃 lease 不被抢占。
- Plan tool/version/argument/dependency/DAG validation。
- MiniMax invalid output 不执行 Tool。
- secret sanitization。

### 18.3 Evidence Gate tests

- 当前 Case 真实 Evidence 支撑 confirmed claim。
- 无 Evidence 的 claim 保持 advisory/hypothesis。
- 虚构 Evidence ID 被拒绝。
- 其他 Case Evidence ID 被拒绝。
- 路径不可恢复或 metadata 缺失时不能 confirmed。
- Gate warning 和 decision 写入 ToolCall/Audit。

### 18.4 Integration tests

- `/api/agent/chat` 保持旧字段并返回 `run_id`。
- Planner/Plan validation 失败响应返回已持久化的 `run_id` 和 `run_status=planning_failed`；migration/bootstrap 失败不返回伪造 Run。
- Run/Step/ToolCall 可从 SQLite 完整重建。
- deterministic test Planner 执行 limited tool chain。
- application-level `resume_run()` 不重复 completed ToolCall。
- 模拟 crash 后 Run interrupted、ToolCall outcome_unknown。
- waiting_input 在新 Evidence 写入后恢复同一 Run。
- Tool result refs 与 CaseSnapshot/Evidence Gate 一致。
- 现有 Agent Turn artifact 关联 run_id 和最终 Audit refs。

### 18.5 回归与运行时验证

- Backend full tests。
- Frontend `test:ui-state`；Phase 1 不修改 UI，但必须证明兼容。
- Frontend production build。
- Docs governance。
- Embedded portable build 与 smoke。
- Relocation smoke。
- Extracted package smoke。

Portable smoke 应增加 durable markers，至少包括：

```text
agent_run_id_present=True
agent_run_persisted=True
agent_run_status=completed
agent_run_steps_persisted=True
agent_tool_calls_persisted=True
agent_completed_call_not_repeated=True
agent_plan_invalid_has_no_side_effect=True
agent_evidence_gate_cross_case_rejected=True
agent_case_schema_version=1
agent_case_migration_backup_verified=True
agent_run_no_key_leak=True
```

## 19. Golden Acceptance

Phase 1 只有在以下条件全部有 fresh evidence 时完成：

1. `codex/phase1-durable-investigation-run` 从 `0faeb87` 建立。
2. 旧 `/api/agent/chat` contract 和 explicit built-in scenario bootstrap 行为保持，并 additive 返回 `run_id`。
3. Phase 0 `case.db` 安全升级到 v1，旧 Evidence/Command/Task/Graph/Audit 保持不变。
4. Run/Step/ToolCall 可以从 SQLite 完整重建。
5. completed ToolCall 在 resume/recovery 后不重复执行。
6. invalid Plan 不产生 Tool side effect。
7. 遗留 running Run 被识别为 interrupted，未知结果不自动重复写操作。
8. 虚构/跨 Case Evidence 不能成为 confirmed fact。
9. 单个 Run 最多执行 10 Steps。
10. MiniMax Key 不出现在 UI、log、Artifact、Audit 或 report。
11. Portable/relocation/package smoke 证明 migration 与新表被正确打包。
12. 无 SSE、新 Console、公开 Run API 或全量 Tool 扩张。
13. `docs/design/25_AGENT_ARCHITECTURE.md` 的旧 artifact-only/延后 durable-run 描述被更新，不再与本设计冲突。
14. `docs/design/22_P0_STATUS_MATRIX.md`、`docs/dev/CURRENT_STATE.md` 和 `docs/dev/ROADMAP.md` 准确记录 Phase 1 evidence 和 remaining gaps。
15. 真实 SSD/cross-host、signing、Outbox/Process Supervisor 等未验证能力仍保持 deferred。

## 20. 实施分段建议

Implementation plan 应拆成可独立审查的任务：

1. Migration runner、v1 schema 与旧数据库兼容。
2. Domain state machines 与 SQLModel Run Store。
3. CaseSnapshot 与 Evidence Gate。
4. Planner Port、typed Plan validation 与 limited Tool Registry adapters。
5. Durable Coordinator 与 `/api/agent/chat` compatibility facade。
6. Recovery、resume、idempotency 与 fault injection。
7. Archive/restore schema policy。
8. Portable smoke、runtime verification 与治理文档冻结。

每个任务必须遵循 TDD、独立 commit、fresh reviewer gate；不得并行修改共享核心文件。

## 21. 外部审查与 Codex 判断

`strategic-claude-review` 对 migration 方案的外部意见支持内置 forward-only runner，并强调 ledger、backup、transaction、lock、idempotency 和 archive restore。Codex 采纳总体方向，但未照搬其在 backup 前后释放事务锁的示例；本设计要求 backup 与 migration 处于同一写锁保护周期，避免并发写入落在 backup 之后、migration 之前。

外部意见不替代本仓库的 tests、smoke、checkpoint 或用户确认。

## 22. 风险与后续 Phase

### Phase 1 residual risks

- 复用现有 Artifact/Audit 写入，不具备 Outbox exactly-once。
- synchronous request 仍可能被 HTTP timeout 中断，因此必须依赖 durable status 和 outcome_unknown。
- limited Registry 不能完成 Golden Scenario 全工具闭环。
- no-key deterministic mode 不是 MiniMax planning。

### 后续 Phase

- Phase 2：公开 Run API、SSE/polling、Run history 与新 Console 状态展示。
- Phase 3：按 vertical slice 接入 Graph/Task/Blocker、Customer Reply、NAT、Windows triage、AI Direct Command、Review/Report/Bundle。
- Phase 4：Artifact/Audit Outbox、Process Supervisor、portable hardening 与真实 SSD/cross-host pilot。

Phase 2–4 必须分别设计、批准和验证，不得因 Phase 1 core 存在而宣称完整调查闭环已经实现。
