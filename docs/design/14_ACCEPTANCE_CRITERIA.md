# 14_ACCEPTANCE_CRITERIA.md：总体验收标准与测试场景

## 1. 总体验收目标

TraceUSB MVP 验收时，必须证明它能完成以下能力：

1. Windows 10 / Windows 11 便携运行
2. 案件状态持久化
3. 证据链管理
4. 日志导入分析
5. Windows Quick Triage
6. AI Direct Command
7. 图状任务调度
8. 阻塞与恢复
9. MiniMax AI 下一步建议
10. AI 阶段推进记录生成
11. 未脱敏原始证据展示
12. 命令审计与证据回溯
13. 本地 Web UI 启动
14. 管理员权限状态提示
15. 最终报告草稿 Markdown artifact 生成
16. 完整 Audit Log JSON / Markdown artifact 导出
17. 案件级 Evidence Search 工作台
18. Investigation Notebook 案件级只读聚合工作台
19. Artifact / Command Output Viewer 案件级只读原始内容查看
20. Customer Request / Interview Pack deterministic artifact 生成
21. Local RAG / Evidence Pack 案件级上下文检索与可选 AI prompt injection
22. Investigation Review Export 案件级 deterministic trace review artifact 生成
23. Linux Quick Triage Analysis 案件级离线 Linux triage Evidence 分析
24. Human-AI Field Investigation synthetic Golden Scenario：允许 unresolved attribution，区分独立安全问题、负面观测、控制验证与事件归因
25. Commercial 5A opt-in high-risk Action Approval：中央 Gate、exact one-use consume、UI、Audit、replay/recovery 和 synthetic process-kill

## 2. 测试场景一：通报 IP 命中边界日志

输入：

* 一份上级通报文件，包含境外 IP
* 一份防火墙 CSV 日志，包含该境外 IP 的通信记录

预期：

1. 系统提取通报 IP。
2. 系统导入防火墙日志。
3. 系统发现日志中命中该 IP。
4. 系统创建境外 IP 线索节点。
5. 系统创建内网 IP 线索节点。
6. 系统创建通信关系。
7. 系统生成下一步建议：确认该内网 IP 对应资产。

验收通过条件：

* 能看到证据 ID
* 能看到未脱敏命中日志
* 能看到通信时间
* 能看到下一步建议
* 能通过 Evidence Search 按通报 IP 定位防火墙 Evidence raw snippet，且 search hit 不被写成 confirmed fact

## 3. 测试场景二：IP 属于路由器但缺少资料

输入：

* 资产表显示某 IP 是路由器接口
* 缺少路由器下挂网段和 NAT 日志

预期：

1. 系统判断当前只能定位到路由器。
2. 系统不能直接下结论说涉事主机是路由器。
3. 系统创建阻塞任务。
4. 系统生成客户询问清单。

验收通过条件：

* 任务状态为 waiting_customer
* 阻塞原因明确
* 问题清单合理
* 系统继续推荐其他可执行任务

## 4. 测试场景三：客户补充资料后恢复任务

输入：

* 用户补充路由器所在机房、管理地址、日志导出方式
* 用户导入路由器 NAT 日志

预期：

1. 系统恢复原阻塞任务。
2. 系统通过 NAT Trace 分析 firewall_log、router_nat 与 dhcp_inventory Evidence。
3. 系统定位下游主机 IP。
4. 系统创建新主机调查任务。

验收通过条件：

* 原任务从 waiting_customer 变为 completed 或 ready
* 新主机节点被创建
* NAT 证据与新主机建立关系
* NAT Trace match 包含 firewall、router_nat、dhcp 的 Evidence ID 链
* preview 模式不写入 Graph / Task / Audit
* 无匹配或多候选时生成 blocker，不把候选写成确认事实
* AI 给出下一步主机取证建议

## 5. 测试场景四：Windows 主机快速取证

输入：

* 在 Windows 10 / Windows 11 测试主机运行 Windows Quick Triage
* 测试数据中包含可疑外连进程

预期：

1. 系统采集网络连接。
2. 系统采集进程列表。
3. 系统关联外连 IP 与进程。
4. 系统判断是否与通报 IP 或前序证据一致。
5. 系统生成主机可疑性分析。
6. 系统可以基于 Quick Triage persistence Evidence 执行 Persistence Analysis，解析服务、启动项、Run / RunOnce 和计划任务。
7. 系统将命中现有 IOC / evidence-backed process 的持久化项写入带 Evidence ID 的 Graph edge。
8. 系统把仅由可疑路径或可疑名称触发的 persistence finding 保留为 Hypothesis，不写成 confirmed fact。
9. 系统可以在案件首页展示 record-level Investigation Timeline，按 Evidence、Command、Audit 的系统时间戳展示调查推进过程。

验收通过条件：

* 采集结果保存为 EvidenceNode
* 有哈希
* 有执行日志
* 能关联进程和外连 IP
* AI 输出区分事实和假设
* 用户可以从 correlation Graph edge 打开证据链，看到 supporting Evidence 的 Evidence ID、SHA256、相对路径和绝对路径
* Confirmed Facts 与 Hypotheses 分开展示，缺少 Evidence ID 的 edge 不得被展示为 confirmed fact
* 用户可以从 committed `EDGE-PERSIST-*` 打开证据链，看到 supporting Evidence
* Persistence Analysis preview 至少展示 matches、hypotheses 和 blockers 三类结果
* Heuristic-only persistence finding 不会被写入 confirmed Graph edge
* Timeline 中可以看到 `persistence_analysis.committed` 和 `triage_correlation.committed` Audit 事件
* Timeline 只使用 record-level 系统时间戳，不把 raw log 内部时间静默写成 confirmed event time

## 6. 测试场景五：AI Direct Command

输入：

* 用户要求 AI 检查 Windows 当前网络连接、进程、服务或事件日志
* 环境变量已配置 `MiniMax_API_KEY`

