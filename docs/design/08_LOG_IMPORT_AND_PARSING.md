# 08_LOG_IMPORT_AND_PARSING.md：多源日志导入、字段映射与归一化

## 1. 目标

多源日志导入模块负责将不同设备、不同格式、不同字段命名的日志统一成标准事件模型。

## 2. 支持格式

MVP 支持：

* CSV
* JSON
* TXT
* EVTX
* ZIP 日志包
* 手工粘贴文本

P0 当前实现子集：

* 本机路径导入 CSV / JSON / TXT / LOG 文件
* 手工粘贴文本，并保存为案件 `imports/` 下的原始文件
* 导入后复制到 Evidence raw 仓库，计算 SHA256，写入 EvidenceRecord 和审计日志
* 生成轻量 raw preview，不覆盖原始证据
* Windows Event Log 导出 JSON / CSV 可作为 `windows_event_log` Evidence 导入，并通过显式 event parser 生成 derived event artifact
* Native `.evtx` 可作为 `windows_event_log` Evidence 导入；P0 通过 Windows OS-native `Get-WinEvent` 转换为 derived JSON，再复用 Event-Level Timeline Parser 生成 event artifact
* P1 Browser File Upload Import v1 支持浏览器单文件上传为 raw Evidence
* P1 ZIP Bundle Import v1 支持浏览器上传单个 ZIP 日志包，安全解压后逐条导入为 raw Evidence；批量多 ZIP、nested ZIP 递归、per-file source_type 推断、自动厂商识别和复杂字段转换仍延后
* P1 Header Auto Detection / Mapping Preview Assist v1 支持对已导入 CSV Evidence 的 header 做 deterministic mapping suggestion，只预填 Field Mapping 表单，不自动 Preview / Apply，不调用 LLM，不声明真实 vendor support
* P1 Linux Quick Triage Analysis v1 支持对已导入的 Linux triage Evidence 做离线 deterministic analysis，并在 commit 后生成 `linux_event` Timeline observation
* P0 已提供最小 Field Mapping UI，用于对已导入 CSV Evidence 执行手动 `column_map + constants + preview + apply`
* P0 已提供 case-local Mapping Template v1，用于把用户已填写的 mapping rule 保存到当前案件并套用到同案件其他 CSV Evidence；模板只预填表单，仍必须 Preview 后再 Apply
* P1 Deterministic PCAP Analysis v1 支持把 classic PCAP / PCAPNG 作为
  `packet_capture` raw Evidence 导入；import只生成binary preview，不扫描payload
  或binary IOC。正式Runtime通过read-only `pcap_analyze`在显式Evidence scope内
  执行bounded IP/CIDR/port/protocol header分析，保留capture Coverage、parser
  limitations和0-hit非历史缺席语义；不自动写Graph/Task/Claim/derived artifact

后续支持：

* Excel
* XML
* Syslog 原始流
* 厂商 API 导出

## 3. 标准事件字段

归一化后的事件至少包含：

* event_id
* case_id
* evidence_id
* event_time
* timezone
* source_type
* device_name
* src_ip
* src_port
* dst_ip
* dst_port
* protocol
* action
* username
* hostname
* process_name
* process_path
* url
* domain
* user_agent
* raw_message
* parser_name
* confidence

## 4. 字段映射器

当系统无法自动识别字段时，应让用户手动映射。

例如：

* “源地址” 映射为 src_ip
* “目的地址” 映射为 dst_ip
* “访问时间” 映射为 event_time
* “动作” 映射为 action
* “用户名” 映射为 username

### 4.1 P0 实现补充：Vendor Field Mapping Profile v1

P0 增加后端优先的 Vendor Field Mapping Profile v1，用于把厂商或中文表头 CSV Evidence 映射为 NAT Trace 可消费的 canonical normalized CSV derived artifact。

该能力不覆盖原始 Evidence，不创建新的 EvidenceRecord，不写 Graph / Task / Command，也不生成 confirmed fact。它只执行 deterministic import preparation。

支持目标 source_type：

* `firewall_log`
* `router_nat`
* `dhcp_inventory`

mapping profile 区分：

* `required_for_import`：固定列导入时仍需要满足的列契约。
* `consumed_by_nat_trace`：NAT Trace 实际读取的字段。
* `normalized_csv_fields`：写入 normalized CSV 的字段顺序。

artifact 路径：

* normalized CSV：`cases/<case_id>/derived/normalized/<source_evidence_id>.<target_source_type>.normalized.csv`
* mapping profile：`cases/<case_id>/config/mappings/<profile_id>.json`

时间处理：

