# Native EVTX Parser v1 Design

## A. 问题澄清

TraceUSB 当前 Event-Level Timeline Parser v1 只能解析已经导出的 Windows Event Log JSON / CSV Evidence。真实应急与活体取证场景中，工程师更常拿到的是 native `.evtx` 二进制日志文件。下一个切片需要补上 `.evtx` Evidence 到 Timeline observation 的链路，同时保持 P0 的 Evidence ID、审计、便携路径和 deterministic-first 约束。

本切片不把事件日志自动解释成攻击结论。`.evtx` 解析出的每条事件仍然只是 `windows_event` observation，进入 Timeline 后必须继续携带来源 Evidence ID。

## B. Claude 外部审查摘要

Claude 建议优先做 Native `.evtx` parser，排序为：

1. Native `.evtx` parser
2. Rich mapping templates
3. Embedded runtime hardening
4. Report polish

关键建议是不要引入 `python-evtx` 或其他第三方 binary parser，而是利用 TraceUSB P0 运行在 Windows 10 / Windows 11 主机上的事实，使用系统自带 `Get-WinEvent` 或 `wevtutil` 把 `.evtx` 转为 JSON/XML，再复用现有 Event-Level Timeline Parser v1。这样能避免编译依赖、embedded runtime 兼容和 Python wheel 风险。

Claude 还指出最大风险是 fixture 与 CLI 输出契约：真实 `.evtx` 不适合手写合成，测试应把 converter 抽象为可注入接口，用 fake converter 做确定性单元测试；真实 Windows 转换用 gated integration / portable smoke 验证。

## C. Codex 综合判断

我同意优先做 `.evtx`，但实现边界需要比 Claude 建议更收敛：

- 不复用 AI Direct Command 的 command record 语义做内部转换，避免把内部 parser conversion 混入 AI 命令链路。
- 使用独立 `evtx_converter` service 调用 Windows PowerShell / `Get-WinEvent`，输出 derived JSON artifact，并写 `windows_events.evtx_converted` audit。
- 转换后的 JSON artifact 仍然不是新的 EvidenceRecord；原始 `.evtx` Evidence 才是 source of record。
- 解析继续复用 `windows_events.py` 的 JSON parser，避免出现两套 Windows event normalizer。
- 失败要返回结构化业务状态，不写 derived event artifact，不写 Graph / Task / Command / Evidence，不泄露密钥。

T0 probe 已在当前 Windows 环境验证：

- `Get-WinEvent` 和 `wevtutil` 均存在。
- `wevtutil epl Application <file>.evtx` 可导出 `.evtx`。
- 默认 `ConvertTo-Json` 会把 `TimeCreated` 输出成 `/Date(...)\/`，不能直接复用现有 ISO parser。
- 使用 calculated property `TimeCreated = $_.TimeCreated.ToUniversalTime().ToString("o")` 后，现有 `normalize_windows_event_rows` 可解析转换 JSON，验证结果为 `event_count=3`、`skipped_count=0`、`time_uncertain=False`、Evidence ID 保留。

## D. 推荐方案

### Scope

实现 `Native EVTX Parser v1`：

1. 已导入 `.evtx` Evidence 可以通过显式 API 触发转换与解析。
2. 转换阶段使用 Windows PowerShell `Get-WinEvent -Path <evtx> -MaxEvents <n>`。
3. PowerShell 输出字段固定为现有 parser 可识别的 JSON：
   - `TimeCreated`：UTC ISO 8601 string
   - `Id`
   - `ProviderName`
   - `LevelDisplayName`
   - `LogName`
   - `MachineName`
   - `RecordId`
   - `Message`
4. 转换 JSON 保存为 derived artifact：
   - `cases/<case_id>/derived/events/<evidence_id>.evtx.converted.json`
5. 解析结果继续保存为现有 derived event artifact：
   - `cases/<case_id>/derived/events/<evidence_id>.events.json`
6. `GET /api/cases/{case_id}/timeline` 继续只读取 parsed derived event artifact，不 lazy parse raw `.evtx`。

### API

新增 endpoint：

`POST /api/cases/{case_id}/events/parse-evtx`

请求：

```json
{
  "evidence_id": "EV-20260628-0001",
  "max_events": 500,
  "preview": false
}
```

返回成功：

```json
{
  "case_id": "CASE-...",
  "evidence_id": "EV-...",
  "status": "parsed",
  "conversion": {
    "status": "converted",
    "abs_path": "...",
    "rel_path": "cases/.../derived/events/EV-....evtx.converted.json",
    "sha256": "...",
    "event_count": 3
  },
  "parse": {
    "event_count": 3,
    "skipped_count": 0,
    "truncated": false,
    "abs_path": "...",
    "rel_path": "cases/.../derived/events/EV-....events.json",
    "sha256": "...",
    "audit": {
      "action_type": "windows_events.parsed",
      "audit_id": "..."
    }
  },
  "audit": {
    "action_type": "windows_events.evtx_converted",
    "audit_id": "..."
  }
}
```

返回失败使用 HTTP 200 + business status 或 HTTP 400/404：

