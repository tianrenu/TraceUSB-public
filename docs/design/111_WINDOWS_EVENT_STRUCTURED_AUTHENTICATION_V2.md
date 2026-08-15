# Windows Event Structured Authentication v2

> 本文冻结v2 closed source fields、Coverage与Runtime revalidation基线；current v3的closed
> `status_semantic/sub_status_semantic`由`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`补充，current v4 bounded
> failure-burst projection由`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`补充，current v5 bounded
> failure-then-success projection由`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`补充。

## 1. 决策

现有exact第25个Runtime Tool `windows_event_analyze@1.0.0`保持输入不变：

```json
{
  "evidence_ids": ["EV-..."],
  "event_id_hints": [4624, 4625]
}
```

output schema升级为：

```text
traceusb.windows_event_analysis.v2
```

v2只为正确provider/channel上下文中的Security Event 4624/4625增加bounded structured authentication
projection。它只消费Evidence row中显式的`EventData|event_data` mapping或closed top-level fields，不解析
locale-dependent `Message`、XML或任意free text，不把认证事件、账号、来源IP、失败状态或0 observation
自动升级为凭据泄露、入侵、恶意性、主机感染或incident attribution。

## 2. Authority与不变量

保持v1的current-Case Evidence Gate、`windows_event_log` source gate、JSON/CSV bounded reader、native
EVTX exclusion、derived artifact exclusion、durable completed replay和read-only side effects。

```text
writes_case_db = false
writes_files = false
writes_audit = false
calls_llm = false
executes_command = false
```

Tool name/version、input、Registry exact 42、10-step budget与production Runtime/Gateway/serial-read
`REJECT` policy均不改变。

## 3. 允许的数据来源

structured extractor只检查：

1. row顶层的closed aliases；
2. row中exact `EventData`或`event_data`且value必须为object/mapping；
3. scalar string或integer value。

alias key大小写必须与第4节exact一致；不做case-insensitive扩张。`EventData`与top-level同时出现同一field时按
normalized value去重，相同值可接受，不同值ambiguous fail closed。

不检查或解析：

* `Message` / `message`；
* XML、rendered description、localized label；
* list-shaped EventData、arbitrary nested objects；
* SID、password、hash、token、ticket、credential material；
* command line、process/service/task/script content。

同一canonical field若出现多个不同normalized value，标记closed `ambiguous_fields`并不返回该值；非法类型、
控制字符、超限、非法IP/port/status标记`invalid_fields`。原始值永不进入ToolOutcome。

## 4. Closed structured fields

只允许以下canonical fields：

| Canonical field | Closed aliases | Normalization |
|---|---|---|
| `target_user` | `TargetUserName`, `target_user_name`, `target_username` | trim，1–256 chars，无control/NUL |
| `target_domain` | `TargetDomainName`, `target_domain_name`, `target_domain` | trim，1–256 chars，无control/NUL |
| `logon_type` | `LogonType`, `logon_type` | integer 0–255 |
| `source_ip` | `IpAddress`, `SourceNetworkAddress`, `source_ip`, `ip_address` | Python canonical IPv4/IPv6；拒绝IPv6 scope/zone ID |
| `source_port` | `IpPort`, `SourcePort`, `source_port`, `ip_port` | integer 0–65535 |
| `workstation_name` | `WorkstationName`, `workstation_name` | trim，1–256 chars，无control/NUL |
| `authentication_package` | `AuthenticationPackageName`, `authentication_package_name`, `authentication_package` | trim，1–128 chars，无control/NUL |
| `status` | `Status`, `status` | `0x...`按hex、纯ASCII数字按decimal解析为unsigned 32-bit，再输出exact `0xXXXXXXXX` |
| `sub_status` | `SubStatus`, `Substatus`, `sub_status`, `substatus` | `0x...`按hex、纯ASCII数字按decimal解析为unsigned 32-bit，再输出exact `0xXXXXXXXX` |

placeholder empty string或`-`对全部closed field按missing处理；text拒绝Unicode `Cc` control。纯decimal字段在
转换前受maximum decimal digit length约束，避免无界integer conversion。已知logon type只派生closed label：

```text
2 interactive
3 network
4 batch
5 service
7 unlock
8 network_cleartext
9 new_credentials
10 remote_interactive
11 cached_interactive
12 cached_remote_interactive
13 cached_unlock
otherwise unknown
```

label只解释Windows logon type code，不判断风险、成功来源、凭据有效性或合法性。

## 5. Output与Coverage

v2新增最多64个model-visible：

```text
authentication_observations[]
```

每项包含：

```text
observation_id
category = authentication_success | authentication_failure
record_anchor
evidence_refs
details
present_fields[]
invalid_fields[]
ambiguous_fields[]
advisory = true
confirmed_fact = false
```

`details`只含第4节closed fields；`logon_type_label`由server根据validated `logon_type`重算。Investigation
model projection必须根据record anchor重新验证Event ID/provider/channel/category，并再次canonicalize
IP/port/status、recompute present fields、filter closed field names，不能盲信service payload。anchor Evidence ID
必须属于本次explicit request，`observation_id`必须与anchor `record_uid`及validated category的stable hash一致；
最终`evidence_refs`只绑定该validated anchor Evidence。

per-Evidence Coverage增加：

```text
authentication_event_count
structured_authentication_event_count
structured_authentication_missing_count
structured_authentication_invalid_field_count
structured_authentication_ambiguous_field_count
```

`structured_authentication_event_count`表示至少返回一个usable closed field的认证event；
`structured_authentication_missing_count`表示该认证event没有usable returned field（可以同时存在invalid或
ambiguous field Coverage）。invalid/ambiguous计数按canonical field计，不复制raw value。

Top-level增加raw/returned/truncated counts和truth flags：

```text
message_not_parsed = true
xml_not_parsed = true
structured_fields_are_export_observations = true
passwords_and_authentication_material_not_returned = true
```

missing或invalid structured fields不把文件级`scan_complete`改写为false：该字段只描述bounded bytes/lines/
records/parser Coverage。structured field coverage由新增计数独立揭示。

## 6. 验收

1. JSON nested EventData与CSV/top-level aliases deterministic projection一致；
2. 4624/4625 provider/channel context错误时不产生authentication observation；
3. Message含诱饵账号/IP/status时仍完全不解析；
4. IP/IPv6、port、logon type、status/substatus canonicalization与closed label通过；
5. duplicate aliases同值可接受、不同值ambiguous fail closed；非法type/control/overlong/out-of-range形成closed
   invalid fields且不泄露raw value；
6. Evidence scope/tamper/native EVTX/no-derived/no-side-effect与completed replay不回归；
7. Runtime projection schema v2、server revalidation、secret/raw/path/no-credential-material通过；
8. portable synthetic fixture验证structured auth observation、Message未解析、read-only与exact 42；
9. focused、directly-related regression、backend full、compileall、docs governance、fresh package component/
   manifest/portable smoke/hygiene通过。

## 7. 非目标

v2不修改native EVTX converter，不从EVTX/XML提取EventData，不解析Message，不做logon burst/session/process
correlation，不映射NTSTATUS为原因文本，不读取SID、credential material或command/script content，不创建
Evidence/Artifact/Audit/Graph/Task/Claim/Report/confirmed fact，不证明真实客户、外部Windows、physical
cross-host、code signing、public binary或GitHub发布。

## Subsequent contract

本v2文档保留closed structured authentication observation的历史基础契约。后续v3 status semantic见
`113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md`；当前v4 bounded failure-burst projection见
`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。v4不放宽本文件的Evidence/context/field/no-raw/
no-verdict边界。
