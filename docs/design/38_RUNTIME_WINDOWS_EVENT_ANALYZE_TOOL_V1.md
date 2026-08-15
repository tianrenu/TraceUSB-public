# Runtime Windows Event Analyze Tool v1

> 本文保留v1 Evidence scope、read-only与category基线；v2 structured authentication由
> `111_WINDOWS_EVENT_STRUCTURED_AUTHENTICATION_V2.md`补充，v3 closed status semantics由
> `113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`补充，current v4 bounded failure-burst projection由
> `114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`补充；current v5 bounded failure-then-success projection由
> `115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`补充。

## 1. 目的

把已经导入为current-Case Evidence的Windows Event JSON/CSV export，通过
deterministic、strict scoped、read-only路径暴露为Codex-derived Runtime typed
Tool，使AI Investigation Console能在明确Coverage内：

* 观察显式查询的Windows Event ID；
* 识别有限的高价值security event category；
* 获取可追溯到Evidence record的时间、channel、provider与computer anchor；
* 明确区分query observation、candidate security signal与confirmed fact。

本切片不自动转换native `.evtx`，不调用`Get-WinEvent`或任何Command，不读取已
commit的derived Timeline artifact，不写artifact、Timeline、Audit、Graph、Task、
Claim、Command或Evidence。

## 2. 当前基线

实现前Runtime为exact 24 tools / 10-step，已经包含六个typed deterministic
analyzer：

* `nat_trace_analyze`；
* `triage_correlation_analyze`；
* `pcap_analyze`；
* `web_log_analyze`；
* `linux_triage_analyze`；
* `persistence_analyze`。

现有operator-facing Event API：

* `POST /api/cases/{case_id}/events/parse`读取JSON/CSV并可写derived artifact/Audit；
* `POST /api/cases/{case_id}/events/parse-evtx`通过PowerShell
  `Get-WinEvent`转换native EVTX并可写artifact/Audit；
* Timeline只读取已commit的derived event artifact。

这些operator路径不直接成为Runtime契约。Runtime v1必须使用独立scoped
read-only入口。

## 3. Tool Manifest

新增：

```text
windows_event_analyze
```

完成后：

```text
exact domain tools = 25
max durable steps per Run = 10
category = read
```

### 3.1 输入

```json
{
  "evidence_ids": ["EV-..."],
  "event_id_hints": [4625, 4688, 7045]
}
```

约束：

* `evidence_ids`：1–8个unique、bounded、current-Case Evidence ID；
* source type只能为`windows_event_log`；
* 只接受JSON/CSV text export，不接受native `.evtx`、binary或derived artifact；
* `event_id_hints`：0–32个unique integer，范围0–65535；
* Event ID只是query hint，不证明事件恶意、主机失陷或incident attribution；
* 不提供`commit`、artifact path、Graph identity、Command identity或Case；
* protected secret必须在ToolCall持久化前拒绝。

## 4. Evidence Scope 与 Authority

执行顺序：

1. Pydantic input validation；
2. protected-secret pre-persistence rejection；
3. current Case Evidence Gate；
4. `windows_event_log` source gate；
5. JSON/CSV text与native EVTX exclusion gate；
6. scoped bounded parse；
7. exact Event ID observation与有限category mapping；
8. bounded model projection；
9. completed durable ToolOutcome persistence；
10. exact replay返回既有ToolOutcome，不重复读取Evidence。

Runtime v1：

* 不扫描全Case；
* 不读取Graph、Task、Command或Audit作为event authority；
* 不读取`derived/events/*.events.json`；
* 不调用`parse_windows_event_evidence(preview=False)`；
* 不调用`parse_evtx_event_evidence`、PowerShell或`Get-WinEvent`；
* 不读取scope外raw Evidence。

native EVTX需要OS-native conversion、command supervision、timeout、output
canonicalization和显式执行语义，必须另做Tool/Policy设计。不能在read-only
analyzer中借`preview=True`偷偷执行PowerShell。

## 5. Bounded Reader / Parser Coverage

Runtime scoped path复用`bounded_text.py`的strict UTF-8-SIG reader：

```text
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 MiB
MAX_RUNTIME_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_RECORDS_PER_EVIDENCE = 5000
```

规则：

