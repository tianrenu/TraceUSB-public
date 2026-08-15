# TraceUSB Commercial High-Risk Action Policy 5A（Codex preliminary）

## 1. 目的

本设计把用户已经确认的商业高风险动作策略 5A 转换为机器可执行的产品边界：

1. 读取、Evidence 检索和普通采集可以自动执行。
2. 会改变目标主机状态的命令或 Tool 必须获得明确确认。
3. 凭据使用、横向移动、主机隔离、进程终止、破坏数据或影响可用性的动作必须逐项确认。
4. 每次确认记录动作、目标、风险、Evidence / Task refs、操作者、决定、时间和实际结果。

本切片不改变当前 `Initial Full-Access Prototype` 的默认行为。当前树默认
`prototype_full_access`；只有显式启用 `commercial_5a` 时才强制 Policy Gate。

## 2. 当前事实与不可混淆边界

当前 TraceUSB 已有：

- Codex CLI-derived Runtime、10-step Agent Loop 和 exact 25-tool Registry；
- `windows_command_execute`；
- ToolCall replay / recovery、`outcome_unknown` 与 session revoke；
- `confirmation_request` / `confirmation_status_read` conversational confirmation；
- case-local Command / Evidence / Audit single-writer。

现有 conversational confirmation 只是调查 workflow state：

- 它由模型显式调用，因此模型可以不调用；
- 它不绑定后续 exact command digest；
- approved decision 不会被一次性消费；
- resolve API 不执行 requested action；
- 它不能证明商业安全 Policy Gate 已实现。

5A 必须建立独立 authority、状态机和 Audit，不能改名复用或扩大现有
`AgentConfirmationRecord` 的语义。

## 3. 威胁模型

### 3.1 需要阻断的失败模式

1. 模型直接调用危险命令，绕过“先询问”提示词。
2. 操作员批准动作 A，模型把批准用于动作 B、不同目标或不同参数。
3. 一个宽泛批准被重复用于多个主机、多个进程或多个命令。
4. 批准后命令文本、shell、timeout、cwd、target 或 Evidence / Task refs 被修改。
5. 两个并发 Run 同时消费同一个批准。
6. Backend / Runtime 在批准消费或命令启动附近崩溃，恢复后自动重复副作用。
7. pending、rejected、expired、orphaned、tampered 或已消费批准被当作有效。
8. 只给 Runtime 加 Gate，但 `/api/commands/run`、Playbook 或 legacy path 仍可绕过。
9. Policy profile 被静默降级，UI 仍显示商业安全状态。
10. request / resolve / consume / result Audit 与 DB authority 不一致。
11. raw command、API Key、token 或 capability 进入 Audit / log / report。
12. 将 Policy approval 误当作 Evidence、Claim、Graph 或 confirmed fact。

### 3.2 不承诺解决

- 不用正则表达式证明任意 PowerShell / cmd 命令绝对无副作用；
- 不实现通用 PowerShell AST 沙箱；
- 不实现 RBAC、远程身份认证、电子签名或双人审批；
- 不实现 credential vault、JIT credential issuance 或 lateral movement engine；
- 不阻止拥有本机管理员权限的人修改 TraceUSB 文件、环境变量或进程；
- 不把 5A 当作默认脱敏、命令白名单或 Internet-exposed service hardening。

## 4. 架构选择

### 4.1 选择：中央强制 Gate + 独立 Action Approval authority

新增：

```text
ActionPolicyProfile
ActionRiskAssessment
ActionApprovalRecord
ActionPolicyService
```

Gate 放在任意 model/operator-controlled Windows command 进入 `subprocess`
之前的中央 command execution 边界。Runtime、Direct Command API 和 Playbook
最终都必须经过该边界。

仓库中其它 process creation 必须进入显式治理清单：

- `agent_runtime_process.py`：TraceUSB control-plane Runtime 子进程，不是目标主机调查动作；
- `evtx_events.py`：固定内嵌、只读、输入受限的 EVTX converter，作为
  vetted internal collection；
- `command_process.py`：只能由已经通过 Policy Gate 的 `command_executor.py`
  cancellation path调用。

新增静态守卫测试枚举整个 `backend/app/` 的 `subprocess` / `Popen` /
`create_subprocess_*`，任何新 process creation 文件必须显式进入上述 closed
inventory 并说明 authority；否则测试失败。5A 不做 OS-level CreateProcess hook。

