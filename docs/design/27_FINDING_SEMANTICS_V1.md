# 27_FINDING_SEMANTICS_V1.md：Finding Semantics v1

## 1. 目标

Finding Semantics v1 把三个互不等价的维度分开：

1. `requested_classification` / `effective_classification`：证据等级，继续使用 `advisory | hypothesis | confirmed`。
2. `finding_category` 与 `disposition`：该判断在调查中的语义和结果。
3. `coverage`：该判断实际覆盖的时间、数据源、目标、方法、采集位置和已知限制。

该切片不新增 analyzer Tool、不自动执行命令、不实现商业策略 5A，也不改变 Initial Full-Access Prototype 的权限行为。

## 2. 向后兼容契约

### 2.1 Legacy Claim

现有四字段 `claim_propose` 输入继续按原始字节语义生成：

* `traceusb.claim_projection.v1`
* 既有 Claim / Audit canonical JSON
* 既有 replay、tamper detection、Graph reconciliation 和 portable relocation 行为

不得给 v1 projection 静默补写 Finding 默认值，否则旧 Audit canonical payload 会失效。

### 2.2 Semantic Claim

只有输入显式包含完整 `finding` 对象时，才生成：

* `traceusb.claim_projection.v2`
* v2 Audit canonical payload
* 带 Finding metadata 的 Report / Review / Graph read model

v1 和 v2 共用 `claim_propose`、Evidence Gate、source ToolCall provenance 和 deterministic Claim/Audit ID；版本只由 durable ToolCall 输入决定，不做推断升级。

## 3. Finding Category 与 Disposition

| finding_category | 允许的 disposition | 含义 |
| --- | --- | --- |
| `incident_attribution` | `attributed`、`unresolved_due_evidence_gap`、`excluded` | 本次事件与主体、主机、进程或路径的归因结论 |
| `independent_security_finding` | `confirmed`、`suspected` | 与通报事件不等价、但需要独立处置的安全问题 |
| `negative_observation` | `no_hit_observed` | 只说明明确 coverage 内未命中 |
| `control_validation` | `effective_in_test_window`、`ineffective_in_test_window`、`inconclusive` | 只说明验证窗口内控制效果 |

`incident_attribution=unresolved_due_evidence_gap` 是合格终态。它可以是 Evidence-backed confirmed Finding，但不得进入“已确认事件归因”表面。

## 4. Coverage

Semantic Claim 必须携带完整 `coverage`：

* `time_range`：`start`、`end`，允许为 `null`，但 `negative_observation` 和 `control_validation` 必须同时提供。
* `data_source_evidence_ids`：非空，必须是 Claim requested / valid Evidence 的子集。
* `targets`：非空的 bounded canonical strings。
* `query_or_method`：非空 bounded text。
* `collection_position`：适用时填写；不适用时为 `null`。
* `known_limitations`：显式数组，可为空；`unresolved_due_evidence_gap` 必须非空。

Coverage 本身不扩大 Evidence 权限。Evidence bytes、Case、Run、ToolCall、Audit 和 portable path authority 仍由现有 Gate 重新验证。

## 5. Confirmed Surface 规则

Evidence-backed `confirmed` 只表示“该 Finding 的有界表述被证据支持”，不等于“已确认事件归因”。

* 只有 `incident_attribution=attributed` 可以进入 `Confirmed Incident Attribution`。
* `unresolved_due_evidence_gap` 进入 `Unresolved Attribution`。
* `independent_security_finding` 进入 `Independent Security Findings`。
* `negative_observation` 进入 `Negative Observations`，必须展示 Coverage 和 limitations。
* `control_validation` 进入 `Control Validation`，必须展示测试窗口，不能反推历史归因。
* Legacy v1 confirmed Claim 继续进入 `Legacy Confirmed Facts`，保持兼容但不假装拥有新语义。

## 6. Graph、Review 与 Report

### Graph

保持现有 deterministic node / edge ID 和 `HypothesisNode(status=confirmed)` 兼容表示。Semantic Claim 使用 `traceusb.verified_claim_graph.v2` properties，包含 `finding_category`、`disposition`、`coverage`；Legacy Claim 继续使用 v1 properties。Graph consumer 不得仅凭 `status=confirmed` 把 negative/control finding 解释为事件归因。

### Investigation Review

Review 新增结构化 `findings`，按 category / disposition 保留 Coverage、Evidence IDs、Claim/Audit authority。现有 `confirmed_facts` 继续表示基础 Evidence/Command/Graph 记录事实；Semantic Claim 不混入该通用数组。

### Final Report

报告按第 5 节分组。0 hit、control validation 和 unresolved attribution 不得出现在通用 Incident Attribution confirmed surface。

## 7. Replay、Tamper 与失效

1. Loader 先读取 `schema_version`，再使用精确版本模型解析。
2. durable input key 集必须与版本精确匹配。
3. v2 Audit 必须包含完整 canonical Finding/Coverage。
4. Coverage Evidence 必须在每次 authority reload 时重新验证。
5. 修改 category、disposition、Coverage、Evidence bytes、source ToolCall 或 Audit 均使 verified wrapper 失效。
6. Graph reconciliation 对失效 v2 Claim 使用既有 fail-closed invalidation 语义。

## 8. 验收矩阵

1. 旧 v1 durable Claim 的 projection / Audit canonical payload 与验证行为不变。
2. 四类 Finding 的合法 disposition 可 round-trip；跨类别 disposition 被拒绝。
3. negative observation 缺 time range、coverage data source 非 Evidence 子集、unresolved 无 limitation 均被拒绝。
4. v2 confirmed Claim 仍要求 prior completed ToolCall 和 current valid Evidence。
5. tamper category / disposition / coverage / Audit 后 verified load 返回无 authority。
6. Report 正确分组，0 hit 不进入事件归因。
7. Review 输出结构化 Finding 与 Coverage。
8. Graph v2 properties 保留 Finding 语义，replay / repair / invalidation 不退化。
9. focused、backend full、frontend UI state/build、portable smoke 与 governance Gates 均有真实验证记录。
