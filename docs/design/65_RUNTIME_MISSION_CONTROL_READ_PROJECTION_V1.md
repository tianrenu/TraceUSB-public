# Runtime Mission Control Read Projection v1

状态：`implemented-local-source`

更新时间：2026-08-01

## 1. 目的

`AI Investigation Mission Control` 将当前 Case 的调查目标、Evidence 覆盖、已验证
Claim、Task/Blocker、Runtime Run、Confirmation/Action Approval 和报告交付状态压缩成
一个可恢复的操作员视图。它是 **workflow projection**，不是新的 Evidence、Claim、
Task 或 Run authority。

第一阶段的目标是让操作员打开 `AI Investigation Console` 后先回答：

* 本案件正在调查什么；
* AI/Runtime 当前处于哪一个阶段和状态；
* 当前已有多少可追溯输入和 Evidence-backed Claim；
* 为什么暂停、是否存在待确认/待审批事项；
* 下一步建议是什么，以及它是否需要操作员明确行动。

## 2. 权威与边界

Mission 由 `backend/app/services/mission_control.py` 确定性重建，来源仅包括：

1. 当前 Case 的 `case.db` 与现有 `build_case_status`；
2. `case.bootstrap.completed` Audit authority；
3. 当前 Case 的 durable verified Claim adapter（Claim/Evidence/ToolCall/Audit integrity
   Gate）；这是 `coverage.verified_claim_count` 与 Console Findings confirmed count 的
   唯一权威来源；
4. 现有 Graph 中的节点/边只作为补充 workflow projection，不作为 verified Claim
   authority；
5. 现有 Codex Runtime Run History 的只读 authority mapper；
6. 现有 Confirmation / Action Approval 的只读 authority list；
7. 现有报告、归档 Audit action。

客户端不能提交 Mission 状态，模型不能写 Mission 状态。读取接口不会调用 MiniMax、
执行 Command、创建 Evidence、Claim、Task、Audit 或 Artifact。

所有返回对象固定带有：