模型不需要、也不能通过“忘记调用某个 approval Tool”绕过 Gate。Runtime
Tool 数保持 exact 25；`windows_command_execute` 增加 additive policy context，
不新增 model-visible Tool。

### 4.2 拒绝的替代方案

1. **复用 conversational confirmation**：语义和 authority 均不足，拒绝。
2. **新增 `approval_request` model Tool**：模型可以不调用，拒绝。
3. **只在 AI Console 前端拦截**：HTTP / MCP / legacy 可绕过，拒绝。
4. **只维护危险命令 denylist**：未知命令可能被错误自动允许，拒绝。
5. **立即把当前默认切到 commercial**：会静默改变 Initial Full-Access Prototype
   和大量既有验证契约，拒绝。

## 5. 产品配置

新增闭集配置：

```text
TRACEUSB_ACTION_POLICY_PROFILE=prototype_full_access|commercial_5a
```

规则：

- 缺省为 `prototype_full_access`，保持当前原型行为；
- 非闭集值启动失败，不能回退到 Full Access；
- launcher 显式 allowlist 该变量；
- profile 不进入 Command child environment；
- readiness / AI Console 显示当前 profile；
- UI 不提供运行时降级开关；
- approval request 绑定 `policy_version` 和 profile；消费时 profile/version
  不一致即 fail closed。

未来公开稳定版是否把默认值改为 `commercial_5a` 是独立 release decision；
本切片只实现能力，不自动改变当前默认。

## 6. 风险分类

### 6.1 分级

```text
auto_collect
state_change
critical
```

`critical` categories：

```text
credential_use
lateral_movement
host_isolation
process_termination
destructive_write
availability_impact
security_control_change
```

### 6.2 Fail-closed 分类原则

1. 高置信 critical marker 优先标记 `critical`。
2. 明确 mutation marker 标记 `state_change`。
3. version-controlled built-in collection（当前为 Windows Quick Triage 固定步骤和
   fixed EVTX converter）按 command/script digest进入 curated vetted set；
   digest 漂移后不再自动继承。
4. 通用 AI command 只有在每个片段都属于受限 read/collection grammar 时才是
   `auto_collect`。允许只读 cmdlet/executable 与只读 pipeline transform 的组合，
   例如 `Get-* | Select-Object | Where-Object | Sort-Object | Measure-Object |
   ConvertTo-Json`，以及经过逐片段校验的 `hostname & ver & whoami /all`。
5. `Invoke-Expression` / `iex`、`-EncodedCommand`、dynamic call operator、命令替换、
   assignment、redirection、`Out-File` / `Set-Content` / `Add-Content`、未知
   executable、外部写入，或任何不能证明所有片段只读的复合脚本一律降为
   `state_change`，而不是自动允许。
6. classifier 只决定“是否需要批准”和风险标签，不宣称理解命令全部语义。

这不是 prototype command allowlist；它只在 `commercial_5a` profile 下决定是否
需要人工批准。Full Access profile 不被该分类器阻断。

### 6.3 动作绑定

approval 的 canonical action digest 至少覆盖：

```text
policy_version
profile
tool_name / origin
command_text exact bytes
shell_type
timeout_seconds
resolved cwd relative to TRACEUSB_HOME
target
purpose
sorted Evidence refs
sorted Task refs
```

`approval_id` 本身不进入 action digest。任何字段改变都需要新批准。

## 7. Runtime Tool 输入

`WindowsCommandExecuteInput` additive 增加：

```json
{
  "target": "",
  "purpose": "",
  "evidence_ids": [],
  "task_ids": [],
  "policy_approval_id": null
}
```

兼容规则：

- prototype profile 下旧三字段调用保持有效；
- commercial profile 下 `auto_collect` 不要求 approval context；
- 需要批准时，`target`、`purpose` 和至少一个有效 Evidence / Task ref 必须存在；
- Evidence / Task refs 必须属于 current Case；
- protected Runtime secret 出现在输入时继续 fail closed。

## 8. Action Approval 数据模型

独立 `action_approvals` table，核心字段：

```text
approval_id
case_id
source_type
source_ref
source_run_id
source_tool_call_id
tool_name
policy_version
policy_profile
action_digest
action_json
target
purpose
risk_tier
risk_categories_json
risk_summary
evidence_ids_json
task_ids_json
status
operator_label
decision_note
request_audit_id
resolve_audit_id
consume_audit_id
result_audit_id
consuming_source_ref
result_status
created_at
resolved_at
approval_expires_at
consumed_at
result_at
```

状态闭集：

```text
pending
approved
rejected
consumed
```

