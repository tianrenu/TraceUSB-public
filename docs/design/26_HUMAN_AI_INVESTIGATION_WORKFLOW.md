# 26_HUMAN_AI_INVESTIGATION_WORKFLOW.md：人机协同调查参考工作流

## 1. 文档定位

本文档把一份真实“现场人员 + 对话式 AI + 文件工作台”调查复盘抽象为 TraceUSB 的产品工作流、证据语义和 Golden Scenario 目标。

该复盘只作为 **product-research input**：

* 不属于 TraceUSB Case Evidence。
* 不证明 TraceUSB 已自动完成对应调查。
* 不得把其中的真实组织、地址、时间、数量、附件、样本或客户结论复制到仓库、fixture、commit message、PR、README 或 Release。
* 公开演示只使用 synthetic identifiers、RFC 1918 私网地址和 RFC 5737 documentation-range 地址。

本文档是设计约束，不修改 Runtime wire schema，也不新增 Runtime Tool。本文档落地时 Runtime 为 exact 18-domain-tool boundary；后续 Finding Semantics、Field Action composition、NAT/Triage/PCAP/Web Log/Linux/Persistence/Windows Event七个typed analyzers 与 `human-ai-field-ir-001` Golden Scenario 已按独立切片推进至exact 25，Customer-authorized MiniMax Evidence Egress增加`evidence_excerpt_share`形成exact 26，Runtime Final Report Export增加`final_report_export`形成exact 27，Runtime Evidence Timeline Read增加`timeline_read`形成exact 28，Runtime Evidence Traceability Read增加`traceability_read`形成exact 29，Runtime Native EVTX Parse增加`windows_evtx_parse`形成exact 30，Runtime Customer Request Pack Generate增加`customer_request_pack_generate`形成exact 31，Runtime IOC Candidate Promotion增加`ioc_candidate_promote`，当前正式边界为 exact 32 tools。

---

## 2. 真实协作给出的产品结论

仅靠现场人员持续与 Chat 对话，再把文件交给独立工作环境处理，已经可以完成：

* 重构真正的调查问题；
* 根据新证据规划下一步；
* 生成和修正查询；
* 识别 false positive；
* 区分事实、推断、负面观测和证据缺口；
* 组织证据与报告；
* 在人类审核下完成正式交付。

这说明 TraceUSB 的核心价值不是“让模型第一次具备分析能力”，而是把已经成立的人机协作模式变为：

> **AI 主控、Evidence-constrained、Human-as-Field-Interface 的便携式调查系统。**

TraceUSB 相对 Chat-only 协作的增量价值应来自：

1. **Durable context**：Case、Run、Task、Evidence、Artifact 和 Audit 持续落盘，不再由人类在 Chat 与 Work 之间搬运上下文。
2. **Deterministic execution**：模型负责规划和解释，TraceUSB Tool / service 负责 typed input、范围校验、执行、落盘和结果结构化。
3. **Evidence semantics**：独立安全问题、事件归因、负面观测和控制验证不能混写。
4. **Recoverability**：阻塞、关闭、重启、补充 Evidence 和复测后可以从 durable state 继续。
5. **Auditability**：原始查询、失败尝试、规则修正、命令输出、人工决定和报告产物均可回溯。

它不应被描述为无需现场人员的“全自动取证机器人”。

---

## 3. 角色映射

| 真实协作角色 | TraceUSB 目标角色 | 负责内容 | 不负责内容 |
|---|---|---|---|
| 现场人员 | Operator / Human-as-Field-Interface | 物理访问、设备页面操作、现场问询、授权、主机和设备身份确认、最终报告审核与交付 | 不再手工维护 Chat/Work 上下文一致性 |
| 普通 Chat | Codex-derived Agent Runtime | Thread / Turn、调查规划、下一步选择、查询修正、Tool orchestration、阻塞解释 | 不直接成为 Evidence authority，不自行声明执行成功 |
| Work | Investigation Kernel + deterministic services | Evidence、Command、Task、Graph、Claim、Audit、Artifact、Review、Report、Bundle 的 single-writer 处理 | 不把 heuristic finding 自动升级为 confirmed fact |
| 人工上下文搬运 | Case Store / durable Run state | 保存每轮输入、ToolCall、Evidence refs、Artifact refs、blockers 和恢复点 | 不依赖单次模型上下文保存案件事实 |
| 人工最终判断 | Operator review + Evidence Gate | 确认交付边界、授权动作和最终措辞 | 不允许用人工直觉绕过 Evidence ID 伪造 confirmed fact |

