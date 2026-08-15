# Runtime Persistence Analyze Tool v1

## 1. 目的

把既有 deterministic Windows Persistence Analysis 的严格
Evidence-scoped preview 暴露为 Codex-derived Runtime typed Tool，使
AI Investigation Console 能够在明确 Evidence Coverage 内识别：

* service persistence；
* startup command；
* Run / RunOnce registry entry；
* scheduled task；
* 与显式 indicator query hint 的确定性观察匹配；
* 仅由路径、名称或执行上下文 heuristic 触发的 persistence hypothesis。

本切片只增加 read-only offline analyzer，不调用既有 HTTP Commit 路径，不写
Persistence Graph，也不把 exact query match 或 heuristic hypothesis 升级为
confirmed malicious persistence、compromise 或 incident attribution。

## 2. 当前基线

实现前 Runtime 为 exact 23 tools / 10-step，已经包含：

* `nat_trace_analyze`；
* `triage_correlation_analyze`；
* `pcap_analyze`；
* `web_log_analyze`；
* `linux_triage_analyze`；
* 其余 18 个既有 domain tools。

`backend/app/services/persistence_analysis.py` 已有 operator-facing all-Case
preview/commit。该路径会读取当前 Case Graph 与 Windows Quick Triage Command，
commit 时可以写 Graph/Audit；这些行为不直接成为 Runtime Tool 契约。

## 3. Tool Manifest

新增：

```text
persistence_analyze
```

完成后：

```text
exact domain tools = 24
max durable steps per Run = 10
category = read
```

### 3.1 输入

```json
{
  "evidence_ids": ["EV-..."],
  "indicator_hints": [
    {
      "indicator_id": "ioc-1",
      "kind": "ipv4",
      "value": "203.0.113.23"
    },
    {
      "indicator_id": "proc-1",
      "kind": "process_name",
      "value": "svhost.exe"
    }
  ]
}
```

约束：

* `evidence_ids`：1–8 个 unique、bounded、current Case Evidence ID；
* 只允许 canonical raw：
  `windows_services|windows_startup_commands|windows_run_keys|windows_scheduled_tasks`；
* `indicator_hints`：0–16 个 unique `indicator_id`；
* kind 只允许 `ipv4|domain|process_name|sha256`；
* IPv4 必须是 canonical address；
* domain、process name、SHA256 必须为 lowercase canonical value；
* process name 只允许 basename，不接受 path 或 command fragment；
* 不提供 `commit`、Graph identity、Command identity、path 或 Case；
* protected secret 必须在 ToolCall 持久化前拒绝。

Indicator 只是 query hint。它的出现可以证明“请求 Evidence 的某条记录中观察到
该值”，不能证明 indicator 恶意，也不能证明 persistence entry 恶意。

## 4. Explicit Evidence Scope 与 Authority

执行顺序：

1. Pydantic input validation；
2. protected-secret pre-persistence rejection；
3. current Case Evidence Gate；
4. source type gate；
5. scoped bounded parse；
6. indicator exact observation 与 heuristic hypothesis；
7. bounded model projection；
8. completed durable ToolOutcome 持久化；
9. exact replay 返回既有 ToolOutcome，不重复读取 Evidence。

Evidence Gate 拒绝：

* missing；
* cross-Case；
* tampered；
* orphan；
* invalid path；
* size/SHA256 mismatch。

Runtime v1：

* 不扫描全 Case；
* 不读取 Graph node；
* 不把 Graph clue/process 当 indicator authority；
* 不读取 Quick Triage `command_output` 或 Command stdout；
* 不读取 scope 外 raw Evidence。

Quick Triage Command output 的 encoding、step identity、canonicalization 与显式
Evidence authority 需要独立设计。v1 不用模糊 command ID 或 Graph lookup 绕过
canonical source gate。

## 5. Bounded Reader / Parser Coverage

Runtime scoped path复用 `bounded_text.py` 的 strict UTF-8-SIG reader：

```text
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 MiB
MAX_RUNTIME_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_RECORDS_PER_EVIDENCE = 5000
```

读取规则：

* binary bounded read最多读取 `limit + 1` bytes；
* invalid UTF-8 fail closed；
* byte截断时丢弃最后不完整文本行；
* JSON/CSV/text parser只消费 bounded text；
* parser result超过5000 records时只保留前5000并揭示 record truncation；
* truncated JSON 无法完整解析时返回 parser blocker，不猜测或修复；
* line/record truncation必须进入 Coverage；
* `scan_complete=false`时 no-match 只能解释为已扫描 Coverage 内未观察到。

每项 Evidence Coverage：

```text
evidence_id
source_type
byte_size
bytes_read
byte_truncated
lines_scanned
line_truncated
parsed_record_count
record_truncated
parser_status
scan_complete
limitations[]
```

每条 scoped record增加 deterministic：

```text
record_index
record_uid
```

它们只用于 Evidence anchor，不修改既有 parser 的 raw Evidence。

## 6. Indicator Match

匹配规则：

