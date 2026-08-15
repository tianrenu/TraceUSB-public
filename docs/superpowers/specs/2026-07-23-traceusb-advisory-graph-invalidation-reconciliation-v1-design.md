# Advisory Graph invalidation reconciliation v1

## 结论

新增确定性 `reconcile_case_advisory_hypothesis_graph()`，并以 `reconcile_case_runtime_graph()` 顺序组合既有 confirmed reconciler 与新 advisory reconciler。它是 Runtime Turn 后处理，不新增 model-visible Tool。

## Authority

只管理 current Case 中：

- node ID 为 `AGH-CLAIM-*`；
- `schema_version=traceusb.runtime_graph_hypothesis.v1`；
- node type=`HypothesisNode`。

每个节点重新验证：

1. durable Claim ToolCall/ToolOutcome/Audit 与 accepted Evidence-backed hypothesis；
2. durable Graph ToolCall 为 same Case/Run completed `graph_hypothesis_commit`；
3. Graph ToolCall input、Evidence/Audit refs 与 stored outcome；
4. current Evidence bytes；
5. node、owned Evidence nodes、edges 和 Graph commit Audit 全部匹配。

## Mutation

authority 或 projection state 失效时：

- 删除 owned Hypothesis node 与 `AGH-EDGE-*` support edges；
- `AGH-EVIDENCE-*` node 只有在所有 namespace 均无剩余 edge 时删除；
- 若 unexpected/unowned edge 连接 Hypothesis node，ownership 不明确，整体 fail closed并保留现场；
- 保留 Claim Audit 与 prior Graph commit Audit；
- 同事务写 `agent.hypothesis.graph_invalidated` Audit。

Invalidation Audit ID 绑定 Case、node、observed claim_id 与 graph ToolCall ID，支持 same Claim 后续显式 recommit/invalidate history。Audit details 保存 bounded reason codes，不把 integrity failure表述为 contradicted/rejected 调查结论。

## Mirror 与 replay

DB transaction成功但 `audit.log` mirror 失败时抛出 reconciliation error。下次 reconciliation 在任何新 mutation 前重新 mirror current Case 已存在的 advisory invalidation Audit；mirror 仍失败则继续 fail closed。

删除后不自动 restore。Evidence 恢复后必须由新 Runtime Graph ToolCall 显式 recommit。

## Claude review decision

- 接受：独立 namespace、完整 Claim/Graph/Evidence authority checklist、组合入口独立事务+fail-fast、mirror repair、Audit ID 绑定 graph ToolCall。
- 修正：Evidence node orphan check 必须检查 **所有** edges，而不是只检查 `AGH-*` edges；这是更保守的 referential ownership。
- 暂缓：新增 Run warning字段/UI banner，需要 schema/API/UI独立设计；本切片沿用既有 post-turn projector fail-closed语义。
- 拒绝：soft delete/dry-run。它们会引入新查询语义，且不解决 active Graph 不得保留失效 projection 的核心问题。

## Acceptance

- valid retain；
- Evidence/Claim/Graph ToolCall/Audit/node/edge tamper invalidation；
- shared advisory Evidence node保留、orphan node删除；
- unexpected edge collision fail closed；
- invalidation exact replay与 mirror failure repair；
- cross-Case isolation；
- sync/async Runtime 默认后处理使用组合入口；
- focused/full/docs/compile/diff/secret Gates通过。
