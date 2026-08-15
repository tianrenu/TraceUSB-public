# 12_SECURITY_AND_COMPLIANCE.md：安全、合规、审计与证据保全

## 1. 当前阶段策略

Initial Full-Access Prototype 阶段不默认做数据脱敏、不默认限制命令执行、不默认关闭云端 LLM。

本阶段保留审计、证据保全、哈希和案件记录，因为这些能力直接服务于溯源、复盘和报告生成，而不是为了限制原型能力。

## 2. 授权信息

每个案件应尽量记录授权背景。

授权信息包括：

* 客户名称
* 授权人
* 操作人
* 目标主机
* 目标系统版本
* 允许处理的日志
* 是否以管理员权限运行
* 是否使用 MiniMax 云端 LLM

初始原型不因字段缺失阻断执行，但应在 UI 中提示信息不完整。

## 3. 审计日志

每个动作必须记录：

* action_id
* case_id
* user
* time
* target
* action_type
* command_id
* playbook_id
* input
* output
* result
* evidence_id
* exit_code
* stdout_path
* stderr_path

## 4. 证据保全

每份证据必须：

* 保存原始文件
* 生成 SHA256
* 记录导入时间
* 记录采集来源
* 记录采集工具版本
* 记录解析结果
* 记录是否由命令执行产生
* 记录关联 command_id 或 task_id

## 5. 敏感信息处理

初始原型阶段：

* 不默认脱敏。
* 不隐藏账号、手机号、邮箱、Token、Cookie、私钥、数据库连接串等字段。
* 不因存在敏感字段而阻断导入、分析、展示或报告生成。
* 后续产品化阶段再加入敏感字段识别、展示遮罩、报告脱敏和云端发送策略。

## 6. MiniMax 云端模型

P0 允许使用 MiniMax 云端 LLM。

实现要求：

* 优先从系统环境变量 `MiniMax_API_KEY` 读取 API Key。
* 系统环境变量不存在时，可读取 `config/local.env` 作为便携兜底。
* 不在代码、日志或报告中输出 API Key。
* 使用 `https://api.minimaxi.com/anthropic` 作为 Anthropic-compatible base URL。
* 默认模型为 `MiniMax-M3`。

## 7. 本模块验收标准

1. 系统可以在授权信息不完整时继续执行原型验证。
2. 所有动作都有审计日志。
3. 所有证据都有 SHA256。
4. UI 可以展示未脱敏原始日志、命令和输出。
5. 云端 MiniMax 可用时，AI 能完成案件分析和下一步建议。
6. MiniMax API Key 不会被写入仓库文件。
7. 系统必须能导出完整审计日志。
8. UI 只显示 MiniMax 配置状态，不显示 API Key 明文。

## 8. P0 实现补充：Audit Log Export

P0 提供 `POST /api/cases/{case_id}/exports/audit-log`，将当前案件已落盘的 audit events 以 JSON 和 Markdown 两种 artifact 导出。

导出目录：

* `cases/<case_id>/exports/audit/`

行为：

1. 先从 `case.db` 快照读取当前 audit events。
2. 基于该快照写入 JSON 和 Markdown 文件。
3. 计算两个导出文件自身的 SHA256。
4. 最后写入 `audit.export.saved` audit。

该导出内容不包含本次 `audit.export.saved` 自己，避免自指和 count 不稳定。

约束：

* 不调用 MiniMax 或其他 LLM。
* 不过滤、不脱敏、不裁剪 audit details。
* 不做跨案件汇总。
* 不提供时间范围或 action_type 过滤。
* 返回当前运行时绝对路径和相对 `TRACEUSB_HOME` 路径。
* 不得返回 `MiniMax_API_KEY` 明文。

## 9. P1 实现补充：Case Evidence Bundle Hygiene Gate

Case Evidence Bundle Export 在写入 bundle artifact 和 audit 前必须执行 credential hygiene gate。

拒绝打包：

* 候选文件不在当前 `cases/<case_id>/` 下。
* 候选路径包含 `config/` 路径段、明确配置文件名、`.env`、`local.env`、`secret`、`token`、`password`、`passwd`、`private-key`、`apikey`、`api_key` 等凭据型名称。合法取证步骤或文件名中的业务词，例如 Quick Triage 的 `network-config.evidence.json`，不得被误判为系统配置路径。
* 候选复制文件内容命中明显 secret assignment，例如 `MiniMax_API_KEY=...`、`api_key: ...`、`password=...`、`token=...`。
* 候选 rel_path 是绝对路径、盘符路径、UNC 路径或路径遍历。

