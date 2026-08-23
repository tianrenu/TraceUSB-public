# 20_P0_FASTAPI_ENDPOINTS.md：P0 FastAPI 端点

本文档记录 P0 Web UI 对接所需的第一批 FastAPI 端点。

## 1. 运行时与 Settings

`GET /api/settings`

返回 MiniMax 配置状态、当前 `TRACEUSB_HOME`、默认案件目录、管理员权限状态和 Agent Loop 最大步数。

额外返回：

* `cases_root_abs`：当前固定案件根目录，必须等于 `TRACEUSB_HOME/cases`。
* `default_cases_root_abs`：向后兼容字段，P0 必须与 `cases_root_abs` 相同。
* `active_case_id`：当前 UI Active Case。优先读取 `TRACEUSB_HOME/config/runtime_settings.json`，若不存在则回退到 demo case、首个可读 case 或默认 demo ID。
* `available_cases`：当前 `TRACEUSB_HOME/cases/` 下可读取的案件列表。
* `recent_case_ids`：最近保存过的最多 5 个案件 ID。
* `warnings`：runtime settings JSON 损坏、持久化案件不存在、当前没有可读案件等非致命警告。

`PUT /api/settings/active-case`

请求字段：

* `case_id`

行为：

* 复用现有 `case_id` 校验规则。
* 只能选择当前 `TRACEUSB_HOME/cases/` 下已存在且可读取的案件。
* 将 `active_case_id` 和 `recent_case_ids` 保存到 `TRACEUSB_HOME/config/runtime_settings.json`。
* 返回与 `GET /api/settings` 相同的 Settings shape。

错误：

* 非法 `case_id` 返回 400。
* 案件不存在返回 404。
* settings 文件写入失败返回 500。

约束：

* 只能返回 MiniMax 是否已配置、base URL 和模型名。
* 不得返回、打印或记录 `MiniMax_API_KEY` 明文。
* `TRACEUSB_HOME` 优先来自环境变量；开发期从 `backend` 目录运行时回退到仓库根目录。
* 不允许通过 Settings endpoint 修改 `TRACEUSB_HOME` 或 `cases_root`。
* 不引入全局 Settings audit；该状态只表示 UI 当前案件上下文。

## 2. 案件

`POST /api/cases`

创建操作员案件工作区，使用 `app.services.cases.create_case_workspace_strict` 的
strict create-only 包装；内部 fixture、scenario、restore 仍可复用原有幂等
`create_case_workspace`。

请求字段：

* `case_id`
* `name`
* `customer_name`

返回案件目录绝对路径和相对 `TRACEUSB_HOME` 的相对路径，并包含
`status=active`、`created=true`。`case_id`、名称和客户名称会做 Unicode NFC、长度和
控制字符校验；任何既有目录、文件或可读 Case 均返回 `409`，不覆盖、不自动改名。
创建失败时只清理本次调用独占创建且仍处于 canonical Case root 内的目录；无法确认清理
结果时返回 sanitized `500`。

`GET /api/cases/{case_id}/bootstrap`

读取 current Case 的首次启动 bootstrap authority。没有有效
`case.bootstrap.completed` Audit 时返回 `status=pending`；读取使用只读 Case
authority，不初始化 Case、不迁移、不写 DB 或 Audit。最新 authority 损坏时返回
`409`，不得用浏览器状态伪造 completed。

`POST /api/cases/{case_id}/bootstrap`

保存 operator label、授权依据、授权目标范围、调查目标和严格为 `true` 的
`authorization_confirmed`。服务端同时快照当前 Action Policy profile、canonical
payload SHA256、`bootstrap_id` 和 `case.bootstrap.completed` Audit；相同 payload
exact replay 返回原 authority（`replayed=true`），不同 payload 追加新声明。DB
Audit 是 durable authority，`audit.log` 只是可修复 mirror；mirror 失败返回 typed
sanitized `500`，相同 payload 重试只修复 mirror。

Bootstrap 只表示 workflow/operator declaration，不是 Evidence、Claim、Graph、Task
或 confirmed fact；写入只会产生 Case DB/Audit side effect，不调用 MiniMax、不执行
Command、不创建 Evidence。响应不得包含 `MiniMax_API_KEY` 或其他 secret。

## 2.1 案件持久化读取

P0 当前提供只读 Case Read API，用于让前端从已落盘的 per-case SQLite 重新读取案件状态，而不是依赖导入接口的一次性响应。

`GET /api/cases`

返回当前 `TRACEUSB_HOME/cases/` 下可读取的案件列表。

`GET /api/cases/{case_id}`

返回案件详情。

`GET /api/cases/{case_id}/graph`

返回案件图谱 nodes / edges。节点属性中的 `evidence_ids` 必须保留，用于支撑结论回溯。

`GET /api/cases/{case_id}/findings`

返回当前 Case 的 `traceusb.case_findings.v1` deterministic read projection。结果只消费
可重新验证的 durable Claim/Evidence authority，按 confirmed 与 advisory/hypothesis
分层；tamper、cross-Case 或 Claim authority 不可用时 fail closed。该接口只读，不调用
MiniMax、不执行 Command、不创建 Evidence、Claim、Graph、Task、Audit 或 Artifact；详细
字段契约见 `docs/design/66_CASE_FINDINGS_READ_PROJECTION_V1.md`。

`GET /api/cases/{case_id}/evidence`

返回 Evidence 列表，包含 evidence_id、source_type、sha256、stored_abs_path、stored_rel_path 等字段。

`GET /api/cases/{case_id}/evidence/search`

搜索当前案件 Evidence metadata、IOC summary 和 bounded raw Evidence content。

Query：

* `q`：必填，case-insensitive substring。
* `source_type`：可选，精确过滤 Evidence `source_type`。
* `limit`：可选，默认 50，最大 100。

返回：

* `results`：Evidence ID、source_type、filename、SHA256、stored paths、matched_fields、snippets、skipped_reason。
* `scan_summary`：considered、scanned、skipped、skipped_details、max_file_bytes、max_snippets_per_evidence。
* `truncated`：匹配 Evidence 数量超过 `limit` 时为 true。

约束：

* 只读，不写 case.db。
* Search hit 不构成 confirmed fact，只用于定位原始 Evidence。
* 不调用 MiniMax，不执行命令，不默认脱敏。
* raw content 扫描必须有明确大小边界和 skipped reason。
* 返回绝对路径时必须按当前 `TRACEUSB_HOME` 恢复，支持移动硬盘盘符变化。

`POST /api/cases/{case_id}/evidence-pack/retrieve`

基于当前案件执行 deterministic lexical Evidence Pack retrieval，用于 Local RAG / bounded context 恢复。

请求字段：

* `query`：必填，IOC、IP、主机名、Evidence ID 或调查关键词。
* `limit`：可选，默认 8，最大 12。
* `snippet_chars`：可选，默认 700，最大 1200。

返回：

* `schema_version = traceusb.evidence_pack.v1`
* `case_id`
* `query`
* `limit`
* `snippet_chars`
* `results`
  * `rank`
  * `score`
  * `source_type`
  * `source_ref`
  * `title`
  * `rel_path`
  * `abs_path`
  * `sha256`
  * `evidence_ids`
  * `matched_terms`
  * `snippet`
  * `advisory = true`
  * `confirmed_fact = false`
* `side_effects`
* `warnings`

约束：

* 只读，不写 case.db、不写文件、不写 Audit。
* 不调用 MiniMax 或其他 LLM，不执行 PowerShell / cmd / Python 或任何主机命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* 不使用 embeddings、vector DB 或新运行时依赖。
* 只读取当前 `cases/<case_id>/` 下 allowlist artifact，路径必须限制在当前 Case 内。
* 跳过 `.env`、`config/local.env`、secret、token、password、api key 等 credential-looking 路径或内容。
* 每条结果均为 advisory context，不构成 confirmed fact。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

`GET /api/cases/{case_id}/tasks`

返回任务列表，包含 status、priority、blocker_reason、related_evidence_id。

`GET /api/cases/{case_id}/commands`

返回 AI Direct Command / Playbook 命令链路，包含 command_id、command_text、exit_code、stdout/stderr 路径、evidence_id。

`GET /api/cases/{case_id}/audit`

返回审计事件流。

`POST /api/cases/{case_id}/exports/audit-log`

导出当前案件完整 audit events 快照，生成 JSON 和 Markdown artifact。

返回：

* `case_id`
* `count`
* `json_abs_path`
* `json_rel_path`
* `json_sha256`
* `md_abs_path`
* `md_rel_path`
* `md_sha256`
* `audit.action_type = audit.export.saved`
* `audit.audit_id`

约束：

* 导出文件保存到 `cases/<case_id>/exports/audit/`。
* 导出动作先读取当前 audit 快照，再写 artifact，最后写 `audit.export.saved`，因此导出内容不包含本次导出自己的 audit 事件。
* JSON 导出保留完整 audit details。
* Markdown 导出用于人读，不脱敏 audit details。
* 不调用 MiniMax 或其他 LLM。
* 不得返回 `MiniMax_API_KEY` 明文。

`POST /api/cases/{case_id}/exports/bundle`

生成当前案件的 Case Evidence Bundle Export v1。

返回：

* `schema_version = traceusb.case_evidence_bundle.v1`
* `case_id`
* `bundle_id`
* `bundle_dir_abs_path` / `bundle_dir_rel_path`
* `manifest_json_abs_path` / `manifest_json_rel_path` / `manifest_json_sha256`
* `manifest_md_abs_path` / `manifest_md_rel_path` / `manifest_md_sha256`
* `zip_abs_path` / `zip_rel_path` / `zip_sha256`
* `included_file_count`
* `manifest_only_count`
* `items`
* `warnings`
* `side_effects`
* `audit.action_type = export.bundle.saved`

约束：

