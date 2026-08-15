# 16_CONFIRMED_DECISIONS.md：已确认产品决策

## 1. 决策来源

本文件记录 2026-06-24 用户明确确认的产品决策。

若本文件与早期设计文档存在冲突，以本文件为准。

## 2. 初始产品形态

当前阶段采用 Initial Full-Access Prototype。

核心原则：

1. 先做出权限最高、能力完整、可快速验证的原型。
2. 不要在初次开发阶段提前加入命令限制、危险操作限制、默认脱敏或复杂审批。
3. 先证明产品能完成真实应急溯源流程，再在后续产品化阶段做安全减法。

## 3. AI 命令执行

AI 必须能够在主机上执行任意命令。

P0 优先支持 Windows 命令执行：

* PowerShell
* cmd
* 当前进程权限下可运行的系统命令
* 管理员权限运行时的高权限命令

每次命令执行仍应记录 command_id、command_text、stdout、stderr、exit_code、执行时间、输出文件和 evidence_id。

## 4. 数据展示与脱敏

初始原型不做默认脱敏。

要求：

* 原始日志完整保留。
* UI 展示原始字段。
* 报告草稿可引用原始证据。
* 命令输出不默认遮罩。

后续产品化阶段再加入脱敏、遮罩、导出策略和云端发送策略。

## 5. MiniMax 云端 LLM

云端 LLM 使用 MiniMax。

配置：

* API Key 环境变量：`MiniMax_API_KEY`
* Anthropic-compatible base URL：`https://api.minimaxi.com/anthropic`
* 默认模型：`MiniMax-M3`
* 参考文档：https://platform.minimaxi.com/docs/api-reference/text-anthropic-api

实现要求：

* 不硬编码 API Key。
* 不在日志或 UI 中显示 API Key。
* 若环境变量缺失，UI 应提示配置 `MiniMax_API_KEY`。

读取顺序：

1. 系统环境变量 `MiniMax_API_KEY`。
2. 可选便携配置 `config/local.env`。
3. UI 临时输入或配置提示。

当前用户已确认 `MiniMax_API_KEY` 是系统变量。P0 只需要读取该系统变量即可，`config/local.env` 作为没有系统变量时的兜底方案。

## 6. UI 语言

UI 必须支持简体中文与英文两种完整界面语言，默认使用简体中文。

要求：

1. `zh-CN` 为首次启动和缺失配置时的默认 locale，`en-US` 为完整可切换 locale。
2. 用户可见的导航、按钮、表单、状态、错误、空状态、帮助、确认提示和报告交互文案不得继续散落硬编码，必须进入统一 i18n message catalog。
3. 用户选择应持久化；未知、缺失或损坏 locale 必须确定性回退到 `zh-CN`。
4. IOC、Playbook、Evidence、Evidence ID、Task、Graph、RAG、Timeline、Command 等安全术语可以在中文界面保留英文，但句子和操作说明默认使用中文。
5. 新增 UI 功能必须同时补齐 `zh-CN` 与 `en-US`，不得长期以“一种语言已实现、另一种以后再补”作为完成状态。
6. 中文与英文都要验证长文本、按钮宽度、表格列、Tool Card、错误状态和小屏溢出。

## 7. 运行平台

P0 先做 Windows 版本。

兼容目标：

* Windows 10
* Windows 11

Linux 相关能力先保留日志导入和数据模型设计，不作为 P0 实现阻断项。

## 8. 后续需要补充的设计文档

进入实现前，应补充：

1. P0 数据库字段设计文档。
2. Windows AI Direct Command 执行器设计文档。
3. 第一批 Windows Playbook 文档。
4. MiniMax Orchestrator 接入设计文档。

## 9. 技术栈

P0 采用本地 Web 应用架构，交付上提供 Windows 软件体验。

确认技术栈：