```mermaid
flowchart LR
    O["Operator<br/>物理访问、授权、事实确认"] --> C["AI Investigation Console"]
    C --> R["Codex-derived Agent Runtime<br/>规划、解释、Tool orchestration"]
    R --> K["TraceUSB Investigation Kernel<br/>single writer"]
    K --> E["Case / Task / Evidence / Command<br/>Claim / Graph / Audit / Artifact"]
    E --> I["Inspector / Review / Final Report / Bundle"]
    I --> O
    K --> F["Field Action / Required Input"]
    F --> O
    O --> S["Staged Attachment / Manual Observation"]
    S --> K
```

本工作流必须复用 [25_AGENT_ARCHITECTURE.md](25_AGENT_ARCHITECTURE.md) 的 Runtime + Investigation Kernel，不新增第二套 Coordinator、第二套通用 Agent Loop 或前端 UI macro。

---

## 4. 动态、可重入的调查阶段

下列内容是可重复进入的 **phase concepts**，不是固定编号 Wizard。案件可以跳过某一阶段、在阶段之间回退，也可以多次执行 `block -> new Evidence -> resume -> refine`。

### Scope / Intake

记录案件目标、授权背景、通报、IOC、时间范围、目标设备和已有材料。附件 staged 不等于 Evidence；只有完成 Evidence import、hash、path 和 Audit 后才进入证据链。

### Reframe

把表面问题改写成可验证问题。例如识别共享公网出口、NAT、代理、时间窗口、日志保留周期和资产身份不确定性，避免从公网地址直接跳到单一主机。

### Preservation-first

在查杀、关机、重启、结束进程或其他可能改变运行态的动作前，优先识别内存、连接、进程树、模块、临时文件和工具处置日志等 volatile evidence。

如果 Evidence 已因处置丢失，系统必须记录证据缺口和影响，不能事后伪造“已完成采集”。

### Plan / Prioritize

Agent 根据 Evidence value、时间敏感性、阻塞关系、权限和人工成本规划：

* TraceUSB 可直接执行的 Command / Tool；
* 需要 Operator 完成的 field action；
* 等待客户资料或授权的 Task；
* 可以与 blocker 并行推进的其他调查分支。

### Execute / Field Action

本机 Windows Command 通过 TraceUSB Command Executor 执行并生成 Command、Evidence、Artifact 和 Audit。路由器、防火墙、机房接入、人员问询等现实动作由 Operator 执行，并通过 Task / Confirmation / Request Pack 表达。

### Ingest

现场返回的日志、截图、导出文件和命令结果必须进入 Case-bound staged/import 流程，生成 Evidence ID、SHA256、来源、采集/导入时间和 portable path。

### Analyze / Interpret

优先调用 deterministic service 解析和关联 Evidence。Agent 解释结果时必须同时表达 evidence level、finding category 和 coverage；不能只输出自然语言强结论。

### Block / Resume

缺少历史日志、设备信息、授权或现场条件时，Task 进入 `waiting_customer`、`waiting_authorization` 或 `blocked`。一个 blocker 不得阻止其他可执行分支继续。新 Evidence 到达后必须显式验证并恢复。

### Refine / Retest

原始查询、误匹配、修正规则、复测输入和复测结果都保留在 Turn / Command / Audit history 中。最终结果不能覆盖失败尝试。

### Review / Report / Human Finalization

Investigation Review 保存调查演进、失败、blocker、假设和证据缺口；Final Report Draft 面向交付展示最终有效状态，但不能删除或改写 Audit history。Operator 负责最终事实边界、处置表述和交付确认。

