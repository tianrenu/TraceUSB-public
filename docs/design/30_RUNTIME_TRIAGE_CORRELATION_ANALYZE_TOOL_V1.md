# 30_RUNTIME_TRIAGE_CORRELATION_ANALYZE_TOOL_V1.md：Runtime Triage Correlation Analyze Tool v1

## 1. 目标

把现有 deterministic Triage Correlation 的一个更严格、Evidence-scoped preview 暴露给 AI Investigation Console，使 Agent 能在明确 Windows connection/process Evidence 内验证“某主机或进程是否被观察到连接查询 IOC”，再通过 `claim_propose` 表达带 Coverage 和 limitations 的 Evidence-backed conclusion。

本切片新增 read-only `triage_correlation_analyze`，计划把 Runtime exact domain-tool boundary 从 19 增加到 20，单 Turn 10-step budget不变。

## 2. 输入

Runtime绑定current Case，模型不能提交`case_id`、路径、`commit`、Graph identity或Command identity。输入：

* `evidence_ids`：1–20个唯一current Case Evidence ID；v1只接受canonical raw `windows_netstat | windows_process | windows_processes`。
* `ioc_ipv4s`：1–20个唯一、canonical IPv4 query hints；不接受CIDR、hostname、IPv6或首尾空白。

`ioc_ipv4s`只是查询条件，不证明地址恶意。若Claim要陈述IOC恶意性，必须另行引用支持该属性的Evidence。

## 3. 执行与Authority

1. Tool是`ToolCategory.READ`，`SideEffects()`全false。
2. 分析前全部请求Evidence必须通过current Case Evidence Gate；missing、cross-Case、metadata/path/size/SHA256异常全部fail closed。
3. Runtime只加载请求Evidence ID对应的canonical CSV，不扫描全Case，不读取Quick Triage Command stdout，不把Graph节点当作输入authority。
4. 复用现有Windows netstat/process parser与deterministic PID correlation规则，但走独立scoped preview入口。
5. 不写Graph、Task、Audit、Evidence、Claim、Command或artifact，不调用LLM。
6. Runtime durable ToolCall负责input/outcome replay；read-only service不创建第二份Audit。

## 4. Bounded Projection

ToolOutcome details使用`traceusb.triage_correlation_analysis.v1`：

* requested/consumed Evidence IDs；
* canonical IOC query hints；
* match/blocker总数、返回数和truncation；
* 最多8个sanitized matches；
* 最多20个sanitized blockers；
* `advisory_only=true`、`confirmed_fact=false`；
* `coverage_limited_to_requested_evidence=true`；
* `ioc_values_are_query_hints=true`；
* `source_tool_call_id`。

每个match只投影host IP/hostname、remote IP/port、PID、process name/path、confidence与该match自身的Evidence refs；不返回raw rows、Graph node/edge IDs或内部properties。

Top-level refs表示Coverage，不是某个具体match的provenance。针对具体host/process/connection的Claim必须使用该match内refs。

## 5. 语义边界

* high只表示显式scope内connection PID与唯一process记录确定性关联，不等于感染、恶意进程或完整事件归因。
* medium表示连接命中查询IOC但缺少唯一process详情。
* ambiguous表示同PID存在不兼容process记录。
* no-match只表示请求Evidence Coverage内未观察到精确IPv4连接，不得写“主机安全”或“历史上从未通信”。
* connection remote address按canonical IPv4字符串精确匹配；带端口、CIDR或其它非规范格式可能不命中，no-match解释必须保留该输入格式限制。
* Query IOC本身的恶意属性不由本Tool确认。
* v1不消费Quick Triage Command stdout，因为其durable output/related Evidence authority与显式scoped analyzer仍需独立设计。

## 6. 兼容与验收

1. 现有HTTP `POST /api/cases/{case_id}/triage-correlation` preview/commit行为不变。
2. 新scoped service入口不改变legacy全Case/Graph/Command workflow。
3. exact 20-tool manifest、protocol/config/build/probe contracts更新；既有19个工具顺序保持不变，新Tool追加末尾。
4. RED-first tests覆盖input bounds、IPv4 canonicalization、Evidence tamper/cross-source fail-closed、high/medium/ambiguous/no-match、raw row absence、no side effects与durable exact replay。
5. focused/full/frontend/portable/governance Gates必须使用真实结果更新。
6. 不实现PCAP parser、5A、命令限制、默认脱敏、真实SSD/cross-host完成声明或repository visibility变更。
