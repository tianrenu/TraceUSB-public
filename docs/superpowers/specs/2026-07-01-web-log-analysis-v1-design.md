# Web Log Analysis v1 Design

## 1. Background

TraceUSB 已完成 P0 release-candidate 和多个 P1 工作台切片：Investigation Notebook、Artifact Viewer、Customer Request Pack、Blocker Recovery、AI Context、Timeline、EVTX parser、NAT Trace、Persistence Analysis 和 Triage Correlation 都已有 portable smoke 证据。

当前仍未闭合的 P1/MVP 验收场景之一是 Linux / Web 日志离线分析：

* 导入 Nginx access.log / Apache-style access log。
* 导入 Linux auth.log。
* 提取异常 URI、源 IP、时间。
* 关联同时间段登录日志。
* 生成 Web 入侵候选路径。
* 事件进入 Timeline。
* 可疑结论保持待验证，不写成 confirmed compromise。

代码现状已经支持 `web_log` 和 `auth_log` source type，也会在 Evidence Search 中扫描这类文本 Evidence。缺口是 deterministic parser / analyzer / Timeline artifact / UI / portable smoke。

## 2. Claude External Review Summary

Claude 建议下一个 P1 切片选择 **Web Log Analysis v1**。

关键理由：

1. 它补齐 TraceUSB 目前缺失的常见 IR 分析维度：Web access log + auth log。
2. 它是 MVP 文档中明确列出的验收场景。
3. 它能复用现有可靠模式：derived artifact、Timeline event-level、preview/commit、Hypothesis not confirmed、Evidence ID traceability。
4. 它比 Local RAG、Linux Quick Triage 或 rich vendor mapping 更适合做一个当前可闭环、可 portable smoke 的 P1 v1。

Codex 综合判断：接受该建议。Web Log Analysis v1 应作为 deterministic offline log analysis，不是 Linux command collector，也不是 SIEM / IDS / alerting engine。

## 3. Goal

Web Log Analysis v1 为已导入的 `web_log` 和 `auth_log` Evidence 提供离线 deterministic 分析。

它回答：

* 当前案件有哪些 Web access events？
* 是否存在少数高信号 suspicious URI 或异常 HTTP status pattern？
* 是否存在同源 IP 的 auth failure burst？
* 是否存在同一 source IP 在近似时间窗内同时触发 Web suspicious event 和 auth failure burst？
* 这些发现对应哪些 Evidence ID、原始行、时间和 derived artifact？

## 4. Non-Goals

本切片不实现：

* 实时日志流、告警系统、SIEM、IDS、WAF 规则引擎。
* 全格式 Web 日志兼容。
* 真实 compromise confirmed fact。
* 自动威胁情报、GeoIP、DNS 反查或外部查询。
* LLM / MiniMax 分析。
* 命令执行或 Linux Quick Triage 采集器。
* 自动创建 confirmed Graph edge。
* 自动创建 Task。
* 默认脱敏、审批 gate、危险命令阻断或命令白名单。

## 5. Input Scope

v1 只解析当前案件中已导入的 Evidence：

* `source_type=web_log`
* `source_type=auth_log`

支持格式：

* Nginx / Apache common log。
* Nginx / Apache combined log。
* 标准 Linux auth.log 中的 SSH failed password / accepted password 行。

其它格式应被 skipped 并写入 bounded warning，不能崩溃，不能猜测。

## 6. Output Model

`POST /api/cases/{case_id}/web-log-analysis` 返回：

* `case_id`
* `commit`
* `summary`
* `web_events`
* `auth_events`
* `findings`
* `correlations`
* `blockers`
* `hypotheses`
* `artifact`（commit 时存在）
* `audit`（commit 时存在）
* `side_effects`
* `warnings`

### 6.1 Web Event

```json
{
  "event_uid": "WEB-...",
  "event_time": "2026-06-24T02:14:31+00:00",
  "source_ip": "203.0.113.45",
  "method": "GET",
  "uri": "/../../etc/passwd",
  "status": 404,
  "bytes_sent": 512,
  "user_agent": "curl/8.0",
  "raw_line": "...",
  "evidence_id": "EV-...",
  "line_number": 12,
  "severity": "warning"
}
```

### 6.2 Auth Event

```json
{
  "event_uid": "AUTH-...",
  "event_time": "2026-06-24T02:15:05+00:00",
  "source_ip": "203.0.113.45",
  "username": "root",
  "result": "failed",
  "service": "sshd",
  "raw_line": "...",
  "evidence_id": "EV-...",
  "line_number": 4,
  "severity": "warning"
}
```

### 6.3 Finding

Findings are deterministic suspicious observations, not confirmed facts:

* `suspicious_uri`
* `http_error_burst`
* `auth_failure_burst`