* binary bounded read最多读取`limit + 1` bytes；
* invalid UTF-8 fail closed；
* byte截断时丢弃最后不完整文本行；
* JSON/CSV parser只消费bounded text；
* truncated JSON无法完整解析时形成parser blocker，不猜测修复；
* record超过5000时只保留前5000并揭示truncation；
* malformed/empty rows计入skipped count；
* `scan_complete=false`时no-match只能解释为成功解析Coverage内未观察到。

每项Evidence Coverage：

```text
evidence_id
source_type
format
byte_size
bytes_read
byte_truncated
lines_scanned
line_truncated
parsed_record_count
skipped_record_count
record_truncated
parser_status
scan_complete
limitations[]
```

每条安全canonical record增加deterministic：

```text
record_index
record_uid
```

## 6. Event Observation 与 Category

### 6.1 Exact query observation

当canonical event ID等于显式`event_id_hints`时，生成exact observation：

```text
observed_exact = true
event_id_is_query_hint = true
advisory = true
confirmed_fact = false
```

### 6.2 Limited security category

v1只识别有限、可解释的candidate category：

| Event ID | 需要的channel/provider context | category |
|---|---|---|
| 4624 | Security / Windows Security Auditing | `authentication_success` |
| 4625 | Security / Windows Security Auditing | `authentication_failure` |
| 4688 | Security / Windows Security Auditing | `process_creation` |
| 4697 / 7045 | Security auditing或System / Service Control Manager | `service_install` |
| 4698 | Security / Windows Security Auditing | `scheduled_task_created` |
| 4720 | Security / Windows Security Auditing | `account_created` |
| 1102 | Security / Windows Security Auditing | `audit_log_cleared` |
| 4104 | PowerShell operational/provider context | `powershell_script_block` |
| 4719 | Security / Windows Security Auditing | `audit_policy_changed` |

Event ID缺少匹配的provider/channel context时不自动赋予该category，只能作为显式
query observation或unclassified event。Category仍只是candidate security signal：

```text
advisory = true
confirmed_fact = false
```

v1不解析Message中的username、SID、IP、process path、command line、task name或
service name，也不做authentication burst/correlation。否则会把locale-dependent
free text误当成structured authority。

## 7. Model-visible Projection

返回：

* requested/consumed Evidence IDs；
* normalized Event ID hints；
* per-Evidence Coverage；
* 总数、返回数与truncation flags；
* 最多32个query matches；
* 最多64个candidate security observations；
* 最多20个blockers；
* 每个match/observation的Evidence record anchor；
* fixed truth flags。

Record anchor只允许：

```text
evidence_id
record_index
record_uid
event_time
time_uncertain
event_id
channel
provider
computer
level
```

字段均做secret redaction和长度限制。不得返回：

* raw row、Message或XML；
* username、SID、IP、process path、command line、task/service content；
* RecordId；
* Evidence/derived filesystem path；
* Graph/Task/Command/Audit identity；
* unrestricted parser exception；
* secret。

固定truth flags：

```text
advisory_only = true
confirmed_fact = false
coverage_limited_to_requested_evidence = true
event_ids_are_query_hints = true
no_match_is_not_historical_absence = true
raw_events_not_returned = true
native_evtx_not_consumed = true
derived_artifacts_not_used_as_authority = true
commands_not_executed = true
```

## 8. Side Effects

全部为false：

```text
writes_case_db
writes_files
writes_audit
executes_commands
writes_graph
writes_tasks
writes_claims
```

## 9. Compatibility

保持：

* 现有Event JSON/CSV operator preview/commit API；
* native EVTX `Get-WinEvent` operator conversion；
* derived event artifacts与Timeline read；
* report/DOCX/PDF Windows event observations；
* Initial Full-Access Prototype命令与本地数据显示边界；
* legacy backend rollback。

新增scoped service入口，不让Runtime通过HTTP、artifact或`preview`参数绕过Tool
Registry、Evidence Gate或no-command边界。

## 10. 测试

### 10.1 Scoped service

* explicit scope只读取请求Evidence；
* JSON/CSV、empty/malformed row、canonical time与Event ID；
* provider/channel-aware category；
* exact Event ID hint与category分离；
* byte/line/record bounds、invalid UTF-8、truncated JSON blocker；
* native EVTX/source/cross-Case拒绝；
* no raw Message/user/SID/IP/path/RecordId；
* no Graph/Command/Audit/derived artifact read；
* existing operator preview/commit与EVTX conversion不回归。

