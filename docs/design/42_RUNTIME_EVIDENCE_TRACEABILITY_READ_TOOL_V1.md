# 42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md

## 1. 目标

让默认 Codex-derived Runtime 能以明确 current Case Evidence 为authority anchor，
deterministic复核 Evidence 与 Graph、Command、Task、Audit 之间的现有linkage。

现有 `backend/app/services/traceability.py` 继续作为operator-facing Traceability
聚合器。新 Tool 只增加 Evidence Gate 和model-safe bounded projection，不新增第二套
Traceability store，不修改既有HTTP API或UI contract。

## 2. Tool contract

Tool name：

```text
traceability_read
```

输入：

```json
{
  "evidence_ids": ["EV-20260727-0001"],
  "limit_per_relation": 10
}
```

约束：

* `evidence_ids`为1–10个unique、bounded current Case Evidence ID；
* `limit_per_relation`为1–25，默认10；
* Case、Runtime identity与路径由服务端绑定；
* 不接受edge、node、command、task、audit或path作为独立authority anchor。

Evidence-only anchor是有意边界：AI可从已验证Evidence复核其现有关系，但不能通过
猜测任意Graph/Audit ID无边界遍历整个Case。

## 3. Evidence Gate 与投影

执行任何Traceability聚合前，对全部requested Evidence调用current Case
`EvidenceGate`。missing、cross-case、metadata/path/hash/tamper/reparse异常全部
fail closed。

每个Evidence anchor复用existing `build_evidence_traceability()`，然后只返回：

* Evidence：`evidence_id`、`source_type`、portable `stored_rel_path`、SHA256、
  size、parser status、created time和现有Task/Command ref；
* Graph edge：ID、source/target node ID、edge type，以及是否由当前anchor直接支持；
* Graph node：ID、type、bounded label、status；
* Command：ID、Task ref、shell、exit code、start/finish time、output SHA256和
  当前anchor Evidence ref；
* Task：ID、status、priority、当前anchor Evidence ref；
* Audit：ID、action type、created time，以及是否引用当前anchor；
* deterministic explanation的bounded摘要；
* 每类total / returned / truncated Coverage。

禁止返回：

* `stored_abs_path`、cwd、Case/Home、stdout/stderr/evidence absolute path；
* Command text、prompt context、stdout/stderr/raw Evidence或Evidence notes；
* Audit details、Graph node properties、自由form Task title/blocker/source metadata；
* HTTP service生成的`confirmed_facts`或`hypotheses` narrative。

Runtime projection中的linkage只表示当前Case store存在关联记录，不等于incident
attribution、恶意性或历史完备性confirmed fact。

## 4. Coverage 与负面语义

每个anchor和顶层返回必须提供：

* requested / returned Evidence IDs；
* 每类relation total、returned和truncated；
* `linkage_observed`；
* `negative_observation`、`absence_not_proven`和`current_store_scope_only`。

某类relation为0只表示当前Case现有Traceability聚合未返回该关联，不证明关系历史上
从未存在、Evidence完整、主机安全或调查已经完成。

## 5. Side effects 与 replay

* Tool category=`read`；
* handler不写file、领域case.db记录、Audit、Graph、Task、Command或Claim；
* Runtime仍持久化mandatory durable ToolCall envelope，该workflow记录不等于
  Traceability handler产生领域side effect；
* 不调用LLM，不执行Command；
* completed durable replay返回exact original ToolOutcome；
* Tool boundary从exact 28增至exact 29，Turn budget保持10。

## 6. 验收

1. strict input、unique Evidence和relation limit验证；
2. current Case Evidence Gate对missing/cross-case/tamper fail closed；
3. Graph/Command/Task/Audit linkage projection正确且deterministic；
4. per-relation bounded counts与truncation正确；
5. 无absolute path、Command text、raw Evidence、Audit details、Graph properties或secret；
6. 0-linkage Coverage语义明确；
7. no domain side effect与completed replay；
8. exact 29 manifest/protocol/build/pinned/packaged contracts；
9. backend full、UI/build、clean embedded portable probe/full smoke/strict manifest通过。

## 7. 不在本切片

* 任意edge/node/audit ID遍历；
* 新数据库、物化Traceability index或修改existing HTTP/UI response；
* LLM总结、自动归因或自动创建Claim/Graph/Task/Report；
* Raw Evidence、Command output或Audit details读取；
* 真实客户Evidence、RBAC或不同物理主机验证。
