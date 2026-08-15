# TraceUSB Review Consumer Trust Surface v1

## 1. 目标与边界

Review Consumer Projection v1 已经定义了一个 bounded、advisory-only 的消费契约，
但此前只能由内部 service 或 Runtime synthetic probe 直接调用。Trust Surface v1 把
这个既有 projection 以一个 current-Case、只读 HTTP 入口暴露给 Inspector / AI
Investigation Console 的下游读取方：

```text
report.review.saved Audit
        ↓  current Case / unique identity
Review JSON artifact
        ↓  path + size + SHA256 + strict JSON + schema/Case/Review
current Case Evidence
        ↓  existing projection + verifier
traceusb.investigation_review_consumer.v1 (HTTP 200)
```

本切片不改变 `POST /api/cases/{case_id}/reports/review`，不生成新的 Review、不写入
Case 状态，也不把 HTTP 响应变成第二套事实权威。

## 2. HTTP 契约

新增：

```text
GET /api/cases/{case_id}/reports/review/consumer
```

成功时直接返回既有 `traceusb.investigation_review_consumer.v1` projection，不增加
envelope、raw artifact 或 `verification` 第二套状态：

* `200`：Audit、artifact、Evidence、projection 与 verifier 全部通过；
* `400`：`case_id` 不符合固定 Case ID 语法，响应只含 bounded code `invalid_case_id`；
* `404`：Case 或当前 Case 没有 `report.review.saved` Audit，响应只含
  `review_consumer_not_found`；
* `409`：Audit、重复 identity、路径 containment、文件、大小、SHA256、strict JSON、
  schema、Case、Review ID、Evidence 或 semantic authority 冲突，响应只含
  `review_consumer_conflict`。

任何错误都不得回显绝对路径、Case 数据、Review ID、原始异常、stdout/stderr、secret
或文件内容。

## 3. Read authority loader

读取流程是 deterministic 串行校验，不依赖浏览器状态：

1. 通过 `safe_case_dir()` 验证 current Case；
2. 读取当前 Case 的 `report.review.saved` Audit；历史多个 Review 可以存在，但每个
   `review_id` 与 `json_rel_path` 必须唯一，重复即 `409`；最新一项作为
   当前候选；
3. 仅使用 Audit 中的 `json_rel_path` 和 `json_sha256`，忽略 `json_abs_path` 等诊断字段；
4. 以 `runtime.abs_from_rel()` 解析并复核 `cases/<case_id>/reports/reviews/*.json` 的
   current-Case containment，再以 `safe_case_managed_path()` 拒绝 descendant alias、
   junction、symlink 和 traversal；
5. 检查 regular file、32 MiB bounded size 和实际 SHA256；
6. 以 UTF-8、拒绝重复 JSON key / `NaN` / `Infinity` 的 strict JSON 解析 Review；
7. 检查 `traceusb.investigation_review.v1`、current `case_id` 与 Audit `review_id`；
8. 重新读取 current-Case Evidence IDs，调用已有
   `project_investigation_review_for_consumption()` 与
   `verify_investigation_review_consumer_artifacts()`；
9. 仅返回 verifier 已通过的 bounded projection。

Audit、文件、Evidence 与 projection 任一 authority 不一致时 fail closed；不自动修复、
不重写 hash、不追加 Audit、不生成新文件。

## 4. Response trust boundary

成功响应保持 Projection v1 的字段闭集和语义不变量：

* artifact ref 始终 `advisory=true`、`confirmed_fact=false`；
* Evidence ID 只能来自当前 Case；
* 不返回 `abs_path`、raw、stdout、stderr、content、body、payload、secret 或 traversal；
* `side_effects` 中所有值为 `false`；
* 不调用 LLM、不执行 Command、不修改 Case DB、Audit、Evidence 或文件；
* HTTP 访问不能把 Review 或 artifact 提升为 confirmed fact。

该入口不是 Runtime Tool，不改变 exact Runtime Registry=`42`，不增加 DB schema、
authority、provider、Agent Loop 或 Console UI 状态机。

## 5. 测试与验收

至少覆盖：

* 正常 saved Review 返回 200，响应字段闭集、current Case、advisory-only、无 raw/path/
  secret，且读取前后 Audit / artifact mtime 不变；
* 无 Review / 缺失 Case 返回 bounded 404；
* 重复 Review Audit、跨 Case/path traversal、篡改 bytes/hash、过大/非法/重复-key JSON、
  stale Evidence、schema/Case/Review mismatch 与 semantic flag tamper 返回 bounded 409；
* 无效 Case ID 返回 bounded 400；
* focused backend、Runtime synthetic probe、compileall、docs governance、package
  manifest、portable smoke 与 `git diff --check` 均保留可追溯证据；
* 同一 `luna-sol-strategy` Sol 对设计、实现和负向测试做只读最终验收。

## 6. 明确不做

* 不新增 Console trust strip（待 API contract 稳定后另行设计）；
* 不修改既有 Review producer/API 或 `artifact_refs[*].abs_path` internal contract；
* 不新增 Tool、LLM、Command、DB schema、第二套 Claim authority、审批、RBAC、DLP 或
  默认脱敏；
* 不执行 remote/push/visibility/binary/live MiniMax、真实客户、Windows 10 外部主机、
  真实 SSD 或 physical cross-host 验证。