### 10.2 Tool / MCP / Runtime

* exact 25-tool manifest/config/protocol；
* Evidence Gate：missing/cross-Case/tampered/orphan；
* native EVTX拒绝且不调用PowerShell；
* protected-secret pre-persistence rejection；
* bounded projection与secret redaction；
* row/file counts不变；
* completed exact replay不重复service；
* failed/unknown不误报success；
* SideEffects全false。

### 10.3 Portable

使用现有synthetic Windows Event JSON Evidence验证：

```text
runtime_windows_event_analyze_status=completed
runtime_windows_event_analyze_query_match=True
runtime_windows_event_analyze_auth_failure=True
runtime_windows_event_analyze_process_creation=True
runtime_windows_event_analyze_has_evidence_anchors=True
runtime_windows_event_analyze_no_raw_events=True
runtime_windows_event_analyze_native_evtx_not_consumed=True
runtime_windows_event_analyze_derived_not_authority=True
runtime_windows_event_analyze_read_only=True
```

并继续验证strict manifest、Case cleanup、ports、config和secret hygiene。

## 11. 明确不做

* 不自动转换或执行native EVTX；
* 不调用PowerShell、`Get-WinEvent`或Command runner；
* 不读取derived Timeline artifact；
* 不解析Message/XML中的账号、SID、IP、path或command；
* 不做logon burst、session correlation或process attribution；
* 不写Timeline、artifact、Audit、Graph、Task、Claim、Command或Evidence；
* 不实现5A；
* 不修改Git history、visibility或binary发布状态。

## 12. Claude Review 状态

Codex先完成现有Event/EVTX/Timeline实现盘点与上述独立方案，再通过项目复用
session调用Claude Code做事后审查。review wrapper退出0，但内部结果仍为
`failed / exit_code=1`，stdout/stderr均为空，没有可验证finding。

Codex据本地证据保留baseline，同时明确两项实现判断：

1. candidate category必须同时校验Event ID与provider/channel context；缺少context
   时不得自动分类；
2. anchor可保留bounded provider/channel/computer/level以维持调查价值，但必须经
   model secret redaction，service/projection均不得返回Message、XML、RecordId、
   username、SID、IP、path或command。

外部review不可用不阻塞deterministic、synthetic可验证的本地实现。

## v4 bounded authentication failure burst projection（2026-08-15）

`windows_event_analyze@1.0.0`的name/version/input和read-only SideEffects不变，ToolOutcome schema升级为
`traceusb.windows_event_analysis.v4`。Runtime只从通过current-Case Evidence、Security provider/channel、4625
anchor、observation ID与closed field复核后的最多64个authentication observation重算
`traceusb.windows_authentication_failure_bursts.v1`；service payload中的candidate及其ID、group、count、time、
Evidence和verdict全部忽略。

聚合固定为300秒window、minimum 3、`source_ip|target_user|source_ip_target_user`三种可重叠dimension、最多32项、
每项最多16个supporting observation IDs。相同observation ID去重，跨Evidence duplicate export不去重。
candidate是bounded advisory，不是password spray、brute force、credential compromise、恶意性、source-host或
incident attribution verdict；truncation、invalid observation、unusable time或Coverage不完整时`scan_complete=false`。
完整契约见`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。

## v5 bounded authentication failure-then-success projection（2026-08-15）

`windows_event_analyze@1.0.0`的name/version/input/read-only SideEffects不变，ToolOutcome升级为
`traceusb.windows_event_analysis.v5`。Runtime只从通过current-Case Evidence、Security 4625/4624 anchor、stable
observation ID、closed fields与timezone-aware time复核后的最多64个authentication observations独立重算
`traceusb.windows_authentication_failure_then_success_candidates.v1`；service transition payload不构成authority。

fixed context为`target_computer + source_ip + target_user`，每条success只关联严格早于它且300秒内的至少3条failure；
same timestamp与301秒前failure排除。最多32 candidates、每项最多16 IDs且保留success ID。candidate只是bounded
advisory sequence，不是session、password guessing success、credential compromise、account takeover、恶意性或归因事实；
truncation、invalid/duplicate/time-unusable observation或Coverage不完整时`scan_complete=false`。完整契约见
`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。