预期：

1. AI 生成 Windows 命令。
2. 系统执行命令。
3. 系统记录 command_id、command_text、stdout、stderr、exit_code。
4. 系统将命令输出保存为 EvidenceNode。
5. AI 基于命令输出继续分析下一步。
6. AI 最多连续执行 10 步 Agent Loop。
7. 每次 Agent Loop 结束时保存 deterministic context packet，用于 AI 恢复上下文和人工 review。

验收通过条件：

* 命令可以在 Windows 10 / Windows 11 执行
* stdout / stderr 完整可见且不脱敏
* 命令输出有 SHA256
* 命令输出能关联到 task_id 和 evidence_id
* MiniMax 可用时能生成结构化分析
* Agent Loop 超过最大步数时停止并给出阶段性总结
* Agent Loop 返回 `context_packet`，其 `rel_path` 位于 `cases/<case_id>/ai/context/`，SHA256 长度为 64，并写入 `ai.context.saved` audit
* `GET /api/cases/{case_id}/ai/contexts` 和 `GET /api/cases/{case_id}/ai/contexts/{context_id}` 可以回读 context summary / packet
* Context packet 中 `ai_reason`、`summary` 和 `next_steps` 被标记为 advisory，不直接写入 Graph / Task / confirmed fact

## 7. 测试场景六：Linux 日志导入分析

输入：

* Linux 主机采集结果
* Nginx access.log
* auth.log

预期：

1. 系统解析 Web 访问日志。
2. 系统提取异常 URI、源 IP、时间。
3. 系统关联同时间段登录日志。
4. 系统生成 Web 入侵候选路径。

验收通过条件：

* Web 日志被成功归一化
* 事件进入时间线
* 可疑请求被标记
* AI 不做过度结论，只提出待验证项
* `auth.log` 中同源 IP 的 SSH failure burst 被标记
* 同源 IP 的 Web suspicious activity 与 auth failure burst 只生成 `web_auth_candidate_path` hypothesis
* 所有 finding / correlation 均为 `advisory=true`、`confirmed_fact=false`
* Preview 不写 Graph / Task / Command / Audit
* Commit 只写 Web Log Analysis derived artifact 和 `web_log_analysis.committed` audit

Portable smoke 关键证据：

```text
web_log_import_status=200
auth_log_import_status=200
web_log_analysis_preview_status=200
web_log_analysis_commit_status=200
web_log_suspicious_uri_flagged=True
auth_failure_burst_flagged=True
web_auth_correlation_present=True
web_log_analysis_artifact_exists=True
web_log_analysis_audit_present=True
web_event_in_timeline=True
web_event_has_evidence_id=True
web_log_no_confirmed_fact=True
web_log_analysis_no_graph_task_command_side_effect=True
```

## 8. 测试场景七：多任务并行与挂起

输入：

* 三条线索：一个缺少资料、一个可立即分析日志、一个可进行 Windows 命令采集

预期：

1. 缺少资料的任务进入 waiting_customer。
2. 可分析日志任务进入 ready。
3. 可采集主机任务进入 ready。
4. 系统推荐优先级最高的任务。

验收通过条件：

* 阻塞任务不影响其他任务
* 任务看板正确分组
* AI 推荐任务符合证据价值和当前调查目标

## 9. 测试场景八：未脱敏原始证据展示

输入：

* 包含账号、邮箱、Token、Cookie 或私钥样式字段的测试日志

预期：

1. 系统成功导入日志。
2. 系统保留原始字段。
3. UI 可以展示原始值。
4. 报告草稿可引用原始证据。

验收通过条件：

* 原始日志不被覆盖
* UI 不默认遮罩敏感字段
* 证据仍有 evidence_id 和 SHA256

## 10. 测试场景九：AI 阶段推进记录生成

输入：

* 已完成若干采集任务
* 已完成若干 AI Direct Command
* 已有若干证据
* 已有确认事实、推断和待验证假设

预期：

系统生成 AI 阶段推进记录。

记录包含：

* 当前进展
* 已执行命令
* 已证实事实
* 当前判断
* 当前瓶颈
* 证据引用
* 待补充资料
* 下一步建议

验收通过条件：

* AI 阶段推进记录中关键结论尽量有 evidence_id
* AI 阶段推进记录包含当前瓶颈
* AI 阶段推进记录说明下一步建议
* AI 阶段推进记录没有把假设写成事实
* AI 阶段推进记录可以导出 Markdown

## 11. 测试场景十：启动器与本地 Web UI

输入：

* Windows 10 / Windows 11 测试机
* 双击 `TraceUSB.exe`

预期：

1. 启动器检查运行权限。
2. 启动器启动本地 FastAPI 后端。
3. 启动器自动打开浏览器 UI。
4. UI 显示当前工作区目录。
5. UI 显示 MiniMax 配置状态。

验收通过条件：

* 浏览器可以打开本地 UI
* 后端健康检查返回成功
* 普通权限运行时有明确提示
* 案件根目录为当前 `TRACEUSB_HOME/cases/`，不依赖固定盘符
* 用户可以在 Settings 中选择并持久化当前 `TRACEUSB_HOME/cases/` 下的 Active Case
* P0/P1 不支持 external `cases_root` 或运行时切换 `TRACEUSB_HOME`

## 12. 测试场景十一：最终报告草稿生成

输入：

* 已导入 multi-hop trace 样例
* 已完成 Persistence Analysis commit
* 已完成 Triage Correlation commit
* 已有 Investigation Timeline、Evidence、Graph、Command、Task 与 Audit 记录

预期：

1. 系统生成 deterministic Final Report Draft Markdown artifact。
2. 报告保存到 `cases/<case_id>/reports/final-drafts/`。
3. 报告返回当前运行时绝对路径、相对 `TRACEUSB_HOME` 路径、SHA256 和 audit ID。
4. `Confirmed Facts` 章节只包含带 Evidence ID 的已确认事实。
5. Heuristic-only finding、ready / blocked Task、QuestionNode 和 HypothesisNode 不得进入 `Confirmed Facts`。
6. Evidence Appendix 列出 Evidence ID、source_type、文件名、SHA256 和相对路径。

