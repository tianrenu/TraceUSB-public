# 10_UI_WORKFLOW.md：用户交互流程与界面模块

## 1. UI 总原则

界面应服务于现场应急人员，默认入口应让 AI 承担调查编排，而不是让操作员在多个页面之间自行猜测下一步。

P0 UI 是本地 Web UI，由 `TraceUSB.exe` 自动打开浏览器访问。后续可以使用 Tauri 包成独立桌面窗口，但 P0 不以桌面壳作为阻断项。

2026-07-04 用户确认产品交互范式调整：后续默认主入口是 `AI Investigation Console`。操作员通过自然语言告诉 AI 调查目标，AI 负责规划、调用工具、执行操作、整理证据、解释阻塞和给出下一步建议。既有页面继续保留，但定位为 inspector / viewer / settings。

默认主入口：

* AI Investigation Console

## 1.0 First-Run Case Bootstrap v1

首次打开 fresh 或尚未完成 bootstrap 的运行环境时，UI 先显示 First-Run Experience，
不直接挂载完整调查工作区：

```text
Environment Check
→ Continue / Create / Demo / Restore Case
→ Authorization Scope & Investigation Objective
→ Add Evidence
→ AI Investigation Console
```

* Environment Check 只读展示 Runtime、Package Manifest、管理员权限、MiniMax
  configured bool-only 和服务端 Action Policy；warning 不阻断离线入口。
* Continue 通过既有 Active Case API 选择案件；Create 调用 strict `POST /api/cases`，
  已存在 Case 返回 `409`，不自动改名或覆盖。
* Demo 与 Restore 继续复用既有 Scenario Import、Case Archive / Investigation
  Handoff 入口，不复制第二套导入器或恢复器。
* Authorization 表单提交到 `POST /api/cases/{case_id}/bootstrap`。授权依据、目标
  范围和调查目标只作为 operator declaration，并在服务端写入 durable Audit；它们
  不会自动成为 Evidence、confirmed fact，也不会自动调用 MiniMax。
* bootstrap 完成前仍可跳转既有 Log Import 入口；完成后目标只预填 Console composer，
  不自动发送、不自动启动 Agent Run。
* Active Case 的 bootstrap 读取失败或 Case ID 不一致时 fail closed；完整调查页面只
  在 `status=completed` 且 Case ID 匹配时挂载。

Console 应展示：

* 用户消息
* AI plan
* Tool Call 卡片
* Evidence chips
* Artifact chips
* Blockers / required inputs
* Next suggestions
* 跳转到 inspector / viewer 的入口

保留的 inspector / viewer 页面包括：

* 案件概览
* 证据列表
* 调查图谱
* 任务看板
* AI 建议
* 日志导入
* 采集执行
* NAT Trace 回溯
* AI Direct Command
* Investigation Notebook
* 报告生成
* Settings

P0/P1 已实现的多页面工作台继续有效，各模块共享当前 `case_id`。后续 Agent-first 切片必须复用这些页面背后的 service/API，而不是模拟 UI 点击。Scenario 导入、Graph、NAT Trace、Command Center、Investigation Notebook 和报告生成必须围绕同一个案件上下文工作，避免不同页面使用不同默认案件导致演示链路断裂。

## 1.1 双语与视觉质量基线

TraceUSB UI 必须提供 `zh-CN` 与 `en-US` 两套完整 message catalog，默认
`zh-CN`。locale 选择需要持久化，unknown/missing/corrupt value确定性回退中文。
导航、按钮、表单、状态、错误、空状态、确认提示、Tool Card 和帮助文案不得继续以
散落硬编码字符串作为长期实现；每个新增用户可见功能必须同时补齐两种语言。

产品级视觉重构以 AI 主控调查工作流为中心，而不是简单换主题：

* 设计前研究公开、评价良好的 SOC / incident response、observability、developer
  tool 和 AI Agent UI，形成可追溯的参考清单与取舍，不复制品牌或受保护素材。
* 建立统一 design tokens：颜色、字体、间距、圆角、阴影、层级、状态与动效。
* Evidence、confirmed fact、hypothesis、blocker、high-risk approval 和
  `outcome_unknown` 必须具有一致且不能混淆的视觉语义。
* 同时兼顾“现代、精致、有辨识度”和现场高信息密度；装饰不能压过证据与操作状态。
* 视觉验收覆盖中文/英文、常见桌面分辨率，以及 loading/empty/success/error/
  blocked/approval/degraded 等关键状态，并用真实浏览器截图检查溢出、截断与层级。

### 1.1.1 UX/UI v2 Wave A 当前实现

2026-07-27 已完成第一批Foundation：

* 新增typed `zh-CN` / `en-US` catalog与React provider；
* locale只允许`zh-CN | en-US`，默认中文，持久化键为`traceusb.locale`；
* missing、unknown、corrupt storage读取确定性回退中文；storage不可用不阻断UI；
* Ant Design locale与产品locale同步，`document.documentElement.lang`同步；
* 全局Shell、导航、current Case、Evidence Gate状态与语言切换已进入统一catalog；
* Console首屏hero、pending summary、Agent-first边界、composer、history和empty state已
  进入catalog并完成产品级视觉重构；
* `1366×768`中文与`1440×900`英文真实浏览器检查无水平溢出，英文刷新后仍保持；
* 其余Console action/inspector copy和Notebook/Evidence/Graph/Command/Report/
  Settings仍是Wave B/C迁移范围，不能宣称全产品双语完成。

权威设计与参考矩阵见
`docs/design/46_AI_INVESTIGATION_CONSOLE_UX_UI_V2.md`。

### 1.1.2 UX/UI v2 Wave B 当前实现

2026-07-27 Console workbench已完成第二批重构：

* 主工作区分为Run stream与Human decisions / inputs Action rail；
* Turn inspector只读取current-Case durable terminal Turn authority；
* Approval、Confirmation、Attachment各自在对应surface显示error、empty和action；
* Confirmed、Evidence、Advisory、Blocker、Approval与`outcome_unknown`建立独立视觉
  语义，`outcome_unknown`使用橙色警示纹理且不与普通failure合并；
* Console action、error、empty、Modal、Runtime、Tool Card、Approval和Confirmation
  文案全部进入typed中英文catalog；
* `AIInvestigationConsole.tsx`不再保留CJK用户可见硬编码；
* UI-state=`115 passed`、production build与中英文双分辨率browser QA通过。

该Wave只调整Console前端信息架构、文案和视觉层，不改变Backend、Runtime、Tool、
Evidence Gate、5A状态机或portable。Notebook、Evidence、Graph、Command、Report、
Settings仍属于Wave C，不能把Console双语完成写成全产品双语完成。

### 1.1.3 UX/UI v2 Wave C1 当前实现

2026-07-27 Wave C按Inspector小面推进，第一批已完成：

* `EvidenceSearch`的检索、scan result、Raw Snippet与Traceability状态进入catalog；
* `AiProgress`的Progress Note来源、报告动作、toast、落盘与错误状态进入catalog；
* `CaseGraph` / `InvestigationGraph`的case load、analysis preview、empty/error与
  Traceability状态进入catalog；
* `Settings`的Active Case、MiniMax bool-only、Readiness、Audit export与Archive
  restore状态进入catalog；
* 上述页面和Graph组件不再保留CJK用户可见硬编码；中英文`1280×720`浏览器检查
  均无页面级水平溢出，截图位于`logs/release_checkpoints/ui-v2-wave-c1/`。

该结果是Wave C1 partial，不包含Notebook与Command完整迁移，也不代表Dashboard、
Import、NAT或Recommendations已完成双语。Backend、Runtime、Tool、Evidence Gate、
5A与portable边界均未改变。