该 gate 失败时返回 400，不写 bundle 文件，不写 `export.bundle.saved` audit。该 gate 不是默认脱敏，也不阻断 Evidence 导入、展示、分析或报告生成；它只防止交付包误包含系统凭据和配置。

## 10. Runtime Bundle pre-write boundary

`case_evidence_bundle_generate` 在 API 既有 hygiene gate 之上增加 Runtime-only bounded export policy：

* copied candidate bytes 最大 `48 MiB`
* copied + manifest-only item count 最大 `1000`
* manifest JSON + Markdown UTF-8 bytes 最大 `8 MiB`

三项检查均必须在创建 bundle directory、复制文件、写 manifest、写 ZIP 或写 Audit 前完成。越界和 credential hygiene rejection 返回 bounded reason code、actual/limit（适用时）和 `SideEffects()`，不得携带 host path、artifact contents 或 secret，且不撤销仍可继续调查的 MCP session。

其它执行异常不能证明是否已发生写入，必须进入 durable `outcome_unknown` 并撤销当前 session；exact replay不得重新执行 handler。该规则是 fail-closed side-effect boundary，不是自动回滚或 mirror repair。

## 11. Bundle History read / download authority

Case Evidence Bundle History v1 使用 current Case 内唯一 `export.bundle.saved` Audit 作为正式下载 authority：

* caller 只能提交 closed artifact enum，不能提交 path、hash、Case root 或 filename；
* bundle ID 必须是 bundle root 的 direct child，symlink / junction / reparse alias fail closed；
* Audit 中的 Case、bundle ID、三个 relative paths、SHA256 与 counts 必须匹配 snapshot metadata；
* download 在发送 bytes 前重新计算目标 artifact SHA256，不匹配返回 conflict；
* list 不重复 hash 全部 ZIP，因此 `ready` 仍以 `download_verifies_sha256=true` 明确最终完整性 Gate 在下载时执行；
* list response 不含 absolute host paths、manifest items、Raw Evidence 内容或 credential value。

List、manifest preview 与 download 均不得写 Audit、Graph、Task、Evidence、Command、Claim 或 confirmed fact。该只读边界不替代全系统 handle-level verified streaming；`FileResponse` hash 后 reopen 的跨系统 TOCTOU hardening保留为独立后续工作。

## 12. Commercial high-risk action policy 5A

`TRACEUSB_ACTION_POLICY_PROFILE` 是闭集：

```text
prototype_full_access
commercial_5a
```

缺省仍为 `prototype_full_access`。显式 `commercial_5a` 下，中央 Command process
Gate 对所有 model/operator-controlled Windows command 做 fail-closed 分类：
`auto_collect` 可执行，`state_change` / `critical` 必须绑定当前 Case 的 target、
purpose 和至少一个 Evidence / Task ref，并取得 exact one-action / one-use approval。
凭据使用、横向移动、主机隔离、进程终止、破坏性写入、可用性影响和安全控制变更
属于 critical categories。

Action Approval 使用独立 V5 authority，不复用 conversational Confirmation。action
digest 绑定 profile/version、source type/ref、exact command bytes、shell、timeout、
resolved cwd、target、purpose 和 canonical Evidence / Task refs。approved 记录仅在
服务端时间 30 分钟内有效；`BEGIN IMMEDIATE` one-time consume 必须发生在 process
创建前。request、resolve、consume、result 分别写：

```text
policy.action.requested
policy.action.resolved
policy.action.consumed
policy.action.result_recorded
```

pending/rejected/expired/consumed/mismatch/orphan/tamper、SQLite busy、consume Audit
mirror failure均禁止创建 process。consume 后或 result Audit 不确定时返回
non-retryable `outcome_unknown`，不得复用 approval。`operator_label` 只是
self-declared local label，不是认证身份、签名、RBAC 或双人审批。

验证仅覆盖本机 synthetic / packaged portable，其中真实 process-kill 只终止
probe-owned synthetic child。该 Gate 不证明真实客户主机、credential vault、默认
脱敏、code signing、tamper-resistant enforcement 或 Internet-exposed service
hardening。

---