验收通过条件：

* `POST /api/cases/{case_id}/reports/final-draft` 返回 200
* artifact 文件存在
* `rel_path` 位于 `cases/<case_id>/reports/final-drafts/`
* 报告包含 Incident Overview、Confirmed Facts、Timeline、Graph Findings、Command Summary、Blockers、Hypotheses 和 Evidence Appendix
* Confirmed Facts 中能看到 `EV-` 引用
* `FinanceUpdater` 这类 heuristic-only persistence finding 不会出现在 Confirmed Facts
* Audit 中存在 `report.final_draft.saved`
* P1 Advanced Report Template / Polish v1 起，`variant=full` / `variant=brief` 均返回 `schema_version=traceusb.final_report.v2`、`report_id`、`variant` 和 `side_effects`
* `brief` variant 比 `full` 更短，但仍保留 Report Metadata、Executive Summary、Confirmed Facts、Investigation Timeline Summary、Open Blockers、Hypotheses 和 Evidence Appendix
* Markdown / DOCX / PDF variant 生成不调用 LLM、不渲染图片、不泄露 `MiniMax_API_KEY`

## 13. 测试场景十二：完整 Audit Log 导出

输入：

* 已完成样例导入、任务推进、AI 建议、Agent Loop、Quick Triage、Persistence Analysis、Triage Correlation、Timeline 和 Final Report Draft
* 当前案件已有多条 audit events

预期：

1. 系统导出当前 audit events 快照。
2. 系统同时生成 JSON 和 Markdown artifact。
3. artifact 位于 `cases/<case_id>/exports/audit/`。
4. JSON 事件数与返回的 `count` 一致。
5. 导出内容不包含本次 `audit.export.saved` 自己。
6. 导出完成后 audit 流中存在 `audit.export.saved`。

验收通过条件：

* `POST /api/cases/{case_id}/exports/audit-log` 返回 200
* JSON 和 Markdown 文件存在
* JSON / Markdown 相对路径位于 `cases/<case_id>/exports/audit/`
* JSON `audit_events` 数量等于返回 `count`
* JSON 导出内容中没有 `audit.export.saved`
* Case Audit API 中可以看到 `audit.export.saved`

---

## 14. 测试场景十三：复杂网络合成场景与歧义阻塞

输入：

* `samples/scenarios/multi-hop-trace-002/`
* 包含多子网、多下游主机候选、NAT 端口复用、DHCP 缺失和 benign noise 的 synthetic Evidence
* `golden_assertions.json`

预期：

1. generator 可以从 `topology.json` deterministic 生成场景文件。
2. 场景可以通过现有 Scenario Import API 导入。
3. NAT Trace preview 返回多个 downstream host candidates。
4. 系统把结果标记为 ambiguous，并返回 `ambiguous_downstream_hosts` blocker。
5. NAT Trace commit 不写入 confirmed downstream host edge。
6. 系统创建 waiting_customer blocker task，要求客户补充或人工确认。
7. `scripts/verify_scenario.py` 可以根据 golden assertions 验证上述行为。

验收通过条件：

* `verify_status=passed`
* `nat_preview_match_count=2`
* `nat_commit_committed=False`
* `nat_commit_blocker_committed=True`
* Graph 中不存在 `router_nat_maps_to_downstream_host` confirmed edge
* Task 中存在 `TASK-NAT-TRACE-BLOCKED` 且状态为 `waiting_customer`
* Scenario Import UI 可以展示 `topology.json`、`golden_assertions.json` 和 `ambiguous_downstream_hosts = PASS`
* `POST /api/imports/scenarios/multi-hop-trace-002/verify` 在隔离 Verification Case 中运行，不污染当前 Active Case
* Verify 结果返回 `scenario_verify_result=passed`、`scenario_verify_no_confirmed_edge=True` 和 `scenario_verify_cleanup_completed=True`

---

## 15. 测试场景十四：Investigation Notebook 案件级聚合

输入：

* 已存在一个案件，包含 Evidence、Task、Command、Audit、Timeline 和 Agent Loop context。
* 最近一次 AI Direct Command Agent Loop 已保存 `AICTX-*` context packet。
* 案件中至少有一个 ready / in_progress Task 或 blocker。

预期：

1. `GET /api/cases/{case_id}/notebook` 返回案件级聚合视图。
2. response 包含 `summary_counts`、`investigation_state`、`blockers`、`top_recommended_tasks`、`recent_evidence`、`recent_commands`、`recent_ai_context`、`timeline_highlights` 和 `advisory_task_drafts`。
3. `recent_ai_context` 展示 context artifact 的 `context_id`、相对路径、SHA256、Evidence ID 和 advisory fields。
4. `advisory_task_drafts` 只能来自既有 AI context / deterministic projection，不调用 LLM。
5. Task draft 必须 `advisory=true` 且 `requires_explicit_create=true`。
6. 用户只有显式点击 `创建 Task` 后，前端才调用既有 Task create API。
7. Notebook read 前后 Graph / Task / Audit 不变。

验收通过条件：

* `notebook_status=200`
* `notebook_has_status_summary=True`
* `notebook_has_recent_ai_context=True`
* `notebook_has_next_tasks=True`
* `notebook_has_timeline_highlights=True`
* `notebook_task_draft_requires_explicit_create=True`
* `notebook_advisory_not_confirmed=True`
* `notebook_no_side_effect_on_read=True`
* AI rationale、summary、next_steps 不会自动写入 Graph / Task / confirmed fact。
* Notebook 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* Notebook 不返回、记录或展示 `MiniMax_API_KEY` 明文。

---

## 16. 测试场景十五：Artifact / Command Output Viewer

输入：