### 1.1.4 UX/UI v2 Wave C2–D5 当前实现

2026-07-27后续小面已经完成：

* Wave C2–C4把Notebook、Command、Dashboard、NAT Trace、Recommendations、
  Scenario Import、Evidence Import / Field Mapping与Cloud Evidence Egress迁入同一
  typed `zh-CN` / `en-US` catalog；当前`frontend/src`非catalog源码的CJK用户可见
  硬编码全树检查通过。
* Wave D1增加双语Skip link、唯一`main`、命名`nav`、focus-visible、section focus与
  reduced-motion-aware navigation。
* Wave D2建立essential normal-text `4.5:1` contrast contract，修复sidebar group
  contrast和Console validation locale-staleness，并完成中文/英文`1366×768`与英文
  `1440×900` empty/error/approval rail真实浏览器QA。
* Wave D3以repository-owned `multi-hop-trace-001` fixture生成5张中英文产品截图，
  覆盖AI Console、Notebook、Evidence Search、Traceability与NAT Trace preview；
  README与`docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md`只引用synthetic资产。
* `docs/assets/portfolio/manifest.json`记录Case、locale、raster、capture state、
  SHA256与人工视觉检查；捕获未调用云端LLM、未执行Command或高风险动作，NAT Trace
  未写Graph/Task。
* Wave D4使用fresh private resolver和sanitized review pack核对Python/npm、
  Codex-derived Runtime、cargo-xwin、Ant Design图标、系统字体与5张tracked JPEG；
  工程清单写入`THIRD_PARTY_NOTICES.md`，manifest明确保留human attestation pending。
* Wave D5关闭两个已知Ant Design runtime warning：inactive Import Tabs中的
  `useForm`会在case同步前连接，Notebook的`InputNumber addonBefore`改为
  `Space.Compact`。Vite使用真实vendor chunk splitting，配套500,000-byte
  machine Gate；不通过调高warning threshold隐藏问题。

Wave D4完成工程inventory与asset-origin review，不提供法律意见，也没有替授权人
填写private Manual Review Ledger。Wave D5只完成frontend runtime/build hygiene；
整个Wave D仍不代表完整WCAG、辅助技术认证、
真实客户Evidence、physical cross-host、code signing、binary readiness或
repository visibility approval。

## 1.2 AI Investigation Console

AI Investigation Console 是下一阶段默认首页，目标是提供类似 Codex 的交互体验：用户输入目标，AI 说明计划、调用工具、展示结果和下一步建议。

Console 不应该只是自然语言按钮别名。一个有效的 Agent turn 至少应能串联多个 tool call，例如：

1. 读取 Case Status。
2. 导入内置 scenario 或检索 Evidence。
3. 读取 Notebook summary 或生成 Investigation Review。
4. 返回 Evidence ID、artifact path、blocker 和 next suggestions。

Console 的边界：

* 不绕过 Evidence ID gated 规则。
* 不把 AI rationale、hypothesis 或 advisory 直接写成 confirmed fact。
* 不泄露 `MiniMax_API_KEY`。
* 不通过前端 UI macro 操作现有页面。
* Phase 1 不自动执行 AI Direct Command；命令执行类 tool 后续单独设计 conversational execution。

### 1.2.1 Runtime async Run observability

显式 `codex_runtime` 模式使用 durable async Run，而不是让浏览器维持最长 30 分钟的同步请求：

* `POST /api/agent/chat` 返回 `202 + run_id + poll_url`；legacy 模式继续返回同步 `200`。
* Console 按服务端 `retry_after_ms` 轮询 `GET /api/agent/runs/{run_id}`，并展示 `planning / running / terminal` 状态。
* Run 接受后立即展示 Run ID；durable state 可用后追加 Thread ID、Turn ID。
* terminal response 从 durable result 展示 Tool Call、Evidence ID、Artifact、terminal artifact 和 truncation metadata。
* Case-local Artifact link 必须通过既有 Viewer 的 `ref_type=rel_path, artifact=file` 契约读取；不得把 Evidence/Command 的 `raw` 语义误用于相对路径。
* active Run ID 按 Case 保存在浏览器本地状态；刷新页面后只通过 polling endpoint 恢复查询，不依赖聊天内存恢复案件事实。
* polling 网络失败不取消后台 Turn；UI 保留 Run ID 并提供“重新查询”。关闭页面同样不会自动 cancel；operator cancel endpoint 另做 additive slice。
* Case 切换或组件卸载必须停止旧轮询的 UI 更新，避免旧 Case 的 terminal result 污染当前页面。

2026-07-22 验证：UI-state `104/104`、frontend build 通过；真实本地 Web UI 观察到 `planning→running→completed`，并展示 exactly-once Command Tool Call、Evidence ID、terminal artifact 与最终 assistant marker。Legacy 同步 turn 也保持 200 rollback 路径；Turn Artifact 已实际读取 JSON、SHA256、绝对/portable 相对路径，浏览器 console 无 error/warning。后续 default=`codex_runtime` 不改变这些 UI contract，也不替代 M5 portable 或真实 SSD / cross-host Gate。

### 1.2.2 Runtime staged attachment Import v1

AI Console 支持把操作员选择的单个文件先上传为当前 Case 的 staged attachment，再由 Runtime 决定是否导入为 Evidence：

* `POST /api/agent/attachments` 以流式方式保存最多 100 MiB 的文件；`GET /api/agent/attachments` 只列出当前 Case 的附件。
* 上传成功只产生服务端签发的 opaque `ATT-<32 hex>` handle，不立即创建 Evidence，也不向模型暴露 host path。
* Console 显示 `staged / importing / imported / invalid / outcome_unknown` 状态；只有 `imported` 才显示关联 Evidence ID。
* Runtime 先调用 `staged_attachment_list` 获取 handle，再调用 `evidence_import_staged`；模型不能提交 Case、绝对路径、相对路径、Run identity 或 URL。
* Case 切换会刷新列表并使旧异步响应失效，避免旧 Case 的 upload/list 结果污染当前页面。
* `invalid` 表示完整性或输入校验已确定失败；`outcome_unknown` 表示副作用或 Audit mirror 无法被可靠证明，必须人工核对，不能自动重放。
* 既有 Log Import Browser Upload 继续保持“上传并立即导入 raw Evidence”的专家工作台语义，两条路径不得混淆。

#### 1.2.2.1 Conversation Attachment Intake UX v1（2026-08-23）

默认 Composer 现在直接支持：剪贴板截图/文件粘贴、Drag & Drop、`multiple` file picker 与可访问的
上传队列。普通文本粘贴不被拦截；文件 payload 才消费 paste event。用户选择后立即开始 current-Case
上传，但不会自动发送 Agent Turn；队列或 ZIP 用途尚未处理完时 Send 必须禁用。

前端一次最多接受 8 个文件、每个 100 MiB、合计 256 MiB，并发上传最多 2 个。每文件独立显示
queued/uploading/error；零字节、超限、重复选择与部分失败不会伪装为 Evidence。上传结果不确定时不做
自动重试，UI 要求先刷新 Case 材料再重新添加，避免重复副作用。Case generation guard 丢弃旧 Case
异步 UI 结果；已经送达服务端的旧 Case 文件仍由该 Case 的持久化记录与 Audit 管理。

用户界面不再要求理解 `staged attachment`：显示“已添加 / 正在转为 Evidence / Evidence ready /
需核对 / 不可用”，但 tooltip、Evidence ID 与服务端状态仍保持准确。普通材料成功后可生成可编辑的
默认调查草稿；ZIP 必须显式选择安全清单、Evidence Bundle 或 YARA Ruleset，不能静默猜测。

