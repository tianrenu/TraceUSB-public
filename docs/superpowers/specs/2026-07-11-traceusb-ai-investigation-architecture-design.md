# TraceUSB AI 主控调查闭环总体设计

## 1. 文档状态

本文档记录 2026-07-11 已与用户逐节确认的 TraceUSB 产品方向、目标架构、运行状态、交互体验、故障恢复和验收标准。

本文档是总体设计，不是一次性实施计划。完整目标拆分为五个独立 Phase，每个 Phase 后续必须拥有独立实施计划、测试证据和可回退提交。

## 2. 产品定位

TraceUSB 的目标定位为：

> 面向安全服务团队和企业应急人员的 Portable AI Incident-Response Copilot，用于授权现场的快速研判、证据组织、调查推进和报告交付。

用户不再负责在多个工具页面之间手工编排调查。用户描述调查目标后，AI 负责读取当前案件状态、生成 Plan、调用 Tool、处理 Blocker、恢复调查并形成交付物。

现有 Graph、Evidence、Command、Notebook、Timeline、Report 和 Settings 页面继续保留，但定位调整为 inspector、viewer 或专业操作入口。

## 3. 产品边界

### 3.1 当前阶段继续保持的边界

1. TraceUSB 仍处于 Initial Full-Access Prototype 阶段。
2. AI Direct Command 允许执行当前进程权限下的任意 Windows PowerShell 或 cmd 命令。
3. 不新增命令白名单、危险命令阻断、默认脱敏或审批 gate。
4. AI Direct Command 单个 Agent Loop 最多执行 10 步。
5. MiniMax API Key 继续从 `MiniMax_API_KEY` 或 `config/local.env` 读取，任何 UI、日志、Artifact、Audit 或报告不得显示密钥明文。
6. UI 继续使用中文 UI + English security terms。
7. 当前案件根目录保持在 `TRACEUSB_HOME/cases`；外部 `cases_root` 不属于本设计的实施范围。
8. 所有 Evidence、Command 输出、Artifact 和报告继续同时记录可迁移相对路径与当前运行时绝对路径。

### 3.2 明确不做

1. 不做司法级磁盘镜像或声称满足司法取证唯一证据标准。
2. 不替代 SIEM、EDR 或长期集中日志平台。
3. 不允许 LLM 自然语言直接升级为 confirmed fact。
4. 不做全系统 big-bang rewrite。
5. 不在一个实施计划中同时完成所有 Phase。
6. 不因架构重构删除已有 deterministic analysis、portable smoke 或报告契约。

## 4. 当前接手基线

仓库目前存在两条从 `c657780` 分叉的开发线：

* `codex/advanced-report-polish@9e44b66`：包含四个 report-polish 提交。
* `feature/advanced-report-polish@a0ca96a`：包含 AI Investigation Console、Agent Tool Registry、Readiness、Archive、Operator Workflow 和更多 release-hardening 提交。

Phase 0 推荐从 `feature/advanced-report-polish@a0ca96a` 创建新的 `codex/` integration branch，以该提交作为能力基线；当前 `codex/advanced-report-polish@9e44b66` 只作为报告契约、PDF 行为和失败 release evidence 的对照源，不作为直接 merge 目标。

Phase 0 不机械 merge 同名 report 提交。必须通过 `git range-diff`、focused tests、Golden Scenario 和 portable smoke 判断语义差异，只迁移 feature 基线缺失或退化的行为。

在 Phase 0 完成前：

* 当前 report-polish 分支不能声明完整 distribution/media release candidate。
* feature 分支的 Agent Console 只能声明 focused verified，不能沿用更早 checkpoint 声称它已完成新的 portable release 验证。
* 真实 SSD、真实跨主机、code signing 和防篡改签名仍属于未完成事项。

## 5. 架构方案选择

### 5.1 未采用：固定流程 Wizard

固定流程易于演示和测试，但本质仍是预定义自动化脚本，无法根据案件 Evidence、Graph、Task 和 Blocker 动态调整调查路径。

### 5.2 已采用：混合式 Agent Coordinator

目标架构采用：

