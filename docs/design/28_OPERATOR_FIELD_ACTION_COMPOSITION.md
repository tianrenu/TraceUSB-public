# 28_OPERATOR_FIELD_ACTION_COMPOSITION.md：Operator Field Action 组合契约

## 1. 目标

验证 TraceUSB 是否能用现有 Task、Confirmation、Customer Request Pack、staged attachment / Evidence import 和 Task resume 表达并恢复 Human-as-Field-Interface 动作。

本切片不建立第二套任务状态机，不新增 Task terminal enum，不自动操作路由器、防火墙或物理设备，不实现商业策略 5A。

## 2. 组合审计结论

现有能力已经具备：

* `task_create / task_block / task_resume / task_transition` 的 durable lifecycle；
* `confirmation_request / confirmation_status_read` 的跨 Run 人工决定；
* Request Pack 的 blocker 聚合；
* staged attachment 的 Case-bound import、Evidence ID、SHA256 与 Audit；
* 只有新 Evidence 通过 current Case Gate 后才能恢复 Task。

但现有 `task_create` 只有 `title` 与 `blocker_reason`。Request Pack 只能把 blocker 转换为泛化 question / why，不能 deterministic 区分或展示：

1. 为什么必须由人执行；
2. 目标设备、位置或责任人；
3. preservation warning；
4. 操作步骤和停止条件；
5. required return artifacts 与 provenance；
6. authorization requirements；
7. failure / blocker / Evidence-loss recording。

把七类信息压进自由文本可以“写出来”，但无法可靠验证、投影或恢复，因此组合存在最小语义缺口。

## 3. 推荐最小扩展

不新增 `field_action_request` Tool。给现有 `task_create` 增加可选、完整的 `field_action` 对象：

* `why_human_required`
* `target`
* `preservation_warning`
* `steps[]`
* `stop_conditions[]`
* `required_returns[]`
* `authorization_requirements`
* `failure_recording`
* `schema_version = traceusb.field_action.v1`

约束：

1. `field_action` 要么完全不存在，要么所有字段完整有效。
2. 只允许用于 blocking initial status：`blocked | waiting_customer | waiting_authorization`。
3. 每个字符串和数组都有 bounded length / count；字符串不得为空或带首尾空白，避免 wire input 与 durable canonical input 隐式归一化后分叉。
4. metadata 继续作为 existing Task create arguments 写入 deterministic `agent.task.created` Audit；不新增数据库列或 migration。
5. legacy `task_create` input absence 保持原行为和 replay contract。
6. Customer Request Pack 从匹配 Task create Audit 的 arguments 投影结构化 Field Action；无 metadata 的 legacy item 保持 v1 输出。
7. Field Action 是 workflow instruction，不是 Evidence 或 confirmed fact。
8. `task_create` 的 context normalization 必须显式补 `field_action=null`，保证省略该字段的 legacy wire input 与 Pydantic default canonical 一致。

## 4. Confirmation 与 Evidence recovery

* `waiting_authorization` 动作可以额外调用既有 `confirmation_request`。Confirmation 仍是 workflow decision，不执行动作。
* Operator 完成现场动作后，通过现有 Browser Upload / staged attachment 接入材料。
* Runtime 使用 `staged_attachment_list` 与 `evidence_import_staged[_batch]` 生成 Evidence。
* `task_resume` 必须引用新 Evidence；没有 Evidence、cross-Case Evidence 或 tampered Evidence 继续 fail closed。
* `task_transition(completed)` 仍要求 Evidence IDs。

Field Action metadata 不自动 resume、不自动确认现场成功，也不把 Operator 描述升级为事实。

真实 provenance 由 staged attachment / Evidence import 的 Case binding、source、time、SHA256 和 Evidence ID 承载，不复制进 Field Action 形成第二事实源。若现场动作造成实际 Evidence loss，必须通过既有 `task_transition(failed, reason)` 或 Evidence-backed Claim 记录；`failure_recording` 只是执行前 instruction。

## 5. Request Pack 投影

带 Field Action 的 request item 必须展示全部八个字段，并保留：

* Task ID
* Task create ToolCall source ref
* related Evidence IDs
* `advisory=true`
* `confirmed_fact=false`

Markdown 必须明确 required returns 至少包含采集时间、设备身份和原始文件/截图/日志要求；具体内容由 Agent 提交的 bounded metadata 决定。

Request Pack 读取 `list_audit_events()`，只接受 current Case 中 `action_type=agent.task.created` 且 `target=task_id` 的唯一 Audit。投影前必须验证：

* `details.schema_version=traceusb.runtime_task_mutation.v1`
* `details.tool_name=task_create`
* `details.tool_call_id == task.source_ref`
* `details.task_after.task_id/source_ref` 与当前 Task 一致
* `details.arguments.field_action` 通过完整 v1 schema validation

无匹配、多匹配、malformed 或 authority mismatch 时不得投影 structured Field Action，只退化为 legacy advisory item并给出 warning。

## 6. 验收

1. Legacy `task_create` 和旧 Request Pack tests 不变。
2. incomplete field action、空 steps/returns/stop conditions、ready task 携带 field action 均在 wire validation 阶段拒绝。
3. structured blocking Task exact replay 不重复 Task/Audit。
4. Request Pack JSON/Markdown deterministic 展示全部 Field Action 字段。
5. Field Action metadata 不进入 Evidence、Claim、Graph 或 confirmed fact。
6. Confirmation、staged import、Evidence-gated resume 使用既有 authority，不复制状态机。
7. malformed/unmatched Task Audit 不得伪造 structured Field Action；最多退化为 legacy advisory item并给出 warning。
8. focused/full/frontend/portable/governance Gates 有真实验证证据。
