# Windows Authentication Failure Burst Candidates v4

> 本文保留v4 failure-burst契约；current v5 bounded failure-then-success增量见
> `115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。v5不改变本文件的burst算法与解释边界。

## 1. 决策

保持两个既有Runtime Tool与strict input不变：

```text
windows_event_analyze@1.0.0
windows_evtx_parse@1.0.0
```

output schema分别升级为：

```text
traceusb.windows_event_analysis.v4
traceusb.windows_evtx_parse.v4
```

native parsed artifact中的nested authentication projection升级为：

```text
traceusb.windows_evtx_authentication_projection.v3
```

v4只对已经通过v3 Evidence/context/anchor/field/status revalidation的4625 observation，生成bounded、
deterministic、advisory-only failure burst candidate。它不新增Tool、输入、Command、Evidence、Claim、Graph、Task、
writer、provider调用、审批或credential/attack verdict。

## 2. Authority与不变量

保持current-Case Evidence Gate、path/SHA256/reparse/tamper gate、JSON/CSV bounded read、native fixed converter、
two-artifact/two-Audit、Timeline、durable replay与post-side-effect `outcome_unknown`语义。

```text
Registry exact 42
max durable steps per Run = 10
windows_evtx_get_winevent_v2 script/digest unchanged
production Runtime/Gateway/serial-read policy = REJECT
```

`windows_event_analyze`继续read-only；`windows_evtx_parse`继续只执行server-owned fixed conversion。Tool name/version、
input、SideEffects、single-writer与confirmed-fact边界均不改变。

## 3. Candidate输入

只使用Runtime重新验证后的observation：

- `category=authentication_failure`；
- record anchor必须是正确Security / Microsoft-Windows-Security-Auditing 4625；
- `event_time`必须是timezone-aware、可规范化到UTC，且`time_uncertain=false`；
- grouping key只使用已经closed-normalize的`source_ip`与exact bounded `target_user`；
- status semantic、Message、FailureReason、XML、localized text、SID、password/hash/token/ticket不作为group key。

缺少可靠时间的failure进入`time_unusable_observation_count`；可靠时间存在但source IP与target user均缺失时进入
`group_key_missing_observation_count`。4624、错误provider/channel、invalid/ambiguous字段与未通过anchor/ID/Evidence
复核的observation不进入candidate。

## 4. Fixed burst算法

固定参数：

```text
window_seconds = 300
minimum_event_count = 3
max_candidates = 32
max_supporting_observation_ids = 16
```

对每个eligible failure observation生成最多三个exact grouping dimension：

```text
source_ip
target_user
source_ip_target_user
```

输入中相同exact `observation_id`只消费一次并计入`duplicate_observation_id_count`；这只阻止同一projection item重复制造
burst，不是跨Evidence duplicate export identity解析。不同Evidence中的重复export record通常具有不同observation ID，
v4明确不去重。

每个group按`event_time, observation_id`稳定排序，以第一个event为fixed window anchor；后续event只有在
`event_time - window_start <= 300 seconds`时进入同一window，超出后关闭当前window并开启下一window。只有
`event_count >= 3`的window生成candidate。不同dimension允许重叠，这是设计行为，不得把candidate数量相加解释为
unique事件数量。

candidate稳定排序：`event_count desc, first_event_time, group_type, source_ip, target_user, candidate_id`，最多返回32项。
每项包含：

```text
candidate_id
group_type
source_ip? / target_user?
event_count
first_event_time / last_event_time
duration_seconds
distinct_source_ip_count / distinct_target_user_count
evidence_refs[]
supporting_observation_ids[]
supporting_observations_truncated
advisory=true
confirmed_fact=false
```

`duration_seconds`是规范化UTC时间差的非负整秒。candidate ID只由closed group、时间、count与全部supporting
observation ID稳定计算，不接受service payload提供的ID。

## 5. Runtime revalidation

service可以把同一projection写入analysis/parsed artifact，但Runtime必须忽略payload中的candidate、count、ID、
group、time、Evidence或verdict字段，只根据已经重新验证的最多64个authentication observation独立重算。

如果raw observation超过Runtime return limit、存在invalid observation、外层Coverage不完整或native extraction/
projection不完整，则burst projection的`scan_complete=false`并保留limitation；不能把0 candidate解释为历史absence。

以下truth flags必须为true：

```text
authentication_failure_bursts_bounded = true
authentication_failure_bursts_server_recomputed = true
authentication_failure_bursts_not_attack_verdict = true
authentication_failure_duplicate_exports_not_deduplicated = true
authentication_failure_group_dimensions_overlap = true
```

## 6. 解释边界

- candidate只表示requested Evidence/returned observation内满足fixed grouping/window/count的记录组合；
- `source_ip` group不证明password spray、scanner、attacker或source host归属；
- `target_user` group不证明brute force、账号有效、credential compromise或用户行为；
- 同一event可进入多个group，candidate不是独立incident数；
- 多个Evidence可能包含重复export record，v4不做跨文件duplicate identity解析或去重；
- time-invalid/time-uncertain、truncated、skipped、failed extraction或超过64项Runtime projection都会限制Coverage；
- 0 candidate不证明没有authentication attack、没有历史failure或账号安全。

## 7. 验收

1. pure service算法覆盖三种group、fixed 300秒边界、minimum 3、稳定排序、32/16上限与distinct counts；
2. 4624、错误context、uncertain/invalid time、missing key、invalid/ambiguous field不进入candidate；
3. Runtime从revalidated observation独立重算，伪造candidate/ID/group/count/time/Evidence/verdict不能进入model authority；
4. JSON/CSV与native parsed rows使用同一contract，native Runtime仍再次独立recompute；
5. observation truncation、invalid projection、outer Coverage/extraction不完整时`scan_complete=false`并保留limitation；
6. v3 status semantics、present fields、Message/XML/auth material、Evidence/replay/tamper/two-artifact/Audit边界不回归；
7. portable smoke与dedicated native EVTX probe验证v4 schema、bounded/recomputed/no-verdict、exact 42与no raw/secret；
8. focused、directly-related、backend full、frontend/build、compileall、docs governance、fresh package component/
   manifest/portable smoke/hygiene通过。

## 8. 非目标与声明边界

不实现credential verdict、password spray/brute-force classification、success-after-failure/session reconstruction、
account identity resolution、cross-host attribution、duplicate export deduplication、全部NTSTATUS、FailureReason、
Message/XML解析、cross-platform raw EVTX parser、RBAC、code signing、public binary或external physical cross-host验证。

本切片最多证明local/source/packaged synthetic bounded candidate projection；不证明真实客户账号、真实Security EVTX、
真实攻击、外部Windows 10/11或法律取证可采性。

## 9. 实现与验证证据

- service parser=`41 passed / 1 warning`；directly related aggregate=`297 passed / 1 warning`；
- backend full=`2722 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`，build/bundle通过；
- compileall、docs governance、diff check通过；
- fresh embedded package=`dist/TraceUSB-windows-authentication-failure-bursts-v4`，component/release verifier=`pass`，strict
  manifest=`5144/0/0/0`；
- dedicated EVTX v4 probe全部required marker与final pass为true，portable full smoke=`exit 0`，八类post-smoke hygiene均为0。
