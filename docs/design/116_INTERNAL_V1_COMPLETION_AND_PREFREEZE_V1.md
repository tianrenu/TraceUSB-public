# Internal V1 Completion and Pre-Freeze Governance v1

<!-- traceusb:internal_v1_completion status=functional_complete phase=pre_freeze exact_tools=42 -->

## 1. 里程碑裁决

TraceUSB 进入 **Internal First-Version Functional Complete / Pre-Freeze Stabilization**。

该裁决只表示第一版内部功能闭环已经形成、开放式功能扩张已冻结，下一阶段默认只接受缺陷修复、可靠性收敛、治理一致性和有明确现场证据的必要变更。它不是 public release、release freeze、真实客户验收或公开 Windows binary 完成声明：

```text
release_freeze=false
tag_created=false
public_release=false
```

## 2. Internal v1 must-have 与完成证据

第一版 must-have 按已确认产品终点固定为：

```text
Evidence intake / collection
  -> AI Investigation Console and deterministic Tools
  -> Evidence-backed Claim / Finding
  -> Review, Report and Response Guidance
  -> Offline Investigation Handoff
```

当前完成依据：

1. current-Case Evidence、Evidence ID、hash、portable path、Audit 与 single-writer authority 已贯穿采集、导入、分析、Claim、Review、Report 和 handoff。
2. 默认 AI Investigation Console 已接入正式 Codex-derived Runtime；既有 inspector/viewer/settings 保留，中文/英文 UI 与可展开技术细节已验证。
3. Runtime Registry 为 **exact 42**，覆盖案件状态、Evidence、Task、Claim、Graph、Report、Timeline、Traceability、Windows Command，以及 PCAP、EVTX、DNS、PE、Archive、OCR、Registry、YARA-X 和 Windows 主机采集等第一版核心能力。
4. Confirmed Claim 仍必须经过 Evidence Gate；advisory、zero-hit、parser status、candidate、match 与 collection success 不得升级为 incident attribution。
5. DOCX/PDF/Markdown 报告、Evidence-linked Response Guidance、Case Dossier、Evidence Bundle 与 Offline Investigation Handoff 已形成可复核交付闭环。
6. 最新 Windows Authentication v5 focused=`303 passed / 1 warning`，backend full=`2728 passed / 3 skipped / 1 warning`，frontend=`163 + 4 passed`，fresh package strict manifest=`5145/0/0/0`，portable full smoke=`exit 0`。
7. 本治理切片 focused=`19 passed`，backend full=`2733 passed / 3 skipped / 1 warning`，compileall、docs governance与`git diff --check`通过；Frontend/Runtime未改动，不重复生成portable证据。

权威逐项证据仍以 `docs/design/22_P0_STATUS_MATRIX.md` 为准；本文件不复制或替代测试 artifact。

## 3. v1 frozen boundary

```text
runtime_tool_boundary=exact_42_frozen
tool_43_plus=post_v1_evidence_triggered
windows_event_v6_plus=post_v1_evidence_triggered
analysis_expansion=post_v1_evidence_triggered
```

第43个 Tool、新的 Windows Event schema 或新 analyzer 不再是开放式 backlog。只有新的现场闭环缺口能够说明现有42个 Tool无法完成第一版目标时，才可另写小切片设计、验收条件和回滚边界；“更全”“可能有用”或版本连续增长本身不是触发证据。

该冻结不阻止：

- 修复 P0/P1 回归、安全边界或数据一致性缺陷；
- 改善现有 Tool 的真实性、bounded Coverage、portable reliability 或 operator可理解性；
- 完成 pre-freeze reliability disposition；
- 用户明确批准的外部发布准备。

## 4. MiniMax 与 production `REJECT` 的准确语义

仓库已有多次 live MiniMax 单 Tool、read-to-Review、Task lifecycle、staged import、Graph commit 和 bundle Tool 的成功证据；因此不能把默认 Agent 主路径写成整体不可用。

