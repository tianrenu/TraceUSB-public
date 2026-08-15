# Runtime Native EVTX Parse Tool v1

> 本文保留v1 authority、side-effect与replay基线；current structured authentication增量由
> `112_NATIVE_EVTX_STRUCTURED_AUTHENTICATION_V2.md`补充并升级converter/structured output，current closed status
> semantics由`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`补充；current v4 bounded failure-burst projection由
> `114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`补充；current v5 bounded failure-then-success projection由
> `115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`补充；均未改变Tool input或Registry序号。

## 1. 目的

TraceUSB 已有 operator-facing
`POST /api/cases/{case_id}/events/parse-evtx`：它使用经过版本与SHA256复核的
Windows `Get-WinEvent` fixed collection，把current-Case native `.evtx` Evidence
转换为canonical JSON，再生成event-level derived artifact、Audit与Timeline
projection。

正式Runtime的`windows_event_analyze`刻意保持read-only，只消费raw JSON/CSV，
不转换native EVTX。因此AI Investigation Console遇到`.evtx`时仍必须让操作员切换
到其它页面或手工调用API，破坏AI主控调查闭环。

本切片新增exact第30个Runtime Tool：

```text
windows_evtx_parse
```

它只把existing deterministic native EVTX转换链暴露给AI，不引入第三方binary
parser、任意PowerShell、任意Command或新的事实权限。

## 2. Input contract

```json
{
  "evidence_id": "EV-...",
  "max_events": 500
}
```

约束：

1. `evidence_id`必须是一个current-Case existing Evidence ID；
2. Evidence `source_type`必须为`windows_event_log`；
3. canonical stored file suffix必须为`.evtx`；
4. `max_events`范围为`1..5000`，默认`500`；
5. 输入不接受Case ID、path、URL、PowerShell、converter name/script、output path、
   parser option、commit flag或任意command text；
6. input schema为strict、`additionalProperties=false`。

## 3. Authority 与执行边界

执行顺序：

1. Runtime服务端绑定Case、Run、ToolCall和Home；
2. Evidence Gate复核membership、metadata、canonical portable path、SHA256与
   tamper/reparse integrity；
3. 再次复核source type与`.evtx` suffix；
4. 调用existing `parse_evtx_event_evidence(..., preview=False)`；
5. service内部只允许
   `verify_vetted_internal_collection(EVTX_CONVERTER_NAME,
   EVTX_CONVERSION_SCRIPT)`通过的fixed `Get-WinEvent`脚本；
6. 成功后重新验证两个derived artifact位于current Case、SHA256匹配并投影为
   portable ArtifactRefs。

模型不能控制PowerShell内容、可执行文件、参数结构、输入路径或输出路径。

## 4. Tool category 与副作用

Tool category为`command`，因为handler会启动一个fixed OS-native PowerShell
collection process；但它不是`windows_command_execute`，不接受模型生成的command，
也不创建Command/Evidence chain。

成功SideEffects：

```json
{
  "writes_case_db": false,
  "writes_files": true,
  "writes_audit": true,
  "calls_llm": false,
  "executes_command": true
}
```

该fixed read collection在`commercial_5a`目标中属于普通采集，不是任意Command
approval；它只写`TRACEUSB_HOME/cases/<case>/derived/events`和既有Audit。

## 5. Output contract

成功`ToolOutcome`：

* `status=completed`；
* `evidence_refs=[source_evidence_id]`；
* exact两个ArtifactRefs：
  * `windows_evtx_converted_json`
  * `windows_event_parsed_json`
* existing conversion/parse Audit refs；
* bounded details：
  * schema/content type；
  * source Evidence ID；
  * conversion/parse status；
  * max events、event count、skipped count、truncated；
  * converter/parser identity；
  * `timeline_projection_created=true`；
  * `confirmed_fact=false`。

ToolOutcome不得包含：

* absolute path；
* raw event Message/XML；
* stdout/stderr；
* PowerShell或converter script；
* host/user/credential identity；
* MiniMax key、MCP capability或其它secret；
* derived artifact原文。

## 6. 失败与恢复

### Preflight rejection

missing/cross-Case/tampered/reparse/wrong-source/non-EVTX Evidence在process创建前失败，
SideEffects全false。

### Conversion failure

