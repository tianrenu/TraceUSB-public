# TraceUSB Case Dossier Delivery / Continuation UX v1

## 1. 目标

`Case Dossier` 是 AI Investigation Console 的只读交付投影。它把当前 Case
已有的 Mission、Evidence-backed Findings、Runtime Run、Offline Handoff 和
Report/Review authority surface 聚合成一个紧凑、可复核的交付状态；它不是新的
领域权威、Mission 状态表或报告生成器。

操作员打开 Console 后，应能快速回答：

* 当前有哪些 confirmed、advisory、hypothesis 和 blocker；
* 最近一次 Runtime Run 是运行中、已完成、已取消，还是
  `interrupted / outcome_unknown`；
* 最近的 Offline Handoff 是 `ready`、`review_required` 还是 `unavailable`；
* Report / Review 是否已有可引用的 Audit authority；
* 取消、断网或证据缺口后，下一步是人工复核、重新导出还是继续现场调查。

## 2. Frozen scope

新增：

* deterministic `GET /api/cases/{case_id}/dossier`；
* schema `traceusb.case_dossier.v1`；
* Console 双语 `Case Dossier / Delivery` 紧凑交付条。

复用既有 `mission_control.py`、`case_findings.py`、Runtime Run history、
`investigation_handoff.py` 的 authority；Report/Review 只读取已有 Audit
action summary，不扫描目录猜测报告完成，也不生成新的报告。

## 3. Projection contract

Dossier 返回：

* `summary`：confirmed、advisory、hypothesis、blocker 计数及最多 20 个
  bounded Claim/Finding/Evidence/Task/Run refs；
* `latest_run`：`active`、`completed`、`cancelled`、
  `interrupted / outcome_unknown`，取消 race 时的 `completed_race`，以及 Runtime
  结果 authority 无效时的 `authority_degraded`；生命周期 `status=completed` 不得覆盖
  结果不可验证边界。
* `latest_handoff`：最近一项 Handoff 的 artifact status、三态
  `continuation_readiness`、reason codes、next actions 和 opaque refs；
* `report_review`：已有 `report.review.saved` 与 final-draft Audit refs、
  已观察的 variant/action 数量和 authority warning；不宣称 artifact ready；
* `warnings`、`observed_at`、`authority`、`side_effects`。

所有结果永久标记 `advisory=true`、`confirmed_fact=false`。Dossier 是多来源
sequential read，不宣称跨 `case.db`、Runtime projection 与 Handoff 文件的原子
快照；`observed_at` 仅表示本次读取投影时间。

## 4. Safety and authority boundaries

* 必须先验证 current Case；跨 Case、路径越界、tampered Claim/Run/Handoff 或
  authority 不可用时 fail closed 或降级，不从浏览器状态构造结果。
* 只返回 bounded opaque refs、相对路径（若确有必要）；不得返回 raw command、
  stdout/stderr、secret、客户原始 Evidence 或绝对路径。
* `outcome_unknown` 是 blocker，提示人工查看 Run/核验主机；取消不等于主机停止、
  回滚或安全；不提供自动 retry、replay 或 Continue。
* `cancelled` 只能表示 Runtime Run 进入取消终态；`completed_race` 保留已提交
  结果，不把取消请求写成主机状态结论。
* Handoff `ready` 仅表示当前固定接力包可继续使用；`review_required` 仍可下载
  但需要人工复核；`unavailable` 不提供继续入口，建议修复或重新导出。
* Console 必须对 Handoff `reason_codes`、bounded Claim/Evidence/Task/Audit refs 和
  `next_actions` 使用双语本地化交付，不得直接显示 snake_case code；未知 code 才可
  通过显式 unknown 文案保留其 opaque code。
* `side_effects` 的所有值必须为 `false`；不得调用 LLM、执行 Command、写 Case
  DB、写文件、写 Audit 或自动恢复。

## 5. Explicit non-goals

不新增第 43 个 Runtime Tool、Agent Loop、LLM/云端 Provider、Command、数据库
表、持久化 Dossier/Mission 状态、审批 Gate、wizard、Graph authoring、Report
redesign、external `cases_root`、RBAC、code signing 或 physical cross-host
验证。

## 6. Acceptance

* current-Case、deterministic ordering、empty/advisory/blocker、Claim/Run/Handoff
  tamper/cross-Case 与 no-side-effect 测试通过；
* latest Run 覆盖 active、valid completed、cancelled、`outcome_unknown`、
  `completed_race` 和 invalid result `authority_degraded`；
* Handoff 三态及 bounded reason/refs/next action 在中英文 UI 中可见且已本地化；
* Console stale-generation、loading、degraded、empty 状态不串 Case；
* portable smoke、strict manifest、relocation、launcher 和双语 Browser QA
  通过后，才可把本切片写为 local/source/packaged synthetic verified。
