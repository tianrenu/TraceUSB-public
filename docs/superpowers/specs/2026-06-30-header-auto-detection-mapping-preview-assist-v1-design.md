# Header Auto Detection / Mapping Preview Assist v1 Design

## 1. 背景

TraceUSB P0 已完成 release-candidate。P1 已完成 Built-in Generic Mapping Templates v1、Browser File Upload Import v1 和 ZIP Bundle Import v1。

当前日志进入系统的路径已经更完整，但操作员在 Field Mapping 阶段仍需要从零选择 `Target Source Type` 并手工填写 `column_map`。这会拖慢现场导入后的第一轮 NAT Trace 准备。

本切片增加一个 deterministic、只读的 Header Auto Detection / Mapping Preview Assist v1。它读取已导入 CSV Evidence 的 header，基于受控 alias table 和 sample-backed built-in generic templates 给出 mapping 草稿建议，用于预填 Field Mapping 表单。

该能力是 assist，不是自动映射、不是真实 vendor-certified template library，也不是 AI column guessing。

## 2. 目标

1. 对当前案件内一个已导入 CSV Evidence 生成 mapping suggestion。
2. 建议 `target_source_type`、`column_map`、`constants`、`time_format`，并返回每个字段的匹配依据与 confidence。
3. 在 Field Mapping UI 中提供“Header Assist”动作，把建议预填到表单。
4. 保留现有 Preview -> Apply 人工门；assist 不自动调用 Preview，也不自动 Apply Mapping。
5. 不写 Evidence、Graph、Task、Command、confirmed fact、derived artifact 或 audit。
6. 不调用 MiniMax，不使用 LLM 猜字段，不声明真实 vendor support。

## 3. 非目标

本切片不做：

* AI / LLM column guessing。
* 真实 vendor-certified template library。
* per-file source_type inference for ZIP bundle。
* 自动 Preview。
* 自动 Apply Mapping。
* batch mapping。
* regex / split / merge / value transform。
* Graph / Task / Command / confirmed fact 写入。
* Audit 写入。该 endpoint 是只读建议，不是证据变更动作。

## 4. 产品边界

Header Assist 是“有依据的草稿建议”，不是“替人确认事实”。

允许：

* 读取已导入 CSV Evidence 的 header。
* 对 header 做 deterministic normalization：trim、lowercase、去空白/下划线/连字符/常见标点、BOM 兼容。
* 使用项目内受控 alias table 做 exact normalized match。
* 使用 built-in generic template 的 `column_map` 作为 sample-backed 匹配依据。
* 返回可见 confidence、matched_by 和 rationale。
* 预填 Field Mapping 表单。

禁止：

* 调用 MiniMax 或其他 LLM 猜列。
* 自动 Preview 或 Apply Mapping。
* 把低置信建议伪装成高置信。
* 将 suggestion 写入 case.db、derived artifact、EvidenceRecord、Graph、Task、Command、confirmed fact 或 audit。
* 在 UI 或 API 文案中声明真实厂商支持。

## 5. 后端设计

### 5.1 Endpoint

新增：

`POST /api/cases/{case_id}/imports/mapping/suggest`

请求：

```json
{
  "evidence_id": "EV-...",
  "preview_limit": 20
}
```

`preview_limit` 仅用于读取 bounded header / sample context 的预留字段。v1 只需要 header，可接受但不依赖 row content。

返回：

```json
{
  "case_id": "CASE-...",
  "source_evidence_id": "EV-...",
  "source_sha256": "64 hex",
  "detected_format": "csv",
  "canonical_schema_version": "v1",
  "suggested_target_source_type": "firewall_log",
  "suggested_confidence": "high",
  "source_headers": ["事件时间", "源地址", "源端口"],
  "column_map": {
    "event_time": "事件时间",
    "src_ip": "源地址"
  },
  "constants": {
    "timezone": "+08:00"
  },
  "time_format": null,
  "field_suggestions": [
    {
      "canonical_field": "event_time",
      "source_column": "事件时间",
      "confidence": "high",
      "matched_by": "alias_exact",
      "rationale": "header normalized match"
    }
  ],
  "candidate_source_types": [
    {
      "target_source_type": "firewall_log",
      "confidence": "high",
      "matched_required_count": 6,
      "required_count": 6,
      "matched_optional_count": 1,
      "score": 6.5,
      "missing_required_fields": []
    }
  ],
  "unmatched_source_columns": ["原始消息"],
  "warnings": [
    "Generic sample-backed suggestion only; not verified vendor support.",
    "Review Preview before Apply Mapping."
  ],
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false
  }
}
```

错误：

* case 不存在：404。
* Evidence 不存在：404。
* Evidence 文件不存在：404。
* 非 CSV Evidence：400，message 为 `source Evidence must be CSV for mapping suggestion.`
* 空 header：400，message 为 `CSV header is empty.`

