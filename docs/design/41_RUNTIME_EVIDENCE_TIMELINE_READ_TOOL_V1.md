# 41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md

## 1. 目标

让默认 Codex-derived Runtime 在明确 current Case Evidence scope 内读取
deterministic Investigation Timeline，用于事件排序、时间窗复核、Evidence gap识别和
下一步调查规划。

现有 `backend/app/services/timeline.py` 继续作为唯一 Timeline builder。新 Tool 只做
Evidence Gate、window/filter/order和model-safe bounded projection，不新增第二套
Timeline store或parser。

## 2. Tool contract

Tool name：

```text
timeline_read
```

输入：

```json
{
  "evidence_ids": ["EV-20260727-0001"],
  "source_types": ["windows_event", "command"],
  "start_time": "2026-07-10T00:00:00+08:00",
  "end_time": "2026-07-11T00:00:00+08:00",
  "order": "asc",
  "limit": 50
}
```

约束：

* `evidence_ids`为1–20个unique、bounded current Case Evidence ID；
* `source_types`只允许existing Timeline source enum，默认全部；
* `start_time/end_time`必须是timezone-aware ISO 8601，inclusive，start不得晚于end；
* `order`只允许`asc|desc`；
* `limit`为1–100，默认50；
* Case、Runtime identity与路径由服务端绑定。

## 3. Evidence Gate 与投影

执行前对全部requested Evidence调用current Case `EvidenceGate`。missing、cross-case、
metadata/path/hash/tamper/reparse异常均fail closed。

Tool调用existing `build_case_timeline()`，随后只保留：

1. `event.evidence_ids`与requested scope相交；
2. source type符合请求；
3. timestamp落在inclusive window；
4. 按requested order deterministic排序后的前`limit`项。

模型投影只保留bounded：

* timestamp、kind、ref_id、title、summary；
* per-event Evidence refs；
* source/provider/channel/event ID/severity/time source；
* command/task/audit refs；
* portable relative path。

禁止返回absolute path、raw Evidence bytes、完整derived artifact、secret或无限制事件数组。

## 4. Coverage 语义

返回必须区分：

* requested / covered / no-event Evidence IDs；
* requested source types与inclusive time window；
* matched count、returned count、limit与truncated；
* timestamp缺失或无法解析而被window排除的数量。

`matched_event_count=0`只表示当前请求Evidence/source/time Coverage内没有Timeline
projection，不证明历史活动从未发生、主机未感染或Evidence本身不存在相关内容。

Timeline event是record/observation，不是confirmed fact。后续结论仍必须通过
`claim_propose`并引用具体event中的Evidence refs。

## 5. Side effects 与 replay

* Tool category=`read`；
* Tool handler不写file、领域case.db记录、Audit、Graph、Task、Command或Claim；
* Codex-derived Runtime仍按既有不变量持久化durable ToolCall envelope；该审计性
  workflow记录不等于Timeline handler产生领域side effect；
* 不调用MiniMax或其他LLM，不执行Command；
* completed durable replay返回exact original ToolOutcome；
* Tool boundary从exact 27增至exact 28，Turn budget保持10。

## 6. 验收

1. strict input、timezone、window、unique Evidence和limit验证；
2. current Case Evidence Gate fail closed；
3. source/time/order/limit与inclusive边界正确；
4. output bounded，无absolute path/raw bytes/secret；
5. Coverage、0-event和truncation语义明确；
6. no domain side effect与completed replay；
7. exact 28 manifest/protocol/build/pinned/packaged contracts；
8. backend full、UI/build、clean embedded portable probe/full smoke/strict manifest通过。

## 7. 不在本切片

* 新Timeline数据库或物化索引；
* 语义聚类、自动归因、LLM timeline summary；
* 默认扫描整个Case或无界输出；
* 修改existing HTTP Timeline/UI语义；
* 自动创建Claim/Graph/Task/Report；
* 真实客户Evidence或不同物理主机验证。