* Bundle 保存到 `cases/<case_id>/exports/bundles/<bundle_id>/`。
* v1 无请求体，不做跨 case 打包。
* 只复制当前 case 内允许的 report、audit export、derived、AI context、request pack 和 blocker recovery artifacts。
* Raw Evidence 默认 `manifest_only`，manifest 记录 Evidence ID、source_type、路径、size 和 SHA256。
* 写入前执行 credential hygiene gate；失败返回 400，且不写 bundle artifact 或 `export.bundle.saved` audit。
* 不调用 MiniMax、不执行命令、不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

`GET /api/cases/{case_id}/exports/bundles?limit=50`

返回 current Case 的 Case Evidence Bundle History Inspector v1：

* `schema_version = traceusb.case_evidence_bundle.list.v1`
* `bundle_root_rel_path`
* `total_count / returned_count / skipped_entry_count / truncated`
* `bundles[]`：bundle ID、created_at、status、三个 artifact relative paths / expected SHA256、counts、Audit ID、warnings、`download_verifies_sha256`
* 全 false 的 read-only `side_effects`

`limit`范围为 `1..200`。只枚举 bundle root direct children；单个 malformed、missing、oversized、orphaned 或 unsafe snapshot 以 `ready / incomplete / invalid_manifest / unverified_audit / integrity_metadata_mismatch / invalid_path` per-item degradation，不让整个列表失败。Response 不含 absolute paths、manifest items 或 Raw Evidence 内容。

`GET /api/cases/{case_id}/exports/bundles/{bundle_id}/download?artifact=manifest_json|manifest_md|zip`

下载前要求 strict bundle ID、direct-child/case-local canonical path、恰好一个 current Case `export.bundle.saved` Audit、服务端计算的固定 relative path，以及当前 bytes SHA256 与 Audit expected hash exact match。

错误语义：

* Case 或 artifact 缺失：404
* 非法 bundle ID、artifact enum 或 path：400
* Audit authority missing / ambiguous / mismatched 或 current hash mismatch：409

List / download 均不生成新 bundle、不写 Audit / Graph / Task / Evidence / Command / confirmed fact、不调用 LLM、不执行命令。

`GET /api/cases/{case_id}/status`

返回面向 Dashboard、Task Board 和 AI 阶段推进记录的只读聚合状态：

* `summary_counts`：Evidence、Task、Command、IOC、Graph、Blocker、Audit 计数。
* `task_groups`：按 `ready`、`in_progress`、`waiting_customer`、`waiting_authorization`、`blocked`、`completed`、`excluded`、`failed`、`other` 分组后的只读 Task Board。
* `top_recommended_tasks`：按 priority 从高到低选出的 ready / in_progress Top 3。
* `blockers`：waiting / blocked task 与 blocker audit 摘要。
* `recent_evidence`、`recent_commands`、`recent_audits`。
* `progress_note_markdown`：基于 case.db deterministic 生成的 AI 阶段推进记录。

约束：

* 所有接口只读，不引入命令限制、脱敏、审批或危险操作阻断。
* `case_id` 必须复用现有校验规则。
* 案件目录或 `case.db` 缺失时返回 404。
* 非法 `case_id` 返回 400。
* 返回绝对路径时，必须优先使用相对 `TRACEUSB_HOME` 的 rel path 按当前运行目录重新计算，避免移动硬盘盘符变化后仍返回旧盘符路径。
* `status` 聚合层必须复用 Case Read API 的读取函数，不重写路径恢复逻辑。
* `progress_note_markdown` 的“已证实事实”只能来自带 Evidence ID 的 Evidence、Graph 或 Command 记录；待验证任务只能写入“当前待验证假设”或“下一步建议”。
* 不得返回 `MiniMax_API_KEY` 明文。

## 2.1.0 Investigation Notebook

`GET /api/cases/{case_id}/notebook`

返回面向 Investigation Notebook 页面的只读案件聚合视图。该 endpoint 复用 Case Status、Timeline 和 AI Context read service，不新增 notebook persistence table。

返回：

* `case_id`
* `case`
* `summary_counts`
* `investigation_state`
  * `current_phase`：`empty`、`evidence_review`、`active_investigation` 或 `blocked`，仅用于 UI navigation，不是 confirmed fact。
  * `has_blockers`
  * `has_recent_ai_context`
  * `has_progress_note`
* `blockers`
* `top_recommended_tasks`
* `task_groups`
* `recent_evidence`
* `recent_commands`
* `recent_ai_context`
  * `context_id`
  * `objective`
  * `status`
  * `step_count`
  * `evidence_ids`
  * `rel_path`
  * `abs_path`
  * `sha256`
  * `created_at`
  * `advisory_fields`
  * `stop_summary`
  * `next_steps`
* `timeline_highlights`
* `progress_note_markdown`
* `advisory_task_drafts`
  * `draft_id`
  * `title`
  * `source = ai_context`
  * `source_ref`
  * `evidence_ids`
  * `advisory = true`
  * `requires_explicit_create = true`
  * `create_payload`
* `side_effects`
* `warnings`

约束：

* 只读，不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Python 或任何主机命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* `advisory_task_drafts` 只在 response 中存在，不落盘；用户点击创建时前端复用 `POST /api/cases/{case_id}/tasks`。
* Task draft 的 `create_payload.source` 必须为 `ai_recommendation`，且不得自动设置 `related_evidence_id`。
* `AI rationale`、`summary`、`next_steps` 和 Task Draft 均为 advisory，不得自动升级为 confirmed fact。
* 返回绝对路径时必须按当前 `TRACEUSB_HOME` 恢复，支持移动硬盘盘符变化。
* case 不存在返回 404，非法 `case_id` 返回 400。
* 不新增命令限制、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 2.1.0a Artifact / Command Output Viewer

`GET /api/cases/{case_id}/artifacts/view`

返回当前案件内 artifact 的只读 bounded view。该 endpoint 只解析 typed reference，不提供任意文件浏览。

Query 参数：

* `ref_type`：`evidence`、`command` 或 `rel_path`。
* `ref`：Evidence ID、Command ID 或相对 `TRACEUSB_HOME` 的 case-local path。
* `artifact`：`raw`、`stdout`、`stderr`、`evidence` 或 `file`。
* `offset`：可选 byte offset，默认 `0`。
* `limit`：可选读取字节数，默认 `65536`，上限 `262144`。

支持组合：

* `ref_type=evidence` + `artifact=raw`：读取 Evidence `stored_rel_path`。
* `ref_type=command` + `artifact=stdout`：读取 Command stdout。
* `ref_type=command` + `artifact=stderr`：读取 Command stderr。
* `ref_type=command` + `artifact=evidence`：读取 Command evidence JSON。
* `ref_type=rel_path` + `artifact=file`：读取已知当前案件内 artifact path。

返回：

* `case_id`
* `ref_type`
* `ref`
* `artifact`
* `rel_path`
* `abs_path`
* `filename`
* `size`
* `sha256`
* `offset`
* `limit`
* `returned_bytes`
* `next_offset`
* `truncated`
* `is_binary`
* `encoding`
* `content_text`
* `warnings`
* `side_effects`

约束：

* 只读，不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Python 或任何主机命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* `rel_path` 必须位于当前 `cases/<case_id>/` 内；路径遍历、绝对路径、盘符路径、UNC 路径和其他 case 路径返回 400。
* binary artifact 只返回 metadata 和 `is_binary=true`，不 inline decode。
* case 或 artifact 不存在返回 404；非法参数组合返回 400。
* 不新增命令限制、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 2.1.1 Deterministic Timeline

`GET /api/cases/{case_id}/timeline`

返回当前案件的只读 Investigation Timeline，合并 Evidence、Command、Audit 记录、已解析的 Windows Event Log derived artifact、已提交的 Web Log Analysis derived artifact 和已提交的 Linux Quick Triage Analysis derived artifact。

Query 参数：

* `source_types`：可选，逗号分隔，允许 `evidence`、`command`、`audit`、`windows_event`、`web_event`、`linux_event`。
* `limit`：可选，正整数，在排序后截断返回结果。

返回：

* `case_id`
* `events`：按时间升序的事件列表。
* `source_types`：本次使用的 source filters。
* `total_events`：返回事件数量。

每个 event 至少包含：

* `ts`：UTC ISO 时间。缺失时为 `null` 并排在最后。
* `kind`：`evidence`、`command`、`audit`、`windows_event`、`web_event` 或 `linux_event`。
* `ref_id`：Evidence ID、Command ID 或 Audit ID。
* `title`、`summary`
* `evidence_ids`
* `source_type`
* `audit_action`
* `command_id`
* `task_id`
* `rel_path`、`abs_path`
* `severity`
* `time_source`：`record_level` 或 `event_level`
* `event_id`、`provider`、`channel`：Windows Event / Web Log Analysis observation 可用字段
* `sort_index`

约束：

* Timeline 默认使用 record-level 系统时间戳：Evidence `created_at`、Command `started_at` / `finished_at`、Audit `created_at`。
* Timeline 只合并已经由 `POST /api/cases/{case_id}/events/parse` 或 `POST /api/cases/{case_id}/events/parse-evtx` 显式生成的 Windows Event Log derived artifact，不在读取 Timeline 时懒解析 raw Evidence。
* Timeline 只合并已经由 `POST /api/cases/{case_id}/web-log-analysis` commit 显式生成的 Web Log Analysis derived artifact，不在读取 Timeline 时懒解析 raw Evidence。
* Timeline 只合并已经由 `POST /api/cases/{case_id}/linux-triage-analysis` commit 显式生成的 Linux Quick Triage Analysis derived artifact，不在读取 Timeline 时懒解析 raw Evidence。
* 不解析 firewall log 行时间或 netstat 输出时间。
* Graph node / edge 本身没有 timestamp，Graph findings 通过 `*.committed` Audit event 进入 Timeline。
* 该 endpoint 只读，不写 Graph、Evidence、Task、Command 或 Audit。
* 不调用 MiniMax 或其他 LLM。
* 不引入命令限制、审批、脱敏或危险操作阻断。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 2.1.2 Event-Level Timeline Parser

`POST /api/cases/{case_id}/events/parse`

请求字段：