#### 1.2.2.2 Current-Turn Material Tray v1（2026-08-23）

Composer现在只显示“本次消息材料”，不再显示current Case完整attachment history。普通upload/clipboard
成功后自动关联attachment ref；Evidence Bundle成功后关联其bounded Evidence refs。用户可以“从本次消息
移除”，该动作不删除Case文件、Evidence或Audit。完整Case材料仍在“调查详情 / 案件材料”中展示，并可把
`staged|importing|imported`附件重新加入当前selection；`invalid|outcome_unknown`只保留审查状态。

发送时最多8个有序唯一`material_refs`随Chat request提交。服务端验证current Case并持久化到Run
`bootstrap_refs`；terminal Turn在用户消息下显示durable receipt。selection在刷新/Case切换时清空；Agent
request未接受时保留，accepted Run结束后只清除已dispatch refs，Run期间新加入的材料保留给下一条消息。
移动端tray使用bounded内部滚动，Composer高度不再随Case历史数量线性增长。该selection只是focal context，
不是Evidence、confirmed fact、安全审批或独占授权边界。详细设计见
`117_CURRENT_TURN_MATERIAL_TRAY_V1.md`。

### 1.2.3 Runtime Task lifecycle transition v1

AI Console 继续使用通用 Tool Call card 展示 `task_transition`，卡片和 terminal Turn artifact 必须显示 Task ID、from/to status、reason、Evidence/Audit refs，以及 `advisory / workflow state / not confirmed fact` 边界。rejected、`outcome_unknown` 和 terminal Task 不得渲染为成功。

操作员可从 Tool card 核对 Task inspector。`completed` 只表示调查任务完成，不自动显示为 confirmed Claim；`excluded` 当前不可逆，Runtime 只允许作用于当前 Run 自建 Task。现有 Task Board 和人工 transition API 保留。

### 1.2.4 Runtime Evidence-backed Graph hypothesis commit v1

AI Console 的 `graph_hypothesis_commit` Tool card 显示 Graph Node ID、Graph Edge IDs 与 Audit refs，并固定展示 `hypothesis / advisory / not confirmed fact`。只有 completed ToolOutcome 且服务端返回完整 advisory Graph refs 时才渲染成功引用；failed、collision、authority invalid 或 `outcome_unknown` 不得伪装成已提交。

该 Tool 只消费 current-Run prior Evidence-backed hypothesis Claim。Console 不允许操作员或模型提交任意 node/edge JSON，也不把 unverified Hypothesis 显示为 confirmed fact；Graph inspector 继续作为持久化结果和 traceability 的审查入口。

### 1.2.5 Runtime Operator Confirmation v1

AI Console通过case-local Confirmation列表恢复pending、approved、rejected与bounded orphaned cards。pending card必须显示服务端签发的Confirmation ID、question、context、requested action、source Run/ToolCall与Evidence chips，并提供“批准 / 拒绝”；提交期间禁用重复点击，resolved decision不可改判。

resolve成功后只生成固定continuation draft：

```text
Operator resolved confirmation CONF-... as approved.
Call confirmation_status_read for this ID before taking follow-up action.
```

操作员仍需显式点击“继续调查”才创建新Run。resolve请求不得自动执行requested action、自动启动Run或写入Evidence、Claim、Graph、Task、Command；rejected同样允许启动新Run让AI改计划。Case切换或旧异步resolve/list响应不得污染当前页面。

Confirmation是可审计workflow state，不是安全审批gate或confirmed fact。UI只有在bounded、completed、exact `operator_confirmation_request` ToolOutcome中投影server-issued metadata；tamper/conflict不得伪装成pending或resolved成功。

### 1.2.6 Commercial 5A High-risk Action Approval

AI Console 提供独立 `High-risk action approvals` 区域，不能与 conversational
Confirmation 混用。区域显示当前 Action Policy profile、pending / approved /
rejected / expired / consumed / orphaned 状态、risk tier/categories、target、purpose、
Evidence / Task refs、bounded command preview、action digest、30-minute TTL 和
one-action / one-use 语义。

pending record 的批准 / 拒绝 Modal 必须输入 self-declared `operator_label`，可附
decision note，并明确它不是登录身份、RBAC subject、数字签名或双人审批证明。
resolve 只持久化决定，不自动启动 Run 或执行 Command。approved card 只生成
exact-retry 指引；Runtime retry 必须发生在新 Run / 新 durable ToolCall，Direct
Command retry 必须由操作员重新提交完全相同的 command、target、purpose、timeout、
cwd 和 Evidence / Task refs。UI 禁止自动重试。

Command Center 在 HTTP 428 时显示 `approval_id`、risk 和 no-execute guidance；
consumed card 只从 verified result Audit 展示实际 Command / Evidence refs。
orphan、tamper、authority conflict 或 result pending/unknown 不得显示为执行成功。
Action Approval 是 workflow/security state，不是 Evidence、Claim、Graph 或
confirmed fact。

### 1.2.7 Beginner Guided Investigation Start v1（2026-08-24）

真实 Browser 审计确认 First-Run objective handoff存在effect ordering缺陷：pending objective先写入
Composer，随后被空Case draft覆盖，且同Case已被标记为prefill完成。Console现在先等待Run History初始化，
再按“已有process-local draft > pending First-Run objective > 无历史时durable bootstrap objective”恢复，
始终只预填、不自动发送。

无历史Turn且无active Run时，默认面使用三步调查起步引导：描述发生了什么、添加手头材料、发送并跟随
下一步。普通语言模板覆盖只有告警/截图、疑似账号失陷、电脑异常或异常外联；点击只填Composer。材料按钮
复用既有file picker，不新增upload authority。empty-state Composer改为normal flow，避免sticky层遮挡完整引导；
已有Turn/Run后保持既有conversation-first行为。

该面板只读取同Case completed bootstrap objective、Mission Evidence count、可用attachment与本次消息材料；
History读取失败、未解决Run、cross-Case、loading/error、`outcome_unknown`、`invalid`和mixed concern均fail closed。
无材料明确标为可选，回填后聚焦并滚动到Composer；不把attachment解释为Evidence total，不创建Run/Task/
Claim/Evidence，不执行命令或调用LLM。中英文、桌面/390px、无横向溢出和fresh console均须验证。详细契约见
`118_BEGINNER_GUIDED_INVESTIGATION_START_V1.md`。

### 1.2.8 Investigation Next Step Strip v1（2026-08-24）

Console toolbar与Composer之间默认显示一个紧凑的“当前阶段 + 唯一下一步”步骤条，不再要求新手先打开
Investigation Details或理解Mission/Run内部状态。每个状态最多一个CTA；允许动作只包括刷新只读投影、打开
既有详情/Run、打开材料选择器或聚焦Composer，不自动发送、不创建Run/Command/Evidence/Claim，也不调用LLM。

projector按Case identity、loading/error、invalid/degraded、`outcome_unknown`、待人工决定、active Run、材料处理、
blocker、Evidence/attachment漂移、staged material、无Evidence、无Run、delivery与普通continuation顺序fail closed。
History每个Run、poll/resume结果、Confirmation与Action Approval response均在进入UI state前验证current Case；
chat response还必须通过request/run token与Active Case fence。Mission、History、Attachment、Confirmation与Approval
分别维护latest-read epoch，聚合error和loading finalizer在写state前再次验证exact epoch，旧Case或同Case旧读取不得
覆盖较新成功。人工决定完成后重新读取Mission，并由mutation response接管被失效list read的loading生命周期。

步骤条与Composer在真实computed layout中保持相邻，桌面与390px均不得被workbench插入。状态文字使用稳定
`role=status + aria-live=polite + aria-atomic=true`，CTA位于live region外；refresh先把焦点移到稳定status，
open Run聚焦目标区域并尊重reduced-motion。详细契约见`119_INVESTIGATION_NEXT_STEP_STRIP_V1.md`。

