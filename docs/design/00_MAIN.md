# TraceUSB 产品架构设计书 v0.1

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 文档用途

本文档用于指导 Codex 协助开发一个名为 TraceUSB 的产品原型。
TraceUSB 是一个运行在 U 盘或移动 SSD 上的便携式 AI 应急溯源与活体取证 Agent，用于授权的线下应急响应场景。

本项目当前阶段目标是先开发一个权限充分、能力完整、便于快速验证真实应急流程的原型系统。
初始原型阶段不提前收紧命令执行、敏感数据显示、云端 LLM 调用等能力边界；后续产品化阶段再基于真实使用反馈做安全减法。

**可移动、可审计、证据链驱动、AI 对话主控、AI 可直接执行主机命令并调用调查工具的应急溯源原型系统。**

Codex 在开发时必须以本文档和 [16_CONFIRMED_DECISIONS.md](16_CONFIRMED_DECISIONS.md) 中的最新确认决策为准。若旧章节与最新确认决策冲突，以最新确认决策为准。

---

## 主文档索引与约束

## 1. 产品一句话定义

TraceUSB 是一个运行在 U 盘或移动 SSD 中的便携式 AI 应急溯源 Agent。
它可以在授权环境下插入 Windows 10 / Windows 11 主机或日志导出主机，通过 AI 对话主控整理目标、规划调查、调用导入/分析/命令/报告等工具，执行高权限主机命令、维护案件调查图谱、分析证据缺口，并给出下一步应急溯源行动建议。

## 2. 产品核心场景

典型场景如下：

上级通报某境外 IP 与客户网络存在异常通信。
应急人员将通报文件、服务器流量日志、防火墙日志、路由器日志或主机采集结果导入 TraceUSB。
TraceUSB 自动识别 IOC、IP、主机、设备、时间范围和日志来源，并构建调查图。

如果发现某条日志显示境外 IP 与某内网 IP 通信，系统需要判断这个 IP 是终端、服务器、路由器、防火墙接口、NAT 地址还是未知资产。

如果当前证据不足，例如只知道该 IP 属于某路由器，但缺少路由器下挂主机、管理地址、所在机房、登录方式、账号权限等信息，系统需要创建一个“等待客户补充资料”的阻塞节点，并继续推进其他可执行线索。

如果后续拿到路由器日志，系统应恢复该节点，继续分析 NAT 映射、下游主机、通信时间线和可能的涉事主机。

最终，系统应能够输出阶段性结论、证据链、待验证假设、下一步行动建议和应急溯源报告草稿。

2026-07-04 用户确认产品交互范式调整：TraceUSB 后续默认入口应是 `AI Investigation Console`，用户通过自然语言与 AI 对话，AI 自己规划并调用现有工具推进调查。既有多页面工作台继续保留，但定位调整为 inspector / viewer / settings，不再作为操作员必须手工编排全部步骤的主路径。

2026-07-24 用户确认 GitHub 开源 / 求职作品集方向：第一版闭环止于 Evidence-backed conclusion、报告与处置建议，首批重点用户为安全服务公司的现场应急人员。TraceUSB 仓库采用 Apache License 2.0；首次 GitHub 发布只公开源码，不附带 unsigned `TraceUSB.exe`、portable ZIP 或其他 Windows binary。公开源码与公开 Windows binary 必须分成独立 Gate；current tree / full Git history、客户数据、第三方许可证和发布声明未通过 public-readiness 审计，且未获得用户最终批准前，不得把 private repository 直接改为 public。详细边界见 [16_CONFIRMED_DECISIONS.md](16_CONFIRMED_DECISIONS.md) 第 18–21 节。