* `evidence_id`：已导入的 `windows_event_log` Evidence ID。
* `max_events`：可选，默认 500，P0 parser 有绝对上限。
* `preview`：可选，`true` 时只返回解析结果，不写 derived artifact 或 audit。

返回：

* `event_count`
* `skipped_count`
* `truncated`
* `warnings`
* `events`
* `abs_path` / `rel_path`
* `sha256`
* `audit.action_type = windows_events.parsed`
* `audit.audit_id`

约束：

* 只解析导出 JSON / CSV Windows Event Log Evidence。
* 不写 Graph、Task 或 confirmed fact。
* 每条 `windows_event` observation 必须保留来源 `evidence_id`。
* 不调用 MiniMax 或其他 LLM。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 2.1.3 Native EVTX Parser

`POST /api/cases/{case_id}/events/parse-evtx`

请求字段：

* `evidence_id`：已导入的 native `.evtx` `windows_event_log` Evidence ID。
* `max_events`：可选，默认 500，P0 parser 有绝对上限。
* `preview`：可选，`true` 时只返回转换与解析结果，不写 derived artifact 或 audit。

返回：

* `status`：`parsed`、`parsed_with_warnings`、`parsed_empty` 或 `conversion_failed`。
* `conversion`：OS-native conversion 状态、event_count、converted JSON artifact 路径与 SHA256。
* `parse`：复用 Event-Level Timeline Parser 的 parsed event artifact payload。
* `blockers`：conversion 失败时的 bounded blocker 信息。
* `audit.action_type = windows_events.evtx_converted`
* `parse.audit.action_type = windows_events.parsed`

约束：

* 使用 Windows 自带 `Get-WinEvent` 将 `.evtx` 转为 canonical JSON，不引入 `python-evtx`、`lxml` 或第三方 binary parser。
* converted JSON 保存为 `cases/<case_id>/derived/events/<evidence_id>.evtx.converted.json`。
* parsed event artifact 保存为 `cases/<case_id>/derived/events/<evidence_id>.events.json`。
* 转换失败时返回 `status=conversion_failed` 和 blocker，不写 parsed event artifact。
* 不写 Graph、Task、Command、EvidenceRecord 或 confirmed fact。
* 每条 `windows_event` observation 必须保留原始 `.evtx` Evidence ID。
* 不调用 MiniMax 或其他 LLM。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 2.2 Task Advancement

`POST /api/cases/{case_id}/tasks`

创建人工 Task。`task_id` 由后端生成，公网 API 不接受调用方指定 `task_id`。`source` 默认为 `manual`，P0 可取 `manual`、`ai_recommendation`、`graph_node`、`nat_trace`。如果 `source=ai_recommendation`，创建时 status 必须为 `ready`，且不得设置 `related_evidence_id`。

`POST /api/cases/{case_id}/tasks/{task_id}/transition`

执行受控 status transition，是人工修改 Task status 的唯一入口。进入 `waiting_customer`、`waiting_authorization`、`blocked` 必须提供 `blocker_reason`；离开这些状态时清空 `blocker_reason`。非法 transition 或同状态 transition 返回 409，并在 `detail.allowed_to_status` 中返回允许目标状态。

`PATCH /api/cases/{case_id}/tasks/{task_id}/metadata`

只修改非 status metadata，例如 `title`、`priority`、`blocker_reason`、`related_evidence_id`、`source_ref`。该 endpoint 不接受 `status`，不得作为通用任意字段 PATCH。

## 3. 内置样例

`GET /api/imports/scenarios`

列出内置样例目录，P0 至少包含 `samples/scenarios/multi-hop-trace-001/`。

`GET /api/imports/scenarios/{scenario_id}`

返回单个内置 Scenario 的只读详情。

返回：

* `id`
* `path`
* `file_count`
* `description`
* `has_topology`
* `has_golden_assertions`
* `topology_rel_path`
* `golden_rel_path`
* `files`：文件名、相对路径、size、SHA256
* `golden_summary`：expected result、NAT Trace preview/commit 期望和 negative assertions
  * `web_log_analysis`：可选，trace-003 等 complex scenario 的 Web/Auth expected finding / hypothesis / Timeline semantics。
  * `linux_triage_analysis`：可选，trace-003 等 complex scenario 的 Linux triage expected finding / hypothesis / Timeline semantics。
* `warnings`
* `side_effects`：`writes_case_db=false`、`writes_files=false`、`writes_audit=false`、`calls_llm=false`、`executes_commands=false`

约束：

* 只读，不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax，不执行命令。
* `multi-hop-trace-002` 的 `expected_result=ambiguous_blocker` 表示多候选 blocker 是正确验证结果。
* `multi-hop-trace-003` 的 `expected_result=complex_cross_type_blocker` 表示 multi-subnet NAT blocker 加 Web/Auth、Linux triage hypotheses 是正确验证结果，不代表 confirmed compromise。

`POST /api/imports/scenarios/{scenario_id}/load`

加载内置样例到案件工作区，用于 P0 demo 和验收。

请求字段：

* `case_id`：可选，默认 `CASE-20260624-demo`
* `case_name`：可选，默认 `Multi-Hop Trace Demo`
* `customer_name`：可选，默认 `Synthetic Lab`

返回：

* 案件信息
* 导入 Evidence 列表
* 多跳链路 summary
* 任务列表，包含 `waiting_customer` 阻塞任务和主机 triage 任务
* 前端友好的图谱 nodes / edges
* 由 `render_progress_note` 生成的 AI 阶段推进记录

约束：

* 不调用 MiniMax。
* 不脱敏样例原始证据。
* 重复加载同一 case 时复用已存在的 deterministic Evidence ID，不覆盖原始文件。

`POST /api/imports/scenarios/{scenario_id}/verify`

在隔离 Verification Case 中运行 Scenario golden assertions。

请求字段：

* `case_id`：可选。为空时后端生成 `CASE-YYYYMMDD-VERIFY-...`。
* `keep_case`：可选，默认 `false`。为 `false` 时验证完成后清理 Verification Case；为 `true` 时保留 Verification Case 供人工排查。

返回：

* `scenario_id`
* `case_id`
* `status`：`passed` 或 `failed`
* `cleanup_completed`
* `verification_case_retained`
* `loaded_evidence_count`
* `evidence_source_type_count`
* `required_source_types_present`
* `nat_preview_match_count`
* `nat_preview_blockers`
* `nat_ambiguity_blocker`
* `nat_commit_committed`
* `nat_commit_blocker_committed`
* `required_task_status_present`
* `no_confirmed_downstream_host_edge`
* `web_analysis_status`：trace-003 可用，期望为 `committed`
* `web_hypothesis_not_confirmed`：trace-003 可用
* `linux_analysis_status`：trace-003 可用，期望为 `committed`
* `linux_hypothesis_not_confirmed`：trace-003 可用
* `web_event_in_timeline`：trace-003 可用
* `linux_event_in_timeline`：trace-003 可用
* `no_confirmed_compromise`：trace-003 可用
* `assertions`
* `evidence_lines`
* `side_effects`：`writes_verification_case=true`、`writes_active_case=false`、`writes_audit=true`、`calls_llm=false`、`executes_commands=false`

约束：

* 该 endpoint 必须显式调用，不自动后台运行。
* 不在当前 Active Case 中运行 NAT Trace commit。
* 不 shell out 到 PowerShell / cmd / Python 脚本；后端复用 shared `scenario_verify` service。
* 不调用 MiniMax，不执行主机命令，不默认脱敏。
* 验证过程中允许在隔离 Verification Case 内写 Evidence、Task、Graph 和 Audit，因为这是验证真实产品路径所需的副作用。
* 对 trace-002，`ambiguous_downstream_hosts` blocker 和 `waiting_customer` 是 passing result，不是失败。
* 对 trace-003，verify 会在隔离 Verification Case 内运行 NAT Trace、Web Log Analysis、Linux Quick Triage Analysis 和 Timeline checks；Web/Auth 与 Linux findings 必须保持 hypothesis / not confirmed，不写 Active Case，不生成 confirmed compromise。

## 3.0 通用 Evidence / Log Import

`GET /api/imports/source-types`

返回 P0 允许的受控 `source_type` 列表。`firewall_log`、`router_nat`、`dhcp_inventory` 是 NAT Trace 消费类型，必须保持列契约。

## 3.0.1 Vendor Field Mapping Profile v1

`GET /api/imports/mapping/schema`

返回后端 canonical NAT mapping schema，用于前端动态渲染 Field Mapping UI，避免前后端字段契约漂移。

返回：

* `canonical_schema_version`
* `source_types.firewall_log`
* `source_types.router_nat`
* `source_types.dhcp_inventory`
* 每个 source type 包含 `required_for_import`、`consumed_by_nat_trace`、`optional` 和 `normalized_csv_fields`

约束：

* 只读，不需要 `case_id`。
* 不读取或写入 case.db。
* 不写 audit。
* 不调用 MiniMax，不执行命令，不返回 `MiniMax_API_KEY` 明文或任何密钥值。

`GET /api/imports/mapping/builtin-templates`

返回随包内置的 Built-in Generic Mapping Templates，用于 Field Mapping UI 表单预填。

返回：

* `canonical_schema_version`
* `templates`
* `warnings`

每个 template 至少包含：

* `template_id`
* `name`
* `description`
* `source = builtin`
* `kind = builtin_generic`
* `verified_vendor = false`
* `target_source_type`
* `column_map`
* `constants`
* `time_format`
* `sample_basis`
* `warnings`

约束：

* 只读，不需要 `case_id`。
* 读取 `TRACEUSB_HOME/templates/mapping/builtin/`。
* 不读取或写入 case.db。
* 不写 audit。
* 不调用 MiniMax，不执行命令，不返回 `MiniMax_API_KEY` 明文或任何密钥值。
* 内置模板只代表 sample-backed generic mapping rule，不代表真实 vendor support。
* 模板套用是前端表单预填动作，不自动调用 Preview 或 Apply Mapping。

`POST /api/cases/{case_id}/imports/mapping/suggest`

读取当前案件中一个已导入 CSV Evidence 的 header，返回 deterministic mapping suggestion，用于 Field Mapping UI 预填。