* 若请求提供 `time_format`，`event_time` 按该格式解析。
* 若解析结果没有 timezone 且 `constants.timezone` 存在，写入带固定 offset 的 ISO 8601 时间。
* 解析失败时返回 `time_parse_warnings` 并保留原值，后续 NAT Trace 继续使用 `uncertain_time` blocker 行为。

P0 Field Mapping UI v1 位于日志导入页面，使用 `GET /api/imports/mapping/schema` 从后端读取 canonical schema，避免前后端字段契约漂移。UI 支持选择当前 Active Case 的源 Evidence、选择 Target Source Type、填写源 CSV 列名、设置 `timezone` 和可选 `time_format`、执行 Preview、再 Apply 写入 derived artifact。UI 必须标注 normalized CSV 为 Derived normalized CSV，源自原始 Evidence ID，不创建新的 EvidenceRecord。

### 4.2 P0 实现补充：Case-Local Mapping Template v1

P0 增加 case-local Mapping Template v1，用于复用操作员已经确认过的手动字段映射。

模板保存内容：

* `name`
* `target_source_type`
* `column_map`
* `constants`
* `time_format`
* `canonical_schema_version`

模板不保存：

* `source_evidence_id`
* Evidence 路径或 SHA256
* normalized CSV 路径或 SHA256
* 命令输出、密钥或 `.env` 内容

模板路径：

* `cases/<case_id>/config/mappings/templates/<template_id>.json`

模板套用语义：

* 模板是当前案件内的 case-local 复用规则，不是内置 vendor 库。
* 套用模板只预填 Field Mapping UI 表单。
* 套用模板不会自动执行 Preview，也不会自动 Apply Mapping。
* 用户仍必须查看 Preview，再显式 Apply Mapping。
* Apply Mapping 之后的 NAT Trace 证据链仍回溯到源 Evidence ID，而不是模板 ID。

### 4.3 P1 实现补充：Built-in Generic Mapping Template v1

P1 增加 Built-in Generic Mapping Template v1，用于把随包内置的 sample-backed generic CSV mapping rule 提供给 Field Mapping UI 做起步预填。

该能力与真实厂商认证模板库不同：

* 模板基于 TraceUSB synthetic samples。
* 模板统一标记 `source=builtin`、`kind=builtin_generic`、`verified_vendor=false`。
* 模板不挂真实厂商名，不声明 verified vendor support。
* 套用内置模板只预填 Field Mapping UI 表单。
* 套用内置模板不会自动执行 Preview，也不会自动 Apply Mapping。
* 用户仍必须查看 Preview，再显式 Apply Mapping。
* 模板不是 Evidence，不写入 Graph / Task / Command，也不生成 confirmed fact。
* Apply Mapping 之后的 NAT Trace 证据链仍回溯到源 Evidence ID，而不是模板 ID。

内置模板资源路径：

* `templates/mapping/builtin/<template_id>.json`

P1 v1 初始只包含 sample-backed generic 模板，覆盖 `firewall_log`、`router_nat`、`dhcp_inventory` 的少量起步形态。真实 vendor-certified template library 需要真实样本和单独验证，仍属于后续阶段。

明确延后：

* 真实 vendor-certified template library
* advanced header 自动识别
* AI column guessing
* 跨案件模板管理
* batch mapping
* true vendor-certified transform library

### 4.4 P1 实现补充：Browser File Upload Import v1

P1 增加 Browser File Upload Import v1，用于在 Log Import UI 中通过浏览器选择单个文件上传为 raw Evidence。

该能力只改变文件进入后端的方式。上传文件先流式写入 `cases/<case_id>/imports/uploads/`，随后复用现有 Evidence import pipeline，生成正常 Evidence ID、SHA256、raw preview、IOC summary、绝对路径、相对 `TRACEUSB_HOME` 路径和 audit。

上传不会自动写 Graph / Task / confirmed fact。IOC 仍是 candidate，必须由用户人工 promote 后才进入 Graph。

v1 不支持 ZIP bundle、多文件批量、拖拽上传或进度条。ZIP bundle import 保留为后续 P1 v2。

### 4.5 P1 实现补充：ZIP Bundle Import v1

P1 增加 ZIP Bundle Import v1，用于在 Log Import UI 中上传一个 ZIP 日志包，并把其中支持的普通文件逐条导入为 raw Evidence。

ZIP 包先流式保存到 `cases/<case_id>/imports/bundles/<bundle_id>/source/`，安全条目解压到 `cases/<case_id>/imports/bundles/<bundle_id>/extracted/`。每个导入条目复用现有 `import_evidence_path` 管线，生成正常 Evidence ID、SHA256、raw preview、IOC summary、绝对路径、相对 `TRACEUSB_HOME` 路径和 audit。

ZIP Bundle Manifest 保存到：

