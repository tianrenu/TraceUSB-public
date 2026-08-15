# Human-AI Field Investigation 001

Synthetic human-in-the-loop incident-response scenario for validating TraceUSB
Evidence semantics, durable recovery, Field Action composition and report boundaries.

本场景只使用 RFC 1918、RFC 5737 和 synthetic identifiers，不代表真实组织、主机、
恶意基础设施或客户调查结论。`04_short_window_observation.json` 是明确标注 coverage
的 synthetic observation artifact，不是 PCAP，也不声明 TraceUSB 已实现 PCAP parser。

期望终态：

```text
incident_attribution = unresolved_due_evidence_gap
confirmed_source_host = none
```

`HOST-BRAVO` 的独立风险、短窗口 0 hit 和新 control validation 必须分别进入对应
Finding category，不能被提升为历史事件归因。

`10_short_window_netstat.csv` 与 `11_short_window_processes.csv` 用于 scoped
`triage_correlation_analyze` no-match；`08_control_validation.csv` 与
`12_control_nat_trace.csv` 用于 `nat_trace_analyze` 测试窗口 match。两个 analyzer
都是真实 Runtime typed ToolCall，但仍只产生 bounded observation authority。
