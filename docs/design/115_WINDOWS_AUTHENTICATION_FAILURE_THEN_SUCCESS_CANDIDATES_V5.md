# Windows Authentication Failure-Then-Success Candidates v5

## 1. 决策

保持既有Runtime Tool与strict input不变：

```text
windows_event_analyze@1.0.0
windows_evtx_parse@1.0.0
```

output升级为：

```text
traceusb.windows_event_analysis.v5
traceusb.windows_evtx_parse.v5
traceusb.windows_evtx_authentication_projection.v4
traceusb.windows_authentication_failure_then_success_candidates.v1
```

v5只在v4 Evidence/context/anchor/ID/closed-field revalidation后生成bounded、deterministic、advisory-only
failure-then-success candidate。不新增Tool、输入、Command、Evidence、Claim、Graph、Task、writer、provider、审批或
credential verdict。

## 2. Authority与不变量

保持current-Case Evidence Gate、path/SHA256/reparse/tamper gate、bounded JSON/CSV read、native fixed converter、
two-artifact/two-Audit、Timeline、durable replay与post-side-effect `outcome_unknown`语义。

```text
Registry exact 42
max durable steps per Run = 10
windows_evtx_get_winevent_v2 script/digest unchanged
production Runtime/Gateway/serial-read policy = REJECT
```

Runtime忽略service payload中的transition candidate、ID、count、time、Evidence、context和verdict，必须只根据最多64个
重新验证后的authentication observations独立重算。

## 3. Candidate输入

只消费：

- 正确Security / Microsoft-Windows-Security-Auditing context的4625 failure与4624 success；
- timezone-aware、可规范化UTC且`time_uncertain=false`的`event_time`；
- closed canonical `source_ip`、exact bounded `target_user`；
- exact bounded、非空且无Unicode control/format类字符的target `computer`；
- current-Case Evidence、valid record anchor与stable observation ID。

Candidate只在`target_computer + source_ip + target_user`三者全部exact相同的context内形成。它不使用Message、
FailureReason、XML、localized text、SID、LogonId、password/hash/token/ticket、status semantic或authentication package
做关联。

## 4. Fixed算法

固定参数：

```text
lookback_seconds = 300
minimum_failure_count = 3
max_candidates = 32
max_supporting_observation_ids = 16
```

对每个success observation，在同一exact context内选择严格早于success且位于`(success_time-300s, success_time)`闭合
下界、开放上界的failure observations；即`0 < success_time - failure_time <= 300 seconds`。至少3条failure才生成
candidate。同时间戳failure不作为success之前的记录，301秒前的failure不参与。

每个success最多生成一个candidate；多个success可生成重叠candidate，不得相加解释为unique incident或session。
相同exact observation ID只消费一次；不同Evidence duplicate export不做跨文件identity解析或去重。

candidate稳定排序：`failure_count desc, success_event_time, target_computer, source_ip, target_user, candidate_id`，最多32项。
每项包含：

```text
candidate_id
target_computer
source_ip
target_user
failure_count
first_failure_time
last_failure_time
success_event_time
lookback_duration_seconds
evidence_refs[]
supporting_observation_ids[]
supporting_observations_truncated
advisory=true
confirmed_fact=false
```

supporting IDs最多16项：最多前15个按时间/ID稳定排序的failure ID，加success observation ID；success anchor不会因
truncation丢失。candidate ID由closed context、三种时间、failure count、全部failure IDs和success ID稳定计算，不接受
service payload ID。

## 5. Coverage与Runtime revalidation

projection显式返回input/failure/success/eligible/invalid/duplicate/time-unusable/group-key-missing/candidate counts、limits、
`scan_complete`与limitations。raw observation超过64、invalid/duplicate/time-unusable、outer Coverage不完整、native
extraction/projection不完整或candidate超过32时`scan_complete=false`。

以下truth flags必须为true：

```text
authentication_failure_then_success_bounded
authentication_failure_then_success_server_recomputed
authentication_failure_then_success_not_credential_verdict
authentication_failure_then_success_strictly_ordered
authentication_failure_then_success_same_target_context_required
authentication_failure_then_success_duplicate_exports_not_deduplicated
```

## 6. 解释边界

Candidate只表示requested Evidence/returned observations内，同一exact target computer/source IP/user出现至少3条failure，
随后300秒内出现一条success observation。它不证明：

- 同一Windows logon session或同一人员/设备；
- 密码猜测成功、credential compromise、account takeover或恶意性；
- source IP归属、攻击者身份、target account有效性或事件归因；
- success由前述failure导致，或没有candidate就不存在相关历史行为。

NAT、shared IP、重复export、时钟偏差、日志缺失、账号重用和不同LogonId都可能限制解释。v5不做session reconstruction、
LogonId correlation或cross-host identity resolution。

## 7. 验收

1. service pure tests覆盖strict ordering、300/301秒、minimum 3、same target context、duplicate ID、32/16上限与stable ID；
2. 4624/4625以外、wrong context、invalid/uncertain time、missing computer/source/user、invalid anchor/ID/Evidence不参与；
3. Runtime忽略伪造transition payload并根据validated observations独立重算；
4. JSON/CSV与native projection使用同一contract，native Runtime再次独立recompute；
5. raw>64、invalid/duplicate、outer Coverage或native extraction/projection不完整时`scan_complete=false`；
6. v4 burst、v3 status semantic、present fields、no raw/secret、Evidence/replay/tamper/two-artifact/Audit不回归；
7. portable smoke与dedicated EVTX probe验证v5 schema、bounded/recomputed/no-verdict/exact42；
8. focused、related、backend full、frontend/build、compileall、docs governance、fresh package/manifest/smoke/hygiene通过。

## 8. 非目标与声明边界

不实现credential verdict、password spray/brute-force classification、session reconstruction、LogonId correlation、account
identity resolution、cross-host attribution、duplicate export dedup、全部NTSTATUS、FailureReason、Message/XML解析、
cross-platform raw EVTX parser、RBAC、code signing、public binary或external physical cross-host验证。

本切片最多证明local/source/packaged synthetic bounded sequence candidate projection；不证明真实客户账号、真实Security
EVTX、真实攻击、外部Windows 10/11或法律取证可采性。

## 9. 完成证据（2026-08-15）

- focused service/Runtime/MCP/portable contracts=`303 passed / 1 warning`；backend full=
  `2728 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`、case-fencing=`4 passed`；
- TypeScript/Vite build、bundle check（最大chunk=`498237 bytes`）、compileall、docs governance与diff check通过；
- fresh embedded package=`dist/TraceUSB-windows-authentication-failure-then-success-v5`，Agent Runtime component/release
  verifier=`pass`，strict manifest=`5145/0/0/0`；
- dedicated native EVTX v5 probe全部required marker与final pass为true；portable full smoke=`exit 0`，v5 transition marker=true；
- post-smoke Case/pycache/bytecode/runtime settings/credential/non-fixture transient/listener/package process=
  `0/0/0/0/0/0/0/0`。

以上只证明local/source/packaged synthetic Gate，不扩大第8节声明边界。