若fixed converter正常返回conversion failure且没有写artifact/Audit，Tool返回
`failed`、bounded blocker reason、`executes_command=true`，但
`writes_files=false`、`writes_audit=false`。

### Post-side-effect uncertainty

handler、artifact revalidation、Audit mirror或durable completion在不能排除副作用时，
ToolCall进入`outcome_unknown`，session revoked，不自动重试。

### Replay

同一个completed durable ToolCall只返回original ToolOutcome，不再次启动PowerShell、
覆盖artifact或追加Audit。新的ToolCall可显式重新转换，并继续使用existing
deterministic artifact path语义。

## 7. 事实与证据语义

1. source `.evtx`继续是唯一EvidenceRecord；
2. converted/parsed JSON是derived artifacts，不自动升级为新Evidence；
3. Timeline event只是Evidence-backed observation，不是incident attribution；
4. parse成功不证明事件恶意、不证明Coverage完整；
5. confirmed conclusion仍须后续`claim_propose`与Evidence Gate。

## 8. 非目标

* 不修改`windows_event_analyze`的raw JSON/CSV read-only边界；
* 不实现任意EVTX query/XPath/channel过滤；
* 不实现远程Event Log读取；
* 不引入`python-evtx`、第三方binary或云端解析；
* 不创建Graph、Task、Claim、Command、Evidence或confirmed fact；
* 不实现RBAC、code signing、tamper-resistant runtime或physical cross-host。

## 9. 验收

1. exact 30-tool Registry、MCP manifest与pinned Runtime wire namespace一致；
2. typed input拒绝unknown fields、path/command injection和越界`max_events`；
3. fake converter覆盖success、wrong source、tamper、cross-Case和conversion failure；
4. success返回两个portable ArtifactRefs、source Evidence ref、existing Audit refs与
   bounded no-raw details；
5. completed replay不重复converter/Audit；
6. post-write failure为`outcome_unknown`且session revoked；
7. portable Windows smoke使用synthetic/local exported EVTX验证Runtime Tool、
   artifacts、Timeline、secret boundary和cleanup；
8. backend focused/full、frontend UI-state/build、docs governance、clean embedded
   portable full smoke与strict manifest通过。

## 10. 声明边界

本切片最多证明local/packaged Windows synthetic native EVTX Runtime path。
它不证明真实客户EVTX、不同物理Windows主机、认证操作者、RBAC、code signing、
public binary、第三方取证工具认证或法律取证可采性。

## v4 bounded authentication failure burst projection（2026-08-15）

`windows_evtx_parse@1.0.0`保持single current-Case `.evtx` authority、fixed
`windows_evtx_get_winevent_v2`、two-artifact/two-Audit、durable replay与post-side-effect
`outcome_unknown`不变。ToolOutcome升级为`traceusb.windows_evtx_parse.v4`，nested authentication projection升级为
`traceusb.windows_evtx_authentication_projection.v3`。

Runtime先按source Evidence、Security 4625 anchor、observation ID和closed values重新验证最多64个observation，再独立
重算fixed 300秒/minimum 3、三种可重叠group、32/16上限的advisory failure-burst projection；derived artifact或service
提供的candidate、ID、count、group、time、Evidence、verdict不构成authority。candidate不是attack、credential
compromise、恶意性或归因事实；extraction/projection/Coverage不完整时fail closed为`scan_complete=false`。完整契约见
`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。

## v5 bounded authentication failure-then-success projection（2026-08-15）

`windows_evtx_parse@1.0.0`保持single current-Case `.evtx` authority、fixed converter、two-artifact/two-Audit、durable
replay与post-side-effect `outcome_unknown`不变。ToolOutcome升级为`traceusb.windows_evtx_parse.v5`，nested authentication
projection升级为`traceusb.windows_evtx_authentication_projection.v4`。

Runtime从native service projection中再次复核最多64个Security 4625/4624 observations，并只在exact target computer/
source IP/user context内独立重算严格failure-before-success、300秒/minimum 3、32/16上限的bounded advisory candidate；
service transition candidate/ID/count/context/time/Evidence/verdict不可信。candidate不形成session、password guessing
success、credential compromise、account takeover、恶意性或归因事实；extraction/projection/Coverage不完整时
`scan_complete=false`。完整契约见`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。