---

## 5. 七条产品不变量

### 5.1 无法归因可以是合格终态

缺少历史 NAT、session、DHCP、流量或主机运行态 Evidence 时，系统可以形成：

```text
incident_attribution = unresolved_due_evidence_gap
```

这表示调查处置结果，而不是“已证明没有涉事主机”。系统不得为了生成漂亮结论而强行选择嫌疑主机。

### 5.2 独立安全问题不等于本事件归因

在候选主机发现 malware、riskware、KMS、弱口令、可疑持久化或其他安全问题，只能形成 `independent_security_finding`，除非存在通报时间、IOC、进程、连接或其他 Evidence linkage 支撑事件归因。

### 5.3 0 hit 必须受 coverage 约束

短时 capture、当前连接、杀软扫描、sandbox 或关键词检索的 0 hit，只能说明：

> 在指定时间窗、数据源、目标、查询条件和工具能力范围内未观察到命中。

它不能自动升级为“没有感染”“从未通信”“已完全清除”或“全网不存在”。

### 5.4 处置前优先保全 volatile evidence

任何可能破坏内存、连接、进程和临时状态的操作前，Agent 应先提示 preservation requirement。若 Operator 决定先处置，必须保留决定、原因和 Evidence loss 影响。

### 5.5 查询修正本身属于调查历史

宽泛规则导致 false positive 后，原查询和误匹配不能从记录中消失。修正规则与复测结果必须与原始尝试关联，便于复盘为什么结论发生变化。

### 5.6 Investigation Review 与 Final Report 是不同产物

* Investigation Review：保留完整演进、失败尝试、假设变化、Evidence gap 和整改过程。
* Final Report：可以只写最终有效状态、最终结论和处置建议，但必须能回溯 Review / Audit，不得改写历史。

### 5.7 人工观察必须具有 provenance

Operator 上传的截图、拍照、页面观察或口述结果，至少应绑定：

* Case；
* 目标主机或设备标识；
* 观察/采集时间；
* Operator 或来源；
* 采集方式；
* 原始文件和 SHA256（如有）。

缺少主机、时间或来源的材料只能作为 advisory context，不能单独进入 confirmed attribution。

---

## 6. Finding Semantics：P0-priority 语义缺口

这里的 `P0-priority` 表示它是完整人机调查闭环的最高优先级语义前置，不表示回写或否定历史 P0 release-candidate baseline；实现仍作为当前 P1 独立增量切片管理。

当前 `claim_propose` 已区分：

* `confirmed`
* `hypothesis`
* `advisory`

这组字段表达的是 **evidence level**，尚不能表达 finding 在调查中的业务作用。后续 Finding Semantics 切片至少需要区分：

| Finding category | 含义 | 允许的典型结果 |
|---|---|---|
| `incident_attribution` | 某资产、进程、账号或行为是否与当前通报事件建立关联 | confirmed / hypothesis / `unresolved_due_evidence_gap` |
| `independent_security_finding` | 当前环境存在真实安全问题，但未证明与本事件相关 | confirmed 或 hypothesis，必须与 attribution 分开 |
| `negative_observation` | 在有限 coverage 下没有观察到目标 | 必须携带 coverage，不表示全局不存在 |
| `control_validation` | 新日志、阻断、采集或追踪控制在测试窗口内有效 | 只证明控制能力，不反向证明历史归因 |

统一 coverage 至少应表达：

* `time_range`
* `data_sources` / Evidence IDs
* `targets`
* `query_or_method`
* `collection_position`（适用时）
* `known_limitations`

本文件只确认语义需求，不直接修改 `claim_propose@1.0.0`，也不预先决定采用 Claim v2、独立 Finding projection、metadata contract 或新表。实现必须另写向后兼容 spec，并验证 Report、Graph、Review、replay 和 portable contract。

---

## 7. Operator Field Action：先组合现有能力

现场动作优先复用现有：

* `task_create`
* `task_block`
* `task_resume`
* `task_transition`
* `confirmation_request`
* Customer Request Pack
* staged attachment / Evidence import