* `cases/<case_id>/imports/bundles/<bundle_id>/manifest.json`

Manifest 记录源 ZIP、imported Evidence、skipped entries、warnings、SHA256 和路径信息。Manifest 是组织 artifact，不是 Evidence、Graph、Task 或 confirmed fact。

v1 明确不支持：

* nested ZIP 递归
* per-file source_type 推断
* AI column guessing
* 自动写 Graph / Task / confirmed fact
* 多 ZIP 批量上传

Zip Slip 防护、entry count / per-entry bytes / total bytes / compression ratio bounds 属于 ZIP 文件完整性与资源保护，不改变 Initial Full-Access Prototype 的 AI Direct Command 边界。

### 4.6 P1 实现补充：Header Auto Detection / Mapping Preview Assist v1

P1 增加 Header Auto Detection / Mapping Preview Assist v1，用于在 Field Mapping UI 中对已导入 CSV Evidence 生成 deterministic mapping suggestion。

该能力读取 CSV header，基于项目内受控 alias table 和 sample-backed generic template 语义建议：

* `target_source_type`
* `column_map`
* `constants`
* `time_format`
* field-level confidence / matched_by / rationale

该能力只读，不写 case.db、不写文件、不写 audit、不创建 EvidenceRecord、不写 Graph / Task / Command / confirmed fact。Suggestion 只用于预填表单，用户仍必须显式运行 Preview，再手动 Apply Mapping。

明确边界：

* 不调用 MiniMax 或其他 LLM。
* 不做 AI column guessing。
* 不自动 Preview。
* 不自动 Apply Mapping。
* 不代表真实 vendor-certified support。
* 低置信或无法匹配时返回空 suggestion 和 warning，不强行填字段。

### 4.7 P1 实现补充：Web Log Analysis v1

P1 增加 Web Log Analysis v1，用于对当前案件中已导入的 `web_log` 和 `auth_log` Evidence 执行离线 deterministic 分析。

输入范围：

* Nginx / Apache common 或 combined access log。
* Linux `auth.log` 中标准 SSH `Failed password` / `Accepted password` 行。
* 其它格式只记录 bounded warning，不猜测、不崩溃。

输出：

* `web_events`
* `auth_events`
* `findings`
* `correlations`
* `hypotheses`
* commit 时写入 `cases/<case_id>/derived/web-log-analysis/` JSON artifact。

v1 deterministic finding 类型：

* `suspicious_uri`
* `http_error_burst`
* `auth_failure_burst`
* `web_auth_candidate_path` hypothesis

边界：

* findings / correlations 必须为 `advisory=true`、`confirmed_fact=false`。
* `commit=false` 不写文件、不写 audit、不写 Graph / Task / Command / EvidenceRecord。
* `commit=true` 只写 derived artifact 和 `web_log_analysis.committed` audit。
* 不调用 MiniMax / LLM。
* 不执行 Linux 或 Windows 命令。
* 不生成 confirmed compromise。
* 不新增默认脱敏、审批 gate、命令白名单或危险操作阻断。

Timeline：

* committed Web Log Analysis artifact 通过 `GET /api/cases/{case_id}/timeline?source_types=web_event` 展示为 event-level observation。
* 每条 Timeline observation 必须保留来源 Evidence ID。
* Timeline read 不重新解析 raw Evidence，只读取已提交 artifact。

### 4.8 P1 实现补充：Linux Quick Triage Analysis v1

P1 增加 Linux Quick Triage Analysis v1，用于对当前案件中已导入的 Linux triage output Evidence 执行离线 deterministic 分析。

输入 source_type：

* `linux_processes`
* `linux_network`
* `linux_cron`
* `linux_systemd`
* `auth_log`

支持格式：

* `ps aux`
* `ss -tulpen` / `ss -tunap`
* `netstat -tunap`
* `crontab -l` 和 `/etc/cron*` 风格行
* `systemctl list-unit-files` / service unit snippets
* 标准 Linux `auth.log` SSH Failed / Accepted password 行

输出：

* `processes`
* `network_connections`
* `cron_entries`
* `systemd_units`
* `auth_events`
* `findings`
* `hypotheses`
* commit 时写入 `cases/<case_id>/derived/linux-triage/` JSON artifact。

v1 deterministic finding 类型：

* `linux_suspicious_process_path`
* `linux_suspicious_outbound_connection`
* `linux_suspicious_listener`
* `linux_cron_persistence`
* `linux_systemd_persistence`
* `linux_auth_failure_burst`

边界：

