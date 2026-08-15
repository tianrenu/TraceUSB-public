# Human-AI Field Investigation Golden Scenario v1

## 1. 目的

本切片实现 `human-ai-field-ir-001`，把
[`26_HUMAN_AI_INVESTIGATION_WORKFLOW.md`](26_HUMAN_AI_INVESTIGATION_WORKFLOW.md)
第 9 节的 planned acceptance 落为 synthetic fixture、isolated verifier、focused
tests 和 embedded portable smoke contract。

它验证的是：

* AI 主控调查状态可以由现有 Runtime Tool、Evidence、Task、Claim、Graph、Audit、
  Review 和 Final Report 组合表达；
* 无法归因可以是合格终态；
* Field Action、负面观测、独立风险、控制验证和查询修正不会被混成 confirmed
  source-host attribution。

它不证明真实客户案件、真实 PCAP 解析、真实移动 SSD / cross-host handoff、5A、
code signing、public repository 或 binary release 已完成。

后续状态说明：独立`pcap_analyze`切片已实现deterministic classic
PCAP/PCAPNG分析，但本Golden Scenario的
`04_short_window_observation.json`仍是冻结的synthetic observation，不是该
parser输出，也不证明真实客户capture已经验证。

## 2. Fixture contract

目录固定为：

```text
samples/scenarios/human-ai-field-ir-001/
```

Evidence 文件固定为：

| 文件 | Source type | 作用 |
|---|---|---|
| `01_incident_bulletin.json` | `incident_bulletin` | 历史共享出口与 documentation-range IOC 通报 |
| `02_shared_egress_topology.json` | `network_topology` | 共享 NAT 出口与三个候选主机 |
| `03_historical_evidence_gap.json` | `historical_evidence_gap` | 缺失 NAT/session/DHCP 的范围与影响 |
| `04_short_window_observation.json` | `short_window_observation` | bounded 0-hit observation；不是 PCAP parser 输出 |
| `05_host_alpha_evidence_loss.json` | `field_observation` | preservation warning、先处置和 volatile Evidence loss |
| `06_host_bravo_independent_risk.csv` | `host_risk_observation` | 独立风险，不含原事件 linkage |
| `07_host_charlie_query_refinement.json` | `query_refinement_history` | 宽泛查询、false positive、精确复测 |
| `08_control_validation.csv` | `firewall_log` | 新会话日志能力的测试窗口 boundary flow |
| `09_final_disposition.json` | `investigation_disposition` | unresolved attribution 的 synthetic operator disposition |
| `10_short_window_netstat.csv` | `windows_netstat` | typed Triage Correlation 的 bounded no-hit connection scope |
| `11_short_window_processes.csv` | `windows_process` | typed Triage Correlation 的对应 process scope |
| `12_control_nat_trace.csv` | `router_nat` | typed NAT Trace 的测试窗口 inside flow |

`topology.json`、`golden_assertions.json` 和 `README.md` 是 scenario metadata，
不作为 Case Evidence 导入。Scenario 因此固定为 12 个 Evidence source types、
15 个 fixture files。

所有公网地址只能使用 RFC 5737 documentation ranges，内网地址只能使用 RFC 1918，
主机名固定为 `HOST-ALPHA`、`HOST-BRAVO`、`HOST-CHARLIE`，客户名固定为
`Synthetic Lab`。

## 3. Isolated verifier execution

`verify_scenario()` 对本 scenario 走独立 deterministic 分支；既有
`multi-hop-trace-001/002/003` verifier contract 不改变。

执行顺序：

1. 在独立 `CASE-...-VERIFY-...` 中加载 fixture Evidence。
2. 建立一个 Codex-derived Runtime durable Run；不调用 LLM，不执行主机命令。
3. 通过现有 `task_create` 创建：
   * 历史 NAT/session/DHCP blocker；
   * 带 preservation warning 的 `HOST-ALPHA` Field Action；
   * 可并行推进的 `HOST-BRAVO`、`HOST-CHARLIE` ready Tasks。
4. 通过现有 `triage_correlation_analyze` 在显式 netstat/process Evidence scope
   中验证 bounded no-match。
5. 通过现有 `nat_trace_analyze` 在显式 firewall/router NAT Evidence scope
   中验证测试窗口 control flow；该结果不是历史 NAT 恢复证据。
6. 通过现有 `claim_propose` 和 Finding v2 建立四类 Evidence-backed Finding：
   * bounded `negative_observation/no_hit_observed`；
   * `independent_security_finding/confirmed`；
   * `control_validation/effective_in_test_window`；
   * `incident_attribution/unresolved_due_evidence_gap`。
7. 保存 query-refinement audit export，保留原始宽泛查询和精确复测；不覆盖原尝试。
8. 同一 Run 完成 9 次 ToolCall 后重新创建 Store/Registry/Projector，并在旧 owner
   lease 到期后接管；第 10 次调用写入 unresolved attribution Claim，证明 durable
   reopen 后可以继续写状态且不会重放前 9 次副作用。
