# TraceUSB Case Dossier Authority / Handoff Readiness v1

## 1. 目标

把 Case Findings、Report、Graph、Investigation Review 和 Offline Handoff
收敛到同一个 **verified Claim authority**，并把“文件结构可下载”和“案件
是否需要人工复核后再接力”分成两个不混淆的状态。

本切片是 deterministic read/projection hardening：不新增 Runtime Tool、LLM
调用、Windows 命令、Case/Mission 持久化 readiness 状态或新的 Evidence/Claim
写入路径。

## 2. Claim authority contract

所有下游 confirmed Claim 必须来自现有
`verified_claim_projections_for_case()` → `report_confirmed_inputs()` /
`graph_confirmed_inputs()` adapter。`confirmed_claim_authority_summary()` 只
输出 bounded identity refs：

* `verified_claim_ids`
* `evidence_ids`
* `claim_audit_ids`
* `source_tool_call_ids`

Report、Review、Handoff 都保存该 authority summary；Graph 的
`AGN-CLAIM-*` node 和 `AGE-CLAIM-*` edge 在 read surface 上必须与当前 verified
Claim 的 deterministic node/edge shape 完全匹配。read filter 还必须从同一 Case
的 durable `agent.claim.proposed` Audit 精确复核 `run_id`、`proposal_tool_call_id`
与 Claim projection；缺少、跨 Case、重复或篡改的 canonical EvidenceNode 时，关联
Claim node 与 edge 一并 fail closed。过期、篡改、跨 Case 或跨
`TRACEUSB_HOME` 的 Claim-derived Graph projection 只读时 fail closed，不调用
reconcile（避免报告/Review/Handoff 偷写 Graph/Audit）。generic operator Graph
记录仍可保留，但不能借 Evidence ID 晋升为 verified Claim。

## 3. Handoff continuation readiness

既有 artifact `status` 保留，继续表示目录、固定成员、Manifest、Audit 和路径
校验状态。新增 `continuation_readiness`：

* `ready`：artifact 结构有效，固定外层 ZIP、嵌套 Case Archive 和 open snapshot
  已在列表读取时完成完整 SHA256/identity 校验，并且没有需要人工复核的
  blocker/hypothesis/advisory/evidence-gap。
* `review_required`：包可下载，但存在未确认 Claim、advisory Finding、开放
  hypothesis/blocker、snapshot warning、历史截断或其他需要操作员复核的项目。
  这不是失败，也不是 confirmed finding。
* `unavailable`：旧 artifact `status` 非 ready、snapshot 身份/完整性无法验证或
  关键组件缺失；下载/恢复按钮必须禁用，建议重新导出或修复来源。

`continuation_readiness` 只返回排序、去重、最多 20 项的 `reason_codes`、
`claim_refs`、`evidence_refs`、`task_refs`、`audit_refs` 与 `next_actions`，
不返回 Raw Evidence、命令输出或绝对路径。`advisory=true`、
`confirmed_fact=false` 永久固定。

Handoff open snapshot v2 增加 bounded `advisory_findings` 和 Claim authority
summary；它们在导出时冻结，不能由另一台机器读取当前 Case 后实时反推历史
handoff。完整同版本 authority 仍是嵌套 Case Archive。

## 4. 不变量与边界

* 物理 SSD / 不同物理 Windows 主机 cross-host 不属于本切片 Gate；用户在产品
  完成后自行试用。
* local/VM/packaged synthetic 证据不得写成真实客户或外部主机验证。
* 不修改 exact Runtime Registry（保持 42），不新增第 43 个 Tool。
* readiness 是工作流建议，不是案件事实、恶意性、感染或 incident attribution
  结论。

## 5. 验收

* semantic confirmed、legacy confirmed、hypothesis、tampered/cross-home Claim
  的 Report/Review/Findings/Handoff confirmed Claim IDs 可复核一致。
* stale Claim Graph node/edge 不再进入 Report/Review/Handoff confirmed surface；
  generic Evidence-backed Graph records不受影响。
* valid/no-blocker、advisory/hypothesis、blocker/evidence-gap、缺失/篡改 ZIP
  分别得到 `ready`、`review_required` 或 `unavailable`，且 list/download/restore
  既有行为不被破坏。
* 双语 UI 显示三态、原因、bounded refs 和下一人工动作；`review_required` 可
  下载，`unavailable` 禁止下载。
