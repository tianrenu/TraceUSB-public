# Serial Read Batch Compatibility Enablement v1

## 1. 目的与当前决策

MiniMax-M3 在 `parallel_tool_calls=false` 时仍可能在同一响应返回两个 `tool_use` block；旧 Gateway
按单 ToolCall 契约 fail-closed，导致 Findings-first live Gate 以 `transport_failed` 结束。仓库已经有
仅允许两个 read-only/no-side-effect ToolCall 的 dormant `serial_read_batch_v1`，但它尚未成为正式生产默认。

本设计把“验证 candidate”与“改变 production default”分开。当前决策为：

> **分阶段 GO；在所有前置 Gate 通过前保持 `SerialReadBatchPolicy.REJECT`，不立即调用 live M3。**

本切片不新增 Tool、DB/schema、batch authority、retry、provider fallback、隐式 continuation、HTTP/UI/env
policy switch 或独立 MCP service。现有 ToolCall、Step、Run、Evidence、Artifact、Audit 和 single-writer
authority 继续作为唯一持久化边界。

## 2. 结果状态契约

候选验证必须明确区分以下结果，不能用一个 `pass` 覆盖不同层级：

| 状态 | 含义 | 是否允许改变 production default |
| --- | --- | --- |
| `candidate_rehearsal_pass` | corrected source/package/lifecycle synthetic Gate 全部通过，未调用 live provider | 否 |
| `live_transport_pass` | 一次受控 synthetic-lab MiniMax-M3 canary 接受 exact v1 batch，串行完成并到达 durable terminal Run | 否，仍需复跑 Findings-first Gate |
| `enabled` | Findings-first live Gate 两场景均不再以 `transport_failed` 结束，且 fresh package/default-enabled lifecycle 通过 | 是，仅修改 product composition default |
| `rejected_or_inconclusive` | provider 漂移、transport failure、unavailable、Oracle 悬挂、cleanup 或证据缺失 | 否，恢复/保持 `REJECT` |

历史失败 evidence 不覆盖、不重写；每次 run 使用新的 output 路径和独立 hash。

## 3. v1 兼容范围

### 3.1 允许

* 单个 Responses/Turn 内最多两个 ToolCall；
* 两个调用都必须来自实际 Registry 派生的 read-only/no-side-effect provider alias；
* 完整 provider frame 缓冲、严格 JSON/索引/call ID/arguments 校验后才允许 emission；
* 按 provider block index 串行执行，`max_in_flight=1`；
* Call1 completed、Call2 completed 后进行一次 continuation，最终 Run/Artifact/Audit 由既有 authority 投影。

### 3.2 明确拒绝

* write、command、claim、report、analysis 或其他非 read-only Tool；
* 超过两个 ToolCall、混合 text/tool frame、重复 call ID/index、非法 JSON、截断或 stop-reason mismatch；
* provider 选择、retry、fallback、隐式重问、第三个 Tool、batch_id 或新持久化表；
* unknown 后继续执行/重试、重复 handler、回滚已完成 prefix 或生成 terminal Artifact。

## 4. 实施顺序

### Gate A：修复旧 preflight Oracle

`scripts/probe_runtime_serial_read_batch.py` 必须把每个 Runtime JSONL notification 交给现有
`parse_runtime_notification()` 与 `RuntimeEventProjector`，以 durable terminal Run 为终止条件，不能使用固定
`sleep`。每次 trial 至少证明：

* exact 两个 call、provider order、`max_in_flight=1`、一次 continuation；
* 两个 ToolCall `completed`，无 duplicate/`session_busy`/error；
* `turn_completed=true` 且 durable Run=`completed`；
* aggregate 要求所有 trial 达到 terminal status。

若正确投影后仍为 `running`，立即停止 enablement，先定位 Runtime event/projector contract。

### Gate B：offline/source/package rehearsal

继续保持 product default=`REJECT`，运行：

* corrected preflight 多次独立 trial；
* serial Gateway/reliability、Runtime Event Projector/Turn Driver/Composition、durable recovery；
* packaged reliability v2、3B process/clean-launcher evidence hash/provenance；
* strict manifest、component verifier、compileall、docs governance、diff check。

输出新的 candidate evidence，不把历史 `REJECT` 或旧 artifact 改写成 enabled。

### Gate C：product candidate 与回滚验证

只有 Gate A/B 全绿才允许在未提交 worktree 中把
`backend/app/services/agent_runtime_composition.py` 的 product composition default 改为
`SERIAL_READ_BATCH_V1`。`CodexMiniMaxGateway` / `translate_minimax_stream()` 的 generic default 继续为
`REJECT`，显式 `REJECT` 必须仍能 fail-closed。随后执行 fresh package、default-enabled launcher、Backend
kill/startup recovery、cancel/timeout、unknown/replay/lease/finalization 和 cleanup；任一失败恢复默认。

### Gate D：一次受控 live M3 canary

仅在 Gate A–C 全绿后执行一次 disposable synthetic-lab canary。证据只记录 bounded metadata：模型名、block
count、规范化 Tool 名/category、call ID/order、durable status、Run terminal 状态、secret/cleanup checks；不
记录 API Key、raw stream、完整 arguments 或 fixture 内容。provider 超出 exact v1 catalog 或出现 transport
failure，保持 `REJECT`，不现场扩大范围。

