# 87_CASE_DELIVERY_WORKSPACE_V1.md：案件交付工作区 v1

## 1. 目标

`Case Delivery Workspace v1` 把已有的 `Case Dossier`、Investigation Review、Final
Report、Evidence-linked Response Guidance、Investigation Handoff 和 Integrity Download
收敛为一个可操作的交付面。它解决的是“材料已经存在，但现场工程师不知道先做什么、如何确认
交付是否可信”的体验问题，不新增调查领域能力。

默认入口仍然是 AI Investigation Console；本工作区是 `ai-progress` inspector 的升级，
用于在 AI 对话完成一轮调查后复核和交付，不把复杂交付面板塞回对话首屏。

## 2. 复用的既有 authority

| 阶段 | 读取或动作 | 权威来源 |
| --- | --- | --- |
| Runtime Run | 只读 dossier | `GET /api/cases/{case_id}/dossier` |
| Investigation Review | 显式生成，随后由 consumer 复核 | `POST /api/cases/{case_id}/reports/review`、`GET .../reports/review/consumer` |
| Final Report | 显式生成 Markdown/DOCX/PDF，随后由 delivery consumer 复核 | 既有 `final-draft` 与 `final-delivery` API |
| Response Guidance | 只读 advisory | `GET /api/cases/{case_id}/response-guidance` |
| Offline Handoff | 显式点击并再次确认后生成；下载需现有完整性 Gate | 既有 Handoff API |

前端不得根据按钮成功、浏览器状态或旧响应自行制造 `verified`、Claim、Evidence 或
`confirmed_fact`。只有已有 consumer 返回的 authority 才能显示“可交付”。

## 3. 状态和交互

* Dossier 状态只有 `ready`、`review_required`、`unavailable`；未知值降级为
  `unavailable`，不显示绿色。
* 五个阶段按 Runtime Run → Review → Report → Response Guidance → Handoff 展示。
  每个阶段显示状态、下一步和最少必要 refs；绝对路径、secret、raw command 不展示。
* 顶部只突出一个由后端 `next_actions` 给出的首要动作；不提供“一键全部生成”。
  每个生成或导出动作都必须由操作员单独点击，Handoff 仍需二次确认。
* `final_report_export` 只把操作员带到 DOCX/PDF 选择，不默选格式或静默导出。
* `operator_review_delivery` 与 `resolve_run_uncertainty` 是人工动作提示，不由前端
  自动修改案件状态或伪造完成。
* Case 切换会清除本地结果、取消旧请求的 UI 提交资格；响应中的 `case_id` 不匹配时
  fail closed。刷新失败保留错误状态，不回退到旧 Case 的绿色结果。
* `advisory=true`、`confirmed_fact=false` 和“处置建议未执行”在交付面持续可见。

## 4. 不在本切片范围

不新增 Backend API、SQLite schema、Runtime Tool、Audit authority、报告 writer、审批
Gate 或新一套导入器；不启用 serial-read batch；不修改 `TraceUSB` 默认
`prototype_full_access`、Registry exact 42 或 `SerialReadBatchPolicy.REJECT`。

## 5. 验收证据

必须完成 source UI tests、TypeScript/Vite build、bundle check，并在 packaged synthetic
fixture 中验证 zh-CN/en-US、空/加载/ready/review_required/unavailable、Case 切换和
Handoff 二次确认状态。Browser QA 只能证明当前 synthetic/packaged 界面，不代表真实客户、
Windows 10 外部主机、SSD 跨主机、签名或 GitHub 发布完成。

## 6. Remediation closeout（2026-08-09；Sol targeted PASS）

上一轮 acceptance 指出的 P1 已在前端实现：Case-bound progress/response fencing、同一 Case
Handoff 成功后的中央 Dossier/Trust refresh，以及 Dossier/Run authority 未知或 Run history
unavailable/degraded 时的 fail-closed Handoff Gate。Gate 同时要求顶层 authority、唯一 Run
stage authority/reason 与 latest Run authority 一致；`openExportRequest` token 在 disabled
时立即消费，不在 authority 恢复后重放。该 remediation 不新增 API、schema、Runtime Tool、
Audit authority、writer 或审批 Gate。

验证入口：`frontend` case-fencing=`4 passed`、UI-state=`162 passed`、Vite/TypeScript
build/bundle、backend Case Delivery focused=`30 passed / 1 warning`、compileall、docs governance、
`git diff --check`；packaged synthetic `dist/TraceUSB-case-delivery-remediation-v3` 的 component
verifier=`pass`、portable smoke=`exit 0`、strict manifest=`5089/0/0/0`，Browser QA 见
`build/release-hardening/case-delivery-remediation-v3/browser-qa.json`。同一 Sol lineage 的唯一
定向 `remediation_check`=`PASS`（P0/P1/P2/P3=`0/0/0/0`）；所有证据仍不代表 live
MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、签名或 GitHub 发布。