* findings / hypotheses 必须为 `advisory=true`、`confirmed_fact=false`。
* `commit=false` 不写 case.db、不写文件、不写 audit、不写 Graph / Task / Command / EvidenceRecord。
* `commit=true` 只写 derived artifact 和 `linux_triage_analysis.committed` audit。
* 不调用 MiniMax / LLM。
* 不执行 Linux 或 Windows 命令。
* 不实现 SSH、remote agent 或 Linux live collector。
* 不生成 confirmed compromise。
* 不新增默认脱敏、审批 gate、命令白名单或危险操作阻断。

Timeline：

* committed Linux Quick Triage artifact 通过 `GET /api/cases/{case_id}/timeline?source_types=linux_event` 展示为 event-level / artifact-level observation。
* 每条 Timeline observation 必须保留来源 Evidence ID。
* Timeline read 不重新解析 raw Evidence，只读取已提交 artifact。

Runtime exposure：

* `linux_triage_analyze` 只消费 1–8 个显式 current-Case
  `linux_processes|linux_network|linux_cron|linux_systemd|auth_log` Evidence；
  scope 包含 `auth_log` 时必须显式提供 1970–2100 范围的 `assume_year`。
* Runtime scoped path 与 Web scoped analyzer 共享 strict UTF-8-SIG、
  2 MiB/5000-line bounded reader，并返回 per-Evidence Coverage。
* Model-visible projection 只包含 bounded finding/hypothesis 和 Evidence line
  anchors；不返回 raw observation、完整 process/cron/systemd command、
  `ExecStart`、username 或 Evidence filesystem path。
* Runtime Tool 不调用 HTTP Commit 路径，不写 derived artifact、Audit、Graph、
  Task、Command、Claim 或 Evidence；SideEffects 全 false。
* 该 Tool 使当前 Runtime domain-tool boundary 增至 exact 23 tools，单 Run
  durable step budget 仍为 10。完整契约见
  `36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md`。

### 4.8a P1 实现补充：Runtime Persistence Analyze Tool v1

`persistence_analyze`把既有Windows Persistence deterministic analysis的
Evidence-scoped read-only路径暴露给Codex-derived Runtime：

* 只消费1–8个显式current-Case
  `windows_services|windows_startup_commands|windows_run_keys|windows_scheduled_tasks`
  canonical Evidence；
* 可选0–16个canonical IPv4/domain/process name/SHA256 query hints；hint只用于
  exact observation，不证明恶意性；
* shared strict UTF-8-SIG reader对每Evidence限制2 MiB、5000 lines和5000
  records；Coverage揭示byte/line/record truncation与parser blocker；
* 不扫描全Case、不读取Graph或Quick Triage Command output、不调用HTTP commit；
* projection只返回bounded matches/hypotheses/blockers与Evidence record anchors，
  不返回raw record、完整command、user、完整path/location或filesystem path；
* SideEffects全false，observation/hypothesis均为advisory/not-confirmed。

该Tool使当前Runtime domain-tool boundary增至exact 24 tools，单Run durable
step budget仍为10。完整契约见
`37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md`。

### 4.8b P1 实现补充：Runtime Windows Event Analyze Tool v1

`windows_event_analyze`把已导入Windows Event JSON/CSV Evidence的strict scoped
read-only分析路径暴露给Codex-derived Runtime：

* 只消费1–8个显式current-Case `windows_event_log` Evidence，不扫描全Case；
* 可选0–32个0–65535范围的strict integer Event ID hints；exact match只是query
  observation，不证明恶意性、主机失陷或incident attribution；
* shared strict UTF-8-SIG reader对每Evidence限制2 MiB、5000 lines和5000
  records；Coverage揭示byte/line/record truncation与parser blocker；
* candidate category必须同时匹配Event ID与provider/channel context；
* projection只返回bounded query observations、candidate categories、blockers与
  Evidence record anchors，不返回Message/XML、RecordId、identity、IP、path或
  command；
* 不读取derived Timeline artifact，不转换native `.evtx`，不调用PowerShell、
  `Get-WinEvent`、Command runner或HTTP commit；SideEffects全false。

该Tool在其切片中使Runtime domain-tool boundary增至exact 25 tools；后续
`evidence_excerpt_share`使边界达到exact 26，后续`final_report_export`使当前正式
边界达到exact 27，`timeline_read`使边界达到exact 28，`traceability_read`使边界
达到exact 29；下一小节的`windows_evtx_parse`再形成当前exact 30。单Run durable
step budget仍为10。Timeline Tool只消费already imported current-Case Evidence
refs和existing derived analysis projection，不承担新导入或native parser职责。完整契约见
`38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md`。

### 4.8c P1 实现补充：Runtime Native EVTX Parse Tool v2

`windows_evtx_parse`把existing native `.evtx` conversion/parse链暴露给
Codex-derived Runtime：

* 只接受一个显式current-Case `windows_event_log` `.evtx` Evidence ID与
  `1..5000 max_events`；