### Gate E：复跑 Findings-first live Gate

仅 canary `live_transport_pass` 后复跑现有两个自然语言场景一次。若两者均不再是 `transport_failed`，才可在
新的独立 evidence 下保留 `enabled`；若为 `completed_quality_fail`，说明 transport 已解决但语义质量另开切片，
不得伪装成 quality pass；`provider_unavailable` 或任何 transport failure 都回滚/保持 `REJECT`。

## 5. 产品与 UX 语义

不新增页面或审批模式。默认 Console 仍展示既有 Activity：两个 read Tool 按 provider 顺序串行显示；Call1
完成而 Call2 unknown 时，保留 completed prefix、显示 `Turn interrupted`/`outcome_unknown`，不能显示
parallel、rollback 或完整成功。正常完成继续沿用既有 terminal Run、Evidence-backed label、Artifact/Audit
详情 Drawer。

## 6. Definition of Done

* corrected preflight 5 个独立 trial 全部 `status=pass`，每个 durable Run=`completed`；
* Gate B source/package/lifecycle required 全 true，未调用 live provider；
* Gate C default-enabled package 与显式 `REJECT` rollback 均有证据，Registry 仍 exact 42；
* Gate D controlled canary 成功或以脱敏 `rejected_or_inconclusive` 收口；不得把失败写成成功；
* 若启用：Gate E 两场景均不再 `transport_failed`，fresh backend/portable/package/cleanup 全通过；
* 所有更新同步到 `22_P0_STATUS_MATRIX.md`、`CURRENT_STATE.md`、`ROADMAP.md`、`TASK_PROGRESS.md`；
* `compileall`、focused/affected tests、strict package verifier、docs governance、`git diff --check` 通过；
* 不宣称真实客户、外部 Windows 10、SSD/physical cross-host、code signing、public binary 或 GitHub 发布。

## 7. 停止与回滚条件

出现 terminal projection 悬挂、Tool 顺序/数量漂移、unknown 后重复、terminal Artifact 伪造、secret/path
泄露、fresh package 污染、process/port/Case 残留、需要新增 authority/retry/fallback/Tool，或 live provider
返回非 v1 catalog，立即停止并保持 `REJECT`。仅在完整 Gate E 通过后才允许把 product composition default 改为 v1；
任何未验证能力都必须写作 candidate/deferred，而非 enabled。

## 8. 当前边界

截至 2026-08-09：3B process/lifecycle remediation evidence
`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`=`pass`（13/13 true，SHA256
`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`）；生产仍 `REJECT`，本设计未执行
live M3，也不代表真实客户或外部主机验证。

## 9. Gate C/D 实际结果（2026-08-09）

Gate C candidate 已在未提交 worktree 中通过 fresh default-enabled clean-launcher rehearsal：
`build/agent-runtime/serial-read-batch-compatibility-lifecycle-v1.json`=`pass`，13/13 required true，
并验证显式 `REJECT` rollback、单个 command 不被 batch Oracle 误伤、OS process/port/lease recovery 和 cleanup。
该 candidate evidence 不改变当前正式默认。

Gate D 随后只执行一次 disposable synthetic-only live MiniMax-M3 canary，结果为
`rejected_or_inconclusive`：durable Run=`planning_failed`、ToolCall 数量为 0；独立 generic live
Gateway diagnostic 返回 bounded `text_provider_transport_error`。因此按停止/回滚条件，
`backend/app/services/agent_runtime_composition.py` 已恢复 product composition=`REJECT`。在 provider
transport 可用且重新经过用户/版本允许的 Gate D 前，不自动重试、不进行 Gate E Findings-first live
复跑，也不把本次 canary 写成 live compatibility pass。

## 10. Gate D/E 实际结果（2026-08-09）

Gate D controlled canary 已在既有 candidate Runtime fixture 中一次通过：
build/agent-runtime/live-serial-canary-20260809-cleanup-fixed-final/canary.json=status live_transport_pass，
SHA256=B5B024CA92620093C80116AFD5348D0E390379CBA15E364F5A560ADABC18D3B7。该证据仅记录两个
case_status_read、durable completed、terminal Artifact/Audit、Registry=42、secret/cleanup 结果，
不改变 product default。

Gate E 使用 probe-only --serial-read-batch-candidate 重跑两个 Findings-first synthetic 场景，结果
为 transport_failed：build/agent-runtime/live-quality-gate-20260809-serial-candidate-cleanup/quality.json，
SHA256=07114FD0AC8FD330C985CFDECD0C50E75C238E1508EDC967F689E9C48B0C64FD。两个场景均为
interrupted/runtime_error、Case cleanup=true，未进入 semantic evaluator，不能判定质量通过。按契约应保持
SerialReadBatchPolicy.REJECT，不扩大 v1 catalog、不引入 retry/fallback、Tool 或 authority；若未来重开，
必须另开 reliability/compatibility slice 并使用新的证据路径。