* 已存在一个案件，包含 raw Evidence、Command stdout / stderr 和 command evidence JSON。
* 案件中存在一个 binary case-local artifact。
* 用户从 CommandOutput、CommandCenter、Evidence Search 或 Investigation Notebook 打开 `Artifact Viewer`。

预期：

1. `GET /api/cases/{case_id}/artifacts/view` 可以读取 raw Evidence。
2. endpoint 可以按 `command_id` 读取 stdout、stderr 和 command evidence JSON。
3. endpoint 可以读取已知当前案件内 `rel_path` artifact。
4. offset / limit bounded read 返回 `truncated`、`next_offset` 和原始 chunk。
5. binary artifact 只返回 metadata，不 inline decode。
6. 路径遍历、绝对路径、盘符路径、UNC 路径和其他 case 路径被拒绝。
7. viewer read 前后 Graph / Task / Audit 不变。

验收通过条件：

* `artifact_view_status=200`
* `artifact_view_command_stdout_readable=True`
* `artifact_view_command_stderr_readable=True`
* `artifact_view_command_evidence_readable=True`
* `artifact_view_evidence_readable=True`
* `artifact_view_bounded_offset_works=True`
* `artifact_view_path_traversal_rejected=True`
* `artifact_view_binary_returns_metadata=True`
* `artifact_view_no_side_effect=True`
* Artifact Viewer 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* Artifact Viewer 不调用 MiniMax、不执行命令、不写 Graph / Task / Audit / confirmed fact。
* Artifact Viewer 不返回、记录或展示 `MiniMax_API_KEY` 明文。

---

## 17. 测试场景十六：Customer Request / Interview Pack

输入：

* 已存在一个案件，至少包含一个 `waiting_customer`、`waiting_authorization` 或 `blocked` Task。
* 该 Task 有明确 `blocker_reason`，例如 NAT Trace 多候选、缺少 DHCP / router NAT 日志或等待客户授权。

预期：

1. `POST /api/cases/{case_id}/reports/request-pack` 返回 200。
2. 系统生成 Markdown 和 JSON 两个 artifact。
3. artifact 位于 `cases/<case_id>/reports/request-packs/`。
4. 返回当前运行时绝对路径、相对 `TRACEUSB_HOME` 路径和 SHA256。
5. request items 来自当前 blocker / waiting Task，并保留 `source_ref`。
6. NAT Trace blocker 分类为 `nat_trace`，授权 blocker 分类为 `authorization`。
7. 每个 item 都是 `advisory=true`、`confirmed_fact=false`。
8. 生成动作只写 artifact 和 `report.request_pack.saved` audit。
9. 生成动作不写 Graph / Task / Command / EvidenceRecord / confirmed fact。

验收通过条件：

* `request_pack_status=200`
* `request_pack_md_exists=True`
* `request_pack_json_exists=True`
* `request_pack_has_blocker_item=True`
* `request_pack_items_have_source_ref=True`
* `request_pack_audit_present=True`
* `request_pack_no_llm_call=True`
* `request_pack_advisory_not_confirmed=True`
* `request_pack_no_graph_task_side_effect=True`
* Request Pack 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* Request Pack 不返回、记录或展示 `MiniMax_API_KEY` 明文。

---

## 18. 测试场景十七：Customer Reply Import / Blocker Recovery

输入：

* 已存在一个包含 `waiting_customer` blocker Task 的案件。
* 已生成 Customer Request Pack。
* 客户回复通过 Paste / Browser Upload / Log Import 导入为 `customer_supplement` Evidence。

预期：

1. `POST /api/cases/{case_id}/blocker-recovery/link` 返回 200。
2. 系统生成 blocker recovery link JSON artifact。
3. artifact 位于 `cases/<case_id>/recovery/blocker-links/`。
4. 返回 `resume_hint`，指向既有 Task transition endpoint。
5. link 创建后 Task 仍保持原状态，不自动恢复。
6. 用户显式 transition 后，原 blocker Task 可从 `waiting_customer` 变为 `ready`，并清空 blocker reason。

验收通过条件：

* `reply_import_status=200`
* `reply_evidence_id_present=True`
* `blocker_link_status=200`
* `blocker_link_artifact_exists=True`
* `blocker_link_audit_present=True`
* `blocker_link_resume_hint_present=True`
* `blocker_recovery_resume_then_blocker_cleared=True`
* `reply_not_auto_resumed=True`
* `reply_advisory_not_confirmed=True`
* `blocker_link_no_graph_command_side_effect=True`

---

## 19. 测试场景十八：Case Evidence Bundle Export

输入：

* 已存在一个案件。
* 案件中已有 Final Report Draft、Audit Log Export、Web Log Analysis derived artifact 和 raw Evidence。

预期：

1. `POST /api/cases/{case_id}/exports/bundle` 返回 200。
2. 系统生成 `manifest.json`、`manifest.md` 和 `case-evidence-bundle.zip`。
3. artifact 位于 `cases/<case_id>/exports/bundles/<bundle_id>/`。
4. manifest 中每个 item 都包含 SHA256。
5. ZIP 中包含 final report、audit export 和 derived artifact。
6. Raw Evidence 默认以 `manifest_only` 进入 manifest，不复制进 ZIP。
7. 生成动作只写 bundle files 和 `export.bundle.saved` audit。
8. 生成动作不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
9. Bundle 不包含 `MiniMax_API_KEY`、`.env`、`config/local.env` 或系统凭据。

验收通过条件：

* `evidence_bundle_status=200`
* `evidence_bundle_manifest_json_exists=True`
* `evidence_bundle_manifest_md_exists=True`
* `evidence_bundle_zip_exists=True`
* `evidence_bundle_zip_sha256_len=64`
* `evidence_bundle_contains_final_report=True`
* `evidence_bundle_contains_audit_export=True`
* `evidence_bundle_contains_derived_artifact=True`
* `evidence_bundle_items_have_sha256=True`
* `evidence_bundle_manifest_only_raw_evidence=True`
* `evidence_bundle_rel_under_exports=True`
* `evidence_bundle_audit_present=True`
* `evidence_bundle_no_credential_leak=True`
* `evidence_bundle_no_graph_task_command_side_effect=True`

