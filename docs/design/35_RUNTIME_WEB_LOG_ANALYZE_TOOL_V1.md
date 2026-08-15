# Runtime Web Log Analyze Tool v1

## 1. 目的

把既有 deterministic Web/Auth Log Analysis preview 暴露为
Codex-derived Runtime typed Tool，使 AI Investigation Console 能在明确
Evidence scope 内识别：

* suspicious URI；
* HTTP error burst；
* SSH authentication failure burst；
* 同源 IP、有限时间窗内的 Web/Auth candidate correlation。

本切片只增加 read-only analysis Tool，不把 heuristic finding 或 correlation
升级为 incident attribution、confirmed compromise 或攻击路径事实。

## 2. 当前基线

实现前 Runtime 为 exact 21 tools / 10-step：

* `nat_trace_analyze`；
* `triage_correlation_analyze`；
* `pcap_analyze`；
* 其余18个既有domain tools。

`backend/app/services/web_log_analysis.py` 已有 HTTP preview/commit service。
现有 HTTP API 默认分析当前 Case 中全部 `web_log|auth_log` Evidence；commit
可以写derived artifact和Audit。该行为不直接成为Runtime Tool契约。

## 3. Tool Manifest

新增：

```text
web_log_analyze
```

完成后：

```text
exact domain tools = 22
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

* `evidence_ids`：1–8个、unique、bounded、current Case Evidence ID；
* 只允许canonical raw `web_log`、`auth_log`；
* scope包含`auth_log`时，`assume_year`必须显式提供；
* `assume_year`范围为1970–2100；
* 不提供`commit`、artifact、Graph或Claim开关；
* input中的protected secret必须在ToolCall持久化前拒绝。

auth log通常不含年份。Runtime不得沿用现有HTTP service的“缺省为当前UTC
年份”，否则同一Evidence在不同年份分析会产生不同事件时间和correlation。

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

## 5. Bounded Reader / Coverage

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

现有HTTP all-Case preview/commit保持兼容；bounded scoped reader只由新的
Runtime路径调用，不暗改既有operator API的输入范围。

## 6. Model-visible Projection

返回：

* `requested_evidence_ids`；
* `consumed_evidence_ids`；
* bounded `coverage[]`；
* summary counts；
* 最多16个findings；
* 最多8个correlations；
* 最多25个warnings；
* truncation counters/flags；
* finding/correlation Evidence refs；
* bounded event anchors：`evidence_id + line_number + event_uid`。

不返回：

* `raw_line`；
* 完整Web/Auth event row；
* username；
* raw URI；
* user-agent/referrer；
* absolute/relative filesystem path；
* artifact或Audit payload；
* secret；
* unrestricted service result。

该no-raw projection是模型上下文最小化和Evidence authority边界，不声明初始
原型已经启用默认脱敏。

固定truth flags：

```text
advisory_only = true
confirmed_fact = false
coverage_limited_to_requested_evidence = true
no_match_is_not_historical_absence = true
raw_events_not_returned = true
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
`web_log_analysis.committed` Audit。

## 8. Finding / Correlation Truth

* suspicious URI、burst和correlation均是deterministic heuristic；
* `source_ip`是查询/聚合结果，不自动等于攻击者或受害主机；
* same-IP + time-window correlation只是candidate path；
* 具体Claim必须引用finding/correlation内的Evidence anchors；
* Tool top-level consumed Evidence不能替代具体finding的supporting Evidence；
* no-match受Evidence scope、byte/line Coverage、parser pattern和时间假设约束。

## 9. Compatibility

保持：

* `POST /api/cases/{case_id}/web-log-analysis`既有request/response；
* operator preview仍可all-Case读取；
* operator commit仍按既有路径写artifact/Audit；
* Timeline既有artifact consumption；
* Initial Full-Access Prototype命令和数据显示边界；
* existing legacy backend rollback。

新增scoped service入口，不让Runtime通过HTTP API或`commit`参数绕过Tool
Registry。

## 10. 测试

### 10.1 Service

* explicit scope只读取请求Evidence；
* request order/canonical consumed order；
* missing/wrong-source/duplicate rejection；
* auth scope无year rejection；
* bounded bytes/lines和partial final line；
* invalid UTF-8 fail closed；
* per-Evidence Coverage准确；
* existing all-Case preview/commit不回归。

### 10.2 Tool / MCP / Runtime

* exact 22-tool manifest/config/protocol；
* Evidence Gate：missing/cross-Case/tampered/orphan；
* source gate；
* protected-secret pre-persistence rejection；
* bounded finding/correlation/event anchors；
* no raw event/path/secret；
* read-only row/file counts不变；
* completed replay不重复service；
* unknown/outcome_unknown不误报成功。

### 10.3 Portable

smoke运行时生成synthetic Web/Auth text，不提交真实客户日志。验证：

```text
runtime_web_log_analyze_status=completed
runtime_web_log_analyze_suspicious_uri=true
runtime_web_log_analyze_auth_burst=true
runtime_web_log_analyze_correlation=true
runtime_web_log_analyze_has_evidence_anchors=true
runtime_web_log_analyze_no_raw_events=true
runtime_web_log_analyze_read_only=true
```

并继续验证strict manifest、Case cleanup、ports、config和secret hygiene。

## 11. 明确不做

* 不新增Web exploitation或payload执行；
* 不自动封禁IP、修改Web配置、隔离主机；
* 不自动提交Claim或Graph；
* 不实现5A审批状态机；
* 不把operator HTTP commit改为Runtime Tool；
* 不做跨Case搜索；
* 不提交客户日志；
* 不修改Git history、visibility或binary发布状态。

## 12. Claude Review 状态

Codex先完成本方案，再调用Claude Code SafeMode事后审查。外部审查本次
`exit_code=1`且stdout/stderr均为空，因此没有可采纳的外部finding。按
`strategic-claude-review`规则，本切片不因外部review不可用而阻塞，继续由
Codex依据仓库source-of-truth实现与验证。