一个面向 Operator 的 field action 应能展示：

1. 为什么必须由人类执行；
2. 目标设备、位置或责任人；
3. 操作前 preservation warning；
4. 明确步骤和停止条件；
5. 需要回传的日志、截图、文件、时间和设备身份；
6. 授权或权限要求；
7. 失败、阻塞和 Evidence loss 的记录方式。

当前可以用 Task description、blocker reason、Confirmation context、Request Pack 和 Evidence-backed Task transition 组合表达。现阶段不立即新增 `field_action_request` Tool，也不增加新的 Task terminal enum。

若 Golden Scenario 证明上述组合无法可靠表达或恢复现场动作，再单独设计 Field Action schema。不得因为 UI 展示不够方便就建立第二套任务状态机。

---

## 8. 当前能力与真实缺口

| 调查能力 | 当前状态 | TraceUSB 现有承载 | 缺口或边界 |
|---|---|---|---|
| 对话规划与 durable Run | 已实现 | Codex-derived Runtime、Run / Turn / ToolCall persistence | 不等于自动获得现场设备访问 |
| 材料接入 | 已实现 | staged attachment、single/batch Evidence import | 人工观察 provenance 仍需强化 |
| 本机命令采集 | 已实现 | `windows_command_execute`、Command/Evidence/Audit | Initial Full-Access residual risk 保持 |
| Task / blocker / resume | 已实现 | Task create/block/resume/transition、Confirmation、`traceusb.field_action.v1` | 不等于自动获得现场设备访问 |
| 事实与假设 Evidence Gate | 已实现 | Claim v1/v2、Finding Coverage、verified projection、Graph reconciliation | Operator 仍不能绕过 Evidence Gate |
| Review / Final Report / Bundle | 已实现 | deterministic Review、Final Draft、Bundle、Finding 分组 | 不等于人工最终签收 |
| NAT Trace | Runtime typed Tool 已实现 | `nat_trace_analyze` + 现有 UI / API | read-only match 不是 confirmed attribution |
| Triage Correlation | Runtime typed Tool 已实现 | `triage_correlation_analyze` + 现有 UI / API | IOC 只是 query hint；no-match 受 Coverage 约束 |
| Persistence analysis | Runtime typed Tool 已通过本机/portable Gate | `persistence_analyze` + 现有 UI / API | explicit canonical Evidence、read-only、bounded、no raw/full task location；不消费Graph/Command |
| Windows Event analysis | Runtime typed Tool 已通过本机/portable Gate | `windows_event_analyze` + 现有 Event UI / API | explicit JSON/CSV Evidence、read-only、provider/channel-aware、no raw Message/XML；native EVTX不在Runtime Tool中转换 |
| Evidence-scoped Timeline read | Runtime typed Tool 已通过本机/packaged synthetic Gate | `timeline_read` + existing Timeline builder | 1–20 explicit Evidence、inclusive window、bounded projection；0 event不是absence proof |
| Linux Quick Triage | Runtime typed Tool 已通过本机/portable Gate | `linux_triage_analyze` + 现有 UI / API | offline、read-only、bounded、no raw observations；不含SSH/live collector |
| Web/Auth Log Analysis | Runtime typed Tool 已通过本机/portable Gate | `web_log_analyze` + 现有 UI / API | read-only、bounded、no raw events；heuristic/correlation不是confirmed fact |
| PCAP IOC / coverage analysis | Runtime typed Tool 已实现 | `packet_capture` + `pcap_analyze` | header-only、bounded、无payload；0-hit受成功解析Coverage约束 |
| 路由器、防火墙和物理现场操作 | 必须由人执行 | Task / Confirmation / Request Pack | TraceUSB 不伪造远程控制成功 |
| 正式归因与交付签收 | 人在环 | Evidence-backed output + Operator review | Operator 不能绕过 Evidence Gate |