> MiniMax Planner + deterministic state machine + typed Tool Registry + Evidence Gate + durable InvestigationRun。

MiniMax 负责提出结构化 Plan 和下一步 Tool Call。确定性组件负责参数校验、状态推进、Evidence ID 验证、幂等、持久化、错误恢复和步数上限。

MiniMax 不可用时，系统可以使用 deterministic fallback 推进已知工作流，但必须明确显示当前并非 LLM planning 模式。

### 5.3 未采用：完全自治 LLM Agent

完全自治方式会放大错误 Tool、重复副作用、Evidence 幻觉、状态丢失和恢复困难，不适合作为当前产品底座。

## 6. Golden Scenario

首个端到端验收场景使用仓库已有 multi-hop trace 语义：

1. 用户输入：“调查通报 IP `203.0.113.23`，定位涉事主机并生成阶段报告。”
2. 系统创建或打开 Case，并创建 `InvestigationRun`。
3. AI 导入或读取通报、边界防火墙日志和资产表。
4. 系统提取 IOC，执行 Evidence Search 和关联分析。
5. Graph 显示未知内网地址，但当前 Evidence 不足以定位真实主机。
6. Agent 创建 Blocker 和客户询问清单，Run 进入 `waiting_input`。
7. 用户上传客户回复、NAT 日志或其他补充资料；资料先保存为新 Evidence。
8. 原 `InvestigationRun` 从 Blocker 恢复，不创建无关的新调查。
9. NAT Trace 定位下游 Windows 主机。
10. Agent 执行 Windows Quick Triage 或 AI Direct Command。
11. Command、stdout、stderr、SHA256、Evidence ID 和 Audit 完整落盘。
12. Agent 重新评估 Graph、Task、Finding 和 Evidence。
13. 系统生成 Investigation Review、Final Report Draft 和 Evidence Bundle。

## 7. 核心组件

### 7.1 Agent Coordinator

职责：

* 创建和驱动 `InvestigationRun`。
* 请求 Planner 生成结构化 Plan。
* 按依赖顺序调度 Tool Call。
* 根据 Tool 结果重新读取 CaseSnapshot 并规划下一步。
* 处理 Blocker、恢复、失败、取消和最大步数。

边界：

* 不直接操作 SQLModel、文件系统或 subprocess。
* 不直接调用 FastAPI route。
* 只能调用 Application Use Case 和 Port。

### 7.2 Planner Port

提供统一 Planning 接口：

* `MiniMaxPlanner`：使用 MiniMax 生成结构化 Plan。
* `DeterministicPlanner`：在 MiniMax 不可用或已知恢复流程中提供可预测 fallback。

Planner 输出必须经过类型和业务校验后才能执行。

### 7.3 InvestigationRun Store

持久化：

* Run ID、Case ID、目标、状态和创建时间。
* Plan 和每个 Step。
* Tool Call 输入、状态、输出摘要和幂等键。
* Evidence、Artifact、Audit 和 Blocker 引用。
* 最近完成位置、恢复位置和错误分类。

### 7.4 Tool Registry

每个 Tool 必须声明：

* Tool name 与版本。
* Pydantic 输入/输出模型。
* read、write、command 等 category。
* side effects。
* idempotency policy。
* Evidence policy。
* Audit policy。
* handler 使用的 Application Use Case。

Tool Registry 不以命令白名单限制 AI Direct Command。它约束的是调用结构、案件边界、状态记录和证据链。

### 7.5 CaseSnapshot

CaseSnapshot 是同一时间点的不可变案件读模型，包含：

* Case metadata。
* Evidence metadata 和可用 Artifact。
* Graph nodes/edges。
* Task 和 Blocker。
* Command summaries。
* Findings、hypotheses 和 confirmed facts。
* Audit 摘要和当前 InvestigationRun。

Status、Timeline、Notebook、Report、Investigation Review 和 Agent Tools 应逐步统一消费 CaseSnapshot，避免一次输出混合多个数据库时间点。

### 7.6 Evidence Gate

规则：

