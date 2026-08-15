# TraceUSB Agent API Production Migration Plan

状态：`implemented-local-source-packaged-synthetic; Phase D external gates pending; default migration no longer an open implementation breakpoint`
更新时间：2026-08-01

## 1. 目的与结论

TraceUSB 的 Codex CLI-derived Runtime Spike 已给出 **GO to a separate production
migration design/plan**。本计划把该结论落成可验证的迁移边界：Runtime 是唯一默认
Agent authority，TraceUSB 保持 Case/Run/Step/ToolCall/Evidence/Claim/Graph/Report/
Audit 的 single-writer；legacy deterministic Coordinator 只保留显式 rollback，不与
Runtime 并列为默认 loop。

本计划不表示 live MiniMax、真实 process-kill、Windows 10 Guest、
真实 SSD/cross-host 或商业 5A release 已完成。MiniMax-M3 额度冻结期间只运行
 deterministic provider、source tests、packaged smoke 和本地 UI 验证。

## 2. 不变量

1. **Case authority**：所有 Runtime identity、Tool input、Evidence、Claim、Artifact 和
   Audit 必须由服务端绑定到当前 Case；跨 Case、mixed `TRACEUSB_HOME`、失效路径均
   fail closed。
2. **Single writer**：Runtime 负责 Thread/Turn/protocol/tool continuation；TraceUSB
   durable Store 负责唯一事实写入。不得新增第二套通用 Agent Loop 或 Mission 持久化表。
3. **Evidence ID Gate**：只有当前 Case、完整 Evidence/Audit/ToolCall chain 通过验证的
   verified Claim 才能进入 confirmed Graph/Report；自由 narrative、raw projection、
   outcome_unknown 和孤立 Audit 永远不能成为 confirmed fact。
4. **Replay/recovery**：已完成 ToolCall 不重复执行；写入或 Command 的副作用不确定时
   进入 `outcome_unknown`/`interrupted`，不得自动重试。
5. **Read projection**：Mission、Notebook 和 UI 只读聚合权威记录。Mission 可以引用
   `run_id/status/poll_url`，但不复制 Runtime endpoint 的 process-local active、terminal
   或 terminal result authority。
6. **Safety profile**：Initial Full-Access Prototype 继续保持已确认的 Full-Access 行为；
   commercial 5A、审批、默认脱敏和通用命令限制不在本迁移切片提前伪装成已实现。

## 3. 分阶段迁移

### Phase A — Contract / read surface（已完成；历史基线）

- 冻结 `/api/agent/runs`、`/api/agent/runs/{run_id}`、`Mission` 和 Notebook 的 schema
  关系；Mission 只增加 bounded `latest_run_ref`，其 authority 明确指向 Run endpoint。
- 增加 Mission↔Run history deterministic consistency tests：同一 snapshot 的 Run ID/status
  不矛盾；terminal/result 只由 Run endpoint 解释。
- Console 在 Mission header 提供最新 Run 的定位入口，恢复现有 Run 并滚动到已有 Run
  stream，不创建新 Run、不调用 LLM、不执行 Command。
- `reports.py` 已经消费 `verified_claim_projections_for_case` + `report_confirmed_inputs`
  的 store-backed adapter；该本地事实取代旧计划中的“待迁移”假设。后续只需保持其
  Evidence-gated regression，不重复造 adapter。

### Phase B — Confirmed downstream consumption（已完成；历史基线）

- 以现有 Report confirmed-claim adapter 为基线，补足报告端到端的 current-Case、tamper、
  cross-run 和 no-fact regression。
- 在 Report contract 稳定后，再审计 Graph confirmed surface；advisory Graph
  reconciliation 继续复用当前 Runtime path，不并行创建新写入路径。

### Phase C — Operator control / recovery（已完成；本机 synthetic Gate）

- 已复用现有 `RunStatus.CANCELLED`、`AgentRunTaskRegistry`、Runtime `cancel_turn` 和
  lease reclaim，形成 operator cancel intent、独立 `error_code`/Audit disposition 和
  bounded API/UI。
