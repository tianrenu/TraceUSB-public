# TraceUSB Commercial High-Risk Action Policy 5A implementation plan

## 目标

按
`docs/superpowers/specs/2026-07-26-traceusb-commercial-high-risk-policy-5a-design.md`
实现 opt-in、中央强制、可审计、一次性消费的 5A Policy Gate，同时保持当前
`prototype_full_access` 默认行为和 exact 25-tool boundary。

## Task 1：设计与外部审查

1. 完成 Codex preliminary threat model / state machine。
2. 进行一次战略级 Claude post-hoc review。
3. Codex 对审查意见逐项接受、拒绝或延后，并冻结最终设计。
4. 更新 `TASK_PROGRESS.md`。

审查处置：

- 接受：Quick Triage / fixed EVTX curated vetted collection、只读pipeline grammar；
- 接受：全仓process creation closed-inventory guard；
- 接受：consume时server-time TTL、source-type binding、SQLite busy fail-closed；
- 接受：`operator_id`改为诚实的self-declared `operator_label`；
- 接受：consume DB authority完成但Audit mirror失败时烧毁approval且不启动process；
- 接受：policy-request `COMPLETED` replay不得要求CommandRecord；
- 拒绝：把所有control-plane process都路由到Action Policy。Runtime sidecar启动不属于
  目标主机调查动作；使用closed inventory而不是OS-level CreateProcess hook。

验证：

```powershell
python scripts/check_docs_governance.py
git diff --check
```

## Task 2：Policy profile 与 classifier

新增：

- `backend/app/services/action_policy.py`
- `backend/tests/test_action_policy.py`

修改：

- `backend/app/core/config.py`
- `launcher/traceusb_launcher.py`
- readiness contract/tests

测试：

- profile 闭集与 invalid fail-closed；
- prototype bypass；
- commercial auto/state-change/critical/unknown；
- command composition、redirection、encoded/dynamic invocation；
- curated Quick Triage/fixed EVTX digest与只读pipeline组合；
- protected secret rejection；
- launcher env allowlist 和 child env absence。

## Task 3：Action Approval schema / service / API

状态：`done`（2026-07-26；focused schema/service/API verification 通过，5A 整体仍为
`in_progress`）

新增：

- `ActionApprovalRecord`
- case schema V5 migration
- `backend/app/services/action_approvals.py`
- case-local list/get/resolve API
- focused migration/service/API tests

实现：

- deterministic ID / action digest；
- request / first-wins resolve；
- 30-minute TTL；
- one-time `BEGIN IMMEDIATE` consume；
- consuming source-type binding和SQLite busy fail-closed；
- request/resolve/consume/result Audit；
- tamper、orphan、cross-Case、concurrency、mirror failure。

## Task 4：Central Command Gate

状态：`done`（2026-07-26；central process Gate、Direct API、Runtime barrier/retry、
Quick Triage与fixed EVTX显式vetted路径已通过backend full；5A整体仍为
`in_progress`）

修改：

- `command_executor.execute_command`
- Runtime `windows_command_execute`
- Direct Command API
- Quick Triage caller

实现：

- commercial preflight 在 process create 前；
- additive Runtime / HTTP policy context；
- request ToolOutcome + session barrier；
- approved exact retry；
- result linking；
- rejection/expiry/mismatch no-process；
- consume/crash `outcome_unknown` fail-closed。
- 全仓process creation closed-inventory guard；fixed EVTX显式vetted auto-collect。

保持 Runtime exact 25 tools。

验证：

- Task 4 focused aggregate=`237 passed, 1 warning`；
- 追加Direct API边界后command Gate focused=`15 passed, 1 warning`；
- backend full=`1596 passed, 1 warning`；
- Python compileall、docs governance与`git diff --check`通过。

## Task 5：AI Console / Command Center UI

修改：

- API client types/functions
- `AIInvestigationConsole.tsx`
- `CommandCenter.tsx`
- UI-state tests

实现：

- 独立 High-risk action approvals；
- self-declared operator label + note Modal；
- policy profile/risk/target/refs/TTL/one-use；
- HTTP 428 guidance；
- orphan/tamper/error truthfulness。

## Task 6：Runtime / portable Gates

增加：

- prototype compatibility tests；
- commercial synthetic Runtime probe；
- request→approve→new Run exact consume→Command/Evidence/Audit；
- reject / expire / mismatch / concurrent consume；
- process-kill after consume；
- direct API / Quick Triage bypass regression；
- portable smoke policy keys。

运行：

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts/check_docs_governance.py
python -m compileall backend/app backend/tests scripts launcher
git diff --check
```

随后执行 clean embedded portable build、full smoke、strict manifest 和 source hash
Gate。不得把 synthetic 结果写成真实客户现场验证。

## Task 7：治理收口

更新：

- `docs/design/00_MAIN.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/12_SECURITY_AND_COMPLIANCE.md`
- `docs/design/14_ACCEPTANCE_CRITERIA.md`
- `docs/design/16_CONFIRMED_DECISIONS.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/22_P0_STATUS_MATRIX.md`
- `docs/design/25_AGENT_ARCHITECTURE.md`
- `docs/dev/CURRENT_STATE.md`
- `docs/dev/ROADMAP.md`
- `README.md`
- `docs/dev/TASK_PROGRESS.md`

只有所有 Gate 通过后才把 5A 状态从“实现未开始”改为“opt-in implemented /
verified”。仓库 visibility、Git history、push 和 binary publication不在本计划内。