* LLM 输出默认属于 advisory、hypothesis 或 unverified。
* confirmed fact 至少关联一个当前 Case 中真实存在的 Evidence ID。
* Evidence ID 不存在、跨 Case 或路径不可恢复时，不能升级为 confirmed fact。
* Graph confirmed edge 同样必须有 Evidence ID。
* 报告 confirmed facts 只能从 Evidence Gate 的确定性输出生成。

### 7.7 Artifact Store 与 Audit Outbox

Artifact Store 统一管理 Raw Evidence、Command 输出、AI Context、Report、Review、Request Pack 和 Bundle。

写入协议：

1. 在当前 Case 内创建 staging 文件。
2. 完整写入并计算 SHA256。
3. 使用同一文件系统内 atomic rename 生成不可变 Artifact。
4. 在数据库事务中写入 Artifact metadata、领域变更和 Audit Outbox。
5. 事务提交后投影 `audit.log`。
6. 启动恢复时扫描 orphan Artifact 和未投影 Outbox。

Step 只有在数据库事务与 Artifact metadata 均完成后才能标记为 `completed`。

`audit.log` 是数据库 Audit Event 的投影和便携导出，不再作为与数据库并列的独立权威状态。

### 7.8 Process Supervisor

职责：

* 管理 PowerShell/cmd 进程和完整子进程树。
* stdout/stderr 边产生边落盘，避免 `capture_output=True` 全量驻留内存。
* 记录 started、running、finished、timed_out、crashed 和 cancelled。
* timeout 或取消时终止完整进程树。
* 无论成功、失败或 timeout，都生成 Command Record、部分输出、Evidence 和 Audit。

## 8. 数据权威与路径语义

### 8.1 SQLite

SQLite 是以下状态的权威来源：

* Case、Evidence metadata、Task、Graph、Command。
* Finding 和 confirmed Evidence link。
* InvestigationRun、Step 和 Tool Call。
* Artifact metadata。
* Audit Event 与 Outbox。
* Schema version 和 migration history。

### 8.2 文件系统

文件系统保存不可变内容：

* Raw Evidence。
* stdout/stderr。
* derived analysis。
* AI context。
* reports、reviews、packs 和 bundles。

### 8.3 路径

* 相对 `TRACEUSB_HOME` 的路径是可迁移身份。
* 当前绝对路径是每次运行时计算结果。
* 历史绝对路径只作为 observed path 审计快照。
* 所有 path resolution 必须限制在 `TRACEUSB_HOME` 或当前 Case 允许的目录内。

## 9. 状态机

### 9.1 InvestigationRun

```text
created → planning → running → completed
            │          ├→ waiting_input → resumed → running
            │          ├→ interrupted → resumed → running
            │          ├→ max_steps_reached
            │          ├→ failed
            │          └→ cancelled
            └→ planning_failed
```

### 9.2 Tool Call

```text
planned → validated → running → completed
                         ├→ blocked
                         ├→ failed
                         ├→ timed_out
                         ├→ cancelled
                         └→ outcome_unknown
```

已经完成的 Tool Call 不得因页面刷新、后端重启或 Run 恢复而重复执行。

## 10. 单步执行数据流

1. 用户目标创建 `InvestigationRun`。
2. Coordinator 获取一致的 CaseSnapshot。
3. Planner 返回结构化 Plan。
4. Coordinator 校验 Tool、参数、依赖和 Case 边界。
5. 在执行前保存 `planned/validated` Tool Call 和幂等键。
6. Tool handler 调用 Application Use Case。
7. Artifact Store、数据库领域状态与 Audit Outbox 完成提交。
8. Tool Call 更新为 completed、blocked、failed 或 outcome_unknown。
9. Coordinator 生成新 CaseSnapshot。
10. Planner 决定继续、等待资料、停止或生成报告。

## 11. 故障处理与恢复

### 11.1 MiniMax 不可用

Run 标记 `planning_failed` 或切换到显式 deterministic fallback。系统不得把 fallback 表述为 MiniMax 已完成规划。

### 11.2 非法 Tool 或 Evidence

不存在的 Tool、非法参数、跨 Case Evidence ID 或虚构 Evidence ID 必须被拒绝，不产生副作用，并写入 bounded warning。

### 11.3 缺少资料

Agent 创建 Blocker，说明：