请求字段：

* `evidence_id`
* `preview_limit`：可选，默认 20，当前 v1 只读取 header，保留该字段用于 bounded sample context。

返回：

* `case_id`
* `source_evidence_id`
* `source_sha256`
* `detected_format = csv`
* `canonical_schema_version`
* `suggested_target_source_type`：`firewall_log` / `router_nat` / `dhcp_inventory` 或 `null`
* `suggested_confidence`：`high` / `medium` / `low` / `none`
* `source_headers`
* `column_map`
* `constants`
* `time_format`
* `field_suggestions`：每个 canonical field 的 source column、confidence、matched_by 和 rationale
* `candidate_source_types`：每个 NAT source type 的 required match count、score 和 missing required fields
* `unmatched_source_columns`
* `warnings`
* `side_effects`：`writes_case_db=false`、`writes_files=false`、`writes_audit=false`、`calls_llm=false`

约束：

* 该 endpoint 只读，不写 case.db、不写文件、不写 audit。
* 不创建 EvidenceRecord、Graph、Task、Command 或 confirmed fact。
* 不调用 MiniMax 或其他 LLM，不做 AI column guessing。
* suggestion 只预填 Field Mapping 表单，不自动调用 Preview 或 Apply Mapping。
* suggestion 基于 sample-backed deterministic aliases，不代表真实 vendor-certified support。
* 非 CSV Evidence 返回 400。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

`POST /api/cases/{case_id}/imports/mapping/preview`

读取一个已导入 CSV Evidence，按 `constants`、`transforms` 和 `column_map` 生成 bounded normalized preview。该 endpoint 只读，不写文件、不写 case.db、不写 audit、不写 Graph / Task / Command。

请求字段：

* `evidence_id`
* `target_source_type`：`firewall_log` / `router_nat` / `dhcp_inventory`
* `column_map`：canonical field -> source CSV column
* `constants`：固定填充字段，例如 `timezone`
* `transforms`：可选，canonical field -> deterministic transform config；支持 `regex_extract`、`split_part`、`merge`、`value_map`
* `time_format`：可选，例如 `%Y/%m/%d %H:%M:%S`
* `preview_limit`：默认 20，最大 100

transform config：

* `regex_extract`：`source_column`、`pattern` 必填，`group` 可选，默认 `1`。
* `split_part`：`source_column`、`separator`、`index` 必填，`index` 为 zero-based。
* `merge`：`source_columns` 必填，`separator` 可选，默认 empty string。
* `value_map`：`source_column`、`mapping` 必填，`default` 可选。

字段取值优先级：

1. `constants`
2. `transforms`
3. `column_map`
4. empty string

返回：

* `preview_rows`
* `transforms`
* `transform_preview`
* `transform_warnings`
* `missing_required_fields`
* `unknown_canonical_fields`
* `missing_source_columns`
* `unmapped_source_columns`
* `time_parse_warnings`
* `row_count_total`
* `row_count_previewed`

`POST /api/cases/{case_id}/imports/mapping/apply`

执行同样验证，通过后写入 normalized CSV derived artifact 和 mapping profile JSON，并写入 `import.mapping.applied` audit。

返回：

* `profile_id`
* `normalized_abs_path`
* `normalized_rel_path`
* `normalized_sha256`
* `profile_abs_path`
* `profile_rel_path`
* `profile_sha256`
* `row_count`
* `transforms`
* `transform_preview`
* `transform_warnings`
* `lineage.source_evidence_id`
* `audit.action_type = import.mapping.applied`
* `audit.audit_id`

约束：

* normalized artifact 不创建 EvidenceRecord。
* normalized CSV 文件名包含 `profile_id`，避免同一 Evidence 使用不同 transform 反复 Apply 时互相覆盖。
* NAT Trace 读取 mapping profile 后使用原始 `source_evidence_id` 作为 evidence ref。
* `transforms` 写入 mapping profile JSON 和 `import.mapping.applied` audit details。
* 缺少 transform source column 时 Apply 必须失败，且不写 normalized artifact、profile 或 audit。
* 该能力不调用 MiniMax，不默认脱敏，不写 confirmed fact，不创建 EvidenceRecord、Graph、Task 或 Command。

### 3.0.2 Case-Local Mapping Template v1

`POST /api/cases/{case_id}/imports/mapping/templates`

保存当前案件内可复用的 Field Mapping 模板。

请求字段：

* `name`
* `target_source_type`
* `column_map`
* `constants`
* `transforms`：可选，保存同 Field Mapping Preview / Apply 的 deterministic transform config
* `time_format`

返回：

* `case_id`
* `template_id`
* `name`
* `target_source_type`
* `column_map`
* `constants`
* `transforms`
* `time_format`
* `canonical_schema_version`
* `created_at`
* `template_abs_path`
* `template_rel_path`
* `template_sha256`
* `audit.action_type = mapping.template.saved`
* `audit.audit_id`

约束：

* 模板保存到 `cases/<case_id>/config/mappings/templates/`。
* 模板不保存 `source_evidence_id`、Evidence 路径、Evidence SHA256、normalized artifact 路径、normalized artifact SHA256、命令输出、密钥或 `.env` 内容。
* 模板只保存 mapping rule，不代表 confirmed fact。
* 写入 `mapping.template.saved` audit。
* 不写 EvidenceRecord、Graph、Task 或 Command。
* 不调用 MiniMax，不执行命令，不默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

`GET /api/cases/{case_id}/imports/mapping/templates`

列出当前案件下 `config/mappings/templates/` 中的 mapping templates。

返回：

* `case_id`
* `templates`
* `warnings`

约束：

* 只读，不写 audit。
* 只读取当前案件目录下的模板，不读取其他案件或全局模板。
* 忽略普通 mapping profile JSON，只扫描 `templates/` 子目录。
* 单个损坏模板以 bounded warning 返回，不阻断有效模板列表。

`GET /api/cases/{case_id}/imports/mapping/templates/{template_id}`

读取单个 mapping template，用于前端预填 Field Mapping UI。

约束：

* 只读，不写 audit。
* 只允许读取当前案件 `config/mappings/templates/` 下的模板。
* `canonical_schema_version` 不兼容时返回 400。
* 模板不存在返回 404。
* 套用模板是前端表单预填动作，不自动调用 Preview 或 Apply Mapping。

### 3.0.3 Browser File Upload Import v1

`POST /api/imports/upload`

Multipart 上传单个文件并导入为 raw Evidence。

请求字段：

* `case_id`
* `source_type`：受控枚举，默认建议为 `generic_log`。
* `file`：浏览器上传的单个文件。

返回：

* `evidence_id`
* `source_type`
* `original_filename`
* `source_abs_path` / `source_rel_path`：上传暂存文件路径，位于 `cases/<case_id>/imports/uploads/`
* `stored_abs_path` / `stored_rel_path`：Evidence raw 仓库路径，位于 `cases/<case_id>/evidence/raw/`
* `sha256`
* `parser_status`
* `detected_format`
* `ioc_summary`
* `raw_preview`

约束：

* 后端必须流式写盘到 `cases/<case_id>/imports/uploads/`。
* 上传文件名必须消毒，并校验最终路径不逃逸当前 case workspace。
* 写盘后复用 `import_evidence_path`，保持 Evidence ID、SHA256、raw preview、IOC summary、路径双记录和 audit 行为一致。
* 空文件返回 400；超过 P1 v1 上传大小上限返回 413，并清理 partial staging file。
* 普通上传只写 Evidence、`ioc_summary` 和 Audit，不自动写 Graph / Task / confirmed fact。
* 不调用 MiniMax，不执行命令，不默认脱敏，不得返回 `MiniMax_API_KEY` 明文或任何密钥值。
* ZIP bundle、多文件批量、拖拽上传和上传进度条不属于 v1。

### 3.0.4 ZIP Bundle Import v1

`POST /api/imports/upload-bundle`

Multipart 上传单个 ZIP 日志包，并把其中支持的普通文件逐条导入为 raw Evidence。

请求字段：

* `case_id`
* `source_type`：受控枚举，整包统一应用，默认建议为 `generic_log`。
* `file`：浏览器上传的单个 `.zip` 文件。

返回：

* `case_id`
* `bundle_id`
* `status`：`completed`、`partial` 或 `empty`
* `source_type`
* `original_filename`
* `zip_abs_path` / `zip_rel_path`
* `zip_sha256`
* `manifest_abs_path` / `manifest_rel_path`
* `manifest_sha256`
* `imported`：逐条 imported Evidence，包含 ZIP entry、Evidence ID、source_type、stored paths、SHA256、detected_format、IOC summary 和 warnings
* `skipped`：逐条 skipped entry，包含 ZIP entry、reason 和 bounded detail
* `warnings`
* `audit.action_type = import.bundle.completed`
* `audit.audit_id`

约束：

* 后端必须流式写 ZIP 到 `cases/<case_id>/imports/bundles/<bundle_id>/source/`。
* 安全解压到 `cases/<case_id>/imports/bundles/<bundle_id>/extracted/`。
* 每个安全普通文件必须复用 `import_evidence_path`，保持 Evidence ID、SHA256、raw preview、IOC summary、路径双记录和 audit 行为一致。
* ZIP Bundle Manifest 保存到 `cases/<case_id>/imports/bundles/<bundle_id>/manifest.json`。
* Manifest 是组织 artifact，不创建 EvidenceRecord，不写 Graph / Task / Command，也不生成 confirmed fact。
* ZIP entry 必须防 Zip Slip：绝对路径、盘符路径、UNC 路径、`..` path segment 或 resolve 后逃逸 extracted root 的条目必须 skip。
* 解压必须有 bounds：entry count、per-entry bytes、total extracted bytes、compression ratio。
* v1 不递归 nested ZIP；nested ZIP 作为 skipped entry 返回。
* source_type 是整包统一 override，v1 不做 per-file source_type inference。
* ZIP Bundle Import 不调用 MiniMax，不执行命令，不默认脱敏，不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

`POST /api/imports/evidence`

通过本机路径导入 Evidence。