* Backend：Python + FastAPI
* Frontend：React + Vite + TypeScript
* UI：Ant Design
* Graph：React Flow
* Chart / Timeline：ECharts
* Command Console：xterm.js 或自定义 Console Panel
* Database：SQLite
* ORM / Schema：SQLModel 或 SQLAlchemy + Pydantic
* AI Orchestrator：P0 自研轻量 orchestrator，后续可接 LangGraph
* LLM：MiniMax Anthropic-compatible API
* Packaging：PyInstaller 生成 `TraceUSB.exe`，后续可评估 Tauri

## 10. 启动形态

P0 采用“本地 Web 应用 + `TraceUSB.exe` 启动器自动打开浏览器”的方案。

流程：

1. 用户双击 `TraceUSB.exe`。
2. 启动器检查运行权限。
3. 启动器启动本地 FastAPI 后端。
4. 启动器自动打开浏览器访问本地 Web UI。

P0 接受浏览器 UI。后续产品化阶段再考虑 Tauri 桌面壳。

## 11. 管理员权限策略

P0 默认提示用户以管理员权限运行。

如果用户以普通权限启动，系统不阻断运行，但必须在 UI 中提示：

* 当前为普通权限。
* 部分 Windows 取证和命令执行能力可能受限。
* 建议以管理员权限重启。

## 12. AI Agent Loop

P0 允许 AI Direct Command 连续多步自主执行。

默认规则：

* 最大连续执行步数：10 步。
* 每一步命令、输出、exit code、耗时、evidence_id 必须落盘。
* 达到最大步数后停止并生成阶段性总结。
* 用户可以在 UI 中查看完整命令链路。

## 13. 案件工作区

P0 默认并固定使用当前 `TRACEUSB_HOME/cases/`。

Settings 可选择并持久化当前 `TRACEUSB_HOME/cases/` 下的 Active Case。P0 不在运行时挂载外部 cases_root，也不切换 `TRACEUSB_HOME`。外部工作区选择能力保留为后续产品化议题，需要单独设计路径迁移、证据链恢复和安全边界。

## 14. 命令输出体积策略

命令 stdout / stderr 原文必须完整落盘。

UI 默认展示摘要视图：

* stdout 前后片段
* stderr 前后片段
* 原始输出文件路径
* evidence_id

用户可以打开或导出完整原始输出。

## 15. AI 阶段推进记录

阶段性输出不做成完整客户报告。

P0 的阶段性输出定位为 AI 阶段推进记录：

* 主要用于 AI 恢复上下文和继续推进调查。
* 同时让人快速看懂当前查到哪一步。
* 必须说明当前进展、瓶颈和下一步建议。
* 不需要完整正式报告结构。
* 最终正式报告在完整溯源结束后再生成。

## 16. 内置模拟测试数据

P0 由项目内置模拟多跳溯源样例，不要求用户提供真实日志。

样例目录：

* `samples/scenarios/multi-hop-trace-001/`

该样例覆盖：

* 上级通报 IOC
* 边界防火墙日志
* 资产表
* 客户补充信息
* 路由器 NAT 日志
* DHCP 资产定位
* Windows 网络连接样例
* Windows 进程样例
* AI 阶段推进记录样例

## 17. 移动硬盘盘符与绝对路径

TraceUSB 必须支持移动硬盘盘符变化。

确认规则：

1. `TraceUSB.exe` 启动时根据自身所在目录确认当前 `TRACEUSB_HOME`。
2. AI Direct Command 执行结果必须保存到移动硬盘当前案件目录。
3. 命令记录必须保存当前运行时绝对路径。
4. 命令记录也必须保存相对 `TRACEUSB_HOME` 的相对路径。
5. UI 当前运行时优先使用绝对路径打开文件。
6. 如果下次启动盘符变化，系统使用相对路径重新计算新的绝对路径。

示例：

* `traceusb_home_abs = E:\TraceUSB`
* `case_dir_abs = E:\TraceUSB\cases\CASE-20260624`
* `stdout_abs_path = E:\TraceUSB\cases\CASE-20260624\evidence\commands\CMD-0001.stdout.txt`
* `stdout_rel_path = cases\CASE-20260624\evidence\commands\CMD-0001.stdout.txt`

