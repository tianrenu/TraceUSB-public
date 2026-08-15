# Runtime Linux Quick Triage Analyze Tool v1

## 1. 目的

把既有deterministic Linux Quick Triage preview暴露为Codex-derived Runtime
typed Tool，使AI Investigation Console能够在明确Evidence scope内识别：

* suspicious Linux process path；
* suspicious outbound connection / listener；
* cron / systemd persistence candidate；
* SSH authentication failure burst。

本切片只增加read-only offline analysis Tool，不实现SSH、remote agent、
Linux live collector或shell execution，也不把heuristic finding / hypothesis
升级为confirmed compromise、incident attribution或攻击路径事实。

## 2. 当前基线

实现前Runtime为exact 22 tools / 10-step，已经包含：

* `nat_trace_analyze`；
* `triage_correlation_analyze`；
* `pcap_analyze`；
* `web_log_analyze`；
* 其余18个既有domain tools。

`backend/app/services/linux_triage_analysis.py`已有HTTP preview/commit service。
现有HTTP API默认分析当前Case中全部Linux/Auth Evidence；commit可以写derived
artifact与Audit。该行为不直接成为Runtime Tool契约。

## 3. Tool Manifest

新增：

```text
linux_triage_analyze
```

完成后：

```text
exact domain tools = 23
max durable steps per Run = 10
category = read
```

### 3.1 输入

```json
{
  "evidence_ids": ["EV-..."],
  "assume_year": 2026
}
```

约束：

* `evidence_ids`：1–8个unique、bounded、current Case Evidence ID；
* 只允许canonical raw `linux_processes`、`linux_network`、`linux_cron`、
  `linux_systemd`、`auth_log`；
* scope包含`auth_log`时，`assume_year`必须显式提供；
* `assume_year`范围为1970–2100；
* 不提供`commit`、artifact、Graph或Claim开关；
* input中的protected secret必须在ToolCall持久化前拒绝。

Linux auth日志通常不含年份。Runtime不得沿用现有HTTP service的“缺省当前UTC
年份”，否则同一Evidence在不同年份分析会产生不同事件时间。

## 4. Explicit Evidence Scope

执行顺序：

1. Pydantic input validation；
2. protected-secret pre-persistence rejection；
3. current Case Evidence Gate；
4. source type gate；
5. auth-year gate；
6. scoped bounded preview；
7. bounded model projection；
8. completed durable ToolOutcome持久化；
9. replay返回已有ToolOutcome，不重复读取Evidence。

Evidence Gate拒绝：

* missing；
* cross-Case；
* tampered；
* orphan；
* invalid path；
* hash mismatch。

Runtime只消费请求中的Evidence。允许为了gate/source lookup读取Case metadata，
但不读取scope外raw Evidence。

## 5. Shared Bounded Text Reader / Coverage

Web与Linux scoped analyzer共享内部bounded UTF-8 reader，避免byte、line、
partial-line和invalid UTF-8语义漂移。该helper：

* 只负责读取单个Path并返回bounded lines与Coverage；
* 不知道Case、Evidence ID、source type、Tool或Audit；
* 不写文件或数据库；
* 不改变Web/Linux现有HTTP all-Case preview/commit路径。

Runtime scoped path必须同时限制：

```text
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 MiB
MAX_LINES_PER_EVIDENCE = 5000
```

读取规则：

* binary bounded read最多读取`limit + 1`字节用于判断截断；
* 使用strict UTF-8-SIG incremental decode；
* byte截断时不解析最后一条不完整文本行；
* invalid UTF-8 fail closed，不使用replacement character伪造字段；
* line超过5000时只解析前5000行；
* byte或line截断必须进入Coverage和warnings；
* `scan_complete=false`时0-hit只能解释为已扫描Coverage内未观察到。

每项Evidence Coverage至少包含：

```text
evidence_id
source_type
byte_size
bytes_read
byte_truncated
lines_scanned
line_truncated
parsed_event_count
skipped_line_count
scan_complete
limitations[]
```

## 6. Model-visible Projection

返回：

* `requested_evidence_ids`；
* `consumed_evidence_ids`；
* bounded `coverage[]`；
* summary counts；
* 最多24个findings；
* 最多24个hypotheses；
* 最多20个event anchors/finding；
* 最多25个warnings；
* truncation counters/flags；
* finding/hypothesis Evidence refs；
* `evidence_id + line_number + event_uid` anchors。

不返回：

* `processes`、`network_connections`、`cron_entries`、`systemd_units`、
  `auth_events` raw observation arrays；
* `raw_line` / `raw_lines`；
* 完整process/cron/systemd command或`ExecStart`；
* username；
* Evidence absolute/relative filesystem path；
* artifact或Audit payload；
* secret；
* unrestricted service result。

每个finding anchor只允许按source type提供bounded调查hint：

* `linux_processes`：`pid`、`process_path`；
* `linux_network`：`protocol`、`state`、`local_port`、`remote_ip`、
  `remote_port`；
* `linux_cron`：`schedule`；
* `linux_systemd`：`unit_name`、`enabled`；
* `auth_log`：`source_ip`、`result`、`service`、`hostname`。