请求字段：

* `case_id`
* `source_path`：后端主机可访问的本机文件路径。
* `source_type`：受控枚举，默认建议为 `generic_log`。

返回：

* `evidence_id`
* `source_type`
* `original_filename`
* source / stored 的绝对路径和相对 `TRACEUSB_HOME` 路径
* `sha256`
* `parser_status`
* `detected_format`
* `ioc_summary`
* `raw_preview`

`POST /api/imports/paste`

将手工粘贴文本保存到案件 `imports/` 目录，再导入为 Evidence。

请求字段：

* `case_id`
* `text`
* `source_type`
* `filename`：可选，用于生成原始粘贴文件名。

`POST /api/imports/iocs/promote`

将某条 Evidence `ioc_summary` 中的 candidate IOC 人工升级为 Graph `ClueNode`。

请求字段：

* `case_id`
* `evidence_id`
* `ioc_type`
* `value`

约束：

* P0 路径导入和粘贴导入不依赖浏览器 UploadFile；P1 Browser File Upload Import v1 使用 `python-multipart` 支持单文件上传。
* Initial Full-Access Prototype 阶段不默认脱敏 raw preview、IOC 或原始路径。
* 不得返回 `MiniMax_API_KEY` 明文。
* `firewall_log`、`router_nat`、`dhcp_inventory` 导入时必须是 CSV，并校验 NAT Trace 必需列；不符合时返回 400，避免污染 NAT Trace。
* 普通导入只写 Evidence、`ioc_summary` 和 Audit，不自动写 Graph / Task。
* `promote` 必须引用已存在 Evidence 中的 IOC，并写入 `ioc.promoted_to_graph` Audit。

## 3.1 NAT Trace 回溯

`POST /api/cases/{case_id}/nat-trace`

基于已导入并落盘的 `firewall_log`、`router_nat` 和 `dhcp_inventory` Evidence 执行 NAT 回溯。

请求字段：

* `foreign_ioc`：可选，境外 IOC。
* `public_egress_ip`：可选，公网出口 IP。
* `router_interface`：可选，路由器接口 IP。
* `time_window_minutes`：时间容差窗口，默认 5 分钟。
* `commit`：默认 `false`。`false` 只 preview，不写图谱、任务或审计；`true` 在高可信唯一匹配时写入 Graph / Task / Audit。

返回：

* `matches`：下游主机候选，包含 `downstream_host_ip`、`hostname`、`confidence`、`evidence_refs`、`raw_rows`。
* `blockers`：缺失日志、无匹配、多候选、时间不确定等阻塞原因。
* `committed`：是否已写入确认关系。
* `blocker_committed`：如果无法高可信定位，是否写入 QuestionNode / waiting_customer Task。

约束：

* Initial Full-Access Prototype 阶段不脱敏 raw rows。
* `commit=false` 必须不改变 case.db。
* 只有四元组、protocol、时间窗匹配且下游主机唯一时，才能自动写入 confirmed graph 关系。
* 无匹配、多候选或证据缺失时，不得写入确认 Asset 关系，只能返回 blocker 或写入 QuestionNode / waiting_customer Task。
* 每个 match 必须返回 `evidence_refs`，关键结论必须可追溯到 Evidence ID。
* 不得返回 `MiniMax_API_KEY` 明文。

## 3.2 Deterministic Triage Correlation

`POST /api/cases/{case_id}/triage-correlation`

基于当前案件中已导入的 Windows triage Evidence 和 Windows Quick Triage command stdout，执行确定性关联。

请求字段：

* `commit`：默认 `false`。`false` 只 preview，不写 Graph / Audit；`true` 只在 high-confidence deterministic match 时写入 Graph 和 `triage_correlation.committed` Audit。

返回：

* `matches`：命中的 host / process / IOC 关联，包含 confidence、process_id、process_name、remote_ip、Evidence ID 链和预计 Graph edge IDs。
* `blockers`：缺失 Evidence、解析失败、无 IOC match 或歧义结果。
* `hypotheses`：不能写成 confirmed Graph 的 response-level 假设。
* `committed`、`created_node_ids`、`created_edge_ids`、`audit_id`。

约束：

* 不调用 MiniMax 或其他 LLM。
* 不引入命令限制、审批、脱敏或危险操作阻断。
* `commit=false` 必须不改变 case.db。
* 只有 high-confidence deterministic match 写入 Graph；medium / ambiguous / no-match 只返回，不落 confirmed fact。
* 每条 confirmed Graph edge 必须带 Evidence ID。
* 不得返回 `MiniMax_API_KEY` 明文。

## 3.3 Evidence Traceability

`GET /api/cases/{case_id}/traceability/edges/{edge_id}`

返回以 Graph edge 为 anchor 的只读证据链，包含 edge、source_node、target_node、supporting_evidence、related_commands、related_tasks、audit_events、confirmed_facts、hypotheses 和 deterministic_explanation。

`GET /api/cases/{case_id}/traceability/evidence/{evidence_id}`

返回以 Evidence 为 anchor 的只读证据链，包含 evidence、related_edges、related_nodes、related_commands、related_tasks、audit_events、confirmed_facts、hypotheses 和 deterministic_explanation。

约束：

* 不调用 MiniMax 或其他 LLM。
* 不执行命令。
* 不写 Graph、Evidence、Task、Command 或 Audit。
* confirmed_facts 只能来自当前案件中能追溯到 Evidence ID 的记录。
* 没有 Evidence ID 的 edge、HypothesisNode、QuestionNode、blocker context 只能进入 hypotheses。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 3.4 Deterministic Persistence Analysis

`POST /api/cases/{case_id}/persistence-analysis`

基于当前案件中已落盘的 Windows Quick Triage persistence Evidence 和 scenario fixture Evidence 执行确定性持久化分析。

请求字段：

* `commit`：默认 `false`。`false` 只 preview，不写 Graph / Audit；`true` 只把 high-confidence deterministic match 写入 Graph 和 `persistence_analysis.committed` Audit。

返回：

* `matches`：已确认的 persistence match，包含 kind、name、command、path、location、Evidence ID、confidence、reason 和预计 Graph IDs。
* `hypotheses`：可疑路径、RunOnce、用户目录可执行文件、伪装进程名等 heuristic suspicious finding。
* `blockers`：缺失 persistence Evidence、解析失败或无可用输入。
* `committed`、`created_node_ids`、`created_edge_ids`、`audit_id`。

输入来源：

* Quick Triage command stdout 中的 services、startup-commands、run-keys、scheduled-tasks。
* 内置 scenario fixture source types：`windows_services`、`windows_startup_commands`、`windows_run_keys`、`windows_scheduled_tasks`。

约束：

* 不新增 playbook command execution path，不调用 MiniMax 或其他 LLM。
* 不引入命令限制、审批、脱敏或危险操作阻断。
* `commit=false` 必须不改变 case.db。
* Confirmed Graph 写入必须同时满足 Evidence ID 存在，且命中当前 Graph 中已存在的 IOC `ClueNode` 或 evidence-backed `ProcessNode`。
* Heuristic suspicious finding 不得升级为 confirmed Graph fact，只能作为 Hypothesis 返回。
* 每条 committed `EDGE-PERSIST-*` 必须带 Evidence ID，并可通过 Evidence Traceability endpoint 回溯 supporting Evidence。
* Persistence evidence 不得 self-seed IOC 或 process context。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 4. AI Direct Command

`POST /api/commands/run`

复用 `app.services.command_executor.execute_command` 执行 PowerShell 或 cmd 命令，并返回 evidence_id、stdout/stderr/evidence 的绝对路径和相对路径、exit code、output_sha256，以及 additive `audit_id`。`audit_id` 对应本次 `command.finished` 审计事件；旧客户端可以忽略该新增字段。

`execute_command()` 的所有调用路径使用统一 child environment policy：不向 Command 子进程继承 `MiniMax_API_KEY` 或任何 `TRACEUSB_MCP_*` capability/header 变量。该策略只阻止系统 secret 被环境继承，不改写 command text 或 stdout/stderr 原始 bytes；用户显式提供的原始证据内容仍按 Initial Full-Access Prototype 规则完整落盘，不引入默认脱敏。

Initial Full-Access Prototype 阶段不增加命令白名单、危险命令拦截、审批阻断或默认脱敏。

## 5. AI 阶段推进记录

`POST /api/ai/progress-note`

`POST /api/ai/progress-note/sample`

复用 `app.services.progress_notes.render_progress_note` 输出固定章节 Markdown，用于展示当前进展、当前瓶颈和下一步建议。

## 5.1 Deterministic Progress Note Artifact

`POST /api/cases/{case_id}/reports/progress-note`

保存当前 case deterministic Progress Note Markdown artifact。该 endpoint 复用 `GET /api/cases/{case_id}/status` 的 `progress_note_markdown`，不调用 MiniMax 或其他云端 LLM。

返回：

* `case_id`
* `markdown`
* `abs_path`
* `rel_path`
* `sha256`
* `audit.action_type = report.progress_note.saved`
* `audit.audit_id`

约束：