`expired` 是 `approved + approval_expires_at < now` 的派生无效状态，不在 read
路径写 DB。批准默认 30 分钟有效，且只能消费一次；consume事务必须使用服务端当前
时间重新校验TTL，不能信任caller或request-time缓存。

## 9. 状态机

```mermaid
stateDiagram-v2
    [*] --> AutoAllowed: auto_collect
    [*] --> Pending: state_change / critical
    Pending --> Approved: operator approve
    Pending --> Rejected: operator reject
    Approved --> Consumed: exact one-time consume
    Approved --> Expired: TTL exceeded
    Consumed --> ResultRecorded: completed / failed / outcome_unknown
    Rejected --> [*]
    Expired --> [*]
```

约束：

- first decision wins；
- approved 只允许 exact action digest 一次消费；
- consume 在命令进程创建前用 `BEGIN IMMEDIATE` 完成；
- consuming source type必须与request source type一致；Runtime approval不能被
  Direct API消费，反之亦然；
- consume 成功后即使进程未启动或结果未知，也不得复用 approval；
- 并发消费只有一个成功；
- SQLite busy / lock conflict必须映射为安全失败，不能继续创建process；
- request、resolve、consume 和 result 各有确定性 Audit authority；
- Audit mirror failure 在相应边界 fail closed。

## 10. Runtime 行为

### 10.1 首次危险调用

`windows_command_execute` 在 durable ToolCall 已进入 RUNNING 后执行 Policy
preflight：

1. classifier 判定需要批准；
2. 无 approval ID 时创建 exact Action Approval request；
3. 返回 completed `ToolOutcome`：

```text
content_type=policy_action_approval_request
executes_command=false
approval_id=<server issued>
```

4. 强制 revoke 当前 MCP session，形成 cross-Run barrier；
5. 不创建 Command / Evidence / Claim / Graph。

completed 表示“Policy request 已完成落盘”，不是 command 已执行。

### 10.2 操作员决定

case-local HTTP API：

```text
GET  /api/agent/action-approvals
GET  /api/agent/action-approvals/{approval_id}
POST /api/agent/action-approvals/{approval_id}/resolve
```

resolve 输入：

```text
case_id
decision=approved|rejected
operator_label
note
```

resolve 不执行命令、不自动启动 Run、不产生 Evidence 或 confirmed fact。
`operator_label` 是本地操作员自报标签，不是认证身份、数字签名、RBAC subject或
双人审批证明；UI和Audit必须诚实显示该边界。

### 10.3 后续执行

新 Run 使用相同 exact action 加 `policy_approval_id`：

1. 重新验证 profile/version、Case、source authority、action digest、Evidence /
   Task refs、decision、TTL 和未消费状态；
2. `BEGIN IMMEDIATE` 一次性 consume；
3. 创建 consume Audit；
4. 才允许创建 Windows process；
5. 命令完成、失败或 `outcome_unknown` 后记录 result Audit 和 Command/Evidence refs。

pending 返回 approval-pending barrier；rejected、expired、mismatch、orphaned、
tampered、consumed 返回 durable FAILED，不执行命令。

## 11. Direct Command 与 Playbook

中央 executor 必须保证：

- `/api/commands/run` 不能绕过 commercial profile；
- Runtime path 不能绕过；
- Windows Quick Triage 的明确 read-only collection 在 commercial profile
  下通过versioned command digest vetted set继续自动运行；
- fixed EVTX converter属于vetted internal `auto_collect`，不是任意command入口；
- 未来新增 command caller 若没有 Policy context，在 commercial profile 下也必须
  被中央 Gate 分类并阻断，而不是默认放行。

Direct Command API additive 接受相同 policy context。首次危险调用返回 HTTP
`428 Precondition Required` 和 bounded approval metadata；retry 携带
`policy_approval_id`。

## 12. Audit 与 Evidence 语义

Audit actions：

```text
policy.action.requested
policy.action.resolved
policy.action.consumed
policy.action.result_recorded
```

Audit 必须包含：

- policy version/profile；
- action digest；
- bounded/redacted action summary，不记录 API Key；
- target、risk tier/categories；
- Evidence / Task refs；
- source Run / ToolCall / API command ref；
- self-declared operator label、decision、timestamps；
- consuming ToolCall / Command / Evidence / result disposition。

Approval、decision 和 Audit 都是 workflow/security control state，不是 Evidence、
Claim、Graph 或 confirmed fact。

## 13. UI