## 18. 第一版调查闭环与首批用户

2026-07-24 用户确认第一版“完整调查闭环”的验收终点为：

1. 证据接入。
2. AI 主控调查与 Tool 调用。
3. Evidence-backed conclusion。
4. 报告与处置建议。

自动隔离、自动封禁和自动清除不属于第一版闭环验收目标，后续必须作为独立产品化切片设计。该边界不删除 Initial Full-Access Prototype 已有的 AI Direct Command 能力，只表示自动处置不是第一版完成声明的必要条件。

第一批重点用户为安全服务公司的现场应急人员。企业内部 SOC / 应急响应团队仍是可兼容用户，但不与首批现场工作流同等优先。

## 19. GitHub 开源与求职作品集方向

2026-07-24 用户确认希望将 TraceUSB 发布到 GitHub，作为开源软件和“网络安全 + Agent”求职作品集。

确认边界：

1. GitHub 公开源码与公开 Windows binary 是两个独立 Gate。
2. 当前 private repository 在完成 current tree / full Git history secret、客户数据、第三方许可证和 binary provenance 审计前不得直接切换为 public。
3. 公开前应具备真实、可复核的 README、架构说明、synthetic demo、测试/CI、`SECURITY.md`、贡献指南、许可证与第三方 NOTICE。
4. README、Release 和求职材料必须明确区分已验证能力、simulated-media evidence、真实 SSD / cross-host 缺口、code signing 缺口和 productization residual risk。
5. 仓库 visibility change 属于最终外部发布动作，必须在 public-readiness Gate 通过后由用户再次明确批准。
6. 用户已确认 TraceUSB 仓库采用 Apache License 2.0。根目录必须保留标准 `LICENSE`，并通过 `NOTICE` / modification notice 保留适用的上游归属和修改说明。
7. Apache-2.0 选择不等于第三方许可证审计已经完成；公开前仍必须审计 vendored source、Python/npm/Rust 依赖、Codex-derived Runtime、binary、字体、图标、截图和其他素材，并补齐适用的第三方 NOTICE。
8. 首次 GitHub 发布只公开源码，不附带 unsigned `TraceUSB.exe`、portable ZIP 或其他 Windows binary。公开 Windows binary 必须等待独立 binary-readiness Gate，并明确 code signing、SmartScreen、publisher identity、构建 provenance、第三方许可证和 artifact hygiene 状态。

## 20. 真实客户证据与 MiniMax

2026-07-24 用户选择：获得客户明确授权后，Agent 可以自动向 MiniMax 发送当前调查所需的必要完整原始片段。

该选择不等于无边界上传整个案件，必须满足：

1. 已有可追溯的客户授权、案件范围和允许的云端处理边界。
2. 只发送当前调查所需的 Evidence / 文件片段，不默认上传整个 Case 工作区。
3. 每次 outbound request 在 transport 前必须把当前 Case、Turn / Tool、具体 Evidence / 文件引用、数据类别和 byte bounds 与仍有效的客户授权范围做 deterministic pre-transmission check；交互式逐次批准或仍有效的 pre-approved case scope 均可满足。用户选择的自动发送语义表示落在有效预授权范围内时不要求每次人工点击确认，范围缺失、过期或不匹配时必须阻断。
4. 审计至少记录 provider、model、case、触发 Turn / Tool、Evidence / 文件引用、数据类别、字节数、hash、时间、authorization / approval source 和 scope-check decision。
5. API Key、token、凭据和授权材料正文不得写入 prompt、UI、日志、报告或审计详情。
6. 开源默认配置不得假设真实客户已经授权；synthetic fixture 和本地授权实验室继续作为默认公开演示数据。

