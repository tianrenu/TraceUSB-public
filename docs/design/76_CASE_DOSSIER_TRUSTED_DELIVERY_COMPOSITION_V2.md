# 76_CASE_DOSSIER_TRUSTED_DELIVERY_COMPOSITION_V2：案件可信交付就绪度组合 v2

状态：`done — local/source/packaged synthetic；Sol acceptance=PASS`

## 1. 目标

Case Dossier v1 已经把 Mission、Findings、Runtime Run、Handoff 和报告 Audit 汇总到
Console，但其中的 Report/Review 只表示“曾保存过 Audit”，不等于当前文件、Claim
authority 和接力包仍然可交付。本切片只组合已有只读 trust loader，形成
`Delivery Readiness / 交付就绪度`，让操作员和现有 Agent 都能回答：

* 当前调查是否有未核验的 Run、blocker 或 advisory finding；
* Review、Markdown/DOCX/PDF 报告和 Response Guidance 是否仍通过当前 authority；
* 最新 Handoff 是否包含选中的 Review/Report 文件及其 exact path/hash；
* 下一步应由现有 Agent Tool 继续生成 artifact，还是由操作员复核/重新导出。

`ready` 只表示当前 bounded artifact 可以继续交付，不表示调查完备、案件关闭、客户
接受、数字签名或事实确认。

## 2. 不变量与非目标

* 不新增 Runtime Tool、LLM/provider、Command、DB 表、Claim authority 或第二套事实源；
  Runtime Registry 继续 exact `42`，`notebook_summary` 只扩展已有 ToolOutcome details。
* 不持久化 `case_closed`、客户接受、人工批准或 Delivery 状态；v2 是 sequential read、
  advisory projection，所有 side effects 为 `false`。
* 不自动串行调用 Tool，不做 UI macro、wizard、审批、签名、加密、自动外发或 Handoff
  restore/merge；Handoff export 仍是 operator-facing 本地操作。
* 不扫描目录猜测报告；Review 只能使用既有 `report.review.saved` Audit，报告只能使用
  `final_report_delivery` Audit-first loader，Handoff 只能使用既有 manifest/Audit 验证。
* 不返回 absolute path、raw Evidence、stdout/stderr、secret 或任意未 allowlist 字段；
  portable `rel_path`、hash、bounded refs 可以返回。
* 不把 `ready` 写成 confirmed fact，也不把 physical cross-host、live MiniMax 或真实
  客户环境验证扩大为本地 synthetic 证据。

## 3. Schema 与 API

* Dossier schema：`traceusb.case_dossier.v2`。
* Delivery schema：`traceusb.case_dossier.delivery_readiness.v2`。
* 既有 `GET /api/cases/{case_id}/dossier` 返回 v2；为旧 inspector 保留
  `GET /api/cases/{case_id}/dossier/v1`，两者均只读且不写 Audit。

v2 在 v1 bounded projection 上增加：

```json
{
  "delivery_readiness": {
    "schema_version": "traceusb.case_dossier.delivery_readiness.v2",
    "status": "ready | review_required | unavailable",
    "stages": [
      {
        "stage_id": "run | review | report | response_guidance | handoff",
        "status": "ready | review_required | unavailable",
        "reason_codes": ["closed_code"],
        "next_actions": [
          {"action_code": "closed_action", "owner": "agent_existing_tool | operator"}
        ],
        "refs": {},
        "authority": "bounded authority name",
        "advisory": true,
        "confirmed_fact": false
      }
    ],
    "reason_codes": [],
    "next_actions": [],
    "authority": "sequential_read_existing_trust_loaders",
    "advisory": true,
    "confirmed_fact": false,
    "side_effects": {
      "writes_case_db": false,
      "writes_files": false,
      "writes_audit": false,
      "calls_llm": false,
      "executes_commands": false
    }
  }
}
```

所有 `reason_codes`、`action_code` 和 `owner` 使用封闭集合；未知上游状态只能降级，不能
透传自由文本。

## 4. Truth table

### 4.1 Stage rules

| Stage | `ready` | `review_required` | `unavailable` |
|---|---|---|---|
| Run | 无 active/outcome_unknown/authority_degraded；无 Run 也不阻断 | cancelled、completed_race 或需要人工确认 | 读取 Run authority 失败 |
| Review | `read_investigation_review_for_consumption()` 成功 | 结构可读但下游 advisory/manual review | 缺失 Audit、跨 Case、文件/hash/schema 冲突 |
| Report | 至少一个 current-authority `verified` 的 `full` DOCX/PDF | 仅有 stale/conflict/legacy 或只有 Markdown，需要现有 Report Tool | 没有任何 Report Audit 或 loader 不可用 |
| Response Guidance | status=`ready` | status=`review_required` 或存在 manual review | loader 异常/不可读 |
| Handoff | `ready` 且嵌套 Case Archive 包含选中的 Review/Report `rel_path+sha256` | ready 但旧于/缺少当前 artifact、integrity deferred | Handoff 缺失、manifest/Audit/ZIP/hash 无法验证 |

### 4.2 Overall rules

