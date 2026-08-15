# TraceUSB Evidence-backed Graph Hypothesis Commit v1 设计

## 1. 目标与非目标

新增 `graph_hypothesis_commit`，把当前 Run 中 prior completed `claim_propose` 已接受的、Evidence-backed hypothesis Claim 持久化为可审查 Graph 节点。

本切片不开放 arbitrary node/edge JSON，不修改/删除/merge 既有 Graph，不投影 confirmed fact，不接受模型提供的 Case/Run/path/Audit/confirmation identity，不支持 historical Run Claim 或 batch。

confirmed Claim 已由 `reconcile_case_verified_claim_graph()` 自动投影；本 Tool 只补 advisory hypothesis surface，不能形成第二套 Claim authority。

## 2. Codex 初步方案与 Claude 事后审查

Claude 确认：单 `claim_id`、current-Run prior Claim、commit 时重新 Evidence Gate、exact conflict 和 14-tool/10-step 方向成立。

接受：

* commit 时重新验证 Claim ToolOutcome、Claim Audit、source ToolCalls 和全部 Evidence，不信任旧 Gate 快照。
* current-Run-only，避免跨 Run authority、replay 和并发歧义。
* Claim immutable；accepted hypothesis 是 snapshot，v1 暂不自动 invalidation/reconcile。
* EvidenceNode properties 只保存 evidence_id，不复制 Evidence metadata。

拒绝：

* 不把 Graph Audit ID 只从 claim_id 派生，也不允许模型在 `outcome_unknown` 后自动 retry/repair。Audit 表示一次 durable ToolCall action，必须绑定 graph ToolCall；unknown outcome 继续 revoke session 并要求操作员核对。
* 不复用 verified confirmed projection 的 `AGN-EVIDENCE-*` namespace。现有节点 properties 受 `traceusb.verified_claim_graph.v1` 管理；未经统一 canonical EvidenceNode migration 直接复用会造成 schema/lifecycle ownership 冲突。v1 使用独立 advisory namespace。

暂缓：

* historical Claim commit、batch、主动 invalidate、advisory/confirmed node merge、canonical shared EvidenceNode migration。

## 3. Tool contract

`graph_hypothesis_commit@1.0.0` 输入：

* `claim_id`：必填、1–256 字符、canonical ref。

服务端必须从当前 Run 查找唯一 prior `claim_propose` ToolCall，不允许模型提交 text、Evidence、source ToolCall、classification 或 confirmation。

Claim authority 要求：

1. same Case/Run，Claim Step 早于当前 Graph Step；
2. Claim ToolCall 和 ToolOutcome 均 completed，input/output/Audit identity exact；
3. decision=`accepted`、effective classification=`hypothesis`；
4. `advisory=true`、`confirmed_fact=false`；
5. `valid_evidence_ids` 非空，且与 ToolCall/ToolOutcome refs exact；
6. source ToolCalls 仍为 prior completed latest attempts；
7. Graph commit 时 Evidence Gate 全量重新通过。

rejected、downgraded、confirmed、advisory、无 Evidence、跨 Run、伪造或 authority 失效的 Claim 全部 fail closed。

## 4. Graph projection

deterministic IDs：

* hypothesis node：claim_id 派生的 `AGH-CLAIM-*`；
* advisory Evidence node：evidence_id 派生的 `AGH-EVIDENCE-*`；
* support edge：claim_id + evidence_id 派生的 `AGH-EDGE-*`；
* Graph Audit：case_id + run_id + current graph tool_call_id 派生的 `AUD-AGHGRAPH-*`。

HypothesisNode：

* type=`HypothesisNode`
* status=`unverified`
* label=Claim text
* properties 固定包含 schema、claim/run/Claim ToolCall、Evidence IDs、source ToolCall IDs、Claim Audit、Graph Audit、decision snapshot、`advisory=true`、`confirmed_fact=false`

EvidenceNode 使用独立 advisory schema，只保存 `evidence_id`。每条 `evidence_supports_hypothesis` edge 必须带对应 `evidence_id`。

任何 expected ID 若已被非 exact Case/type/label/status/properties/edge 占用则 conflict；不得覆盖人工、legacy 或 verified-confirmed Graph。

## 5. Transaction、replay 与 unknown outcome

Graph nodes/edges 与 `agent.hypothesis.graph_committed` Audit 在同一 `BEGIN IMMEDIATE` transaction。

* 同 ToolCall deterministic Audit 已存在且全部 Graph artifacts exact：service-level replay 返回既有结果。
* completed durable ToolCall replay 由 projector 返回既有 ToolOutcome，不调用 handler。
* 同 claim 已由不同 Graph ToolCall commit：返回 `graph_hypothesis_already_committed`，不创建第二个 action Audit。
* DB commit 后 audit mirror failure：`outcome_unknown` + session revoke；不自动 retry，不把局部成功报成 complete。
* Graph/Audit conflict、concurrent state change或 Evidence authority失效均 fail closed。

## 6. Model-visible/UI 语义

ToolOutcome 返回 node/edge IDs、Claim/Evidence/Audit refs，并固定：

* `content_type=graph_hypothesis_mutation`
* `advisory_only=true`
* `confirmed_fact=false`
* `workflow_state_not_confirmed_fact=true`

AI Console Tool card 显示 Hypothesis、Evidence/Audit refs、Graph node/edge refs和 `hypothesis / advisory / not confirmed fact`。

## 7. 验收

* exact 14-domain-tool manifest，10-step budget 不变。
* prior ordering、current Run/Case、accepted hypothesis、nonempty Evidence、source provenance、Claim/Audit/ToolOutcome exact。
* cross-Case/missing/tampered/orphan Command Evidence fail closed。
* deterministic IDs、exact replay、already committed、ID conflict、concurrent commit、mirror failure=`outcome_unknown`。
* 不改变 confirmed projection，不覆盖 legacy/manual Graph，不把 advisory 写成 confirmed。
* focused/full/frontend/docs/static/secret、pinned deterministic、live MiniMax、packaged probe、embedded portable smoke 全部通过。