## 1.3 现有页面的新定位

现有页面从“操作员主路径”调整为“AI 调用工具后的审查与细节入口”：

* 案件首页：case status 和 timeline inspector。
* 日志导入：手工导入和 mapping 专家工具，同时可被 Agent tool 复用。
* 调查图谱：Graph 和 traceability inspector。
* NAT Trace：NAT preview / commit 细节审查入口。
* Command Center：命令历史、stdout/stderr 和 AI Direct Command inspector。
* AI 建议：后续逐步并入 Console 的 Agent response。
* Investigation Notebook：案件状态和 deterministic review surface，后续可作为 Agent 内部 guidance 来源。
* 报告生成：报告 artifact inspector 和手工导出入口。
* Settings：runtime、MiniMax、Admin、First-Run Readiness 和 handoff 配置入口。

## 2. 页面一：案件首页

显示：

* 案件名称
* 客户名称
* 事件类型
* 当前状态
* 当前最高优先级任务
* 当前阻塞任务
* 当前已确认事实
* 当前待验证假设
* 当前待补充资料
* Evidence / Task / Command / IOC / Graph / Audit 计数
* Task Board，按 `ready`、`waiting_customer`、`completed` 等 status 分组，并支持人工创建、推进和编辑 Task metadata
* 最近 Evidence、Command 和 blocker 摘要

P0 起，案件首页从 `GET /api/cases/{case_id}/status` 读取真实 case.db 聚合状态，不再使用占位计数。

P0 Task Board 支持显式人工创建 Task、推进 Task status、编辑非状态 metadata。进入 `waiting_customer`、`waiting_authorization`、`blocked` 时，UI 必须通过弹窗或二级表单收集 `Blocker Reason`，不能用裸下拉直接提交。

P0 Deterministic Timeline Builder 起，案件首页展示 `Investigation Timeline` 面板。该面板从 `GET /api/cases/{case_id}/timeline` 读取只读 record-level Timeline，按 UTC 系统时间展示 Evidence、Command、Audit 事件，并提供 Evidence / Command / Audit source filters。Timeline 不解析 raw log 内部事件时间，不调用 LLM，不写入 case.db。

## 2.1 P1 Investigation Notebook

P1 Investigation Notebook v1 是案件级只读聚合页面，用于回答“当前调查到哪一步、最近 AI 做了什么、有哪些 blocker、下一步建议是什么”。

页面从 `GET /api/cases/{case_id}/notebook` 读取聚合结果，展示：

* `Current State`：当前 deterministic phase、summary counts、blockers 和 top recommended tasks。
* `Recent AI Context`：最近 Agent Loop context 的 `context_id`、objective、status、Evidence ID、相对路径、SHA256 和 advisory fields。
* `Timeline Highlights`：最近 Timeline events，只展示既有 Timeline 的事件，不重新推断事实。
* `Evidence & Commands`：最近 Evidence、Command、Evidence ID、stdout 相对路径和命令摘要。
* `Advisory Task Drafts`：从 AI context `next_steps` deterministic 投影出的 Task draft。

Notebook 的边界：

* Notebook read 不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax，不执行命令，不写 Graph / Task / Evidence / Command / confirmed fact。
* `AI rationale / summary / next_steps` 只能作为 advisory 展示，不能自动升级为 confirmed fact。
* Task Draft 只存在于 response 中，必须 `requires_explicit_create=true`；只有用户点击 `创建 Task` 时才复用既有 `POST /api/cases/{case_id}/tasks` 创建真实 Task。
* 创建 Task 时 `source=ai_recommendation`，不得自动绑定 `related_evidence_id` 伪造成已确认事实。
* Notebook 是 review surface，不是审批 gate；不阻止 AI Direct Command，不新增命令限制，不默认脱敏。

### 2.2 P1 Customer Request Pack Panel

P1 Customer Request / Interview Pack v1 在 Investigation Notebook 中提供 `Customer Request Pack` 面板。

用户点击 `生成客户询问清单` 后，前端调用 `POST /api/cases/{case_id}/reports/request-pack`，展示：

* request item count；
* Markdown / JSON 相对路径；
* SHA256；
* bounded Markdown preview；
* `report.request_pack.saved` audit action。

UI copy 必须明确：

* `Request Pack 是 advisory`；
* 用于向客户索取缺失资料；
* 不会写 Graph / Task / confirmed fact；
* 客户回复后，应通过 Log Import / Browser Upload / Paste 导入为 Evidence。

该面板不发送邮件、不跟踪客户回复、不自动恢复 Task，也不新增命令限制、审批 gate 或默认脱敏。

### 2.3 P1 Blocker Recovery Link Panel

P1 Customer Reply Import / Blocker Recovery v1 在 Investigation Notebook 中提供 `Blocker Recovery` 面板。用户先通过 Log Import / Browser Upload / Paste 将客户回复导入为 Evidence，再在 Notebook 中填写或选择 blocker Task ID、reply Evidence ID，并点击 `关联回复 Evidence`。

UI 展示 link artifact 相对路径、SHA256、`blocker.recovery.linked` audit 和 `resume_hint`。UI 必须明确：Blocker Recovery Link 是 advisory，不会自动恢复 Task，不会写 confirmed fact。恢复 Task 仍通过现有 Task transition 显式执行。

### 2.4 P1 Web Log Analysis Panel

P1 Web Log Analysis v1 在 Investigation Notebook 中提供 `Web Log Analysis` 面板。

用户先通过 Log Import / Browser Upload / Paste 导入 `web_log` 和 `auth_log` Evidence，再在 Notebook 中运行：

* `运行 Web Log Analysis Preview`
* `写入 Web Log Analysis Artifact`

UI 展示：

* Web events / Auth events / findings / correlations 计数。
* `suspicious_uri`、`http_error_burst`、`auth_failure_burst` finding。
* `web_auth_candidate_path` hypothesis。
* Evidence ID、artifact rel path 和 SHA256。
* `advisory / not confirmed` 边界。

边界：

* Preview 不写 case.db、不写文件、不写 audit。
* Commit 只写 derived artifact 和 `web_log_analysis.committed` audit。
* 不调用 MiniMax，不执行命令。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* 不声明 compromise。

### 2.5 P1 Local RAG / Evidence Pack Panel

P1 Local RAG / Evidence Pack v1 在 Investigation Notebook 中提供 `Evidence Pack query` 面板。用户输入 IOC、IP、主机名、Evidence ID 或调查关键词后，前端调用 `POST /api/cases/{case_id}/evidence-pack/retrieve`。

UI 展示：

* rank、score、source type、source ref 和 Evidence IDs；
* matched terms、case-local rel path、bounded snippet；
* `advisory / not confirmed` 边界；
* retrieval warnings，例如 credential-looking artifact skipped。

边界：

* Evidence Pack 检索只读，不写 Graph / Task / Evidence / Command / Audit。
* 不调用 MiniMax，不执行命令，不作为审批 gate，不新增命令限制或默认脱敏。
* 命中结果只用于恢复调查上下文和辅助 AI prompt，不自动升级为 confirmed fact。

### 2.6 P1 Investigation Review Export Panel

P1 Investigation Review Export v1 在 Investigation Notebook 中提供 `Investigation Review` 面板。用户点击 `生成调查复盘` 后，前端调用 `POST /api/cases/{case_id}/reports/review`，生成 deterministic JSON + Markdown review artifact。

UI 展示：

* review id；
* JSON / Markdown 相对路径；
* SHA256；
* trace path / timeline / confirmed facts / hypotheses 计数；
* `not confirmed` 与 `no image rendering` 边界。

