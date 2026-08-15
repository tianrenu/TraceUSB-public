# 48_RUNTIME_CUSTOMER_REQUEST_PACK_GENERATE_TOOL_V1.md：Runtime Customer Request Pack Generate Tool v1

## 1. 决策

新增 exact 第 31 个 model-visible Runtime Tool：

```text
customer_request_pack_generate
```

该 Tool 关闭以下真实主路径断点：

```text
Agent发现Evidence gap
  -> task_create(blocking + structured field_action)
  -> customer_request_pack_generate
  -> Operator/客户补充资料
  -> staged attachment / Evidence import
  -> task_resume(new Evidence)
```

此前 `build_customer_request_pack()`、`save_customer_request_pack_artifact()` 和
operator HTTP API 已存在，但 Codex-derived Runtime 无法调用，操作员必须离开
AI Investigation Console 进入 Notebook 手工生成。该缺口直接破坏“AI 主控、
Human-as-Field-Interface”的默认产品路径，因此本切片不是为了增加 Tool 数量。

## 2. 复用边界

Tool 必须复用：

* `backend/app/services/request_pack.py`
* `traceusb.customer_request_pack.v1|v2`
* `traceusb.field_action.v1` 的 durable ToolCall / Task / Audit authority validation
* `report.request_pack.saved` Audit
* existing `TRACEUSB_HOME/cases/{case_id}/reports/request-packs/` writer

不得建立第二套 Request Pack builder、Task 状态机、Evidence import 或 blocker
recovery 链。

## 3. Input contract

Input 为 strict `EmptyInput`：

```json
{}
```

调用方不得提交：

* `case_id`
* path、filename 或 output directory
* template、Task IDs、Evidence IDs
* question、field action 或自由报告正文
* command、script、PowerShell 或 provider 参数

Case、Run、runtime identity、capability、cwd 与 `TRACEUSB_HOME` 均由服务端绑定。

## 4. Output contract

成功的 `ToolOutcome`：

* `status=completed`
* exact 两个 portable `ArtifactRef`
  * `customer_request_pack_markdown`
  * `customer_request_pack_json`
* exact 一个 existing `report.request_pack.saved` Audit ref
* `evidence_refs=[]`
* bounded details：
  * `content_type=customer_request_pack`
  * `schema_version`
  * `item_count`
  * `structured_field_action_count`
  * `warning_count`
  * `advisory_only=true`
  * `confirmed_fact=false`
  * `creates_evidence=false`
  * `creates_claim=false`
  * `writes_graph=false`
  * `writes_tasks=false`

Artifact 必须位于 current Case 内，返回相对 `TRACEUSB_HOME` 的 path 与真实
SHA256。任一 Artifact 或 Audit authority 缺失时不得把调用记录为 completed。

## 5. Side effects 与证据语义

成功 side effects：

```json
{
  "writes_case_db": false,
  "writes_files": true,
  "writes_audit": true,
  "calls_llm": false,
  "executes_command": false
}
```

Request Pack：

* 是现场资料请求与 workflow instruction；
* 不是 Evidence；
* 不创建 Claim、Graph、Task、Command 或 confirmed fact；
* 不证明 Operator 已执行动作；
* 不证明客户已回复；
* 不允许作为 incident attribution authority。

Tool 自身不自动发送文件，不调用 MiniMax，不自动导入客户回复，不自动恢复
Task。返回材料仍必须经过 staged attachment / Evidence import，`task_resume`
继续要求通过 current-Case Evidence Gate 的新 Evidence。

## 6. Secret boundary

Customer Request Pack 属于报告类 artifact，必须遵守系统 Secret 不出现在 UI、
日志、报告、manifest、归档或文档中的常驻边界。

Builder 在投影 Task/blocker/Field Action 后，对整个 payload 递归应用现有
`redact_system_secrets()` 与 `get_minimax_api_key_values()`。即使 API Key 被误贴
进 blocker、Task title 或 field action，也不得进入返回对象、Markdown、JSON 或
Runtime `ToolOutcome`。

该 redaction 只保护 TraceUSB system secrets，不等于产品已实现默认客户数据脱敏
或通用 DLP。

## 7. Idempotency、replay 与 uncertainty

* 每个新的 durable ToolCall 生成一个新的 Request Pack snapshot。
* exact completed replay 返回原 durable `ToolOutcome`。
* completed replay 不重复写 Markdown/JSON，不重复写 Audit。
* pre-validation 因 non-empty input 失败时不写文件或 Audit。
* writer 已开始后、Artifact authority 检查或 Runtime completion persistence 失败，
  必须记录 `outcome_unknown`。
* `outcome_unknown` 撤销当前 MCP session，不得自动重试；Operator 必须检查 Case
  artifact/Audit 后决定恢复。

## 8. Runtime / MCP boundary

Canonical order 在 `task_transition` 后增加：

```text
customer_request_pack_generate
```

Runtime domain Tool boundary：

```text
exact 31 tools
```

单 Turn 领域 step budget 仍为：

```text
10
```

MCP annotations：

* `readOnlyHint=false`
* `destructiveHint=true`
* `idempotentHint=false`
* `openWorldHint=false`

这里的 `destructiveHint=true` 来自 MCP 对 write Tool 的保守映射，不表示 Tool
会修改主机状态。

## 9. 验收

1. Registry / MCP / pinned Runtime namespace exact 31 且 order 一致。
2. strict EmptyInput 拒绝 caller path、content 与 Case override。
3. structured blocking Task 能生成 v2 Request Pack。
4. 返回 exact Markdown/JSON ArtifactRefs 与真实 hash、portable path。
5. 返回 exact existing Audit ref。
6. `evidence_refs=[]`，Graph/Task/Command/Evidence 不发生变化。
7. system secret 即使误贴进 blocker 也不进入 pack。
8. completed replay 不重复文件或 Audit。
9. post-write/completion failure 为 `outcome_unknown` 且不自动重试。
10. source-home 与 packaged embedded portable dedicated probe 通过。
11. backend full、frontend UI-state/build、docs governance、strict manifest 和
    secret/artifact hygiene 有真实验证结果。

## 10. 不在完成声明内

本切片不证明：

* 客户实际收到或回复 Request Pack；
* 邮件、Teams、Slack 或第三方工单自动发送；
* Operator 身份认证、RBAC 或电子签收；
* 真实客户 Evidence、真实路由器/防火墙操作；
* physical cross-host；
* code signing、binary readiness 或 repository public visibility；
* 默认客户数据脱敏或通用 DLP。
