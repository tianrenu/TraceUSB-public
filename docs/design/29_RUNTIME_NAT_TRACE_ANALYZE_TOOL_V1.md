# 29_RUNTIME_NAT_TRACE_ANALYZE_TOOL_V1.md：Runtime NAT Trace Analyze Tool v1

## 1. 目标

把现有 deterministic NAT Trace **preview** 作为首个 Runtime typed analyzer 暴露给 AI Investigation Console，使 Agent 能在共享公网出口场景中基于明确 Evidence refs 分析 firewall / router NAT / DHCP 关联，再通过既有 Finding Semantics 与 `claim_propose` 表达 Evidence-backed conclusion。

本切片新增 read-only `nat_trace_analyze`，Runtime exact domain-tool boundary 从 18 增加到 19，单 Turn 10-step budget 不变。

## 2. 输入

Runtime 绑定 current Case，模型不能提交 `case_id`、路径、commit 或输出 identity。输入：

* `evidence_ids`：1–20 个唯一 current Case Evidence ID；必须先通过 Evidence Gate，且 v1 只接受 canonical raw `firewall_log | router_nat | dhcp_inventory`。
* `foreign_ioc`：可选，最大 256 字符。
* `public_egress_ip`：可选，最大 128 字符。
* `router_interface`：可选，最大 128 字符。
* `time_window_minutes`：0–1440，默认 5。

至少必须提供一个查询 hint。显式 Evidence scope 避免 Analyzer 无边界扫描整个 Case，也让 Coverage 可以准确声明本次分析消费了什么。

## 3. 执行与 Authority

1. `nat_trace_analyze` 是 `ToolCategory.READ`，`SideEffects()` 全 false。
2. 执行前对全部请求 Evidence 调用 current Case Evidence Gate；missing、cross-Case、metadata incomplete、path/size/SHA256 mismatch 一律返回 failed，不运行 analyzer。
3. 复用 `run_nat_trace(..., commit=False)`；Runtime wire schema不接受 `commit`。
4. NAT Trace 只加载请求 Evidence IDs 对应的 canonical raw CSV。Runtime v1 明确不消费 normalized mapping derived rows，因为 mapping profile 当前不是 Evidence Gate authority；legacy HTTP 仍可使用既有 mapping workflow。
5. Analyzer 不写 Graph、Task、Audit、Evidence、Claim、Command 或 artifact，不调用 LLM。
6. Runtime durable ToolCall 负责 input/outcome replay；read-only service 不创建第二份 Audit。

## 4. Bounded Projection

不把 `raw_rows` 直接暴露给模型。ToolOutcome details 使用 `traceusb.nat_trace_analysis.v1`：

* `requested_evidence_ids`
* `consumed_evidence_ids`
* `filters`
* `time_window_minutes`
* `match_count`
* `returned_match_count`
* `matches_truncated`
* `blocker_count`
* `returned_blocker_count`
* `blockers_truncated`
* 最多 8 个 sanitized matches
* 最多 20 个 sanitized blockers
* `advisory_only=true`
* `confirmed_fact=false`
* `coverage_limited_to_requested_evidence=true`
* `source_tool_call_id`

每个 match 只投影 downstream IP、hostname、MAC、user、department、asset owner、router interface、foreign IOC、public egress、protocol、confidence、matched observation count、最大 time delta 和 Evidence refs。字段均进行 length bound 与 secret rejection；不返回原始行。

ToolOutcome top-level `evidence_refs` 只包含实际被 NAT Trace 消费且通过 Gate 的 Evidence。匹配数超过 8 时保留总数并标记 truncation；不得把截断输出表述为唯一主机结论。

Top-level `evidence_refs` / `consumed_evidence_ids` 表示本次 analyzer 的 Coverage 集合，不是某个具体主机的 provenance binding。针对具体 downstream host 的 Claim 必须使用该 match 内的 `evidence_refs`；不得把同次分析中仅被其他候选消费的 Evidence 绑定到该主机。

## 5. 语义边界

* Analyzer match 是 deterministic observation，不自动成为 confirmed Claim。
* `confidence=high` 只描述当前 Evidence scope 内关联规则结果，不等于已确认感染、恶意进程或完整事件归因。
* `matches=[]`、`firewall_no_ioc_hit` 或 `router_nat_no_match` 只能形成带 Coverage/limitations 的 `negative_observation` 或 unresolved attribution，不能写“主机安全”。
* 多候选或 `matches_truncated=true` 必须保持 ambiguous / unresolved。
* normalized mapping profile/derived CSV 目前未纳入 Evidence Gate。Runtime v1 因此 fail closed 拒绝 `generic_log` 或其它非 canonical source type，而不是把 raw Evidence authority错误扩展到 mapping transform。未来若要支持 mapped Evidence，必须先建立 profile/Audit/derived artifact的 durable authority chain。
* 后续 `claim_propose` 必须引用本 ToolCall 的 `source_tool_call_id` 和 ToolOutcome Evidence refs；Graph/Report 继续走既有 Evidence Gate。

## 6. 兼容与验收

1. 现有 HTTP `POST /api/cases/{case_id}/nat-trace` 行为不变。
2. `NatTraceOptions.evidence_ids=None` 保持 legacy 全 Case行为；Runtime 必须传显式 scope。
3. exact 19-tool manifest、protocol、config、build/probe contracts 更新；既有工具顺序保持不变，`nat_trace_analyze` 追加到末尾。
4. RED-first tests 覆盖 input bounds、read-only annotations、high match、ambiguous/no-match、raw row absence、Evidence tamper fail-closed、no case side effects 与 durable exact replay。
5. focused/full/frontend/portable/governance Gates 必须基于真实结果更新。
6. 不实现 PCAP parser、5A、命令限制、默认脱敏、真实 SSD / cross-host 完成声明或 repository visibility 变更。