* 缺少什么资料。
* 为什么阻塞当前 Step。
* 可接受的上传、粘贴或人工回答形式。
* 资料到达后恢复哪个 Run 和 Step。

新资料必须先进入 Evidence，再恢复 Run。

### 11.4 Command timeout 或取消

Process Supervisor 终止完整进程树，保存已经产生的 stdout/stderr，生成 Evidence 和 Audit，并将 Tool Call 标记为 `timed_out` 或 `cancelled`。

### 11.5 程序异常退出

启动恢复发现遗留 `running` 状态时，将其转为 `interrupted`。系统从最后一个完成提交的 Step 恢复，不重复执行 completed Tool Call。

### 11.6 磁盘或数据库失败

磁盘写满、SQLite lock 或 rename 失败时，Step 不得标记 completed。恢复过程使用 Artifact staging、Outbox 和幂等键进行 reconciliation。

### 11.7 最大步数

达到 10 步后进入 `max_steps_reached`，保存阶段总结、Evidence refs、Blocker 和建议。不得静默启动新的 Agent Loop。

### 11.8 结果未知的非幂等操作

Command、Task transition 和 Graph commit 的结果不明确时，禁止自动重复执行。系统先检查数据库记录、Artifact 和进程状态，再创建新的 Tool Call。

## 12. AI Console

AI Console 是默认调查入口，并按 Case 和 Run 隔离状态。

### 12.1 调查目标

显示：

* Active Case。
* 用户调查目标。
* Run ID 和状态。
* MiniMax 或 deterministic planning 模式。

### 12.2 实时调查过程

创建 Run 后立即返回 `run_id`。前端通过 SSE 或 polling 获取 Plan、Step 和 Tool Call 更新，不等待整轮执行结束。

### 12.3 Tool Call 卡片

每个卡片展示：

* 状态、耗时和 Tool version。
* 输入参数摘要。
* 输出摘要。
* Evidence ID。
* Artifact 路径与 SHA256。
* Audit ID。
* 打开 Graph、Raw Evidence、stdout/stderr 或 Report 的入口。

### 12.4 Blocker 与补充资料

进入 `waiting_input` 后，对话输入区域展示明确问题，并支持上传、粘贴或人工回答。资料成为 Evidence 后，恢复原 Run。

### 12.5 操作员控制

当前原型不增加审批 gate，但支持：

* 停止 Run。
* 恢复 interrupted Run。
* 重试符合策略的失败步骤。
* 查看完整 Tool Call、Command 和 Evidence。
* 跳转到 inspector。

### 12.6 Case 隔离

切换 Case 时，Conversation、Run、Search、Preview、Command、Artifact Viewer 和 Progress Note 必须全部按 Case 隔离。客户端提交的旧 Case context 不得成为后端可信上下文。

## 13. 逻辑 API

目标接口语义：

* `POST /api/agent/runs`：创建 InvestigationRun，快速返回 `run_id`。
* `GET /api/agent/runs/{run_id}`：读取 Run、Plan、Step 和 Tool Call 当前状态。
* `GET /api/agent/runs/{run_id}/events`：SSE 事件流；polling 作为 fallback。
* `POST /api/agent/runs/{run_id}/inputs`：提交用户回复或已导入 Evidence 引用。
* `POST /api/agent/runs/{run_id}/resume`：恢复 waiting/interrupted Run。
* `POST /api/agent/runs/{run_id}/cancel`：停止 Run。
* `GET /api/cases/{case_id}/agent/runs`：读取当前 Case 的 Run history。

Agent 内部调用 Application Use Case，不通过这些 HTTP endpoint 回调自身。

## 14. 测试策略

### 14.1 单元测试

* InvestigationRun 和 Tool Call 状态机。
* Evidence Gate。
* Planner output validation。
* Tool Schema、幂等和依赖关系。
* Artifact path containment 和 SHA256。

### 14.2 故障注入

* Artifact 写入失败。
* atomic rename 失败。
* SQLite commit/lock 失败。
* Audit Outbox 投影失败。
* MiniMax timeout 或非法 JSON。
* Command timeout、进程树残留和后端中断。