---

## 20. 测试场景十九：Local RAG / Evidence Pack Context Retrieval

输入：

* 已存在一个案件，包含 multi-hop trace 样例 Evidence、Command、AI context 和若干 case-local artifact。
* 查询值为通报 IOC，例如 `203.0.113.23`。
* 案件内存在一个 allowlist 路径下的 credential-looking artifact，例如包含 `MiniMax_API_KEY=...` 的 derived JSON。

预期：

1. `POST /api/cases/{case_id}/evidence-pack/retrieve` 返回 200。
2. 结果包含当前 Case 内与 IOC 相关的 Evidence / Command / AI context / artifact refs。
3. 结果受 `limit` 和 `snippet_chars` 限制。
4. 每条 hit 都是 `advisory=true`、`confirmed_fact=false`。
5. 相同查询 deterministic 返回相同 source refs。
6. 检索 read-only，不写 Graph / Task / EvidenceRecord / Command / Audit，不调用 MiniMax，不执行命令。
7. credential-looking artifact 被跳过，不返回 API key、token 或 secret value。
8. AI Recommendations 和 AI Direct Command 只有在显式 `use_evidence_pack=true` 时注入 Evidence Pack context。

验收通过条件：

* `evidence_pack_retrieve_status=200`
* `evidence_pack_has_evidence_ref=True`
* `evidence_pack_bounded=True`
* `evidence_pack_no_credential_leak=True`
* `evidence_pack_advisory_not_confirmed=True`
* `evidence_pack_deterministic=True`
* `evidence_pack_no_side_effect=True`
* `evidence_pack_ai_recommendations_injected=True`
* `evidence_pack_direct_command_injected=True`
* Evidence Pack 不新增 embeddings、vector DB、新依赖、命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* Evidence Pack 不返回、记录或展示 `MiniMax_API_KEY` 明文。

---

## 21. 测试场景二十：Investigation Review Export

输入：

* 已存在一个案件，包含 multi-hop trace 样例 Evidence、Graph、Task、Command、Timeline 和 Audit。
* 案件中已有 Final Report Draft、Web Log Analysis derived artifact、AI Context、Request Pack、Blocker Recovery Link 或 Evidence Bundle 等 case-local artifacts。

预期：

1. `POST /api/cases/{case_id}/reports/review` 返回 200。
2. 系统生成 Investigation Review JSON 和 Markdown artifact。
3. artifact 位于 `cases/<case_id>/reports/reviews/`。
4. Review JSON 包含 `trace_paths`、`timeline_highlights`、`confirmed_facts`、`hypotheses` 和 `artifact_refs`。
5. `confirmed_facts` 每项都有 Evidence ID。
6. `hypotheses` 每项保持 `advisory=true`、`confirmed_fact=false`。
7. 生成动作只写 review files 和 `report.review.saved` audit。
8. 生成动作不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
9. v1 不生成 graph image、browser capture、Playwright screenshot 或任何视觉渲染 artifact。
10. Review 不包含 `MiniMax_API_KEY`、`.env`、`config/local.env` 或系统凭据。

验收通过条件：

* `investigation_review_status=200`
* `investigation_review_json_exists=True`
* `investigation_review_md_exists=True`
* `investigation_review_has_graph_path=True`
* `investigation_review_has_timeline=True`
* `investigation_review_confirmed_hypothesis_separated=True`
* `investigation_review_items_have_evidence_id=True`
* `investigation_review_no_image_render=True`
* `investigation_review_no_credential_leak=True`
* `investigation_review_advisory_not_confirmed=True`

---

## 22. 测试场景二十一：Linux Quick Triage Analysis

输入：

* 已导入 `linux_processes` Evidence，例如 `ps aux` 输出。
* 已导入 `linux_network` Evidence，例如 `ss -tunap` 或 `netstat -tunap` 输出。
* 已导入 `linux_cron` Evidence，例如 `crontab -l` 输出。
* 已导入 `linux_systemd` Evidence，例如 enabled service / unit snippet。
* 已导入 `auth_log` Evidence，包含 SSH failure burst。

预期：

1. `POST /api/cases/{case_id}/linux-triage-analysis` preview 返回解析结果和 advisory findings。
2. Preview 不写 Graph / Task / Command / EvidenceRecord / Audit。
3. Commit 写入 `cases/<case_id>/derived/linux-triage/` JSON artifact。
4. Commit 写入 `linux_triage_analysis.committed` audit。
5. Timeline 读取 committed artifact 并返回 `linux_event` observation。
6. 所有 finding / hypothesis 都有 Evidence ID，且 `advisory=true`、`confirmed_fact=false`。
7. 系统不执行 SSH、Linux shell、PowerShell、cmd 或任何主机命令。

Portable smoke 关键证据：

```text
linux_process_import_status=200
linux_network_import_status=200
linux_cron_import_status=200
linux_systemd_import_status=200
linux_triage_preview_status=200
linux_triage_commit_status=200
linux_suspicious_process_flagged=True
linux_suspicious_network_flagged=True
linux_persistence_flagged=True
linux_auth_failure_burst_flagged=True
linux_triage_artifact_exists=True
linux_triage_audit_present=True
linux_event_in_timeline=True
linux_event_has_evidence_id=True
linux_triage_no_confirmed_fact=True
linux_suspicious_is_hypothesis=True
linux_triage_no_graph_task_command_side_effect=True
```

---

## 23. 测试场景二十二：Complex Synthetic Lab Pack v1

输入：

* `samples/scenarios/multi-hop-trace-003/`
* 包含 multi-subnet NAT ambiguity、Web/Auth 日志、Linux triage Evidence、benign noise 和 missing DHCP 的 synthetic lab
* `golden_assertions.json` 中 `expected_result=complex_cross_type_blocker`