`process_path`是目标主机上的调查indicator，不是Evidence存储路径。它仍必须
bounded并经过protected-secret filter；完整command需要后续显式Evidence
retrieve，不在本Tool projection返回。

既有service finding `reason`可能包含完整command。Runtime不得直接透传该字段，
必须使用finding kind对应的固定`reason_code`和bounded通用说明。

固定truth flags：

```text
advisory_only = true
confirmed_fact = false
coverage_limited_to_requested_evidence = true
no_match_is_not_historical_absence = true
raw_observations_not_returned = true
```

## 7. Side Effects

所有字段必须为false：

```text
writes_case_db
writes_files
writes_audit
executes_commands
writes_graph
writes_tasks
writes_claims
```

Runtime Tool不得调用现有`commit=true`路径，不写derived artifact，也不追加
`linux_triage_analysis.committed` Audit。

## 8. Finding / Hypothesis Truth

* 所有finding与hypothesis都是deterministic heuristic；
* external IP、high port、temporary path、cron或systemd命中不自动等于恶意；
* 同一finding派生的hypothesis仍是advisory workflow lead，不是第二份事实；
* 具体Claim必须引用finding内的Evidence anchors；
* Tool top-level consumed Evidence不能替代具体finding的supporting Evidence；
* no-match受Evidence scope、byte/line Coverage、parser pattern和时间假设约束；
* mixed source types不得在没有显式deterministic correlation规则时自动形成
  cross-source attack path。

## 9. Compatibility

保持：

* `POST /api/cases/{case_id}/linux-triage-analysis`既有request/response；
* operator preview仍可all-Case读取；
* operator commit仍按既有路径写artifact/Audit；
* Timeline既有artifact consumption；
* Initial Full-Access Prototype命令和数据显示边界；
* existing legacy backend rollback。

新增scoped service入口，不让Runtime通过HTTP API或`commit`参数绕过Tool
Registry。

## 10. 测试

### 10.1 Shared reader / Service

* Web scoped reader回归保持原Coverage与partial-line语义；
* Linux explicit scope只读取请求Evidence；
* request order/canonical consumed order；
* missing/wrong-source/duplicate rejection；
* auth scope无year rejection；
* bounded bytes/lines和partial final line；
* invalid UTF-8 fail closed；
* per-Evidence Coverage准确；
* existing all-Case preview/commit不回归。

### 10.2 Tool / MCP / Runtime

* exact 23-tool manifest/config/protocol；
* Evidence Gate：missing/cross-Case/tampered/orphan；
* source gate；
* protected-secret pre-persistence rejection；
* bounded finding/hypothesis/event anchors；
* no raw observation/command/username/path/secret；
* read-only row/file counts不变；
* completed replay不重复service；
* unknown/outcome_unknown不误报成功。

### 10.3 Portable

smoke运行时生成synthetic Linux/Auth text，不提交真实客户日志。验证：

```text
runtime_linux_triage_analyze_status=completed
runtime_linux_triage_analyze_process=true
runtime_linux_triage_analyze_network=true
runtime_linux_triage_analyze_persistence=true
runtime_linux_triage_analyze_auth_burst=true
runtime_linux_triage_analyze_hypothesis=true
runtime_linux_triage_analyze_has_evidence_anchors=true
runtime_linux_triage_analyze_no_raw_observations=true
runtime_linux_triage_analyze_read_only=true
```

并继续验证strict manifest、Case cleanup、ports、config和secret hygiene。

## 11. 明确不做

* 不新增SSH、remote agent、Linux live collector或shell execution；
* 不自动kill process、封禁IP、修改cron/systemd或隔离主机；
* 不自动提交Claim或Graph；
* 不实现5A审批状态机；
* 不把operator HTTP commit改为Runtime Tool；
* 不做跨Case搜索；
* 不提交客户日志；
* 不修改Git history、visibility或binary发布状态。

## 12. Claude Review 状态

Codex先完成本方案，再调用Claude Code做事后审查。review wrapper本次退出0，
但内部审查结果为`failed / exit_code=1`，stdout/stderr均为空，因此没有可采纳
的外部finding。按`strategic-claude-review`规则，本切片不因外部review不可用
而阻塞，继续由Codex依据仓库source-of-truth实现与验证。

## 13. Final Gate 验证快照

2026-07-26 本机 synthetic / packaged portable Gate：

```text
focused aggregate=270 passed, 1 warning
backend full=1512 passed, 1 warning
frontend UI-state=108 passed
frontend production build=pass
portable strict manifest=4945 / 0 missing / 0 mismatch / 0 unexpected
runtime_linux_triage_analyze_status=completed
runtime_linux_triage_analyze_process=True
runtime_linux_triage_analyze_network=True
runtime_linux_triage_analyze_persistence=True
runtime_linux_triage_analyze_auth_burst=True
runtime_linux_triage_analyze_hypothesis=True
runtime_linux_triage_analyze_has_evidence_anchors=True
runtime_linux_triage_analyze_no_raw_observations=True
runtime_linux_triage_analyze_read_only=True
```

Smoke Case已清理，8765/8766无残留监听，portable `config/`仅包含
`local.env.example`。该快照不代表真实客户Linux日志、SSH/live collector、
真实SSD或跨主机验证。