边界：

* Review artifact 是调查复盘数据，不是最终客户正式报告。
* 只聚合当前 Case 已落盘 Graph、Timeline、Evidence、Task、Command、Audit 和 case-local artifacts。
* 不调用 MiniMax，不执行命令。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* v1 明确不做 graph image、browser capture、Playwright 或视觉渲染。
* Confirmed Facts 必须有 Evidence ID；Hypotheses / blockers / advisory findings 必须保持 `confirmed_fact=false`。

### 2.7 P1 Linux Quick Triage Panel

P1 Linux Quick Triage Analysis v1 在 Investigation Notebook 中提供 `Linux Quick Triage` 面板。

用户先通过 Log Import / Browser Upload / Paste 导入 `linux_processes`、`linux_network`、`linux_cron`、`linux_systemd` 和 `auth_log` Evidence，再在 Notebook 中运行：

* `运行 Linux Triage Preview`
* `写入 Linux Triage Artifact`

UI 展示：

* process / network / cron / systemd / auth / findings / hypotheses 计数。
* `linux_suspicious_process_path`、`linux_suspicious_outbound_connection`、`linux_suspicious_listener`、`linux_cron_persistence`、`linux_systemd_persistence`、`linux_auth_failure_burst` finding。
* Evidence ID、artifact rel path、SHA256 和 audit action。
* `offline parser`、`no SSH`、`no command execution`、`advisory / not confirmed` 边界。

边界：

* Preview 不写 case.db、不写文件、不写 audit。
* Commit 只写 derived artifact 和 `linux_triage_analysis.committed` audit。
* 不调用 MiniMax，不执行命令。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* 不声明 compromise。

### 2.8 P1 Final Report Draft Panel

P1 Advanced Report Template / Polish v1 在 Investigation Notebook 中提供 `最终报告草稿 / Final Report Draft` 面板。

UI 提供：

* `报告模板 / Report Template`；
* `Full` / `Brief` deterministic variants；
* 生成 Markdown / DOCX / PDF；
* `DRAFT - 待人工复核`；
* `Confirmed Facts require Evidence ID`；
* `No image rendering`；
* 生成结果中的 variant、report_id、schema_version、rel path、SHA256 和 audit action。

边界：

* 不调用 MiniMax 或其他 LLM。
* 不执行命令。
* 不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* 不生成 graph image、browser capture、Playwright screenshot、logo、封面美术或出版级模板。
* Confirmed Facts 必须 Evidence ID backed；Hypotheses / blockers / advisory findings 不能被升级为 confirmed fact。

### 2.9 P1 Investigation Workflow Guidance v1

P1 Investigation Workflow Guidance v1 在 Investigation Notebook 顶部提供一个紧凑只读面板，回答“当前调查在哪一步、下一步建议做什么、为什么这样建议、需要哪些客户补充资料”。

Guidance 来源必须是当前 Case 的已落盘状态：

* Case Status / summary counts；
* Task blockers / top recommended tasks；
* Recent Evidence / Recent Commands；
* Recent AI Context；
* Timeline Highlights；
* Archive / Readiness 相关状态；
* 已存在 request pack、review、final draft 或 archive artifact。

返回内容建议包含：

* `current_phase`；
* `recommended_next_actions`；
* `blocking_reasons`；
* `required_inputs`；
* `task_refs`、`evidence_refs`、`context_refs`、`artifact_refs`；
* `advisory=true` 与 `confirmed_fact=false` 边界。

边界：

* 只读聚合，不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax / LLM，不执行命令。
* 不自动创建 Task，不自动恢复 blocker，不自动运行 Request Pack / Report / Archive。
* 不重构 Investigation Notebook，不做 wizard engine 或审批 gate。
* 不把 AI rationale、heuristic finding、advisory draft 或 blocker context 升级为 confirmed fact。

当前实现：

* Backend 在 `GET /api/cases/{case_id}/notebook` 中返回 `workflow_guidance`。
* Frontend 在 Investigation Notebook 顶部展示 `Workflow Guidance` 面板。
* Focused tests 已覆盖 blocker / ready task / empty case fallback、advisory / not confirmed、requires explicit operator action 和 Notebook read-only 语义。

### 2.10 P1 Operator Workflow Checklist v1

P1 Operator Workflow Checklist v1 在 Investigation Notebook 顶部展示端到端操作员流程阶段，用于回答“整个现场流程哪些已经完成、哪些正在推进、哪些等待人工检查”。

Checklist 来源必须是当前 Case 的已落盘状态：

* Case Status / summary counts；
* Task blockers / top recommended tasks；
* Recent Evidence / Recent Commands；
* Recent AI Context；
* Audit actions，例如 `report.request_pack.saved`、`blocker.recovery.linked`、`web_log_analysis.committed`、`report.review.saved`、`report.final_draft.saved`、`case.archive.exported`。

返回内容包含：

* `schema_version=traceusb.operator_checklist.v1`；
* `current_phase`；
* `stages`；
* 每个 stage 的 `done / active / pending / manual_check` 状态；
* 每个 stage 的 `target_section`、`target_label` 和可选 `target_panel`，用于提示操作员下一步应打开哪个现有工作台；
* `task_refs`、`evidence_refs`、`context_refs`、`audit_actions`；
* `advisory=true` 与 `confirmed_fact=false` 边界。

固定阶段包括：

* `first_run_readiness`：系统级 readiness，不从 Notebook 调用 readiness endpoint，显示为 `manual_check`。
* `case_started`。
* `evidence_intake`。
* `analysis_traceability`。
* `task_and_blocker_control`。
* `customer_request_and_blocker_recovery`。
* `ai_context_and_command_review`。
* `investigation_review`。
* `final_report_draft`。
* `archive_handoff`。

边界：

* 只读聚合，不写 case.db、不写文件、不写 audit。
* 不调用 MiniMax / LLM，不执行命令。
* 不调用 `GET /api/system/readiness`；readiness 必须由操作员在 Settings 手动确认。
* 不自动创建 Task、不自动恢复 blocker、不自动运行 Request Pack / Report / Archive。
* 不做 wizard engine、审批 gate 或新的 workflow state machine。
* 不把 advisory、AI rationale、heuristic finding 或 blocker context 升级为 confirmed fact。

当前实现：

* Backend 在 `GET /api/cases/{case_id}/notebook` 中返回 `operator_checklist`。
* Backend 为每个 stage 返回只读 navigation hint，例如 Settings、Log Import、Graph、Command 或 Notebook panel。
* Frontend 在 `Workflow Guidance` 下方展示 `Operator Workflow Checklist` 面板，并提供 `打开工作台` 按钮滚动到现有 section；按钮只做本地 UI 导航，不调用 API、不写入状态。
* 左侧导航包含 `Notebook`，便于操作员从任意页面回到 workflow review surface。
* Focused tests 覆盖 empty case、blocker / AI Context、report / archive audit tracking、stage navigation hints、advisory / not confirmed 和 Notebook read-only 语义。

### 2.11 P1 Case Evidence Bundle History Inspector v1

Investigation Notebook 的 `Case Evidence Bundle` 面板除手工生成新 snapshot 外，还自动加载 current Case 的历史列表，并提供显式刷新。手工 export 成功后必须重新加载列表；Case 切换或旧异步响应不得污染当前页面。

每个历史项展示：

* bundle ID、created_at、status、copied / manifest-only counts；
* manifest JSON / Markdown / ZIP 的 portable relative path 和 SHA256；
* authoritative Audit ID、warnings 与 `download_verifies_sha256`；
* JSON / Markdown bounded Preview；
* `ready` snapshot 的 JSON / Markdown / ZIP 下载入口。