AI Console 新增独立 `High-risk action approvals` 区域，不与
`Operator confirmations` 混合：

- 当前 Policy profile 明显展示；
- pending / approved / rejected / consumed / expired 状态；
- risk tier/categories、target、purpose、Evidence / Task refs；
- bounded command preview 和 action digest；
- approve/reject Modal 必须输入 self-declared operator label，支持 decision note，
  并明确它不是认证身份；
- approved UI 明确显示 30-minute、one-action、one-use；
- consumed 显示实际 Command / Evidence / result；
- orphan/tamper/conflict 不伪装为可批准记录。

Command Center 对 HTTP 428 显示 approval ID 和跳转提示；不在前端自行执行重试。

## 14. Replay / Recovery

1. 已完成的 request ToolCall replay 返回原 request，不创建第二条。
2. request DB 已提交但 Audit mirror 失败：`outcome_unknown`、session revoke、禁止
   自动重建为已批准。
3. resolve exact replay 只允许相同 decision/operator/note，并可修复 Audit mirror。
4. consume 是一次性事务；同 approval 并发消费只有一个成功。
5. consume DB transaction 是authority；consume Audit mirror失败时不启动process，
   approval仍保持consumed并返回`outcome_unknown`，禁止复用。
6. consume 后 Runtime crash：approval 保持 consumed；ToolCall/Command 走既有
   `outcome_unknown` reconciliation，禁止重执行。
7. result Audit mirror 失败发生在主机副作用之后：Runtime outcome 必须保持
   `outcome_unknown`，不能把局部成功写成完整成功。
8. completed policy-request ToolCall replay只返回原request，不要求CommandRecord，
   不再次创建request、consume或执行；`COMMAND + COMPLETED`不能被解释为命令成功，
   必须同时检查`content_type`与Command/Evidence authority。
9. completed execution ToolCall replay 不再次 consume 或执行。

Policy request会结束当前Run的command path；后续批准执行发生在新Run，因此一次危险
动作至少产生request和execution两个ToolCall，但不在同一Run内消耗两个step。

## 15. 迁移与兼容

- case DB schema V5 新增 table，不修改旧 confirmation table；
- 新建 Case 直接创建 V5；
- 旧 Case 通过现有 backup + checksum + migration Audit 升级；
- prototype profile 的既有 API、Runtime probes、Golden Scenario 和 portable smoke
  结果不应改变；
- commercial profile 使用独立 synthetic Case 测试；
- M6 legacy cleanup 不在本切片执行。

## 16. 验收标准

### Backend

1. classifier critical/state-change/auto/unknown/obfuscated cases。
2. curated Quick Triage / fixed EVTX digest 与只读pipeline组合；digest漂移和
   `iex`/redirection/encoded/dynamic invocation强制升级。
3. prototype profile 完全兼容旧命令调用。
4. commercial read-only collection 自动执行。
5. commercial state-change/critical 无 approval 时绝不启动 process。
6. request exact replay、first-wins resolve、server-time TTL、tamper、cross-Case、orphan、
   concurrent consume。
7. approval 不能复用于不同 command/target/timeout/cwd/refs或不同source type。
8. rejected/expired/consumed approval 不执行。
9. consume-before-process、audit-mirror failure和crash/recovery fail-closed。
10. Runtime、Direct API 和 Quick Triage 不存在任意command绕过。
11. process creation inventory守卫覆盖`command_executor`、`command_process`、
    `agent_runtime_process`和fixed EVTX converter；新增未知spawn点测试失败。
12. request/resolve/consume/result Audit 与 secret scan。

### Frontend

1. 独立 Policy approval list/card/modal。
2. profile、risk、target、refs、TTL、one-use 状态可见。
3. orphan/tampered/error 不显示成功。
4. Command Center 处理 HTTP 428。

### Release

1. existing prototype full regression。
2. commercial synthetic end-to-end probe。
3. frontend UI-state + build。
4. embedded portable build/smoke。
5. strict manifest / source hash / docs governance / `git diff --check`。

## 17. 完成声明边界

只有 threat model、schema、central Gate、Runtime/Direct/Playbook coverage、UI、
Audit、replay/recovery 和完整回归 Gate 全部通过后，才能把 README 中
“5A 实现未开始”升级为“implemented / opt-in verified”。

即使完成，也不能宣称：

- RBAC / multi-user approval；
- code signing / tamper-resistant enforcement；
- 默认脱敏；
- credential vault；
- 真实客户现场 5A 已验证；
- physical cross-host 已完成。