当前 production `REJECT` 精确指 `SerialReadBatchPolicy.REJECT`：当 provider 在同一个 message 中返回第二个 read ToolCall 时，默认 Gateway 继续 fail closed，`serial_read_batch_v1` 没有正式启用。它不关闭单 Tool Turn，也不否定历史 live 闭环证据。

设计105只执行了**一次** Findings-first diagnostics-aware live candidate。`105` 是设计文档编号；ROADMAP private-history audit 中的 `105 manual` 是另一项人工复核计数，二者都不是“105次live失败”。该唯一 candidate 在 `claim_propose(outcome_unknown)` 后以 transport/finalizer不一致结束，`root_cause=undetermined_from_bounded_v1`，semantic evaluator 未进入。

因此当前处置是：

```text
SerialReadBatchPolicy.REJECT=known_safe_default
findings_first_live_semantic_quality=not_proven_by_latest_candidate
automatic_retry=false
internal_v1_functional_completion_blocked=false
pre_freeze_reliability_follow_up=evidence_triggered
```

原因是第一版已有单 Tool live path、历史多步闭环、deterministic local/package path和 Offline Investigation Handoff；最新 candidate limitation必须如实保留，但不应被误写为整个产品或全部 live MiniMax 不可用。不得用 synthetic provider替换MiniMax作为产品默认值，也不得无证据 retry、放宽 finalizer或启用serial batch。

## 5. Known limitations

| Limitation | 当前处置 |
|---|---|
| 同一 provider message 的第二个 read ToolCall | `SerialReadBatchPolicy.REJECT` fail closed；candidate implementation保持 dormant，后续只由新证据触发。 |
| 最新 Findings-first live candidate 未进入 semantic evaluator | 保留 `undetermined_from_bounded_v1` 与 `outcome_unknown`；不自动 retry，不宣称通用语义质量通过。 |
| Windows Authentication v5 | 只形成 bounded advisory failure burst / failure-then-success candidates；不形成 session、credential compromise、account takeover、maliciousness 或 attribution。 |
| 真实客户 Evidence / Security EVTX | 未验证；内部 synthetic/fixture completion不替代客户现场证据。 |
| physical cross-host | checklist已就绪，等待用户提供不同物理Windows主机与真实介质。 |
| public release trust | source-only public identity、Human Ledger、visibility与remote CI已完成；code signing/public binary仍未完成。 |

## 6. External 与 post-v1 Gates

下列状态不得阻塞 internal functional completion，也不得被写成已经完成：

```text
physical_cross_host=external_pending
real_customer_evidence=external_pending
github_visibility=source_public_complete
publication_identity=complete
human_ledger=complete
source_remote_ci=complete
code_signing=post_v1
public_binary=post_v1
multi_provider=post_v1
case_encryption_rbac_default_redaction=post_v1_productization
```

真实 SSD / physical cross-host 按 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md` 执行。GitHub source-only已按clean-history、identity、Human Ledger、visibility与remote CI checklist完成；后续binary、Release、tag和code signing仍需独立Gate与明确授权。

## 7. Pre-freeze 退出条件

进入更严格的 release freeze 前，必须重新形成一个明确、可立即验证的工程决策，而不是使用任意等待天数：

1. 当前 checkout clean，focused docs governance、相关 regression、manifest/portable evidence无回归；
2. known limitations、external gates与latest completed slice在CURRENT_STATE/ROADMAP/Status Matrix一致；
3. exact 42 marker与源码 Registry一致，开放式 expansion保持frozen；
4. 没有未处置的P0/P1回归或伪造完成声明；
5. source-only publication已完成；是否创建tag、发布binary或启用新的外部动作，必须获得用户单独明确授权。

本文件本身只完成 internal completion/pre-freeze治理，不执行tag、push、provider调用、Runtime改动或外部验证。