### 14.3 集成测试

* 多步骤 Coordinator。
* waiting_input → Evidence import → resume。
* interrupted → resume。
* completed Tool Call 不重复执行。
* outcome_unknown 不自动重复非幂等操作。

### 14.4 前端测试

保留现有 source-state 守护测试，同时新增：

* Vitest + React Testing Library 真实组件测试。
* Case 切换竞态测试。
* Agent Run history 和恢复测试。
* Tool Call 实时更新测试。
* 结构化 API error 测试。

### 14.5 运行时验证

* Backend full tests。
* Frontend runtime tests 和 build。
* Portable smoke。
* Relocation smoke。
* 实际 extracted `TraceUSB.exe` 启动验证。
* 真实 SSD / Windows 10/11 跨主机授权验证。

## 15. Golden Scenario 验收标准

1. 用户提交一次调查目标后获得 `run_id`，系统开始推进。
2. Plan、Tool Call 和 Command 状态持续可见。
3. 所有 confirmed fact 引用当前 Case 中存在的 Evidence ID。
4. Evidence 不足时创建 Blocker，不由 AI 猜测补全。
5. 补充资料保存为 Evidence，并恢复同一个 Run。
6. 后端在任意 Step 重启后，completed Tool Call 不重复执行。
7. Command timeout 后仍保留部分输出、Evidence 和 Audit。
8. 达到 10 步后保存阶段总结。
9. 切换 Case 后不存在 Conversation、Evidence、Command 或 Run 状态污染。
10. MiniMax API Key 不出现在 UI、日志、Artifact、Audit 或报告。
11. 盘符变化后 Artifact 可以通过相对路径恢复。
12. 最终生成 Investigation Review、Final Report Draft 和 Evidence Bundle。

## 16. 实施分段

### Phase 0：统一分支与可信基线

* 建立唯一 integration baseline。
* 对比两组 report-polish 实现。
* 冻结能力和 release evidence 声明。
* 运行 full tests、frontend build、portable smoke 和 relocation smoke。
* 生成可追溯 baseline checkpoint。

### Phase 1：Durable InvestigationRun + Tool Registry Core

* 引入 Run/Step/Tool Call schema 和 migration。
* 实现状态机、幂等、CaseSnapshot 和 Evidence Gate。
* 建立 Planner Port 和 typed Tool Registry。
* 不在本 Phase 扩展全部业务 Tool。

### Phase 2：AI Console + 实时状态

* 引入单路由、单页面挂载的 AI Console。
* 实现 Run history、SSE/polling、Case isolation 和结构化错误。
* 现有页面继续作为 inspector。

### Phase 3：接入完整调查工具链

按独立 vertical slice 接入：

* Evidence intake/search。
* Graph/Task/Blocker。
* Customer Request/Reply。
* NAT Trace。
* Windows Quick Triage 和 AI Direct Command。
* Investigation Review、Report 和 Evidence Bundle。

### Phase 4：Portable/SSD 与真实 Pilot

* Artifact/Audit reconciliation。
* Process Supervisor 和实际 EXE smoke。
* immutable release payload 与 mutable state 隔离。
* 真实 SSD、盘符变化和 Windows 10/11 跨主机验证。
* 使用脱敏真实日志或授权演练验证 Golden Scenario。

## 17. 迁移原则

1. 保持现有 API 与 Artifact contract，新增 facade 后再逐步迁移内部实现。
2. 每个 Phase 和 vertical slice 单独设计、计划、测试和提交。
3. 新 Agent Tool 调用 Application Use Case，不直接依赖旧 API route。
4. 旧页面在新 Console 验证完成前继续可用。
5. 不以移动文件或重命名目录冒充架构重构；每次重构必须改善边界、测试或恢复语义。
6. 不删除历史 negative evidence。
7. 每个完成声明必须附带当前 checkout 的新验证证据。

## 18. 后续文档与计划

本文档批准后，下一份实施计划只覆盖 Phase 0：统一分支与可信基线。

Phase 1 至 Phase 4 必须在前一 Phase 验证完成后，分别创建独立 design spec 和 implementation plan，不在 Phase 0 计划中提前实现。
