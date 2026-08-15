# 49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md：Runtime IOC Candidate Promotion Tool v1

## 1. 决策

新增 model-visible Runtime Tool：

```text
ioc_candidate_promote
```

该 Tool 关闭以下真实 Agent-first 断点：

```text
Evidence import
  -> deterministic ioc_summary candidate
  -> Evidence-gated ClueNode promotion
  -> Triage / Persistence correlation
  -> Evidence-backed Claim / Report
```

现有 `promote_ioc_to_graph()` 与 operator HTTP/UI surface 已能执行人工 promotion，
但 Codex-derived Runtime 无法调用。Triage/Persistence confirmed Graph correlation
要求 existing evidence-backed `ClueNode`；因此当前 AI 主路径仍需要操作员离开
Console手工点击，不符合“AI主控、Evidence-constrained”的默认路径。

该能力不是威胁情报查询，也不判断 IOC 是否恶意。它只确认：

> 指定 IOC candidate 确实由指定 current-Case Evidence 的 deterministic
> `ioc_summary` 产生，并将该候选注册为 Graph `ClueNode(status=candidate)`。

## 2. 复用边界

必须复用：

* `backend/app/services/log_import.py` 的 IOC summary与deterministic node identity；
* existing `ioc.promoted_to_graph` Audit；
* `EvidenceGate` 的current-Case membership、path、size与SHA256验证；
* existing Graph `ClueNode(status=candidate)`；
* Codex Runtime durable ToolCall、completed replay与`outcome_unknown`。

不得建立：

* 第二套IOC extractor；
* 任意Graph node/edge writer；
* IOC reputation、恶意性或事件归因判断；
* confirmed Claim、Task、Command或Evidence importer。

## 3. Input contract

```json
{
  "evidence_id": "EV-...",
  "ioc_type": "ipv4",
  "value": "203.0.113.23"
}
```

约束：

* `evidence_id`：一个bounded current-Case Evidence ID；
* `ioc_type`：closed enum：
  * `ipv4`
  * `domain`
  * `url`
  * `hash`
  * `email`
* `value`：必须与该 Evidence `ioc_summary[ioc_type]` 中的exact candidate相同；
* 不允许首尾空白、空值或caller normalization；
* caller不得提交Case、path、node ID、edge、status、properties、Claim或Audit ID。

URL candidate保留extractor产生的exact case；domain/hash/email沿用existing extractor
canonical value。Runtime不得猜测、重写或模糊匹配candidate。

## 4. Pre-mutation authority

任何Graph/Audit写入前必须完成：

1. Case、Run、ToolCall、runtime identity与`TRACEUSB_HOME`均由服务端绑定；
2. 当前ToolCall必须为running durable `ioc_candidate_promote`；
3. durable input必须与normalized Runtime input exact一致；
4. Evidence必须通过current-Case Evidence integrity Gate；
5. Evidence notes必须包含dict形态的`ioc_summary`；
6. `value`必须exact存在于请求的closed `ioc_type`数组；
7. input不得包含known TraceUSB system secret；
8. deterministic node ID若已存在，必须是same-Case、same type、same label的
   `ClueNode(status=candidate)`；任何identity collision均fail closed。

任一检查失败不得写Graph或Audit。

## 5. Atomic mutation

Graph mutation与durable Audit必须在同一SQLite：

```text
BEGIN IMMEDIATE
```

transaction内提交。

成功状态：

* 新candidate：创建一个`ClueNode(status=candidate)`；
* same candidate replay/merge：保留同一node，合并、排序、去重`evidence_ids`；
* Runtime新建node的`source=codex_runtime_ioc_promotion`；
* existing node的合法source metadata不得被无条件覆盖；
* 写入exact一个`ioc.promoted_to_graph` Audit；
* Runtime Audit ID由Case、Run、ToolCall与Tool name确定性派生；
* DB commit后调用`mirror_existing_audit_event()`写`audit.log`。