- case / Evidence 不存在：404。
- Evidence 文件不是 `.evtx` 或 `source_type` 不适合：400。
- Windows converter 不可用、损坏 `.evtx`、PowerShell 非零退出：200，`status="conversion_failed"`，包含 bounded `stderr_snippet` 和 `blockers`，不写 parsed event artifact。

### Non-Goals

- 不引入 `python-evtx`、`lxml`、binary parser 或其他新 runtime dependency。
- 不做 Linux / macOS 上的 native `.evtx` parser。
- 不做实时 Windows Event subscription。
- 不做 event rule detection，不把 4625、7045、4104 等事件自动升级为 confirmed compromise。
- 不自动写 Graph、Task、Command 或 EvidenceRecord。
- 不在 Timeline 读取时自动转换 `.evtx`。
- 不内置真实敏感 `.evtx` fixture；测试用 fake converter 或程序生成的临时 fixture。

## E. 可执行任务拆解

1. Backend tests first
   - 为 converter fake path 写单元测试：fake `.evtx` conversion JSON 可以进入现有 parser。
   - 为 conversion failure 写测试：不写 parsed artifact、不写 Graph/Task/Command/Evidence。
   - 为 API contract 写测试：success、missing Evidence、non-evtx rejection、secret non-leak。
   - 为 Timeline 写测试：parse-evtx 后 Timeline 包含 `kind=windows_event`、`time_source=event_level`、Evidence ID 保留。

2. Converter service
   - 新增 `backend/app/services/evtx_converter.py`。
   - 提供 `convert_evtx_to_windows_event_json(runtime, case_id, evidence_id, max_events, preview=False, runner=None)`。
   - 默认 runner 仅在 Windows 上调用 PowerShell `Get-WinEvent`，强制输出 UTC ISO `TimeCreated`。
   - 输出 derived conversion artifact、SHA256、路径双记录和 `windows_events.evtx_converted` audit。

3. Parser composition
   - 新增 `parse_evtx_event_evidence` orchestration 函数。
   - 先转换 `.evtx`，再把转换 JSON 交给现有 `parse_windows_event_evidence` 或共享 row normalizer。
   - 避免复制 Windows event normalization 逻辑。

4. API
   - 在 `backend/app/api/events.py` 增加 `POST /api/cases/{case_id}/events/parse-evtx`。
   - 响应结构要保留 conversion 与 parse 两段状态。

5. Portable smoke
   - smoke 中生成或导入一个小型 `.evtx` fixture。
   - 调用 parse-evtx endpoint。
   - 增加 keys：
     - `evtx_parse_status`
     - `evtx_conversion_status`
     - `evtx_converted_artifact_exists`
     - `evtx_timeline_has_event_level_entry`
     - `evtx_event_has_evidence_id`
     - `evtx_failure_status`

6. Docs
   - 更新 `08_LOG_IMPORT_AND_PARSING.md`：P0 native `.evtx` 通过 OS-native conversion 支持。
   - 更新 `20_P0_FASTAPI_ENDPOINTS.md`：新增 parse-evtx endpoint。
   - 更新 `21_PORTABLE_PACKAGING.md`：portable smoke keys。
   - 更新 `22_P0_STATUS_MATRIX.md`：Native `.evtx` binary parser 从 `future` 改为 verified only after tests/smoke pass。

## F. 风险与下一步

### Risks

- `Get-WinEvent` 在非 Windows 环境不可用：必须返回 conversion blocker，不作为 500 崩溃。
- `.evtx` fixture 难以稳定合成：核心测试使用 injectable fake converter；真实转换只放入 Windows-only integration / portable smoke。
- `ConvertTo-Json` 默认时间格式不是 ISO：converter 必须显式 `ToUniversalTime().ToString("o")`。
- `.evtx` 大文件可能输出过大：`max_events` 默认 500，absolute cap 5000，与现有 parser 保持一致。
- PowerShell 输出可能包含本地系统敏感细节：这是 Initial Full-Access Prototype 允许的原始证据展示范围，但 artifact 必须留在案件目录并带 Evidence ID。

### Acceptance Criteria

- `.evtx` Evidence 可显式转换并解析为 `windows_event` Timeline observation。
- 每条 event observation 带原始 `.evtx` Evidence ID。
- conversion artifact 与 parsed event artifact 都保存在 `cases/<case_id>/derived/events/` 下，并返回 abs/rel path 与 SHA256。
- conversion 和 parse 都有 audit。
- failure path 不写 parsed artifact，不写 Graph / Task / Command / EvidenceRecord。
- Timeline 只展示 observation，不自动生成 confirmed fact。
- 不新增 runtime dependency，不引入命令白名单、审批、脱敏或 AI command restriction。

## Spec Self-Review

- Placeholder scan：无 TBD/TODO。
- Scope check：单一 backend-first slice，frontend UI 可暂缓；通过 API 和 portable smoke 验收。
- Ambiguity check：明确选择 `Get-WinEvent` + ISO JSON，不使用 `python-evtx` 或 XML parser。
- Consistency check：保持 Evidence ID gated、derived artifact、audit coverage、portable path dual-record 不变量。