* 模型不能提交Case、path、PowerShell、converter script、output path或任意
  Command text；
* fixed converter启动前复核Evidence membership、canonical portable path、
  SHA256、tamper/reparse integrity与source type；
* 复用vetted `windows_evtx_get_winevent_v2`和existing event normalizer，成功生成
  `*.evtx.converted.json`与`*.events.json`两个derived artifacts及existing Audits；
* fixed converter只对正确Security context的4624/4625调用EventRecord `ToXml()`，用
  `XmlResolver = $null`读取exact closed EventData names；XML、异常和未允许字段不输出；
* ToolOutcome只返回source Evidence ref、两个portable ArtifactRefs、两个Audit refs、bounded
  counts与server-revalidated structured authentication observations，不返回raw Message/XML、
  stdout/stderr、absolute path、SID或authentication material；
* completed durable replay不重新启动converter或追加Audit；post-side-effect
  uncertainty为`outcome_unknown`且不自动重试；
* 不创建Evidence、Claim、Graph、Task、Command或confirmed fact。

该Tool把当前Runtime domain-tool boundary从exact 29提升为exact 30，单Run
durable step budget仍为10。完整契约见
`44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md`与
`112_NATIVE_EVTX_STRUCTURED_AUTHENTICATION_V2.md`。

### 4.8d P1 实现补充：Windows Authentication Status Semantics v3

第25个`windows_event_analyze`与第30个`windows_evtx_parse`保持Tool version、strict input、Evidence scope、
SideEffects与replay不变；output分别升级为`traceusb.windows_event_analysis.v3`和
`traceusb.windows_evtx_parse.v3`，native nested authentication projection升级为v2。

只对正确Security context的4625观察，service与Runtime根据validated canonical `status/sub_status`独立映射少量
closed semantic enum。derived `status_semantic/sub_status_semantic`不进入`present_fields[]`；unknown code保持
`unknown`，仅`sub_status=0x00000000`解释为`no_additional_status`。不解析Message、FailureReason、XML或localized
text，不做session/burst/success-after-failure、多日志关联或credential verdict。native fixed
`windows_evtx_get_winevent_v2` script/digest不变，Registry保持exact 42。完整契约见
`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`。

### 4.8e P1 实现补充：Windows Authentication Failure Burst Candidates v4

两个既有Tool保持strict input、Evidence scope、SideEffects、replay与fixed converter不变；output升级为
`traceusb.windows_event_analysis.v4`和`traceusb.windows_evtx_parse.v4`，native nested authentication
projection升级为v3。只消费通过Runtime Evidence/context/anchor/closed-field复核的4625 failure observation，且
`event_time`必须timezone-aware、`time_uncertain=false`。按`source_ip`、`target_user`和二者组合分别执行fixed
300秒window、minimum 3的deterministic aggregation，最多返回32个candidate，每项最多16个supporting IDs。

Runtime不信任service提供的candidate、ID、count、group、time、Evidence或verdict，而是根据最多64个返回前再次
验证的observation独立重算。相同observation ID去重；不同Evidence中的duplicate export不做跨文件identity解析。
三个dimension允许重叠，candidate始终advisory/not confirmed，不构成password spray、brute force、credential
compromise、恶意性、source-host或incident attribution结论。完整契约见
`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。

### 4.8f P1 实现补充：Windows Authentication Failure-Then-Success Candidates v5

两个既有Tool继续保持strict input、Evidence scope、SideEffects、replay与fixed converter不变；output升级为
`traceusb.windows_event_analysis.v5`和`traceusb.windows_evtx_parse.v5`，native nested authentication projection
升级为v4。在Runtime-revalidated Security 4625 failure与4624 success中，只按exact target computer/source IP/target
user context关联严格早于success且300秒内的至少3条failure。same timestamp与301秒前failure排除；最多32 candidates，
每项最多16个supporting IDs并始终保留success ID。

Runtime不信任service transition candidate、ID、count、context、time、Evidence或verdict，必须从最多64个validated
observations独立重算。candidate只描述bounded Evidence observation sequence，不构成session、password guessing success、
credential compromise、account takeover、恶意性或归因结论。完整契约见
`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。

### 4.9 P1 实现补充：Complex Synthetic Lab Pack v1

P1 增加 `samples/scenarios/multi-hop-trace-003/`，用于在单机开发与便携 smoke 中模拟更复杂的 multi-subnet emergency tracing 场景。

该 synthetic lab 包含：

* `firewall_log` / `router_nat` / `dhcp_inventory` 的 NAT ambiguity；
* `web_log` / `auth_log` 的 Web/Auth suspicious correlation；
* `linux_processes` / `linux_network` / `linux_cron` / `linux_systemd` 的 Linux triage hints；
* benign noise、缺失 DHCP、跨子网候选和 negative golden assertions。