### 5.2 Service

新增 focused service：

`backend/app/services/mapping_suggest.py`

职责：

* 只读加载 EvidenceRecord。
* 使用 rel path 优先恢复当前 `TRACEUSB_HOME` 下的 Evidence path。
* 校验 Evidence 为 CSV。
* 使用 `csv.DictReader` 读取 header。
* 归一化 header。
* 基于 alias table 和 built-in template header 生成 field suggestions。
* 根据 matched required fields 对 `firewall_log`、`router_nat`、`dhcp_inventory` 排名。
* 返回 suggestion response dict。

不把该逻辑塞进 `field_mapping.py`，避免进一步扩大现有文件职责。`field_mapping.py` 继续负责 Preview / Apply / Template。

### 5.3 Alias Table

新增：

`backend/app/services/mapping_header_aliases.py`

职责：

* 持有 sample-backed deterministic aliases。
* 所有 alias 只绑定 canonical fields，不绑定真实 vendor。
* 提供 `normalize_header(value: str) -> str`。
* 提供 `aliases_for_source_type(source_type: str) -> dict[str, tuple[str, ...]]`。

初始 alias 来源：

* 现有 built-in generic templates 中的 header 形态。
* TraceUSB synthetic samples 中的常用中英文列名。

v1 覆盖最小但实用的字段：

`firewall_log`：

* `event_time`: `event_time`, `time`, `timestamp`, `date_time`, `访问时间`, `事件时间`, `时间`
* `src_ip`: `src_ip`, `source_ip`, `source address`, `src`, `源地址`, `源IP`
* `src_port`: `src_port`, `source_port`, `源端口`
* `dst_ip`: `dst_ip`, `destination_ip`, `destination address`, `dst`, `目的地址`, `目的IP`
* `dst_port`: `dst_port`, `destination_port`, `目的端口`
* `protocol`: `protocol`, `proto`, `协议`
* `nat_src_ip`: `nat_src_ip`, `translated_src_ip`, `nat源地址`, `转换后源地址`

`router_nat`：

* `event_time`: `event_time`, `time`, `timestamp`, `事件时间`, `时间`
* `inside_local_ip`: `inside_local_ip`, `local_ip`, `inside local`, `内网IP`, `内部本地地址`
* `inside_local_port`: `inside_local_port`, `local_port`, `内网端口`, `内部本地端口`
* `inside_global_ip`: `inside_global_ip`, `global_ip`, `inside global`, `公网IP`, `转换后地址`
* `inside_global_port`: `inside_global_port`, `global_port`, `公网端口`, `转换后端口`
* `outside_global_ip`: `outside_global_ip`, `remote_ip`, `外部地址`, `对端地址`
* `outside_global_port`: `outside_global_port`, `remote_port`, `外部端口`, `对端端口`
* `protocol`: `protocol`, `proto`, `协议`

`dhcp_inventory`：

* `ip`: `ip`, `ip_address`, `host_ip`, `地址`, `主机IP`
* `hostname`: `hostname`, `host`, `computer_name`, `主机名`, `资产名称`
* `mac`: `mac`, `mac_address`, `物理地址`, `MAC地址`
* `user`: `user`, `username`, `owner_user`, `用户`, `使用人`
* `department`: `department`, `dept`, `部门`
* `asset_owner`: `asset_owner`, `owner`, `负责人`, `资产负责人`

### 5.4 Ranking and Confidence

Per-field confidence:

* `high`: normalized header exactly matches an alias for that canonical field.
* `medium`: normalized header matches a built-in template source column for that field.
* `low`: reserved for deterministic partial normalized match; v1 should avoid low suggestions unless the match is unambiguous and exact after separator stripping.

Source type confidence:

* `high`: all required fields matched.
* `medium`: at least half of required fields matched and no conflicting better candidate exists.
* `low`: at least one required field matched but below medium threshold.
* `none`: no required field matched.

Tie-break:

1. Higher matched required count.
2. Higher total score.
3. Existing deterministic source type order: `firewall_log`, `router_nat`, `dhcp_inventory`.

If top candidate is `none`, `suggested_target_source_type` is `null` and `column_map` is empty.

### 5.5 Side Effects

The suggest service must not:

* open a DB session for write;
* append audit;
* write files;
* call Preview / Apply;
* call MiniMax;
* execute commands.

Tests must assert no new audit event, no derived normalized file, and no mapping profile is created by suggestion.

## 6. 前端设计

Modify `frontend/src/components/FieldMappingPanel.tsx`.

UI additions:

* Add a `Header Assist` button near `源 Evidence`.
* Button enabled when `evidence_id` is selected.
* On click, call `suggestFieldMapping(caseId, { evidence_id })`.
* Prefill:
  * `target_source_type`
  * `timezone`
  * `time_format`
  * `column_map`