* Markdown 保存到 `cases/<case_id>/reports/progress-notes/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 写入 `report.progress_note.saved` audit。
* 不得返回 `MiniMax_API_KEY` 明文。

## 5.1a Customer Request / Interview Pack v1

`POST /api/cases/{case_id}/reports/request-pack`

基于当前 Case Status、Task 和 Graph read service deterministic 生成客户询问清单 Markdown + JSON artifact。该 endpoint 用于把当前 blocker / waiting Task 转换为可发给客户或现场人员的缺失资料请求。

返回：

* `case_id`
* `markdown`
* `pack`
  * `schema_version = traceusb.customer_request_pack.v1`
  * `summary_counts`
  * `items`
  * `side_effects`
  * `warnings`
* `md_abs_path` / `md_rel_path` / `md_sha256`
* `json_abs_path` / `json_rel_path` / `json_sha256`
* `audit.action_type = report.request_pack.saved`
* `audit.audit_id`

约束：

* Markdown / JSON 保存到 `cases/<case_id>/reports/request-packs/`。
* 每个 item 必须包含 `item_id`、`category`、`priority`、`question`、`why_needed`、`source_type`、`source_ref`、`task_id`、`evidence_ids`、`advisory` 和 `confirmed_fact`。
* 每个 item 必须保持 `advisory=true`、`confirmed_fact=false`。
* 生成动作只写 artifact 和 `report.request_pack.saved` audit。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Python 或任何主机命令。
* 不发送 email / IM / ticket，不跟踪客户回复。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* 客户回复必须通过 Log Import / Browser Upload / Paste 导入为 Evidence。
* 不新增命令限制、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 5.1b Customer Reply Import / Blocker Recovery v1

`POST /api/cases/{case_id}/blocker-recovery/link`

将已导入的客户回复 Evidence 显式关联到 blocker Task 和可选 Request Pack item，保存 JSON link artifact，并返回 resume hint。

请求字段：

* `evidence_id`
* `task_id`
* `request_pack_rel_path`：可选，必须是当前案件内 Request Pack JSON artifact。
* `request_item_id`：可选。
* `request_item_source_ref`：可选。
* `operator_note`：可选。

返回：

* `case_id`
* `link`
* `abs_path` / `rel_path` / `sha256`
* `audit.action_type = blocker.recovery.linked`

约束：

* link artifact 保存到 `cases/<case_id>/recovery/blocker-links/`。
* 不自动 transition Task；resume 必须继续调用既有 Task transition endpoint。
* 不调用 MiniMax，不执行命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 5.1c Web Log Analysis v1

`POST /api/cases/{case_id}/web-log-analysis`

基于当前案件中已导入的 `web_log` 和 `auth_log` Evidence 执行离线 deterministic Web / Auth 日志分析。

请求字段：

* `commit`：默认 `false`。`false` 只 preview，不写文件或 audit；`true` 写 derived artifact 和 audit。
* `assume_year`：可选。用于 Linux `auth.log` 这类缺少年份的时间戳；缺省使用当前 UTC 年。

返回：

* `schema_version = traceusb.web_log_analysis.v1`
* `case_id`
* `commit`
* `summary`
  * `input_evidence_count`
  * `web_event_count`
  * `auth_event_count`
  * `finding_count`
  * `correlation_count`
  * `skipped_count`
* `web_events`
* `auth_events`
* `findings`
  * `suspicious_uri`
  * `http_error_burst`
  * `auth_failure_burst`
* `correlations`
  * `hypothesis_type = web_auth_candidate_path`
* `hypotheses`
* `artifact`：commit 时返回 `abs_path`、`rel_path`、`sha256`
* `audit.action_type = web_log_analysis.committed`：commit 时返回
* `side_effects`
* `warnings`

约束：

* 只解析已导入 Evidence，不接收任意文件路径。
* `commit=false` 不写 case.db、不写文件、不写 audit。
* `commit=true` 只写 `cases/<case_id>/derived/web-log-analysis/` JSON artifact 和 `web_log_analysis.committed` audit。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* findings / correlations / hypotheses 必须保持 `advisory=true`、`confirmed_fact=false`。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Linux shell 或任何主机命令。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 5.1d Investigation Review Export v1

`POST /api/cases/{case_id}/reports/review`

基于当前案件中已落盘的 Graph、Timeline、Evidence、Task、Command、Audit 和 case-local artifacts，生成 deterministic investigation review JSON + Markdown artifact。该 endpoint 用于复盘调查路径，不是最终客户正式报告。

返回：

* `schema_version = traceusb.investigation_review.v1`
* `case_id`
* `review_id`
* `generated_at`
* `review`
  * `trace_paths`
  * `timeline_highlights`
  * `confirmed_facts`
  * `hypotheses`
  * `blockers`
  * `artifact_refs`
  * `evidence_refs`
  * `boundary`
  * `side_effects`
* `json_abs_path` / `json_rel_path` / `json_sha256`
* `md_abs_path` / `md_rel_path` / `md_sha256`
* `summary`
* `warnings`
* `audit.action_type = report.review.saved`

约束：

* JSON / Markdown 保存到 `cases/<case_id>/reports/reviews/`。
* Confirmed Facts 必须带 Evidence ID。
* Hypotheses、blockers、retrieval hits 和 advisory findings 必须保持 `advisory=true`、`confirmed_fact=false`。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Python 或任何主机命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* v1 明确不生成 graph image、browser capture、Playwright screenshot、canvas output 或任何视觉渲染 artifact。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 5.1e Linux Quick Triage Analysis v1

`POST /api/cases/{case_id}/linux-triage-analysis`

基于当前案件中已导入的 `linux_processes`、`linux_network`、`linux_cron`、`linux_systemd` 和 `auth_log` Evidence 执行离线 deterministic Linux triage 分析。

请求字段：

* `commit`：默认 `false`。`false` 只 preview，不写文件或 audit；`true` 写 derived artifact 和 audit。
* `assume_year`：可选。用于 Linux `auth.log` 这类缺少年份的时间戳；缺省使用当前 UTC 年。

返回：

* `schema_version = traceusb.linux_triage_analysis.v1`
* `case_id`
* `commit`
* `summary`
  * `input_evidence_count`
  * `process_count`
  * `network_connection_count`
  * `cron_entry_count`
  * `systemd_unit_count`
  * `auth_event_count`
  * `finding_count`
  * `hypothesis_count`
  * `skipped_count`
* `processes`
* `network_connections`
* `cron_entries`
* `systemd_units`
* `auth_events`
* `findings`
  * `linux_suspicious_process_path`
  * `linux_suspicious_outbound_connection`
  * `linux_suspicious_listener`
  * `linux_cron_persistence`
  * `linux_systemd_persistence`
  * `linux_auth_failure_burst`
* `hypotheses`
* `artifact`：commit 时返回 `abs_path`、`rel_path`、`sha256`
* `audit.action_type = linux_triage_analysis.committed`：commit 时返回
* `side_effects`
* `warnings`

约束：

* 只解析已导入 Evidence，不接收任意文件路径。
* `commit=false` 不写 case.db、不写文件、不写 audit。
* `commit=true` 只写 `cases/<case_id>/derived/linux-triage/` JSON artifact 和 `linux_triage_analysis.committed` audit。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* findings / hypotheses 必须保持 `advisory=true`、`confirmed_fact=false`。
* 不调用 MiniMax 或其他 LLM。
* 不执行 PowerShell / cmd / Linux shell、SSH 或任何主机命令。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。

## 5.2 Deterministic Final Report Draft Artifact

`POST /api/cases/{case_id}/reports/final-draft`

基于当前 case.db deterministic 生成最终报告草稿 Markdown artifact。该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断。若 Timeline 已包含 event-level Windows Event observation，报告只能按 observed / recorded 语气展示，不自动生成攻击确认结论。

Query：

* `variant`：可选，`full` / `brief`，默认 `full`。非法值返回 400，错误信息不得包含密钥。

返回：

* `case_id`
* `schema_version = traceusb.final_report.v2`
* `report_id`
* `variant`
* `side_effects`
* `markdown`
* `abs_path`
* `rel_path`
* `sha256`
* `audit.action_type = report.final_draft.saved`
* `audit.audit_id`

约束：

* Markdown 保存到 `cases/<case_id>/reports/final-drafts/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 写入 `report.final_draft.saved` audit，audit details 必须包含 `schema_version`、`report_id` 和 `variant`。
* `Confirmed Facts` 章节只能包含带 Evidence ID 的 Evidence、Graph 或 Command 记录。
* 无 Evidence ID 的 Graph edge、HypothesisNode、QuestionNode、ready / blocked Task 和 blocker context 只能进入未确认或待验证章节。
* Evidence Appendix 只列 Evidence ID、source_type、文件名、SHA256 和相对路径，不内联原始日志或完整命令输出。
* `full` / `brief` 是 deterministic fixed variants，不是任意模板引擎。
* `side_effects.calls_llm=false`、`side_effects.renders_images=false`。
* 不得返回 `MiniMax_API_KEY` 明文。

## 5.3 DOCX Final Report Export v1

`POST /api/cases/{case_id}/reports/final-draft/docx`

基于当前 deterministic Final Report Draft report model 生成 Word-compatible `.docx` artifact。该 endpoint 不调用 MiniMax，不新增事实判断，不写 Graph / Task / Evidence / Command。

Query：

* `variant`：可选，`full` / `brief`，默认 `full`。

返回：

* `case_id`
* `schema_version = traceusb.final_report.v2`
* `report_id`
* `variant`
* `side_effects`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_docx.saved`
* `audit.audit_id`

约束：

* DOCX 保存到 `cases/<case_id>/reports/final-drafts/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 使用 stdlib-only minimal OOXML writer，不新增 `python-docx` / `lxml` 等 runtime dependency。
* DOCX 必须保留 Evidence ID references 和 Evidence Appendix SHA256。
* audit details 必须包含 `schema_version`、`report_id` 和 `variant`。
* 不得返回 `MiniMax_API_KEY` 明文。

## 5.4 PDF Final Report Export v1

`POST /api/cases/{case_id}/reports/final-draft/pdf`

基于当前 deterministic Final Report Draft report model 生成 `.pdf` artifact。该 endpoint 不调用 MiniMax，不新增事实判断，不写 Graph / Task / Evidence / Command。

Query：

* `variant`：可选，`full` / `brief`，默认 `full`。

返回：

* `case_id`
* `schema_version = traceusb.final_report.v2`
* `report_id`
* `variant`
* `side_effects`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_pdf.saved`
* `audit.audit_id`

约束：

* PDF 保存到 `cases/<case_id>/reports/final-drafts/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 使用 `reportlab>=5.0.0` 直接生成 PDF，并注册 `STSong-Light` CID font 支持中文文本。
* PDF 必须保留 Evidence ID references 和 Evidence Appendix SHA256。
* audit details 必须包含 `schema_version`、`report_id` 和 `variant`。
* 不做 graph image、browser capture、Playwright screenshot、logo、封面美术或出版级 layout。
* 不得返回 `MiniMax_API_KEY` 明文。