2026-07-27 该方向已实现为
`docs/design/39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md`：
case-local pre-authorization、existing Evidence/category/24h TTL/bounded quota、
exact第26个Runtime Tool、opaque ToolOutcome、provider-bound one-shot substitution、
`sent/outcome_unknown`、API/UI inspector与synthetic/package Gate均已完成。

完成声明仍不包括真实客户授权真实性、真实客户Evidence、live provider、
authenticated operator/RBAC、通用DLP、手工chat粘贴、Full-Access Command主动外传、
provider retention/DPA或法律意见。

### 20.1 2026-07-29 Initial Full-Access Prototype 简化决定

用户决定不把细粒度客户授权、Evidence类别、TTL、quota或逐文件批准作为当前主体产品
的必经流程。Initial Full-Access Prototype 中，操作员为当前 Case 一次性启用
MiniMax完全案件分析访问后，TraceUSB可以按调查需要自动向MiniMax发送当前Case中的
Evidence或派生材料，不再逐项请求上传批准。

既有Customer-authorized MiniMax Evidence Egress v1保留为可选的受控产品化能力和
工程基础，但不作为Full-Access Prototype默认调查路径的阻塞项。简化不取消以下最低
技术边界：只允许current-Case canonical Evidence、不得发送TraceUSB自己的API Key /
token /运行凭据、遵守provider请求与文件大小限制、记录实际发送对象与结果Audit。
磁盘镜像等超大或provider不支持的格式必须先在本地解析并发送派生Evidence；这属于
技术可执行性约束，不是细粒度上传审批。

“本地解析”不得实现为阻止MiniMax访问案件数据的策略Gate。当前Case中的全部Evidence
都属于可供模型分析的数据范围；如果单次API请求无法承载，TraceUSB必须自动采用解析、
索引、分块、迭代读取或受支持文件上传，让MiniMax能够继续请求任意相关内容。每次请求
的大小上限只解决provider/context技术限制，不得演变为总量授权、人工逐项审批或模型
不可继续读取的证据屏障。

## 21. 外部验证、受控高权限测试与待确认策略

2026-07-24 用户确认：

1. 真实移动 SSD / 第二台 Windows 主机的 cross-host handoff verification 延后；缺少第二台电脑不阻塞当前单机开发，也不得把 simulated-media verification 改写为真实外部验证。
2. 当前开发机允许对 TraceUSB 自己启动的临时 Backend、Runtime、Command 子进程和合成测试进程执行受控管理员权限 / process-kill 恢复验证。
3. 上述开发授权不包括结束无关用户程序或 Windows / 安全软件系统进程，不包括重启、关闭安全防护、修改启动项或删除用户数据；超出范围时必须重新获得具体确认。
4. Code signing 继续延后到首次外部试点或公开 Windows binary 发布前评估；它不是公开源码的前置条件。

2026-07-26 用户进一步确认：

1. 不同物理Windows主机的physical cross-host verification排到项目主体开发完成后的
   最终外部验收阶段；当前不再为获取第二台电脑阻塞产品开发。
2. 用户以后有可用电脑和时间时，再按
   `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`执行；在真实输出出现前继续标记
   `physical cross-host pending`。
3. 已完成的F:同主机和Windows 10 VMware Guest证据只允许声明
   `virtual-host / cross-OS-instance verified`，不得升级为不同物理主机已验证。

2026-07-24 用户确认商业版 / 公开稳定版采用分级确认策略 5A：

1. 读取、Evidence 检索和普通采集可自动执行，但仍必须满足 Case scope、权限、审计、Evidence 和 secret boundary。
2. 会改变主机状态的命令或 Tool 必须先获得明确确认。
3. 凭据使用、横向移动、主机隔离、进程终止以及可能破坏数据、系统状态或可用性的动作必须逐项确认，不得由一个宽泛确认无限授权。
4. 每次确认必须记录请求动作、目标、风险、Evidence / Task refs、操作者、决定、时间和后续实际结果。

该策略最初只是 productization target；现有 Runtime conversational confirmation 仍只
是 workflow state，不得被宣传为完整商业安全控制。