- operator cancel 不直接宣称最终成功：有 active side-effecting child 时必须
  `outcome_unknown`/`interrupted`，无 active child 才可安全落 `cancelled`；shutdown cancel
  与 operator cancel 审计来源必须区分。
- deterministic fake process/lease matrix、terminal race 与 recovery 语义已通过本机
  synthetic Gate；真实 pinned-runtime kill 与 Windows Command post-start kill 仍是单独
  Gate，不能由本机结果替代。

### Phase D — Default production Gate（当前延期；尚未完成）

- live MiniMax text + ToolCall + Tool-result continuation；provider timeout/error/429/503
  mapping；pinned-runtime/Windows Command crash and kill matrix；最长 Turn budget。
- 再次执行 backend/frontend/portable/relocation/strict manifest/secret/docs Gate。
- 只有所有 Gate 具备可追溯 evidence，才评估删除 legacy rollback 或转入 commercial 5A
  productization。真实 SSD/cross-host 继续作为外部验收，不由本地结果替代。

## 4. 本次独立切片（已实现）

- `backend/app/services/mission_control.py` 增加 `run_summary.latest_run_ref`：仅暴露
  durable `run_id/status/updated_at/poll_url/authority`，不复制 `terminal` 或结果。
- Console Mission header 增加“最新 Runtime Run / 查看 Run 工作台”入口，复用现有
  `getAgentRun` + polling，跨 Case 仍受现有 generation/case guard 约束。
- 更新 Mission design、API TypeScript contract、双语文案和 UI style。

### 4.1 当前实现状态校正（2026-08-05）

`/api/agent/chat` 已默认通过 Codex CLI-derived Runtime，Runtime Run History 与
server-authoritative recent-3 conversation context 也已实现。本文档中的 GO / migration
entry gates 是迁移治理和 Phase D external validation 的记录，不是要求后续 Agent 再次
实现第二套 production Agent API，也不是当前产品缺口。

当前 Console 的独立产品切片是
`docs/design/80_DURABLE_CONVERSATION_TIMELINE_V1.md`：只补 terminal-authoritative
bounded conversation 展示，复用现有 `/api/agent/runs` authority，不修改本计划的
Runtime、DB、Tool、Coordinator、rollback 或安全 profile。

## 5. 验收

- Mission focused tests：字段、空 Case、outcome_unknown、Case-bound API、read-only
  side-effect 和 `latest_run_ref` authority。
- Frontend UI-state tests：Mission reference surface、双语文案、scroll/recovery callback。
- Backend full、frontend build、portable smoke、strict manifest、Browser QA、docs governance、
  compileall、diff/secret hygiene。
- 所有结果必须标注为本机 deterministic/local evidence；不调用 MiniMax-M3。

## 6. 明确延期与当前恢复点

- live MiniMax、真实 process-kill、Windows 10 Guest、真实客户数据、真实 SSD/cross-host、
  code signing、public binary：Phase D 或外部验收。
- Phase A/B/C 的本机实现与 synthetic Gate 已完成；后续不得按旧文字重复实施这些阶段。
- 当前恢复点是：维护 Phase D 的外部 Gate 边界，并在每个产品切片中复跑相关
  source/package/portable regression；不把 local synthetic 结果写成 live provider 或跨主机通过。
- private repository visibility、push 和 binary 发布：需要独立 Gate 与用户最终批准。

## 7. 2026-08-03 状态校正：下游处置建议不是迁移阶段

Report/Graph/Handoff 的 verified Claim authority closure、Operator Cancel、Dossier Delivery、
Review Consumer/Trust UX 已在本机 source/package synthetic Gate 落地；因此本计划不再把这些
能力描述为“待迁移的第二套 authority”。本周期的 Evidence-linked Response Guidance 是
复用现有 Claim/Finding read projection 的确定性产品增量，不新增 Runtime migration phase、
Tool、DB authority 或 LLM loop。正式 default production Gate 仍保留 live MiniMax、真实
process-kill/recovery、完整 regression 与外部验证边界，不能因该 projection 完成而提前关闭。