Preview 复用现有 `ArtifactViewerDrawer`。`invalid / incomplete / unverified` snapshot 只允许 diagnostic manifest preview，不把它渲染为可正式交付的下载成功；正式下载必须走服务端 Audit authority 与 SHA256 Gate。History read 不生成 bundle、不写 Audit / Graph / Task / Evidence / Command / confirmed fact，不调用 LLM，也不新增 Runtime Tool。

### 2.12 P1 Offline Investigation Handoff v1

AI Investigation Console提供紧凑的`离线调查接力`入口；Investigation Notebook提供
完整的export/history/download工作台。两处复用同一个后端服务和React组件，不通过
UI macro拼接既有页面动作。

导出前必须显示一次明确确认：操作完全在本地进行，不调用MiniMax、不执行新Command，
但完整Case Archive可能包含未脱敏客户Evidence。确认后生成append-only snapshot，
展示Handoff ID、Case Archive文件数/总字节、开放快照counts、ZIP SHA256与下载入口。

History按`ready / degraded`显示可理解的双语状态；`invalid_path`、`incomplete`、
`invalid_manifest`、`unverified_audit`和`integrity_metadata_mismatch`不得直接向操作员
暴露为无解释的内部code。History请求成功后清除旧错误；Case切换、disabled状态或
active Agent Run出现时关闭尚未确认的modal并再次fail closed检查，避免导出含活动
ToolCall的自引用Case Archive。

Settings与Case Archive restore并列提供Handoff ZIP恢复。恢复前说明same-version、
existing Case 409拒绝覆盖，以及外部AI生成的建议不会自动成为Evidence或confirmed
fact；恢复成功后刷新Settings和Case列表。`zh-CN`为默认语言，`en-US`覆盖确认、
loading、empty、ready、degraded、409和通用失败状态。

## 3. 页面二：日志导入

功能：

* 本机路径导入文件
* 手工粘贴文本
* 选择日志类型
* 自动识别字段
* 手动字段映射
* 预览解析结果
* 确认导入
* 生成证据 ID

P0 当前实现：

* 支持路径导入和粘贴文本；P1 Browser File Upload Import v1 进一步支持浏览器单文件上传；P1 ZIP Bundle Import v1 支持上传一个 ZIP 日志包并逐条导入 raw Evidence。
* 支持受控 `source_type` 下拉，保护 NAT Trace 所依赖的 `firewall_log`、`router_nat`、`dhcp_inventory` 契约。
* 导入后展示 Evidence ID、SHA256、存储路径、raw preview 和 IOC summary。
* IOC 默认是 candidate；用户人工点击后才加入 Graph `ClueNode`。
* P0 已提供最小 Field Mapping UI：在 Log Import 页面选择源 CSV Evidence、Target Source Type，填写 manual `column_map`、`timezone` 和可选 `time_format`，先 Preview 再 Apply。
* P0 已提供 case-local Mapping Template v1：用户可以把当前字段映射保存为当前案件模板，也可以套用当前案件模板来预填 Field Mapping 表单；模板不会自动 Preview 或 Apply Mapping。
* P1 Built-in Generic Mapping Template v1 在 Field Mapping UI 中提供 `内置通用模板 / Built-in Generic Template` 选择器。模板基于 TraceUSB synthetic samples，只做表单预填，统一标记 `verified_vendor=false`，不代表真实 vendor support；套用后仍必须 Preview，再手动 Apply Mapping。
* P1 Header Auto Detection / Mapping Preview Assist v1 在 Field Mapping UI 中提供 `Header Assist`。用户选择 CSV Evidence 后可生成 deterministic header suggestion，并预填 `Target Source Type`、`column_map`、`timezone` 和 `time_format`；该动作不调用 LLM、不自动 Preview、不自动 Apply Mapping、不声明真实 vendor support、不写 Graph / Task / Command / confirmed fact。
* P1 Rich Field Mapping Wizard v1 在 Field Mapping UI 中提供 `通用映射向导 / Generic Mapping Wizard`，支持 `regex_extract`、`split_part`、`merge`、`value_map` 四类 deterministic generic transforms，并展示 `Transform Preview Diff` 和 `transform_warnings`。该能力不是 vendor-certified support，不调用 LLM，不自动 Preview / Apply，不写 Graph / Task / Command / EvidenceRecord / confirmed fact；Apply 后仍生成 Derived normalized CSV 并保留源 Evidence ID lineage。
* P1 Browser File Upload Import v1 在 Log Import 页面提供 `浏览器上传 / Browser Upload` tab。用户选择单个文件后，后端将文件流式写入当前 case imports/uploads，再复用 raw Evidence import pipeline。上传不会自动写 Graph / Task / confirmed fact。
* P1 ZIP Bundle Import v1 在 Log Import 页面提供 `ZIP 包导入 / ZIP Bundle Import` tab。用户选择一个 ZIP 后，后端将源 ZIP 保存到当前 case imports/bundles，安全解压普通文件，逐条复用 raw Evidence import pipeline，并返回 Bundle Manifest、imported Evidence 列表、skipped entries 和 warnings。ZIP Bundle Import 不自动写 Graph / Task / confirmed fact。
* 多 ZIP 批量、nested ZIP 递归、per-file source_type 推断、拖拽上传、上传进度条、真实 vendor-certified template library、自动厂商识别、AI column guessing、跨案件模板管理、batch mapping、复杂脚本式 ETL、EVTX ZIP 批量导入和完整时间线归一化延后。

## 3.2 Scenario Validation Workbench

P1 Scenario Validation Workbench v1 在 Scenario Import 页面显示内置 scenario 的 `topology.json`、`golden_assertions.json`、文件清单和 expected semantics。

对于 `multi-hop-trace-002`，UI 必须明确展示 `ambiguous_downstream_hosts = PASS`：该复杂合成场景的正确结果是 blocker / `waiting_customer`，而不是 confirmed downstream host edge。

对于 `multi-hop-trace-003`，UI 必须明确展示 `complex_cross_type_blocker` synthetic lab 语义：该场景覆盖 multi-subnet NAT、Web/Auth 和 Linux triage；正确结果是 blocker + hypothesis / `not confirmed`，不得生成 confirmed compromise，也不得污染当前 Active Case。

用户可以显式点击 `运行 Golden Verify`。该动作调用后端 verify endpoint，在隔离 Verification Case 中运行真实 Scenario Load 和 NAT Trace preview / commit，再根据 golden assertions 返回验证结果。默认清理 Verification Case，不写入当前 Active Case，不调用 MiniMax，不执行主机命令。

## 3.3 Evidence Search 工作台

功能：

* 按 `query` 搜索当前 Active Case 的 Evidence metadata、IOC summary 和 bounded raw content。
* 支持 `source_type` filter 和 `limit`。
* 展示 `matched_fields`、raw snippets、`stored_rel_path`、`stored_abs_path`、SHA256、skipped summary 和 truncated 状态。
* 每条搜索结果可以打开只读 Evidence Traceability Drawer。

约束：

* Evidence Search 是 read-only navigation，不写 Graph、Task、Evidence、Command 或 Audit。
* Search hit 只用于定位原始 Evidence，不构成 confirmed fact。
* 不调用 MiniMax，不执行命令，不默认脱敏。

## 3.4 Artifact / Command Output Viewer

P1 Artifact / Command Output Viewer v1 提供跨页面复用的 `Artifact Viewer` drawer，用于在浏览器内只读查看当前案件内的原始 Evidence、Command stdout、Command stderr、Command evidence JSON 和已知 case-local artifact 路径。

初始接入点：