2026-07-27 设计、威胁模型、closed profile/classifier、V5 Action Approval authority、
中央 Command Gate、Runtime / Direct API、Quick Triage / fixed EVTX vetted path、UI、
Audit、replay/recovery、synthetic process-kill 和 embedded portable Gate 已完成。
因此 5A 可以表述为 `opt-in implemented / synthetic-package verified`。版本边界保持：

1. 当前默认仍为 `prototype_full_access`，没有静默切换商业默认；
2. `commercial_5a` 不是命令白名单、默认脱敏、RBAC、认证操作者或双人审批；
3. `operator_label` 是 self-declared，不是数字签名；
4. 本机 probe 只结束自己创建的 synthetic child，不等于真实客户主机验证；
5. 公开 Windows binary、code signing、tamper-resistant enforcement 和真实客户现场
   仍走独立 Gate。

## 22. AI 主控正式报告导出边界

第一版闭环已经确认以 Evidence-backed conclusion、报告与处置建议为终点。
2026-07-27 该闭环进一步落地为 `final_report_export` Runtime Tool：

1. Runtime 只能选择 `variant=full|brief` 与 `format=docx|pdf`；Markdown 继续由
   `final_report_draft_generate` 负责。
2. Tool 必须复用既有 deterministic report service，不接受自定义路径、文件名、
   模板、Claim 或报告正文。
3. 成功只返回 exact 一个 portable ArtifactRef 与既有 report Audit；不得创建新的
   Evidence、Claim、Graph fact、Task 或 Command。
4. 报告中的 Confirmed Facts 仍只来自 verified Claim adapter，并保留 Evidence ID；
   导出行为本身不构成事实确认或人工批准。
5. completed replay 不重复生成文件或 Audit；post-write uncertainty 必须记为
   `outcome_unknown` 并禁止自动重试。
6. DOCX/PDF 仍标记为 `DRAFT - 待人工复核`。客户品牌模板、签名、审批、RBAC、
   自动外发和真实客户报告验证继续属于独立后续 Gate。

canonical design：`docs/design/40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md`。

## 23. AI 主控 Evidence Timeline 读取边界

2026-07-27 主体产品闭环继续增加 `timeline_read` Runtime Tool：

1. Runtime 必须显式提交1–20个current-Case Evidence IDs，不能默认读取整个Case。
2. 所有Evidence在执行前通过membership、metadata、canonical portable path、
   SHA256和tamper/reparse integrity Gate。
3. Tool复用existing deterministic Timeline builder，只增加source、timezone-aware
   inclusive window、asc/desc、1–100 limit和bounded model projection。
4. 返回可以包含portable relative path与per-event Evidence refs，但不得包含absolute
   path、Raw Evidence bytes、未知raw字段或无界事件数组。
5. 0 event只表示请求Evidence/source/time Coverage内没有Timeline projection，
   不证明历史活动不存在；Timeline observation不能直接升级为confirmed fact。
6. Tool handler完全只读，不写Case文件、领域case.db记录、Audit、Graph、Task、
   Command、Evidence或Claim，不调用LLM；Runtime仍持久化durable ToolCall envelope，
   completed replay返回exact original ToolOutcome。
7. 该Tool形成exact 28-domain-tool boundary，但单Turn step budget继续为10。

canonical design：`docs/design/41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md`。

## 24. AI 主控 Evidence Traceability 读取边界

2026-07-27 主体产品闭环继续增加 `traceability_read` Runtime Tool：

1. Runtime必须显式提交1–10个current-Case Evidence IDs作为authority anchor；
   不接受任意edge/node/audit ID或path遍历。
2. 所有requested Evidence在聚合前通过membership、metadata、canonical portable
   path、SHA256与tamper/reparse integrity Gate。
3. Tool复用existing `build_evidence_traceability()`，只投影bounded
   Graph/Command/Task/Audit linkage与per-relation total/returned/truncated Coverage。