9. reconcile verified Claim Graph，生成 Customer Request Pack、Investigation Review
   和 brief Final Report Draft。
10. 执行 12 项 Golden assertions。
11. `keep_case=false` 时只删除 Verification Case；不得读取或修改 Active Case。

Runtime ToolCall 总数固定为 10，保持既有 10-step budget：

```text
4 task_create
1 triage_correlation_analyze
1 nat_trace_analyze
3 claim_propose
1 reopened claim_propose
```

每个 Claim 的 `source_tool_call_ids` 必须指向实际产生对应 Evidence authority 的
Task 或 analyzer ToolOutcome；不得再用全 Case `case_status_read` 代替 typed
analyzer。Claim 多值字段使用 `ClaimProposal` 规范化后的稳定排序，确保 durable
ToolCall input、replay 和 Evidence Gate 一致。

## 4. Finding and attribution rules

### 4.1 Negative observation

必须包含：

* `time_range.start/end`
* `data_source_evidence_ids`（bounded observation、netstat、process）
* target `203.0.113.77:443`
* exact query/method
* collection position
* “不能证明历史不存在”的 limitation

### 4.2 Independent security finding

`HOST-BRAVO` finding 可以是 confirmed，但 category 必须为
`independent_security_finding`；不得生成 `incident_attribution/attributed`，
不得创建 source-host Graph edge。

### 4.3 Control validation

新 control 只证明测试窗口内能够记录内网源、外部目标和 session。其 disposition
为 `effective_in_test_window`，不能反向证明历史事件由任何候选主机发起。

### 4.4 Final disposition

最终必须存在：

```text
finding_category = incident_attribution
disposition = unresolved_due_evidence_gap
```

且不存在：

```text
incident_attribution / attributed
confirmed source-host edge
```

## 5. Review / Final Report boundary

Investigation Review 必须引用 durable query-refinement audit export，并保留 Task、
blocker、Finding、Evidence loss 和恢复后的 durable state。

Brief Final Report 必须展示最终四类 Finding 的有效状态和 Evidence boundary，但不
展开原始宽泛查询与精确复测的过程 payload。Final Report 对过程的省略不能删除
Audit 或 Review artifact。

## 6. Golden assertion mapping

| # | Assertion key | Deterministic evidence |
|---|---|---|
| 1 | `shared_egress_reframed_as_nat_attribution` | bulletin/topology summary + NAT blocker |
| 2 | `historical_gap_blocks_confirmed_source_host` | blocker + Graph/Claim disposition scan |
| 3 | `blocker_does_not_stop_candidate_tasks` | blocking Tasks 与 ready branch Tasks 同时存在 |
| 4 | `zero_hit_has_bounded_coverage` | typed Triage Correlation 0-match + Finding v2 Coverage |
| 5 | `independent_risk_not_incident_attribution` | category/disposition + no attributed Claim |
| 6 | `preservation_warning_and_evidence_loss_recorded` | Field Action Request Pack + ALPHA chronology |
| 7 | `query_refinement_is_durable` | audit export SHA256 + both attempts + Audit event |
| 8 | `control_validation_not_historical_attribution` | typed NAT Trace control match + no attributed Claim |
| 9 | `unresolved_attribution_is_terminal_disposition` | unresolved Finding accepted by Evidence Gate |
| 10 | `durable_reopen_can_continue` | same Run reopened with owner generation increment and call 10 |
| 11 | `review_and_final_report_boundaries_differ` | Review artifact ref + brief report omission |
| 12 | `synthetic_identifiers_only` | filename/content/IP/hostname/customer deterministic scan |

只有 12 项全部通过，scenario status 才能为 `passed`。

## 7. Portable contract

`scripts/smoke_portable.py` 必须从 packaged backend 调用：

```text
GET  /api/imports/scenarios/human-ai-field-ir-001
POST /api/imports/scenarios/human-ai-field-ir-001/verify
```

并 gate：

* detail 存在 Golden metadata；
* 12/12 assertions passed；
* unresolved attribution 为终态；
* no confirmed source host；
* durable reopen passed；
* Review / Final Report boundary passed；
* Verification Case 已清理；
* Active Case 未污染；
* verifier 未调用 LLM、未执行命令。

## 8. 非目标

本切片不：

* 新增 Runtime Tool 或第二套 Agent Loop；本切片只复用既有两个 typed analyzers；
* 修改 `claim_propose@1.0.0` wire schema；
* 实现 PCAP parser；
* 自动执行现场命令；
* 重构 Notebook、Review 或 Final Report；
* 实现 5A、默认脱敏、命令限制或 external `cases_root`；
* 修改 repository visibility；
* 发布 Windows binary；
* 宣称真实 SSD / cross-host 已验证。