## 6. AI 下一步建议 / Case-aware Recommendations

`POST /api/ai/recommendations`

基于当前案件的 Case Status 调用 MiniMax 生成只读 AI 下一步建议，并把 JSON / Markdown artifact 保存到案件工作区。

请求字段：

* `case_id`：目标案件 ID。
* `focus`：可选，本次建议关注点。
* `use_evidence_pack`：可选，默认 `false`。为 `true` 时把 compact Evidence Pack 注入 prompt。
* `evidence_pack_query`：可选。为空时使用 `focus` 或后端默认查询。

返回：

* `case_id`
* `status`：当前为 `generated`。
* `focus`
* `confirmed_facts`：后端 deterministic 生成的已证实事实，不信任 LLM 返回值。
* `high_confidence_judgments`
* `hypotheses`
* `missing_info`
* `recommended_tasks`
* `recommended_commands`
* `evidence_refs`：过滤后的当前案件 Evidence ID。
* `warnings`：JSON 解析降级、非法 evidence_ref 等告警。
* `evidence_pack`：启用 `use_evidence_pack` 时返回 compact Evidence Pack；未启用时为 `null` 或缺省。
* `json_abs_path` / `json_rel_path`
* `markdown_abs_path` / `markdown_rel_path`

约束：

* MiniMax 未配置时返回 503，错误信息不得包含 `MiniMax_API_KEY` 明文或任何密钥值。
* P0 只读 advisory，不自动写 Graph / Task，不把 AI 推断升级为最终事实。
* `confirmed_facts` 必须由后端从 case.db deterministic 重建，LLM 返回的 `confirmed_facts` 必须丢弃。
* LLM 返回的 `evidence_refs` 必须白名单过滤到当前案件已存在 Evidence ID，非法引用写入 `warnings`。
* LLM 返回 invalid JSON 时不返回 HTTP 500，应保留 deterministic `confirmed_facts` 并返回空 advisory 字段和 `warnings`。
* Artifact 路径必须同时返回当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* Evidence Pack context 只用于 prompt context，不写入 `confirmed_facts`，不自动写 Graph / Task。
* Initial Full-Access Prototype 阶段不默认脱敏建议内容、Evidence ID 或 artifact path。

## 7. AI Direct Command Agent Loop

`POST /api/ai/direct-command-loop`

调用 MiniMax 生成结构化 JSON 决策，并在最多 10 步内循环执行 AI Direct Command。

请求字段：

* `case_id`：目标案件 ID。
* `objective`：本轮 Agent Loop 调查目标。
* `max_steps`：最大步数，范围 1-10。
* `use_evidence_pack`：可选，默认 `false`。为 `true` 时把 compact Evidence Pack 注入 Agent Loop prompt。
* `evidence_pack_query`：可选。为空时使用 `objective` 作为 Evidence Pack 查询。

返回：

* `case_id`
* `objective`
* `status`：`stopped`、`llm_parse_error` 或 `max_steps_reached`
* `steps`：每一步 action、command_id、command_text、shell_type、exit_code、evidence_id、stdout/stderr snippet 等
* `summary`
* `progress_note`
* `evidence_ids`
* `evidence_pack`：启用 `use_evidence_pack` 时返回 compact Evidence Pack；未启用时缺省。
* `context_packet`：P1 起返回本轮 deterministic context artifact，包含 `context_id`、`abs_path`、`rel_path`、`sha256` 和 `audit.action_type=ai.context.saved`

约束：

* HTTP 200 不代表业务完全成功；前端必须检查 `status`。例如 `llm_parse_error` 是 200 响应中的业务停止状态。
* MiniMax 未配置时返回 503，错误信息不得包含 `MiniMax_API_KEY` 明文或任何密钥值。
* 每一步命令输出必须按 Command 执行器规则完整落盘，并生成 Evidence ID。
* 每个 terminal status（`stopped`、`llm_parse_error`、`max_steps_reached`）都必须保存 context packet 到 `cases/<case_id>/ai/context/`。
* Context packet 中 AI rationale / summary / next_steps 是 advisory，不能直接写 Graph / Task / confirmed fact。
* Evidence Pack context 只用于 prompt context，不改变 Agent Loop 命令生成/执行策略，不新增审批或阻断。
* Initial Full-Access Prototype 阶段不增加命令白名单、危险命令拦截、审批阻断或默认脱敏。
* 便携 smoke 可通过 `TRACEUSB_FAKE_MINIMAX_RESPONSES` 设置离线 fake MiniMax responses，用于验证 Agent Loop 链路，不用于真实运行默认行为。

### 7.1 AI Direct Command Context APIs

`GET /api/cases/{case_id}/ai/contexts`

列出当前案件已保存的 Agent Loop context packets。

返回：

* `case_id`
* `contexts`：每个条目包含 `context_id`、`rel_path`、`abs_path`、`sha256`、`objective`、`status`、`step_count`、`evidence_ids` 和 `created_at`
* `warnings`：损坏或不可读 context JSON 的 bounded warning

`GET /api/cases/{case_id}/ai/contexts/{context_id}`

读取单个 Agent Loop context packet。

返回：

* `schema_version=traceusb.ai_context.v1`
* `context_id`
* `case_id`
* `objective`
* `status`
* `max_steps`
* `summary`
* `evidence_ids`
* `steps`
* `progress_note`
* `review_notes`
* `side_effects`

约束：

* 只读，不写 Graph、Task、EvidenceRecord、Command 或 confirmed fact。
* 不调用 MiniMax，不执行命令，不新增命令限制、审批或默认脱敏。
* `context_id` 必须匹配 `AICTX-YYYYMMDDTHHMMSSZ-<suffix>`，非法值返回 400，不存在返回 404。
* 返回路径必须同时支持当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。

### 7.2 Codex Runtime Async Run APIs

`POST /api/agent/runs`

仅在 `TRACEUSB_AGENT_BACKEND=codex_runtime` 时接受。请求沿用 `case_id`、`message` 与 optional `conversation_context`；快速 atomic create+owner claim 后注册 background task，返回 HTTP 202、`run_id`、`poll_url`、`status`、`terminal=false` 与 `retry_after_ms`。注册或启动失败必须写 durable failure disposition，不得 fallback 到 legacy。

`GET /api/agent/runs/{run_id}`

只读扫描 portable Case durable Store。active Run 返回 `retry_after_ms`；terminal Run 返回由 durable aggregate/terminal Artifact 重建的 `result`。GET 不回收 owner、不执行 Tool、不写案件状态。

`POST /api/agent/chat`

`codex_runtime` 是部署默认，返回与 `POST /api/agent/runs` 相同的 HTTP 202 polling wrapper；显式部署级 `TRACEUSB_AGENT_BACKEND=legacy_deterministic` 保留原同步 HTTP 200 rollback contract。API 不提供 per-request backend switch，任何 Runtime 失败都不得自动 fallback。

Runtime Turn 使用既有 per-stage deadline、15 分钟 cumulative soft stop 和 30 分钟 hard ceiling；SSE 与 operator cancel endpoint deferred。

#### 7.2.1 Conversation Attachment Intake APIs（2026-08-23 UX follow-up）

`POST /api/agent/attachments`

接收 multipart `case_id + file`。单文件最多 100 MiB，streaming 写入 current Case，计算 SHA256，
创建 opaque `ATT-<32 hex>` 与 `agent.attachment.staged` Audit；成功不等于 Evidence，返回值不得向模型
暴露 host path authority。

`GET /api/agent/attachments?case_id=<case_id>&limit=<1..50>`

只读列出 current Case 的 bounded attachment projection。Conversation 的 paste/drop/multiple picker 全部
复用这两个 endpoint，不新增批量上传 HTTP authority；多文件只是客户端 bounded queue。ZIP 的 Evidence
Bundle 选项复用既有 `POST /api/imports/upload-bundle`，Archive/YARA 选项继续复用 staged attachment。

本 UX follow-up 未修改请求/响应 schema、Runtime Registry exact 42、10-step budget、Evidence Gate、
single-writer、secret 或 `TRACEUSB_HOME/cases` 边界。

### 7.3 Runtime Operator Confirmation APIs

`GET /api/agent/confirmations?case_id=<case_id>&limit=<1..50>`

只读列出current Case最近的bounded Confirmation metadata。有效pending/resolved authority返回完整bounded card；明确缺失source authority可返回不携带有效decision的`orphaned`诊断；tamper/conflict不伪装成正常记录，并计入`invalid_count`。

`GET /api/agent/confirmations/{confirmation_id}?case_id=<case_id>`

读取单个Confirmation并重新验证source Run、completed `confirmation_request` ToolCall、exact ToolOutcome、request/resolve Audit与current Evidence authority。非法ID或decision输入返回typed 400，不存在返回404，authority conflict返回409。

`POST /api/agent/confirmations/{confirmation_id}/resolve`

请求：

```json
{
  "case_id": "CASE-...",
  "decision": "approved",
  "note": "可选操作员说明"
}
```

约束：

* `decision`只允许`approved|rejected`；状态只允许`pending -> approved|rejected`，first decision wins。
* Confirmation row与`agent.confirmation.resolved` Audit在同一`BEGIN IMMEDIATE`事务写入；source authority必须在取得写锁后重新验证。
* 相同decision+note的exact replay幂等；不同decision或note固定返回409。
* DB decision已提交但Audit mirror失败时返回HTTP 500、`code=confirmation_resolved_audit_mirror_failed`、`decision_committed=true`与`retry_requires_exact_payload=true`；相同payload重试只修复mirror。
* response返回immutable Confirmation、Evidence/Audit refs与固定continuation message，但不执行requested action、不自动启动Run、不创建Evidence、Claim、Graph、Task或Command。
* Confirmation/operator decision只是workflow state，不是confirmed fact；response不得泄露API Key或MCP capability。

### 7.4 Runtime Case Evidence Bundle Tool