4. ToolOutcome不得包含absolute path、Command text/output、Raw Evidence/notes、
   Audit details、Graph properties、自由form Task text或existing HTTP
   confirmed-fact/hypothesis narrative。
5. linkage和0-linkage都只是current Case store observation，不是incident
   attribution、恶意性、调查完备性或absence proof；后续结论仍须`claim_propose`。
6. Tool handler只读，不写领域状态或调用LLM；Runtime仍持久化durable ToolCall
   envelope，completed replay返回exact original ToolOutcome。
7. 该Tool形成exact 29-domain-tool boundary，单Turn step budget继续为10。

canonical design：
`docs/design/42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md`。

## 25. 双语与产品级 UI 设计方向

2026-07-27 用户进一步确认：

1. TraceUSB 前端必须支持简体中文和英文双语，默认简体中文；该要求是产品能力，不是发布前临时翻译。
2. 后续 `AI Investigation Console UX/UI v2` 必须先完成用户场景、信息架构、关键状态、线框和视觉系统，再实施页面重构，不能继续把 Ant Design 组件堆叠等同于 UI 设计。
3. 视觉目标是现代、专业、具有安全调查产品辨识度且足够精致；“炫酷”不能以牺牲可读性、证据语义、审计可追溯性、信息密度或现场操作效率为代价。
4. 设计前应研究公开可访问、业界评价良好的安全运营、可观测性、开发者工具和 AI Agent 产品，记录可借鉴的信息架构、层级、色彩、动效和交互模式；只参考模式，不复制受版权保护的素材、品牌或专有界面。
5. 验收必须包含中文和英文的真实浏览器截图/视觉检查、常见桌面分辨率、空/载入/成功/失败/阻塞/审批等状态，以及无横向溢出和无明显文本截断。
6. 当前已有前端只可表述为功能原型；在上述设计、实现和视觉验证完成前，不得宣称产品级前端设计已经完成。

## 26. Clean public history策略

2026-07-28 用户批准strategy A：

1. 首次GitHub source-only发布建立独立clean public history。
2. 不重写现有private development history；现有仓库作为permanent private
   archive保留，不存在未来直接转public的路径。
3. clean candidate只复制冻结source commit的tree/blob object closure，在全新repo
   创建single root commit；不得复制private commit、parent、tag、note、ref、
   reflog、remote、alternates或extra object。
4. local builder必须offline、fail closed、无remote/no-push，验证tree与object-set
   exact equality；不得删除或覆盖existing output。
5. 首次公开后clean public repository成为新的公开开发主线，不长期维护两套活跃
   history；one-way content patch如有需要另行设计。
6. 用户批准strategy A不等于已确认public author name/email，不等于authorized
   human Manual Review Ledger完成，也不等于批准push或repository visibility。
7. placeholder identity只能生成本地`probe_built`，不得作为final root commit。

详细设计与operator流程见：

- `docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md`
- `docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md`
- `docs/operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md`

## 27. 第一版产品体验与离线调查接力

2026-07-29 用户确认采用以下第一版产品体验基线：

1. 第一版优先把异常外联 / C2、疑似主机感染和 NAT 后源主机追踪做深，覆盖
   Windows 主机、网络日志、EVTX、PCAP、样本和多主机 Case；勒索、账号失陷等
   事件类型后续扩展，不以“第一版支持所有事件类型”为完成目标。
2. AI 自动连续推进安全读取、Evidence 检索、确定性分析和普通采集；只有缺少现场
   资料、需要物理操作或命中高风险动作策略时才打断操作员。开发期
   `prototype_full_access` 与公开稳定版 `commercial_5a` 的既有版本边界保持不变。
3. 产品以安全服务公司的专业现场应急人员为第一用户，同时使用渐进披露、明确下一步
   和可展开技术细节降低初级操作员的使用门槛；不把产品降级为隐藏证据语义的消费级
   向导。
