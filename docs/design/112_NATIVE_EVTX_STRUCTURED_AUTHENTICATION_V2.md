# Native EVTX Structured Authentication v2

> 本文冻结v2 fixed EventData extraction与Runtime revalidation基线；current v3的closed
> `status_semantic/sub_status_semantic`由`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`补充，converter
> name/script/digest保持v2不变；current v4 bounded failure-burst projection由
> `114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`补充，current v5 bounded failure-then-success projection由
> `115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`补充。

## 1. 决策

保持exact第30个Runtime Tool：

```text
windows_evtx_parse@1.0.0
```

以及既有strict input不变：

```json
{
  "evidence_id": "EV-...",
  "max_events": 500
}
```

output schema升级为：

```text
traceusb.windows_evtx_parse.v2
```

v2把fixed native EVTX converter升级为`windows_evtx_get_winevent_v2`，使正确Security context中的4624/4625
可以复用`traceusb.windows_event_analysis.v2`已经冻结的structured authentication语义。它不是新的EVTX parser、
任意XML查询接口或credential verdict。

## 2. Authority与不变量

保持v1的current-Case Evidence Gate、`.evtx`/`windows_event_log` gate、source SHA256/reparse/tamper gate、fixed
PowerShell process、derived artifact、Audit、Timeline、durable completed replay与post-side-effect
`outcome_unknown`语义。

Tool name/version/input、exact两个ArtifactRefs、Registry exact 42、10-step budget、single writer与production
Runtime/Gateway/serial-read `REJECT` policy均不改变。

成功SideEffects仍为：

```text
writes_case_db = false
writes_files = true
writes_audit = true
calls_llm = false
executes_command = true
```

## 3. Fixed converter v2

converter继续使用Windows内置`Get-WinEvent -Path`。只有同时满足以下条件的event才进入structured extraction：

1. Event ID为4624或4625；
2. provider为`Microsoft-Windows-Security-Auditing`；
3. channel为`Security`。

converter对上述event调用EventRecord的`ToXml()`，将内容装入`XmlResolver = $null`的.NET `XmlDocument`，只遍历
`Event/EventData/Data`节点。`Data/@Name`必须exact命中以下closed names：

```text
TargetUserName
TargetDomainName
LogonType
IpAddress
IpPort
WorkstationName
AuthenticationPackageName
Status
SubStatus
```

converter输出只增加`EventData` closed mapping与：

```text
EventDataExtractionStatus = not_applicable | extracted | missing | failed
```

XML、XPath、node path、exception、raw XML和未命名/未允许字段不进入stdout、artifact Audit或ToolOutcome。duplicate
closed name保留为非scalar值，交给server normalization fail closed，不静默覆盖。

## 4. Structured authentication projection

parser对converter返回的bounded rows生成nested authentication analysis：

```text
candidate_event_count
structured_event_count
structured_missing_count
invalid_field_count
ambiguous_field_count
extraction_status_counts
authentication_observations[]
scan_complete
limitations[]
```

字段规范化、placeholder、IP/port/logon type/status、closed logon label、observation ID与record anchor规则复用
`docs/design/111_WINDOWS_EVENT_STRUCTURED_AUTHENTICATION_V2.md`。解析结果写入既有
`windows_event_parsed_json` derived artifact；source `.evtx`仍是唯一Evidence。

Runtime最多返回64个model-visible observation，并再次验证：

1. anchor Evidence属于本次explicit request；
2. Event ID/provider/channel/category一致；
3. observation ID与`record_uid + category` stable hash一致；
4. details只含closed fields并再次canonicalize；
5. Evidence ref只绑定validated source Evidence。

## 5. Message、XML与credential边界

`Message`继续可存在于既有raw converted/parsed derived artifacts和operator API，这是v1既有原型行为；但它不参与
authentication extraction，且不进入Runtime ToolOutcome。Runtime不返回raw XML、XML fragment、SID、password、
hash、token、ticket、command line、process/service/task/script content或converter exception。

以下truth flags必须为true：

```text
event_data_xml_parsed_by_fixed_converter
message_not_parsed_for_authentication
raw_xml_not_returned
event_data_fields_closed
passwords_and_authentication_material_not_returned
```

## 6. Coverage与失败语义

- `extracted`只表示closed EventData name/value被固定converter观察到，不表示字段有效或事件可信；
- `missing`表示正确context event没有closed EventData value；
- `failed`表示该event的bounded XML projection失败，基础event conversion仍可继续，但authentication
  `scan_complete=false`；
- `unreported`只用于测试注入、历史/custom converter row或未来drift，不能伪装为成功；
- 0 observation不证明历史上没有authentication activity；
- conversion整体失败仍沿用v1 bounded failure，不写artifact/Audit；
- completed replay不重新启动converter或追加Audit。

## 7. 验收

1. Action Policy只接受v2 exact script digest，unknown name或script drift在process creation前fail closed；
2. PowerShell script只对正确context的4624/4625做closed XML extraction，resolver禁用且不输出XML；
3. synthetic converter rows覆盖extracted/missing/failed/unreported、duplicate/invalid值和Message bait；
4. parsed artifact与operator API保留bounded nested analysis，Runtime只返回重新验证后的closed observations；
5. forged anchor/category/Evidence/observation ID/detail/label/count不能进入model-visible authority；
6. existing wrong-source/tamper/cross-Case/conversion failure/completed replay与two-artifact/Audit不回归；
7. dedicated Windows packaged probe验证v2 converter identity、schema、Coverage、no raw XML/Message/secret/path与exact 42；
8. focused、directly-related regression、backend full、compileall、docs governance、fresh package component/
   manifest/portable smoke/hygiene通过。

## 8. 非目标与声明边界

不实现cross-platform EVTX parser、任意XPath/channel/query、Event XML下载、全部EventData字段、session/burst、多日志
correlation、credential theft判断、malware/host compromise/incident attribution、RBAC、code signing或public binary。

本切片最多证明local/source/packaged synthetic native EVTX路径；不证明真实客户EVTX、外部Windows 10/11、真实
SSD/physical cross-host或法律取证可采性。

## Subsequent contract

本v2文档保留fixed converter与native structured authentication的历史基础契约。后续v3 status semantic见
`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`；当前v4 bounded failure-burst projection见
`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。v4不修改converter script/digest、two-artifact/
two-Audit、replay、Evidence Gate或no-raw/no-verdict边界。
