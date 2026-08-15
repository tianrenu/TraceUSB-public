# TraceUSB Review Consumer Projection v1

## 1. 背景与目标

`traceusb.investigation_review.v1` 是本地 Inspector、报告接口和审计记录使用的
Internal Review Artifact。它保留既有 `json_abs_path`、`md_abs_path` 以及
`artifact_refs[*].abs_path` 契约，不能为了下游安全消费而直接修改 producer/API。

本切片增加一个纯函数 read projection：

```text
Internal Review JSON
        ↓  allowlist + current-Case Evidence Gate
Review Consumer Projection v1
        ↓  artifact existence / size / SHA256 revalidation
AI / Verifier / bounded downstream consumer
```

projection 不是新的事实源、数据库状态或 Runtime Tool。它只把 Review 中可供下游
读取的 bounded metadata 重新组织出来，并把无法证明安全的输入 fail closed。

## 2. producer 与 consumer 分层

### Internal Review Artifact

继续使用 `traceusb.investigation_review.v1`，包含现有报告内容、Review summary、
Evidence refs 和诊断路径。现有 `save_investigation_review_artifact()` 返回字段以及
Review API 的绝对路径契约保持不变。

### Review Consumer Projection

输出 schema：`traceusb.investigation_review_consumer.v1`，只允许：

* `case_id`、`review_id`、原 Review schema 版本；
* bounded summary count；
* 每个 artifact 的 `category`、current-Case `rel_path`、bounded `size`、`sha256`、
  已通过 Evidence ID Gate 的 `evidence_ids`、`advisory=true`、`confirmed_fact=false`；
* `traceusb.verified_claim_authority.v1` 的 bounded identity/count；
* 明确的全只读 `side_effects`。

projection 永远不返回 `abs_path`、raw Evidence、`stdout`、`stderr`、`content`、
`body`、`payload`、secret 或跨 Case/traversal path。Internal artifact 中由报告文本
提取但不属于当前 Case durable Evidence 的 advisory ID 不进入 projection；它们会被
丢弃，而不是升级为事实。

## 3. 验证规则

1. Review schema、Case ID、Review ID、summary 和 Claim authority 必须满足固定类型、
   数量和 schema/source 约束。
2. `artifact_refs[*].abs_path` 仅作为 producer 的内部 metadata 接受，永不复制到
   projection；其它绝对路径字段直接拒绝。
3. `rel_path` 必须是 POSIX canonical path、位于
   `cases/<current-case-id>/`，拒绝 `..`、空段、控制字符和 URL 编码的 traversal。
4. Artifact 的 size/SHA256 在 projection 生成后再次通过 `TRACEUSB_HOME` 当前 Case
   解析、文件存在性和实际 bytes 校验；缺失、跨 Case、篡改 hash 或非 regular file
   均 fail closed。
5. Claim authority 的 Evidence IDs 必须属于当前 Case；artifact advisory refs 只保留
   当前 Case ID，未经 Evidence Gate 的文本引用不输出。
6. projection 的所有 side effects 必须为 false；投影和复核不能写 Case DB、Audit、
   Evidence、文件、Command，不能调用 LLM 或执行命令。
7. 每个 artifact ref 必须严格满足 `advisory is True` 且 `confirmed_fact is False`；缺失、
   错误类型、`advisory=false`、`confirmed_fact=true` 或任何冲突组合均 fail closed。该断言
   在 projection 生成阶段和独立 verifier 阶段各执行一次，防止 projection 生成后的内部
   metadata 篡改把 artifact 伪装成 confirmed fact。

## 4. Runtime probe 与负向 fixture

`scripts/check_agent_ioc_conclusion_runtime.py` 在既有 7-step IOC-to-Conclusion
synthetic replay 中：

* 读取已由 Runtime ArtifactRef/hash 校验的 Review JSON；
* 生成并验证 consumer projection；
* 将 projection 的 schema、artifact revalidation 和 read-only 状态纳入最终 pass gate；
* 在 disposable copy 上验证 raw field、secret、cross-Case、cross-Case Evidence、
  traversal、missing artifact、tampered hash，以及 `advisory=false`、`confirmed_fact=true`
  和 projection 后语义篡改十类失败路径。

该 probe 仍保持 exact Runtime Registry=`42`，不新增 Tool、LLM、Command、DB schema
或第二套 Claim authority。

## 5. 明确不做

* 不删除或改写现有 Review producer/API 的绝对路径字段；
* 不把 projection 误当作新的 confirmed fact authority；
* 不做默认脱敏、云端发送策略、RBAC、审批 Gate 或真实客户环境动作；
* 不宣称 live MiniMax、Windows 10 外部主机、真实 SSD/跨物理主机或 public binary
  已验证。

## 6. Definition of Done

* 正常 Review 可生成不含绝对路径/raw/secret 的 projection；
* 正常 Review 的每个 consumer artifact 始终为 `advisory=true`、`confirmed_fact=false`；
* current-Case artifact 的存在性、size、SHA256 和 Evidence refs 可重验；
* producer/API 既有绝对路径测试仍通过；
* raw field、secret、cross-Case、traversal、missing artifact、tampered hash 均
  fail closed；错误或篡改的 advisory/confirmed_fact 语义同样 fail closed；
* synthetic Runtime probe、focused tests、compileall、docs governance、diff check
  和同一 Sol acceptance 有可追溯证据；
* `TASK_PROGRESS.md`、`CURRENT_STATE.md`、`ROADMAP.md` 与 P0/P1 status matrix 同步
  当前状态和未完成边界。