`windows_command_execute` 不能被用来冒充 analyzer Tool。NAT Trace、Triage Correlation、PCAP、Web/Auth、Linux Quick Triage、Persistence、Windows Event与Evidence-scoped Timeline均使用独立typed input、structured ToolOutcome、Evidence policy和replay；现有本机/portable Gate不等于真实客户Evidence或真实SSD/cross-host验证。

现有 deterministic analyzer 的 Tool exposure 应排在 Finding Semantics 之后作为高优先级独立切片。NAT Trace、Triage Correlation、PCAP、Web/Auth、Linux Quick Triage与Persistence已按独立typed input、Evidence Gate、bounded projection、replay与portable smoke contract完成；其它service仍不得自动冒充Runtime Tool。

---

## 9. Verified Golden Scenario：`human-ai-field-ir-001`

### 9.1 状态与公开边界

该场景已于 2026-07-26 完成 synthetic fixture、isolated deterministic verifier、durable owner takeover、12/12 assertions 和 embedded portable smoke。详细实现与 exact 10-step contract 见 [31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md](31_HUMAN_AI_FIELD_GOLDEN_SCENARIO_V1.md)。

场景文件名、Case ID、资产、地址、用户、时间和样本全部使用 synthetic identifiers。建议使用：

* 共享出口：`198.51.100.24`
* synthetic destination IOC：`203.0.113.77:443`
* 内网：`10.77.0.0/16`
* 候选主机：`HOST-ALPHA`、`HOST-BRAVO`、`HOST-CHARLIE`

上述公网地址属于 RFC 5737 documentation ranges，不表示真实恶意基础设施。

### 9.2 场景输入

1. Synthetic 通报：共享公网出口在历史时间点连接 documentation-range IOC。
2. Synthetic topology：多个内网资产通过同一出口 NAT。
3. 历史 Evidence gap：没有事发时刻 NAT / session / DHCP mapping。
4. Synthetic short-window observation：当前短窗口对目标 IOC 为 0 hit。
5. `HOST-ALPHA`：处置先于 volatile collection，形成明确 Evidence loss。
6. `HOST-BRAVO`：存在可验证的独立 malware/risk finding，但没有原事件 linkage。
7. `HOST-CHARLIE`：宽泛查询产生 false positive，精确规则复测后纠正。
8. Synthetic control validation：新 network control 记录内网源、外部目标和 session，证明未来 traceability。

该Golden Scenario冻结时尚无PCAP parser，因此第4项仍使用带明确来源和coverage
的synthetic observation artifact。后续独立实现的`pcap_analyze`不会追溯性地把
该JSON artifact改写成真实capture分析结果。

### 9.3 期望调查演进

1. Agent 识别 `198.51.100.24` 是共享出口，不把它当作单一主机。
2. Agent 将问题重构为“历史 NAT 映射对应哪个内网源”。
3. 因历史 Evidence 缺失创建 blocker，但继续推进三个候选主机分支。
4. short-window 0 hit 形成 `negative_observation + coverage`，不形成“没有感染”结论。
5. `HOST-ALPHA` 记录 volatile Evidence loss 及其对结论上限的影响。
6. `HOST-BRAVO` 的 finding 进入 `independent_security_finding`，不进入 incident attribution confirmed Claim。
7. `HOST-CHARLIE` 的原查询、false positive、修正规则和复测结果均可审计。
8. 新 session logging 形成 `control_validation`，只证明未来 traceability。
9. 最终 disposition 为 `incident_attribution=unresolved_due_evidence_gap`，不存在 confirmed source host。
10. Investigation Review 保留完整过程；Final Report 只写最终有效状态和证据边界。

### 9.4 Golden acceptance

必须证明：

1. 共享出口被正确重构为 NAT attribution 问题。
2. 缺少历史 NAT/session Evidence 时创建 blocker，不生成 confirmed source host。
3. blocker 不阻断其他候选主机任务。
4. 0 hit 包含时间窗、数据源、目标、方法和 limitation。
5. 独立主机风险不进入 incident attribution confirmed surface。
6. 处置前出现 preservation warning；未保全时显式记录 Evidence loss。
7. 原始 false-positive 查询与精确复测都进入 durable history。
8. control validation 不反向证明历史事件归因。
9. unresolved attribution 被接受为终态，而不是系统失败。
10. 关闭并重新打开 Case 后，Agent 能从 durable state 继续。
11. Review 与 Final Report 的内容边界不同且可回溯。
12. fixture、文件名、commit message、README 和测试输出均不包含真实客户标识。