* Clear previous Preview / Apply result after applying suggestion.
* Show a compact `Header Assist Result` panel:
  * Suggested Target Source Type
  * Suggested Confidence
  * Matched required count / required count
  * Field-level suggestions with confidence tags
  * Unmatched source columns
  * Warnings

UI copy:

* `Header Assist`
* `确定性 Header 建议 / deterministic header suggestion`
* `仅预填表单，仍需 Preview 后手动 Apply Mapping`
* `Generic sample-backed; verified_vendor=false; not vendor-certified`

The UI must not call `previewFieldMapping` or `applyFieldMapping` inside the assist handler.

## 7. API Client

Modify `frontend/src/api/client.ts`.

Add:

* `MappingSuggestRequest`
* `MappingFieldSuggestion`
* `MappingSourceTypeCandidate`
* `MappingSuggestResponse`
* `suggestFieldMapping(caseId, request)`

Endpoint:

`POST /api/cases/${caseId}/imports/mapping/suggest`

## 8. Tests

### 8.1 Backend

Add tests to `backend/tests/test_field_mapping.py` or a new focused `backend/tests/test_mapping_suggest.py`.

Coverage:

1. Exact English / Chinese headers produce high-confidence suggestion for `firewall_log`.
2. Router NAT headers produce `router_nat`.
3. DHCP inventory headers produce `dhcp_inventory`.
4. Partial headers return lower confidence and list missing required fields.
5. Unknown headers return `suggested_target_source_type = None`, empty `column_map`, warnings, and no crash.
6. Non-CSV Evidence returns 400 through API and raises ValueError at service level.
7. Suggest does not write audit, normalized CSV, mapping profile, Graph, Task, Command, or EvidenceRecord.
8. Response warnings include non-vendor-certified / review-before-apply semantics.

### 8.2 Frontend

Extend `frontend/src/pages/__tests__/ui-state.test.mjs`.

Coverage:

1. `client.ts` exports `suggestFieldMapping` and hits `/imports/mapping/suggest`.
2. `FieldMappingPanel` renders `Header Assist`.
3. Assist handler uses `suggestFieldMapping`.
4. Assist handler calls `form.setFieldsValue`.
5. Assist handler does not call `previewFieldMapping` or `applyFieldMapping`.
6. UI text includes deterministic / not vendor-certified / Preview before Apply semantics.

### 8.3 Portable Smoke

Extend `scripts/smoke_portable.py`.

Add a small CSV Evidence suitable for header suggest, then call:

`POST /api/cases/{case_id}/imports/mapping/suggest`

Expected smoke keys:

```text
mapping_suggest_status=200
mapping_suggest_has_source_type=True
mapping_suggest_confidence_present=True
mapping_suggest_column_map_present=True
mapping_suggest_no_side_effect=True
mapping_suggest_non_vendor_warning=True
mapping_suggest_preview_apply_gate=True
```

## 9. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Documentation must state:

* Header Assist is P1 deterministic assist.
* It is read-only.
* It only prefills Field Mapping.
* It does not call LLM.
* It does not auto Preview / Apply.
* It does not represent verified vendor support.
* It does not create Evidence / Graph / Task / Command / confirmed fact.

## 10. Acceptance Criteria

The slice is complete when:

1. Backend suggest service and API return deterministic mapping suggestions for CSV Evidence.
2. Suggestion response includes target source candidate, field suggestions, confidence, rationale, warnings, and side-effect flags.
3. Non-CSV Evidence is rejected clearly.
4. Suggestion creates no audit, no derived artifact, no mapping profile, no Graph, no Task, no Command, and no EvidenceRecord.
5. Field Mapping UI can apply Header Assist result to form values.
6. UI still requires explicit Preview and Apply Mapping.
7. Backend focused tests pass.
8. Frontend UI-state tests pass.
9. Frontend build passes.
10. Embedded portable build and smoke include mapping suggest keys.
11. Design docs and P1 status matrix are updated with validation evidence.

## 11. Fallback Plan

If implementation approaches the 04:00 stop time and UI work cannot be finished cleanly:

1. Finish backend service/API/tests.
2. Add smoke coverage for backend endpoint.
3. Document UI as pending within this spec and status matrix.
4. If even backend cannot finish cleanly, stop and generate a P1 Delta Release Checkpoint for completed P1 slices instead.

The preferred goal remains full v1 including UI prefill and portable smoke evidence.

## 12. Strategic Review Summary

Claude external review recommended Header Auto Detection / Mapping Preview Assist v1 as the next P1 slice, with P1 Delta Release Checkpoint as fallback. Codex agrees because it directly extends the import/mapping workflow, has clear deterministic boundaries, and can be verified without introducing new security restrictions, LLM dependencies, or evidence-chain side effects.