本切片不新增 HTTP 写接口；成熟调用方继续使用 `POST /api/cases/{case_id}/exports/bundle`。默认 Codex Runtime 经 `POST /api/agent/chat` 或 `POST /api/agent/runs` 调用 model-visible `case_evidence_bundle_generate`。

Runtime Tool 请求只接受 `{}`。成功响应经 Agent Chat durable mapper投影为：

* 一个 completed `case_evidence_bundle_generate` ToolCall
* exact 3 个 case-local ArtifactRefs
* empty Evidence refs
* `export.bundle.saved` Audit ref
* advisory / `confirmed_fact=false`

Runtime Tool 不接受 caller-supplied Case ID、path、bundle ID、include/exclude rule 或 Raw Evidence copy policy。每个新 ToolCall生成新 snapshot；completed replay返回原 outcome。hygiene/resource pre-write rejection为durable `FAILED`，post-write uncertainty为`outcome_unknown`且不得自动retry。

Case Evidence Bundle History list/download 是 operator-facing read-only HTTP surface，不加入 model-visible Tool Registry；因此该 inspector 切片自身不改变 Runtime Tool boundary。它完成时边界为exact 18 tools，后续七个typed analyzer将边界增至exact 25，Customer-authorized MiniMax Evidence Egress增加`evidence_excerpt_share`形成exact 26，Runtime Final Report Export增加`final_report_export`形成exact 27，Runtime Evidence Timeline Read增加`timeline_read`形成exact 28，Runtime Evidence Traceability Read增加`traceability_read`形成exact 29，Runtime Native EVTX Parse增加`windows_evtx_parse`形成exact 30，Runtime Customer Request Pack Generate形成exact 31，Runtime IOC Candidate Promotion再形成当前exact 32 tools，10-step budget不变。AI 如需生成新的Case Evidence Bundle snapshot仍只能调用 `case_evidence_bundle_generate`，history inspector 不提供 delete、overwrite、repair 或 Raw Evidence download。

Existing `GET /api/cases/{case_id}/timeline`继续作为operator-facing Case Timeline
read surface；`timeline_read`是独立model-visible bounded adapter，不改变HTTP
response。Runtime Tool必须显式提交Evidence scope并通过integrity Gate，不能用HTTP
全Case read绕过Evidence scope、window、limit或model-safe projection。

## 8. Windows Quick Triage Playbook

`POST /api/playbooks/windows-quick-triage/run`

顺序执行 P0 Windows Quick Triage 采集项，复用 `app.services.command_executor.execute_command` 保存每一步 stdout / stderr / evidence JSON，并生成一份薄 manifest Evidence。

请求字段：

* `case_id`：目标案件 ID。
* `run_id`：可选。为空时后端生成唯一 run ID。
* `target_host`：可选。用于将对应 Host Triage Task 置为 completed；不作为命令执行限制。

返回：

* `run_id`
* `case_id`
* `target_host`
* `status`：`completed` 或 `partial`
* `steps` / `commands`：每个采集项的 step、command_id、shell_type、exit_code、status、Evidence ID 和输出相对路径
* `manifest_evidence_id`
* `manifest_abs_path`
* `manifest_rel_path`
* `manifest_sha256`
* `evidence_ids`
* `summary`
* `progress_note`
* `completed_task_ids`

约束：

* Initial Full-Access Prototype 阶段不增加命令白名单、危险命令拦截、审批阻断或默认脱敏。
* 每个采集项必须使用现有 Command 执行器，输出必须完整落盘并记录绝对路径和相对 `TRACEUSB_HOME` 路径。
* 单个采集项非零 exit code 不阻断 Playbook；timeout 或执行异常记录为 failed / timeout step，整体返回 `partial`。
* manifest Evidence 的 `source_type` 为 `quick_triage_manifest`。
* Progress Note 必须区分“已完成采集”与“可疑行为判断”，不能把未分析的采集结果写成确认结论。
* 不得返回 `MiniMax_API_KEY` 明文。

## 9. Commercial 5A Action Approval API（opt-in）

当前默认 `prototype_full_access` 保持既有 Command 行为。显式
`TRACEUSB_ACTION_POLICY_PROFILE=commercial_5a` 时，`POST /api/commands/run`
additive 接受：

```json
{
  "target": "Probe-owned synthetic PID 4242",
  "purpose": "Validate exact high-risk action approval.",
  "evidence_ids": [],
  "task_ids": ["TASK-..."],
  "policy_approval_id": null
}
```

危险动作首次调用返回 HTTP 428：

```json
{
  "detail": {
    "code": "action_approval_required",
    "approval": {
      "approval_id": "APRV-...",
      "status": "pending",
      "action_digest": "...",
      "risk_tier": "critical",
      "risk_categories": ["process_termination"],
      "one_action": true,
      "one_use": true
    },
    "command_executed": false
  }
}
```

case-local operator API：

```text
GET  /api/agent/action-approvals?case_id=<case_id>
GET  /api/agent/action-approvals/{approval_id}?case_id=<case_id>
POST /api/agent/action-approvals/{approval_id}/resolve
```

resolve body：

```json
{
  "case_id": "CASE-...",
  "decision": "approved",
  "operator_label": "local-operator",
  "note": "Approved for this exact action."
}
```

resolve 不执行 Command。Direct API 必须由操作员携带同一
`policy_approval_id`重发完全相同的 action；Runtime 必须在新 Run / 新 durable
ToolCall 中重试。approved TTL 为服务端时间 30 分钟且只能消费一次。consumed
projection 从 verified result Audit 返回 `result_command_id` /
`result_evidence_id`。

错误边界：

* 缺失/非法 policy context：HTTP 400、no process；
* pending/rejected/expired/mismatch/consumed/orphan/tamper/busy：HTTP 409 或
  durable FAILED、no process；
* consume Audit mirror failure：approval 保持 consumed，HTTP 500
  non-retryable unknown、no process；
* result uncertainty：process 最多一次，返回 non-retryable unknown，禁止自动重试。

Action Approval / decision / Audit 是 workflow/security state，不是 Evidence、
Claim、Graph 或 confirmed fact；response 不得泄露 raw API key。

## 10. Customer-authorized MiniMax Evidence Egress API

case-local operator API：

```text
GET  /api/agent/cloud-evidence-authorizations?case_id=<case_id>
POST /api/agent/cloud-evidence-authorizations
POST /api/agent/cloud-evidence-authorizations/{authorization_id}/revoke
GET  /api/agent/cloud-evidence-transfers?case_id=<case_id>
```

Create body必须包含：

```json
{
  "case_id": "CASE-...",
  "authorization_source": "Customer email",
  "authorization_source_ref": "MAIL-...",
  "operator_label": "local-operator",
  "allowed_data_categories": ["security_log"],
  "allowed_evidence_ids": ["EV-..."],
  "expires_at": "2026-07-27T02:00:00Z",
  "max_excerpt_bytes": 3072,
  "max_total_bytes": 65536
}
```

后端只允许existing current-Case Evidence、closed category、24小时内TTL、单片段
最多3072 bytes、累计最多65536 bytes。`operator_label`是self-declared，
不是authenticated identity。

List response返回当前policy constraints和metadata，并明确
`raw_excerpt_in_response=false`。Transfer response只返回Case/Run/ToolCall/
authorization/Evidence/hash/range/category/purpose/status/Audit refs，不返回Raw
excerpt。

Runtime `evidence_excerpt_share`创建opaque `prepared` transfer。MiniMax Gateway
只在provider egress前执行one-shot substitution；首个合法provider event后标记
`sent`，首个event前的transport uncertainty标记`outcome_unknown`且禁止自动重试。
该API不构成客户身份认证、通用DLP、provider retention或法律合规证明。

## 11. Offline Investigation Handoff API

Operator-facing本地API：

```text
POST /api/cases/{case_id}/handoffs
GET  /api/cases/{case_id}/handoffs?limit=20
GET  /api/cases/{case_id}/handoffs/{handoff_id}/download?artifact=zip|manifest_json|snapshot_json|readme_zh|readme_en
POST /api/investigation-handoffs/restore
```

`POST .../handoffs`不接收路径或内容参数。服务端绑定URL中的existing Case，生成新的
`traceusb.investigation_handoff.v1` append-only snapshot并返回Handoff ID、开放文件/
ZIP portable path和SHA256、内嵌Case Archive摘要、warnings、side effects与
`investigation.handoff.exported` Audit reference。该动作写export文件和Audit，但不
执行Command、不调用LLM、不写Graph/Task/Evidence/Claim或confirmed fact。

History默认20、范围1–100。每个item返回`ready|invalid_path|incomplete|
invalid_manifest|unverified_audit|integrity_metadata_mismatch`状态、warnings、
portable relative path、ZIP hash/size、Case Archive counts和Audit reference。
History只读且不在列表阶段读取Raw Evidence。

Download只接受closed artifact枚举。服务端在返回文件前重新验证current-Case、
Handoff ID、single Audit authority、manifest SHA256、目标artifact SHA256与bounded
path；tamper或authority mismatch返回HTTP 409，非法artifact返回400，不存在返回404。

Restore使用`multipart/form-data`的`file`字段上传外层ZIP，成功返回：

```json
{
  "schema_version": "traceusb.investigation_handoff.restore.v1",
  "case_id": "CASE-...",
  "handoff_id": "IHO-...",
  "verified_file_count": 42,
  "path_rewrite_counts": {
    "cases": 1,
    "evidence": 12,
    "commands": 4
  },
  "case_archive_restore_audit": {
    "action_type": "case.archive.restored",
    "audit_id": "AUD-..."
  },
  "audit": {
    "action_type": "investigation.handoff.restored",
    "audit_id": "AUD-..."
  }
}
```

Restore先验证固定7-member、外层schema/identity、component size/SHA256、
`case_archive.file_count/total_bytes/traceusb_version`与嵌套manifest一致，再调用既有
same-version Case Archive restore。existing Case返回HTTP 409且不覆盖；malformed、
ZIP Slip、absolute/UNC、duplicate、link/reparse、size/ratio/hash/schema mismatch返回
HTTP 400。成功恢复外部AI材料也不会自动创建Evidence或confirmed fact。