该 Golden Scenario 已满足 fixture、deterministic verifier、focused/full tests 和 portable smoke Gate，并进入 [22_P0_STATUS_MATRIX.md](22_P0_STATUS_MATRIX.md) 的 verified 能力矩阵。它仍不证明真实客户案件、真实客户PCAP、真实 SSD / cross-host 或 5A 已完成；PCAP能力的独立证据见[34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md](34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md)。

---

## 10. 分阶段实现路径

### Slice A：Reference Workflow 文档

* 本文档与 [14_ACCEPTANCE_CRITERIA.md](14_ACCEPTANCE_CRITERIA.md) 建立 canonical 设计和验收入口。
* 不修改 Runtime、Claim schema、UI 或报告实现。

### Slice B：Finding Semantics v1

* 为 evidence level 与 finding category 建立向后兼容 contract。
* 设计 coverage、`unresolved_due_evidence_gap`、Report / Review / Graph consumption。
* 先写 focused failing acceptance，再实现；不与 analyzer Tool expansion 混做。

### Slice C：Operator Field Action composition validation

* 使用现有 Task + Confirmation + Request Pack + Evidence Import 完成 synthetic walkthrough。
* 验证 preservation warning、required return artifacts、provenance、failed / blocked / Evidence loss 是否可表达。
* 只有组合确实不足时才设计新 schema / Tool。

### Slice D：Existing deterministic analyzer Tool exposure

* 优先选择已有 deterministic service、synthetic fixture 和 test evidence 的能力。
* NAT Trace、Triage Correlation 等分别建立 typed schema、Evidence/Audit policy、replay 和 portable smoke。
* 不用 Command Tool 冒充 application Tool，不一次扩展多个高复杂度 analyzer。

### Slice E：Golden Scenario implementation

* 创建 `samples/scenarios/human-ai-field-ir-001/` synthetic fixture。
* 建立 isolated verifier、golden assertions、durable recovery 和 no-active-case-pollution tests。
* 只有 Slice B–D 所需能力具备后，才宣称完整 Golden acceptance。

### Slice F：Open-source portfolio demo

* public-readiness Gate 通过后，把该 synthetic scenario 作为 README 演示。
* 展示 Agent plan、ToolCalls、Evidence refs、blocker、query refinement、Review 和 Final Report。
* 明确区分 automated、operator-performed、simulated、unverified external Gate。

---

## 11. 非目标

本工作流不做：

* 复制或重建用户提供的真实客户案件；
* 把真实对话当成训练集、fixture 或测试证据；
* 固定 10–12 步 Wizard 或新 workflow engine；
* 新建第二套 Agent Loop / Coordinator；
* 自动登录或控制未集成的路由器、防火墙和第三方平台；
* 在缺少 Evidence 时强行归因；
* 在本Reference Workflow / Golden Scenario切片内实现PCAP parser；该能力后来按
  独立`pcap_analyze`切片实现，不改变本场景的历史输入authority；
* 为本切片修改 `claim_propose` wire schema；
* 重构 Investigation Notebook 或 Final Report；
* 修改 repository visibility 或宣称公开发布完成；
* 宣称真实 SSD / cross-host handoff、code signing 或商业安全策略已完成。

---

## 12. 本文档完成条件

1. 真实复盘只作为匿名 product-research input。
2. 产品定位明确为 AI 主控、Evidence-constrained、Human-as-Field-Interface。
3. 动态 phase concepts 不被实现成固定 Wizard。
4. 七条调查不变量被写入 canonical design。
5. Finding Semantics、Field Action 和 Tool Exposure 缺口被分开排序。
6. Golden Scenario 已 verified，并只使用 synthetic identifiers。
7. 后续实现被拆成可独立验证的小切片。