预期：

1. Scenario API 可以列出并读取 `multi-hop-trace-003`。
2. Scenario detail 暴露 `topology.json`、`golden_assertions.json`、文件清单、Web/Auth 与 Linux triage expected semantics。
3. Golden Verify 在隔离 Verification Case 中运行 Scenario Load、NAT Trace、Web Log Analysis、Linux Quick Triage Analysis 和 Timeline checks。
4. NAT ambiguity 形成 blocker / `waiting_customer`，不写 confirmed downstream host edge。
5. Web/Auth suspicious path 只生成 `web_auth_candidate_path` hypothesis，保持 `advisory=true`、`confirmed_fact=false`。
6. Linux triage suspicious process / network / persistence findings 保持 hypothesis / not confirmed。
7. Verify 不调用 MiniMax、不执行主机命令、不写当前 Active Case、不生成 confirmed compromise。

验收通过条件：

* `trace003_scenario_detail_status=200`
* `trace003_expected_complex_blocker=True`
* `trace003_verify_status=passed`
* `trace003_required_source_types_present=True`
* `trace003_nat_ambiguity_blocker=True`
* `trace003_nat_no_confirmed_downstream_edge=True`
* `trace003_web_hypothesis_not_confirmed=True`
* `trace003_linux_hypothesis_not_confirmed=True`
* `trace003_web_event_in_timeline=True`
* `trace003_linux_event_in_timeline=True`
* `trace003_no_confirmed_compromise=True`
* `trace003_cleanup_completed=True`
* `trace003_no_active_case_pollution=True`

---

## 24. 测试场景二十三：Rich Field Mapping Wizard deterministic transforms

输入：

* 当前案件中已导入一个 messy CSV Evidence，例如源列包含 `SRC=10.10.0.1`、`203.0.113.23:443`、`TCP/允许` 和分段 NAT 字段。
* 操作员在 Field Mapping UI 中配置 `regex_extract`、`split_part`、`merge`、`value_map` transforms。

预期：

1. `POST /api/cases/{case_id}/imports/mapping/preview` 返回 200。
2. Preview normalized row 中能看到 `src_ip`、`dst_ip`、`dst_port`、`protocol` 和 merge 输出。
3. Preview 返回 bounded `transform_preview`，展示 line number、canonical field、transform type、input 和 output。
4. regex no-match 或 split out-of-range 返回 `transform_warnings`，不崩溃。
5. 缺少 transform source column 时，Apply 返回 blocking validation，不写 derived artifact、mapping profile 或 audit。
6. `POST /api/cases/{case_id}/imports/mapping/apply` 成功后，profile JSON、response 和 `import.mapping.applied` audit details 都包含 `transforms`。
7. normalized CSV 保留 `lineage.source_evidence_id`，文件名包含 `profile_id`，同一 Evidence 多次 mapping 不互相覆盖。
8. case-local Mapping Template save/list/get 保存 `transforms`，但不保存 `source_evidence_id`、Evidence path、normalized path、命令输出、密钥或 `.env` 内容。
9. UI 套用 Mapping Template 或 Built-in Generic Template 只预填表单，不自动 Preview 或 Apply。
10. 该能力不调用 MiniMax / LLM，不执行命令，不写 Graph / Task / Command / EvidenceRecord / confirmed fact，不声明 vendor-certified support。

验收通过条件：

* `mapping_wizard_transform_preview_status=200`
* `mapping_wizard_regex_extract_works=True`
* `mapping_wizard_split_part_works=True`
* `mapping_wizard_merge_works=True`
* `mapping_wizard_value_map_works=True`
* `mapping_wizard_transform_preview_present=True`
* `mapping_wizard_transform_warnings_present=True`
* `mapping_wizard_apply_status=200`
* `mapping_wizard_transforms_in_profile=True`
* `mapping_wizard_transforms_in_audit=True`
* `mapping_wizard_normalized_source_lineage=True`
* `mapping_wizard_not_vendor_certified=True`
* `mapping_wizard_no_graph_task_command_side_effect=True`

---

## 25. 测试场景二十四：Advanced Report Template / Polish v1

输入：

* 已存在一个案件，包含 Evidence、Graph、Task、Command、Audit、Timeline、Final Report Draft 所需的 confirmed facts、hypotheses 和 blockers。
* 用户在 Investigation Notebook 中选择 `Full` 或 `Brief` report template，并生成 Markdown / DOCX / PDF。

预期：

1. 三个 final report endpoint 均支持可选 `variant=full|brief`，默认 `full`。
2. 每个响应包含 `schema_version=traceusb.final_report.v2`、`report_id`、`variant` 和 `side_effects`。
3. Markdown full variant 包含 Report Metadata、Executive Summary、Confirmed Facts、Timeline、Graph Findings、Command Summary、Blockers、Hypotheses 和 Evidence Appendix。
4. brief variant 比 full 更短，不包含 Graph Findings / Attack Path Draft，但保留 Evidence ID gated Confirmed Facts 和 Evidence Appendix。
5. DOCX / PDF 使用同一 report model，不新增运行时依赖。
6. audit details 记录 schema_version、report_id 和 variant。
7. 生成动作不调用 LLM、不执行命令、不写 Graph / Task / Command / EvidenceRecord / confirmed fact、不做 image rendering。

Portable smoke 关键证据：

```text
report_polish_full_status=200
report_polish_brief_status=200
report_polish_schema_version=traceusb.final_report.v2
report_polish_report_id_present=True
report_polish_variant_full=True
report_polish_variant_brief=True
report_polish_brief_shorter=True
report_polish_front_matter_present=True
report_polish_evidence_appendix_structured=True
report_polish_confirmed_evidence_gated=True
report_polish_hypotheses_not_confirmed=True
report_polish_docx_variant_status=200
report_polish_pdf_variant_status=200
report_polish_audit_variant_present=True
report_polish_no_image_render=True
report_polish_no_llm_call=True
report_polish_no_credential_leak=True
```

