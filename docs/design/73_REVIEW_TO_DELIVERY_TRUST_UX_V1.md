# Review-to-Delivery Trust UX v1

状态：2026-08-04 `done`（local/source/packaged synthetic；final Sol acceptance pending）

## 1. 目标

让现场操作员在 Report、Case Dossier 或 Investigation Handoff 交付前，明确区分：

1. Review 是否曾被保存；
2. 当前 Review JSON、artifact metadata 与 Evidence authority 是否仍可复核；
3. 是否仍需人工内容审查；
4. authority 冲突时为什么不能把它当作可信交付输入。

当前后端 `GET /api/cases/{case_id}/reports/review/consumer` 已提供
`traceusb.investigation_review_consumer.v1`。本切片只把该只读 projection 接入 Console，
不重新实现 Review producer，也不新增第二套 authority。

## 2. 架构决策

* Frontend 直接复用现有 Consumer API；不让 Backend 通过 loopback HTTP 调自己。
* 不新增 Runtime Tool、Command、LLM/provider、DB schema、Audit 或持久化审批状态。
* Consumer 校验只在 Case 首次进入、操作员显式刷新、Review 生成完成后单次执行；禁止接入
  Runtime polling 或 Dossier 高频刷新。
* Dossier 的 `report_review` 仍表示“观察到 Review/Audit 曾保存”；Trust UX 的
  `verified` 只表示本次 Consumer authority 复核通过；二者不能互相替代。
* Case 切换立即清空旧 Trust 数据；请求 generation/取消逻辑阻止旧 Case 响应覆盖新 Case。
* `409 review_consumer_conflict` 必须保持冲突语义，不能降级为 `404`、空状态或旧的绿色
  verified。

## 3. UI 状态与边界

状态固定为：

* `loading`：正在读取当前 Case 的 Consumer projection；
* `verified`：当前 authority、hash、Evidence 和 bounded metadata 复核通过；
* `not_found`：尚未生成 Review（HTTP 404）；
* `conflict`：Audit、bytes、schema、Case、Evidence 或 artifact integrity 冲突（HTTP 409）；
* `error`：网络或未分类 HTTP 错误；
* `stale`：刷新失败但屏幕上曾有旧 verified projection，只能明确标 stale，不能继续称为
  verified。

中文默认文案示例：`Review 完整性已复核`、`尚未生成 Review`、`Review authority 冲突`、
`仍需人工复核`；英文目录必须提供等价文案。所有显示字段保持 bounded：`review_id`、
summary counts、claim/evidence counts、artifact category/relative path/size/SHA256/Evidence
refs。不得显示绝对路径、raw content、stdout/stderr、secret 或新的 raw Review endpoint。

所有 projection/artifact 都保留 `advisory=true`、`confirmed_fact=false`，并明确
“完整性通过不等于人工批准、客户接受、主机安全或案件结案”。

## 4. 同边界 API 负向契约

Consumer API 负向 fixture 至少覆盖：

* duplicate `report.review.saved` Audit；
* duplicate-key JSON；
* Review schema mismatch；
* Review `case_id` mismatch；
* Review `review_id` 与 saved Audit mismatch；
* tampered review bytes/hash；
* stale/cross-Case Evidence；
* traversal/absolute-path/raw/secret boundary。

以上冲突必须返回 bounded `409 {"detail":{"code":"review_consumer_conflict"}}`，不回显
路径、原始异常、文件内容或 secret；GET 前后 Case DB、Audit、Review 和 artifact mtime 不变。

## 5. 非目标

* 不新增第 43 个 Runtime Tool；
* 不新增 Report/Review producer、模板或自动报告生成；
* 不实现自动隔离、封禁、进程终止、审批/RBAC、电子签名或客户接受；
* 不修改 Dossier schema、Mission state 或 Handoff authority；
* 不修复 compact state-root relocation（独立 filesystem hardening P2）；
* 不执行 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、
  remote/push/visibility、code signing 或 public binary。

## 6. DoD

* Backend focused API/negative tests 与现有 Consumer tests 通过；
* Frontend UI-state 覆盖六态、404/409 区分、Case switch、refresh race、stale 降级、
  双语 key 和 no-raw/abs-path；
* `npm run build`、`npm run check:bundle`、`python -B -m compileall -q backend scripts`、
  docs governance、secret/hygiene、`git diff --check` 通过；
* fresh clean embedded package strict manifest 在 smoke 前后均为 0 missing/mismatch/
  unexpected；portable smoke 与 Agent Runtime smoke 通过；
* Browser QA 覆盖 valid/not-found/conflict：`zh-CN 1280×720`、`en-US 1440×900`、
  `390×844`，无横向溢出、console warning/error 为 `0/0`；
* 同一 `luna-sol-strategy` Sol acceptance=`PASS` 后才能 closeout。

## 7. 实现与验证结果

* Backend Consumer focused=`31 passed / 1 warning`；相邻 Case/Report/Review 集合=`116 passed /
  1 warning`。本轮 backend full fresh run 在 600 秒约 44% 后超时，没有失败摘要，按治理记录为
  `incomplete/timeout`，不把历史 full 计数写成本轮证据。
* Frontend UI-state=`148 passed`；TypeScript/Vite build、bundle（最大 chunk=`498237` bytes）、
  `python -B -m compileall -q backend scripts`、docs governance 与 `git diff --check` 均通过。
* Fresh package `dist/TraceUSB-review-to-delivery-trust-v1-final-clean`：portable smoke=`exit 0`，
  Agent Runtime smoke=`pass`；smoke 前后 strict manifest 均为 `5061/0/0/0`。QA 产生的 disposable
  Case、Review tamper bytes、`__pycache__` 与 `config/runtime_settings.json` 均已清理。
* Browser QA 覆盖 valid、not-found、临时 tamper 后 conflict 并恢复 valid；中文默认与英文 copy
  均通过，当前 Browser surface 实测 CSS viewport=`1265x720`（请求容器为 `1280x720`），
  `scrollWidth=clientWidth`、console logs=`0`。本轮未重新建立 `1440x900` 或 `390x844` surface，
  历史双视口证据不冒充本轮新增证据。

## 8. 明确边界

完整性 verified 只表示当前 Review、引用 artifact 与 Evidence authority 通过只读复核，不表示人工
批准、客户接受、主机安全或案件结案。以上证据仅支持本机 source/package 与 synthetic Case；不
扩展为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、
public binary、remote、push 或 visibility 完成。