2026-08-09 Serial Read Batch 3B remediation 已通过 local/source/packaged synthetic Gate：统一 evidence `build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，required=`13/13 true`。该证据覆盖 serial two-read durable cut-point、live process path/parent/creation-time 与持有式 process handle、Runtime/Backend/Listener failure、clean launcher stable process/port tree、post-kill production lease expiry/startup recovery；`serial_read_batch_v1` 仍 disabled、生产默认 `REJECT`，不扩大为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、签名或 public binary。

2026-07-24 根据匿名真实人机协同调查复盘形成产品研究结论：TraceUSB 定位为“AI 主控、Evidence-constrained、Human-as-Field-Interface”的便携式调查系统。Agent 自动化 durable context、Tool execution、Evidence/Task/Audit 和报告链；Operator 继续承担物理访问、设备操作、授权、事实确认和最终交付。参考工作流见 [26_HUMAN_AI_INVESTIGATION_WORKFLOW.md](26_HUMAN_AI_INVESTIGATION_WORKFLOW.md)；其 synthetic Golden Scenario 已于 2026-07-26 按 [31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md](31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md) 完成 verified implementation。

## 3. 初始原型边界

初始原型优先做出最高权限、能力完整、可观察、可迭代的应急溯源工作台。

1. AI 允许在目标 Windows 主机上生成并执行任意系统命令。
2. 证据、日志、命令输出和报告草稿默认不脱敏。
3. 云端 LLM 使用 MiniMax，API Key 从环境变量 `MiniMax_API_KEY` 读取。
4. UI 完整支持 `zh-CN` 与 `en-US`，默认 `zh-CN`；中文界面可保留 English security terms。
5. 运行平台优先 Windows 10 / Windows 11。
6. 后续产品化阶段再评估命令限制、脱敏、审批、白名单和安全减法。
7. 所有关键结论仍应尽量引用 evidence_id，避免 AI 推断被误读为已证实事实。

商业版 / 公开稳定版的产品化目标已经确认为高风险动作策略 5A：读取、Evidence 检索和普通采集可自动执行；改变主机状态的动作必须确认；凭据使用、横向移动、主机隔离、进程终止及破坏性或可用性影响动作必须逐项确认。2026-07-27 该能力已完成独立设计、威胁模型、状态机、中央 Command Gate、UI、Audit、replay / recovery、synthetic process-kill 和 embedded portable Gate，可通过显式 `commercial_5a` profile 启用。当前默认仍为 `prototype_full_access`；该结果只证明本机 synthetic / packaged 路径，不代表 RBAC、认证操作者、code signing、tamper-resistant enforcement、默认脱敏或真实客户主机验证。

2026-07-27 Customer-authorized MiniMax Evidence Egress v1完成：案件级预授权只覆盖
existing current-Case Evidence IDs、closed data categories、24小时内TTL和bounded
UTF-8 excerpts；exact第26个Runtime Tool `evidence_excerpt_share`只返回opaque
transfer metadata，Raw excerpt仅在MiniMax provider payload边界one-shot注入，
后续history使用sanitized marker。该能力已通过本机与packaged synthetic Gate，
不代表通用DLP、认证客户身份、真实客户Evidence、live provider、provider retention
合规或Full-Access Command外传控制。

2026-07-27 Runtime Final Report Export v1继续复用existing
`traceusb.final_report.v2` report model，将DOCX/PDF deterministic writer暴露为
exact第27个Runtime Tool `final_report_export`。调用方只能选择
`full|brief`与`docx|pdf`，不能传路径、模板、Claim或report content；成功返回exact
一个portable ArtifactRef与既有report Audit，不创建Evidence或confirmed fact。

2026-07-27 Runtime Evidence Timeline Read v1将existing deterministic Case
Timeline暴露为exact第28个Runtime Tool `timeline_read`。模型必须提交1–20个
current-Case Evidence IDs，并可限定source、timezone-aware inclusive window、
asc/desc与1–100 limit；返回只包含Evidence相交event、portable path与Coverage。
0 event只是请求Coverage内的negative observation，不证明历史活动不存在；Tool
不返回absolute path/raw Evidence，不写领域状态，也不能直接创建confirmed fact。

2026-07-27 Runtime Evidence Traceability Read v1将existing Evidence
Traceability聚合暴露为exact第29个Runtime Tool `traceability_read`。模型必须提交
1–10个current-Case Evidence IDs作为authority anchor，并可设置每类relation的
1–25 limit；返回bounded Graph/Command/Task/Audit linkage与Coverage。Tool不接受
任意edge/node/audit遍历，不返回absolute path、Command text/output、Raw Evidence、
Audit details或Graph properties。linkage与0-linkage都只是current store
observation，不是incident attribution或absence proof。

2026-07-27 Agent Run History v1在不增加Runtime Tool的前提下，新增bounded
current-Case Runtime Run只读列表。terminal result继续验证durable artifact/hash
authority；AI Console可在刷新或Case切换后恢复有效turn、active Run与最近3轮
conversation context。invalid terminal authority显式标记degraded，不从browser
state构造替代narrative；exact Registry仍为29 tools。

2026-07-27 Runtime Native EVTX Parse Tool v1将existing OS-native
`Get-WinEvent`转换链暴露为exact第30个Runtime Tool `windows_evtx_parse`。模型只能
提交一个current-Case `windows_event_log` `.evtx` Evidence ID与1–5000
`max_events`，不能提交path、PowerShell、script或任意Command。执行前复核Evidence
membership、canonical path、SHA256与tamper；成功只返回两个portable derived
ArtifactRefs、两个existing Audit refs与bounded counts。parse成功和Timeline
observation都不是恶意性、完整Coverage或incident attribution证明。

2026-07-27 Server-authoritative Bounded Conversation Context v1修复了AI Console
仅展示context count、但Codex Runtime实际只收到本轮消息的问题。客户端现在只提交
最近0–3个唯一`turn_id`；Backend从current-Case durable terminal Run重新复核
artifact/path/hash并按oldest-to-newest把bounded prior context注入真实
`turn/start`。浏览器不能注入assistant narrative、Evidence或Artifact authority；
missing、active、cross-Case、duplicate与tamper均fail closed。prior narrative只是
advisory conversation data，不能升级为Evidence、Claim或confirmed fact。

2026-07-29 Offline Investigation Handoff v1完成operator-facing离线接力闭环：
Console / Notebook可在不调用LLM、不执行Command的情况下导出固定7-member ZIP，
开放JSON与双语README供其他AI或人工只读分析，并内嵌完整same-version Case
Archive；Settings可恢复到新的`TRACEUSB_HOME`，existing Case继续409拒绝覆盖。
Handoff History与download在返回文件前复核Audit和SHA256。该能力不新增第35个
Runtime Tool，不把外部AI建议自动升级为fact，也不代表真实physical cross-host、
签名或跨版本恢复已经验证。

2026-07-28 Runtime IOC-to-Conclusion Golden Scenario v1完成：不新增第33个Tool，
由真实pinned Codex Runtime单Turn依次调用staged list/batch import、IOC candidate
promotion、bounded triage correlation、Evidence-backed Claim、Review与brief
Report共7个领域Tool，并用production同路径Graph reconciliation投影confirmed
`independent_security_finding`。场景保留candidate node，禁止IOC恶意性、主机感染、
incident attribution和confirmed source-host归因。source与packaged Gate均使用
synthetic RFC地址；packaged默认Runtime HTTP/Agent Chat smoke通过显式test-only
provider驱动真实Gateway/MCP/durable writers，不调用live MiniMax，也不改变正式
MiniMax默认路径。

2026-07-29 Runtime Windows Host Structured Collection v1完成：exact第36个
`windows_host_collect`只接受严格空对象，在current Windows 10 / Windows 11主机上
执行server-owned process、TCP connection与service固定只读采集。每个collector保留
Command、raw Command Evidence与Audit，成功section再生成canonical structured
Evidence和manifest；partial、failed、cancel/timeout、replay与post-write uncertainty
均显式区分。ToolOutcome不返回raw command line/path/stderr，不把采集成功、空snapshot
或PID join写成主机安全、感染、恶意性或incident attribution。

2026-07-29 Runtime Safe Archive Inventory v1完成：exact第37个
`safe_archive_inventory`只消费一个current-Case `archive_file` Evidence ID，以同一
verified handle读取single-disk ZIP/ZIP64 central directory。Tool识别unsafe path、
exact/casefold/Unicode NFC collision、encryption、unsupported compression、link、
nested candidate及declared expansion threshold；不读取或提取member content，不执行、
不递归、不破解密码、不写领域状态。文件名、metadata、0 member和parser success都不是
恶意性、安全性、感染或incident attribution结论。

2026-08-15 Safe Archive Local Header Consistency v2完成：保持exact第37个Tool及
`safe_archive_inventory@1.0.0`的exact `evidence_id`输入，output schema升级为
`traceusb.safe_archive_inventory.v2`。Tool在既有central directory基础上bounded读取每个member的
fixed local header与filename，验证offset/signature/flags/method/name、适用的CRC/size、compressed data
range、duplicate offset和extent overlap；local extra、data descriptor与payload均不读取或验证。结构差异
阻断extraction，但local-header一致仍不表示member content安全。Registry保持exact 42。

2026-08-15 Windows Event Structured Authentication v2完成：保持exact第25个
`windows_event_analyze@1.0.0`输入不变，output升级为
`traceusb.windows_event_analysis.v2`。Tool只在exact Security / Microsoft-Windows-Security-Auditing
context的4624/4625中消费显式`EventData|event_data` mapping或closed top-level aliases，bounded投影
target user/domain、logon type、canonical source IP/port、workstation、authentication package与4625
status/substatus；server按record anchor再次验证category/context并重算closed fields。Message、XML、localized
free text、password/hash/token/SID与command/process content均不解析或返回。source/package synthetic Gate、
backend full=`2700 passed / 3 skipped / 1 warning`、UI-state=`163 passed`、strict manifest=`5141/0/0/0`与
portable full smoke通过；第25个read-only analyzer仍不直接接受native EVTX，native结构化路径由下一段第30个
Tool v2承担；真实客户Event/EVTX与外部验证未完成。

2026-08-15 Native EVTX Structured Authentication v2完成：保持exact第30个
`windows_evtx_parse@1.0.0`输入、two-artifact/two-Audit与durable replay不变，output升级为
`traceusb.windows_evtx_parse.v2`。fixed `windows_evtx_get_winevent_v2`只对正确Security context的4624/4625
调用EventRecord `ToXml()`，使用禁用resolver的XML document读取exact closed EventData names；Runtime按source
Evidence、record anchor、category/context、observation ID和closed values再次验证后返回bounded authentication
observation。Message不参与认证解析，raw XML、SID、password/hash/token和converter exception不进入ToolOutcome。
Registry保持exact 42；真实客户Security EVTX、跨平台parser、session/burst correlation与外部验证未完成。

2026-08-15 Windows Authentication Status Semantics v3完成source/package synthetic Gate：保持第25个`windows_event_analyze@1.0.0`与第30个
`windows_evtx_parse@1.0.0`输入、Tool、SideEffects和native converter v2 digest不变，output分别升级为
`traceusb.windows_event_analysis.v3`与`traceusb.windows_evtx_parse.v3`。只对正确Security context的4625，按再次
canonicalize的`status/sub_status`重算少量closed semantic enum；unknown fail closed，sub-status zero只表示
`no_additional_status`。Message、FailureReason、XML、localized text与service payload中伪造semantic均不参与；
semantic不证明credential compromise、账号枚举、password spray、恶意性或incident attribution。Registry保持
exact 42；backend full、frontend/build、fresh package component、dedicated EVTX probe、portable full smoke、strict
manifest与hygiene均通过。session/burst、多日志关联、真实客户账号/Event/EVTX与外部验证仍未完成。

2026-08-15 Windows Authentication Failure Burst Candidates v4：保持两个Tool name/version/input、fixed native
converter digest、SideEffects、Evidence/Audit/replay与Registry exact 42不变，output升级为
`traceusb.windows_event_analysis.v4`与`traceusb.windows_evtx_parse.v4`，native nested projection升级为v3。
仅对Runtime重新验证后的Security 4625 failure observation，以`source_ip`、`target_user`、
`source_ip_target_user`三种允许重叠的dimension执行fixed 300秒window、minimum 3、最多32 candidates、每项最多16个
supporting observation IDs的deterministic聚合；相同observation ID去重，但不同Evidence中的duplicate export不去重。
Runtime忽略service candidate/ID/count/group/time/Evidence/verdict并根据最多64个validated observation独立重算。
candidate始终advisory/not confirmed，不表示password spray、brute force、credential compromise、source-host、恶意性或
incident attribution；0 candidate不证明历史absence。完整契约见
`114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md`。

2026-08-15 Windows Authentication Failure-Then-Success Candidates v5：保持两个Tool name/version/input、fixed native
converter digest、SideEffects、Evidence/Audit/replay与Registry exact 42不变，output升级为
`traceusb.windows_event_analysis.v5`与`traceusb.windows_evtx_parse.v5`，native nested projection升级为v4。只在
Runtime-revalidated Security 4625 failure与4624 success之间，以exact `target_computer + source_ip + target_user`
context关联严格早于success且300秒内的至少3条failure；same timestamp与301秒前failure不参与。最多32 candidates，
每项最多16个supporting IDs且始终保留success anchor；Runtime忽略service transition candidate/ID/count/context/time/
Evidence/verdict并根据最多64个validated observations独立重算。candidate始终advisory/not confirmed，不形成session、
password guessing success、credential compromise、account takeover、恶意性或incident attribution。完整契约见
`115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md`。

2026-07-30 Runtime Windows Authenticode Analyze v1完成source/package/portable
release-hardening：exact第39个`windows_authenticode_analyze`只消费一个current-Case
`file_sample` Evidence ID，使用Windows内置PowerShell 5.1、WinVerifyTrust和固定
cache-only profile验证primary embedded signature。模型不能提交path、script、flag、
certificate或network参数；Tool不执行样本、不检查catalog/revocation/reputation，
completed replay不重新运行WinTrust。`valid`只表示当前Windows主机在本次离线条件下
接受该embedded signature，不表示文件安全或发布者获得组织批准；`not_signed`也不表示
文件恶意。Windows 11 source/package signed、unsigned与mutated probe、backend full、
既有packaged regressions、Agent Runtime、portable full smoke、strict manifest和
zh-CN/en-US双视口Browser QA均通过；Windows 10 Guest实际运行仍待验证。

2026-07-30 Runtime Image OCR Analyze v1完成source/package/portable
release-hardening：exact第40个
`image_ocr_analyze`只消费一个current-Case `image_file` PNG/JPEG Evidence ID，
使用固定PowerShell 5.1脚本和Windows内置`Windows.Media.Ocr`返回bounded识别文本、
line/word region、recognizer language、Coverage和OCR-derived IOC candidate。
Tool不返回raw image或host path，不联网、不下载language/model，也不写领域状态；
OCR文字、region、candidate、0 hit和识别成功均不是原图事实、恶意性、主机感染或
incident attribution。Windows 11 source/package synthetic PNG/JPEG、中文/英文、
IPv4/domain、replay、tamper、source type、secret/path/raw/no-fact与scratch cleanup，
backend full=`2047 passed / 3 skipped / 1 warning`、UI-state=`137 passed`、13个既有
packaged Runtime probes与Investigation Handoff probe、Agent Runtime、portable full
smoke、strict manifest=`5026/0/0/0`及zh-CN/en-US双视口Browser QA均通过。Browser QA
发现并修复`decode_failed`错误复用language-pack提示的问题。Windows 10 Guest实际OCR、
真实客户截图、handwriting、table/layout reconstruction、physical cross-host、
code signing和public Windows binary仍未验证或不受支持。

2026-07-30 Runtime Registry Hive Analyze v1完成source/package/portable
release-hardening：exact第41个
`registry_hive_analyze`只消费一个current-Case `registry_hive` primary Hive
Evidence ID与1–8个exact logical key path，使用固定Apache-2.0
`python-registry@e649a288b8c62e341eee4a6b95a1337a41c1c163` source Tool Pack，
在`python -I -S`、Windows Job Object与固定memory/output/timeout边界中返回bounded
REGF/header/recovery metadata、key/value、binary length/SHA256和
Registry-string-derived IOC candidate。Tool不挂载或写Registry、不应用LOG1/LOG2、
不返回raw Hive/raw binary/host path，也不写领域状态；Run key、missing key、candidate、
0 hit和parser success均不是恶意性、主机感染、持久化成立或incident attribution。
Windows 11 source/package OS-owned `NTUSER.DAT`、Evidence/Pack/helper integrity、
replay、tamper/wrong-source、resource、secret/path/raw/no-fact、15个既有packaged
Runtime probes、Agent Runtime、IOC-to-Conclusion Golden和双语双视口多状态Browser
QA已通过。changed-surface=`341 passed / 1 warning`、backend full=`2077 passed /
3 skipped / 1 warning`、UI=`138 passed`、build/bundle、final clean source-only
portable full smoke、strict`5034/0/0/0`与hygiene/listener cleanup均通过。Windows 10
Guest、真实客户Hive、LOG1/LOG2 recovery、physical cross-host、code signing和public
Windows binary仍未验证或未实现。

2026-07-30 Runtime YARA-X Scan Tool v1完成source/package actual-engine与portable
release-hardening：exact第42个`yara_x_scan`只消费一个显式current-Case
`file_sample` Evidence ID和一个显式current-Case `yara_ruleset` Evidence ID。Engine
固定为YARA-X v1.19.0；Ruleset必须是带manifest、license、hash与operator provenance
declaration的`traceusb.yara_ruleset_pack.v1`，并禁止include及未批准module。服务端
固定CLI、Job Object、timeout/memory/output/match上限，执行前后复核sample、Ruleset
Pack、Engine Pack与helper完整性。ToolOutcome只返回bounded rule/meta/tag/string
identifier/offset/length anchor与Coverage，不返回raw sample、rule source、matched
bytes、compiler stderr或host path，也不写领域状态。source与clean embedded package已
使用repository-owned Apache-2.0 synthetic ruleset完成actual-engine hit/no-hit、
durable replay、tamper/wrong-source、invalid/compile/missing-Pack、secret/raw/path/
no-fact与cleanup Gate；最终source-only portable不携带`yr.exe`或第三方ruleset。
match/no-match、compiler success和0 hit均不是恶意性、主机感染或incident attribution。
Windows 10 Guest、真实客户样本/Ruleset、physical cross-host、code signing和public
YARA-X binary仍未验证。

## 3.1 Evidence-linked Response Guidance v1（2026-08-03）

处置建议现在由 `traceusb.response_guidance.v1` 确定性生成：只消费当前 Case 已通过
Claim/Evidence Gate 的 Semantic Finding，使用封闭 action catalog，逐项保留
`claim_id`、`evidence_ids`、Coverage 和 limitations。该 projection 是 advisory、未执行、
需要操作员决定的只读建议，不是新的 Claim authority，不自动创建 Task/Command，也不
执行隔离、封禁、杀进程、清除或恢复。所有输出继续满足 `advisory=true`、
`confirmed_fact=false`；path、secret、raw-output marker 和跨 Case authority fail closed。

它同时接入 `GET /api/cases/{case_id}/response-guidance`、AI Investigation Console 和
Markdown/DOCX/PDF Final Report 的 `Response Guidance / 处置建议` 章节。实现与边界见
`74_EVIDENCE_LINKED_RESPONSE_GUIDANCE_V1.md`。

## 4. 文档索引

本设计书拆分为以下子文档：

* [01_PRODUCT_BOUNDARY.md](01_PRODUCT_BOUNDARY.md)：产品边界与安全原则
* [02_SYSTEM_ARCHITECTURE.md](02_SYSTEM_ARCHITECTURE.md)：系统总体架构
* [03_STORAGE_AND_CASE_WORKSPACE.md](03_STORAGE_AND_CASE_WORKSPACE.md)：U盘目录结构、案件工作区与证据仓库
* [04_CASE_GRAPH_MODEL.md](04_CASE_GRAPH_MODEL.md)：案件图谱数据模型
* [05_TASK_SCHEDULER.md](05_TASK_SCHEDULER.md)：图状任务调度与阻塞恢复机制
* [06_PLAYBOOK_ENGINE.md](06_PLAYBOOK_ENGINE.md)：Playbook 与命令执行引擎
* [07_COLLECTORS.md](07_COLLECTORS.md)：Windows、Linux、日志采集器设计
* [08_LOG_IMPORT_AND_PARSING.md](08_LOG_IMPORT_AND_PARSING.md)：多源日志导入、字段映射与归一化
* [09_AI_ORCHESTRATOR.md](09_AI_ORCHESTRATOR.md)：AI 调度器、RAG、上下文管理与多 Agent 分工
* [10_UI_WORKFLOW.md](10_UI_WORKFLOW.md)：用户交互流程与界面模块
* [11_REPORT_GENERATOR.md](11_REPORT_GENERATOR.md)：报告生成与阶段性汇报
* [12_SECURITY_AND_COMPLIANCE.md](12_SECURITY_AND_COMPLIANCE.md)：安全、合规、审计与证据保全
* [13_MVP_SCOPE.md](13_MVP_SCOPE.md)：MVP 范围与开发优先级
* [14_ACCEPTANCE_CRITERIA.md](14_ACCEPTANCE_CRITERIA.md)：总体验收标准与测试场景
* [15_CODEX_DEVELOPMENT_RULES.md](15_CODEX_DEVELOPMENT_RULES.md)：Codex 开发要求与执行约束
* [16_CONFIRMED_DECISIONS.md](16_CONFIRMED_DECISIONS.md)：已确认产品决策
* [17_TECH_STACK_AND_RUNTIME.md](17_TECH_STACK_AND_RUNTIME.md)：技术栈与运行形态
* [20_P0_FASTAPI_ENDPOINTS.md](20_P0_FASTAPI_ENDPOINTS.md)：P0 FastAPI 端点
* [21_PORTABLE_PACKAGING.md](21_PORTABLE_PACKAGING.md)：P0 便携运行时与打包方案
* [22_P0_STATUS_MATRIX.md](22_P0_STATUS_MATRIX.md)：P0 验收状态矩阵
* [25_AGENT_ARCHITECTURE.md](25_AGENT_ARCHITECTURE.md)：AI 对话主控与工具编排架构
* [26_HUMAN_AI_INVESTIGATION_WORKFLOW.md](26_HUMAN_AI_INVESTIGATION_WORKFLOW.md)：人机协同调查参考工作流、证据语义和 Golden Scenario
* [27_FINDING_SEMANTICS_V1.md](27_FINDING_SEMANTICS_V1.md)：Finding category、disposition、Coverage 与 Claim/Review/Report/Graph 兼容契约
* [28_OPERATOR_FIELD_ACTION_COMPOSITION.md](28_OPERATOR_FIELD_ACTION_COMPOSITION.md)：Human-as-Field-Interface 的 structured Task / Request Pack / Evidence recovery 组合契约
* [29_RUNTIME_NAT_TRACE_ANALYZE_TOOL_V1.md](29_RUNTIME_NAT_TRACE_ANALYZE_TOOL_V1.md)：首个 deterministic Runtime analyzer、Evidence scope、bounded NAT Trace projection 与 19-tool contract
* [30_RUNTIME_TRIAGE_CORRELATION_ANALYZE_TOOL_V1.md](30_RUNTIME_TRIAGE_CORRELATION_ANALYZE_TOOL_V1.md)：Windows connection/process Evidence-scoped correlation、IOC query-hint语义与20-tool contract
* [31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md](31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md)：匿名人机协同调查的synthetic Golden Scenario、exact 10 ToolCalls与unresolved attribution边界
* [32_OPEN_SOURCE_READINESS_V1.md](32_OPEN_SOURCE_READINESS_V1.md)：GitHub source-only公开前的history、license、artifact、portfolio与visibility Gate
* [33_THIRD_PARTY_REVIEW_PACK_V1.md](33_THIRD_PARTY_REVIEW_PACK_V1.md)：source-only第三方依赖、provenance与素材人工复核证据包
* [34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md](34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md)：classic PCAP / PCAPNG确定性header分析、Evidence-scoped Runtime Tool与0-hit truthfulness
* [35_RUNTIME_WEB_LOG_ANALYZE_TOOL_V1.md](35_RUNTIME_WEB_LOG_ANALYZE_TOOL_V1.md)：Web/Auth日志显式Evidence scope、bounded Coverage、no-raw Runtime analyzer
* [36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md](36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md)：Linux process/network/cron/systemd/auth显式Evidence scope、shared bounded reader与no-raw Runtime analyzer
* [37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md](37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md)：Windows persistence显式Evidence scope、structured indicator hints、bounded Coverage与no-raw Runtime analyzer
* [38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md](38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md)：Windows Event JSON/CSV显式Evidence scope、provider/channel-aware category、bounded Coverage与no-raw Runtime analyzer
* [39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md](39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md)：案件级bounded raw-text Evidence授权、one-shot provider substitution、durable transfer状态机与exact 26-tool contract
* [40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md](40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md)：AI主控DOCX/PDF正式报告artifact导出、verified Claim adapter复用与exact 27-tool contract
* [41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md](41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md)：显式Evidence scope的deterministic Timeline读取、inclusive window、Coverage与exact 28-tool contract
* [42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md](42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md)：Evidence-only authority的deterministic Graph/Command/Task/Audit linkage、bounded projection与exact 29-tool contract
* [43_AGENT_RUN_HISTORY_V1.md](43_AGENT_RUN_HISTORY_V1.md)：current-Case durable Runtime Run history、terminal authority复核与AI Console刷新恢复
* [44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md](44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md)：AI主控native EVTX fixed conversion、portable derived artifacts、durable replay与exact 30-tool contract
* [45_SERVER_AUTHORITATIVE_CONVERSATION_CONTEXT_V1.md](45_SERVER_AUTHORITATIVE_CONVERSATION_CONTEXT_V1.md)：current-Case durable turn authority、bounded prior context注入、secret与advisory语义
* [46_AI_INVESTIGATION_CONSOLE_UX_UI_V2.md](46_AI_INVESTIGATION_CONSOLE_UX_UI_V2.md)：双语产品Shell、Console工作台、视觉语义、公开参考矩阵与分Wave迁移
* [47_CLEAN_PUBLIC_HISTORY_V1.md](47_CLEAN_PUBLIC_HISTORY_V1.md)：独立clean public history、tree/blob object isolation、single-root builder与source-only发布前Gate
* [48_RUNTIME_CUSTOMER_REQUEST_PACK_GENERATE_TOOL_V1.md](48_RUNTIME_CUSTOMER_REQUEST_PACK_GENERATE_TOOL_V1.md)：AI主控blocker/Field Action资料请求artifact、durable replay与exact 31-tool contract
* [49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md](49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md)：Evidence `ioc_summary` exact candidate、Graph/Audit原子promotion与exact 32-tool contract
* [50_RUNTIME_IOC_TO_CONCLUSION_GOLDEN_SCENARIO_V1.md](50_RUNTIME_IOC_TO_CONCLUSION_GOLDEN_SCENARIO_V1.md)：真实pinned Runtime消费IOC candidate并完成Claim/Graph/Review/Report的7-step synthetic闭环
* [51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md](51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md)：`file_sample` binary-safe import、bounded offline PE/hash/IOC candidate静态分析与exact 33-tool contract
* [52_RUNTIME_DNS_LOG_ANALYZE_TOOL_V1.md](52_RUNTIME_DNS_LOG_ANALYZE_TOOL_V1.md)：`dns_log` bounded CSV/JSONL解析、canonical domain/IPv4 exact hint、Coverage与exact 34-tool contract
* [53_OFFLINE_INVESTIGATION_HANDOFF_V1.md](53_OFFLINE_INVESTIGATION_HANDOFF_V1.md)：无网/云端不可用时的开放只读接力包、完整Case Archive、operator export/restore与当前exact 42-tool边界（不新增Tool）
* [54_TOOL_CAPABILITY_MATRIX_V1.md](54_TOOL_CAPABILITY_MATRIX_V1.md)：当前二进制、日志、主机与重型取证Tool Coverage、真实缺口和core/optional Pack分层
* [55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md](55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md)：TShark 4.6.7 locked Tool Pack、bounded协议投影、分页、进程隔离、许可与候选exact 35-tool contract
* [56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md](56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md)：server-owned Windows process/TCP/service只读采集、canonical Evidence、Command/Audit authority与exact 36-tool contract
* [57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md](57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md)：ZIP/ZIP64 central-directory-only安全清单、no-extraction、collision/resource/replay与exact 37-tool contract
* [58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md](58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md)：Codex CLI、OpenClaw与成熟DFIR/forensics工具的immutable source/license/capability研究及core/optional/heavy Pack映射
* [59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md](59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md)：Scheduled Tasks、Startup、Run/RunOnce和WMI permanent subscription的server-owned只读采集与exact第38个Tool契约
* [60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md](60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md)：WinVerifyTrust cache-only embedded Authenticode验证、Evidence完整性、证书metadata、replay与exact第39个Tool契约
* [61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md](61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md)：Windows Media OCR、`image_file` Evidence完整性、bounded文本/region/IOC candidate、replay与exact第40个Tool契约
* [62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md](62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md)：fixed `python-registry` source Tool Pack、primary Hive Evidence完整性、bounded exact key/value、dirty/no-LOG语义、resource/replay与exact第41个Tool契约
* [63_RUNTIME_YARA_X_SCAN_TOOL_V1.md](63_RUNTIME_YARA_X_SCAN_TOOL_V1.md)：YARA-X v1.19.0 locked Engine Pack、audited Ruleset Pack Evidence、双Evidence完整性、bounded match anchors、resource/replay/no-verdict与exact第42个Tool契约
* [64_FIRST_RUN_CASE_BOOTSTRAP_V1.md](64_FIRST_RUN_CASE_BOOTSTRAP_V1.md)：首次启动 Case 创建/继续、授权范围与调查目标确认、Evidence 入口、AI Investigation Console 主路径及 strict create-only / bootstrap Audit 契约
* [65_RUNTIME_MISSION_CONTROL_READ_PROJECTION_V1.md](65_RUNTIME_MISSION_CONTROL_READ_PROJECTION_V1.md)：Case-bound AI Investigation Mission 的确定性只读投影、phase/status/coverage/authority 语义与 Console Mission header
* [66_CASE_FINDINGS_READ_PROJECTION_V1.md](66_CASE_FINDINGS_READ_PROJECTION_V1.md)：current-Case Evidence-backed Findings 的 deterministic 只读投影、confirmed/advisory 分层与 Console 案卷面板
* [67_CASE_DOSSIER_AUTHORITY_AND_HANDOFF_READINESS_V1.md](67_CASE_DOSSIER_AUTHORITY_AND_HANDOFF_READINESS_V1.md)：Report/Graph/Findings/Handoff verified Claim authority 收敛、stale Graph fail-closed 与离线接力三态就绪度
* [69_CASE_DOSSIER_DELIVERY_CONTINUATION_UX_V1.md](69_CASE_DOSSIER_DELIVERY_CONTINUATION_UX_V1.md)：AI Investigation Console 的 current-Case 只读交付案卷、Runtime Run 边界、报告 authority 与离线接力三态聚合
* [71_REVIEW_CONSUMER_PROJECTION_V1.md](71_REVIEW_CONSUMER_PROJECTION_V1.md)：Review bounded consumer projection、artifact/Evidence revalidation 与 fail-closed boundary
* [72_REVIEW_CONSUMER_TRUST_SURFACE_V1.md](72_REVIEW_CONSUMER_TRUST_SURFACE_V1.md)：Review Consumer API、唯一 Audit authority 与 bounded 409 conflict contract
* [73_REVIEW_TO_DELIVERY_TRUST_UX_V1.md](73_REVIEW_TO_DELIVERY_TRUST_UX_V1.md)：Console Review 交付完整性信任面、六态状态机、双语 bounded metadata 与人工复核边界
* [74_EVIDENCE_LINKED_RESPONSE_GUIDANCE_V1.md](74_EVIDENCE_LINKED_RESPONSE_GUIDANCE_V1.md)：Semantic Finding 到 Evidence-linked 处置建议的封闭确定性投影、报告/Console 接入与 fail-closed 边界
* [83_MINIMAX_SERIAL_READ_TOOL_BATCH_V1.md](83_MINIMAX_SERIAL_READ_TOOL_BATCH_V1.md)：MiniMax 多 ToolCall 串行只读兼容性候选、preflight 与 fail-closed 边界
* [84_SERIAL_READ_BATCH_DURABLE_RECOVERY_V1.md](84_SERIAL_READ_BATCH_DURABLE_RECOVERY_V1.md)：Serial Read Batch durable recovery、lease/persistence/finalization fault matrix 与 compatibility Gate 边界
* [85_SERIAL_READ_BATCH_PROCESS_KILL_CLEAN_LAUNCHER_V1.md](85_SERIAL_READ_BATCH_PROCESS_KILL_CLEAN_LAUNCHER_V1.md)：Serial Read Batch Runtime/Backend process-failure、Gateway/MCP listener crash、clean launcher 与 recovery Gate
* [90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1.md](90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1.md)：Runtime 中断 bounded code/phase、cleanup、unknown outcome 与 recovery diagnostics matrix
* [91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1.md](91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1.md)：Console cancel 的 ApplicationService、Audit、poll/history 与 cleanup 闭环
* [92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1.md](92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1.md)：TurnStarted durable identity 前后 fault-order、identity 保留与安全终态
* [93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1.md](93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1.md)：关键 durable Store write failure、recovery-required owner 与 lease/startup recovery 边界
* [94_RUNTIME_OWNER_LEASE_PERSISTENCE_RECOVERY_V1.md](94_RUNTIME_OWNER_LEASE_PERSISTENCE_RECOVERY_V1.md)：owner takeover、stale generation fencing、startup recovery fail/retry/no-op 与内存/durable cleanup 分离
* [95_RUNTIME_FAILURE_PROVENANCE_V1.md](95_RUNTIME_FAILURE_PROVENANCE_V1.md)：Runtime server-owned failure taxonomy、bounded code/detail 与 ProtocolError raw boundary
* [96_RUNTIME_FAILURE_EVENT_PROJECTOR_HARDENING_V1.md](96_RUNTIME_FAILURE_EVENT_PROJECTOR_HARDENING_V1.md)：ProcessExited/TurnCompleted failure event 的 fixed detail 与 raw stderr/provider boundary
* [97_AGENT_RUN_FAILURE_GUIDANCE_V1.md](97_AGENT_RUN_FAILURE_GUIDANCE_V1.md)：Runtime failure guidance 的 bounded read projection、Console 恢复引导与 no-automatic-retry 边界
* [98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1.md](98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1.md)：Findings-first 单场景 MiniMax semantic re-entry、one-shot harness、bounded failure 与 fresh packaged Gate
* [99_FINDINGS_FIRST_PROVIDER_DIAGNOSTICS_V1.md](99_FINDINGS_FIRST_PROVIDER_DIAGNOSTICS_V1.md)：probe-only bounded provider/Gateway observation、secret/path/raw scan 与单候选 Gate 前置契约
* [110_SAFE_ARCHIVE_LOCAL_HEADER_CONSISTENCY_V2.md](110_SAFE_ARCHIVE_LOCAL_HEADER_CONSISTENCY_V2.md)：现有第37个Safe Archive Tool的bounded local-header/layout一致性、closed issue、no-content与v2 output contract
* [111_WINDOWS_EVENT_STRUCTURED_AUTHENTICATION_V2.md](111_WINDOWS_EVENT_STRUCTURED_AUTHENTICATION_V2.md)：现有第25个Windows Event Tool的4624/4625 closed structured authentication、Coverage、server revalidation与no-Message/XML/credential-material contract
* [112_NATIVE_EVTX_STRUCTURED_AUTHENTICATION_V2.md](112_NATIVE_EVTX_STRUCTURED_AUTHENTICATION_V2.md)：现有第30个Native EVTX Tool的fixed closed EventData extraction、bounded authentication projection、Coverage与no-raw-XML/authentication-material contract
* [113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md](113_WINDOWS_AUTHENTICATION_STATUS_SEMANTICS_V3.md)：现有第25/30个Windows Event/Native EVTX Tool的closed 4625 status semantic、Runtime recomputation与no-credential-verdict contract
* [114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md](114_WINDOWS_AUTHENTICATION_FAILURE_BURST_CANDIDATES_V4.md)：现有第25/30个Tool的bounded 4625 failure-burst advisory candidate与Runtime独立重算
* [115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md](115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md)：现有第25/30个Tool的exact-context failure-then-success advisory candidate与no-session/no-compromise边界
* [116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md](116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md)：Internal First-Version Functional Complete、exact 42 frozen boundary、known limitations、external gates与pre-freeze治理契约
* [117_CURRENT_TURN_MATERIAL_TRAY_V1.md](117_CURRENT_TURN_MATERIAL_TRAY_V1.md)：Case材料authority与本次消息焦点材料分离、additive material_refs、Run bootstrap receipt与移动端bounded Composer契约
* [118_BEGINNER_GUIDED_INVESTIGATION_START_V1.md](118_BEGINNER_GUIDED_INVESTIGATION_START_V1.md)：First-Run调查目标可靠交接、三步普通语言起步面板、无自动发送与空态Composer不遮挡契约
* [119_INVESTIGATION_NEXT_STEP_STRIP_V1.md](119_INVESTIGATION_NEXT_STEP_STRIP_V1.md)：默认可见current phase与唯一下一步、single CTA、Case/Run authority fencing、稳定live region与no-auto-action契约
* [120_BEGINNER_RECOVERY_AND_TRUST_LANGUAGE_V1.md](120_BEGINNER_RECOVERY_AND_TRUST_LANGUAGE_V1.md)：新手可信语言、closed read diagnostics、First-Run fail-closed恢复、定向blocker详情与技术信息渐进披露契约
* [121_BEGINNER_FIRST_RESULT_UNDERSTANDING_V1.md](121_BEGINNER_FIRST_RESULT_UNDERSTANDING_V1.md)：首个有效Turn的conversation-first布局、field-derived人话投影、single材料CTA与no-auto-send追问契约
* [122_BEGINNER_EVIDENCE_BACKED_RESULT_SUMMARY_V1.md](122_BEGINNER_EVIDENCE_BACKED_RESULT_SUMMARY_V1.md)：latest Turn同Run item-level confirmed/advisory分栏、Evidence filename人话追溯与Turn narrative不升级契约
* [123_BEGINNER_RESULT_CONTINUATION_V1.md](123_BEGINNER_RESULT_CONTINUATION_V1.md)：same-Run待复核结果到message-scoped补料、显式继续与历史staged材料不假ready契约
* [124_BEGINNER_BLOCKER_CONTINUATION_V1.md](124_BEGINNER_BLOCKER_CONTINUATION_V1.md)：current-Case waiting_customer blocker近端补料/暂缺分叉、closed authority与no-auto-send/no-auto-resume契约
* [125_BEGINNER_BLOCKER_MATERIAL_READY_V1.md](125_BEGINNER_BLOCKER_MATERIAL_READY_V1.md)：current-turn材料已选择但尚未核验状态、单一回到Composer动作与no-auto-send/no-auto-resume契约
* [126_BEGINNER_END_TO_END_PREFREEZE_ACCEPTANCE_V1.md](126_BEGINNER_END_TO_END_PREFREEZE_ACCEPTANCE_V1.md)：First-Run到Evidence-backed结果、blocker补料与Report交付的同Case synthetic pre-freeze acceptance契约

---

## 5. Codex 开发约束摘要

后续开发必须先读本主文档，再按索引读取相关子文档。P0 baseline 已进入可验证 release-candidate 轨道；后续实现应维护 P0 不变量，并以 P1 增量能力和 release-hardening 为当前主线。当前产品形态仍为 Initial Full-Access Prototype。

当前阶段、AI-first 产品范式调整、真实 SSD / 跨主机 handoff 缺口和未来目标以 [docs/dev/CURRENT_STATE.md](../dev/CURRENT_STATE.md) 与 [docs/dev/ROADMAP.md](../dev/ROADMAP.md) 为准。`22_P0_STATUS_MATRIX.md` 只记录已实现能力和验证证据，不能替代真实外部验证声明。

详细执行约束见 [15_CODEX_DEVELOPMENT_RULES.md](15_CODEX_DEVELOPMENT_RULES.md)。

## 2026-08-09 Serial Read Batch Gate D/E current boundary

受控 synthetic-only MiniMax-M3 serial-read canary 已一次通过两个 case_status_read 的 provider 顺序、durable
completed、terminal Artifact/Audit 与 cleanup，但这只是 transport candidate。随后 Findings-first 两个
synthetic 场景在显式 candidate probe 中均为 interrupted/runtime_error，未进入 Claim/Review/Report evaluator。
因此 production composition 与 Gateway 继续 REJECT；serial_read_batch_v1 未启用。证据与边界见
docs/design/86_SERIAL_READ_BATCH_COMPATIBILITY_ENABLEMENT_V1.md、docs/dev/CURRENT_STATE.md 与
docs/dev/ROADMAP.md。该结果不代表真实客户、Windows 10 外部主机、SSD/physical cross-host、签名或 public
binary 验证完成。