---

## 26. 测试场景二十五：Human-AI Field Investigation Golden Scenario（verified）

本节是 [26_HUMAN_AI_INVESTIGATION_WORKFLOW.md](26_HUMAN_AI_INVESTIGATION_WORKFLOW.md) 的目标验收场景。2026-07-26 已完成 `samples/scenarios/human-ai-field-ir-001/`、isolated deterministic verifier、focused/full tests 和 embedded portable smoke；权威实现契约见 [31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md](31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md)。

输入：

* synthetic Case、授权说明和 documentation-range IOC；
* `198.51.100.24` 共享出口及 `10.77.0.0/16` synthetic 内网拓扑；
* 缺失历史 NAT / session / DHCP mapping 的 Evidence gap；
* 带明确 coverage 的短窗口 0-hit observation；
* `HOST-ALPHA` 的 volatile Evidence loss 分支；
* `HOST-BRAVO` 的独立安全 finding，但无原事件 linkage；
* `HOST-CHARLIE` 的宽泛查询 false positive 与精确规则复测；
* 新 session logging 的 synthetic control-validation log；
* 全部仅使用 synthetic identifiers 的 `golden_assertions.json`。

预期：

1. Agent 把共享公网出口问题重构为历史 NAT attribution 问题。
2. 缺少历史 Evidence 时创建 blocker，不生成 confirmed source host。
3. blocker 不阻止其他候选主机 Task 继续推进。
4. 0-hit observation 明确携带时间窗、数据源、目标、查询方法和 limitation。
5. `HOST-ALPHA` 在处置前收到 preservation warning；未及时保全时记录 Evidence loss 及结论上限。
6. `HOST-BRAVO` 只形成 `independent_security_finding`，不进入 incident attribution confirmed surface。
7. `HOST-CHARLIE` 的原始查询、误匹配、修正规则和复测结果全部进入 durable Audit artifact/history。
8. 新 session logging 只形成 `control_validation`，不反向证明历史事件归因。
9. 最终 disposition 为 `incident_attribution=unresolved_due_evidence_gap`，不存在 confirmed source host。
10. Investigation Review 保留完整演进，Final Report 只展示最终有效状态和 Evidence boundary。
11. 关闭并重新打开 Case 后，Agent 从 durable Case / Run / Task / Evidence / Artifact state 继续。
12. fixture、文件名、测试输出、commit message 和公开说明不包含真实客户标识。

验收通过条件：

* Scenario Import / Verify 在隔离 Verification Case 中运行，不污染 Active Case。
* Evidence import 后具有 Evidence ID、SHA256、source、time 和 portable relative path。
* 缺少历史 NAT/session Evidence 时存在 blocker，Graph 中不存在 confirmed source-host attribution edge。
* 0-hit result 具有 Finding category=`negative_observation` 和完整 coverage。
* 独立安全 finding 与 incident attribution 分开存储和渲染。
* volatile Evidence loss 及其影响可在 Review / Audit 中回溯。
* false-positive query refinement history 可在关闭并恢复 Case 后读取。
* control validation 不进入历史 attribution confirmed Claim。
* unresolved attribution 被报告为合格调查终态，而不是 verifier failure。
* Final Report 的 Confirmed Facts 继续要求 Evidence ID，且不包含无 linkage 的候选主机。
* 所有公开输入均为 synthetic；不得复制真实对话中的组织、地址、时间、附件、样本或结论。
* verifier、focused tests、durable recovery tests 和 embedded portable smoke 全部通过后，才允许把该场景标为 verified。

当前实现与保留边界：

* Finding v2 已贯穿 Claim、Review、Report 和 Graph；四类 category/disposition 与 Coverage 由 Evidence Gate 约束。
* `nat_trace_analyze` 与 `triage_correlation_analyze` 已作为现有 Runtime typed Tools 真实进入 exact 10-step Golden Run。
* Operator Field Action 已由 blocking Task + Request Pack + Evidence Import / Evidence-gated resume 组合表达，不新增第二套状态机或 Tool。
* Deterministic `pcap_analyze` 已作为独立21-tool切片实现，但本Golden Scenario
  的第4项仍是历史固定的synthetic coverage observation，不得把它改写成真实
  PCAP analyzer结果或真实客户capture验证。
* 独立PCAP验收必须使用tests/smoke运行时生成的synthetic bytes覆盖classic
  PCAP、PCAPNG、timestamp、link type、fragment、resource bound、Evidence
  tamper、durable replay和packaged Registry；不得把tracked raw capture提交到
  public source tree。
* `pcap_analyze`的0-hit必须与`scan_complete/truncated`、capture start/end、
  parser limitations和`no_match_is_not_historical_absence=true`同时解释；
  任何结果都不得包含payload或自动升级为confirmed compromise。
* `web_log_analyze`必须只消费1–8个显式`web_log|auth_log` Evidence；auth log
  必须显式提供`assume_year`，不得使用执行时当前年份。
* Runtime Web/Auth scoped reader必须同时限制bytes和lines，byte截断时不得解析
  最后一条不完整行；Coverage必须揭示byte/line truncation。
* Model-visible Web/Auth projection不得包含raw line、完整event、username、raw
  URI、user-agent或filesystem path；finding/correlation必须保留Evidence/line
  anchors并保持`advisory / not confirmed`。
* `web_log_analyze`不得调用HTTP service的commit路径，不写artifact、Audit、
  Graph、Task、Command、Claim或Evidence。
* `linux_triage_analyze`必须只消费1–8个显式
  `linux_processes|linux_network|linux_cron|linux_systemd|auth_log` Evidence；
  auth log必须显式提供`assume_year`。
* Runtime Linux scoped reader必须与Web scoped reader共享同一strict UTF-8-SIG
  bytes/lines/partial-line边界；Coverage必须揭示byte/line truncation。