Each finding must include:

* `finding_id`
* `kind`
* `title`
* `severity`
* `source_ip`
* `event_uids`
* `evidence_ids`
* `reason`
* `advisory=true`
* `confirmed_fact=false`

### 6.4 Correlation

Correlation joins suspicious Web and auth findings by same `source_ip` and a bounded time window.

Correlation output is a hypothesis:

* `advisory=true`
* `confirmed_fact=false`
* `hypothesis_type=web_auth_candidate_path`

It must not say the host is compromised.

## 7. Parser Rules

### 7.1 Web Access Parser

Supported pattern:

```text
<ip> - - [24/Jun/2026:02:14:31 +0000] "GET /path HTTP/1.1" 404 512 "-" "User-Agent"
```

Required fields:

* source IP
* timestamp with timezone
* method
* URI
* status

If a line cannot be parsed, increment `skipped_count` and record only bounded warnings.

### 7.2 Auth Parser

Supported examples:

```text
Jun 24 02:15:05 web01 sshd[1234]: Failed password for root from 203.0.113.45 port 51234 ssh2
Jun 24 02:17:05 web01 sshd[1235]: Accepted password for deploy from 203.0.113.45 port 51235 ssh2
```

Auth log has no year by default. v1 uses request field `assume_year`, defaulting to current UTC year. If timestamp cannot be normalized, the event is skipped with warning rather than using import time.

## 8. Suspicion Rules

Keep rules intentionally small:

1. `suspicious_uri`: URI contains traversal (`../`), sensitive path (`/etc/passwd`, `.env`, `wp-login.php`, `phpmyadmin`, `admin.php`), or command injection indicators (`;`, `%3b`, `|`, `%7c`) and status is not 2xx only requirement.
2. `http_error_burst`: same source IP has at least 5 status codes in `{400, 401, 403, 404, 500}` within 10 minutes.
3. `auth_failure_burst`: same source IP has at least 3 failed SSH login events within 10 minutes.
4. `web_auth_candidate_path`: same source IP has a suspicious Web finding and an auth failure burst within 30 minutes.

All thresholds are deterministic constants in the service. They are not user-configurable in v1.

## 9. Save Semantics

Preview:

* `commit=false`
* no file write
* no audit write
* no Graph / Task / EvidenceRecord / Command write

Commit:

* writes one JSON artifact under `cases/<case_id>/derived/web-log-analysis/`
* writes `web_log_analysis.committed` audit
* does not write Graph / Task / EvidenceRecord / Command
* does not create confirmed fact

Artifact schema:

```json
{
  "schema_version": "traceusb.web_log_analysis.v1",
  "case_id": "CASE-...",
  "generated_at": "...",
  "web_events": [],
  "auth_events": [],
  "findings": [],
  "correlations": [],
  "hypotheses": [],
  "side_effects": {}
}
```

## 10. Timeline Integration

Timeline should include committed web/auth analysis artifact events.

`GET /api/cases/{case_id}/timeline` adds source type `web_event`:

* kind: `web_event`
* source_type: `web_event`
* time_source: `event_level`
* evidence_ids: source Evidence ID
* rel_path / abs_path: analysis artifact
* severity: event/finding severity

Timeline entries are observations only. They must not turn findings into confirmed facts.

## 11. UI Design

Add a compact `Web Log Analysis` panel to Investigation Notebook.

Controls:

* `运行 Web Log Analysis Preview`
* `写入 Web Log Analysis Artifact`

Result view:

* counts for Web events, Auth events, findings, correlations
* finding list with source IP, kind, evidence IDs, reason
* artifact rel path and SHA256 after commit
* copy warning that findings are `advisory` and `not confirmed`

No UI text should claim compromise.

## 12. Portable Smoke Keys

Portable smoke must validate:

```text
web_log_import_status=200
auth_log_import_status=200
web_log_analysis_preview_status=200
web_log_analysis_commit_status=200
web_log_suspicious_uri_flagged=True
auth_failure_burst_flagged=True
web_auth_correlation_present=True
web_log_analysis_artifact_exists=True
web_log_analysis_audit_present=True
web_event_in_timeline=True
web_event_has_evidence_id=True
web_log_no_confirmed_fact=True
web_log_analysis_no_graph_task_command_side_effect=True
```

## 13. Acceptance

This slice is accepted when:

1. Backend service and API tests pass.
2. Timeline includes committed web/auth event-level observations.
3. Preview has no side effects.
4. Commit writes only derived artifact and audit.
5. Suspicious Web and auth findings are advisory / not confirmed.
6. UI-state tests and frontend build pass.
7. Portable smoke validates the keys above.
8. Design docs and status matrix record verified evidence.