* `CommandOutput`：打开 stdout、stderr 和 command evidence JSON。
* `CommandCenter`：在 Agent Loop step 中打开 stdout、stderr 和 evidence JSON。
* `Evidence Search`：从搜索命中打开 raw Evidence。
* `Investigation Notebook`：从 recent Evidence / recent Command 打开 raw Evidence、stdout 和 stderr。

边界：

* 仅支持 typed reference：`evidence_id`、`command_id`、当前案件内 `rel_path`。
* 使用 offset / limit bounded read；大文件通过 `Load next chunk` 分段读取。
* 路径必须限制在 `cases/<case_id>/` 内；不提供任意文件浏览器。
* binary artifact 只展示 metadata，不做 inline decode。
* 不调用 MiniMax，不执行命令，不写 Graph / Task / Audit，不创建 EvidenceRecord。
* Initial Full-Access Prototype 阶段不默认脱敏原始内容，但不得显示、记录或读取 `MiniMax_API_KEY`、`.env` 或系统配置路径。

## 4. 页面三：采集执行

功能：

* 选择本机采集
* 选择 Windows Playbook
* 输入或查看 AI 生成的 Windows 命令
* 启动 AI Direct Command Agent Loop
* 启动 Windows Quick Triage Playbook
* 展示采集内容
* 展示命令、shell、工作目录
* 执行进度展示
* stdout / stderr / exit code 输出展示
* 生成证据 ID
* 展示 Agent Loop 每一步 status、command_id、Evidence ID、stdout/stderr snippet 和 Progress Note
* 展示 `Context / Review Workbench`，包括 `context_id`、context artifact 相对路径、SHA256、`ai.context.saved` audit 和最近 Agent Loop context 列表
* 展示 Quick Triage 每一步 status、command_id、Evidence ID、manifest Evidence 和 Progress Note
* 提供 `使用 Evidence Pack context` opt-in 控件和可选 `evidence_pack_query`，用于把当前 Case 的 compact Evidence Pack 注入 Agent Loop prompt

P1 AI Direct Command Context / Review Workbench v1 起，Command Center 必须明确提示 `AI rationale / next_steps 是 advisory`，不能把 AI rationale、summary 或 next_steps 直接展示为 confirmed fact。用户需要回到 Evidence ID、Command record、stdout/stderr artifact 和 Graph traceability 来确认事实。

P1 Evidence Pack context 起，Command Center 必须明确提示 Evidence Pack refs are `advisory / not confirmed`，该 context 不会自动写 Graph / Task / confirmed fact，也不会改变 AI Direct Command 的 Full-Access Prototype 执行边界。

## 5. 页面四：调查图谱

功能：

* 展示 IP、主机、设备、证据、任务、假设关系
* 展示节点状态
* 展示阻塞原因
* 支持点击节点查看详情
* 支持从节点创建任务
* 支持合并重复节点
* 支持标记节点为排除

P0 起，调查图谱从 Case Read API 读取已持久化的 Graph、Evidence、Task 与 Command，而不是只依赖样例导入接口的同步返回。用户刷新浏览器后，页面必须能通过 `case_id` 重新加载已落盘案件状态。

P0 Deterministic Triage Correlation 起，调查图谱页面提供 `执行 Triage Correlation` preview 与 `写入 Graph` 操作。该操作基于已落盘 Windows netstat/process Evidence 或 Quick Triage command stdout，把 host/process/IOC 的 high-confidence deterministic match 写入带 Evidence ID 的 Graph edges；不调用 LLM，不把 medium / ambiguous 结果写成 confirmed fact。

P0 Evidence Traceability Workbench 起，调查图谱支持点击 Graph edge 打开 `Traceability Drawer`。Drawer 显示 Evidence ID、SHA256、stored_abs_path、stored_rel_path、related Command、Audit Events、Confirmed Facts、Hypotheses 和 Deterministic Explanation。该 Drawer 只读，不执行命令，不调用 LLM，不写入 Graph / Task / Audit。

P0 Persistence Analyzer 起，调查图谱页面提供 `执行 Persistence Analysis` preview 与 `写入 Persistence Graph` 操作。该操作基于已落盘 Windows Quick Triage persistence Evidence 或 scenario fixture Evidence，解析 services、startup commands、Run / RunOnce 和 scheduled tasks，分开展示 Confirmed Matches、Hypotheses、Blockers 和 Evidence ID。写入 Graph 时只提交 high-confidence 且有 Evidence ID、现有 Graph clue/process 上下文的 persistence matches；heuristic suspicious finding 保持 Hypothesis，不写成 confirmed fact。写入后的 `EDGE-PERSIST-*` 可继续通过 Traceability Drawer 回溯证据链。

## 6. 页面五：NAT Trace 回溯

功能：

* 输入或选择 `case_id`
* 输入可选 `Foreign IOC`、`Public Egress IP`、`Router Interface` 和时间窗
* 基于已导入 Evidence 执行 preview
* 展示下游主机候选、confidence、Evidence ID 链、raw rows 和 blockers
* 高可信唯一匹配时允许写入 Graph / Task / Audit
* 无匹配或多候选时展示 blocker，不把候选写成确认事实

## 7. 页面六：任务看板

任务按状态分组：

* 推荐执行
* 待执行
* 执行中
* 等待客户
* 等待授权
* 已完成
* 已排除

每个任务显示：

* 任务 ID
* 任务说明
* 关联线索
* 关联证据
* 优先级
* 风险等级
* 阻塞原因
* 下一步操作

## 8. 页面七：AI 建议

AI 建议必须结构化展示：

* 当前态势
* 已证实事实
* 高可信推断
* 待验证假设
* 待补充资料
* 推荐下一步
* 推荐命令
* 命令执行结果摘要
* 引用证据

P0 当前实现：

* AI 建议页面调用 `POST /api/ai/recommendations`，基于当前共享 `case_id` 生成 Case-aware Recommendations。
* 页面展示结构化结果：已证实事实、High Confidence Judgments、待验证假设、待补充资料、Recommended Tasks、Recommended Commands、Evidence Refs 和 Warnings。
* 页面显示 JSON / Markdown artifact 相对路径，便于现场人员追溯案件工作区中的落盘结果。
* 该页面默认只展示 advisory，不自动创建 Graph 节点或执行 Recommended Commands。
* 从 AI Recommendations 创建 Task 必须由用户点击 `创建 Task` 触发，创建时 `source=ai_recommendation`，不会自动关联 Evidence、创建 Graph 节点或自动执行命令。
* P1 起提供 `使用 Evidence Pack context` opt-in 控件和可选 `evidence_pack_query`；默认关闭，启用后只把 compact Evidence Pack 注入 prompt，并在结果中展示 Evidence Pack refs 的 `advisory / not confirmed` 语义。

## 9. 页面八：报告生成

功能：

* 阶段性报告
* AI 阶段推进记录
* 最终报告
* 证据清单
* 操作审计
* 待补充问题
* 导出 Word / PDF / Markdown

AI 阶段推进记录页面应优先显示最近一次真实 Agent Loop 返回的 `progress_note`。如果当前浏览器会话尚未运行 Agent Loop，则可以回退展示 sample Progress Note，并明确标注为示例。

P0 起，如果当前浏览器会话没有最新 Agent Loop / Quick Triage Progress Note，AI 阶段推进记录页面应从 `GET /api/cases/{case_id}/status` 读取 `progress_note_markdown`，基于已落盘 Evidence、Task、Command、Graph 与 Audit deterministic 重建上下文。

P0 AI 阶段推进记录页面支持保存 deterministic Progress Note artifact，调用 `POST /api/cases/{case_id}/reports/progress-note`，并展示返回的相对路径。

## 10. 页面九：Settings

功能：