* 任一 stage=`unavailable` → overall=`unavailable`。
* 无 unavailable 但任一 stage=`review_required`，或当前 Case 存在 blocker、hypothesis、
  advisory finding → overall=`review_required`。
* 只有所有必需 stage=`ready` 且没有上述人工复核项时 → overall=`ready`。
* 空 Case、没有 Review/Report/Handoff 时必须是 `unavailable`，不能显示绿色 ready。

### 4.3 Closed action catalog

* `investigation_review_generate` / `final_report_draft_generate` / `final_report_export`：
  `owner=agent_existing_tool`，仅表示可由现有 Tool 继续推进，不自动调用。
* `export_investigation_handoff` / `operator_review_delivery` / `resolve_run_uncertainty`：
  `owner=operator`，需要现场人员决定或执行。

## 5. Handoff exact artifact check

当 Review 和 Report stage 已有候选 artifact 时，组合器通过既有 Handoff download resolver
验证外层 ZIP 与 Audit/hash，再只读读取嵌套 Case Archive `manifest.json`。比较 manifest
中的 `home_rel_path + sha256` 与选中的 Review/Report refs；缺失、过期、篡改或路径不匹配
均降为 `review_required`，并给出 `export_investigation_handoff`。不扫描其他目录、不读取
Raw Evidence 内容、不改变 Case Archive。

## 6. Notebook / Agent boundary

现有 `notebook_summary` ToolOutcome 的 bounded model-visible details 增加
`delivery_readiness`，只保留 status、stage IDs/status、closed reason/action/ref 和
authority；不返回 report body、raw command、absolute path、secret。Agent 只能据此继续
调用现有 Review/Report Tool；不会自动触发 Handoff export，也不会产生新的 Runtime
definition 或 ToolCall 类型。

## 7. UI 体验

AI Investigation Console 的现有 Dossier Delivery strip 增加单一“Delivery Readiness /
交付就绪度”主状态、阶段卡片和下一步 owner。默认中文、完整 English；loading、empty、
degraded、conflict、Case switch generation guard 和 1280x720/390x844 无横向溢出必须覆盖。
不得显示 `Case Closed` 或暗示客户接受；`ready` 文案应明确为“可交付/可继续接力”。

## 8. 验收证据

* focused truth-table：Review/Report/Handoff missing、stale、conflict、tamper、duplicate、
  cross-Case/path/secret/raw、active/outcome_unknown/authority-degraded Run、blocker/hypothesis。
* API GET 前后 case.db、audit.log、Case 文件树完全不变；Runtime notebook call 仅有既有
  ToolCall envelope，领域 side effects 全 false。
* exact42/static guard、Evidence Gate、single-writer 不变；IOC Golden → Review → full
  DOCX/PDF → Handoff 为 ready；任何 authority 篡改立即降级且无 stale green。
* UI-state/build、zh-CN/en-US、1280x720/390x844、Case switch generation guard；fresh
  backend、portable smoke、Agent Runtime、strict manifest 与同一 Sol 只读验收通过。

## 9. 实现与当前证据

已实现：

* `backend/app/services/case_delivery_readiness.py`：只读组合既有 Run、Review、Final
  Report、Response Guidance 与 Handoff trust loader；不拥有新的 authority 或持久化状态。
* `GET /api/cases/{case_id}/dossier` 返回 `traceusb.case_dossier.v2`；旧
  `GET /api/cases/{case_id}/dossier/v1` 保留 v1 bounded projection 兼容路径。
* `notebook_summary` 增加 bounded `delivery_readiness` model-visible details；所有
  stage 与顶层 `confirmed_fact` 固定为 `false`，未知/篡改输入 fail closed。
* AI Investigation Console 增加双语 Delivery Readiness 面板、阶段状态、封闭 action owner
  和不可用/复核提示；`ready` 文案只表示“可交付/可继续接力”。
* Portable smoke、负向测试覆盖 Run authority、当前报告缺失、path/raw/secret metadata
  注入、Handoff manifest 缺少当前 artifact、exact42 与 no-side-effect 边界。

最终 evidence 目录为 `build/release-hardening/case-dossier-v2-20260804/`。fresh file-sharded
backend=`2302 passed / 3 skipped / 0 failed / 0 error`，focused remediation=`70 passed / 1
warning`，frontend UI-state=`150 passed`；TypeScript/Vite build、bundle、compileall、docs
governance 与 `git diff --check` 均通过。clean embedded package 的 portable smoke=`exit 0`、
Agent Runtime smoke=`pass`，strict manifest=`5067 files / 0 missing / 0 mismatch / 0
unexpected`；fresh Browser QA 覆盖 zh-CN/en-US、1280x720/390x844、ready/review_required/
unavailable、Case switch generation guard、action owner、无横向溢出和 console error/warn=`0/0`。
同一 Sol 最终验收=`PASS`，无 P0/P1 runtime blocker。证据仅支持 local/source/packaged
synthetic；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical
cross-host、code signing、public binary 或 remote/push/visibility。`ready` 不是案件关闭、
客户接受、数字签名或事实确认。