验收语义：

* `expected_result=complex_cross_type_blocker`。
* NAT 多候选必须形成 blocker / `waiting_customer`，不得写 confirmed downstream host edge。
* Web/Auth correlation 必须保持 `web_auth_candidate_path` hypothesis，`advisory=true`、`confirmed_fact=false`。
* Linux triage findings / hypotheses 必须保持 `advisory=true`、`confirmed_fact=false`。
* 验证流程不调用 MiniMax、不执行主机命令、不做 SSH / remote collection、不写当前 Active Case、不生成 confirmed compromise。

### 4.10 P1 实现补充：Rich Field Mapping Wizard v1

P1 增加 Rich Field Mapping Wizard v1，用于在现有 Field Mapping workflow 中处理更贴近现场客户 CSV 的字段清洗需求。该能力只提供 deterministic generic transforms，不声明真实 vendor-certified support，不调用 MiniMax / LLM，也不把 transform output 写成 confirmed fact。

支持的 transform 类型：

* `regex_extract`：从单个源列按正则提取 capture group。
* `split_part`：按 separator 拆分单个源列并取 zero-based index。
* `merge`：按声明顺序合并多个源列。
* `value_map`：把源列值映射为 canonical value，可配置 default。

字段取值优先级：

1. `constants`
2. `transforms`
3. `column_map`
4. empty string

Preview / Apply response 增加：

* `transforms`
* `transform_preview`
* `transform_warnings`

`transform_preview` 是 bounded operator review surface，用于展示 line number、canonical field、transform type、输入源列和输出值。`transform_warnings` 用于记录 regex no-match、split out-of-range 等非阻断解析警告。缺少 transform source column 属于 blocking validation，Apply 必须拒绝并且不写 derived artifact、mapping profile 或 audit。

Apply 后持久化：

* normalized CSV 仍保存到 `cases/<case_id>/derived/normalized/`。
* normalized CSV 文件名包含 `profile_id`，避免同一 Evidence 多次 mapping 互相覆盖。
* mapping profile JSON 保存 `transforms` 与 `transform_warnings`。
* `import.mapping.applied` audit details 保存 `transforms`。
* case-local Mapping Template save/list/get 保存 `transforms`，但仍不保存 `source_evidence_id`、Evidence 路径、normalized artifact 路径、命令输出、密钥或 `.env` 内容。

边界：

* 不新增自动 Preview / Apply；用户仍必须先 Preview，再显式 Apply Mapping。
* 不创建 EvidenceRecord、Graph、Task、Command 或 confirmed fact。
* 不调用 MiniMax / LLM，不做 AI column guessing。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 真实 vendor-certified template library、batch mapping、跨案件模板管理和 AI guessing 仍属于后续阶段。

### 4.11 P1 实现补充：Runtime staged attachment batch Import v1

正式 Codex-derived Runtime 增加 `evidence_import_staged_batch`。该 Tool 一次只接受 1–8 个唯一 `{attachment_id, source_type}`，复用 Case-bound opaque handle 与 closed `ALLOWED_SOURCE_TYPES`；Case、Run、ToolCall、host path、URL、Evidence/Audit identity 和存储路径仍由服务端绑定。需要实际处理的 staged bytes 总和最多 256 MiB，单 Turn 领域 step budget 仍为 10。

执行采用“全批 preflight + bounded sequential execution”，不伪装成跨 filesystem/SQLite 的强原子事务：

1. preflight 先验证完整 input、current Case membership、状态、source type、staged path、size、SHA256、已 imported linkage、同 ToolCall importing recovery 和总字节上限。
2. 可预见的 preflight failure 在创建其它新 Evidence 前返回 `failed`；integrity tamper 可单独把被篡改 attachment 标为 `invalid` 并写 Audit。
3. 执行期确定性 item rejection 返回 outer `completed` + `batch_status=partial_failure`，后续独立 item 可以继续。
4. 任一不确定 side-effect boundary 立即返回 `outcome_unknown`、revoke session，并把后续 item 标为 `not_started`；exact replay 返回同一 durable outcome，不自动重试。

Top-level Evidence/Audit refs 只聚合完整 `imported|reused` authority。unknown item 的可能 Evidence/Audit identity 只放在 per-item `possible_*`；deterministic rejected item 的 invalidation Audit 只放在该 item，不伪装成成功 authority。每个成功 batch item 继续写 `agent.evidence.imported_staged`，Audit identity 额外绑定 attachment ID 与 `batch_index`；原 `evidence_import_staged` 的 Audit ID/details 保持兼容。