Operator HTTP/UI继续复用同一transaction helper，但使用独立operator Audit identity。
不得保留“先写audit.log、再单独写Graph/Audit DB”的旧非原子路径。

## 6. Output contract

成功`ToolOutcome`：

* `status=completed`
* `evidence_refs=[requested evidence_id]`
* `audit_refs=[ioc.promoted_to_graph audit_id]`
* `artifact_refs=[]`
* bounded details：
  * `content_type=ioc_candidate_promotion`
  * `node_id`
  * `node_type=ClueNode`
  * `node_status=candidate`
  * `ioc_type`
  * `ioc_value`
  * `evidence_id`
  * `evidence_id_count`
  * `candidate_only=true`
  * `reputation_checked=false`
  * `confirmed_fact=false`
  * `incident_attribution=false`

Side effects：

```json
{
  "writes_case_db": true,
  "writes_files": true,
  "writes_audit": true,
  "calls_llm": false,
  "executes_command": false
}
```

## 7. Evidence与结论语义

`evidence_refs`证明：

* candidate来自哪个Evidence；
* 该Evidence在promotion时通过完整性Gate。

它不证明：

* IOC是恶意的；
* IOC在其他Evidence或历史窗口出现；
* 某主机感染；
* IOC与本事件存在归因关系；
* 后续Triage/Persistence correlation一定命中。

ClueNode状态必须保持`candidate`。只有后续Evidence-backed Claim/Finding才可以描述
有界观察或归因；promotion本身不得创建confirmed fact。

## 8. Replay与uncertainty

* completed same-ToolCall replay返回original durable ToolOutcome；
* completed replay不重复Graph mutation或Audit；
* pre-validation失败为durable failed/no side effect；
* DB mutation、Audit commit或mirror开始后出现不确定性，必须保持
  `outcome_unknown`；
* `outcome_unknown`撤销MCP session且不得自动重试；
* Operator必须先检查Graph与Audit authority再决定恢复。

不同ToolCall对same candidate的合法promotion允许合并新的Evidence ID，并生成新的
promotion Audit；这不是completed replay。

## 9. Runtime / MCP boundary

canonical order在`evidence_search`后增加：

```text
ioc_candidate_promote
```

目标Runtime boundary：

```text
exact 32 tools
```

单Turn领域step budget保持：

```text
10
```

MCP annotations：

* `readOnlyHint=false`
* `destructiveHint=true`
* `idempotentHint=false`
* `openWorldHint=false`

该`destructiveHint=true`是对Graph/Audit write的保守标记，不表示修改目标主机。

implementation、contracts和source probe完成后，current-facing治理marker必须与
canonical Registry对齐为exact 32；在packaged probe、portable full smoke与strict
manifest完成前，只能声明source/local verified，不得提前声明完整packaged Gate。

## 10. 验收

1. strict input拒绝Case/path/node/edge/properties与unknown IOC type。
2. current-Case valid Evidence candidate promotion成功。
3. missing、cross-Case、tampered、wrong type/value全部pre-mutation fail closed。
4. system secret在mutation前拒绝且不进入Graph/Audit/ToolOutcome。
5. Graph node与Audit在同一transaction提交。
6. same candidate的新Evidence promotion合并Evidence IDs，不重复node。
7. collision node fail closed且不覆盖existing state。
8. completed replay不重复Graph/Audit。
9. completion/mirror uncertainty为`outcome_unknown`且不自动重试。
10. output只有bounded candidate metadata、一个Evidence ref和一个Audit ref。
11. Registry/MCP/pinned/packaged namespace在完成时exact 32，step budget仍为10。
12. focused、backend full、frontend regression、docs governance、portable dedicated
    probe、strict manifest与Secret/artifact hygiene有真实结果。

## 11. 不在完成声明内

本切片不证明：

* IOC reputation或恶意性；
* 自动威胁情报查询；
* 主机感染或事件归因；
* 真实客户Evidence；
* authenticated operator/RBAC；
* physical cross-host；
* code signing、binary readiness或repository public visibility。