4. 首次启动采用“环境检查 → 继续案件 / 创建案件 / 演示案件 → 确认授权范围 →
   输入调查目标并添加 Evidence → 进入 AI Investigation Console”的短路径，不要求
   操作员先理解全部 inspector 页面。
5. 无网络或 MiniMax 不可用时，产品不能只显示错误或完全失效。除本地确定性能力外，
   需要提供 `Offline Investigation Handoff / 离线调查接力`：
   - 在无网目标主机上继续创建 Case、导入 Evidence、执行允许的本地采集与确定性
     分析，并保存截图、命令结果、Artifact、Task、Blocker、Claim、Audit 和调查进度；
   - 生成可校验、可移交的 Investigation Handoff Bundle，包含案件目标、Evidence /
     Artifact 清单及选定原始材料、截图、命令与结果、调查阶段、已验证结论、Evidence
     gap、未完成任务、下一步建议、报告草稿、相对路径、SHA256 和 provenance；
   - Bundle 可以在受信任的联网电脑上由 TraceUSB 继续打开，也可以生成开放的
     AI Review Pack 供其他 AI 软件辅助分析；
   - 联网电脑上的 AI 只能对离线材料提供分析、命令和现场操作建议，不能声称已经在
     原目标主机执行自动化动作；操作员返回目标主机执行后，应能把新增结果作为
     Evidence 导回原 Case，形成可审计的往返接力；
   - 导出动作本身不向外部上传数据。当前Case启用MiniMax完全案件分析访问后，可按
     调查需要把Bundle或其中材料发送给MiniMax，不再逐文件批准；发送给其他第三方
     AI仍由操作员自行决定。TraceUSB API Key、token和自身运行凭据绝不进入导出包，
     完整原始Evidence可能包含客户敏感信息，导出界面保留一次性明确提示。
6. 默认视觉保持“深色安全工作台外壳 + 高对比证据内容区 + 克制状态色”，强调现代、
   专业和调查辨识度，不采用影响长时间阅读的满屏霓虹效果。
7. AI 默认输出采用行动导向结构：当前判断、Evidence 依据、Evidence gap、正在执行、
   需要操作员处理和下一步；命令原文、Tool / Audit 详情和长篇技术解释默认可展开。

`Investigation Handoff Bundle` 是比既有 Case Evidence Bundle 更高层的完整调查接力
能力。后续必须独立设计 schema、完整性、大小边界、敏感数据提示、TraceUSB 重开 /
导入、开放 AI Review Pack、往返 Evidence 合并、replay / recovery、UI 和 portable
验证；在这些 Gate 完成前不得把现有 Evidence Bundle 宣称为完整离线调查接力。

## 28. 三档操作权限与“完全访问”语义

2026-07-29 用户确认后续产品提供“请求批准 / 按策略自动执行 / 完全访问”三档操作
权限。“完全访问”是current-Case / authorized-target范围内的一次性整体授权：只能由
操作员显式选择，模型不能自行启用；启用后读取、采集、写入、凭据使用、横向移动、
提权、主机隔离、进程终止、删除及其他可能改变状态或影响可用性的动作均不再逐项请求
批准。模式选择本身是该Case唯一的操作授权点。

完全访问取消的是后续人工审批，不取消target allowlist、Case binding、超时、资源
上限、确定性参数校验、Evidence / Command / Audit持久化、失败状态、暂停/撤销和紧急
停止。既有`commercial_5a`继续对应“按策略自动执行”档，不得错误显示为完全访问；
当前`prototype_full_access`是完全访问档的实现基础。公开稳定版是否默认选择哪一档仍
属于release默认值，不改变三档本身的语义。

## 29. Tool-first 非文本分析与主机操作

2026-07-29 用户确认：MiniMax负责规划、判断、关联和解释，但不能被假定为能够直接
解析任意二进制Evidence或直接操作Windows。PCAP/PCAPNG、EVTX、磁盘与内存镜像、
可执行文件、压缩包、图片/OCR、注册表和真实主机操作必须通过TraceUSB Tool完成。