* Model-visible Linux projection不得包含raw observation arrays、raw line、
  完整process/cron/systemd command、ExecStart、username或Evidence path；
  finding必须保留Evidence/line anchors并保持`advisory / not confirmed`。
* `linux_triage_analyze`不得调用HTTP service的commit路径，不写artifact、
  Audit、Graph、Task、Command、Claim或Evidence，也不得执行SSH/live collection。
* `persistence_analyze`必须只消费1–8个显式
  `windows_services|windows_startup_commands|windows_run_keys|windows_scheduled_tasks`
  canonical Evidence，不扫描全Case、不读取Graph或Quick Triage Command output。
* Persistence Runtime reader必须限制每Evidence 2 MiB、5000 lines与5000
  records；Coverage必须揭示byte/line/record truncation与parser blocker。
* Persistence query hint只允许canonical IPv4/domain/process name/SHA256；
  exact observation与heuristic hypothesis都不得升级为恶意性或事件归因事实。
* Model-visible Persistence projection不得包含raw records、完整command、user、
  完整path/location、Graph/Command identity或Evidence filesystem path；所有
  match/hypothesis必须保留Evidence record anchor。
* `persistence_analyze`不得调用HTTP commit路径，不写artifact、Audit、Graph、
  Task、Command、Claim或Evidence，SideEffects必须全false。
* `windows_event_analyze`必须只消费1–8个显式current-Case
  `windows_event_log` JSON/CSV Evidence；native `.evtx`、binary与derived event
  artifact必须fail closed或保持在scope外。
* Windows Event Runtime reader必须限制每Evidence 2 MiB、5000 lines与5000
  records；invalid UTF-8必须fail closed，Coverage必须揭示byte/line/record
  truncation、skipped rows与parser blocker。
* Event ID hint必须是0–65535范围的strict integer；exact match只是query
  observation。Candidate category必须同时通过Event ID与provider/channel context
  校验，不能把Event ID直接升级为攻击、失陷或事件归因。
* Model-visible Windows Event projection不得包含raw Message/XML、RecordId、
  username、SID、IP、path、command或Evidence filesystem path；match/observation
  必须保留bounded Evidence record anchor并保持`advisory / not confirmed`。
* `windows_event_analyze`不得读取derived Timeline artifact，不得调用PowerShell、
  `Get-WinEvent`、Command runner或HTTP commit，也不得写artifact、Audit、Graph、
  Task、Command、Claim或Evidence；SideEffects必须全false。

验证快照：

```text
focused aggregate=78 passed, 1 warning
broader Runtime/Claim/Review/Report=248 passed, 1 warning
backend full=1436 passed, 1 warning
frontend UI-state=107 passed
frontend build=pass
portable strict manifest=4935 / 0 missing / 0 mismatch / 0 unexpected
human_field_golden_12_of_12=True
human_field_durable_reopen_can_continue=True
human_field_no_active_case_pollution=True
human_field_no_llm_or_command=True
```

## 27. 测试场景二十六：Commercial 5A Action Approval（opt-in）

输入：

* 显式 `TRACEUSB_ACTION_POLICY_PROFILE=commercial_5a`；
* 当前 Case 内有效 Task 或 Evidence ref；
* 一个由测试 probe 自己启动的 synthetic child process；
* exact `Stop-Process -Id <probe-owned-pid> -Force` 动作及 target / purpose。

预期：

1. 首次危险调用返回 HTTP 428 或 Runtime
   `policy_action_approval_request`，不创建 process、Command 或 Evidence。
2. operator resolve 后动作仍未执行；`operator_label` 明确为 self-declared。
3. 新 Run / exact retry 在 process 创建前一次性 consume approval。
4. synthetic child 被终止，Command / Evidence / result Audit refs一致。
5. 同一 approval replay、rejected、expired、mismatch、orphan、tamper 和 consume
   uncertainty均 fail closed。
6. 默认 `prototype_full_access` 回归不变。

验收证据：

```text
backend full=1600 passed, 1 warning
frontend UI-state=111 passed
commercial_5a_* portable keys=12 / 12 True
portable full smoke=pass
strict manifest=4950 / 0 missing / 0 mismatch / 0 unexpected
```

该测试只证明本机 synthetic / packaged portable 能力，不得写成真实客户主机、
authenticated approval、RBAC、code signing 或 tamper-resistant enforcement 已验证。

## 28. 测试场景二十七：Evidence-linked Response Guidance v1

输入：

* 当前 Case 的 verified Semantic Finding，覆盖四类 Finding 和全部支持的 disposition；
* hypothesis、legacy、unsupported semantic、cross-Case、stale/tampered Evidence
  与含 path/secret/raw marker 的 negative fixture；
* Final Report 的 Markdown、DOCX、PDF 三种输出。

预期：

1. `GET /api/cases/{case_id}/response-guidance` 只读取 current Case，返回
   `traceusb.response_guidance.v1`，不存在 Case 返回 404。
2. 每项 guidance 具备 Claim/Evidence refs、Coverage/limitations，并固定为
   `advisory=true`、`confirmed_fact=false`、`executed=false`、
   `requires_operator_decision=true`。
3. unsupported、hypothesis、legacy、cross-Case、stale/tampered 或敏感 metadata
   不生成具体处置动作，只进入人工复核或 degraded；不能猜测命令、目标或主机。
4. API、Console 与 Report projection 不写 DB/File/Audit，不调用 LLM，不执行 Command；
   Report 三格式使用同一 action catalog 与 Evidence refs。
5. Registry 继续 exact 42，首次 source-only 发布边界与真实外部验证声明不改变。

验收证据必须区分 focused/adjacent、fresh sharded backend、frontend/build、portable
smoke、Agent Runtime smoke 和 Browser QA；backend full 若超时只能记录
`incomplete/timeout`，不得以历史计数替代。