该切片不做跨文件 rollback、source-type inference、UI multi-file picker、ZIP 展开，也不自动写 Graph、Task 或 confirmed Claim。

#### 4.11.1 Conversation Attachment Intake UX v1（2026-08-23）

后续 AI Investigation Console 已补齐对话内的 `paste / drag-and-drop / multiple picker`，但没有改变上方
Runtime batch import 的服务端权威：单次前端 intake 最多 8 个文件、单文件最多 100 MiB、合计最多
256 MiB，上传 worker 并发上限为 2；Turn 在队列或 ZIP 用途选择完成前不能发送。普通文件继续逐个调用
`POST /api/agent/attachments`，服务端先完成 current-Case 落盘、SHA256 与 Audit，再由既有
`staged_attachment_list`、`evidence_import_staged[_batch]` 转为 Evidence。截图只成为 `image_file`
候选材料，后续仍由 Windows Media OCR Tool 消费，不把原图直接上传给 MiniMax。

`.zip` 不能只凭后缀推断语义。Composer 必须先让用户明确选择：

* `archive_file`：保留为单一 ZIP，后续执行 bounded safe inventory，不展开 payload；
* Evidence Bundle：复用既有 `/api/imports/upload-bundle`，安全解压支持成员并逐条创建 Evidence/Audit；
* `yara_ruleset`：继续走 staged attachment，并由 Runtime 按 strict Ruleset Pack contract 导入。

因此本节 4.11 中“UI multi-file picker、ZIP 展开不做”只描述 batch Runtime v1 当时的实现边界；
Conversation UX follow-up 已补齐入口，未新增 Runtime Tool、DB schema、第二套 upload authority、自动
provider file upload、Graph/Task/Claim 写入或跨文件 rollback。

#### 4.11.2 Current-Turn Material Refs v1（2026-08-23）

后续UX修复不再把`GET /api/agent/attachments`返回的current Case完整历史列表常驻Composer。新上传普通
附件、clipboard截图与Evidence Bundle导入结果先保留原Case-bound authority，再以最多8个有序唯一
`{kind: attachment|evidence, id}`作为本次消息焦点。解除关联只修改未发送的前端selection，不删除staged
文件、Evidence、SHA256或Audit。

Chat/Run API通过additive `material_refs`接收选择；服务端在provider preflight/Run reservation前验证
current-Case membership与attachment可用状态，并把schema/count/ordered refs/canonical SHA256写入既有
`InvestigationRun.bootstrap_refs`。Runtime只看到ID/kind与固定advisory boundary，不看到host path或raw bytes；
Tool与Evidence Gate仍是后续解析/事实判断authority。terminal Turn把同一durable receipt投影回UI。未新增
Runtime Tool、DB schema、upload endpoint或provider file upload；详细契约见
`117_CURRENT_TURN_MATERIAL_TRAY_V1.md`。

后续 Runtime conversational confirmation v1 只在同一closed manifest中新增`confirmation_request`与`confirmation_status_read`，使当前domain-tool总数从15增至17；本节batch Import的1–8项、256 MiB、preflight/partial/unknown、per-item Audit、exact replay和10-step Turn budget语义均不改变。Confirmation decision也不会自动触发或重放batch Import。

再后续 Runtime Case Evidence Bundle Export v1 新增`case_evidence_bundle_generate`，使最新domain-tool总数从17增至18；它不改变batch Import、Confirmation或10-step budget，也不把已导入Raw Evidence bytes复制进bundle ZIP。

### 4.12 P1 Deterministic PCAP Analysis v1

raw source type：

```text
packet_capture
```

Import支持本机path、browser upload与Runtime staged single/batch复用现有
Evidence pipeline。Import不完整解析capture，只读取bounded magic生成
`pcap | pcapng | unknown_binary` preview，`ioc_summary`保持空集合。

正式Runtime追加read-only：

```text
pcap_analyze
```

Tool只消费1–4个显式current Case `packet_capture` Evidence和1–16个bounded
IP/CIDR/port/protocol filters。classic PCAP与PCAPNG header parser为Python
stdlib-only，不依赖tshark/Scapy/dpkt；不读取或返回payload，不重组stream，不写
Graph/Task/Audit/Claim/derived artifact。

输出必须保留：

* per-Evidence capture start/end与scan complete/truncated；
* container/link/interface/packet/block counters；
* unsupported/malformed/fragment/timestamp limitations；
* per-filter match count与bounded observations；
* `no_match_is_not_historical_absence=true`。

完整契约见
[34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md](34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md)。

### 4.13 P1 Runtime Static File Sample Analyze Tool v1

raw source type：

```text
file_sample
```

