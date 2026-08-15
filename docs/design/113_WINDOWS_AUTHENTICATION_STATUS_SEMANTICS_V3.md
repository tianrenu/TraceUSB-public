# Windows Authentication Status Semantics v3

## 1. 决策

保持两个既有Runtime Tool及其strict input不变：

```text
windows_event_analyze@1.0.0
windows_evtx_parse@1.0.0
```

output schema分别升级为：

```text
traceusb.windows_event_analysis.v3
traceusb.windows_evtx_parse.v3
```

native parsed artifact中的nested projection升级为：

```text
traceusb.windows_evtx_authentication_projection.v2
```

v3只把正确Security context中4625事件已经canonicalize的`status`与`sub_status`投影为closed semantic enum。
它不解析`FailureReason`、Message、XML或localized text，不新增EventData字段、Tool、输入、Command、writer、
provider调用或credential verdict。

## 2. Authority与不变量

保持v2的current-Case Evidence Gate、source/path/SHA256/reparse/tamper gate、JSON/CSV bounded read、native fixed
converter、two-artifact/two-Audit、Timeline、durable replay与post-side-effect `outcome_unknown`语义。

```text
Registry exact 42
max durable steps per Run = 10
windows_evtx_get_winevent_v2 digest unchanged
production Runtime/Gateway/serial-read policy = REJECT
```

`windows_event_analyze`继续完全read-only；`windows_evtx_parse`继续只执行server-owned fixed collection。Tool name、
version、input、SideEffects、single-writer与confirmed-fact边界均不改变。

## 3. Closed code mapping

映射只对已经规范化为exact `0xXXXXXXXX`的unsigned 32-bit code执行。closed semantics如下：

| NTSTATUS | Semantic enum |
|---|---|
| `0xC000005E` | `no_logon_servers_available` |
| `0xC0000064` | `bad_user_account` |
| `0xC000006A` | `bad_password` |
| `0xC000006D` | `bad_username_or_authentication_information` |
| `0xC000006F` | `outside_authorized_hours` |
| `0xC0000070` | `unauthorized_workstation` |
| `0xC0000072` | `account_disabled` |
| `0xC000015B` | `logon_type_not_granted` |
| `0xC0000192` | `netlogon_not_started` |
| `0xC0000193` | `account_expired` |
| `0xC0000234` | `account_locked_out` |
| `0xC0000413` | `authentication_firewall_blocked` |

未命中closed table时返回`unknown`。仅对`sub_status=0x00000000`返回`no_additional_status`；同一数值若异常出现
在top-level `status`中仍返回`unknown`。该表是对Microsoft Event 4625 reference中固定code语义的本地closed
projection，不执行网络查询，也不复制localized message。

## 4. Projection contract

4625 observation的`details`在对应raw canonical code存在时增加server-derived：

```text
status_semantic
sub_status_semantic
```

derived semantic不进入`present_fields[]`，因为它不是Evidence row的独立字段。invalid/ambiguous/missing code不生成
semantic。service与Runtime使用独立closed mapping；Runtime忽略service payload中任何伪造semantic，并只根据再次
canonicalize后的`status/sub_status`重算。

以下truth flags必须为true：

```text
authentication_status_semantics_closed = true
authentication_status_semantics_server_recomputed = true
authentication_status_semantics_not_credential_verdict = true
```

## 5. 解释边界

- semantic只解释该Event record携带的NTSTATUS code，不证明账号、密码、来源、主机或事件可信；
- `bad_password`不证明密码喷洒、凭据泄露或攻击者行为；
- `bad_user_account`不自动证明账号枚举；
- `account_locked_out`不证明锁定由恶意行为造成；
- `no_logon_servers_available`与`netlogon_not_started`可能是基础设施或可用性问题；
- 0 observation、unknown code或missing code都不是历史absence proof；
- v3不做burst、session、success-after-failure、多日志或跨主机关联。

## 6. 验收

1. pure mapping对全部closed code、hex大小写、decimal input normalization、unknown与sub-status zero通过；
2. 只在正确Security context的4625中派生semantic，4624和错误provider/channel不生成；
3. missing/invalid/ambiguous status不生成semantic，Message/FailureReason bait不参与；
4. JSON/CSV与native converter rows产生一致semantic；
5. Runtime根据validated canonical code重算，伪造semantic、code、anchor、Evidence、ID或category不能进入model authority；
6. v2 Evidence/replay/tamper/wrong-source/two-artifact/Audit/no-raw/no-secret边界不回归；
7. portable smoke与dedicated native EVTX probe验证v3 schema、closed semantic、no Message/XML/auth material与exact 42；
8. focused、directly-related regression、backend full、frontend/build、compileall、docs governance、fresh package
   component/manifest/portable smoke/hygiene通过。

## 7. 非目标与声明边界

不解析全部NTSTATUS、FailureReason resource ID、SID、password/hash/token/ticket、Message/XML、session/burst、
credential compromise、malware/host compromise或incident attribution；不实现cross-platform raw EVTX parser、
RBAC、code signing、public binary或external physical cross-host验证。

本切片最多证明local/source/packaged synthetic closed code mapping；不证明真实客户账号、真实Security EVTX、
外部Windows 10/11或法律取证可采性。

## Subsequent contract

本文件继续作为closed status semantic的v3历史基础契约。当前ToolOutcome v4在不修改本semantic mapping的前提下增加
bounded advisory failure-burst projection，见`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。
current v5进一步增加bounded advisory failure-then-success projection，见
`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。