* 显示 MiniMax 配置状态
* 检查 `MiniMax_API_KEY` 是否存在
* 显示当前 `TRACEUSB_HOME` 与固定 `cases_root`
* 从现有案件中选择并保存 Active Case
* 显示当前运行权限：管理员 / 普通用户
* 显示后端服务地址
* 显示默认 Agent Loop 最大步数
* 配置命令输出展示策略

P0 Settings 已实现 Active Case 选择与持久化：页面展示当前 `TRACEUSB_HOME`、固定 `cases_root`、MiniMax 配置状态、管理员权限、Agent Loop 最大步数、当前 `active_case_id` 和可用案件列表。用户只能从现有案件中选择 Active Case 并保存到 `TRACEUSB_HOME/config/runtime_settings.json`；P0 不提供任意外部 `cases_root` 选择器。

P1 Settings 已增加Offline Investigation Handoff restore：只接受ZIP上传并由服务端执行
固定7-member、component SHA256、嵌套Case Archive与same-version Gate；前端不解压、
不改写Case内容，也不自动覆盖或切换已有Case。

## 11. Command 输出策略

命令 stdout / stderr 原文必须完整落盘。

UI 默认展示：

* 命令文本
* exit code
* 执行耗时
* stdout 前后片段
* stderr 前后片段
* 原始输出文件路径
* evidence_id

## 12. 本模块验收标准

1. 用户可以通过 UI 完成新建案件、导入日志、运行采集、查看 AI 建议、生成报告。
2. 用户可以看到每个 AI 结论对应的证据 ID。
3. 用户可以看到任务为什么被阻塞。
4. 用户可以补充客户资料并恢复阻塞任务。
5. 用户可以查看 AI 生成的命令、完整输出和对应 evidence_id。
6. 界面不能只提供聊天框，必须有任务、证据、命令和图谱工作台。
7. 无网络或MiniMax不可用时，操作员仍能从Console/Notebook导出完整Handoff，并在
   新TraceUSB Home的Settings中恢复；另一AI只能把开放快照作为只读材料。
7. UI 可以显示管理员权限状态、MiniMax 配置状态和案件工作区目录。
8. UI 可以展示 AI 阶段推进记录，用于说明当前调查进展、瓶颈和下一步建议。
9. UI 可以运行 NAT Trace preview，并在高可信唯一匹配后写入 Graph / Task / Audit。
10. UI 可以启动 AI Direct Command Agent Loop，并展示每一步 Command、Evidence ID、status 与真实 Progress Note。
11. UI 可以在 Agent Loop 完成后展示 Context / Review Workbench，显示 `context_id`、context artifact、SHA256、`ai.context.saved` audit，并标明 AI rationale / next_steps 是 advisory。
12. Graph、NAT Trace、Command Center 和 Progress Note 使用共享 `case_id`。
13. UI 可以启动 Windows Quick Triage Playbook，并展示每一步 Command、Evidence ID、manifest Evidence、completed task 和真实 Progress Note。
14. 案件首页可以展示真实 Case Status、Task Board、Top Recommended Tasks、Blockers、Recent Evidence 和 Recent Commands。
15. AI 阶段推进记录页面刷新后仍可从 case.db 重建真实 Progress Note，不依赖浏览器会话缓存。
16. UI 可以通过日志导入页面导入真实 CSV / JSON / TXT 或粘贴文本，展示 IOC summary 和 raw preview。
17. UI 可以按案件搜索 Evidence metadata、IOC summary 和 bounded raw content，并从命中结果打开 Evidence Traceability Drawer。
18. UI 可以在日志导入页面对已导入 CSV Evidence 执行 Field Mapping preview/apply，展示 missing fields、Derived normalized CSV、Mapping Profile、源 Evidence ID、SHA256 和 Audit ID，并在 Active Case 切换时清空 mapping 状态。
19. UI 可以在日志导入页面保存 case-local Mapping Template，并套用模板预填字段映射；套用模板后仍必须运行 Preview，再手动 Apply Mapping。
20. UI 可以在日志导入页面对已导入 CSV Evidence 运行 `Header Assist`，只预填 Field Mapping 表单并展示 confidence、warnings 和 no-side-effect 语义；Preview 和 Apply 仍必须人工触发。
21. UI 可以在日志导入页面通过 `浏览器上传 / Browser Upload` 选择单个文件上传为 raw Evidence，并展示 Evidence ID、SHA256、raw preview、IOC summary 和路径信息。
22. UI 可以在日志导入页面通过 `ZIP 包导入 / ZIP Bundle Import` 上传单个 ZIP 日志包，并展示 Bundle Manifest、imported Evidence、skipped entries、SHA256、路径信息和 warnings。
23. UI 可以展示 `Investigation Notebook` 页面，聚合 Current State、Recent AI Context、Timeline Highlights、Evidence & Commands 和 Advisory Task Drafts；Notebook read 不写 Graph / Task / Audit，Task Draft 必须由用户显式点击后才创建 Task。
24. UI 可以在 Investigation Notebook 中生成 Customer Request Pack，展示 request item 数量、Markdown / JSON 路径、SHA256 和 advisory / confirmed fact 边界。
25. UI 可以在 Investigation Notebook 中运行 Web Log Analysis Preview / Commit，展示 finding、correlation、Evidence ID、artifact 路径和 `advisory / not confirmed` 边界。
26. UI 可以在 Investigation Notebook 中检索 Evidence Pack，并在 AI Recommendations / Command Center 中显式选择 `使用 Evidence Pack context`；检索结果和注入 context 均标明 `advisory / not confirmed`，不写 Graph / Task / confirmed fact。
27. UI 可以在 Investigation Notebook 中生成 Investigation Review Export，展示 JSON / Markdown 路径、SHA256、trace path / timeline / confirmed facts / hypotheses 计数，并明确 `not confirmed` 与 `no image rendering` 边界。
28. UI 可以在 Investigation Notebook 中运行 Linux Quick Triage Preview / Commit，展示 Linux process / network / cron / systemd / auth finding、Evidence ID、artifact 路径和 `offline parser / no SSH / no command execution / advisory / not confirmed` 边界。
29. UI 可以在日志导入页面使用 `通用映射向导 / Generic Mapping Wizard` 配置 `regex_extract`、`split_part`、`merge`、`value_map` deterministic transforms，Preview 时展示 `Transform Preview Diff` 和 `transform_warnings`，套用模板只预填表单且不会自动 Preview / Apply，Apply 后保留 source Evidence lineage 并且不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
30. UI 可以在 AI Investigation Console 上传 Case-bound staged attachment，明确展示“尚未成为 Evidence”、状态和 imported Evidence ID；Case 切换不得显示旧异步结果。
31. UI 可以通过通用 Tool Call card 展示 `task_transition` 的 from/to、reason、Evidence/Audit refs 和 workflow-state-not-confirmed-fact 边界。
32. UI 可以恢复case-local Confirmation cards，完成pending→approved/rejected并生成固定continuation draft；resolve不自动执行requested action，操作员必须显式启动新Run，decision不得显示为confirmed fact。
33. UI 可以在 Investigation Notebook 自动发现当前 Case 的 Evidence Bundle snapshots，按 status 展示 warnings，复用 Artifact Viewer 预览 manifest，并只为 `ready` snapshot 提供经服务端 Audit/SHA256 Gate 的三类下载。
34. UI 可以在独立 High-risk Action Approval 区域显示 commercial 5A profile、风险、target、refs、TTL、one-use 和 bounded command preview；self-declared operator label Modal 只 resolve，不自动执行。
35. Command Center 可以处理 HTTP 428 并明确显示 Command 未执行，批准后只能由操作员发起 exact retry；orphan/tamper/expired/unknown 不得渲染为成功。

---