Import支持本机path、browser upload与Runtime staged single/batch，并复用既有
Evidence storage、SHA256和Audit pipeline。`file_sample`必须走binary-safe import：
不经过UTF-8 text loader，不在Import阶段扫描binary IOC；preview只返回
`pe|binary`、byte size、bounded magic hex和未执行样本的边界声明。Paste text入口
不得接受`file_sample`。

正式Runtime追加第33个read-only Tool：

```text
file_sample_analyze
```

Tool只消费一个显式current Case `file_sample` Evidence。执行前复核Case
membership、canonical stored path、recorded size与SHA256；文件上限256 MiB。实现只用
Python stdlib离线读取原始字节，计算SHA256/SHA1/MD5和whole-file entropy，并在前
16 MiB范围内返回bounded PE32/PE32+ header、section、overlay、certificate-table
presence以及ASCII/UTF-16LE IPv4/domain/URL candidates。

该能力不执行或加载样本，不解压归档，不验证Authenticode有效性，不调用YARA、
杀毒引擎、VirusTotal、MiniMax或外部威胁情报，也不返回payload、完整strings或
absolute path。Entropy、RWX、overlay、certificate-table presence、malformed PE
与IOC candidate全部只是advisory observation，不得直接形成恶意性、感染或事件归因。

完整契约见
[51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md](51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md)。

## 5. IOC 提取

解析器应自动提取：

* IPv4
* IPv6
* 域名
* URL
* 文件 hash
* 邮箱
* 用户名
* 主机名
* 进程名

P0 当前实现子集：

* IPv4
* 域名
* URL
* 文件 hash：MD5 / SHA1 / SHA256
* 邮箱

P0 导入后只把 `ioc_summary` 写入 Evidence notes，并记录 `ioc.extracted` 审计事件。
IOC 默认仍是候选线索，不自动写入 Graph / Task；用户可在 UI 中人工确认后将 IOC 升级为 Graph `ClueNode`。

## 6. 时间处理

系统必须处理：

* 不同时区
* 时间格式不一致
* 缺少年份
* 中文时间格式
* Unix 时间戳
* 毫秒时间戳
* 日志时间与导入时间分离

如果时间无法确定，必须标记为 uncertain_time，不允许静默使用错误时间。

P0 Investigation Timeline 默认合并已落盘记录的系统时间戳，例如 Evidence `created_at`、Command `started_at` / `finished_at` 和 Audit `created_at`。

Event-Level Timeline Parser v1 起，P0 可以解析已导出的 Windows Event Log JSON / CSV Evidence 中的 event-level time，并将结果作为 `cases/<case_id>/derived/events/<evidence_id>.events.json` derived artifact 保存。

Native EVTX Parser v1 起，P0 可以显式解析 native `.evtx` Evidence：后端调用 Windows 自带 `Get-WinEvent -Path <evtx>`，把事件转换为 canonical JSON derived artifact `cases/<case_id>/derived/events/<evidence_id>.evtx.converted.json`，再复用同一 Windows event normalizer 生成 `cases/<case_id>/derived/events/<evidence_id>.events.json`。该能力不引入 `python-evtx` 或第三方 binary parser，不自动生成 confirmed fact、Graph edge、Task、Command 或新的 EvidenceRecord。非 Windows、损坏 `.evtx` 或 converter 失败时返回 conversion blocker，不写 parsed event artifact。

## 7. 本模块验收标准

1. 可以导入防火墙 CSV 并映射字段。
2. 可以导入 Web 访问日志并提取 URL、源 IP、时间。
3. 可以导入 EVTX 并生成时间线事件。
4. 可以从日志中命中通报 IOC。
5. 可以将多个日志源中的同一 IP 合并为同一线索节点。
6. 时间解析失败时必须提示用户修正。
7. 原始日志必须保留，解析结果不能覆盖原始证据。

P0 当前验收口径：

1. 可以通过本机路径导入 CSV / JSON / TXT Evidence。
2. 可以通过手工粘贴文本生成 Evidence。
3. 可以保留原始证据、生成 evidence_id、SHA256、绝对路径和相对 `TRACEUSB_HOME` 路径。
4. 可以抽取 P0 IOC summary 并写入审计。
5. `firewall_log`、`router_nat`、`dhcp_inventory` 使用受控 source_type 和列契约，避免污染 NAT Trace。
6. 不把未确认 IOC 自动写成 Graph confirmed fact。
7. `windows_event_log` Evidence 可通过显式 parser 生成 `windows_event` Timeline observation，且每条 observation 保留来源 Evidence ID。
8. Native `.evtx` Evidence 可通过显式 `parse-evtx` 链路生成 `windows_event` Timeline observation，转换和解析 artifact 均保留路径、SHA256 与审计记录。

---