* `ipv4`：从 command/path metadata 抽取 canonical IPv4 后精确比较；
* `domain`：从 command/path metadata 抽取 lowercase domain token 后精确比较；
* `process_name`：与解析出的 executable basename lowercase 精确比较；
* `sha256`：与 command/path metadata 中独立 lowercase 64-hex token 精确比较。

不使用 unrestricted substring 或模型自由文本。相同 record/hint 只产生一个
stable match。

Exact match 的语义固定为：

```text
observed_exact = true
indicator_is_query_hint = true
advisory = true
confirmed_fact = false
```

## 7. Heuristic Hypothesis

保持既有 deterministic reason：

* `user_writable_path`；
* `system_task_user_path`；
* `runonce_entry`；
* `system_name_typo`。

Heuristic 只形成 advisory hypothesis，不生成 high-confidence Graph edge。
Runtime 不读取既有 Graph，因此也不复用 operator HTTP preview 中的
“matched existing Graph clue/process”语义。

## 8. Model-visible Projection

返回：

* requested/consumed Evidence IDs；
* normalized indicator hints；
* per-Evidence Coverage；
* 总数、返回数与 truncation flags；
* 最多16个matches；
* 最多24个hypotheses；
* 最多20个blockers；
* 每个 match/hypothesis 自身的 Evidence record anchor；
* fixed truth flags。

Record anchor 只允许：

```text
evidence_id
source_type
record_index
record_uid
persistence_kind
entry_name
executable_name
location_class
run_once
```

不返回：

* raw records 或 parser `raw`；
* 完整 command；
* user；
* 完整 executable path；
* 完整 registry/task location；
* Evidence filesystem path；
* Graph node/edge identity；
* Command identity/stdout；
* unrestricted blocker/message；
* Audit/artifact payload；
* secret。

固定 truth flags：

```text
advisory_only = true
confirmed_fact = false
coverage_limited_to_requested_evidence = true
indicator_values_are_query_hints = true
no_match_is_not_historical_absence = true
raw_records_not_returned = true
graph_not_used_as_authority = true
command_outputs_not_consumed = true
```

## 9. Side Effects

全部为 false：

```text
writes_case_db
writes_files
writes_audit
executes_commands
writes_graph
writes_tasks
writes_claims
```

Runtime Tool 不调用 `commit=true`，不追加
`persistence_analysis.committed` Audit。

## 10. Compatibility

保持：

* `POST /api/cases/{case_id}/persistence-analysis` 现有 request/response；
* operator all-Case preview；
* operator commit Graph/Audit；
* Quick Triage Command consumption；
* existing Graph match semantics；
* Initial Full-Access Prototype 命令和本地数据显示边界；
* legacy backend rollback。

新增独立 scoped service入口，不让 Runtime 通过 HTTP、Graph 或 commit 参数绕过
Tool Registry。

## 11. 测试

### 11.1 Scoped service

* explicit scope只读取请求 Evidence；
* missing/wrong-source/duplicate rejection；
* strict UTF-8、bytes/lines/records bounds；
* truncated JSON parser blocker；
* canonical indicator validation/matching；
* query match与heuristic hypothesis分离；
* per-Evidence Coverage与record anchor准确；
* no Graph/Command read；
* existing all-Case preview/commit不回归。

### 11.2 Tool / MCP / Runtime

* exact 24-tool manifest/config/protocol；
* Evidence Gate：missing/cross-Case/tampered/orphan；
* command_output/source gate；
* protected-secret pre-persistence rejection；
* bounded match/hypothesis/blocker projection；
* no raw record/command/user/full path/location/Graph/Command identity；
* row/file counts不变；
* completed exact replay不重复service；
* failed/unknown不误报成功。

### 11.3 Portable

Smoke 使用现有 synthetic canonical persistence Evidence，验证：

```text
runtime_persistence_analyze_status=completed
runtime_persistence_analyze_ioc_match=True
runtime_persistence_analyze_process_match=True
runtime_persistence_analyze_hypothesis=True
runtime_persistence_analyze_has_evidence_anchors=True
runtime_persistence_analyze_no_raw_records=True
runtime_persistence_analyze_graph_not_authority=True
runtime_persistence_analyze_command_outputs_not_consumed=True
runtime_persistence_analyze_read_only=True
```

并继续验证 strict manifest、Case cleanup、ports、config、secret hygiene。

## 12. 明确不做

* 不消费 Quick Triage `command_output`；
* 不自动运行 Windows command/Quick Triage；
* 不读取或提交 Persistence Graph；
* 不自动提交 Claim；
* 不实现5A；
* 不自动删除服务、Run key、scheduled task或隔离主机；
* 不做跨 Case；
* 不提交客户日志；
* 不修改 Git history、visibility 或 binary 发布状态。

## 13. Claude Review 状态

Codex先完成仓库盘点和上述独立方案，再通过项目复用 session 调用 Claude Code
做事后审查。review wrapper 退出0，但内部结果为
`failed / exit_code=1`，stdout/stderr均为空，没有可采纳finding。按
`strategic-claude-review`规则，本切片不因外部review不可用而阻塞，继续由
Codex依据本地source-of-truth、既有analyzer先例和tests实现。