```json
{
  "advisory": true,
  "confirmed_fact": false,
  "requires_operator_decision": true,
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

因此 `phase`、`status`、coverage 数值、0 条记录、blocker 和 `next_actions` 都只能
表示当前 Case workflow 的确定性观察，不能单独证明主机感染、恶意性、事件归因或安全。

## 3. Schema

接口：

```text
GET /api/cases/{case_id}/mission
```

`GET /api/cases/{case_id}/notebook` 同时包含同一版本的 `mission`，便于 Notebook 与
Console 使用同一份 snapshot。

版本：`traceusb.mission_control.v1`

核心字段：

| 字段 | 语义 |
| --- | --- |
| `objective` | 当前 Case bootstrap 中的调查目标；pending/invalid 时为空 |
| `phase` | `intake → collection → correlation → conclusion → delivery` 的 advisory 阶段 |
| `status` | `idle / running / waiting_input / blocked / completed / degraded` |
| `run_summary` | 当前 Case bounded Run 总数、活动数、terminal 数、`outcome_unknown` 数和完整性状态；`latest_run_ref` 只提供最新 Run 的 durable `run_id`、`status`、更新时间和 `/api/agent/runs/{run_id}` poll 引用 |
| `coverage` | Evidence、verified Claim、Task、Command、Graph 和交付 Audit 的计数 |
| `blockers` | 既有 Task blocker、Run outcome_unknown 和 authority warning 的 bounded projection |
| `pending_confirmations` | 现有 Confirmation authority 的 pending/invalid 计数 |
| `pending_approvals` | 现有 Action Approval authority 的 pending/invalid/orphaned 计数 |
| `next_actions` | 从现有 Notebook guidance 产生的 advisory 建议，必须显式操作员行动 |
| `authority` / `warnings` | bootstrap、Claim、Run History、Graph projection 的状态和 fail-closed 警告 |

### 3.1 phase 映射

* `intake`：当前 Case 没有 Evidence；
* `collection`：已有 Evidence，但尚未观察到 Command/Graph/analysis audit；
* `correlation`：观察到 Command、Graph 或 deterministic analysis audit；
* `conclusion`：存在 Evidence-gated verified Claim 或 Investigation Review Audit；
* `delivery`：存在 Final Report 或 Case Archive Audit。

这是操作流程阶段，不是事实结论。Graph 中普通 IOC/资产节点不会直接增加 verified
Claim 数；`coverage.verified_claim_count` 只由 durable Claim adapter 在 Evidence Gate
通过时计算。Claim authority 不可用时计数安全归零并加入
`mission.claim_projection_unavailable` warning；Graph 不能作为回退事实来源。

### 3.2 status 映射

优先级从高到低：

1. authority/Claim/history/Graph warning 存在时为 `degraded`（bootstrap 尚未完成只显示
   `bootstrap_pending`，不把空案件伪装成系统故障）；
2. Run 为 `interrupted` 时为 `blocked`，并添加 `runtime_run_outcome_unknown`；
3. Run 为 `waiting_input` 时为 `waiting_input`；
4. 有活动 Run 时为 `running`；
5. 有 Task blocker、pending Confirmation 或 pending Approval 时为 `blocked`；
6. phase 为 `delivery` 时为 `completed`；
7. 其他情况为 `idle`。

### 3.3 authority warning

读取错误采用 fail-closed：不会从浏览器状态、旧叙事或模型文本构造替代事实。典型 warning
包括：

```text
mission.bootstrap_pending
mission.bootstrap_authority_invalid
mission.run_history_degraded
mission.confirmation_authority_degraded
mission.approval_authority_degraded
mission.claim_projection_unavailable
mission.graph_projection_unavailable
```

## 4. Console 体验

Console 在 composer 之前显示 Mission header：

* objective 与当前 phase/status；
* Evidence、Verified Claim、Task、Command、Run、Blocker 计数；
* pending Confirmation/Approval 与 authority warning 数；
* 一个 advisory next action；
* 刷新、加载、不可用和 degraded 状态；
* 中文默认、English 完整支持。

Mission header 不会自动发送 objective，不会因读取 projection 创建 Run，也不会把建议按钮
变成命令执行入口。最新 Run 只显示为可定位的引用；active/terminal、terminal result 和
process-local task 状态继续由 `/api/agent/runs/{run_id}` 单一负责，Mission 不复制这些
字段。操作员点击“查看 Run 工作台”时，Console 只恢复/读取现有 Run 并滚动到现有
Run stream，不创建新 Run。Run reference 的状态使用双语 catalog 渲染，更新时间按当前
locale 格式化但保留原始 ISO tooltip；非法时间安全回退原文。继续调查仍通过现有 composer
和既有 Runtime policy。

## 5. 明确不做

* 不创建 `mission` 持久化表或第二套 Agent Loop；
* 不新增 Runtime Tool（exact Registry 仍为 42）；
* 不自动推进 Run、不自动重试 Command、不自动创建 Task；
* 不改变 `prototype_full_access` 默认 profile 或 commercial 5A opt-in 语义；
* 不把真实客户、物理跨主机、Windows 10 Guest 以外未验证环境写成已验证；
* 不把 Mission phase/status/coverage/next action 作为 Evidence 或 confirmed Claim。
* 不在 Mission 中复制 Runtime endpoint 的 `terminal` 或 terminal result 判定；跨投影一致性
  以 durable `run_id/status` 和现有 `/api/agent/runs/{run_id}` authority 为准。

## 6. 后续迁移入口

后续若实现人工 bounded advance、暂停/恢复或 handoff，必须继续从本设计的 read projection
读取状态，并由现有 Runtime Run/Tool/Audit authority 作为 single writer。只有在 replay、
cancel、预算、5A、live MiniMax 和恢复 Gate 完整后，才可评估 policy-bound auto-advance。