1. Tool负责文件格式验证、解析、检索、计算、系统调用和结果落盘；MiniMax通过稳定
   schema提交目标、Evidence引用和查询意图，并消费结构化结果。
2. ToolOutcome必须保留Evidence ID、Coverage、限制、错误、Artifact、hash和Audit
   引用，使模型不能把解析失败、截断或0-hit误写成完整结论。
3. 完全访问模式下，Tool的分块、索引和迭代读取只解决格式、资源与context限制，不得
   变成逐Evidence人工审批；MiniMax可以继续调用Tool读取当前Case的后续内容。
4. 现有`pcap_analyze` v1只覆盖PCAP/PCAPNG容器、L2/L3/L4 header、时间窗及
   IP/CIDR/port/protocol匹配，不支持payload、TCP stream reassembly、DNS/TLS/HTTP
   dissector或文件提取，不能宣称已经完成完整流量分析。
5. 后续深度PCAP能力优先设计为受控的本地协议分析Tool：评估并集成TShark作为Windows
   portable首选解析引擎，按需要评估Zeek/Suricata等派生日志或检测引擎；依赖必须先
   通过版本锁定、许可证、来源、打包体积和离线运行Gate。MiniMax只消费TraceUSB投影
   的会话、协议、DNS、TLS、HTTP、IOC和按需stream/packet结果，不直接猜测原始字节。
6. 主机命令、采集、进程、服务、网络、文件与其他状态变更同样必须经过Tool Registry
   和确定性执行器，不能通过前端UI macro或模型叙述假装已经执行。

Tool-first是主体Agent架构要求，不是可选的后期插件。新增Tool仍须复用Investigation
Kernel的Case binding、Evidence、Command、Artifact和Audit authority，并通过source、
packaged、portable及相应真实格式fixture验证。

## 30. 产品优先级、默认体验与后续能力偏好

2026-07-29 用户确认：

1. 当前开发只以做成真正可用、体验优秀的TraceUSB产品为目标，不为求职作品集单独
   安排功能、视觉噱头或技术包装。一个好产品自然可以成为好作品；README、截图和
   walkthrough只能如实呈现实际产品，不反向驱动产品路线。
2. 企业中心化、多租户SOC平台、团队服务端或永久单机等长期形态暂不决定。当前只把
   便携式本地TraceUSB做好，不为未来平台假设提前增加分布式或多租户复杂度。
3. 公开稳定版的推荐默认权限为“按策略自动执行”，用户可以显式切换“完全访问”；
   当前开发期`prototype_full_access`默认值保持不变。切换完全访问后的无逐项审批
   语义以第28节为准。
4. MiniMax继续作为默认模型；内部保持provider抽象，主体产品稳定后再评估Ollama、
   本地模型及其他云端模型，不以第一版同时支持多模型为完成条件。
5. Tool交付采用“核心内置 + 可预装Tool Packs”：常用PCAP、EVTX、基础样本分析和
   Windows采集应开箱即用；Volatility、Zeek、Suricata及完整磁盘取证等较重能力可以
   作为提前装入移动SSD、断网可用的可选Pack。不得把目标主机预装第三方工具作为默认
   前提。
6. 原型阶段不强制案件加密；稳定版提供可选案件加密保险库与恢复机制。密钥管理、
   遗失恢复、跨主机可移植性和失败状态必须独立设计并验证，不能只给ZIP增加密码。
7. 交付面同时支持现场简报、正式完整调查报告、Evidence Bundle、Investigation
   Handoff Bundle、Markdown/JSON开放格式及DOCX/PDF客户格式。
8. 产品名称继续使用`TraceUSB`，推荐英文副标题
   `Portable AI Incident Response & Forensics`，中文副标题
   `便携式AI应急响应与调查取证工作台`。后续可做视觉品牌完善，但不再以改名作为
   当前开发议题。

---
