export const SUPPORTED_LOCALES = ["zh-CN", "en-US"] as const;

export type AppLocale = (typeof SUPPORTED_LOCALES)[number];

export const DEFAULT_LOCALE: AppLocale = "zh-CN";
export const LOCALE_STORAGE_KEY = "traceusb.locale";

const zhCN = {
  "app.brand.subtitle": "AI 应急调查工作台",
  "app.header.eyebrow": "现场应急响应 / Incident Response",
  "app.header.title": "AI 调查主控台",
  "app.header.subtitle":
    "对话主控调查，Evidence、Graph、Command 与 Report 作为可审计检查面。",
  "app.status.currentCase": "当前案件",
  "app.status.noActiveCase": "尚未选择案件",
  "app.status.runtime": "运行模式",
  "app.status.evidenceGated": "Evidence Gate 已启用",
  "app.status.evidenceBoundaryShort": "AI 建议必须回到 Evidence 才能确认",
  "app.status.conclusionNeedsEvidence": "结论需证据确认",
  "app.locale.label": "界面语言",
  "app.locale.zh": "中文",
  "app.locale.en": "English",
  "app.a11y.skipToMain": "跳到主要内容",
  "app.a11y.primaryNavigation": "主要调查导航",
  "app.a11y.mainContent": "案件调查工作区",
  "app.nav.group.investigate": "调查",
  "app.nav.group.analyze": "分析与证据",
  "app.nav.group.deliver": "执行与交付",
  "app.nav.console": "AI 调查主控",
  "app.nav.advanced": "高级工作台",
  "app.nav.dashboard": "案件概览",
  "app.nav.notebook": "调查笔记",
  "app.nav.scenario": "样例导入",
  "app.nav.import": "证据导入",
  "app.nav.evidence": "证据检索",
  "app.nav.graph": "调查图谱",
  "app.nav.nat": "NAT 溯源",
  "app.nav.command": "命令中心",
  "app.nav.recommendations": "AI 建议",
  "app.nav.progress": "调查推进记录",
  "app.nav.settings": "设置",
  "app.advanced.eyebrow": "按需打开",
  "app.advanced.title": "高级工作台",
  "app.advanced.description": "这些页面用于深入检查证据、运行记录和交付状态。日常调查无需手动编排它们。",
  "firstRun.badge": "首次使用 · 可离线开始",
  "firstRun.title": "从可信案件开始，而不是从错误提示开始",
  "firstRun.titleActive": "当前案件已就绪，先确认授权范围",
  "firstRun.titleRecovery": "暂时无法读取案件，先恢复连接",
  "firstRun.description":
    "当前便携工作区中没有可用案件。可以先体验内置演示，或恢复从另一台电脑导出的案件接力包；建立案件前，TraceUSB 不会读取案件资料。",
  "firstRun.descriptionAvailable":
    "当前便携工作区中已有案件。先选择本次要处理的案件，再确认授权范围；完成确认前，TraceUSB 不会调用 AI 或执行命令。",
  "firstRun.descriptionActive":
    "当前案件为 {caseId}。请先确认本轮授权范围和调查目标；完成后，TraceUSB 才会进入材料分析与 AI 调查。",
  "firstRun.descriptionRecovery":
    "这次读取失败不能证明当前没有案件，也不会删除已有资料。确认 TraceUSB 仍在运行并重试；恢复前不要新建或恢复案件来替代原案件。",
  "firstRun.settingsError": "暂时无法读取案件列表",
  "firstRun.settingsErrorDescription":
    "暂时无法连接到 TraceUSB 服务。已有案件不会因为这次读取失败而被删除；确认程序仍在运行后重试。",
  "firstRun.retry": "重试",
  "firstRun.syntheticAction": "载入合成调查场景",
  "firstRun.restoreAction": "恢复已有案件",
  "firstRun.boundaryTitle": "不会创建空案件",
  "firstRun.boundaryDescription":
    "没有选择案件时保持只读，不会创建文件夹或虚构调查记录。",
  "firstRun.syntheticTitle": "体验 AI 调查闭环",
  "firstRun.syntheticDescription":
    "创建一个与真实资料隔离的演示案件，体验添加材料、AI 分析、结论复核和报告流程。",
  "firstRun.syntheticLink": "前往样例导入",
  "firstRun.restoreTitle": "继续离线调查接力",
  "firstRun.restoreDescription":
    "从另一台电脑导出的同版本案件接力包恢复完整案件，再选择为当前案件。",
  "firstRun.restoreLink": "前往恢复入口",
  "firstRun.step.environment": "环境检查",
  "firstRun.step.case": "案件入口",
  "firstRun.step.authorization": "授权范围",
  "firstRun.step.evidenceConsole": "材料与 AI 调查",
  "firstRun.readiness.errorFallback": "无法读取首次运行检查",
  "firstRun.readiness.unavailable": "暂不可用",
  "firstRun.readiness.eyebrow": "01 · ENVIRONMENT CHECK",
  "firstRun.readiness.title": "先看清运行环境，再开始调查",
  "firstRun.readiness.description":
    "这些检查只说明当前可用能力，不会创建案件、连接云端 AI 或执行系统操作。警告不会阻止查看已有本地资料。",
  "firstRun.readiness.refresh": "重新检查",
  "firstRun.readiness.failed": "暂时无法检查运行能力",
  "firstRun.readiness.failedDescription":
    "暂时读不到运行能力。系统不会因此创建案件或执行操作；确认 TraceUSB 服务正常后重新检查。",
  "firstRun.readiness.runtime": "本机运行支持",
  "firstRun.readiness.embedded": "便携运行环境",
  "firstRun.readiness.manifest": "程序文件完整性",
  "firstRun.readiness.verified": "完整性已验证",
  "firstRun.readiness.admin": "管理员权限",
  "firstRun.readiness.adminReady": "已获得管理员权限",
  "firstRun.readiness.adminLimited": "普通权限 / 能力受限",
  "firstRun.readiness.minimax": "云端 AI",
  "firstRun.readiness.configured": "已配置",
  "firstRun.readiness.offline": "未配置 / Offline Mode",
  "firstRun.readiness.policy": "操作权限",
  "firstRun.case.activateMismatch": "服务端返回的 Active Case 与所选案件不一致。",
  "firstRun.case.selectRequired": "请先选择或创建一个案件。",
  "firstRun.case.continueSuccess": "已选择 {caseId}，请确认本次调查授权范围。",
  "firstRun.case.continueFailed": "无法继续所选案件",
  "firstRun.case.createSuccess": "已创建并选择 {caseId}。",
  "firstRun.case.createFailed": "案件创建失败",
  "firstRun.case.eyebrow": "02 · CASE ENTRY",
  "firstRun.case.title": "继续、创建、演示或恢复",
  "firstRun.case.description":
    "新案件只会创建，不会覆盖；同名案件会提示冲突，也不会静默改名或复用旧资料。",
  "firstRun.case.active": "当前案件",
  "firstRun.case.actionFailed": "案件操作失败",
  "firstRun.case.actionComplete": "案件入口已准备",
  "firstRun.case.actionsDisabled":
    "案件列表恢复前，继续、创建、演示和恢复入口保持停用。请先使用上方“重试”。",
  "firstRun.case.continueTitle": "继续已有案件",
  "firstRun.case.continueDescription":
    "选择这次要继续处理的案件，再确认本轮授权范围和调查目标。",
  "firstRun.case.selectPlaceholder": "选择已有案件",
  "firstRun.case.empty": "当前没有可继续的案件",
  "firstRun.case.noCustomer": "未填写客户名称",
  "firstRun.case.continueAction": "继续此案件",
  "firstRun.case.createTitle": "创建真实案件",
  "firstRun.case.createDescription":
    "创建相互隔离的案件文件夹并记录创建操作；不会自动上传资料或调用 AI。",
  "firstRun.case.defaultName": "现场应急调查",
  "firstRun.case.idLabel": "Case ID",
  "firstRun.case.idRequired": "请输入 Case ID",
  "firstRun.case.nameLabel": "案件名称",
  "firstRun.case.nameRequired": "请输入案件名称",
  "firstRun.case.customerLabel": "客户 / 组织",
  "firstRun.case.customerPlaceholder": "可选",
  "firstRun.case.createAction": "创建并选择",
  "firstRun.authorization.authorityMismatch":
    "Bootstrap authority 与当前 Active Case 不一致，已停止进入 AI 主控。",
  "firstRun.authorization.caseChanged":
    "授权保存期间 Active Case 已切换；旧案件的调查目标未带入当前案件，请重新确认。",
  "firstRun.authorization.submitFailed": "授权范围与调查目标保存失败",
  "firstRun.authorization.eyebrow": "03 · AUTHORIZATION & OBJECTIVE",
  "firstRun.authorization.title": "把授权范围和调查目标说清楚",
  "firstRun.authorization.description":
    "这份声明只绑定当前案件并保存记录；它不能证明客户身份或事件事实。",
  "firstRun.authorization.workflowOnly": "授权声明不是事件证据",
  "firstRun.authorization.readFailed": "暂时无法核对授权与调查目标",
  "firstRun.authorization.readFailedDescription":
    "暂时无法核对当前案件的授权与调查目标。系统没有自动继续调查，请重新读取后再进入 AI 主控。",
  "firstRun.authorization.operatorDefault": "本地操作员",
  "firstRun.authorization.operatorLabel": "操作员标识",
  "firstRun.authorization.operatorRequired": "请输入操作员标识",
  "firstRun.authorization.operatorPlaceholder": "姓名、工号或现场角色；当前不是认证身份",
  "firstRun.authorization.basisLabel": "授权依据",
  "firstRun.authorization.basisRequired": "请输入授权依据",
  "firstRun.authorization.basisPlaceholder": "例如：客户工单、授权书、现场负责人确认",
  "firstRun.authorization.scopeLabel": "授权目标范围",
  "firstRun.authorization.scopeRequired": "请输入明确的目标范围",
  "firstRun.authorization.scopePlaceholder":
    "主机名、IP/CIDR、设备、账号范围、允许的现场区域或时间窗；不要写无边界“全部互联网”。",
  "firstRun.authorization.objectiveLabel": "本轮调查目标",
  "firstRun.authorization.objectiveRequired": "请输入调查目标",
  "firstRun.authorization.objectivePlaceholder":
    "例如：定位异常外联源主机，验证是否存在持久化，并形成 Evidence-backed conclusion。",
  "firstRun.authorization.confirmRequired": "必须明确确认已获得当前目标范围的授权。",
  "firstRun.authorization.confirmLabel":
    "我确认已获得对上述目标范围开展本次调查与取证操作的授权，并理解所有操作仍受 Case binding、审计、资源上限和紧急停止约束。",
  "firstRun.authorization.noUploadTitle": "此步骤不会发送数据",
  "firstRun.authorization.noUploadDescription":
    "保存授权声明和调查目标只写入当前案件记录，不连接云端 AI。进入调查页后也只会预填目标，不会自动发送。",
  "firstRun.authorization.addEvidence": "先添加材料",
  "firstRun.authorization.enterConsole": "确认授权并开始调查",
  "console.eyebrow": "CASE-BOUND AGENT WORKSPACE",
  "console.title": "AI Investigation Console",
  "console.subtitle":
    "让 AI 规划调查、调用确定性工具、组织证据，并把需要你判断的事项明确交还。",
  "console.policy": "操作权限",
  "console.policy.prototypeFullAccess": "完全访问（原型）",
  "console.policy.commercial5a": "受控操作",
  "console.policy.unknown": "状态待确认",
  "console.policy.directSystemActions": "AI 可直接执行系统操作",
  "console.policy.directSystemActionsDescription":
    "当前为原型模式，不逐项阻断；所有操作都会写入当前案件记录。",
  "console.policy.confirmHighRiskActions": "高风险操作需逐项确认",
  "console.policy.confirmHighRiskActionsDescription":
    "读取和普通采集可继续；改变主机状态前会请求确认。",
  "console.policy.needsReview": "操作权限待确认",
  "console.policy.needsReviewDescription":
    "状态确认前，不要假设 AI 可以执行系统操作。",
  "console.policy.technicalDetails": "技术策略标识",
  "console.chat.title": "和 TraceUSB 对话",
  "console.chat.subtitle": "直接说出你要调查什么；TraceUSB 会规划步骤、调用工具并把结果讲清楚。",
  "console.chat.caseStatus": "{caseId} · {pending} 项待处理",
  "console.chat.openTasks": "待处理",
  "console.chat.openDetails": "调查详情",
  "console.chat.openWorkbench": "打开高级工作台",
  "console.chat.tasksTitle": "待处理事项",
  "console.chat.tasksDescription": "这里只显示需要你确认、批准或等待导入的事项。",
  "console.chat.detailsTitle": "调查详情",
  "console.chat.detailsDescription": "需要深入核验时再打开这些面板；日常调查无需手动编排。",
  "console.chat.showMore": "查看调查过程",
  "console.chat.showLess": "收起调查过程",
  "console.chat.showTechnicalDetails": "显示完整调查详情（技术信息）",
  "console.chat.assistantProgress": "TraceUSB 正在调查…",
  "console.chat.evidenceConfirmed": "已由 Evidence 支撑的确认结论",
  "console.chat.advisory": "分析建议，尚未确认",
  "console.chat.evidenceSummary": "基于 {count} 条 Evidence",
  "console.chat.toolsSummary": "已完成 {count} 步调查",
  "console.chat.attachmentButton": "添加材料",
  "console.chat.examplesTitle": "不知道怎么描述？选择最接近的情况",
  "console.chat.example1": "我只有一条告警或截图，不知道下一步该收集什么。",
  "console.chat.example2": "有人说账号可能被盗，请告诉我先提供哪些登录记录。",
  "console.chat.example3": "电脑疑似中毒或出现异常外联，请带我从第一步开始检查。",
  "console.beginner.objectiveMissing": "还没有明确目标，可以从下方常见情况中选一个。",
  "console.beginner.useObjective": "填入调查输入框",
  "console.beginner.composerReady": "内容已填入调查输入框，焦点已移回输入区域。",
  "console.beginner.loading": "正在准备调查起步引导…",
  "console.beginner.stepReady": "已就绪",
  "console.beginner.stepOptional": "可选",
  "console.beginner.materialLoading": "正在读取或处理当前案件材料，请稍候。",
  "console.beginner.materialReady":
    "当前案件已观察到可追溯材料；发送前可选择本次调查要重点使用的材料。",
  "console.beginner.materialReadyOutcomeUnknown":
    "已看到可用材料，但另有材料处理结果未知；继续前请先在调查详情中人工核对。",
  "console.beginner.materialReadyInvalid":
    "已看到可用材料，但另有材料未通过完整性或权限检查；继续前请先核对。",
  "console.beginner.materialEmpty":
    "材料是可选的：可以先发送事件描述，之后再补充告警截图、日志、文件或压缩包。",
  "console.beginner.materialAuthorityUnavailable":
    "暂时无法确认材料状态；不要把空列表当成没有材料，请先查看页面提示后再继续。",
  "console.beginner.materialOutcomeUnknown":
    "有材料的处理结果未知，需要先人工核对，不能自动重试。",
  "console.beginner.materialInvalid":
    "有材料未通过完整性或权限检查，当前不能视为可用材料。",
  "console.boundary.advisory": "AI 建议需人工核实",
  "console.boundary.evidence": "已核实结论会标明依据",
  "console.nextStep.regionLabel": "调查下一步",
  "console.nextStep.title": "下一步",
  "console.nextStep.phaseLabel": "当前阶段：{phase}",
  "console.nextStep.phase.intake": "接收信息",
  "console.nextStep.phase.collection": "收集材料",
  "console.nextStep.phase.correlation": "关联分析",
  "console.nextStep.phase.conclusion": "结论复核",
  "console.nextStep.phase.delivery": "报告交付",
  "console.nextStep.phase.loading": "正在读取",
  "console.nextStep.phase.unavailable": "状态待核对",
  "console.nextStep.state.loading": "正在读取当前案件进度，请稍候。",
  "console.nextStep.state.projectionUnavailable":
    "暂时无法可靠判断当前进度。请刷新状态，不要把空白理解为调查尚未开始。",
  "console.nextStep.state.authorityReview":
    "部分调查记录的完整性或归属需要人工核对，先查看详情再继续。",
  "console.nextStep.state.outcomeReview":
    "上一次调查或材料处理在关键步骤后中断，结果未知；系统不会自动重试。",
  "console.nextStep.state.operatorDecision": "有一步正在等待你的确认，先处理这项决定。",
  "console.nextStep.state.runActive": "AI 正在继续已有调查；先查看这次进度，不要重复发起。",
  "console.nextStep.state.materialProcessing": "材料正在上传或等待你选择压缩包用途，完成后再发送。",
  "console.nextStep.state.addMaterials":
    "当前还没有可追溯材料。可以先添加截图或日志，也可以直接在输入框描述事件。",
  "console.nextStep.state.startWithMaterials":
    "材料已加入本次消息。只有显式发送后，AI 才会开始核验。",
  "console.nextStep.state.selectCaseMaterial":
    "案件里有已上传但尚未加入本次消息的材料。打开详情，选择要让 AI 继续查看的材料。",
  "console.nextStep.state.startWithEvidence":
    "案件已有可追溯材料，但还没有开始调查；请描述想确认的问题。",
  "console.nextStep.state.verifyPendingFindings":
    "本轮仍有待确认判断。请补充能核对同一时间、账号、主机或网络目标的日志、告警或截图。",
  "console.nextStep.state.continueWithMaterials":
    "补充材料已加入本次消息。显式发送后 AI 才会重新核验；当前待确认判断不会因上传自动变成事实。",
  "console.nextStep.state.blocked": "调查正在等待补充信息、授权或人工决定，请先查看阻塞原因。",
  "console.nextStep.state.deliveryReview": "已进入结果交付阶段，请先复核结论与报告状态。",
  "console.nextStep.state.continueInvestigation": "可以继续让 AI 关联现有材料，并解释一个明确的下一步。",
  "console.nextStep.action.refresh": "刷新状态",
  "console.nextStep.action.openDetails": "查看详情",
  "console.nextStep.action.openAuthority": "查看无法核实的原因",
  "console.nextStep.action.openDecision": "处理待确认事项",
  "console.nextStep.action.openBlocker": "查看缺少什么",
  "console.nextStep.action.openMaterials": "选择已有材料",
  "console.nextStep.action.openDelivery": "检查结论与报告",
  "console.nextStep.action.openRun": "查看本次进度",
  "console.nextStep.action.addMaterials": "添加材料",
  "console.nextStep.action.focusComposer": "回到输入框",
  "console.nextStep.composerFocused": "已回到调查输入框；内容未自动发送。",
  "console.agentFirst.title": "Agent-first 调查主控",
  "console.agentFirst.description":
    "Runtime 通过 durable Run 推进调查。AI负责规划与解释，确定性工具负责执行；高风险动作按当前策略进入独立确认。",
  "console.history.title": "最近调查记录",
  "console.history.loading": "正在读取当前案件最近的调查记录…",
  "console.history.recovered":
    "已恢复 {count} 个terminal turn；读取历史不会产生领域副作用。",
  "console.history.degraded":
    "已恢复 {count} 个有效turn；{invalid} 个terminal result因完整性校验失败未进入上下文。",
  "console.timeline.eyebrow": "最近调查",
  "console.timeline.title": "调查对话时间线",
  "console.timeline.description":
    "这里会恢复当前案件最近的调查对话；需要核验时再打开调查详情。",
  "console.timeline.count": "最近 {count} / 共 {total}",
  "console.timeline.loading": "正在恢复调查对话",
  "console.timeline.historyError": "调查历史恢复受限",
  "console.timeline.historyErrorDescription":
    "暂时读不到以前的调查记录。这次只读失败不会删除案件材料或已保存证据；恢复服务后仍需重新核对。你仍可开始新问题，但 AI 不会引用未验证的旧对话。",
  "console.timeline.retryHistory": "重新读取历史",
  "console.recovery.technicalDetails": "技术诊断（默认收起）",
  "console.timeline.degradedTitle": "部分历史需要人工复核",
  "console.timeline.degradedDescription":
    "{invalid} 个 terminal result 未通过完整性校验；它们没有被伪造成对话消息。",
  "console.timeline.truncatedTitle": "仅展示最近调查",
  "console.timeline.truncatedDescription":
    "当前展示最近 {count} 个有效 Turn；当前案件总计 {total} 个 Run。完整记录仍保留在案件中。",
  "console.timeline.latest": "当前",
  "console.timeline.artifactReady": "本轮记录已保存",
  "console.timeline.blockerCount": "还缺 {count} 项信息",
  "console.timeline.openDetails": "查看本轮详情",
  "console.timeline.activeTitle": "调查仍在运行",
  "console.timeline.status.active": "运行中",
  "console.timeline.status.invalid": "完整性失败",
  "console.timeline.status.outcomeUnknown": "结果待核验",
  "console.timeline.activeDescription":
    "这是一个尚未产生可验证 terminal result 的 active Run；请等待、取消或打开详情。",
  "console.timeline.invalidTitle": "调查结果完整性失败",
  "console.timeline.invalidDescription":
    "该 Run 的 terminal authority 无法通过校验，TraceUSB 不会把它重建为 assistant 消息。",
  "console.timeline.outcomeUnknownTitle": "Run 结果待核验",
  "console.timeline.outcomeUnknownDescription":
    "Run 在执行边界中断，结果可能未知；这不表示主机已停止、命令已回滚或系统安全。",
  "console.failureGuidance.outcomeUnknownTitle": "本轮存在结果待核验的 Tool outcome",
  "console.failureGuidance.outcomeUnknownDescription":
    "本轮至少有一个 ToolCall 没有可证明的终态；TraceUSB 不会自动重试、replay 或把它写成新的 verified conclusion。",
  "console.failureGuidance.noVerifiedResultTitle": "本轮 Runtime 未完成，结果边界需复核",
  "console.failureGuidance.noVerifiedResultDescription":
    "本轮未完成正常调查流程，已停在受控失败边界；已持久化的 ToolCall 与关联 Evidence 保持不变，失败投影本身不新增或撤销 verified conclusion，也不会改写 Case Dossier。",
  "console.failureGuidance.noAutomaticRetry": "不会自动重试",
  "console.failureGuidance.next.reviewUnknown": "下一步：人工复核未知 Tool outcome 与 Evidence / Audit。",
  "console.failureGuidance.next.reviewRuntime": "下一步：查看 Runtime status 与受控诊断；不要重放未知 Command。",
  "console.failureGuidance.next.startNewTurn": "下一步：完成复核后，由操作员显式发起新的调查 Turn。",
  "console.failureGuidance.details": "查看受控诊断详情",
  "console.failureGuidance.code": "Code",
  "console.failureGuidance.category": "Category",
  "console.failureGuidance.phase": "Phase",
  "console.failureGuidance.counts": "Tool 总数 {total} · 已完成 {completed} · 未知 {unknown} · 失败 {failed}",
  "console.timeline.detailsEyebrow": "TURN INSPECTOR",
  "console.timeline.detailsTitle": "本轮调查详情",
  "console.timeline.latestDetailsDescription":
    "这是最新有效 Turn；其中的下一步建议可以填入 Composer。",
  "console.timeline.historicalDetailsDescription":
    "这是历史有效 Turn；它只用于复核，历史建议不会自动成为当前行动。",
  "console.timeline.historicalSuggestion": "历史建议 · 只读",
  "console.timeline.activity.label": "本轮 Agent 活动",
  "console.timeline.activity.plan": "调查计划",
  "console.timeline.activity.tools": "工具与命令",
  "console.timeline.activity.command": "Command",
  "console.timeline.activity.approval": "操作员确认",
  "console.timeline.activity.confirmation": "操作员确认",
  "console.timeline.activity.confirmationUnavailable": "已请求 / 当前状态不可用",
  "console.timeline.activity.confirmationLoading": "正在读取当前状态",
  "console.timeline.activity.confirmationDegraded": "当前状态读取降级",
  "console.timeline.activity.confirmations": "操作员确认",
  "console.timeline.activity.confirmationsDescription": "只读显示当前 Run 的操作员确认状态；这是工作流决定，不是执行结果或 confirmed fact。",
  "console.timeline.activity.actionApprovals": "高风险动作审批",
  "console.timeline.activity.actionApprovalsDescription": "只读显示当前 Run 的高风险动作审批；approved 不等于已执行，consumed 也不单独证明动作成功。",
  "console.timeline.activity.actionApprovalsDegraded": "当前审批状态读取降级",
  "console.timeline.activity.actionApprovalsLoading": "正在读取当前审批状态",
  "console.timeline.activity.evidence": "关联 Evidence",
  "console.timeline.activity.artifacts": "产物与交付",
  "console.timeline.activity.approvals": "等待确认 / Approval",
  "console.timeline.activity.approvalsDescription":
    "这里只读展示当前 Run 的确认请求；批准或拒绝仍在现有审批面板中完成。",
  "console.timeline.activity.blockers": "调查阻塞",
  "console.timeline.activity.truncated": "活动摘要已截断",
  "console.timeline.activity.truncatedDescription":
    "部分细节为 bounded summary；打开本轮详情查看完整可审计引用。",
  "console.mission.eyebrow": "AI 主控调查任务",
  "console.mission.title": "Mission Control",
  "console.mission.loading": "正在从当前案件重建调查任务…",
  "console.mission.unavailable": "调查任务暂时不可用",
  "console.mission.objectivePending": "尚未完成案件调查目标；请先在 First-Run 中确认授权与目标。",
  "console.mission.refresh": "刷新调查任务",
  "console.mission.refreshFailed": "调查任务刷新失败",
  "console.mission.loadFailed": "调查任务读取失败",
  "console.mission.degraded": "Mission authority 处于降级状态",
  "console.mission.boundary":
    "Mission 是从当前案件权威记录生成的 advisory workflow projection，不是 Evidence、Claim 或 confirmed fact。",
  "console.mission.readFailureTitle": "暂时无法核对调查进度",
  "console.mission.readFailureDescription":
    "案件材料不会因这次读取失败而被删除。请重新读取；在状态恢复前，不要把空白理解为没有调查记录。",
  "console.detailsTarget.blockerLabel": "当前等待你处理的信息",
  "console.detailsTarget.blockerEyebrow": "为什么暂时无法继续",
  "console.detailsTarget.blockerFallbackTitle": "需要补充信息或授权",
  "console.detailsTarget.blockerFallbackDescription":
    "当前记录没有提供更具体的原因，请刷新后再核对。",
  "console.detailsTarget.blockerRemaining": "另有 {count} 项",
  "console.detailsTarget.blockerBoundary":
    "这是调查流程中的待处理信息，不是事件结论；补充资料后仍需重新核验。",
  "console.detailsTarget.blockerContinuationBoundary":
    "这里只会选择材料或把说明放入输入框；不会自动发送或解除当前 blocker。选择材料后，仍需由你明确发送给 AI 重新核验。",
  "console.detailsTarget.blockerAddMaterials": "补充此项材料",
  "console.detailsTarget.blockerDeferMaterials": "暂时拿不到",
  "console.detailsTarget.blockerAddDraft":
    "我正在为当前待补项添加材料。请只核验本次材料是否满足当前缺口；上传本身不会解除 blocker。",
  "console.detailsTarget.blockerDeferDraft":
    "这项材料暂时拿不到。请保留当前 blocker，不要把它视为已解决；先继续不依赖这项材料的检查，并说明这会限制哪些结论。",
  "console.detailsTarget.blockerDeferPrepared":
    "暂时拿不到的说明已在输入框中，尚未发送。",
  "console.detailsTarget.blockerMaterialsReady":
    "材料已加入本次消息，但尚未核验",
  "console.detailsTarget.blockerMaterialsReadyDescription":
    "这些材料仍需由你明确发送给 AI；发送前，当前 blocker 会继续保留。",
  "console.detailsTarget.blockerMaterialsReadyPrepared":
    "已回到输入框。材料尚未发送，当前 blocker 仍未解除。",
  "console.detailsTarget.blockerDraftFull":
    "输入框已满，说明尚未加入。请先缩短草稿，再重试此操作。",
  "console.detailsTarget.blockerUnavailableTitle": "暂时看不到具体缺口",
  "console.detailsTarget.blockerUnavailableDescription":
    "调查状态显示正在等待，但当前没有可安全展示的具体原因。请刷新状态，不要自行猜测。",
  "console.detailsTarget.authorityTitle": "部分调查记录暂时无法核实",
  "console.detailsTarget.authorityDescription":
    "先重新读取当前案件。状态恢复前，系统不会把空白或旧记录当成已确认结果。",
  "console.detailsTarget.decisionTitle": "有事项等待你的确认",
  "console.detailsTarget.decisionDescription":
    "请查看下方待处理项。打开详情不会自动批准、执行或发送任何内容。",
  "console.detailsTarget.deliveryTitle": "先检查结论依据和报告状态",
  "console.detailsTarget.deliveryDescription":
    "交付前确认已核实结论都有材料依据，并把待核实判断与未覆盖范围分开。",
  "console.mission.nextAction": "建议下一步",
  "console.mission.operatorAction": "需要操作员行动",
  "console.mission.noNextAction": "暂无建议；请由操作员决定是否继续调查。",
  "console.mission.pendingConfirmations": "待确认 {count}",
  "console.mission.pendingApprovals": "待审批 {count}",
  "console.mission.authorityWarnings": "权威警告 {count}",
  "console.mission.latestRun": "最新 Runtime Run",
  "console.mission.latestRunUpdatedAt": "最近更新 {value}",
  "console.mission.openRun": "查看 Run 工作台",
  "console.mission.runStatus.created": "已创建",
  "console.mission.runStatus.planning": "规划中",
  "console.mission.runStatus.running": "运行中",
  "console.mission.runStatus.waitingInput": "等待输入",
  "console.mission.runStatus.interrupted": "已中断（结果待核验）",
  "console.mission.runStatus.completed": "已完成",
  "console.mission.runStatus.planningFailed": "规划失败",
  "console.mission.runStatus.maxStepsReached": "达到步骤上限",
  "console.mission.runStatus.failed": "失败",
  "console.mission.runStatus.cancelled": "已取消",
  "console.mission.runStatus.unknown": "未知状态",
  "console.mission.metric.evidence": "Evidence",
  "console.mission.metric.claims": "Verified Claims",
  "console.mission.metric.tasks": "Tasks",
  "console.mission.metric.commands": "Commands",
  "console.mission.metric.runs": "Runs",
  "console.mission.metric.blockers": "Blockers",
  "console.mission.phase.intake": "Evidence Intake",
  "console.mission.phase.collection": "Collection",
  "console.mission.phase.correlation": "Correlation",
  "console.mission.phase.conclusion": "Conclusion",
  "console.mission.phase.delivery": "Delivery",
  "console.mission.phase.unknown": "Unknown phase",
  "console.mission.status.idle": "Ready",
  "console.mission.status.running": "Running",
  "console.mission.status.waitingInput": "Waiting for input",
  "console.mission.status.blocked": "Blocked",
  "console.mission.status.completed": "Completed",
  "console.mission.status.degraded": "Degraded",
  "console.mission.status.unknown": "Unknown status",
  "console.composer.case": "当前案件",
  "console.situation.eyebrow": "CASE SITUATION",
  "console.situation.title": "案件态势",
  "console.situation.description":
    "用一行状态快速判断当前调查位置、证据边界和下一步。",
  "console.situation.phase": "阶段",
  "console.situation.confirmed": "已确认",
  "console.situation.advisory": "待复核",
  "console.situation.blockers": "Blocker",
  "console.situation.pending": "待处理",
  "console.situation.delivery": "交付就绪度",
  "console.situation.open": "打开工作区",
  "console.situation.details": "查看详细 authority",
  "console.situation.loading": "正在重建案件态势…",
  "console.situation.unavailable": "案件态势暂时不可用",
  "console.situation.refreshHint": "详细 authority 状态请打开对应工作区查看。",
  "console.supporting.eyebrow": "SUPPORTING INSPECTORS",
  "console.supporting.title": "详细审查面",
  "console.supporting.description":
    "按需展开 Mission、Findings、交付完整性和处置建议，不打断主调查对话。",
  "console.findings.eyebrow": "EVIDENCE-BACKED CASE DOSSIER",
  "console.findings.title": "Evidence-backed Findings",
  "console.findings.description":
    "当前案件中已通过 Claim authority 复核的结论；每条事实都能回到 Evidence。",
  "console.findings.loading": "正在从当前案件重建 Findings…",
  "console.findings.loadFailed": "Findings 读取失败",
  "console.findings.refreshFailed": "Findings 刷新失败",
  "console.findings.refreshFailedDescription":
    "以下内容是上一次成功读取的结果，当前无法重新验证；请刷新后再把它作为调查依据。",
  "console.findings.refresh": "刷新 Findings",
  "console.findings.boundary":
    "这里只读取 Evidence-gated Claim，不调用 AI、不执行命令，也不写入案件。",
  "console.findings.confirmed": "已确认 {count}",
  "console.findings.advisory": "待复核 {count}",
  "console.findings.confirmedTag": "Evidence-backed confirmed",
  "console.findings.advisoryTag": "Advisory / hypothesis",
  "console.findings.authorityWarning": "部分 Claim authority 未通过复核",
  "console.findings.authorityWarningDescription":
    "无效或被篡改的 Claim 已从 Findings 中排除；这不等于没有安全问题。",
  "console.findings.empty": "当前还没有可展示的 Evidence-backed Finding",
  "console.findings.emptyBoundary":
    "空列表只表示当前没有通过 authority reload 的 Claim；请先导入 Evidence 或推进调查。",
  "console.findings.evidenceRefs": "Evidence",
  "console.findings.noEvidence": "无 Evidence refs",
  "console.findings.authorityRef": "Run {run} · ToolCall {tool}",
  "console.findings.category.attribution": "事件归因",
  "console.findings.category.independent": "独立安全发现",
  "console.findings.category.negative": "负面观察",
  "console.findings.category.control": "控制验证",
  "console.findings.category.hypothesis": "待复核假设",
  "console.findings.category.legacy": "Legacy confirmed fact",
  "console.findings.category.unknown": "Finding",
  "console.findings.disposition.attributed": "已归因",
  "console.findings.disposition.unresolved": "证据缺口未决",
  "console.findings.disposition.excluded": "排除",
  "console.findings.disposition.confirmed": "已确认",
  "console.findings.disposition.suspected": "疑似",
  "console.findings.disposition.noHit": "窗口内未命中",
  "console.findings.disposition.effective": "测试窗口有效",
  "console.findings.disposition.ineffective": "测试窗口无效",
  "console.findings.disposition.inconclusive": "无法定论",
  "console.findings.disposition.hypothesis": "待复核假设",
  "console.findings.disposition.legacy": "已确认事实",
  "console.findings.disposition.unknown": "未分类",
  "console.dossier.eyebrow": "CASE DOSSIER · DELIVERY",
  "console.dossier.title": "交付与接力状态",
  "console.dossier.description":
    "把当前案件的 Findings、Runtime Run、报告和离线接力状态聚合到一个可复核的只读视图。",
  "console.dossier.loading": "正在重建 Case Dossier…",
  "console.dossier.unavailable": "Case Dossier 暂时不可用",
  "console.dossier.loadFailed": "Case Dossier 读取失败",
  "console.dossier.refresh": "刷新交付状态",
  "console.dossier.refreshFailed": "交付状态刷新失败",
  "console.dossier.boundary":
    "这是多来源 sequential read projection，不是原子快照、confirmed fact 或自动接力指令。",
  "console.dossier.confirmed": "已确认 {count}",
  "console.dossier.advisory": "待复核 {count}",
  "console.dossier.hypothesis": "假设 {count}",
  "console.dossier.blockers": "Blocker {count}",
  "console.dossier.latestRun": "最新 Run",
  "console.dossier.latestHandoff": "最新 Handoff",
  "console.dossier.reportReview": "报告 / Review",
  "console.dossier.reportReady": "已有 authority 记录",
  "console.dossier.reportPending": "尚无报告 authority",
  "console.dossier.reviewSaved": "Review 已记录",
  "console.dossier.draftSaved": "报告草稿 {count} 份",
  "console.dossier.handoff.ready": "可继续接力",
  "console.dossier.handoff.reviewRequired": "需要人工复核",
  "console.dossier.handoff.unavailable": "暂不可用",
  "console.dossier.run.none": "尚无 Runtime Run",
  "console.dossier.run.active": "运行中",
  "console.dossier.run.completed": "已完成",
  "console.dossier.run.cancelled": "已取消",
  "console.dossier.run.outcomeUnknown": "结果待核验",
  "console.dossier.run.completedRace": "完成竞态：保留已提交结果",
  "console.dossier.run.authorityDegraded": "Run 结果 authority 无效",
  "console.dossier.run.authorityDegradedDescription":
    "Runtime 已标记该终态结果不可验证；请打开 Run 工作台人工核验，不要把它当作已完成交付。",
  "console.dossier.run.unknown": "未知状态",
  "console.dossier.runBoundary":
    "取消不等于主机停止、回滚或安全；outcome_unknown 必须人工核验，不会自动重放。",
  "console.dossier.handoffBoundary":
    "接力就绪度只描述当前包的结构与待复核项，不代表案件结论或主机安全。",
  "console.dossier.openRun": "查看 Run",
  "console.dossier.noHandoff": "尚未生成离线接力包",
  "console.dossier.handoffReasons": "接力原因：{reasons}",
  "console.dossier.handoffNextActions": "下一步：{actions}",
  "console.dossier.handoffRefs.claims": "Claims {refs}",
  "console.dossier.handoffRefs.evidence": "Evidence {refs}",
  "console.dossier.handoffRefs.tasks": "Tasks {refs}",
  "console.dossier.handoffRefs.audit": "Audit {refs}",
  "console.dossier.warning": "存在 {count} 个 authority / 接力警告",
  "console.dossier.noWarnings": "当前没有 authority 警告",
  "console.dossier.refs": "Bounded refs：Claim {claims} · Evidence {evidence}",
  "console.dossier.readiness.label": "交付就绪度",
  "console.dossier.readiness.title": "Delivery Readiness / 交付就绪度",
  "console.dossier.readiness.description":
    "只读组合当前 Run、Review、报告、处置建议与 Handoff 的可信状态；不代表案件关闭或客户接受。",
  "console.dossier.readiness.ready": "可交付 / 可继续接力",
  "console.dossier.readiness.reviewRequired": "需要复核",
  "console.dossier.readiness.unavailable": "暂不可用",
  "console.dossier.readiness.unknown": "未知就绪度（{status}）",
  "console.dossier.readiness.stage.run": "Runtime Run",
  "console.dossier.readiness.stage.review": "Investigation Review",
  "console.dossier.readiness.stage.report": "Final Report",
  "console.dossier.readiness.stage.responseGuidance": "处置建议",
  "console.dossier.readiness.stage.handoff": "离线 Handoff",
  "console.dossier.readiness.stage.unknown": "阶段（{stageId}）",
  "console.dossier.readiness.reviewReasons": "存在 {count} 项需要复核的原因",
  "console.dossier.readiness.nextAction": "下一步：{action}",
  "console.dossier.readiness.nextActionOwner": "下一步：{action} · 负责人：{owner}",
  "console.dossier.readiness.action.review": "生成 Investigation Review",
  "console.dossier.readiness.action.reportDraft": "生成 Final Report 草稿",
  "console.dossier.readiness.action.reportExport": "导出 DOCX / PDF 报告",
  "console.dossier.readiness.action.handoffExport": "重新导出离线 Handoff",
  "console.dossier.readiness.action.operatorReview": "操作员复核交付材料",
  "console.dossier.readiness.action.resolveRun": "复核未确定的 Runtime Run",
  "console.dossier.readiness.action.unknown": "执行：{actionCode}",
  "console.dossier.readiness.owner.agentExistingTool": "现有 Agent Tool",
  "console.dossier.readiness.owner.operator": "操作员",
  "console.dossier.readiness.owner.unknown": "未标注（{owner}）",
  "console.reviewTrust.eyebrow": "REVIEW · DELIVERY TRUST",
  "console.reviewTrust.title": "Review 交付完整性",
  "console.reviewTrust.description":
    "复核当前 Review、artifact hash 与 Evidence authority 是否仍可作为交付输入。",
  "console.reviewTrust.refresh": "刷新 Review 完整性",
  "console.reviewTrust.loading": "正在复核 Review 完整性",
  "console.reviewTrust.loadingDescription":
    "正在读取当前案件的 bounded Review projection；不会写入案件、Audit 或文件。",
  "console.reviewTrust.verified": "Review 完整性已复核",
  "console.reviewTrust.verifiedDescription":
    "当前 Review、引用 artifact 和 Evidence authority 均通过本次只读复核。",
  "console.reviewTrust.notFound": "尚未生成 Review",
  "console.reviewTrust.notFoundDescription":
    "当前案件没有可复核的 Review authority；请先在调查笔记中生成 Review。",
  "console.reviewTrust.conflict": "Review authority 冲突",
  "console.reviewTrust.conflictDescription":
    "Review、Audit、artifact 或 Evidence 完整性不一致，不能把它作为可信交付输入。",
  "console.reviewTrust.error": "Review 完整性读取失败",
  "console.reviewTrust.errorDescription":
    "本次复核没有完成；在重新刷新成功前，不要把 Review 当作已验证交付材料。",
  "console.reviewTrust.stale": "Review 复核结果已过期",
  "console.reviewTrust.staleDescription":
    "最近一次刷新失败，屏幕上保留的结果只能作为过期参考，不能继续视为 verified。",
  "console.reviewTrust.advisoryTag": "advisory=true",
  "console.reviewTrust.confirmedFactTag": "confirmed_fact=false",
  "console.reviewTrust.authority": "Verified Claims {claims} · Evidence {evidence}",
  "console.reviewTrust.metric.confirmed": "Confirmed facts {count}",
  "console.reviewTrust.metric.findings": "Findings {count}",
  "console.reviewTrust.metric.evidence": "Evidence refs {count}",
  "console.reviewTrust.metric.artifacts": "Artifacts {count}",
  "console.reviewTrust.artifacts": "Bounded artifact refs",
  "console.reviewTrust.artifactMeta": "{size} bytes · SHA256 {sha256}…",
  "console.reviewTrust.noArtifacts": "当前 Review 没有可展示的 artifact ref。",
  "console.reviewTrust.artifactMore": "还有 {count} 个 artifact ref 未展开。",
  "console.reviewTrust.staleProjection": "过期 Review：{reviewId}",
  "console.reviewTrust.boundary":
    "完整性通过不等于人工批准、客户接受、主机安全或案件结案；仍需人工复核内容。",
  "console.reviewTrust.errorCode": "错误类别：{code}",
  "console.finalReportTrust.eyebrow": "FINAL REPORT · DELIVERY TRUST",
  "console.finalReportTrust.title": "最终报告交付完整性",
  "console.finalReportTrust.description":
    "复核 Markdown、DOCX、PDF 草稿的文件完整性、Case 归属和当前 Claim authority。",
  "console.finalReportTrust.refresh": "刷新报告交付完整性",
  "console.finalReportTrust.loading": "正在复核报告交付完整性",
  "console.finalReportTrust.loadingDescription":
    "正在读取当前 Case 的报告 Audit 并校验文件；不会写入案件、Audit 或文件。",
  "console.finalReportTrust.verified": "报告完整性已通过",
  "console.finalReportTrust.verifiedDescription":
    "当前报告 bytes、SHA256、Case 归属和 Claim authority 均通过本次只读复核。",
  "console.finalReportTrust.notFound": "尚未生成最终报告",
  "console.finalReportTrust.notFoundDescription":
    "当前 Case 没有最终报告 Audit；先生成 Markdown、DOCX 或 PDF 草稿。",
  "console.finalReportTrust.stale": "报告 authority 已过期",
  "console.finalReportTrust.staleDescription":
    "报告文件仍可读取，但生成时的 Claim authority 已变化；请重新生成并复核。",
  "console.finalReportTrust.conflict": "报告交付完整性冲突",
  "console.finalReportTrust.conflictDescription":
    "报告 Audit、路径、文件 bytes 或 authority 不一致；冲突 artifact 不允许下载。",
  "console.finalReportTrust.error": "报告交付完整性读取失败",
  "console.finalReportTrust.errorDescription":
    "本次复核没有完成；在刷新成功前不要把报告当作已验证交付材料。",
  "console.finalReportTrust.summary": "报告 {total} 份 · 通过 {verified} · 冲突 {conflict}",
  "console.finalReportTrust.authority": "当前 Verified Claims {claims} · Evidence {evidence}",
  "console.finalReportTrust.notApproval": "完整性通过 ≠ 人工批准 / 客户接受 / 签名",
  "console.finalReportTrust.download": "下载",
  "console.finalReportTrust.noArtifacts": "当前 Case 没有可展示的报告 artifact。",
  "console.finalReportTrust.artifactMeta":
    "{size} · SHA256 {sha256}… · Claims {claims} · Evidence {evidence}",
  "console.finalReportTrust.artifactStatus.verified": "可验证下载",
  "console.finalReportTrust.artifactStatus.stale": "authority 过期",
  "console.finalReportTrust.artifactStatus.conflict": "冲突 / 不可下载",
  "console.finalReportTrust.boundary":
    "这是文件与 Evidence-backed Claim authority 的完整性检查，不代表人工批准、客户接受、数字签名或案件结案。",
  "console.finalReportTrust.errorCode": "错误类别：{code}",
  "console.responseGuidance.eyebrow": "RESPONSE · EVIDENCE LINKED",
  "console.responseGuidance.title": "证据关联处置建议",
  "console.responseGuidance.description":
    "仅根据已复核的 Semantic Finding 生成建议；不自动执行任何主机动作。",
  "console.responseGuidance.refresh": "刷新处置建议",
  "console.responseGuidance.loading": "正在生成处置建议",
  "console.responseGuidance.loadingDescription":
    "正在读取当前案件的 Evidence-linked projection；不会写入案件、Audit 或文件。",
  "console.responseGuidance.ready": "处置建议已生成",
  "console.responseGuidance.readyDescription":
    "当前建议来自已复核的 Finding 与 Evidence 引用，仍需操作员决定。",
  "console.responseGuidance.reviewRequired": "需要人工复核",
  "console.responseGuidance.reviewRequiredDescription":
    "部分 Claim 尚未满足生成具体建议的条件，已保留为人工复核或继续调查。",
  "console.responseGuidance.degraded": "处置建议 authority 降级",
  "console.responseGuidance.degradedDescription":
    "Finding authority 存在完整性警告，不能把当前建议当作可信交付输入。",
  "console.responseGuidance.error": "处置建议读取失败",
  "console.responseGuidance.errorDescription":
    "本次读取没有完成；刷新成功前不要使用处置建议。",
  "console.responseGuidance.stale": "处置建议结果已过期",
  "console.responseGuidance.staleDescription":
    "最近一次刷新失败，保留结果只能作为过期参考，不能继续视为当前建议。",
  "console.responseGuidance.summary": "可用建议 {guidance} · 人工复核 {manual}",
  "console.responseGuidance.notExecuted": "未执行",
  "console.responseGuidance.operatorDecision": "需操作员决定",
  "console.responseGuidance.basis": "Claim {claimId} · Evidence {evidence}",
  "console.responseGuidance.coverage": "目标 {targets} · 限制 {limitations}",
  "console.responseGuidance.advisoryTag": "advisory=true",
  "console.responseGuidance.confirmedFactTag": "confirmed_fact=false",
  "console.responseGuidance.empty": "当前没有可生成的具体处置建议。",
  "console.responseGuidance.manualReview": "人工复核 / 继续调查",
  "console.responseGuidance.manualReviewItem": "Claim {claimId}：{reason}",
  "console.responseGuidance.boundary":
    "建议不等于已隔离、已封禁、已终止、已清除或案件结案；任何改变主机状态的动作都必须另行决定。",
  "console.responseGuidance.errorDetail": "请检查案件状态后重试。",
  "console.responseGuidance.unknownAction": "需要人工复核的处置方向",
  "console.responseGuidance.unknownActionSummary":
    "当前处置语义未映射到已批准的建议目录，请由操作员复核后决定下一步。",
  "console.responseGuidance.priority.high": "高优先级",
  "console.responseGuidance.priority.normal": "一般优先级",
  "console.responseGuidance.priority.low": "低优先级",
  "console.responseGuidance.priority.unknown": "待复核优先级",
  "console.responseGuidance.unknownPrecondition": "前置条件需人工复核",
  "console.responseGuidance.unknownReason": "原因需人工复核",
  "console.responseGuidance.action.preserveAndContainReview.title":
    "复核证据保全与遏制方案",
  "console.responseGuidance.action.preserveAndContainReview.summary":
    "保留支撑证据，并由操作员复核可行的遏制选项。",
  "console.responseGuidance.action.closeAttributionEvidenceGap.title":
    "补齐归因证据缺口",
  "console.responseGuidance.action.closeAttributionEvidenceGap.summary":
    "在把归因视为确定结论前，先收集或核验缺失证据。",
  "console.responseGuidance.action.documentExclusionAndMonitor.title":
    "记录排除理由并持续观察",
  "console.responseGuidance.action.documentExclusionAndMonitor.summary":
    "记录排除该候选的理由，并保留有界观察结果供复核。",
  "console.responseGuidance.action.remediationReview.title": "复核修复选项",
  "console.responseGuidance.action.remediationReview.summary":
    "针对独立安全发现，复核主机或控制措施的修复选项。",
  "console.responseGuidance.action.collectConfirmatoryEvidence.title":
    "收集确认性证据",
  "console.responseGuidance.action.collectConfirmatoryEvidence.summary":
    "规划有界的后续采集，以确认或排除当前疑似发现。",
  "console.responseGuidance.action.retainNegativeObservationScope.title":
    "保留负面观察范围",
  "console.responseGuidance.action.retainNegativeObservationScope.summary":
    "保留有界的未命中观察及其时间范围，并在案件记录中持续可见。",
  "console.responseGuidance.action.retainControlValidation.title":
    "保留控制验证结果",
  "console.responseGuidance.action.retainControlValidation.summary":
    "保留已测试的控制结果及准确验证窗口，供交付复核。",
  "console.responseGuidance.action.remediateControlGap.title": "复核控制缺口",
  "console.responseGuidance.action.remediateControlGap.summary":
    "针对有界测试窗口中发现的控制缺口，复核纠正选项。",
  "console.responseGuidance.action.repeatControlValidation.title":
    "重复控制验证",
  "console.responseGuidance.action.repeatControlValidation.summary":
    "在明确缺失覆盖范围的前提下，重复或扩展验证。",
  "console.responseGuidance.precondition.authorization":
    "需要人工授权并评估对主机的影响。",
  "console.responseGuidance.precondition.attributionGap":
    "在列出的限制得到处理前，不得把归因视为已确认。",
  "console.responseGuidance.precondition.exclusion":
    "保留 Evidence 引用和排除理由。",
  "console.responseGuidance.precondition.hostStateDecision":
    "隔离、封禁、终止或清除均需单独人工决定。",
  "console.responseGuidance.precondition.noCommandInference":
    "使用现有 Evidence 与操作员流程；不得从本条建议推断命令。",
  "console.responseGuidance.precondition.negativeObservation":
    "未命中观察不证明历史不存在或主机安全。",
  "console.responseGuidance.precondition.testWindow":
    "有效性仅限于所述测试窗口和覆盖范围。",
  "console.responseGuidance.precondition.rollbackPlan":
    "任何配置变更都需要操作员授权和回滚方案。",
  "console.responseGuidance.precondition.boundedResult":
    "没有有界结果前，不得将控制标记为有效或无效。",
  "console.responseGuidance.reason.crossCaseOrInvalidAuthority":
    "跨案件或权威无效",
  "console.responseGuidance.reason.unconfirmedOrNonSemantic":
    "未确认或非 Semantic Finding",
  "console.responseGuidance.reason.invalidFindingAuthority":
    "Finding 权威无效",
  "console.responseGuidance.reason.unsupportedSemantics":
    "不支持的语义",
  "console.composer.label": "描述调查目标",
  "console.composer.placeholder":
    "例如：我收到一条可疑登录告警，手里只有截图，请带我从第一步开始核查。",
  "console.composer.exampleMessage": "导入 multi-hop-trace-002 并初步分析",
  "console.composer.hint":
    "Enter 发送 · Shift+Enter 换行 · 可粘贴、拖入或批量选择文件。",
  "console.composer.send": "发送给 AI",
  "console.composer.example": "载入 trace-002 示例",
  "console.empty.title": "第一次处理也没关系，按三步开始",
  "console.empty.description":
    "先说清楚发生了什么，再添加手头已有的材料；TraceUSB 会把有材料依据的结论、待核实判断和仍缺少的信息分开显示。",
  "console.pending.approvals": "待审批动作",
  "console.pending.confirmations": "待确认方向",
  "console.pending.attachments": "待处理材料",
  "console.workbench.runStream": "调查运行流",
  "console.workbench.runStreamDescription":
    "当前Turn的计划、工具、证据、阻塞项与后续建议。",
  "console.workbench.actionRail": "人工决策与输入",
  "console.workbench.actionRailDescription":
    "只在这里处理附件、方向确认和高风险动作；这些状态不是Evidence。",
  "console.workbench.turnInspector": "Turn检查器",
  "console.workbench.turnInspectorDescription":
    "从当前案件的durable authority选择并检查terminal Turn。",
  "console.history.turns": "历史Turns",
  "console.history.view": "查看",
  "console.error.turnFailed": "Agent Turn失败",
  "console.error.confirmation": "Operator Confirmation错误",
  "console.error.actionApproval": "高风险动作审批错误",
  "console.error.attachment": "案件材料错误",
  "console.error.polling": "Agent Run轮询失败",
  "console.error.runRecovery": "Agent Run恢复失败",
  "console.error.historyRecovery": "Durable Agent Run历史恢复失败",
  "console.error.chatRequest": "Agent Chat请求失败",
  "console.error.confirmationResolve": "Operator Confirmation处理失败",
  "console.error.approvalResolve": "Action Approval处理失败",
  "console.error.attachmentUpload": "案件材料上传失败",
  "console.error.terminalMissing": "Terminal Agent Run缺少durable result",
  "console.error.crossCaseRun": "Agent Run不属于当前案件，已拒绝恢复",
  "console.error.inputRequired": "请输入调查目标",
  "console.error.operatorLabelRequired": "必须输入self-declared operator label。",
  "console.error.confirmationAuthority":
    "{count}个Confirmation因authority conflict未展示",
  "console.error.approvalAuthority":
    "{count}个Action Approval因authority conflict未展示",
  "console.error.attachmentRefreshAfterTurn": "Agent Turn已结束，但附件状态刷新失败",
  "console.error.confirmationRefreshAfterTurn":
    "Agent Turn已结束，但Confirmation状态刷新失败",
  "console.error.approvalRefreshAfterTurn":
    "Agent Turn已结束，但Action Approval状态刷新失败",
  "console.error.confirmationRefreshAfterResolve":
    "Confirmation resolve后authority refresh失败",
  "console.error.approvalRefreshAfterResolve":
    "Action Approval resolve后authority refresh失败",
  "console.run.accepted": "{runId}已接受，正在后台调查",
  "console.run.completed": "{id}已完成Runtime Agent Turn",
  "console.run.ended": "{id}以{status}结束",
  "console.run.continuationTitle":
    "Operator decision已持久化；不会自动执行requested action",
  "console.run.continuationDescription":
    "只有显式继续调查才会启动新Run；新Run必须先调用confirmation_status_read。",
  "console.run.continue": "继续调查",
  "console.run.retryPrepared": "已填入exact retry指引；尚未启动新Run。",
  "console.approval.title": "高风险动作审批",
  "console.approval.summary":
    "{count}项待处理；Action Approval是one-action、one-use、30-minute workflow/security state，不是Evidence或confirmed fact。operator label仅为self-declared，不是认证身份。",
  "console.approval.refresh": "刷新审批",
  "console.approval.empty": "当前案件没有High-risk Action Approval。",
  "console.approval.listFailed": "Action Approval列表读取失败",
  "console.approval.recorded":
    "{id}已记录为{status}；不会自动执行动作",
  "console.approval.resolveTitle": "{decision} {id}",
  "console.approval.approve": "批准",
  "console.approval.reject": "拒绝",
  "console.approval.confirmApprove": "确认批准",
  "console.approval.confirmReject": "确认拒绝",
  "console.approval.operatorLabelTitle": "Self-declared operator label",
  "console.approval.operatorLabelDescription":
    "该标签不是登录身份、RBAC subject、数字签名或双人审批证明。批准只覆盖当前action digest，30分钟内最多消费一次；resolve不会自动启动Run或执行Command。",
  "console.approval.operatorLabel": "operator_label（必填）",
  "console.approval.operatorLabelPlaceholder": "例如 local-operator",
  "console.approval.note": "decision note（可选）",
  "console.approval.notePlaceholder": "记录批准或拒绝原因",
  "console.approval.orphanedDescription":
    "该记录不能批准、消费或作为Command执行依据。",
  "console.approval.authorityMissing": "Action Approval authority缺失",
  "console.approval.approvedNotExecuted": "已批准但未执行",
  "console.approval.consumed": "已消费 · {status}",
  "console.approval.resultPending": "结果待定/未知",
  "console.approval.command": "Command",
  "console.approval.evidence": "Evidence",
  "console.approval.consumingSource": "消费来源",
  "console.approval.notRecorded": "未记录",
  "console.approval.unknown": "未知",
  "console.approval.status": "Action Approval {status}",
  "console.approval.actionDigest": "Action digest",
  "console.approval.sourceRun": "Source Run",
  "console.approval.sourceToolCall": "Source ToolCall",
  "console.approval.unknownTarget": "未知目标",
  "console.approval.oneAction": "单一动作",
  "console.approval.oneUse": "单次使用",
  "console.approval.commandPreview": "受限命令预览",
  "console.approval.expires":
    "过期时间：{expires}；批准不会自动启动Run。",
  "console.approval.prepareRetry": "准备exact retry指引",
  "console.approval.unusable": "该approval不可用于执行。",
  "console.approval.workflowState": "workflow/security state",
  "console.approval.notConfirmed": "not confirmed fact",
  "console.approval.selfDeclared": "operator label is self-declared",
  "console.confirmation.title": "操作员方向确认",
  "console.confirmation.summary":
    "{count}项待处理；decision是workflow state，不是Evidence、Claim或confirmed fact。",
  "console.confirmation.refresh": "刷新确认",
  "console.confirmation.empty": "当前案件没有operator confirmation。",
  "console.confirmation.listFailed": "Operator confirmation列表读取失败",
  "console.confirmation.recorded": "{id}已记录为{status}",
  "console.confirmation.orphanedDescription":
    "该记录不能作为有效operator decision；不会执行requested action。",
  "console.confirmation.authorityMissing": "Confirmation source authority缺失",
  "console.confirmation.defaultQuestion": "操作员确认",
  "console.confirmation.requestedAction": "请求的动作",
  "console.confirmation.sourceRun": "Source Run",
  "console.confirmation.sourceToolCall": "Source ToolCall",
  "console.confirmation.immutableDecision": "不可变的操作员决定：{status}",
  "console.confirmation.workflowState": "workflow state",
  "console.confirmation.notConfirmed": "not confirmed fact",
  "console.confirmation.noNote": "未提供operator note。",
  "console.attachment.title": "案件材料",
  "console.attachment.summary":
    "从对话粘贴、拖入或选择的文件会先安全保存到当前Case并记录SHA256与Audit；成为Evidence后会显示Evidence ID。",
  "console.attachment.upload": "上传待调查附件",
  "console.attachment.refresh": "刷新状态",
  "console.attachment.empty": "当前案件还没有从对话添加的材料。",
  "console.attachment.listFailed": "案件材料列表读取失败",
  "console.attachment.staged": "{filename}已添加到当前案件",
  "console.attachment.awaitingImport":
    "文件已保存并记录SHA256与Audit；等待AI将其转为Evidence。",
  "console.attachment.importing": "正在转为Evidence；请等待当前处理完成。",
  "console.attachment.imported": "已导入为{evidenceId}",
  "console.attachment.importedMissing":
    "已导入，但Evidence linkage不完整。",
  "console.attachment.unknown":
    "导入结果不确定，需要操作员核对Evidence与Audit。",
  "console.attachment.invalid":
    "附件完整性无效，不能自动重试。",
  "console.attachment.status.staged": "已添加 · 待AI导入",
  "console.attachment.status.importing": "正在转为Evidence",
  "console.attachment.status.imported": "已成为Evidence",
  "console.attachment.status.outcome_unknown": "结果需核对",
  "console.attachment.status.invalid": "材料不可用",
  "console.attachment.dropTitle": "松开即可添加材料",
  "console.attachment.dropDescription": "文件会上传到当前Case，不会自动发送给MiniMax。",
  "console.attachment.intakeError": "无法添加这批材料",
  "console.attachment.queueTitle": "上传队列 · {count}",
  "console.attachment.queue.queued": "等待上传",
  "console.attachment.queue.uploading": "正在上传",
  "console.attachment.queue.error": "上传失败",
  "console.attachment.controlsLoading": "正在加载材料上传控件…",
  "console.attachment.waitForUploads": "请等待材料上传完成并处理ZIP用途后再发送给AI。",
  "console.attachment.defaultDraft": "请导入并初步分析我刚添加的案件材料。",
  "console.attachment.cancelQueued": "取消上传{filename}",
  "console.attachment.dismissFailed": "关闭{filename}的失败提示",
  "console.attachment.failureRecovery":
    "上传失败时先刷新案件材料，确认是否已经保存；再重新添加文件，避免结果不确定时重复上传。",
  "console.attachment.caseMaterials": "当前Case材料",
  "console.attachment.currentTurnTitle": "本次消息材料",
  "console.attachment.currentTurnDescription":
    "这些引用会随本次消息发送；解除关联不会删除Case材料、Evidence或Audit。",
  "console.attachment.currentTurnCount": "{count}项",
  "console.attachment.removeFromTurn": "从本次消息移除{filename}",
  "console.attachment.turnSelectionFull":
    "本次消息最多关联{max}项材料；请先移除一项再添加。",
  "console.attachment.addToTurn": "加入本次消息",
  "console.attachment.selectedForTurn": "已关联",
  "console.attachment.turnReceipt": "本次消息关联了{count}项材料",
  "console.attachment.tooMany": "一次最多添加{max}个文件；当前选择了{count}个。",
  "console.attachment.duplicatesSkipped": "已跳过{count}个重复选择的文件",
  "console.attachment.zeroByte": "{filename}是空文件，未上传。",
  "console.attachment.fileTooLarge": "{filename}超过单文件上限{max}，未上传。",
  "console.attachment.batchTooLarge":
    "本批文件合计{size}，超过单次材料上限{max}；请拆成多批添加。",
  "console.attachment.zipIntentTitle": "这个ZIP要怎样处理？",
  "console.attachment.zipIntentQuestion":
    "{filename}可能是普通压缩包、Evidence Bundle或YARA Ruleset。请选择本次用途。",
  "console.attachment.zipIntentConfirm": "按此用途添加",
  "console.attachment.zipIntentSkip": "跳过这个文件",
  "console.attachment.zipIntent.archive": "安全查看压缩包清单",
  "console.attachment.zipIntent.archiveDescription":
    "保留为单一压缩包材料，只读取受限目录结构，不展开成员内容。",
  "console.attachment.zipIntent.bundle": "导入Evidence Bundle",
  "console.attachment.zipIntent.bundleDescription":
    "安全解压支持的普通文件，并逐个生成Evidence与Audit。",
  "console.attachment.zipIntent.ruleset": "作为YARA Ruleset",
  "console.attachment.zipIntent.rulesetDescription":
    "按严格Ruleset Pack契约校验，供后续YARA-X扫描使用。",
  "console.attachment.zipIntentBoundary":
    "TraceUSB不会只凭.zip后缀猜测用途；本选择只决定当前文件的受控处理方式。",
  "console.attachment.zipArchiveDraft":
    "请将材料{filename}作为压缩包安全清单导入并分析；不要按Evidence Bundle展开。",
  "console.attachment.zipRulesetDraft":
    "请将材料{filename}作为YARA Ruleset导入；不要按普通压缩包或Evidence Bundle处理。",
  "console.attachment.bundleImported": "{filename}已导入{count}个Evidence",
  "console.attachment.bundleDraft":
    "Evidence Bundle {filename}已导入{count}个Evidence、跳过{skipped}项。请核对本次消息材料托盘，并基于仍关联的refs继续调查。",
  "handoff.title": "离线调查接力",
  "handoff.compactDescription":
    "把当前案件完整带到联网电脑或其他 TraceUSB 继续调查。",
  "handoff.sensitiveTitle": "接力包包含完整原始案件数据",
  "handoff.sensitiveDescription":
    "ZIP 会包含 Raw Evidence、截图、命令及输出、数据库、报告和调查历史。请只保存到受信任介质并交给获授权人员。",
  "handoff.boundaryTitle": "本地生成，不调用 MiniMax",
  "handoff.boundaryDescription":
    "开放 JSON 与双语 README 便于人工或其他 AI 阅读；内嵌完整 same-version Case Archive 用于 TraceUSB 恢复。外部 AI 建议不会自动成为 confirmed fact。",
  "handoff.localNoLlm": "本地 / 不调用 LLM",
  "handoff.waitForRunTitle": "请等待当前 Agent Run 结束",
  "handoff.waitForRunDescription":
    "为避免把正在变化的 ToolCall、Command 或数据库状态写入接力包，当前 Turn 结束前不能导出。",
  "handoff.operationFailed": "离线调查接力操作失败",
  "handoff.retry": "重试",
  "handoff.export": "导出离线调查接力包",
  "handoff.refresh": "刷新历史",
  "handoff.exported": "离线调查接力包已生成",
  "handoff.exportFailed": "离线调查接力包生成失败",
  "handoff.historyFailed": "离线调查接力历史加载失败",
  "handoff.caseMismatch": "接力 authority 与当前案件不一致，已安全停止。",
  "handoff.gate.ready": "当前案件状态已核验，可以导出接力包。",
  "handoff.gate.loading": "正在核验当前案件状态，请稍候。",
  "handoff.gate.error": "当前案件状态读取失败，接力导出已禁用。",
  "handoff.gate.caseMismatch": "当前案件状态尚未完成核验，接力导出已禁用。",
  "handoff.gate.authorityUnknown": "无法证明当前 Run authority 已结束，接力导出已禁用。",
  "handoff.history": "接力包历史",
  "handoff.historyCount": "显示 {returned} / 共 {total}",
  "handoff.loading": "正在加载接力包历史…",
  "handoff.empty": "尚未生成离线调查接力包",
  "handoff.historyTruncated": "当前列表已截断；刷新或通过 API 获取更多历史。",
  "handoff.confirmTitle": "确认导出完整案件接力包",
  "handoff.confirmAction": "确认并导出",
  "handoff.cancel": "取消",
  "handoff.confirmSensitiveTitle": "该文件可能包含客户敏感信息",
  "handoff.confirmSensitiveDescription":
    "TraceUSB 不会默认删减 Raw Evidence。导出是本地操作，不会自动上传；后续交给 MiniMax 或其他第三方 AI 由操作员决定。",
  "handoff.confirmCase": "将要导出的案件",
  "handoff.confirmBoundary":
    "导出期间请勿在其他窗口修改该案件。已有同 Case ID 的目标环境会拒绝覆盖。",
  "handoff.status": "状态：{status}",
  "handoff.status.ready": "可下载",
  "handoff.status.invalidPath": "路径无效",
  "handoff.status.incomplete": "文件不完整",
  "handoff.status.invalidManifest": "Manifest 无效",
  "handoff.status.unverifiedAudit": "Audit authority 未验证",
  "handoff.status.integrityMetadataMismatch": "完整性元数据不一致",
  "handoff.status.unknown": "未知状态（{status}）",
  "handoff.readiness": "接力就绪度：{status}",
  "handoff.readiness.ready": "可继续接力",
  "handoff.readiness.reviewRequired": "需要人工复核",
  "handoff.readiness.unavailable": "暂不可用",
  "handoff.readiness.unknown": "未知就绪度（{status}）",
  "handoff.readiness.title": "接力前请注意",
  "handoff.readiness.nextActions": "建议：{actions}",
  "handoff.readiness.refs": "关联 refs：Claim {claims}；Evidence {evidence}",
  "handoff.readiness.reason.integrityDeferred": "尚未完成接力包完整性校验。",
  "handoff.readiness.reason.noHandoff": "尚未生成接力包。",
  "handoff.readiness.reason.noVerifiedClaims": "当前没有 Evidence-backed verified Claim。",
  "handoff.readiness.reason.advisoryFindings": "存在仍需人工复核的 advisory Finding。",
  "handoff.readiness.reason.openHypotheses": "存在未关闭的调查假设。",
  "handoff.readiness.reason.openBlockers": "案件仍有开放 Blocker。",
  "handoff.readiness.reason.snapshotWarnings": "开放快照包含校验或范围告警。",
  "handoff.readiness.reason.reviewWarnings": "Investigation Review 包含告警。",
  "handoff.readiness.reason.runHistoryTruncated": "Agent Run History 只保留了有界索引。",
  "handoff.readiness.reason.invalidClaimAuthority": "发现无效 Claim authority，需要复核。",
  "handoff.readiness.reason.artifactUnavailable": "接力包结构或完整性校验未通过。",
  "handoff.readiness.reason.unknown": "需要复核：{code}",
  "handoff.readiness.action.export": "导出离线调查接力包",
  "handoff.readiness.action.continue": "在 same-version TraceUSB 中继续调查",
  "handoff.readiness.action.verifyIntegrity": "先校验接力包完整性",
  "handoff.readiness.action.collectClaim": "补充并验证 Evidence-backed Claim",
  "handoff.readiness.action.reviewAdvisory": "复核 advisory Findings",
  "handoff.readiness.action.reviewHypotheses": "复核开放假设",
  "handoff.readiness.action.resolveBlockers": "处理开放 Blocker",
  "handoff.readiness.action.reviewWarnings": "查看接力包告警",
  "handoff.readiness.action.reviewInvalidAuthority": "复核无效 Claim authority",
  "handoff.readiness.action.restoreArchive": "恢复完整 Case Archive 以查看全部历史",
  "handoff.readiness.action.reexport": "修复后重新导出接力包",
  "handoff.readiness.action.unknown": "执行：{code}",
  "handoff.warning.handoffPathInvalid": "接力包路径无效或不是受信任的直接子目录。",
  "handoff.warning.manifestMissing": "缺少 manifest.json。",
  "handoff.warning.snapshotMissing": "缺少开放案件快照。",
  "handoff.warning.readmeZhMissing": "缺少中文 README。",
  "handoff.warning.readmeEnMissing": "缺少英文 README。",
  "handoff.warning.zipMissing": "缺少接力 ZIP。",
  "handoff.warning.manifestInvalid": "manifest.json 无法通过格式或身份校验。",
  "handoff.warning.auditAuthorityMissing": "缺少唯一的导出 Audit authority。",
  "handoff.warning.auditAuthorityAmbiguous": "发现多个导出 Audit authority，无法唯一确认。",
  "handoff.warning.auditAuthorityInvalid": "导出 Audit authority 内容无效。",
  "handoff.warning.manifestShaMismatch": "Manifest SHA256 与 Audit authority 不一致。",
  "handoff.warning.auditPathMismatch": "接力包路径与 Audit authority 不一致。",
  "handoff.warning.integrityVerificationFailed": "接力包完整性或嵌套 Archive 校验失败。",
  "handoff.warning.unknown": "未知校验告警：{code}",
  "handoff.validationWarningTitle": "该接力包暂不可下载",
  "handoff.missing": "缺失",
  "handoff.fileCount": "{count} 个文件",
  "handoff.sha256": "SHA256：{hash}",
  "handoff.snapshotCounts":
    "Evidence {evidence} · Task {tasks} · Command {commands} · Verified Claim {claims}",
  "handoff.downloadZip": "下载接力 ZIP",
  "handoff.downloadSnapshot": "开放案件快照",
  "handoff.downloadReadmeZh": "README 中文",
  "handoff.downloadReadmeEn": "README English",
  "handoff.downloadManifest": "下载 manifest.json",
  "console.turn.userMessage": "用户目标",
  "console.turn.openArtifact": "打开Turn Artifact",
  "console.turn.context": "服务端复核上下文：{count}轮",
  "console.turn.truncated": "已截断：{counts}",
  "console.turn.plan": "AI计划",
  "console.turn.toolCalls": "Tool Calls",
  "console.turn.evidence": "Evidence",
  "console.turn.evidenceEmpty": "暂无Evidence refs",
  "console.turn.artifacts": "Artifacts",
  "console.turn.blockers": "阻塞项",
  "console.turn.blockersEmpty": "暂无blocker",
  "console.turn.suggestions": "下一步建议",
  "console.turnPresentation.evidenceNone": "尚未引用可核验材料",
  "console.turnPresentation.evidenceCount": "引用 {count} 条可核验材料",
  "console.turnPresentation.blockerCount": "还缺 {count} 项信息",
  "console.turnPresentation.blockersTitle": "还缺什么",
  "console.turnPresentation.blocker.customerInput": "需要补充材料",
  "console.turnPresentation.blocker.customerInputDescription":
    "请补充当前调查所需的原始材料；补充后仍需重新核验。",
  "console.turnPresentation.blocker.unknown": "调查暂时无法继续",
  "console.turnPresentation.blocker.unknownDescription":
    "当前记录没有提供可安全展示的具体原因，请打开本轮详情核对。",
  "console.turnPresentation.followUpsTitle": "下一句可以这样问",
  "console.turnPresentation.followUp.missingMaterials":
    "请把当前缺少的材料按优先级列出，并说明从哪里获取。",
  "console.turnPresentation.followUp.knownUnknown":
    "请分别说明目前知道什么、不能确认什么，以及最优先的下一步。",
  "console.turnPresentation.followUp.explainEvidence":
    "请用普通语言说明每条结论分别由哪些材料支持。",
  "console.turnPresentation.followUp.nextPriority":
    "请告诉我现在最优先验证的一件事，以及需要什么材料。",
  "console.evidenceResult.title": "本轮核验结果",
  "console.evidenceResult.boundary":
    "AI 的整段说明仍是分析建议；只有下列单项判断经过材料核验。",
  "console.evidenceResult.confirmedCount": "已核验 {count}",
  "console.evidenceResult.advisoryCount": "待复核 {count}",
  "console.evidenceResult.confirmedTitle": "材料支持的判断",
  "console.evidenceResult.advisoryTitle": "还不能确认",
  "console.evidenceResult.evidenceLabel": "依据",
  "console.evidenceResult.relatedEvidenceLabel": "关联材料",
  "console.evidenceResult.materialFallback": "材料 {index}",
  "console.evidenceResult.openEvidence": "查看 {name}",
  "console.evidenceResult.expand": "展开完整判断",
  "console.evidenceResult.overflow": "另有 {count} 项，请在调查详情中查看。",
  "console.runtime.title": "Runtime Agent Run",
  "console.runtime.compactTitle": "调查状态",
  "console.runtime.runId": "Run ID",
  "console.runtime.threadId": "Thread ID",
  "console.runtime.turnId": "Turn ID",
  "console.runtime.polling": "后台调查进行中，正在轮询durable state",
  "console.runtime.paused": "轮询已暂停",
  "console.runtime.description":
    "关闭页面不会自动取消Runtime Turn；刷新后可使用Run ID从durable Store恢复查询。取消只请求Runtime协作停止，不会回滚命令或证明主机安全。",
  "console.runtime.retry": "重新查询",
  "console.runtime.cancel": "取消本轮 Run",
  "console.runtime.cancelConfirmTitle": "确认取消当前调查 Run？",
  "console.runtime.cancelConfirmDescription":
    "TraceUSB 将写入可审计的取消请求，并请求 Runtime 协作停止。取消不等于主机已停止、命令已回滚或主机安全；若执行边界无法证明，结果会标记为“中断 / 结果待核验”，且不会自动重试。",
  "console.runtime.cancelConfirmOk": "确认取消",
  "console.runtime.cancelConfirmDismiss": "继续运行",
  "console.runtime.cancelRequested": "已请求取消，正在等待 Runtime durable state",
  "console.runtime.cancelUnavailable":
    "当前 Runtime 尚未提供可用的协作取消通道，未将 Run 标记为已取消；可稍后重试。",
  "console.runtime.cancelFailed": "取消请求失败",
  "console.runtime.cancelling": "取消中",
  "console.runtime.cancellationPhase": "取消阶段：{phase}",
  "console.runtime.phase.requested": "已请求",
  "console.runtime.phase.cancelling": "取消中",
  "console.runtime.phase.cancelled": "已取消",
  "console.runtime.phase.interrupted": "已中断 / 结果待核验",
  "console.runtime.phase.completedRace": "完成竞态（保留原结果）",
  "console.runtime.phase.unavailable": "取消通道暂不可用",
  "console.runtime.phase.unknown": "未知取消阶段",
  "console.runtime.cancelledTitle": "Run 已取消",
  "console.runtime.cancelledDescription":
    "取消表示 Runtime 在可证明的执行边界前停止了本轮；不表示主机已停止、命令已回滚或主机安全。不会自动重试、Continue 或 replay。",
  "console.runtime.completedRaceTitle": "Run 已完成，保留原结果",
  "console.runtime.completedRaceDescription":
    "取消请求到达时 Run 已经完成，TraceUSB 保留原终态结果；取消不会覆盖、回滚或重新执行该 Run。",
  "console.runtime.outcomeUnknownTitle": "Run 已中断，结果待核验",
  "console.runtime.outcomeUnknownDescription":
    "至少一个执行边界无法证明已经停止。TraceUSB 不会自动重试、Continue 或 replay；请先复核 ToolCall、Evidence 与 Audit，再决定下一步。",
  "console.runtime.outcomeUnknownToast":
    "Run 已中断，未生成可确认的终态结果；请先复核执行边界。",
  "console.runtime.failedTitle": "Run 未完成",
  "console.runtime.failedDescription":
    "Runtime 返回失败状态；请打开调查详情查看诊断信息，再决定是否重新查询。",
  "console.failureGuidance.runtimeBoundary": "Runtime 受控失败边界",
  "console.tool.workflowAdvisory":
    "workflow state / advisory / not confirmed fact",
  "console.tool.hypothesisAdvisory":
    "hypothesis / advisory / not confirmed fact",
  "console.tool.graphNode": "Graph Node",
  "console.tool.graphEdges": "Graph Edges",
  "console.tool.arguments": "Arguments",
  "console.tool.audit": "Audit",
  "console.tool.pcapProtocol.title": "深度 PCAP 协议结果",
  "console.tool.pcapProtocol.coverage":
    "当前页 packet {start}–{end}，已投影 {count} 个",
  "console.tool.pcapProtocol.request":
    "请求从 packet {start} 开始，每页上限 {size}",
  "console.tool.pcapProtocol.hasMore": "存在下一页",
  "console.tool.pcapProtocol.eof": "已观察到 capture EOF",
  "console.tool.pcapProtocol.scanBoundary": "已到达 250,000 packet 扫描边界",
  "console.tool.pcapProtocol.nextPage": "下一页从 packet {start} 开始",
  "console.tool.pcapProtocol.counts": "协议观察计数",
  "console.tool.pcapProtocol.limitations": "Coverage / limitations",
  "console.tool.pcapProtocol.advisory":
    "仅表示当前 completed page 内的协议观察；不构成恶意性、感染或事件归因结论。0 observation 也不能写成“未发现恶意流量”或历史通信不存在。",
  "console.tool.pcapProtocol.noCounts":
    "当前结果没有可展示的协议观察计数；请结合 status、Coverage 与 limitations 判断，不要解释为安全结论。",
  "console.tool.windowsHost.title": "Windows 主机结构化采集",
  "console.tool.windowsHost.host": "主机",
  "console.tool.windowsHost.unknownHost": "未确认",
  "console.tool.windowsHost.window": "观察窗口：{start} 至 {end}",
  "console.tool.windowsHost.noWindow":
    "未形成可验证的观察窗口；请检查 collector status 与 Evidence gap。",
  "console.tool.windowsHost.coverage":
    "采集器 Coverage：请求 {requested}，完成 {completed}，失败 {failed}",
  "console.tool.windowsHost.section.processes": "进程快照",
  "console.tool.windowsHost.section.tcp_connections": "TCP 连接快照",
  "console.tool.windowsHost.section.services": "服务快照",
  "console.tool.windowsHost.rows": "{count} 行 / 上限 {limit}",
  "console.tool.windowsHost.hasMore": "达到行上限，仍有更多记录",
  "console.tool.windowsHost.evidence": "Evidence",
  "console.tool.windowsHost.command": "Command",
  "console.tool.windowsHost.commandEvidence": "Command Evidence",
  "console.tool.windowsHost.limitations": "Coverage / limitations",
  "console.tool.windowsHost.partialAdvice":
    "采集不完整。应重试缺失 section，或使用 Direct Command 补采；不得把 partial/failed 结果写成完整主机取证。",
  "console.tool.windowsHost.advisory":
    "这是当前主机在有限观察窗口内的只读快照。采集成功、空结果和 PID 关联都不证明主机安全、感染、恶意性或事件归因。",
  "console.tool.windowsPersistence.title": "Windows 持久化结构化采集",
  "console.tool.windowsPersistence.advisoryTag": "advisory / 未确认",
  "console.tool.windowsPersistence.adopted": "已恢复既有结果",
  "console.tool.windowsPersistence.host": "主机",
  "console.tool.windowsPersistence.unknownHost": "未确认",
  "console.tool.windowsPersistence.localReadOnly": "本机只读采集",
  "console.tool.windowsPersistence.window": "观察窗口：{start} 至 {end}",
  "console.tool.windowsPersistence.noWindow":
    "未形成可验证的观察窗口；请检查 collector status 与 Evidence gap。",
  "console.tool.windowsPersistence.coverage":
    "采集器 Coverage：请求 {requested}，完成 {completed}，失败 {failed}",
  "console.tool.windowsPersistence.rowLimitReached":
    "至少一个 section 达到行上限",
  "console.tool.windowsPersistence.loadedHivesBestEffort":
    "loaded user hives 为 best-effort Coverage",
  "console.tool.windowsPersistence.wmiNamespace": "WMI namespace",
  "console.tool.windowsPersistence.section.scheduled_tasks": "计划任务",
  "console.tool.windowsPersistence.section.startup_commands": "启动命令",
  "console.tool.windowsPersistence.section.run_keys": "Run / RunOnce 注册表项",
  "console.tool.windowsPersistence.section.wmi_persistence":
    "WMI 永久事件订阅",
  "console.tool.windowsPersistence.rows": "{count} 行 / 上限 {limit}",
  "console.tool.windowsPersistence.hasMore": "达到行上限，仍有更多记录",
  "console.tool.windowsPersistence.observedAt": "观察时间：{value}",
  "console.tool.windowsPersistence.evidence": "Evidence",
  "console.tool.windowsPersistence.command": "Command",
  "console.tool.windowsPersistence.commandEvidence": "Command Evidence",
  "console.tool.windowsPersistence.commandAudit": "Command Audit",
  "console.tool.windowsPersistence.noSections":
    "没有可展示的采集 section；请检查 Tool status 与 error code。",
  "console.tool.windowsPersistence.partialAdvice":
    "持久化采集不完整。应以新 ToolCall 重采缺失 section，或使用 Direct Command 补采；不得把 partial/failed 写成完整 Coverage。",
  "console.tool.windowsPersistence.limitations": "Coverage / limitations",
  "console.tool.windowsPersistence.advisory":
    "这是当前主机固定查询面的只读快照。采集成功、空 section、Run key 或 WMI subscription 的存在都不证明主机安全、感染、恶意性或事件归因，也不能证明不存在其他持久化机制。",
  "console.tool.authenticode.title": "Windows Authenticode 离线验证",
  "console.tool.authenticode.advisoryTag": "advisory / 非安全结论",
  "console.tool.authenticode.hresult": "WinTrust HRESULT",
  "console.tool.authenticode.signaturePresent": "存在 embedded signature",
  "console.tool.authenticode.signatureAbsent": "未发现 embedded signature",
  "console.tool.authenticode.integrityMatched": "签名匹配当前文件 bytes",
  "console.tool.authenticode.integrityMismatch": "签名与当前文件 bytes 不匹配",
  "console.tool.authenticode.observedAt": "验证时间：{value}",
  "console.tool.authenticode.noObservationTime":
    "没有可验证的本次观察时间。",
  "console.tool.authenticode.noTrustResult":
    "没有可展示的 WinTrust 结果；请检查 Tool status 与 error code。",
  "console.tool.authenticode.signer": "主签名者证书 metadata",
  "console.tool.authenticode.subject": "Subject",
  "console.tool.authenticode.issuer": "Issuer",
  "console.tool.authenticode.certificateWindow":
    "证书有效期：{start} 至 {end}",
  "console.tool.authenticode.serial": "Serial number",
  "console.tool.authenticode.algorithms": "算法 OID",
  "console.tool.authenticode.noEku": "没有可投影的 EKU",
  "console.tool.authenticode.noSigner":
    "本次结果没有可投影的主签名者证书 metadata。",
  "console.tool.authenticode.coverage": "Verification Coverage",
  "console.tool.authenticode.embeddedOnly": "仅 embedded signature",
  "console.tool.authenticode.offline": "cache-only / 禁止网络检索",
  "console.tool.authenticode.noRevocation": "未检查 revocation",
  "console.tool.authenticode.noCatalog": "未检查 catalog signature",
  "console.tool.authenticode.primaryOnly": "仅主签名",
  "console.tool.authenticode.evidenceVerified":
    "Evidence 验证前后完整性一致",
  "console.tool.authenticode.currentHostTrust":
    "使用当前 Windows 主机 trust store",
  "console.tool.authenticode.engine": "验证引擎",
  "console.tool.authenticode.limitations": "Coverage / limitations",
  "console.tool.authenticode.advisory":
    "该结果只描述当前 Windows 主机在本次离线、cache-only、embedded-signature-only 条件下的验证观察。valid 不表示文件安全、软件受组织批准或事件归因成立；not_signed 也不表示文件恶意。样本未被执行。",
  "console.tool.imageOcr.title": "图片 OCR 识别",
  "console.tool.imageOcr.advisoryTag": "OCR-derived / advisory",
  "console.tool.imageOcr.truncated": "结果已按上限截断",
  "console.tool.imageOcr.noObservation":
    "本次没有形成可展示的 OCR 观察；请检查 Tool status 与 error code。",
  "console.tool.imageOcr.availableLanguages":
    "当前用户可用 OCR language：{value}",
  "console.tool.imageOcr.languageCapabilityHint":
    "当前用户没有可用的 Windows OCR language，或主机 OCR capability 不可用。TraceUSB 不会自动联网安装语言包。",
  "console.tool.imageOcr.decodeFailureHint":
    "图像解码或格式验证失败，未返回任何局部 OCR 结果。请复核原始 Evidence 的 PNG / JPEG 格式、完整性与尺寸。",
  "console.tool.imageOcr.resourceFailureHint":
    "图像或 OCR 输出超出受控资源上限，未返回任何局部 OCR 结果。请依据 error code 检查文件尺寸、像素数或输出上限。",
  "console.tool.imageOcr.timeoutHint":
    "OCR 执行达到时间上限，未返回任何局部观察。不要把超时解释为原图没有文字。",
  "console.tool.imageOcr.cancelledHint":
    "OCR 执行已取消，未返回任何局部观察。不要把取消解释为原图没有文字。",
  "console.tool.imageOcr.genericFailureHint":
    "OCR 执行未完成且没有返回局部观察。请依据 error code 复核源 Evidence 与当前主机能力；不要把失败解释为原图没有文字。",
  "console.tool.imageOcr.offline": "离线 Windows Media OCR",
  "console.tool.imageOcr.pngJpegOnly": "仅 PNG / JPEG",
  "console.tool.imageOcr.currentUserLanguage": "使用当前用户 OCR language",
  "console.tool.imageOcr.evidenceVerified":
    "Evidence 执行前后完整性一致",
  "console.tool.imageOcr.engine": "识别引擎",
  "console.tool.imageOcr.observedAt": "观察时间：{value}",
  "console.tool.imageOcr.textCharacters": "文字字符",
  "console.tool.imageOcr.lines": "文本行",
  "console.tool.imageOcr.words": "词项",
  "console.tool.imageOcr.angle": "文本角度",
  "console.tool.imageOcr.recognizedText": "识别文字（可复制）",
  "console.tool.imageOcr.zeroText":
    "本次引擎没有识别到文字；这不证明原图没有可读或有意义的内容。",
  "console.tool.imageOcr.lineRegions": "文本行与区域坐标",
  "console.tool.imageOcr.showingLines":
    "显示 {shown} / {total} 个已返回文本行；每行最多展示 20 个 word region。",
  "console.tool.imageOcr.noLines": "没有可展示的文本行或区域",
  "console.tool.imageOcr.iocCandidates": "OCR-derived IOC candidates",
  "console.tool.imageOcr.noIocCandidates":
    "识别文字中没有投影出 IOC candidate",
  "console.tool.imageOcr.iocReviewWarning":
    "OCR 可能误识别、漏识别或替换字符。任何 IOC candidate 都必须回看原始图片并通过后续 Evidence / Claim 流程验证。",
  "console.tool.imageOcr.limitations": "Coverage / limitations",
  "console.tool.imageOcr.advisory":
    "OCR 文字、区域坐标、IOC candidate、0 hit 与识别成功都只是当前 Windows 引擎的辅助观察，不是原图事实、恶意性、主机感染或事件归因。原始图片 Evidence、bytes 与 SHA256 仍是权威材料。",
  "console.tool.registryHive.title": "离线 Registry Hive 分析",
  "console.tool.registryHive.advisoryTag": "Registry observation / advisory",
  "console.tool.registryHive.dirtyTag": "Dirty / recovery required",
  "console.tool.registryHive.truncated": "结果已按上限截断",
  "console.tool.registryHive.noObservation":
    "本次没有形成可展示的 Registry key/value 观察；请检查 Tool status 与 error code。",
  "console.tool.registryHive.preparePackHint":
    "固定 python-registry Tool Pack 尚未准备或当前引擎不可用。请在 Settings 查看 readiness，并从固定 commit 的干净仓库执行本地准备脚本。",
  "console.tool.registryHive.repairPackHint":
    "Tool Pack 完整性校验失败。不要回退到 site-packages；移除失效 Pack 后从固定 commit 的干净仓库重新准备。",
  "console.tool.registryHive.parseFailureHint":
    "Hive header、primary-file 或 parser 校验失败，未接受任何局部 key/value 结果。请复核原始 Evidence 的格式、SHA256 与来源。",
  "console.tool.registryHive.resourceFailureHint":
    "Hive 或解析进程超过受控 memory / resource 上限，未接受任何局部观察。请依据 error code 复核文件大小与资源边界。",
  "console.tool.registryHive.outputFailureHint":
    "解析输出超过受控上限，未接受任何局部观察。不要把 output limit 解释为 key 或 IOC 不存在。",
  "console.tool.registryHive.timeoutHint":
    "解析达到时间上限，未接受任何局部观察。不要把超时解释为 key 或历史活动不存在。",
  "console.tool.registryHive.cancelledHint":
    "解析已取消，未接受任何局部观察。不要把取消解释为 key 或历史活动不存在。",
  "console.tool.registryHive.genericFailureHint":
    "Registry Hive 分析未完成且没有返回局部观察。请依据受控 error code 复核 Evidence、Pack 与当前主机能力。",
  "console.tool.registryHive.offlineReadOnly": "离线 · 只读 · bounded",
  "console.tool.registryHive.primaryHiveOnly": "仅 primary Hive",
  "console.tool.registryHive.noTransactionRecovery": "未应用 LOG1 / LOG2",
  "console.tool.registryHive.evidenceVerified":
    "Evidence 执行前后完整性一致",
  "console.tool.registryHive.engine": "解析引擎",
  "console.tool.registryHive.observedAt": "观察时间：{value}",
  "console.tool.registryHive.hiveHeader": "Hive header 与 recovery 状态",
  "console.tool.registryHive.checksumValid": "Header checksum 有效",
  "console.tool.registryHive.checksumInvalid": "Header checksum 无效",
  "console.tool.registryHive.sequence": "Sequence {first} / {second}",
  "console.tool.registryHive.primaryFile": "Primary file",
  "console.tool.registryHive.nonPrimaryFile": "非 primary file",
  "console.tool.registryHive.modifiedAt": "Hive 修改时间：{value}",
  "console.tool.registryHive.dirtyWarningTitle":
    "Base Hive 可能陈旧或不一致",
  "console.tool.registryHive.dirtyWarningDescription":
    "Sequence、checksum 或 recovery metadata 表明可能需要 transaction log recovery，但 v1 未应用 LOG1 / LOG2。当前 found/missing/value 只能作为该 base Hive 的受限观察。",
  "console.tool.registryHive.requestedKeys": "Requested key observations",
  "console.tool.registryHive.found": "Found",
  "console.tool.registryHive.missing": "Missing in requested scope",
  "console.tool.registryHive.lastWrite": "Last write：{value}",
  "console.tool.registryHive.subkeys": "Direct subkeys",
  "console.tool.registryHive.values": "Values",
  "console.tool.registryHive.defaultValue": "(Default)",
  "console.tool.registryHive.binaryMetadata":
    "Binary / opaque metadata，仅返回 {bytes} bytes 与 SHA256",
  "console.tool.registryHive.noReturnedValues": "没有返回 value projection",
  "console.tool.registryHive.noKeys": "没有可展示的 requested key 结果",
  "console.tool.registryHive.missingKeyWarning":
    "Missing 只表示本次 exact key path 在当前 base Hive 投影中未找到；它不证明历史上不存在、未被删除或其他 Hive / transaction log 中不存在。",
  "console.tool.registryHive.iocCandidates":
    "Registry-string-derived IOC candidates",
  "console.tool.registryHive.noIocCandidates":
    "Bounded Registry string 中没有投影出 IOC candidate",
  "console.tool.registryHive.iocReviewWarning":
    "IOC candidate 只来自 Registry string pattern；必须回到 Evidence、key/value anchor 与后续 Claim 流程验证，不能自动认定恶意。",
  "console.tool.registryHive.advisory":
    "Registry key/value、Run key、IOC candidate、0 hit、missing key 与 parser success 都不是恶意性、主机感染、持久化成立或事件归因结论。",
  "console.tool.registryHive.coverageBoundary":
    "v1 只读取用户明确请求的 1–8 个 exact key path，不递归扫描完整 Hive，不应用 transaction logs，也不返回 raw Hive、raw binary value 或 host path。",
  "console.tool.yaraX.title": "离线 YARA-X 样本扫描",
  "console.tool.yaraX.advisoryTag": "规则观察 / advisory",
  "console.tool.yaraX.noMatchTag": "0 个规则匹配",
  "console.tool.yaraX.matchCount": "{count} 个规则匹配",
  "console.tool.yaraX.noObservation":
    "本次没有形成完整可展示的 YARA-X 观察；所有局部匹配均已丢弃。请检查 Tool status 与 error code。",
  "console.tool.yaraX.preparePackHint":
    "固定 YARA-X v1.19.0 Tool Pack 尚未准备或当前 Windows x64 引擎不可用。请在 Settings 查看 readiness 并显式运行本地准备脚本。",
  "console.tool.yaraX.repairPackHint":
    "YARA-X Tool Pack 完整性失败。不要回退到系统 PATH 或其他版本；移除失效 Pack 后使用固定脚本和官方固定资产重新准备。",
  "console.tool.yaraX.rulesetFailureHint":
    "Ruleset ZIP、manifest、license、payload hash、include 或 module policy 未通过。请用 scripts/build_yara_ruleset_pack.py 从已授权规则重新构建，不要粘贴 inline rule 或传入裸路径。",
  "console.tool.yaraX.compileFailureHint":
    "YARA-X compiler 或 scan 失败，未接受任何局部匹配。请在不放宽 include/module/resource policy 的前提下修正规则并构建新的 yara_ruleset Evidence。",
  "console.tool.yaraX.memoryFailureHint":
    "扫描进程超过固定 memory 上限，未接受任何局部匹配。请复核样本与 Ruleset 大小；不要把 resource failure 解释为 0 hit。",
  "console.tool.yaraX.outputFailureHint":
    "扫描输出、匹配数或 string occurrence 超过固定上限，未接受任何局部匹配。缩小已授权 Ruleset 并创建新的 Evidence；不要把上限错误解释为无匹配。",
  "console.tool.yaraX.evidenceFailureHint":
    "Sample 或 Ruleset Evidence 的 current-Case membership、source_type、path 或 SHA256 验证失败。请重新导入 canonical Evidence 后发起新 ToolCall。",
  "console.tool.yaraX.timeoutHint":
    "扫描达到时间上限，未接受任何局部匹配。不要把超时解释为 0 hit 或样本安全。",
  "console.tool.yaraX.cancelledHint":
    "扫描已取消，未接受任何局部匹配。不要把取消解释为 0 hit 或样本安全。",
  "console.tool.yaraX.genericFailureHint":
    "YARA-X 扫描未完成且没有返回局部观察。请依据受控 error code 复核两个 Evidence、Tool Pack 与资源边界。",
  "console.tool.yaraX.offlineStatic": "离线 · 静态 · bounded",
  "console.tool.yaraX.twoEvidenceGate": "Sample + Ruleset 双 Evidence Gate",
  "console.tool.yaraX.noMatchedBytes": "不返回 matched bytes",
  "console.tool.yaraX.unsignedEngine": "上游 engine binary 未签名",
  "console.tool.yaraX.engine": "扫描引擎",
  "console.tool.yaraX.evidenceAndRuleset": "Evidence 与 Ruleset provenance",
  "console.tool.yaraX.sampleEvidence": "Sample Evidence",
  "console.tool.yaraX.rulesetEvidence": "Ruleset Evidence",
  "console.tool.yaraX.rulesetSource": "来源：{kind} · revision {revision}",
  "console.tool.yaraX.license": "License declaration：{value}",
  "console.tool.yaraX.ruleFiles": "{count} 个规则文件 · {bytes} bytes",
  "console.tool.yaraX.operatorDeclarationTitle":
    "Ruleset provenance / license 只是操作员声明",
  "console.tool.yaraX.operatorDeclarationDescription":
    "TraceUSB 验证 Pack 结构和 hash，但不证明上游身份、规则质量、license 兼容性或法律结论；首次 source-only 发布也不携带该 engine binary 或第三方 Ruleset。",
  "console.tool.yaraX.matches": "Matching rules 与 string anchors",
  "console.tool.yaraX.ruleMatch": "Rule match",
  "console.tool.yaraX.offset": "Offset {value}",
  "console.tool.yaraX.length": "Length {value}",
  "console.tool.yaraX.noStringAnchors":
    "该匹配没有返回 string anchor；matched bytes 始终不返回。",
  "console.tool.yaraX.noMatches":
    "当前 Ruleset 在本次完整 Coverage 内没有返回匹配",
  "console.tool.yaraX.coverage": "Coverage 与固定执行边界",
  "console.tool.yaraX.sampleBytes": "Sample {value} bytes",
  "console.tool.yaraX.ruleFilesCount": "{value} 个规则文件",
  "console.tool.yaraX.stringLimit": "String occurrence 上限 {value}",
  "console.tool.yaraX.namespace": "Namespace：{value}",
  "console.tool.yaraX.fixedPolicy":
    "固定单 sample、单线程、无 include / external variables / module data、无网络、不执行或解包样本；result_truncated 不允许作为 completed 状态。",
  "console.tool.yaraX.noMatchBoundaryTitle": "0 match 不是安全或历史缺失证明",
  "console.tool.yaraX.noMatchBoundaryDescription":
    "这里只能说明该固定版本 Ruleset 在当前样本字节与本次 Coverage 内没有匹配；它不能证明样本安全、未感染、历史上无恶意活动或不存在其他检测规则。",
  "console.tool.yaraX.matchBoundaryTitle": "Rule match 不是恶意软件或感染判定",
  "console.tool.yaraX.matchBoundaryDescription":
    "匹配只说明当前规则与当前样本字节存在 pattern observation。必须结合规则 provenance、样本来源、其他 Evidence 与 Claim / Review 流程，才能形成受证据约束的调查结论。",
  "console.tool.safeArchive.title": "安全压缩包清单",
  "console.tool.safeArchive.metadataOnly": "仅 archive structure metadata",
  "console.tool.safeArchive.evidence": "Evidence",
  "console.tool.safeArchive.members": "成员",
  "console.tool.safeArchive.files": "文件",
  "console.tool.safeArchive.directories": "目录",
  "console.tool.safeArchive.links": "链接项",
  "console.tool.safeArchive.encrypted": "加密项",
  "console.tool.safeArchive.nested": "嵌套包候选",
  "console.tool.safeArchive.unsafePaths": "不安全路径",
  "console.tool.safeArchive.unsupported": "不支持的压缩方法",
  "console.tool.safeArchive.collisions": "路径冲突组",
  "console.tool.safeArchive.localHeaderIssues": "Local header 不一致",
  "console.tool.safeArchive.declaredSize":
    "声明大小：压缩 {compressed} / 解压后 {uncompressed}",
  "console.tool.safeArchive.maxRatio": "最大声明压缩比：{ratio}",
  "console.tool.safeArchive.centralDirectoryComplete":
    "central directory Coverage 完整",
  "console.tool.safeArchive.centralDirectoryIncomplete":
    "central directory Coverage 不完整",
  "console.tool.safeArchive.localHeadersConsistent": "Local headers 一致",
  "console.tool.safeArchive.localHeadersInconsistent": "Local headers 存在差异",
  "console.tool.safeArchive.coverage":
    "Coverage：投影 {returned}/{total} 个成员；界面展示前 {shown} 个",
  "console.tool.safeArchive.truncated": "成员列表已按边界截断",
  "console.tool.safeArchive.controlledFailure":
    "压缩包清单未完成。请根据受控 error code 检查格式、完整性或资源边界；系统未提取任何成员。",
  "console.tool.safeArchive.extractionBlocked":
    "观察到会阻止自动提取的 metadata 条件；TraceUSB 未提取任何成员。",
  "console.tool.safeArchive.extractionNotConfirmed":
    "当前未观察到提取 blocker，但这不等于已确认可以安全提取。",
  "console.tool.safeArchive.memberList": "Bounded member metadata",
  "console.tool.safeArchive.noMembers":
    "没有可展示的 member metadata；0 member 不是安全结论。",
  "console.tool.safeArchive.kind.file": "文件",
  "console.tool.safeArchive.kind.directory": "目录",
  "console.tool.safeArchive.kind.link": "链接项",
  "console.tool.safeArchive.memberSize":
    "压缩 {compressed} / 解压后 {uncompressed}",
  "console.tool.safeArchive.method": "方法：{method}",
  "console.tool.safeArchive.flag.encrypted": "已加密",
  "console.tool.safeArchive.flag.nested": "嵌套包候选",
  "console.tool.safeArchive.flag.pathIssue": "路径问题",
  "console.tool.safeArchive.flag.collision": "路径冲突",
  "console.tool.safeArchive.flag.localHeaderIssue": "Local header 差异",
  "console.tool.safeArchive.flag.dataDescriptor": "Data descriptor 未验证",
  "console.tool.safeArchive.flag.unsupported": "Inventory 不支持",
  "console.tool.safeArchive.limitations": "Coverage / limitations",
  "console.tool.safeArchive.advisory":
    "该结果仅分析 ZIP central directory、local header 与 bounded layout metadata，不读取或提取 member content；local header 一致、文件名、扩展名、加密标记、0 member 或解析成功均不构成恶意性、安全性、感染或事件归因结论。",
  "console.artifact.empty": "暂无Artifact refs",
  "console.artifact.open": "打开Artifact",
  "evidenceSearch.title": "Evidence Search",
  "evidenceSearch.subtitle":
    "搜索命中用于定位原始 Evidence，不构成 confirmed fact。",
  "evidenceSearch.refreshSourceTypes": "刷新 Source Type",
  "evidenceSearch.boundaryTitle": "只读检索",
  "evidenceSearch.boundaryDescription":
    "Evidence Search 只读扫描 metadata、IOC summary 和 bounded raw content；不写 Graph、Task、Audit，也不调用 MiniMax。",
  "evidenceSearch.queryRequired": "请输入搜索关键词",
  "evidenceSearch.allSources": "全部 Source Type",
  "evidenceSearch.search": "搜索",
  "evidenceSearch.searchFailed": "Evidence Search 失败",
  "evidenceSearch.searchFailedFallback": "evidence search failed",
  "evidenceSearch.empty":
    "输入关键词搜索当前 Active Case 的 Evidence。",
  "evidenceSearch.traceabilityDrawer": "Traceability 检查器",
  "evidenceSearch.traceabilityFailed": "Traceability 读取失败",
  "evidenceSearch.traceabilityFailedFallback": "evidence traceability failed",
  "evidenceSearch.traceabilityEmpty":
    "请选择 Evidence 查看 Traceability。",
  "evidenceSearch.scanSummary": "扫描摘要",
  "evidenceSearch.matchedEvidence": "{count} 个匹配 Evidence",
  "evidenceSearch.scannedEvidence": "已扫描 {count} 个",
  "evidenceSearch.skippedEvidence": "已跳过 {count} 个",
  "evidenceSearch.truncated": "结果已截断",
  "evidenceSearch.skippedTitle": "跳过的 Evidence",
  "evidenceSearch.noMatches": "没有匹配 Evidence",
  "evidenceSearch.traceability": "查看 Traceability",
  "evidenceSearch.openRaw": "打开原始 Evidence",
  "evidenceSearch.matchedField": "匹配字段：{field}",
  "evidenceSearch.rawSnippetsNone": "Raw Snippets：无",
  "evidenceSearch.rawSnippets": "Raw Snippets",
  "evidenceSearch.snippetLine": "{source} 第 {line} 行",
  "evidenceSearch.sourceType": "Source Type",
  "evidenceSearch.storedRelPath": "Stored Relative Path",
  "evidenceSearch.confirmedFacts": "Confirmed Facts",
  "evidenceSearch.confirmedFactsEmpty": "暂无 Confirmed Facts",
  "evidenceSearch.hypotheses": "Hypotheses",
  "evidenceSearch.hypothesesEmpty": "暂无 Hypotheses",
  "evidenceSearch.deterministicExplanation": "确定性说明",
  "report.title": "调查推进与报告",
  "report.subtitle":
    "Progress Note 用于恢复上下文、记录瓶颈和下一步；Final Report 只导出可审计案件材料。",
  "report.source.sample": "Progress Note 示例",
  "report.source.session": "本会话最新 Progress Note",
  "report.source.case": "当前案件 Progress Note",
  "report.source.saved": "已保存的 Progress Note Artifact",
  "report.refresh": "刷新",
  "report.saveArtifact": "保存 Artifact",
  "report.generateDraft": "生成 Final Report Draft",
  "report.exportDocx": "导出 DOCX",
  "report.exportPdf": "导出 PDF",
  "report.boundary":
    "当前 case_id：{caseId}。推进记录区分已证实事实、当前判断、待验证假设和 Evidence 引用，不替代最终客户报告。",
  "report.progressSaved": "Progress Note 已落盘",
  "report.draftSaved": "Final Report Draft 已落盘",
  "report.docxSaved": "Final Report DOCX 已落盘",
  "report.pdfSaved": "Final Report PDF 已落盘",
  "report.loadFailed": "无法读取调查推进记录",
  "report.retry": "重试",
  "report.draftPreview": "Final Report Draft 预览",
  "report.progressSaveSuccess": "Progress Note 已保存",
  "report.draftGenerateSuccess": "Final Report Draft 已生成",
  "report.docxExportSuccess": "Final Report DOCX 已导出",
  "report.pdfExportSuccess": "Final Report PDF 已导出",
  "report.progressRequestFailed": "progress note request failed",
  "report.progressSaveFailed": "progress note artifact save failed",
  "report.draftSaveFailed": "final report draft save failed",
  "report.docxExportFailed": "final report docx export failed",
  "report.pdfExportFailed": "final report pdf export failed",
  "report.delivery.eyebrow": "CASE DELIVERY · 可审计交付",
  "report.delivery.title": "案件交付工作区",
  "report.delivery.subtitle":
    "按 Review、Report、处置建议和离线接力的可信状态完成一次交付；每一步都由操作员显式确认。",
  "report.delivery.loading": "正在读取案件交付状态…",
  "report.delivery.unavailable": "案件交付状态暂不可用",
  "report.delivery.authorityMismatch": "交付 authority 与当前案件不一致，已安全停止显示。",
  "report.delivery.refresh": "刷新案件交付状态",
  "report.delivery.nextStep": "建议的下一步",
  "report.delivery.noAction": "当前没有可自动执行的下一步",
  "report.delivery.operatorReview": "需要操作员复核",
  "report.delivery.operatorReviewDescription":
    "Readiness 只是 advisory projection；它不会自动确认事实、执行处置动作或替代最终交付审核。",
  "report.delivery.actionsTitle": "交付动作",
  "report.delivery.actionsDescription":
    "按推荐顺序逐项生成和导出；不会因为打开本页面而自动写入案件。",
  "report.delivery.explicitActions": "逐项确认",
  "report.delivery.notExecuted": "处置建议不会自动执行",
  "report.delivery.notExecutedDescription":
    "Response Guidance 只提供 Evidence-linked advisory。隔离、封禁、杀进程、清除或其他主机状态改变仍需操作员另行决定。",
  "report.delivery.chooseFormat": "请选择 DOCX 或 PDF，再显式导出报告。",
  "report.delivery.contextTitle": "调查上下文与产物预览",
  "report.delivery.boundary":
    "当前案件：{caseId}。绿色状态只表示既有 trust consumer 已复核对应材料；advisory=true、confirmed_fact=false，处置建议不会自动执行。",
  "graph.title": "调查图谱",
  "graph.subtitle":
    "从持久化 case.db 读取 Graph、Evidence、Task 与 Command；刷新页面后仍可恢复案件状态。",
  "graph.caseIdRequired": "请输入 case_id",
  "graph.load": "读取 Graph",
  "graph.refreshCases": "刷新 Case 列表",
  "graph.loadFailed": "案件读取失败",
  "graph.requestFailed": "case graph request failed",
  "graph.empty": "暂无已读取案件 Graph",
  "graph.view": "Graph 视图",
  "graph.nodes": "{count} 个节点",
  "graph.edges": "{count} 条边",
  "graph.persistedRead": "持久化只读",
  "graph.runCorrelation": "执行 Triage Correlation",
  "graph.commitCorrelation": "写入 Graph",
  "graph.runPersistence": "执行 Persistence Analysis",
  "graph.commitPersistence": "写入 Persistence Graph",
  "graph.caseStatus": "Case 状态",
  "graph.taskStatus": "Task 状态",
  "graph.commandChain": "Command 链路",
  "graph.commandsPersisted": "已持久化 {count} 条 Command",
  "graph.correlationRequestFailed": "triage correlation request failed",
  "graph.correlationCommitFailed": "triage correlation commit failed",
  "graph.correlationFailed": "Triage Correlation 失败",
  "graph.correlationPreview": "Triage Correlation 预览",
  "graph.matches": "{count} 个匹配",
  "graph.blockers": "{count} 个 Blocker",
  "graph.correlationEmpty": "暂无 IOC connection match",
  "graph.correlationBlockers": "Correlation Blockers",
  "graph.persistenceRequestFailed": "persistence analysis request failed",
  "graph.persistenceCommitFailed": "persistence analysis commit failed",
  "graph.persistenceFailed": "Persistence Analysis 失败",
  "graph.persistencePreview": "Persistence Analysis 预览",
  "graph.confirmedMatchesCount": "{count} 个 Confirmed Match",
  "graph.hypothesesCount": "{count} 个 Hypothesis",
  "graph.blockersCount": "{count} 个 Blocker",
  "graph.confirmedMatches": "Confirmed Matches",
  "graph.confirmedMatchesEmpty": "暂无 confirmed persistence match",
  "graph.hypotheses": "Hypotheses",
  "graph.hypothesesEmpty": "暂无 persistence hypothesis",
  "graph.blockersTitle": "Blockers",
  "graph.blockersEmpty": "暂无 Persistence Analysis blocker",
  "graph.evidenceSnapshot": "Evidence 快照",
  "graph.evidenceTableScrollLabel": "Evidence 表格，可横向滚动查看完整列",
  "graph.items": "{count} 项",
  "graph.commandHistory": "Command 历史",
  "graph.commands": "{count} 条 Command",
  "graph.commandEmpty": "当前案件暂无 Command 记录",
  "graph.traceabilityDrawer": "Traceability 检查器",
  "graph.traceabilityFailed": "Traceability 读取失败",
  "graph.traceabilityRequestFailed": "edge traceability request failed",
  "graph.traceabilityEmpty": "请选择 Graph edge 查看证据链",
  "graph.relatedCommands": "关联 Commands",
  "graph.relatedCommandsEmpty": "暂无关联 Command",
  "graph.relatedTasks": "关联 Tasks",
  "graph.relatedTasksEmpty": "暂无关联 Task",
  "graph.auditEvents": "Audit Events",
  "graph.auditEventsEmpty": "暂无关联 Audit",
  "graph.deterministicExplanation": "确定性说明",
  "graph.supportingEvidenceEmpty": "暂无 supporting Evidence",
  "graph.factListEmpty": "暂无 {title}",
  "graph.nodeEmpty": "当前案件暂无 Graph 节点",
  "graph.relatedEdges": "关联边",
  "graph.relatedEdgesEmpty": "暂无关联边",
  "graph.selectNode": "请选择 Graph 节点",
  "settings.title": "设置",
  "settings.subtitle":
    "检查运行环境、Active Case、MiniMax 配置状态与 Agent Loop 参数。",
  "settings.refresh": "刷新",
  "settings.loadFailed": "无法读取 Settings",
  "settings.requestFailed": "settings request failed",
  "settings.readinessRequestFailed": "system readiness request failed",
  "settings.retry": "重试",
  "settings.nonAdmin": "当前为普通权限",
  "settings.nonAdminDescription":
    "部分 Windows Quick Triage 和高权限 Command 能力可能受限，建议以管理员权限重启。",
  "settings.runtimeWarning": "Runtime Settings 警告",
  "settings.runtimeWarningInvalidJson":
    "runtime_settings.json 格式无效，已使用安全的 Active Case 回退状态。",
  "settings.runtimeWarningUnreadable":
    "runtime_settings.json 当前无法读取，已使用安全的 Active Case 回退状态。",
  "settings.runtimeWarningNonObject":
    "runtime_settings.json 必须是 JSON object，已使用安全的 Active Case 回退状态。",
  "settings.runtimeWarningNoCases":
    "当前 TRACEUSB_HOME/cases 下没有可读取的案件，因此尚未选择 Active Case。",
  "settings.runtimeWarningMissingActiveCase":
    "之前保存的 Active Case 在当前 TRACEUSB_HOME 中不可用，已选择可用案件作为回退。",
  "settings.runtimeWarningUnknown":
    "Runtime Settings 返回了未识别的受控警告，请刷新后再次检查。",
  "settings.activeCaseMissing": "Active Case 不在可用案件列表中",
  "settings.activeCaseMissingDescription":
    "请从 available_cases 中选择一个案件并保存，确保各页面共享同一个 case_id。",
  "settings.notSet": "未设置",
  "settings.selectActiveCase": "选择 Active Case",
  "settings.unnamedCase": "未命名案件",
  "settings.saveActiveCase": "保存 Active Case",
  "settings.activeCaseSaved": "Active Case 已保存",
  "settings.activeCaseSaveFailed": "保存 Active Case 失败",
  "settings.configured": "已配置",
  "settings.notConfigured": "未配置",
  "settings.secretBoundary": "仅显示配置状态，不显示密钥明文",
  "settings.casesDirectory": "Cases 目录",
  "settings.adminStatus": "管理员状态",
  "settings.admin": "管理员权限",
  "settings.standardUser": "普通权限",
  "settings.maxSteps": "Agent Loop 最大步数",
  "settings.recentCasesEmpty": "暂无 recent cases",
  "settings.activeCaseNotSet": "未设置 Active Case",
  "settings.exportAudit": "导出 Audit Log",
  "settings.auditExportSaved": "Audit Log Export 已保存",
  "settings.auditExportSuccess": "Audit Log 已导出，共 {count} 条事件",
  "settings.auditExportFailed": "导出 Audit Log 失败",
  "settings.handoffRequired": "请选择 Investigation Handoff ZIP",
  "settings.handoffRestoredSelectCase":
    "离线调查接力包已恢复，请显式选择 Active Case",
  "settings.handoffRestoreFailed": "恢复离线调查接力包失败",
  "settings.handoffRestoreConflict":
    "目标 Case ID 已存在；TraceUSB 已拒绝覆盖。请在没有同名案件的环境中恢复。",
  "settings.handoffRestoreInvalid":
    "接力包未通过格式或完整性校验，未恢复任何案件。",
  "settings.handoffRestoreLabel": "离线调查接力恢复",
  "settings.handoffOverwriteDenied": "完整性校验通过后才恢复；已有 Case ID 时拒绝覆盖",
  "settings.handoffBoundary":
    "只接受 TraceUSB same-version Handoff ZIP。包内可能包含完整客户原始数据；外部 AI 内容不会自动成为事实。",
  "settings.selectHandoff": "选择 Investigation Handoff ZIP",
  "settings.restoreHandoff": "恢复离线调查接力包",
  "settings.handoffRestored": "离线调查接力包已恢复",
  "settings.handoffVerifiedFiles": "已校验 {count} 个案件文件",
  "settings.handoffRewrittenPaths":
    "路径已重写：Case {cases}、Evidence {evidence}、Command {commands}",
  "settings.archiveRequired": "请选择 Case Archive ZIP",
  "settings.archiveRestoredSelectCase":
    "Case Archive 已恢复，请显式选择 Active Case",
  "settings.archiveRestoreFailed": "恢复 Case Archive 失败",
  "settings.archiveOverwriteDenied": "目标 case_id 已存在时会拒绝覆盖",
  "settings.archiveBoundary":
    "Restore 只恢复到当前 TRACEUSB_HOME/cases；恢复后请显式选择 Active Case。",
  "settings.selectArchive": "选择 Case Archive ZIP",
  "settings.restoreArchive": "恢复 Case Archive",
  "settings.archiveRestored": "Case Archive 已恢复",
  "settings.readinessFailed": "First-Run Readiness 读取失败",
  "settings.readinessEmpty": "暂无 readiness 数据",
  "settings.readinessTitle": "首次运行检查 / First-Run Readiness",
  "settings.activeCaseLabel": "当前案件 / Active Case",
  "settings.recentCasesLabel": "最近案件",
  "settings.auditLogExportLabel": "Audit Log 导出",
  "settings.readinessRuntimeKind": "Runtime 类型：{kind}",
  "settings.readinessPackageManifest": "Package Manifest：{status}",
  "settings.readinessConfigHygiene": "Config hygiene：{status}",
  "settings.readinessActionPolicy": "动作策略：{profile}",
  "settings.readinessManifestLabel": "Package Manifest",
  "settings.readinessManifestCounts":
    "{files} 个文件 · 缺失 {missing} · hash 不一致 {mismatch} · 非预期 {unexpected}",
  "settings.readinessConfigFilesLabel": "Config 文件",
  "settings.readinessPcapLabel": "PCAP 分析能力",
  "settings.readinessPcapHeader": "Header PCAP analysis：可用",
  "settings.readinessPcapDeep": "Deep protocol analysis：{status}",
  "settings.readinessPcapEngine":
    "TShark {version} · {files} files · {bytes} bytes",
  "settings.readinessPcapReadyTitle": "深度协议分析已就绪",
  "settings.readinessPcapReadyDescription":
    "Locked TShark Tool Pack 已通过完整性校验，可离线解析 DNS、TLS、HTTP、flow、ARP 与 ICMP。",
  "settings.readinessPcapMissingTitle": "深度协议分析 Pack 尚未准备",
  "settings.readinessPcapMissingDescription":
    "Header PCAP analysis 仍可使用。请从可信的 Wireshark 4.6.7 x64 安装目录在本机显式组装 Tool Pack；TraceUSB 不会静默联网下载。",
  "settings.readinessPcapInvalidTitle": "深度协议分析 Pack 完整性失败",
  "settings.readinessPcapInvalidDescription":
    "不要忽略错误或回退到系统 PATH。移除失效 Pack 后，从可信的 Wireshark 4.6.7 x64 目录重新准备。",
  "settings.readinessPcapUnsupportedTitle": "当前平台不支持深度协议分析 Pack",
  "settings.readinessPcapUnsupportedDescription":
    "TShark Tool Pack v1 仅支持 Windows x64；Header PCAP analysis 仍可使用。",
  "settings.readinessPcapPrepareLabel": "本地准备命令",
  "settings.readinessPcapReason": "Reason code：{reason}",
  "settings.readinessRegistryLabel": "离线 Registry Hive 分析",
  "settings.readinessRegistryStatus": "Registry Hive analysis：{status}",
  "settings.readinessRegistryEngine":
    "python-registry {commit} · {files} files · {bytes} bytes",
  "settings.readinessRegistryOffline": "离线 · 不联网",
  "settings.readinessRegistryNoRecovery": "未应用 LOG1 / LOG2",
  "settings.readinessRegistryReadyTitle": "Registry Hive Tool Pack 已就绪",
  "settings.readinessRegistryReadyDescription":
    "固定 Apache-2.0 python-registry source closure 已通过完整性校验，可对 primary Hive 执行 bounded read-only key/value 分析。",
  "settings.readinessRegistryMissingTitle": "Registry Hive Tool Pack 尚未准备",
  "settings.readinessRegistryMissingDescription":
    "TraceUSB 不会使用 site-packages 或静默联网下载。请从固定 commit 的 python-registry 仓库显式组装 Tool Pack。",
  "settings.readinessRegistryInvalidTitle": "Registry Hive Tool Pack 完整性失败",
  "settings.readinessRegistryInvalidDescription":
    "不要回退到系统 Python package。移除失效 Pack 后，从固定 commit 的干净仓库重新准备。",
  "settings.readinessRegistryUnsupportedTitle":
    "当前平台不支持 Registry Hive Tool Pack",
  "settings.readinessRegistryUnsupportedDescription":
    "Registry Hive Tool Pack v1 仅支持 Windows x64 isolated process boundary。",
  "settings.readinessRegistryPrepareLabel": "本地准备命令",
  "settings.readinessRegistryReason": "Reason code：{reason}",
  "settings.readinessYaraXLabel": "离线 YARA-X 样本扫描",
  "settings.readinessYaraXStatus": "YARA-X scan：{status}",
  "settings.readinessYaraXEngine":
    "YARA-X {version} · {commit} · {files} files · {bytes} bytes",
  "settings.readinessYaraXOffline": "离线 · 不联网",
  "settings.readinessYaraXUnsigned": "上游 binary 未签名",
  "settings.readinessYaraXSourceOnly": "首次公开发布不携带 binary",
  "settings.readinessYaraXReadyTitle": "YARA-X Tool Pack 已就绪",
  "settings.readinessYaraXReadyDescription":
    "固定 YARA-X v1.19.0 Pack 已通过完整性校验，可对 current-Case file_sample 与显式 yara_ruleset Evidence 执行 bounded 静态规则扫描。",
  "settings.readinessYaraXMissingTitle": "YARA-X Tool Pack 尚未准备",
  "settings.readinessYaraXMissingDescription":
    "TraceUSB 不会使用系统 PATH 或静默替换版本。请显式运行固定准备脚本；脚本可下载官方固定资产，或使用已校验的离线 archive 与 license。",
  "settings.readinessYaraXInvalidTitle": "YARA-X Tool Pack 完整性失败",
  "settings.readinessYaraXInvalidDescription":
    "不要忽略错误或回退到其他 YARA binary。移除失效 Pack 后，使用固定脚本和官方 v1.19.0 资产重新准备。",
  "settings.readinessYaraXUnsupportedTitle":
    "当前平台不支持 YARA-X Tool Pack",
  "settings.readinessYaraXUnsupportedDescription":
    "YARA-X scan v1 仅支持 Windows x64 isolated process boundary。",
  "settings.readinessYaraXPrepareLabel": "本地准备命令",
  "settings.readinessYaraXReason": "Reason code：{reason}",
  "settings.readinessYaraXLicenseBoundary":
    "上游 yr.exe 没有 Authenticode 签名，transitive dependency license review 尚未完成，因此只允许本地 prototype Pack；不属于 public Windows binary。",
  "settings.readinessChecklistLabel": "检查项",
  "settings.readinessGuidanceLabel": "操作员指引",
  "settings.readinessRealSsdChecklist":
    "真实 SSD 检查清单：docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md",
  "settings.readiness.check.manifest": "Package Manifest 已校验",
  "settings.readiness.check.runtime": "已使用 embedded runtime",
  "settings.readiness.check.home": "TRACEUSB_HOME 已解析",
  "settings.readiness.check.cases": "Cases 位于 TRACEUSB_HOME 下",
  "settings.readiness.check.config": "Config hygiene",
  "settings.readiness.check.minimax": "MiniMax 仅显示布尔状态",
  "settings.readiness.check.admin": "管理员状态已复核",
  "settings.readiness.guidance.manifestTitle": "Package Manifest",
  "settings.readiness.guidance.runtimeTitle": "Embedded runtime",
  "settings.readiness.guidance.configTitle": "Config hygiene",
  "settings.readiness.guidance.minimaxTitle": "MiniMax 配置",
  "settings.readiness.guidance.adminTitle": "管理员权限",
  "settings.readiness.guidance.ssdTitle": "真实 SSD 接力证据",
  "settings.readiness.guidance.workflowTitle": "下一步操作员流程",
  "settings.readiness.guidance.manifestPass":
    "Package Manifest 已通过校验；请保存 Settings readiness 截图或 API 输出。",
  "settings.readiness.guidance.manifestWarning":
    "重新复制 release 目录或重新生成发布包，再运行 package manifest verification。",
  "settings.readiness.guidance.runtimePass":
    "已识别 embedded Python runtime，可继续 release handoff 检查。",
  "settings.readiness.guidance.runtimeWarning":
    "不要把开发 Python 或 venv 当作跨主机 release evidence；请使用 embedded runtime 发布包。",
  "settings.readiness.guidance.configPass":
    "Config hygiene 正常；API 只返回文件名和配置状态。",
  "settings.readiness.guidance.configWarning":
    "检查 config 目录，只保留 local env example、local env 或 runtime settings。",
  "settings.readiness.guidance.minimaxPass":
    "MiniMax 已配置；需要云端 AI 的 Recommendations 或 Direct Command Loop 可以继续。",
  "settings.readiness.guidance.minimaxWarning":
    "本地确定性功能可继续；需要云端 AI 前先配置 MiniMax system variable 或便携 local env。",
  "settings.readiness.guidance.adminPass":
    "管理员权限已确认，可执行需要高权限的 Windows triage。",
  "settings.readiness.guidance.adminWarning":
    "普通权限不阻断使用；需要高权限取证或主机命令时，以管理员方式重启 TraceUSB。",
  "settings.readiness.guidance.ssdAction":
    "真实 SSD / 跨主机 handoff 仍需按操作员检查清单保存 verify_release_on_media.ps1 输出。",
  "settings.readiness.guidance.workflowAction":
    "完成 First-Run Readiness 后，进入调查笔记查看 Operator Workflow Checklist，再创建或选择 Active Case 并导入 Evidence。",
  "settings.manifestVerified": "verified",
  "settings.noKeyLeak": "无密钥泄漏：仅布尔状态",
  "settings.none": "无",
  "notebook.error.caseRequired": "请输入 case_id",
  "notebook.subtitle":
    "案件级只读聚合：Current State、Evidence、Timeline、AI Context 与 Task Drafts。",
  "notebook.refresh": "刷新 Notebook",
  "notebook.boundaryTitle": "只读案件聚合面",
  "notebook.boundaryDescription":
    "Notebook 只读取既有 case.db、Timeline 与 AI Context；不调用 LLM，不自动写入 Graph、Task 或 confirmed fact。",
  "notebook.loadFailed": "无法读取 Investigation Notebook",
  "notebook.empty": "暂无 Notebook，请先选择或导入 Case。",
  "notebook.requestPackSaved": "Customer Request Pack 已生成",
  "notebook.requestPackFailed": "Customer Request Pack 生成失败",
  "notebook.recoveryIdsRequired": "请填写 Task ID 与 Evidence ID",
  "notebook.recoverySaved": "Blocker Recovery Link 已保存",
  "notebook.recoveryFailed": "Blocker Recovery Link 保存失败",
  "notebook.webLogCommitted": "Web Log Analysis Artifact 已写入",
  "notebook.webLogPreviewed": "Web Log Analysis Preview 已完成",
  "notebook.webLogFailed": "Web Log Analysis 执行失败",
  "notebook.linuxCommitted": "Linux Triage Artifact 已写入",
  "notebook.linuxPreviewed": "Linux Triage Preview 已完成",
  "notebook.linuxFailed": "Linux Triage 执行失败",
  "notebook.bundleListFailed": "Evidence Bundle 历史加载失败",
  "notebook.bundleExported": "Case Evidence Bundle 已导出",
  "notebook.bundleExportFailed": "Case Evidence Bundle 导出失败",
  "notebook.archiveListFailed": "Case Archive 历史加载失败",
  "notebook.archiveExported": "Case Archive 已导出",
  "notebook.archiveExportFailed": "Case Archive 导出失败",
  "notebook.reviewGenerated": "Investigation Review 已生成",
  "notebook.reviewFailed": "Investigation Review 生成失败",
  "notebook.reportGenerated": "Final Report Draft 已生成",
  "notebook.reportFailed": "Final Report Draft 生成失败",
  "notebook.evidencePackQueryRequired": "请输入 Evidence Pack query",
  "notebook.evidencePackRetrieved": "Evidence Pack 检索完成",
  "notebook.evidencePackFailed": "Evidence Pack 检索失败",
  "notebook.customerUnknown": "未填写客户名称",
  "notebook.evidencePackTitle": "本地 RAG / Evidence Pack",
  "notebook.evidencePackBoundaryTitle": "Evidence Pack 查询",
  "notebook.evidencePackBoundaryDescription":
    "Deterministic lexical retrieval 只读检索当前 Case artifacts；不调用 LLM、不执行命令、不写入 Graph、Task 或 confirmed fact。",
  "notebook.evidencePackPlaceholder":
    "Evidence Pack query，例如 203.0.113.23 NAT downstream host",
  "notebook.evidencePackRetrieve": "检索 Evidence Pack",
  "notebook.evidencePackResultsEmpty": "暂无 Evidence Pack result",
  "notebook.evidencePackEmpty": "尚未检索 Evidence Pack",
  "notebook.bundleTitle": "案件证据包 / Case Evidence Bundle",
  "notebook.bundleBoundaryTitle": "案件内确定性导出",
  "notebook.bundleBoundaryDescription":
    "Bundle 只聚合当前 Case artifacts；不调用 LLM、不执行命令、不写入 Graph、Task、Command 或 confirmed fact。Raw Evidence 默认使用 manifest_only，避免产生过大包体。",
  "notebook.bundleExport": "导出案件证据包",
  "notebook.bundleWarnings": "证据包警告",
  "notebook.bundleHistory": "Evidence Bundle 历史",
  "notebook.refreshAction": "刷新",
  "notebook.bundleStatus": "Bundle 状态：{status}",
  "notebook.previewManifestJson": "预览 manifest.json",
  "notebook.previewManifestMd": "预览 manifest.md",
  "notebook.downloadManifestJson": "下载 manifest.json",
  "notebook.downloadManifestMd": "下载 manifest.md",
  "notebook.downloadZip": "下载 ZIP",
  "notebook.bundleHistoryEmpty": "暂无 Evidence Bundle 历史",
  "notebook.archiveTitle": "案件归档与恢复 / Case Archive",
  "notebook.archiveBoundaryTitle": "完整案件工作区归档",
  "notebook.archiveBoundaryDescription":
    "用于换机、交接和恢复；不调用 LLM、不执行命令、不写入 Graph、Task 或 confirmed fact。",
  "notebook.archiveExport": "导出 Case Archive",
  "notebook.archiveEmpty": "尚未导出 Case Archive",
  "notebook.archiveHistory": "Case Archive 历史",
  "notebook.archiveStatus": "Archive 状态：{status}",
  "notebook.archiveHistoryEmpty": "暂无 Case Archive 历史",
  "notebook.reviewTitle": "调查复盘 / Investigation Review",
  "notebook.reviewBoundaryTitle": "确定性调查链复盘",
  "notebook.reviewBoundaryDescription":
    "生成调查复盘 artifact；confirmed facts 与 hypotheses / not confirmed 分区展示；不渲染图片、不调用 LLM、不执行命令。",
  "notebook.reviewGenerate": "生成调查复盘",
  "notebook.reviewRenderingBoundary":
    "Review data 是 report / graph image 的前置数据；v1 不执行 browser capture 或 graph image rendering。",
  "notebook.reviewWarnings": "Investigation Review 警告",
  "notebook.reportTitle": "最终报告草稿 / Final Report Draft",
  "notebook.reportDraftTag": "DRAFT - 待人工复核",
  "notebook.reportBoundaryTitle": "Confirmed Facts 必须引用 Evidence ID",
  "notebook.reportBoundaryDescription":
    "Deterministic report export；不渲染图片、不调用 LLM、不写入 Graph、Task 或 Command。",
  "notebook.reportTemplate": "报告模板 / Report Template",
  "notebook.generateMarkdown": "生成 Markdown",
  "notebook.generateDocx": "生成 DOCX",
  "notebook.generatePdf": "生成 PDF",
  "notebook.reportEmpty": "尚未生成 Final Report Draft",
  "notebook.requestPackTitle": "客户资料请求包 / Customer Request Pack",
  "notebook.requestPackBoundaryTitle": "Request Pack 属于 advisory",
  "notebook.requestPackBoundaryDescription":
    "用于向客户索取缺失资料，不写入 Graph、Task 或 confirmed fact。客户回复后，请通过 Log Import、Browser Upload 或 Paste 导入为 Evidence。",
  "notebook.requestPackGenerate": "生成客户询问清单",
  "notebook.recoveryTitle": "阻塞恢复 / Blocker Recovery",
  "notebook.recoveryBoundaryTitle": "客户回复必须先导入为 Evidence",
  "notebook.recoveryBoundaryDescription":
    "Blocker Recovery Link 属于 advisory，不会自动恢复 Task，也不会写入 confirmed fact。请通过既有 Task transition 恢复任务。",
  "notebook.recoveryTaskPlaceholder": "Task ID，例如 TASK-...",
  "notebook.recoveryEvidencePlaceholder": "Reply Evidence ID，例如 EV-...",
  "notebook.recoveryLink": "关联回复 Evidence",
  "notebook.webLogTitle": "Web 日志分析 / Web Log Analysis",
  "notebook.webLogBoundaryTitle": "Web Log Analysis findings 属于 advisory",
  "notebook.webLogBoundaryDescription":
    "解析已导入的 web_log / auth_log Evidence，并展示 web_auth_candidate_path hypothesis；不调用 LLM、不执行命令、不写入 Graph、Task 或 confirmed fact。",
  "notebook.webLogPreview": "运行 Web Log Analysis Preview",
  "notebook.webLogCommit": "写入 Web Log Analysis Artifact",
  "notebook.findingEmpty": "暂无 finding",
  "notebook.correlationEmpty": "暂无 correlation",
  "notebook.webLogEmpty": "尚未运行 Web Log Analysis",
  "notebook.linuxTitle": "Linux 快速研判 / Quick Triage",
  "notebook.linuxBoundaryTitle": "Linux Quick Triage 是离线解析器",
  "notebook.linuxBoundaryDescription":
    "只解析已导入的 linux_processes、linux_network、linux_cron、linux_systemd 与 auth_log Evidence；不使用 SSH、不执行命令、不调用 LLM、不写入 Graph、Task 或 confirmed fact。",
  "notebook.linuxPreview": "运行 Linux Triage Preview",
  "notebook.linuxCommit": "写入 Linux Triage Artifact",
  "notebook.linuxWarnings": "Linux Triage 警告",
  "notebook.linuxFindingEmpty": "暂无 Linux finding",
  "notebook.linuxHypothesisEmpty": "暂无 Linux hypothesis",
  "notebook.linuxEmpty": "尚未运行 Linux Quick Triage",
  "notebook.guidanceTitle": "调查流程建议 / Workflow Guidance",
  "notebook.guidanceBoundaryTitle": "确定性下一步建议",
  "notebook.guidanceBoundaryDescription":
    "只读聚合当前 Case、Task、Evidence、AI Context 与 artifacts；不调用 LLM、不执行命令、不写入 case.db。",
  "notebook.requiredInputs": "所需输入 / Required Inputs",
  "notebook.guidanceEmpty": "暂无 Workflow Guidance action",
  "notebook.checklistTitle": "操作员流程清单 / Operator Workflow Checklist",
  "notebook.checklistBoundaryTitle": "端到端操作员工作阶段",
  "notebook.checklistBoundaryDescription":
    "只读显示 done、active、pending 与 manual_check；不调用 readiness endpoint、不调用 LLM、不写入 case.db。",
  "notebook.checklistEmpty": "暂无 Operator Workflow Checklist stage",
  "notebook.openWorkbench": "打开工作台：{label}",
  "notebook.phase.empty": "等待 Evidence 输入",
  "notebook.phase.evidenceReview": "Evidence 复核",
  "notebook.phase.activeInvestigation": "调查进行中",
  "notebook.phase.blocked": "已阻塞 / 等待客户",
  "notebook.guidance.summary":
    "当前状态：{evidence} 条 Evidence、{tasks} 个 Task、{commands} 条 Command、{blockers} 个 blocker、{ready} 个可推进 Task、{context} 个 recent AI Context。",
  "notebook.guidance.initialEvidenceInput":
    "通报 IOC、客户日志、主机采集结果或 synthetic scenario",
  "notebook.guidance.blockerRequest.title":
    "生成 Customer Request Pack 并等待客户补充 Evidence",
  "notebook.guidance.blockerRequest.reason":
    "当前有 {count} 个 blocker，需要明确客户应补充的日志、授权或设备信息。",
  "notebook.guidance.readyTasks.title": "继续推进 ready / in_progress Task",
  "notebook.guidance.readyTasks.reason":
    "仍有 {count} 个可执行 Task，可与 blocker 补资料并行推进。",
  "notebook.guidance.recentContext.title": "复核最近 AI Context 的 advisory next_steps",
  "notebook.guidance.recentContext.reason":
    "最近 Agent Loop 已保存 context，可用于恢复调查思路，但不能直接作为 confirmed fact。",
  "notebook.guidance.evidenceReview.title":
    "复核 Evidence、Timeline 与 Traceability 后决定下一步",
  "notebook.guidance.evidenceReview.reason":
    "当前已有 Evidence，但没有 ready Task 或 blocker；应先确认是否需要补建 Task。",
  "notebook.guidance.importEvidence.title":
    "导入通报、日志或内置 synthetic scenario",
  "notebook.guidance.importEvidence.reason":
    "当前 Case 尚无 Evidence；需要先建立可追溯输入，再推进分析。",
  "notebook.guidance.reviewArchive.title":
    "生成 Investigation Review 或 Case Archive 前做人工复核",
  "notebook.guidance.reviewArchive.reason":
    "当前没有明显 ready Task 或 blocker；可复核 evidence-gated 结论后进入报告或归档。",
  "notebook.guidance.commandReview.title":
    "复核最近 Command stdout / stderr artifact",
  "notebook.guidance.commandReview.reason":
    "已有 {count} 条 Command 记录但没有最近 AI Context；应先回看原始输出和 Evidence ID。",
  "notebook.checklist.summary":
    "流程状态：{done} 项完成、{active} 项进行中、{pending} 项待办、{manual} 项需人工检查。所有条目均为 advisory / not confirmed。",
  "notebook.checklist.status.done": "完成",
  "notebook.checklist.status.active": "进行中",
  "notebook.checklist.status.pending": "待办",
  "notebook.checklist.status.manualCheck": "人工检查",
  "notebook.checklist.manualCheck": "需人工检查",
  "notebook.checklist.advisory": "advisory",
  "notebook.checklist.notAdvisory": "not advisory",
  "notebook.checklist.confirmed": "confirmed",
  "notebook.checklist.notConfirmed": "not confirmed",
  "notebook.checklist.target.settings": "设置",
  "notebook.checklist.target.dashboard": "案件概览",
  "notebook.checklist.target.logImport": "证据导入",
  "notebook.checklist.target.graph": "调查图谱",
  "notebook.checklist.target.command": "命令中心",
  "notebook.checklist.target.notebook": "调查笔记",
  "notebook.checklist.stage.readiness.label": "首次运行检查",
  "notebook.checklist.stage.readiness.reason":
    "Readiness 是系统级检查；Notebook 不会调用 readiness endpoint，必须由操作员在设置中确认运行时、manifest、路径、MiniMax 配置状态和管理员权限。",
  "notebook.checklist.stage.readiness.next":
    "打开设置中的 First-Run Readiness，并保存真实介质或目标主机验证输出。",
  "notebook.checklist.stage.caseStarted.label": "案件已建立",
  "notebook.checklist.stage.caseStarted.reason": "当前 Notebook 已绑定 Case {caseId}。",
  "notebook.checklist.stage.caseStarted.next":
    "继续核对 Active Case、客户名称和案件目录是否符合现场上下文。",
  "notebook.checklist.stage.evidenceIntake.label": "Evidence 接入",
  "notebook.checklist.stage.evidenceIntake.reasonReady":
    "当前已有 {count} 条 Evidence。",
  "notebook.checklist.stage.evidenceIntake.reasonEmpty":
    "当前 Case 还没有 Evidence，调查链路缺少可追溯输入。",
  "notebook.checklist.stage.evidenceIntake.nextReview":
    "复核 Evidence ID、SHA256、source_type 与 raw artifact，必要时执行 Field Mapping。",
  "notebook.checklist.stage.evidenceIntake.nextImport":
    "使用 Evidence Import、Browser Upload 或 ZIP Bundle Import 导入客户日志和通报资料。",
  "notebook.checklist.stage.analysis.label": "分析与 Traceability",
  "notebook.checklist.stage.analysis.reasonDone":
    "Graph 或 analysis audit 已存在，可通过 Traceability 回看 Evidence ID。",
  "notebook.checklist.stage.analysis.reasonActive":
    "已有 Evidence，但尚未看到 Graph 或 analysis audit；请选择与 source_type 匹配的确定性分析器。",
  "notebook.checklist.stage.analysis.reasonPending": "等待 Evidence 导入后再推进分析。",
  "notebook.checklist.stage.analysis.nextReview":
    "在 Traceability Drawer 复核 confirmed fact 是否 Evidence-backed。",
  "notebook.checklist.stage.analysis.nextRun":
    "选择与 Evidence source_type 匹配的 deterministic analysis preview。",
  "notebook.checklist.stage.taskControl.label": "Task / Blocker 控制",
  "notebook.checklist.stage.taskControl.reasonBoth":
    "当前有 {blockers} 个 blocker，同时还有 {ready} 个 ready / in_progress Task。",
  "notebook.checklist.stage.taskControl.reasonBlocked":
    "当前有 {count} 个 blocker，需要客户资料、授权或人工判断。",
  "notebook.checklist.stage.taskControl.reasonReady":
    "当前有 {count} 个 ready / in_progress Task 可继续推进。",
  "notebook.checklist.stage.taskControl.reasonDone":
    "Task 已存在，当前没有 top recommended blocker 或 ready work。",
  "notebook.checklist.stage.taskControl.reasonEmpty":
    "尚未看到 Task；可从 Evidence、AI Context 或人工判断显式创建。",
  "notebook.checklist.stage.taskControl.nextBlocked":
    "并行推进 ready Task，同时为 blocker 生成客户询问清单或补充授权。",
  "notebook.checklist.stage.taskControl.nextReady":
    "继续执行 ready / in_progress Task，并保持 Evidence ID traceability。",
  "notebook.checklist.stage.taskControl.nextIdle":
    "如发现新线索，显式创建 Task；不要把 advisory 自动升级为 confirmed fact。",
  "notebook.checklist.stage.customerRequest.label": "客户资料请求 / Blocker 恢复",
  "notebook.checklist.stage.customerRequest.reasonWaiting":
    "存在 blocker，且 Customer Request Pack 已保存；等待或导入客户回复 Evidence。",
  "notebook.checklist.stage.customerRequest.reasonBlocked":
    "存在 blocker，但尚未看到 Customer Request Pack audit。",
  "notebook.checklist.stage.customerRequest.reasonRecovered":
    "已有 Blocker Recovery Link audit，且当前没有 blocker。",
  "notebook.checklist.stage.customerRequest.reasonIdle":
    "当前没有 blocker 或客户补充资料流程。",
  "notebook.checklist.stage.customerRequest.nextBlocked":
    "生成或复核 Customer Request Pack；客户回复必须先作为 Evidence 导入，再显式关联 blocker。",
  "notebook.checklist.stage.customerRequest.nextIdle":
    "如后续出现 waiting_customer / blocked Task，再按 Request Pack → Evidence → Recovery Link 处理。",
  "notebook.checklist.stage.aiContext.label": "AI Context / Command 复核",
  "notebook.checklist.stage.aiContext.reasonContext":
    "最近 AI Context {contextId} 已保存；next_steps 仍是 advisory / not confirmed。",
  "notebook.checklist.stage.aiContext.reasonCommands":
    "已有 {count} 条 recent Command，需要复核 stdout / stderr artifact。",
  "notebook.checklist.stage.aiContext.reasonEmpty":
    "尚未看到 recent AI Context 或 Command。",
  "notebook.checklist.stage.aiContext.nextReview":
    "复核 AI rationale、next_steps 和 Evidence refs，必要时显式创建 Task。",
  "notebook.checklist.stage.aiContext.nextCollect":
    "如需主机活体信息，在 Command Center 执行 AI Direct Command 并保存上下文。",
  "notebook.checklist.stage.review.label": "调查复核",
  "notebook.checklist.stage.review.reasonDone": "Investigation Review artifact 已保存。",
  "notebook.checklist.stage.review.reasonPending":
    "Review Export 尚未保存；它用于内部复盘，不是最终客户正式报告。",
  "notebook.checklist.stage.review.nextDone":
    "检查 review trace path、confirmed facts 与 hypotheses 边界。",
  "notebook.checklist.stage.review.nextCreate":
    "在 Notebook 生成 Investigation Review Export，用于人工复核。",
  "notebook.checklist.stage.finalReport.label": "最终报告草稿",
  "notebook.checklist.stage.finalReport.reasonDone":
    "Final Report Draft / DOCX / PDF audit 已存在。",
  "notebook.checklist.stage.finalReport.reasonPending":
    "最终报告草稿尚未生成；应在 review 后生成并人工复核。",
  "notebook.checklist.stage.finalReport.nextDone":
    "复核 DRAFT 标记、Evidence ID 引用、SHA256 与输出路径。",
  "notebook.checklist.stage.finalReport.nextCreate":
    "选择 full / brief deterministic template 生成 Final Report Draft。",
  "notebook.checklist.stage.archive.label": "归档 / 接力",
  "notebook.checklist.stage.archive.reasonDone":
    "Case Archive 已导出，可查看 manifest 和 ZIP 下载。",
  "notebook.checklist.stage.archive.reasonActive":
    "已有 Evidence Bundle 或最终报告，可继续生成 Case Archive。",
  "notebook.checklist.stage.archive.reasonPending":
    "等待 review / report 后再进行归档接力。",
  "notebook.checklist.stage.archive.nextDone":
    "按操作员接力文档在真实 SSD 或目标 Windows 主机保存验证输出。",
  "notebook.checklist.stage.archive.nextCreate":
    "生成 Case Archive，并确认 restore 仍只进入当前 TRACEUSB_HOME/cases。",
  "notebook.currentState": "当前调查状态 / Current State",
  "notebook.nextTasks": "{count} 个后续 Task",
  "notebook.blockerEmpty": "当前没有 blocker",
  "notebook.readyTaskEmpty": "暂无 ready / in_progress Task",
  "notebook.recentAiContext": "最近 AI Context",
  "notebook.aiContextBoundaryTitle": "AI rationale / next_steps 属于 advisory",
  "notebook.aiContextBoundaryDescription":
    "Confirmed facts 必须回到 Evidence ID、Command record 与 Traceability。",
  "notebook.aiContextEmpty": "暂无 AI Context",
  "notebook.timelineTitle": "时间线要点 / Timeline Highlights",
  "notebook.timelineEmpty": "暂无 Timeline highlights",
  "notebook.taskCreated": "Task 已创建",
  "notebook.taskCreateFailed": "Task 创建失败",
  "notebook.taskDraftsTitle": "建议 Task 草稿 / Advisory Task Drafts",
  "notebook.taskDraftBoundaryTitle": "仅在点击后创建 Task",
  "notebook.taskDraftBoundaryDescription":
    "requires_explicit_create=true；draft 不会自动写入 case.db。",
  "notebook.taskDraftEmpty": "暂无 Advisory Task Draft",
  "notebook.taskCreate": "创建 Task",
  "notebook.evidenceAndCommands": "Evidence 与 Commands",
  "notebook.recentEvidenceEmpty": "暂无 recent Evidence",
  "notebook.openRawEvidence": "打开原始 Evidence",
  "notebook.recentCommands": "最近 Commands",
  "notebook.recentCommandEmpty": "暂无 recent Command",
  "notebook.openStdout": "打开 stdout",
  "notebook.openStderr": "打开 stderr",
  "command.title": "命令中心 / Command Center",
  "command.subtitle":
    "AI Direct Command 执行工作台；命令输出由后端完整保存为 Evidence。",
  "command.runTitle": "运行 Windows Command",
  "command.validation.caseRequired": "请输入 case_id",
  "command.validation.commandIdRequired": "请输入 command_id",
  "command.validation.timeoutRequired": "请输入 timeout",
  "command.validation.commandTextRequired": "请输入 command_text",
  "command.validation.objectiveRequired": "请输入 Agent Loop 目标",
  "command.validation.maxStepsRequired": "请输入 max_steps",
  "command.policyTitle": "Commercial 5A 策略上下文",
  "command.policyDescription":
    "prototype_full_access 下这些字段可留空；commercial_5a 的高风险动作必须填写 target、purpose，并至少引用一个当前 Case Evidence ID 或 Task ID。批准后只能人工提交一次 exact retry。",
  "command.targetPlaceholder": "例如 Synthetic PID 4242 / HOST-A",
  "command.purposePlaceholder": "说明此动作的调查目的",
  "command.evidenceIdsPlaceholder": "EV-...，逗号或换行分隔",
  "command.taskIdsPlaceholder": "TASK-...，逗号或换行分隔",
  "command.approvalIdLabel": "policy_approval_id（仅 exact retry）",
  "command.execute": "执行 Command",
  "command.reset": "重置",
  "command.running": "Command 执行中",
  "command.runningDescription":
    "后端正在执行命令并写入 stdout、stderr 与 evidence 原文文件。",
  "command.approvalRequired": "需要 High-risk Action Approval；Command 未执行",
  "command.approvalInstructions":
    "请到 AI Investigation Console 的 High-risk action approvals 区域审核。批准不会自动执行；之后将同一 approval ID 填入表单，并人工提交完全相同的命令、target、purpose、timeout、cwd 与 Evidence/Task refs。",
  "command.viewApprovals": "查看审批区",
  "command.failed": "Command 执行失败",
  "command.emptyTitle": "等待执行结果",
  "command.emptyDescription":
    "提交后将显示 exit_code、evidence_id、output_sha256，以及 stdout、stderr 与 evidence 的相对路径和绝对路径。",
  "command.quickTriageBoundaryTitle": "一键主机快速采集",
  "command.quickTriageBoundaryDescription":
    "顺序采集 Host、Network、Process、Service、Startup、Scheduled Task 与 Security Log 摘要；单步失败不会中断整个 Playbook。",
  "command.quickTriageRun": "运行 Quick Triage",
  "command.minimaxMissing": "MiniMax 未配置",
  "command.minimaxMissingDescription":
    "请先在 Settings 确认 MiniMax 配置状态，再启动 AI Direct Command Loop。",
  "command.loopDefaultObjective":
    "对 WIN-FIN-023 执行 Windows Persistence Triage，检查网络连接、可疑进程、启动项和计划任务。",
  "command.useEvidencePack": "使用 Evidence Pack context",
  "command.evidencePackQueryPlaceholder":
    "可留空使用 objective；例如 203.0.113.23 NAT downstream host",
  "command.loopStart": "启动 Agent Loop",
  "command.quickTriageRunning": "Windows Quick Triage 执行中",
  "command.quickTriageRunningDescription":
    "后端正在逐条执行 Playbook 命令；stdout 与 stderr 会完整落盘为 Evidence。",
  "command.quickTriageFailed": "Windows Quick Triage 启动失败",
  "command.quickTriageEmptyTitle": "等待 Quick Triage",
  "command.quickTriageEmptyDescription":
    "运行后会展示每个采集 step 的 Command、exit_code、Evidence ID、manifest Evidence 与 Progress Note。",
  "command.loopRunning": "AI Direct Command Loop 执行中",
  "command.loopRunningDescription":
    "后端正在调用 MiniMax、执行命令并把每一步输出写入 Evidence。",
  "command.loopFailed": "AI Direct Command Loop 启动失败",
  "command.loopEmptyTitle": "等待 Agent Loop",
  "command.loopEmptyDescription":
    "提交 objective 后，这里会展示每一步 command、exit_code、Evidence ID、stdout / stderr snippet 与 Progress Note。",
  "command.summaryEmpty": "暂无 summary",
  "command.parseErrorDescription":
    "MiniMax 返回内容未满足 Agent Loop JSON 格式。请调整 objective 后重新启动。",
  "command.maxStepsReached": "已达到 max steps",
  "command.maxStepsDescription":
    "请先 review 已落盘 Evidence 与 Command 输出，再决定是否启动新的 Agent Loop。",
  "command.contextWorkbench": "Context / Review 工作台",
  "command.contextBoundaryDescription":
    "AI rationale / next_steps 属于 advisory，不是 confirmed fact；confirmed facts 必须回到 Evidence ID 与 Command record。",
  "command.contextListWarning": "AI context 列表警告",
  "command.recentContexts": "最近 Agent Loop Contexts",
  "command.evidenceIdsEmpty": "暂无 Evidence ID",
  "command.evidencePackContext": "Evidence Pack context",
  "command.evidencePackContextDescription":
    "Evidence Pack refs 属于 advisory / not confirmed；它们只用于 Agent Loop prompt context，不会自动写入 Graph、Task 或 confirmed fact。",
  "command.nextStepsBoundary":
    "next_steps advisory：仅作为继续调查建议，不是 confirmed fact。",
  "command.openStdout": "打开 stdout",
  "command.openStderr": "打开 stderr",
  "command.openEvidenceJson": "打开 evidence JSON",
  "command.outputTitle": "Command 执行结果",
  "command.openCommandEvidence": "打开 Command Evidence",
  "command.outputBoundary":
    "stdout 与 stderr 原文已完整落盘；当前 UI 展示摘要元数据与文件路径入口。",
  "artifact.title": "Artifact 查看器",
  "artifact.noneSelected": "尚未选择 Artifact",
  "artifact.noneSelectedDescription":
    "请先选择 Evidence 或 Command 输出，再打开 Artifact Viewer。",
  "artifact.open": "打开 Artifact",
  "artifact.failed": "Artifact Viewer 读取失败",
  "artifact.empty": "点击“打开 Artifact”读取当前 case-local artifact。",
  "artifact.copyRelPath": "复制相对路径",
  "artifact.warnings": "Artifact 警告",
  "artifact.binary": "Binary artifact",
  "artifact.binaryDescription":
    "该 artifact 被识别为 binary；v1 只展示 metadata，请通过文件路径或导出包查看原文件。",
  "artifact.loadNext": "加载下一段",
  "dashboard.caseRequired": "请输入 case_id",
  "dashboard.title": "案件概览",
  "dashboard.subtitle":
    "从持久化 case.db 读取 Case Status、Task Board、Evidence、Command 和 blockers。",
  "dashboard.refresh": "刷新 Case",
  "dashboard.boundary":
    "本页只读聚合已落盘案件状态，不增加命令限制、审批阻断或默认脱敏。",
  "dashboard.loadFailed": "无法读取 Case Status",
  "dashboard.empty":
    "暂无 Case Status，请先导入样例或输入可读取的 case_id。",
  "dashboard.count.evidence": "条",
  "dashboard.count.tasks": "项",
  "dashboard.count.commands": "次",
  "dashboard.count.ioc": "个",
  "dashboard.note.evidence": "已落盘 Evidence 数量",
  "dashboard.note.tasks": "Task 状态机中的任务",
  "dashboard.note.commands": "AI Direct Command / Playbook 命令",
  "dashboard.note.ioc": "Graph 中的 ClueNode",
  "dashboard.customerMissing": "未填写客户名称",
  "dashboard.readyEmpty": "暂无 ready Task",
  "dashboard.blockerEmpty": "当前没有 blocker",
  "dashboard.taskEmpty": "暂无任务",
  "dashboard.evidenceEmpty": "暂无 Evidence",
  "dashboard.commandEmpty": "暂无 Command",
  "dashboard.timelineDescription":
    "Record-level Timeline：Evidence、Command、Audit 按 UTC 时间排序。",
  "dashboard.timelineRefresh": "刷新 Timeline",
  "dashboard.timelineFailed": "无法读取 Timeline",
  "dashboard.timelineEmpty": "暂无 Timeline events",
  "dashboard.taskCreated": "Task 已创建",
  "dashboard.taskCreateFailed": "Task 创建失败",
  "dashboard.taskCreate": "新建 Task",
  "dashboard.create": "创建",
  "dashboard.cancel": "取消",
  "dashboard.taskTitle": "Task 标题",
  "dashboard.taskTitleRequired": "请输入 Task 标题",
  "dashboard.blockerReasonRequired":
    "进入 blocker/waiting 状态必须填写原因",
  "dashboard.evidenceOptional": "可选，例如 EV-20260626-0001",
  "dashboard.taskStatusUpdated": "Task status 已更新",
  "dashboard.taskTransitionFailed": "Task transition 失败",
  "dashboard.taskMetadataUpdated": "Task metadata 已更新",
  "dashboard.taskMetadataFailed": "Task metadata 更新失败",
  "dashboard.advance": "推进",
  "dashboard.edit": "编辑",
  "dashboard.advanceTitle": "推进 Task {taskId}",
  "dashboard.editTitle": "编辑 Task {taskId}",
  "dashboard.submit": "提交",
  "dashboard.save": "保存",
  "dashboard.targetStatusRequired": "请选择目标状态",
  "dashboard.newEvidenceOptional": "可选，例如 EV-20260626-0004",
  "dashboard.blockerReasonInput": "请输入 blocker reason",
  "nat.caseRequired": "请输入 case_id",
  "nat.title": "NAT Trace 回溯",
  "nat.subtitle":
    "基于 firewall_log、router_nat 与 dhcp_inventory Evidence 执行四元组、protocol 与时间窗关联；preview 默认不写入图谱。",
  "nat.windowRequired": "请输入时间窗",
  "nat.run": "运行 NAT Trace",
  "nat.commit": "写入 Graph / Task",
  "nat.failed": "NAT Trace 执行失败",
  "nat.emptyTitle": "等待 NAT Trace",
  "nat.emptyDescription":
    "先加载 multi-hop trace Scenario，再运行预览；确认高可信唯一匹配后可写入 Graph、Task 与 Audit。",
  "nat.resultTitle": "Trace 结果",
  "nat.matchEmpty": "未得到 NAT Trace match",
  "nat.blockerEmpty": "暂无 blocker",
  "nat.commitStatus": "Commit 状态",
  "recommendations.defaultFocus":
    "基于当前 Evidence、Graph、Task 和 Command，给出下一步应急溯源建议。",
  "recommendations.title": "AI 建议",
  "recommendations.subtitle":
    "Case-aware Recommendations 只读生成 advisory，不自动写入 Graph / Task。",
  "recommendations.generate": "生成 AI 建议",
  "recommendations.boundary":
    "当前 case_id: {caseId}。已证实事实由后端从 case.db 重建；AI advisory 只读展示 High Confidence Judgments、hypotheses、missing info、recommended tasks 和 commands。",
  "recommendations.refresh": "刷新 Recommendations",
  "recommendations.useEvidencePack": "使用 Evidence Pack context",
  "recommendations.queryPlaceholder":
    "evidence_pack_query，可留空使用 Focus",
  "recommendations.failed": "AI 建议生成失败",
  "recommendations.empty": "尚未生成 AI Recommendations。",
  "recommendations.focus": "Focus：{focus}",
  "recommendations.unspecified": "未指定",
  "recommendations.confirmed": "已证实事实",
  "recommendations.hypotheses": "待验证假设",
  "recommendations.missingInfo": "待补充资料",
  "recommendations.none": "暂无",
  "recommendations.createTask": "创建 Task",
  "recommendations.taskCreated": "已从 AI Recommendation 创建 Task",
  "recommendations.taskCreateFailed": "创建 Task 失败",
  "scenario.noneLoadable": "未发现可加载的内置 Scenario",
  "scenario.title": "样例导入 / Import Scenario",
  "scenario.subtitle":
    "加载内置 multi-hop trace 样例，生成案件、Evidence、Task、Graph 与 AI 阶段推进记录。",
  "scenario.builtIn": "内置 Scenario",
  "scenario.refresh": "刷新",
  "scenario.listFailed": "Scenario 列表读取失败",
  "scenario.none": "未发现内置 Scenario",
  "scenario.select": "选择",
  "scenario.noSummary": "无 README summary",
  "scenario.load": "加载内置样例",
  "scenario.detailFailed": "Scenario detail 读取失败",
  "scenario.detailEmpty": "等待 Scenario detail",
  "scenario.validationBoundary":
    "Scenario Validation Workbench 使用隔离 Verification Case 运行真实 NAT Trace preview/commit，不会写入当前 Active Case。",
  "scenario.ambiguousDescription":
    "trace-002 的正确结果是 blocker / waiting_customer，而不是 confirmed downstream host edge。",
  "scenario.complexDescription":
    "trace-003 覆盖 multi-subnet NAT、web/auth 和 Linux triage；正确结果是 blocker + hypothesis / not confirmed，不生成 confirmed compromise，也不污染 Active Case。",
  "scenario.verify": "运行 Golden Verify",
  "scenario.verifyFailed": "Golden Verify 失败",
  "scenario.loadFailed": "样例加载失败",
  "scenario.resultEmptyTitle": "等待加载 Scenario",
  "scenario.resultEmptyDescription":
    "选择内置 multi-hop-trace-001 并点击加载后，这里会展示链路摘要、Evidence、Task、Graph 与 Progress Note。",
  "scenario.summaryTitle": "案件与链路摘要",
  "scenario.taskGroups": "Task 状态分组",
  "scenario.graphTitle": "调查图谱 / Graph",
  "import.bundleFileRequired": "请选择要上传的 ZIP 文件",
  "import.bundleImported": "{bundleId} 已导入 {count} 条 Evidence",
  "import.fileRequired": "请选择要上传的文件",
  "import.uploadImported": "{evidenceId} 已上传并导入",
  "import.evidenceImported": "{evidenceId} 已导入",
  "import.graphPromoted": "{label} 已加入 Graph",
  "import.title": "日志导入 / Log Import",
  "import.subtitle":
    "导入真实 CSV / JSON / TXT Evidence，抽取 IOC，保留原始内容和 SHA256。",
  "import.refreshSourceTypes": "刷新 Source Type",
  "import.boundary":
    "P0 使用本机路径或粘贴文本导入，不做默认脱敏；firewall_log、router_nat、dhcp_inventory 会校验 NAT Trace 所需 CSV 列。",
  "import.failed": "导入失败",
  "import.tab.bundle": "ZIP 包导入 / ZIP Bundle Import",
  "import.bundleDescription":
    "上传一个 ZIP 包，逐个文件导入为 raw Evidence，写入 Bundle Manifest 和 Audit；不自动写 Graph / Task / confirmed fact。",
  "import.caseRequired": "请输入 case_id",
  "import.sourceTypeRequired": "请选择 source_type",
  "import.sourceType.fileSample":
    "file_sample（静态样本与 Authenticode 分析）",
  "import.sourceType.archiveFile": "archive_file（ZIP 元数据清单）",
  "import.sourceType.imageFile": "image_file（PNG / JPEG 图片 OCR）",
  "import.sourceType.registryHive":
    "registry_hive（离线 Windows Registry Hive）",
  "import.sourceType.yaraRuleset":
    "yara_ruleset（可审计的 YARA Ruleset Pack）",
  "import.sourceType.windowsWmiPersistence":
    "windows_wmi_persistence（WMI 永久事件订阅 canonical JSON）",
  "import.sourceType.windowsPersistenceManifest":
    "windows_persistence_collection_manifest（持久化采集 Coverage 清单）",
  "import.archiveFileHint":
    "在浏览器上传或路径导入中选择 archive_file，可将 ZIP 保全为单一 Evidence 并生成安全元数据清单；不会提取、执行或递归打开包内文件，粘贴文本模式不可用。",
  "import.fileSampleHint":
    "在浏览器上传或路径导入中选择 file_sample，可对样本执行 bounded 静态分析，并在 Windows 上调用 embedded Authenticode 离线验证；样本不会被执行。valid 不表示文件安全，not_signed 也不表示文件恶意。",
  "import.imageFileHint":
    "在浏览器上传或路径导入中选择 image_file，可保全 PNG / JPEG 原图，并由 AI 调用本机 Windows Media OCR。导入本身不执行 OCR、不提取 IOC、不联网，也不把图片内容升级为事实；粘贴文本模式不可用。",
  "import.registryHiveHint":
    "在浏览器上传或路径导入中选择 registry_hive，可保全 primary Hive 原始二进制，并由 AI 对明确 key path 执行离线只读分析。导入本身不遍历 key/value、不提取 IOC；粘贴文本模式不可用，LOG1 / LOG2 不会被自动应用。",
  "import.yaraRulesetHint":
    "在浏览器上传或路径导入中选择 yara_ruleset，导入 deterministic ZIP Pack 的 manifest、license declaration 与规则文件完整性。粘贴文本模式不可用；provenance 和 license 仅为 operator declaration，不是加密认证或法律意见。",
  "import.yaraRulesetPreviewTitle": "YARA Ruleset Pack",
  "import.yaraRulesetIdentityLabel": "Ruleset 标识",
  "import.yaraRulesetIdentity": "{name} · {version}",
  "import.yaraRulesetSourceLabel": "来源与 revision",
  "import.yaraRulesetSource": "来源：{kind} · revision {revision}",
  "import.yaraRulesetLicenseLabel": "License",
  "import.yaraRulesetLicense": "License declaration：{license}",
  "import.yaraRulesetRulesLabel": "规则文件",
  "import.yaraRulesetRuleSummary":
    "{count} 个规则文件 · {bytes} rule bytes",
  "import.yaraRulesetModules": "Imported modules",
  "import.yaraRulesetNoModules": "无 imported module",
  "import.yaraRulesetDeclarationTitle": "Operator declaration 边界",
  "import.yaraRulesetOperatorDeclaration":
    "provenance 与 license metadata 由操作员声明，未经过加密认证，也不构成 TraceUSB 的法律或许可证兼容性判断。规则源码不会在 preview 中返回。",
  "import.selectZip": "选择 ZIP",
  "import.uploadZip": "上传 ZIP 并导入 Evidence",
  "import.tab.upload": "浏览器上传 / Browser Upload",
  "import.browserUpload": "浏览器上传 / Browser Upload",
  "import.uploadDescription":
    "从浏览器选择单个 CSV / JSON / TXT / LOG / EVTX 文件上传为 raw Evidence。上传只创建 Evidence 与 Audit，不自动写 Graph / Task / confirmed fact。",
  "import.selectFile": "选择文件",
  "import.uploadEvidence": "上传并导入 Evidence",
  "import.tab.path": "路径导入",
  "import.pathRequired": "请输入本机文件绝对路径",
  "import.importEvidence": "导入 Evidence",
  "import.tab.paste": "粘贴文本",
  "import.textRequired": "请输入原始文本",
  "import.saveAndImport": "保存并导入",
  "import.tab.mapping": "字段映射 / Field Mapping",
  "import.resultEmpty":
    "导入 Evidence 后展示 raw preview、IOC summary 和存储路径。",
  "import.bundleResultEmpty":
    "导入 ZIP Bundle 后展示 Bundle Manifest、Evidence 列表和 skipped entries。",
  "import.skippedEmpty": "没有 skipped entries",
  "import.iocEmpty": "未抽取到 IOC",
  "import.promoted": "已加入",
  "import.promoteGraph": "加入 Graph",
  "mapping.notVendorCertified": "非厂商认证",
  "mapping.targetRequired": "请选择 Target Source Type",
  "mapping.templateNameRequired": "请输入 Mapping Template 名称",
  "mapping.templateContentRequired":
    "请至少填写一个字段映射、constant 或 transform",
  "mapping.valueMapObjectRequired": "value_map JSON 必须是对象",
  "mapping.templateSaved": "{templateId} 已保存为 Mapping Template",
  "mapping.templateRequired": "请选择要套用的 Mapping Template",
  "mapping.templateApplied": "{templateId} 已套用为表单预填",
  "mapping.builtinRequired": "请选择要套用的 Built-in Generic Template",
  "mapping.builtinUnavailable":
    "Built-in Generic Template 不存在或尚未加载",
  "mapping.evidenceBeforeAssist":
    "请选择源 Evidence 后再运行 Header Assist",
  "mapping.assistPrefilled": "Header Assist 已预填表单，请运行 Preview 验证",
  "mapping.requestRequired": "请选择源 Evidence 和 Target Source Type",
  "mapping.previewComplete": "Mapping Preview 已完成",
  "mapping.profileWritten": "{profileId} 已写入 Mapping Profile",
  "mapping.title": "通用映射向导 / Generic Mapping Wizard",
  "mapping.description":
    "Deterministic transforms only; not vendor-certified。把已导入的 CSV Evidence 映射为 NAT Trace 可消费的 Derived normalized CSV，不会创建新的 EvidenceRecord。",
  "mapping.failed": "Field Mapping 执行失败",
  "mapping.builtinTitle": "内置通用模板 / Built-in Generic Template",
  "mapping.builtinDescription":
    "内置通用模板基于 TraceUSB synthetic samples 提供起步映射，不代表真实厂商认证 / 非厂商认证 / not verified vendor support。套用后仍需 Preview 验证字段和时间。",
  "mapping.builtinPlaceholder": "选择内置通用 Built-in Generic Template",
  "mapping.builtinEmpty": "暂无 Built-in Generic Template。",
  "mapping.refreshBuiltin": "刷新内置模板",
  "mapping.applyTemplateTitle": "套用模板 / Apply Template",
  "mapping.applyTemplateDescription":
    "模板只会预填字段映射，仍需运行 Preview 后再 Apply Mapping。模板是当前案件内的 case-local 复用规则，不是内置 vendor 自动识别。",
  "mapping.templatePlaceholder": "选择当前案件保存过的 Mapping Template",
  "mapping.templateEmpty": "当前案件暂无 Mapping Template。",
  "mapping.refreshTemplates": "刷新模板",
  "mapping.sourceEvidence": "源 Evidence",
  "mapping.sourceEvidenceRequired": "请选择源 Evidence",
  "mapping.sourceEvidencePlaceholder": "选择当前案件中的 CSV Evidence",
  "mapping.sourceEvidenceEmpty": "当前案件暂无可映射 Evidence。",
  "mapping.assistTitle":
    "确定性 Header 建议 / deterministic header suggestion",
  "mapping.assistDescription":
    "Generic sample-backed; verified_vendor=false; not vendor-certified。仅预填表单，仍需 Preview 后手动 Apply Mapping。",
  "mapping.templateNamePlaceholder": "模板名称，例如 Firewall CN headers",
  "mapping.saveTemplate": "保存模板 / Save Template",
  "mapping.valueMapPlaceholder":
    "value_map JSON，例如 {\"TCP/允许\":\"TCP\"}",
  "mapping.schemaEmpty": "Mapping Schema 未加载",
  "mapping.derivedDescription":
    "Normalized CSV 是派生数据，源自原始 Evidence，不会创建新的 EvidenceRecord。NAT Trace 结论仍应回溯到源 Evidence ID。",
  "mapping.sourceEvidenceId": "源 Evidence ID",
  "mapping.natTraceHint":
    "可切换到 NAT Trace 回溯，使用该 Mapping Profile 参与匹配。",
  "mapping.savedTemplateDescription":
    "该模板只保存字段映射规则，不绑定源 Evidence，也不会创建 EvidenceRecord。套用模板后仍需运行 Preview。",
  "mapping.previewFirst": "填写字段映射后先运行 Preview。",
  "mapping.transformDiffEmpty": "当前 Preview 没有 transform diff",
  "mapping.previewRowsEmpty": "Preview 未返回 normalized rows",
  "egress.required":
    "Authorization source、source ref、operator label、data category 和 Evidence scope 均为必填。",
  "egress.created":
    "{authorizationId} 已创建；仅允许 bounded managed Evidence excerpt",
  "egress.revokeTitle": "撤销 Cloud Evidence authorization？",
  "egress.revokeDescription":
    "撤销后，新 transfer 将 default-deny；已经 sent 或 outcome_unknown 的 transfer 不会被回滚。",
  "egress.revoke": "撤销",
  "egress.cancel": "取消",
  "egress.revoked": "{authorizationId} 已撤销",
  "egress.summary":
    "{activeCount} active authorization；{transferCount} durable transfer。Raw excerpt不会出现在本面板、ToolOutcome或Audit。",
  "egress.refresh": "刷新 Egress",
  "egress.boundaryTitle": "案件级预授权不是无限上传许可",
  "egress.boundaryDescription":
    "Default deny；仅限所选 current-Case Evidence IDs、closed data categories、24小时内TTL、单片段最多3072 bytes、累计最多65536 bytes。operator label是self-declared，不是认证身份。本Gate不覆盖操作员手工粘贴到聊天框的数据、Full-Access Command主动外传、provider retention或法律合规判断。",
  "egress.createTitle": "创建案件级 authorization",
  "egress.sourcePlaceholder":
    "Authorization source，例如 Customer email / signed ticket",
  "egress.sourceRefPlaceholder":
    "Source ref，例如 MAIL-2026-001；不要粘贴API Key",
  "egress.operatorPlaceholder":
    "Self-declared operator label（不是认证身份）",
  "egress.create": "创建 bounded authorization",
  "egress.expandEvidence": "展开 Evidence",
  "egress.authorizationEmpty": "当前 Case 没有 Cloud Evidence authorization。",
  "egress.rawHidden": "Raw bytes hidden · provider uncertainty禁止自动重试",
  "egress.transferEmpty": "当前 Case 尚无 Cloud Evidence transfer。",
  "egress.category.securityLog": "安全日志",
  "egress.category.networkCapture": "网络抓包文本",
  "egress.category.hostTriage": "主机排查文本",
  "egress.category.eventRecord": "事件记录文本",
  "egress.category.configuration": "配置文本",
  "egress.category.customerNote": "客户说明",
  "egress.category.other": "其他文本"
} as const;

export type I18nKey = keyof typeof zhCN;

const enUS: Record<I18nKey, string> = {
  "app.brand.subtitle": "AI Incident Investigation",
  "app.header.eyebrow": "Field Incident Response",
  "app.header.title": "AI Investigation Console",
  "app.header.subtitle":
    "Conversation-led investigation with Evidence, Graph, Command, and Report as auditable inspector surfaces.",
  "app.status.currentCase": "Current case",
  "app.status.noActiveCase": "No active case",
  "app.status.runtime": "Runtime profile",
  "app.status.evidenceGated": "Evidence Gate enabled",
  "app.status.evidenceBoundaryShort": "AI suggestions require Evidence before confirmation",
  "app.status.conclusionNeedsEvidence": "Conclusions need supporting evidence",
  "app.locale.label": "Interface language",
  "app.locale.zh": "中文",
  "app.locale.en": "English",
  "app.a11y.skipToMain": "Skip to main content",
  "app.a11y.primaryNavigation": "Primary investigation navigation",
  "app.a11y.mainContent": "Case investigation workspace",
  "app.nav.group.investigate": "Investigate",
  "app.nav.group.analyze": "Analysis & evidence",
  "app.nav.group.deliver": "Execute & deliver",
  "app.nav.console": "AI Investigation",
  "app.nav.advanced": "Advanced workbench",
  "app.nav.dashboard": "Case overview",
  "app.nav.notebook": "Investigation notebook",
  "app.nav.scenario": "Scenario import",
  "app.nav.import": "Evidence import",
  "app.nav.evidence": "Evidence search",
  "app.nav.graph": "Investigation graph",
  "app.nav.nat": "NAT trace",
  "app.nav.command": "Command center",
  "app.nav.recommendations": "AI recommendations",
  "app.nav.progress": "Investigation progress",
  "app.nav.settings": "Settings",
  "app.advanced.eyebrow": "OPEN WHEN NEEDED",
  "app.advanced.title": "Advanced workbench",
  "app.advanced.description": "Use these surfaces to inspect evidence, run history, and delivery state. Everyday investigations can stay in the conversation.",
  "firstRun.badge": "FIRST USE · READY OFFLINE",
  "firstRun.title": "Start with a trusted case, not a wall of errors",
  "firstRun.titleActive": "The current Case is ready — confirm scope first",
  "firstRun.titleRecovery": "Cases cannot be read yet; restore the connection first",
  "firstRun.description":
    "No readable case exists in this portable workspace. Try the built-in demo or restore a case handoff exported from another computer. TraceUSB reads no case material until a case exists.",
  "firstRun.descriptionAvailable":
    "Cases are available in this portable workspace. Select the case for this session, then confirm the authorized scope. TraceUSB will not call AI or execute commands before that confirmation.",
  "firstRun.descriptionActive":
    "The current case is {caseId}. Confirm this investigation's authorized scope and objective first; TraceUSB enters material analysis and AI investigation only after that step.",
  "firstRun.descriptionRecovery":
    "This read failure does not prove that no case exists and does not delete existing material. Confirm that TraceUSB is still running and retry; do not create or restore a replacement case until the list recovers.",
  "firstRun.settingsError": "The case list is temporarily unavailable",
  "firstRun.settingsErrorDescription":
    "TraceUSB cannot be reached right now. Existing cases were not deleted by this read failure. Confirm that TraceUSB is still running, then retry.",
  "firstRun.retry": "Retry",
  "firstRun.syntheticAction": "Load synthetic investigation",
  "firstRun.restoreAction": "Restore an existing case",
  "firstRun.boundaryTitle": "NO EMPTY CASE IS CREATED",
  "firstRun.boundaryDescription":
    "Until you select a case, the workspace stays read-only and creates no folder or fabricated investigation record.",
  "firstRun.syntheticTitle": "Experience the AI investigation loop",
  "firstRun.syntheticDescription":
    "Create a demo case isolated from real material and experience adding material, AI analysis, conclusion review, and reporting.",
  "firstRun.syntheticLink": "Open scenario import",
  "firstRun.restoreTitle": "Continue an offline handoff",
  "firstRun.restoreDescription":
    "Restore a same-version case handoff exported on another computer, then select it as the current case.",
  "firstRun.restoreLink": "Open restore controls",
  "firstRun.step.environment": "Environment",
  "firstRun.step.case": "Case entry",
  "firstRun.step.authorization": "Authorization scope",
  "firstRun.step.evidenceConsole": "Material & AI investigation",
  "firstRun.readiness.errorFallback": "Unable to read First-Run Readiness",
  "firstRun.readiness.unavailable": "Unavailable",
  "firstRun.readiness.eyebrow": "01 · ENVIRONMENT CHECK",
  "firstRun.readiness.title": "Know the runtime before starting the investigation",
  "firstRun.readiness.description":
    "These checks only describe available capability. They create no case, connect to no cloud AI, and perform no system action. Warnings do not block viewing existing local material.",
  "firstRun.readiness.refresh": "Check again",
  "firstRun.readiness.failed": "Runtime capability cannot be checked right now",
  "firstRun.readiness.failedDescription":
    "Runtime capability cannot be read right now. This does not create a case or execute an action. Confirm the TraceUSB service is running, then check again.",
  "firstRun.readiness.runtime": "Local runtime support",
  "firstRun.readiness.embedded": "Portable runtime",
  "firstRun.readiness.manifest": "Program file integrity",
  "firstRun.readiness.verified": "Integrity verified",
  "firstRun.readiness.admin": "Administrator",
  "firstRun.readiness.adminReady": "Administrator available",
  "firstRun.readiness.adminLimited": "Standard user / limited capability",
  "firstRun.readiness.minimax": "Cloud AI",
  "firstRun.readiness.configured": "Configured",
  "firstRun.readiness.offline": "Not configured / Offline Mode",
  "firstRun.readiness.policy": "Operation permissions",
  "firstRun.case.activateMismatch":
    "The server Active Case does not match the selected Case.",
  "firstRun.case.selectRequired": "Select or create a Case first.",
  "firstRun.case.continueSuccess":
    "{caseId} is selected. Confirm this investigation's authorization scope.",
  "firstRun.case.continueFailed": "Unable to continue the selected Case",
  "firstRun.case.createSuccess": "{caseId} was created and selected.",
  "firstRun.case.createFailed": "Case creation failed",
  "firstRun.case.eyebrow": "02 · CASE ENTRY",
  "firstRun.case.title": "Continue, create, demo, or restore",
  "firstRun.case.description":
    "A new case is created but never overwrites existing material. A duplicate name shows a conflict and is not silently renamed or reused.",
  "firstRun.case.active": "Current case",
  "firstRun.case.actionFailed": "Case action failed",
  "firstRun.case.actionComplete": "Case entry is ready",
  "firstRun.case.actionsDisabled":
    "Continue, create, demo, and restore stay disabled until the case list recovers. Use Retry above first.",
  "firstRun.case.continueTitle": "Continue an existing Case",
  "firstRun.case.continueDescription":
    "Select the case you want to continue, then confirm this session's authorization scope and investigation objective.",
  "firstRun.case.selectPlaceholder": "Select an existing case",
  "firstRun.case.empty": "No existing Case is available",
  "firstRun.case.noCustomer": "Customer name not provided",
  "firstRun.case.continueAction": "Continue this Case",
  "firstRun.case.createTitle": "Create a real Case",
  "firstRun.case.createDescription":
    "Create an isolated case folder and record the creation action without uploading material or calling AI.",
  "firstRun.case.defaultName": "Field incident investigation",
  "firstRun.case.idLabel": "Case ID",
  "firstRun.case.idRequired": "Enter a Case ID",
  "firstRun.case.nameLabel": "Case name",
  "firstRun.case.nameRequired": "Enter a Case name",
  "firstRun.case.customerLabel": "Customer / organization",
  "firstRun.case.customerPlaceholder": "Optional",
  "firstRun.case.createAction": "Create and select",
  "firstRun.authorization.authorityMismatch":
    "Bootstrap authority does not match the Active Case. Entry to the AI console was stopped.",
  "firstRun.authorization.caseChanged":
    "The Active Case changed while authorization was being saved. The previous Case objective was not carried into this Case; confirm it again.",
  "firstRun.authorization.submitFailed":
    "Authorization scope and investigation objective could not be saved",
  "firstRun.authorization.eyebrow": "03 · AUTHORIZATION & OBJECTIVE",
  "firstRun.authorization.title": "Make the scope and objective explicit",
  "firstRun.authorization.description":
    "This declaration is bound to the current case and saved as a record. It does not authenticate the customer or prove an incident fact.",
  "firstRun.authorization.workflowOnly": "Authorization declaration is not incident evidence",
  "firstRun.authorization.readFailed": "Authorization and objective cannot be verified right now",
  "firstRun.authorization.readFailedDescription":
    "The current case authorization and objective cannot be verified right now. No investigation was continued automatically; read them again before entering AI investigation.",
  "firstRun.authorization.operatorDefault": "Local operator",
  "firstRun.authorization.operatorLabel": "Operator label",
  "firstRun.authorization.operatorRequired": "Enter an operator label",
  "firstRun.authorization.operatorPlaceholder":
    "Name, staff ID, or field role; this is not an authenticated identity",
  "firstRun.authorization.basisLabel": "Authorization basis",
  "firstRun.authorization.basisRequired": "Enter the authorization basis",
  "firstRun.authorization.basisPlaceholder":
    "For example: customer ticket, authorization letter, or onsite owner approval",
  "firstRun.authorization.scopeLabel": "Authorized target scope",
  "firstRun.authorization.scopeRequired": "Enter an explicit target scope",
  "firstRun.authorization.scopePlaceholder":
    "Hostnames, IP/CIDR, devices, account scope, permitted site area, or time window. Do not enter an unbounded target such as the entire Internet.",
  "firstRun.authorization.objectiveLabel": "Investigation objective",
  "firstRun.authorization.objectiveRequired": "Enter an investigation objective",
  "firstRun.authorization.objectivePlaceholder":
    "For example: identify the abnormal outbound source host, verify persistence, and produce an Evidence-backed conclusion.",
  "firstRun.authorization.confirmRequired":
    "Explicitly confirm authorization for the current target scope.",
  "firstRun.authorization.confirmLabel":
    "I confirm authorization to perform this investigation and forensic work within the target scope above, and understand that every action remains subject to Case binding, Audit, resource limits, and emergency stop controls.",
  "firstRun.authorization.noUploadTitle": "This step sends no data",
  "firstRun.authorization.noUploadDescription":
    "Saving the authorization declaration and objective writes only to the current case record and does not connect to cloud AI. The investigation page prefills the objective but does not send it automatically.",
  "firstRun.authorization.addEvidence": "Add material first",
  "firstRun.authorization.enterConsole": "Confirm and start investigating",
  "console.eyebrow": "CASE-BOUND AGENT WORKSPACE",
  "console.title": "AI Investigation Console",
  "console.subtitle":
    "Let AI plan the investigation, call deterministic tools, organize evidence, and return decisions that require human judgment.",
  "console.policy": "Operation permissions",
  "console.policy.prototypeFullAccess": "Full access (prototype)",
  "console.policy.commercial5a": "Controlled operations",
  "console.policy.unknown": "Status needs review",
  "console.policy.directSystemActions": "AI can perform system actions directly",
  "console.policy.directSystemActionsDescription":
    "Prototype mode does not stop each action for confirmation; every action is recorded in the current case.",
  "console.policy.confirmHighRiskActions": "High-risk actions require confirmation",
  "console.policy.confirmHighRiskActionsDescription":
    "Reads and ordinary collection may continue; host-changing actions ask for confirmation first.",
  "console.policy.needsReview": "Operation permissions need review",
  "console.policy.needsReviewDescription":
    "Do not assume AI can perform system actions until this status is known.",
  "console.policy.technicalDetails": "Technical policy identifier",
  "console.chat.title": "Talk to TraceUSB",
  "console.chat.subtitle": "Tell TraceUSB what you need to investigate. It plans the work, uses the right tools, and explains the result.",
  "console.chat.caseStatus": "{caseId} · {pending} pending",
  "console.chat.openTasks": "Pending",
  "console.chat.openDetails": "Investigation details",
  "console.chat.openWorkbench": "Open advanced workbench",
  "console.chat.tasksTitle": "Pending items",
  "console.chat.tasksDescription": "Only items that need your confirmation, approval, or an import wait here.",
  "console.chat.detailsTitle": "Investigation details",
  "console.chat.detailsDescription": "Open these panels when you need deeper verification; everyday work stays in the conversation.",
  "console.chat.showMore": "View investigation details",
  "console.chat.showLess": "Hide investigation details",
  "console.chat.showTechnicalDetails": "Show full investigation details (technical)",
  "console.chat.assistantProgress": "TraceUSB is investigating…",
  "console.chat.evidenceConfirmed": "Evidence-backed confirmed conclusion",
  "console.chat.advisory": "Analysis suggestion · not confirmed",
  "console.chat.evidenceSummary": "Based on {count} Evidence item(s)",
  "console.chat.toolsSummary": "Completed {count} investigation step(s)",
  "console.chat.attachmentButton": "Add material",
  "console.chat.examplesTitle": "Not sure what to say? Pick the closest situation",
  "console.chat.example1":
    "I only have an alert or screenshot and do not know what to collect next.",
  "console.chat.example2":
    "Someone reported a possible account compromise. Tell me which login records to provide first.",
  "console.chat.example3":
    "A computer may be infected or making unusual outbound connections. Guide me from the first step.",
  "console.beginner.objectiveMissing": "No objective is ready yet. Choose a common situation below to begin.",
  "console.beginner.useObjective": "Fill the investigation input",
  "console.beginner.composerReady": "The text is in the investigation input and focus has returned there.",
  "console.beginner.loading": "Preparing the investigation start guide…",
  "console.beginner.stepReady": "Ready",
  "console.beginner.stepOptional": "Optional",
  "console.beginner.materialLoading": "Reading or processing current-Case material…",
  "console.beginner.materialReady":
    "Traceable material is visible in this Case. Before sending, choose which material this investigation should focus on.",
  "console.beginner.materialReadyOutcomeUnknown":
    "Usable material is visible, but another material operation has an unknown outcome. Review it in Investigation details before continuing.",
  "console.beginner.materialReadyInvalid":
    "Usable material is visible, but another item failed an integrity or authority check. Review it before continuing.",
  "console.beginner.materialEmpty":
    "Materials are optional: you can send the incident description now and add screenshots, logs, files, or archives later.",
  "console.beginner.materialAuthorityUnavailable":
    "Material status cannot be confirmed right now. Do not treat an empty list as no material; review the page warning before continuing.",
  "console.beginner.materialOutcomeUnknown":
    "A material operation has an unknown outcome. Review it manually; do not retry automatically.",
  "console.beginner.materialInvalid":
    "Material failed an integrity or authority check and is not currently usable.",
  "console.boundary.advisory": "AI suggestions require human review",
  "console.boundary.evidence": "Verified conclusions show their supporting material",
  "console.nextStep.regionLabel": "Investigation next step",
  "console.nextStep.title": "Next step",
  "console.nextStep.phaseLabel": "Current stage: {phase}",
  "console.nextStep.phase.intake": "Intake",
  "console.nextStep.phase.collection": "Collect material",
  "console.nextStep.phase.correlation": "Correlate findings",
  "console.nextStep.phase.conclusion": "Review conclusions",
  "console.nextStep.phase.delivery": "Report delivery",
  "console.nextStep.phase.loading": "Reading status",
  "console.nextStep.phase.unavailable": "Status needs review",
  "console.nextStep.state.loading": "Reading the current Case progress…",
  "console.nextStep.state.projectionUnavailable":
    "We cannot reliably determine the current progress. Refresh the status; a blank view does not mean the investigation has not started.",
  "console.nextStep.state.authorityReview":
    "Some investigation records may be incomplete or belong to a different Case. Review the details before continuing.",
  "console.nextStep.state.outcomeReview":
    "A previous investigation or material operation stopped after a critical step, so its outcome is unknown. It will not retry automatically.",
  "console.nextStep.state.operatorDecision": "A step is waiting for your confirmation. Review that decision first.",
  "console.nextStep.state.runActive": "AI is continuing an existing investigation. View that progress instead of starting another.",
  "console.nextStep.state.materialProcessing": "Material is uploading or waiting for an archive purpose. Let it finish before sending.",
  "console.nextStep.state.addMaterials":
    "No traceable material is visible yet. Add a screenshot or log, or describe the incident in the input first.",
  "console.nextStep.state.startWithMaterials":
    "Material is attached to this message. AI will start verification only after you explicitly send it.",
  "console.nextStep.state.selectCaseMaterial":
    "The Case has uploaded material that is not attached to this message. Open details and choose what AI should review next.",
  "console.nextStep.state.startWithEvidence":
    "The Case has traceable material but no investigation yet. Describe the question you want to confirm.",
  "console.nextStep.state.verifyPendingFindings":
    "This turn still has an unconfirmed finding. Add a log, alert, or screenshot tied to the same time, account, host, or network target.",
  "console.nextStep.state.continueWithMaterials":
    "The additional material is attached to this message. AI will re-check only after you explicitly send it; uploading alone does not confirm the finding.",
  "console.nextStep.state.blocked": "The investigation is waiting for information, authorization, or a human decision. Review the blocker first.",
  "console.nextStep.state.deliveryReview": "The investigation has reached delivery. Review conclusions and report status first.",
  "console.nextStep.state.continueInvestigation": "Continue with AI to correlate the current material and explain one clear next step.",
  "console.nextStep.action.refresh": "Refresh status",
  "console.nextStep.action.openDetails": "View details",
  "console.nextStep.action.openAuthority": "See why records cannot be verified",
  "console.nextStep.action.openDecision": "Handle the pending decision",
  "console.nextStep.action.openBlocker": "See what is missing",
  "console.nextStep.action.openMaterials": "Choose existing material",
  "console.nextStep.action.openDelivery": "Check conclusions and report",
  "console.nextStep.action.openRun": "View this progress",
  "console.nextStep.action.addMaterials": "Add material",
  "console.nextStep.action.focusComposer": "Return to input",
  "console.nextStep.composerFocused": "Focus returned to the investigation input; nothing was sent automatically.",
  "console.agentFirst.title": "Agent-first investigation control",
  "console.agentFirst.description":
    "The Runtime advances investigation through durable Runs. AI plans and explains; deterministic tools execute; high-risk actions enter a separate confirmation path.",
  "console.history.title": "Recent investigation record",
  "console.history.loading":
    "Reading recent investigation records for the current case…",
  "console.history.recovered":
    "Recovered {count} terminal turns; history reads create no domain side effects.",
  "console.history.degraded":
    "Recovered {count} valid turns; {invalid} terminal results failed integrity checks and were excluded.",
  "console.timeline.eyebrow": "RECENT INVESTIGATION",
  "console.timeline.title": "Investigation conversation",
  "console.timeline.description":
    "Recent investigation messages for this case appear here. Open Investigation details only when verification is needed.",
  "console.timeline.count": "Recent {count} / {total} total",
  "console.timeline.loading": "Restoring investigation conversation",
  "console.timeline.historyError": "Investigation history is degraded",
  "console.timeline.historyErrorDescription":
    "Earlier investigation records cannot be read right now. This read failure does not delete case material or saved evidence; verify them again after service recovery. You may start a new question, but AI will not use unverified earlier conversation.",
  "console.timeline.retryHistory": "Read history again",
  "console.recovery.technicalDetails": "Technical diagnostic (collapsed)",
  "console.timeline.degradedTitle": "Some history needs review",
  "console.timeline.degradedDescription":
    "{invalid} terminal result(s) failed integrity checks and were not fabricated as conversation messages.",
  "console.timeline.truncatedTitle": "Showing recent investigation only",
  "console.timeline.truncatedDescription":
    "Showing the most recent {count} valid turn(s); {total} Run(s) exist in the current Case. Full authority remains in the Case.",
  "console.timeline.latest": "Current",
  "console.timeline.artifactReady": "Turn record saved",
  "console.timeline.blockerCount": "{count} item(s) still needed",
  "console.timeline.openDetails": "View turn details",
  "console.timeline.activeTitle": "Investigation is still running",
  "console.timeline.status.active": "Active",
  "console.timeline.status.invalid": "Integrity failed",
  "console.timeline.status.outcomeUnknown": "Outcome needs review",
  "console.timeline.activeDescription":
    "This active Run has no verifiable terminal result yet; wait, cancel, or open details.",
  "console.timeline.invalidTitle": "Investigation result integrity failed",
  "console.timeline.invalidDescription":
    "This Run's terminal authority did not pass validation, so TraceUSB will not rebuild it as an assistant message.",
  "console.timeline.outcomeUnknownTitle": "Run outcome needs review",
  "console.timeline.outcomeUnknownDescription":
    "The Run stopped at an execution boundary and its outcome may be unknown; this does not mean the host stopped, a command rolled back, or the system is safe.",
  "console.failureGuidance.outcomeUnknownTitle": "This turn has an outcome-unknown ToolCall",
  "console.failureGuidance.outcomeUnknownDescription":
    "At least one ToolCall has no provable terminal outcome. TraceUSB will not retry, replay, or write it as a new verified conclusion automatically.",
  "console.failureGuidance.noVerifiedResultTitle": "Runtime did not complete; review the result boundary",
  "console.failureGuidance.noVerifiedResultDescription":
    "This turn did not complete the normal investigation flow and stopped at a controlled failure boundary. Persisted ToolCalls and linked Evidence remain unchanged; the failure projection itself neither adds nor revokes a verified conclusion or rewrites the Case Dossier.",
  "console.failureGuidance.noAutomaticRetry": "No automatic retry",
  "console.failureGuidance.next.reviewUnknown": "Next: manually review the unknown Tool outcome and its Evidence / Audit.",
  "console.failureGuidance.next.reviewRuntime": "Next: inspect Runtime status and bounded diagnostics; do not replay an unknown Command.",
  "console.failureGuidance.next.startNewTurn": "Next: after review, explicitly start a new investigation Turn.",
  "console.failureGuidance.details": "View bounded diagnostic details",
  "console.failureGuidance.code": "Code",
  "console.failureGuidance.category": "Category",
  "console.failureGuidance.phase": "Phase",
  "console.failureGuidance.counts": "Tools {total} · completed {completed} · unknown {unknown} · failed {failed}",
  "console.timeline.detailsEyebrow": "TURN INSPECTOR",
  "console.timeline.detailsTitle": "Turn investigation details",
  "console.timeline.latestDetailsDescription":
    "This is the latest valid turn; its next suggestions can be placed in the Composer.",
  "console.timeline.historicalDetailsDescription":
    "This is a historical valid turn; it is for review and its suggestions do not become current actions automatically.",
  "console.timeline.historicalSuggestion": "Historical suggestion · read-only",
  "console.timeline.activity.label": "Agent activity for this turn",
  "console.timeline.activity.plan": "Investigation plan",
  "console.timeline.activity.tools": "Tools and commands",
  "console.timeline.activity.command": "Command",
  "console.timeline.activity.approval": "Awaiting confirmation",
  "console.timeline.activity.confirmation": "Operator confirmation",
  "console.timeline.activity.confirmationUnavailable": "Requested / current state unavailable",
  "console.timeline.activity.confirmationLoading": "Reading current state",
  "console.timeline.activity.confirmationDegraded": "Current state read is degraded",
  "console.timeline.activity.confirmations": "Operator confirmations",
  "console.timeline.activity.confirmationsDescription": "Read-only status from the current Run; this is a workflow decision, not an execution result or confirmed fact.",
  "console.timeline.activity.actionApprovals": "High-risk action approvals",
  "console.timeline.activity.actionApprovalsDescription": "Read-only high-risk action approvals for the current Run; approved does not mean executed, and consumed alone does not prove success.",
  "console.timeline.activity.actionApprovalsDegraded": "Current approval state read is degraded",
  "console.timeline.activity.actionApprovalsLoading": "Reading current approval state",
  "console.timeline.activity.evidence": "Linked Evidence",
  "console.timeline.activity.artifacts": "Artifacts and delivery",
  "console.timeline.activity.approvals": "Awaiting confirmation / Approval",
  "console.timeline.activity.approvalsDescription":
    "This is read-only activity context; approve or reject requests in the existing approval surface.",
  "console.timeline.activity.blockers": "Investigation blockers",
  "console.timeline.activity.truncated": "Activity summary truncated",
  "console.timeline.activity.truncatedDescription":
    "Some details are bounded summaries; open turn details for complete auditable references.",
  "console.mission.eyebrow": "AI INVESTIGATION MISSION",
  "console.mission.title": "Mission Control",
  "console.mission.loading": "Rebuilding the investigation mission from current-case authority…",
  "console.mission.unavailable": "Investigation mission is temporarily unavailable",
  "console.mission.objectivePending":
    "The case objective is not complete; confirm authorization and objective in First-Run first.",
  "console.mission.refresh": "Refresh investigation mission",
  "console.mission.refreshFailed": "Investigation mission refresh failed",
  "console.mission.loadFailed": "Investigation mission read failed",
  "console.mission.degraded": "Mission authority is degraded",
  "console.mission.boundary":
    "Mission is an advisory workflow projection rebuilt from current-case authority, not Evidence, a Claim, or a confirmed fact.",
  "console.mission.readFailureTitle": "Investigation progress cannot be verified right now",
  "console.mission.readFailureDescription":
    "Case material was not deleted by this read failure. Read again, and do not treat a blank state as no investigation record.",
  "console.detailsTarget.blockerLabel": "Information waiting for you",
  "console.detailsTarget.blockerEyebrow": "WHY THE INVESTIGATION CANNOT CONTINUE YET",
  "console.detailsTarget.blockerFallbackTitle": "More information or authorization is needed",
  "console.detailsTarget.blockerFallbackDescription":
    "The current record does not provide a more specific reason. Refresh and review it again.",
  "console.detailsTarget.blockerRemaining": "{count} more item(s)",
  "console.detailsTarget.blockerBoundary":
    "This is pending investigation workflow information, not an incident conclusion. New material still needs verification.",
  "console.detailsTarget.blockerContinuationBoundary":
    "These actions only choose material or place an explanation in the composer. They do not send anything or clear the current blocker. After choosing material, you still need to explicitly send it to AI for verification.",
  "console.detailsTarget.blockerAddMaterials": "Add this material",
  "console.detailsTarget.blockerDeferMaterials": "I cannot get it right now",
  "console.detailsTarget.blockerAddDraft":
    "I am adding material for the current missing-input item. Verify only whether this turn's material satisfies the gap; uploading it does not clear the blocker.",
  "console.detailsTarget.blockerDeferDraft":
    "I cannot get this material right now. Keep the current blocker and do not treat it as resolved. Continue checks that do not depend on this material, and explain which conclusions remain limited.",
  "console.detailsTarget.blockerDeferPrepared":
    "The unavailable-material note is in the composer and has not been sent.",
  "console.detailsTarget.blockerMaterialsReady":
    "Material is in this message but has not been verified",
  "console.detailsTarget.blockerMaterialsReadyDescription":
    "You still need to explicitly send this material to AI. Until then, the current blocker remains in place.",
  "console.detailsTarget.blockerMaterialsReadyPrepared":
    "Returned to the composer. The material has not been sent, and the current blocker remains unresolved.",
  "console.detailsTarget.blockerDraftFull":
    "The composer is full, so the note was not added. Shorten the draft and try this action again.",
  "console.detailsTarget.blockerUnavailableTitle": "The specific gap is not available yet",
  "console.detailsTarget.blockerUnavailableDescription":
    "The investigation is waiting, but no specific reason can be shown safely. Refresh the status instead of guessing.",
  "console.detailsTarget.authorityTitle": "Some investigation records cannot be verified",
  "console.detailsTarget.authorityDescription":
    "Read the current case again. Until it recovers, blank or old records will not be treated as confirmed results.",
  "console.detailsTarget.decisionTitle": "An item is waiting for your confirmation",
  "console.detailsTarget.decisionDescription":
    "Review the pending item below. Opening details does not approve, execute, or send anything automatically.",
  "console.detailsTarget.deliveryTitle": "Check conclusion support and report status first",
  "console.detailsTarget.deliveryDescription":
    "Before delivery, confirm that verified conclusions show their supporting material and remain separate from unverified judgments and uncovered scope.",
  "console.mission.nextAction": "Suggested next action",
  "console.mission.operatorAction": "Operator action required",
  "console.mission.noNextAction": "No suggestion is available; the operator decides whether to continue.",
  "console.mission.pendingConfirmations": "{count} pending confirmations",
  "console.mission.pendingApprovals": "{count} pending approvals",
  "console.mission.authorityWarnings": "{count} authority warnings",
  "console.mission.latestRun": "Latest Runtime Run",
  "console.mission.latestRunUpdatedAt": "Updated {value}",
  "console.mission.openRun": "Open Run workbench",
  "console.mission.runStatus.created": "Created",
  "console.mission.runStatus.planning": "Planning",
  "console.mission.runStatus.running": "Running",
  "console.mission.runStatus.waitingInput": "Waiting for input",
  "console.mission.runStatus.interrupted": "Interrupted (outcome to verify)",
  "console.mission.runStatus.completed": "Completed",
  "console.mission.runStatus.planningFailed": "Planning failed",
  "console.mission.runStatus.maxStepsReached": "Max steps reached",
  "console.mission.runStatus.failed": "Failed",
  "console.mission.runStatus.cancelled": "Cancelled",
  "console.mission.runStatus.unknown": "Unknown status",
  "console.mission.metric.evidence": "Evidence",
  "console.mission.metric.claims": "Verified Claims",
  "console.mission.metric.tasks": "Tasks",
  "console.mission.metric.commands": "Commands",
  "console.mission.metric.runs": "Runs",
  "console.mission.metric.blockers": "Blockers",
  "console.mission.phase.intake": "Evidence Intake",
  "console.mission.phase.collection": "Collection",
  "console.mission.phase.correlation": "Correlation",
  "console.mission.phase.conclusion": "Conclusion",
  "console.mission.phase.delivery": "Delivery",
  "console.mission.phase.unknown": "Unknown phase",
  "console.mission.status.idle": "Ready",
  "console.mission.status.running": "Running",
  "console.mission.status.waitingInput": "Waiting for input",
  "console.mission.status.blocked": "Blocked",
  "console.mission.status.completed": "Completed",
  "console.mission.status.degraded": "Degraded",
  "console.mission.status.unknown": "Unknown status",
  "console.composer.case": "Current case",
  "console.situation.eyebrow": "CASE SITUATION",
  "console.situation.title": "Case situation",
  "console.situation.description":
    "Read the current investigation position, evidence boundary, and next step at a glance.",
  "console.situation.phase": "Phase",
  "console.situation.confirmed": "Confirmed",
  "console.situation.advisory": "Needs review",
  "console.situation.blockers": "Blockers",
  "console.situation.pending": "Pending",
  "console.situation.delivery": "Delivery readiness",
  "console.situation.open": "Open workspace",
  "console.situation.details": "View detailed authority",
  "console.situation.loading": "Rebuilding case situation…",
  "console.situation.unavailable": "Case situation is temporarily unavailable",
  "console.situation.refreshHint": "Open the related workspace for detailed authority status.",
  "console.supporting.eyebrow": "SUPPORTING INSPECTORS",
  "console.supporting.title": "Supporting inspectors",
  "console.supporting.description":
    "Expand Mission, Findings, delivery integrity, or response guidance only when needed.",
  "console.findings.eyebrow": "EVIDENCE-BACKED CASE DOSSIER",
  "console.findings.title": "Evidence-backed Findings",
  "console.findings.description":
    "Verified conclusions for the current Case; every fact links back to Evidence.",
  "console.findings.loading": "Rebuilding Findings from current-case authority…",
  "console.findings.loadFailed": "Findings retrieval failed",
  "console.findings.refreshFailed": "Findings refresh failed",
  "console.findings.refreshFailedDescription":
    "The cards below come from the last successful read and could not be revalidated. Refresh before relying on them for investigation decisions.",
  "console.findings.refresh": "Refresh Findings",
  "console.findings.boundary":
    "This view reads only Evidence-gated Claims. It does not call AI, execute commands, or write the Case.",
  "console.findings.confirmed": "Confirmed {count}",
  "console.findings.advisory": "Needs review {count}",
  "console.findings.confirmedTag": "Evidence-backed confirmed",
  "console.findings.advisoryTag": "Advisory / hypothesis",
  "console.findings.authorityWarning": "Some Claim authority failed validation",
  "console.findings.authorityWarningDescription":
    "Invalid or tampered Claims were excluded from Findings; this does not mean the Case is safe.",
  "console.findings.empty": "No Evidence-backed Finding is available yet",
  "console.findings.emptyBoundary":
    "An empty list means no Claim passed authority reload in this Case. Import Evidence or continue the investigation.",
  "console.findings.evidenceRefs": "Evidence",
  "console.findings.noEvidence": "No Evidence refs",
  "console.findings.authorityRef": "Run {run} · ToolCall {tool}",
  "console.findings.category.attribution": "Incident attribution",
  "console.findings.category.independent": "Independent security finding",
  "console.findings.category.negative": "Negative observation",
  "console.findings.category.control": "Control validation",
  "console.findings.category.hypothesis": "Hypothesis for review",
  "console.findings.category.legacy": "Legacy confirmed fact",
  "console.findings.category.unknown": "Finding",
  "console.findings.disposition.attributed": "Attributed",
  "console.findings.disposition.unresolved": "Unresolved due to evidence gap",
  "console.findings.disposition.excluded": "Excluded",
  "console.findings.disposition.confirmed": "Confirmed",
  "console.findings.disposition.suspected": "Suspected",
  "console.findings.disposition.noHit": "No hit observed",
  "console.findings.disposition.effective": "Effective in test window",
  "console.findings.disposition.ineffective": "Ineffective in test window",
  "console.findings.disposition.inconclusive": "Inconclusive",
  "console.findings.disposition.hypothesis": "Hypothesis for review",
  "console.findings.disposition.legacy": "Confirmed fact",
  "console.findings.disposition.unknown": "Unclassified",
  "console.dossier.eyebrow": "CASE DOSSIER · DELIVERY",
  "console.dossier.title": "Delivery & continuation status",
  "console.dossier.description":
    "A compact read-only view of current-case Findings, Runtime Run, reports, and offline handoff readiness.",
  "console.dossier.loading": "Rebuilding Case Dossier…",
  "console.dossier.unavailable": "Case Dossier is temporarily unavailable",
  "console.dossier.loadFailed": "Case Dossier retrieval failed",
  "console.dossier.refresh": "Refresh delivery status",
  "console.dossier.refreshFailed": "Delivery status refresh failed",
  "console.dossier.boundary":
    "This is a sequential multi-source read projection, not an atomic snapshot, confirmed fact, or automatic continuation instruction.",
  "console.dossier.confirmed": "Confirmed {count}",
  "console.dossier.advisory": "Needs review {count}",
  "console.dossier.hypothesis": "Hypotheses {count}",
  "console.dossier.blockers": "Blockers {count}",
  "console.dossier.latestRun": "Latest Run",
  "console.dossier.latestHandoff": "Latest Handoff",
  "console.dossier.reportReview": "Report / Review",
  "console.dossier.reportReady": "Authority recorded",
  "console.dossier.reportPending": "No report authority yet",
  "console.dossier.reviewSaved": "Review recorded",
  "console.dossier.draftSaved": "{count} report draft(s)",
  "console.dossier.handoff.ready": "Ready to continue",
  "console.dossier.handoff.reviewRequired": "Human review required",
  "console.dossier.handoff.unavailable": "Unavailable",
  "console.dossier.run.none": "No Runtime Run yet",
  "console.dossier.run.active": "Active",
  "console.dossier.run.completed": "Completed",
  "console.dossier.run.cancelled": "Cancelled",
  "console.dossier.run.outcomeUnknown": "Outcome to verify",
  "console.dossier.run.completedRace": "Completion race: committed result kept",
  "console.dossier.run.authorityDegraded": "Run result authority invalid",
  "console.dossier.run.authorityDegradedDescription":
    "Runtime marked this terminal result unverifiable. Open the Run workbench for human verification; do not treat it as delivered.",
  "console.dossier.run.unknown": "Unknown status",
  "console.dossier.runBoundary":
    "Cancellation does not mean the host stopped, rolled back, or is safe; outcome_unknown requires human verification and is never replayed automatically.",
  "console.dossier.handoffBoundary":
    "Continuation readiness describes package integrity and review items; it is not a case conclusion or host-safety claim.",
  "console.dossier.openRun": "View Run",
  "console.dossier.noHandoff": "No offline handoff has been exported",
  "console.dossier.handoffReasons": "Handoff reasons: {reasons}",
  "console.dossier.handoffNextActions": "Next: {actions}",
  "console.dossier.handoffRefs.claims": "Claims {refs}",
  "console.dossier.handoffRefs.evidence": "Evidence {refs}",
  "console.dossier.handoffRefs.tasks": "Tasks {refs}",
  "console.dossier.handoffRefs.audit": "Audit {refs}",
  "console.dossier.warning": "{count} authority / handoff warning(s)",
  "console.dossier.noWarnings": "No authority warnings observed",
  "console.dossier.refs": "Bounded refs: Claim {claims} · Evidence {evidence}",
  "console.dossier.readiness.label": "Delivery readiness",
  "console.dossier.readiness.title": "Delivery Readiness",
  "console.dossier.readiness.description":
    "A read-only composition of current Run, Review, report, response guidance, and Handoff trust; it is not Case closure or customer acceptance.",
  "console.dossier.readiness.ready": "Ready to deliver / continue",
  "console.dossier.readiness.reviewRequired": "Review required",
  "console.dossier.readiness.unavailable": "Unavailable",
  "console.dossier.readiness.unknown": "Unknown readiness ({status})",
  "console.dossier.readiness.stage.run": "Runtime Run",
  "console.dossier.readiness.stage.review": "Investigation Review",
  "console.dossier.readiness.stage.report": "Final Report",
  "console.dossier.readiness.stage.responseGuidance": "Response guidance",
  "console.dossier.readiness.stage.handoff": "Offline Handoff",
  "console.dossier.readiness.stage.unknown": "Stage ({stageId})",
  "console.dossier.readiness.reviewReasons": "{count} review reason(s) present",
  "console.dossier.readiness.nextAction": "Next: {action}",
  "console.dossier.readiness.nextActionOwner": "Next: {action} · Owner: {owner}",
  "console.dossier.readiness.action.review": "Generate Investigation Review",
  "console.dossier.readiness.action.reportDraft": "Generate Final Report draft",
  "console.dossier.readiness.action.reportExport": "Export DOCX / PDF report",
  "console.dossier.readiness.action.handoffExport": "Re-export offline Handoff",
  "console.dossier.readiness.action.operatorReview": "Review delivery materials",
  "console.dossier.readiness.action.resolveRun": "Verify uncertain Runtime Run",
  "console.dossier.readiness.action.unknown": "Action: {actionCode}",
  "console.dossier.readiness.owner.agentExistingTool": "Existing Agent Tool",
  "console.dossier.readiness.owner.operator": "Operator",
  "console.dossier.readiness.owner.unknown": "Unspecified ({owner})",
  "console.reviewTrust.eyebrow": "REVIEW · DELIVERY TRUST",
  "console.reviewTrust.title": "Review delivery integrity",
  "console.reviewTrust.description":
    "Revalidate the current Review, artifact hashes, and Evidence authority before delivery.",
  "console.reviewTrust.refresh": "Refresh Review integrity",
  "console.reviewTrust.loading": "Review integrity check in progress",
  "console.reviewTrust.loadingDescription":
    "Reading the bounded Review projection for the current Case; no Case, Audit, or file is written.",
  "console.reviewTrust.verified": "Review integrity verified",
  "console.reviewTrust.verifiedDescription":
    "The current Review, referenced artifacts, and Evidence authority passed this read-only check.",
  "console.reviewTrust.notFound": "Review not generated",
  "console.reviewTrust.notFoundDescription":
    "This Case has no Review authority to verify yet. Generate a Review from the Investigation Notebook first.",
  "console.reviewTrust.conflict": "Review authority conflict",
  "console.reviewTrust.conflictDescription":
    "Review, Audit, artifact, or Evidence integrity is inconsistent; do not use it as trusted delivery input.",
  "console.reviewTrust.error": "Review integrity read failed",
  "console.reviewTrust.errorDescription":
    "This check did not complete. Do not treat the Review as verified delivery material until a refresh succeeds.",
  "console.reviewTrust.stale": "Review verification is stale",
  "console.reviewTrust.staleDescription":
    "The latest refresh failed. The retained projection is reference-only and must not remain marked verified.",
  "console.reviewTrust.advisoryTag": "advisory=true",
  "console.reviewTrust.confirmedFactTag": "confirmed_fact=false",
  "console.reviewTrust.authority": "Verified Claims {claims} · Evidence {evidence}",
  "console.reviewTrust.metric.confirmed": "Confirmed facts {count}",
  "console.reviewTrust.metric.findings": "Findings {count}",
  "console.reviewTrust.metric.evidence": "Evidence refs {count}",
  "console.reviewTrust.metric.artifacts": "Artifacts {count}",
  "console.reviewTrust.artifacts": "Bounded artifact refs",
  "console.reviewTrust.artifactMeta": "{size} bytes · SHA256 {sha256}…",
  "console.reviewTrust.noArtifacts": "This Review has no artifact refs to display.",
  "console.reviewTrust.artifactMore": "{count} more artifact refs are collapsed.",
  "console.reviewTrust.staleProjection": "Stale Review: {reviewId}",
  "console.reviewTrust.boundary":
    "Integrity pass does not mean human approval, customer acceptance, host safety, or Case closure; human content review is still required.",
  "console.reviewTrust.errorCode": "Error category: {code}",
  "console.finalReportTrust.eyebrow": "FINAL REPORT · DELIVERY TRUST",
  "console.finalReportTrust.title": "Final report delivery integrity",
  "console.finalReportTrust.description":
    "Revalidate Markdown, DOCX, and PDF draft bytes, Case ownership, and current Claim authority.",
  "console.finalReportTrust.refresh": "Refresh report delivery integrity",
  "console.finalReportTrust.loading": "Checking report delivery integrity",
  "console.finalReportTrust.loadingDescription":
    "Reading report Audit records and verifying current files; no Case, Audit, or file is written.",
  "console.finalReportTrust.verified": "Report integrity verified",
  "console.finalReportTrust.verifiedDescription":
    "The current report bytes, SHA256, Case ownership, and Claim authority passed this read-only check.",
  "console.finalReportTrust.notFound": "Final report not generated",
  "console.finalReportTrust.notFoundDescription":
    "This Case has no final-report Audit yet. Generate a Markdown, DOCX, or PDF draft first.",
  "console.finalReportTrust.stale": "Report authority is stale",
  "console.finalReportTrust.staleDescription":
    "The report file is readable, but its generation-time Claim authority changed; regenerate and review it.",
  "console.finalReportTrust.conflict": "Report delivery integrity conflict",
  "console.finalReportTrust.conflictDescription":
    "Report Audit, path, file bytes, or authority disagree; conflicting artifacts cannot be downloaded.",
  "console.finalReportTrust.error": "Report delivery integrity read failed",
  "console.finalReportTrust.errorDescription":
    "This verification did not complete. Do not treat the report as verified delivery material until refresh succeeds.",
  "console.finalReportTrust.summary": "{total} report(s) · {verified} verified · {conflict} conflict(s)",
  "console.finalReportTrust.authority": "Current Verified Claims {claims} · Evidence {evidence}",
  "console.finalReportTrust.notApproval": "Integrity pass ≠ human approval / customer acceptance / signature",
  "console.finalReportTrust.download": "Download",
  "console.finalReportTrust.noArtifacts": "No report artifacts are available for this Case.",
  "console.finalReportTrust.artifactMeta":
    "{size} · SHA256 {sha256}… · Claims {claims} · Evidence {evidence}",
  "console.finalReportTrust.artifactStatus.verified": "Verified for download",
  "console.finalReportTrust.artifactStatus.stale": "Authority stale",
  "console.finalReportTrust.artifactStatus.conflict": "Conflict / unavailable",
  "console.finalReportTrust.boundary":
    "This verifies file bytes and Evidence-backed Claim authority; it is not human approval, customer acceptance, a digital signature, or Case closure.",
  "console.finalReportTrust.errorCode": "Error category: {code}",
  "console.responseGuidance.eyebrow": "RESPONSE · EVIDENCE LINKED",
  "console.responseGuidance.title": "Evidence-linked response guidance",
  "console.responseGuidance.description":
    "Recommendations are derived only from verified Semantic Findings; no host action is executed automatically.",
  "console.responseGuidance.refresh": "Refresh response guidance",
  "console.responseGuidance.loading": "Response guidance is loading",
  "console.responseGuidance.loadingDescription":
    "Reading the current Case Evidence-linked projection; no Case, Audit, or file is written.",
  "console.responseGuidance.ready": "Response guidance ready",
  "console.responseGuidance.readyDescription":
    "These recommendations are linked to verified Findings and Evidence refs; operator review is still required.",
  "console.responseGuidance.reviewRequired": "Human review required",
  "console.responseGuidance.reviewRequiredDescription":
    "Some Claims cannot produce a concrete recommendation yet and remain manual-review or follow-up items.",
  "console.responseGuidance.degraded": "Response guidance authority degraded",
  "console.responseGuidance.degradedDescription":
    "Finding authority has integrity warnings; do not use the current guidance as trusted delivery input.",
  "console.responseGuidance.error": "Response guidance read failed",
  "console.responseGuidance.errorDescription":
    "This read did not complete; do not use response guidance until a refresh succeeds.",
  "console.responseGuidance.stale": "Response guidance is stale",
  "console.responseGuidance.staleDescription":
    "The latest refresh failed. The retained projection is reference-only and not current guidance.",
  "console.responseGuidance.summary": "Usable guidance {guidance} · Human review {manual}",
  "console.responseGuidance.notExecuted": "Not executed",
  "console.responseGuidance.operatorDecision": "Operator decision required",
  "console.responseGuidance.basis": "Claim {claimId} · Evidence {evidence}",
  "console.responseGuidance.coverage": "Targets {targets} · Limitations {limitations}",
  "console.responseGuidance.advisoryTag": "advisory=true",
  "console.responseGuidance.confirmedFactTag": "confirmed_fact=false",
  "console.responseGuidance.empty": "No concrete response guidance is available for this Case.",
  "console.responseGuidance.manualReview": "Human review / follow-up",
  "console.responseGuidance.manualReviewItem": "Claim {claimId}: {reason}",
  "console.responseGuidance.boundary":
    "Guidance does not mean isolation, blocking, termination, cleanup, or Case closure; any host-state change requires a separate decision.",
  "console.responseGuidance.errorDetail": "Check the Case state and retry.",
  "console.responseGuidance.unknownAction": "Response direction requires review",
  "console.responseGuidance.unknownActionSummary":
    "This response semantic is not mapped to the approved catalog; an operator must review the next step.",
  "console.responseGuidance.priority.high": "High priority",
  "console.responseGuidance.priority.normal": "Normal priority",
  "console.responseGuidance.priority.low": "Low priority",
  "console.responseGuidance.priority.unknown": "Priority requires review",
  "console.responseGuidance.unknownPrecondition": "Precondition requires review",
  "console.responseGuidance.unknownReason": "Reason requires review",
  "console.responseGuidance.action.preserveAndContainReview.title":
    "Review preservation and containment",
  "console.responseGuidance.action.preserveAndContainReview.summary":
    "Preserve supporting evidence and have an operator review containment options.",
  "console.responseGuidance.action.closeAttributionEvidenceGap.title":
    "Close the attribution evidence gap",
  "console.responseGuidance.action.closeAttributionEvidenceGap.summary":
    "Collect or verify missing evidence before treating attribution as settled.",
  "console.responseGuidance.action.documentExclusionAndMonitor.title":
    "Document exclusion and monitor",
  "console.responseGuidance.action.documentExclusionAndMonitor.summary":
    "Record why this candidate was excluded and retain the bounded observation for review.",
  "console.responseGuidance.action.remediationReview.title":
    "Review remediation options",
  "console.responseGuidance.action.remediationReview.summary":
    "Review host or control remediation options for this independent security finding.",
  "console.responseGuidance.action.collectConfirmatoryEvidence.title":
    "Collect confirmatory evidence",
  "console.responseGuidance.action.collectConfirmatoryEvidence.summary":
    "Plan bounded follow-up collection to confirm or reject the suspected finding.",
  "console.responseGuidance.action.retainNegativeObservationScope.title":
    "Retain the negative observation scope",
  "console.responseGuidance.action.retainNegativeObservationScope.summary":
    "Keep the bounded no-hit observation and its time window visible in the Case record.",
  "console.responseGuidance.action.retainControlValidation.title":
    "Retain the control validation",
  "console.responseGuidance.action.retainControlValidation.summary":
    "Preserve the tested control result and exact validation window for delivery review.",
  "console.responseGuidance.action.remediateControlGap.title":
    "Review the control gap",
  "console.responseGuidance.action.remediateControlGap.summary":
    "Review corrective options for the control gap observed in the bounded test window.",
  "console.responseGuidance.action.repeatControlValidation.title":
    "Repeat control validation",
  "console.responseGuidance.action.repeatControlValidation.summary":
    "Repeat or extend validation with missing coverage made explicit.",
  "console.responseGuidance.precondition.authorization":
    "Human authorization and host-impact review are required.",
  "console.responseGuidance.precondition.attributionGap":
    "Do not treat attribution as confirmed until the listed limitations are addressed.",
  "console.responseGuidance.precondition.exclusion":
    "Retain the Evidence references and exclusion rationale.",
  "console.responseGuidance.precondition.hostStateDecision":
    "Isolation, blocking, termination, or cleanup requires a separate human decision.",
  "console.responseGuidance.precondition.noCommandInference":
    "Use the existing Evidence and operator workflow; do not infer a command from this item.",
  "console.responseGuidance.precondition.negativeObservation":
    "A no-hit observation does not prove historical absence or host safety.",
  "console.responseGuidance.precondition.testWindow":
    "Effectiveness is limited to the stated test window and coverage.",
  "console.responseGuidance.precondition.rollbackPlan":
    "Any configuration change requires operator authorization and a rollback plan.",
  "console.responseGuidance.precondition.boundedResult":
    "Do not label the control effective or ineffective without a bounded result.",
  "console.responseGuidance.reason.crossCaseOrInvalidAuthority":
    "Cross-Case or invalid authority",
  "console.responseGuidance.reason.unconfirmedOrNonSemantic":
    "Unconfirmed or non-semantic Finding",
  "console.responseGuidance.reason.invalidFindingAuthority":
    "Invalid Finding authority",
  "console.responseGuidance.reason.unsupportedSemantics":
    "Unsupported semantics",
  "console.composer.label": "Describe the investigation objective",
  "console.composer.placeholder":
    "Example: I received a suspicious sign-in alert and only have a screenshot. Guide me from the first check.",
  "console.composer.exampleMessage":
    "Import multi-hop-trace-002 and perform an initial analysis",
  "console.composer.hint":
    "Press Enter to send · Shift+Enter for a new line · paste, drop, or select multiple files.",
  "console.composer.send": "Send to AI",
  "console.composer.example": "Load trace-002 example",
  "console.empty.title": "New to incident investigation? Start in three steps",
  "console.empty.description":
    "Describe what happened, then add whatever material you have. TraceUSB separates conclusions supported by material, unverified judgments, and information that is still missing.",
  "console.pending.approvals": "Pending approvals",
  "console.pending.confirmations": "Pending confirmations",
  "console.pending.attachments": "Materials to process",
  "console.workbench.runStream": "Investigation run stream",
  "console.workbench.runStreamDescription":
    "Plan, tools, evidence, blockers, and next steps for the selected Turn.",
  "console.workbench.actionRail": "Human decisions & inputs",
  "console.workbench.actionRailDescription":
    "Handle attachments, direction confirmations, and high-risk actions here; these states are not Evidence.",
  "console.workbench.turnInspector": "Turn inspector",
  "console.workbench.turnInspectorDescription":
    "Select and inspect terminal Turns from current-case durable authority.",
  "console.history.turns": "History turns",
  "console.history.view": "View",
  "console.error.turnFailed": "Agent Turn failed",
  "console.error.confirmation": "Operator Confirmation error",
  "console.error.actionApproval": "High-risk Action Approval error",
  "console.error.attachment": "Case material error",
  "console.error.polling": "Agent Run polling failed",
  "console.error.runRecovery": "Agent Run recovery failed",
  "console.error.historyRecovery": "Durable Agent Run history recovery failed",
  "console.error.chatRequest": "Agent Chat request failed",
  "console.error.confirmationResolve": "Operator Confirmation resolution failed",
  "console.error.approvalResolve": "Action Approval resolution failed",
  "console.error.attachmentUpload": "Case material upload failed",
  "console.error.terminalMissing": "Terminal Agent Run is missing its durable result",
  "console.error.crossCaseRun":
    "The Agent Run does not belong to the current case; recovery was rejected",
  "console.error.inputRequired": "Enter an investigation objective",
  "console.error.operatorLabelRequired":
    "A self-declared operator label is required.",
  "console.error.confirmationAuthority":
    "{count} Confirmations were hidden due to authority conflicts",
  "console.error.approvalAuthority":
    "{count} Action Approvals were hidden due to authority conflicts",
  "console.error.attachmentRefreshAfterTurn":
    "The Agent Turn ended, but attachment state refresh failed",
  "console.error.confirmationRefreshAfterTurn":
    "The Agent Turn ended, but Confirmation state refresh failed",
  "console.error.approvalRefreshAfterTurn":
    "The Agent Turn ended, but Action Approval state refresh failed",
  "console.error.confirmationRefreshAfterResolve":
    "Authority refresh failed after Confirmation resolution",
  "console.error.approvalRefreshAfterResolve":
    "Authority refresh failed after Action Approval resolution",
  "console.run.accepted": "{runId} was accepted and is investigating in the background",
  "console.run.completed": "{id} completed the Runtime Agent Turn",
  "console.run.ended": "{id} ended with status {status}",
  "console.run.continuationTitle":
    "The operator decision is durable; the requested action was not executed",
  "console.run.continuationDescription":
    "Only an explicit continuation starts a new Run; that Run must call confirmation_status_read first.",
  "console.run.continue": "Continue investigation",
  "console.run.retryPrepared":
    "Exact-retry guidance is in the composer; no new Run has started.",
  "console.approval.title": "High-risk action approvals",
  "console.approval.summary":
    "{count} pending; an Action Approval is a one-action, one-use, 30-minute workflow/security state, not Evidence or confirmed fact. The operator label is self-declared, not authenticated identity.",
  "console.approval.refresh": "Refresh approvals",
  "console.approval.empty": "No High-risk Action Approval exists for the current case.",
  "console.approval.listFailed": "Action Approval list failed",
  "console.approval.recorded":
    "{id} was recorded as {status}; no action was executed automatically",
  "console.approval.resolveTitle": "{decision} {id}",
  "console.approval.approve": "Approve",
  "console.approval.reject": "Reject",
  "console.approval.confirmApprove": "Confirm approval",
  "console.approval.confirmReject": "Confirm rejection",
  "console.approval.operatorLabelTitle": "Self-declared operator label",
  "console.approval.operatorLabelDescription":
    "This label is not login identity, an RBAC subject, a digital signature, or dual control. Approval covers only the current action digest, may be consumed once within 30 minutes, and resolution does not start a Run or execute a Command.",
  "console.approval.operatorLabel": "operator_label (required)",
  "console.approval.operatorLabelPlaceholder": "Example: local-operator",
  "console.approval.note": "Decision note (optional)",
  "console.approval.notePlaceholder": "Record the reason for approval or rejection",
  "console.approval.orphanedDescription":
    "This record cannot be approved, consumed, or used as Command execution authority.",
  "console.approval.authorityMissing": "Action Approval authority missing",
  "console.approval.approvedNotExecuted": "Approved but not executed",
  "console.approval.consumed": "Consumed · {status}",
  "console.approval.resultPending": "result pending/unknown",
  "console.approval.command": "Command",
  "console.approval.evidence": "Evidence",
  "console.approval.consumingSource": "Consuming source",
  "console.approval.notRecorded": "not recorded",
  "console.approval.unknown": "unknown",
  "console.approval.status": "Action Approval {status}",
  "console.approval.actionDigest": "Action digest",
  "console.approval.sourceRun": "Source Run",
  "console.approval.sourceToolCall": "Source ToolCall",
  "console.approval.unknownTarget": "Unknown target",
  "console.approval.oneAction": "One action",
  "console.approval.oneUse": "One use",
  "console.approval.commandPreview": "Bounded command preview",
  "console.approval.expires":
    "Expires: {expires}; approval does not start a Run automatically.",
  "console.approval.prepareRetry": "Prepare exact-retry guidance",
  "console.approval.unusable": "This approval cannot authorize execution.",
  "console.approval.workflowState": "workflow/security state",
  "console.approval.notConfirmed": "not confirmed fact",
  "console.approval.selfDeclared": "operator label is self-declared",
  "console.confirmation.title": "Operator confirmations",
  "console.confirmation.summary":
    "{count} pending; a decision is workflow state, not Evidence, a Claim, or confirmed fact.",
  "console.confirmation.refresh": "Refresh confirmations",
  "console.confirmation.empty": "No operator confirmation exists for the current case.",
  "console.confirmation.listFailed": "Operator confirmation list failed",
  "console.confirmation.recorded": "{id} was recorded as {status}",
  "console.confirmation.orphanedDescription":
    "This record is not valid operator decision authority and will not execute the requested action.",
  "console.confirmation.authorityMissing":
    "Confirmation source authority missing",
  "console.confirmation.defaultQuestion": "Operator confirmation",
  "console.confirmation.requestedAction": "Requested action",
  "console.confirmation.sourceRun": "Source Run",
  "console.confirmation.sourceToolCall": "Source ToolCall",
  "console.confirmation.immutableDecision":
    "Immutable operator decision: {status}",
  "console.confirmation.workflowState": "workflow state",
  "console.confirmation.notConfirmed": "not confirmed fact",
  "console.confirmation.noNote": "No operator note was provided.",
  "console.attachment.title": "Case materials",
  "console.attachment.summary":
    "Files pasted, dropped, or selected in the conversation are saved to the current Case with SHA256 and Audit first; an Evidence ID appears after import.",
  "console.attachment.upload": "Upload investigation attachment",
  "console.attachment.refresh": "Refresh status",
  "console.attachment.empty": "No material has been added from the conversation yet.",
  "console.attachment.listFailed": "Case material list failed",
  "console.attachment.staged":
    "{filename} was added to the current Case",
  "console.attachment.awaitingImport":
    "Saved with SHA256 and Audit; waiting for AI to turn it into Evidence.",
  "console.attachment.importing":
    "Becoming Evidence; wait for the current processing step to finish.",
  "console.attachment.imported": "Imported as {evidenceId}",
  "console.attachment.importedMissing":
    "Imported, but Evidence linkage is incomplete.",
  "console.attachment.unknown":
    "Import outcome is unknown; an operator must verify Evidence and Audit.",
  "console.attachment.invalid":
    "Attachment integrity is invalid and must not be retried automatically.",
  "console.attachment.status.staged": "Added · waiting for AI import",
  "console.attachment.status.importing": "Becoming Evidence",
  "console.attachment.status.imported": "Evidence ready",
  "console.attachment.status.outcome_unknown": "Outcome needs review",
  "console.attachment.status.invalid": "Material unavailable",
  "console.attachment.dropTitle": "Drop to add material",
  "console.attachment.dropDescription":
    "Files upload to the current Case and are not sent to MiniMax automatically.",
  "console.attachment.intakeError": "This material batch cannot be added",
  "console.attachment.queueTitle": "Upload queue · {count}",
  "console.attachment.queue.queued": "Waiting to upload",
  "console.attachment.queue.uploading": "Uploading",
  "console.attachment.queue.error": "Upload failed",
  "console.attachment.controlsLoading": "Loading material upload controls…",
  "console.attachment.waitForUploads":
    "Wait for material uploads and ZIP purpose selection to finish before sending to AI.",
  "console.attachment.defaultDraft":
    "Import and perform an initial analysis of the Case material I just added.",
  "console.attachment.cancelQueued": "Cancel upload of {filename}",
  "console.attachment.dismissFailed": "Dismiss failure for {filename}",
  "console.attachment.failureRecovery":
    "After a failed upload, refresh Case materials to check whether it was saved before adding it again; this avoids duplicates when the outcome is uncertain.",
  "console.attachment.caseMaterials": "Current Case materials",
  "console.attachment.currentTurnTitle": "Materials for this message",
  "console.attachment.currentTurnDescription":
    "These refs are sent with this message. Removing a ref does not delete Case material, Evidence, or Audit.",
  "console.attachment.currentTurnCount": "{count} item(s)",
  "console.attachment.removeFromTurn": "Remove {filename} from this message",
  "console.attachment.turnSelectionFull":
    "A message can reference at most {max} materials. Remove one before adding another.",
  "console.attachment.addToTurn": "Add to this message",
  "console.attachment.selectedForTurn": "Attached",
  "console.attachment.turnReceipt": "This message referenced {count} material item(s)",
  "console.attachment.tooMany":
    "Add at most {max} files at once; {count} files were selected.",
  "console.attachment.duplicatesSkipped": "Skipped {count} duplicate selection(s)",
  "console.attachment.zeroByte": "{filename} is empty and was not uploaded.",
  "console.attachment.fileTooLarge":
    "{filename} exceeds the {max} per-file limit and was not uploaded.",
  "console.attachment.batchTooLarge":
    "This batch is {size}, above the {max} intake limit. Add it in smaller batches.",
  "console.attachment.zipIntentTitle": "How should this ZIP be handled?",
  "console.attachment.zipIntentQuestion":
    "{filename} may be an ordinary archive, an Evidence Bundle, or a YARA Ruleset. Choose its purpose.",
  "console.attachment.zipIntentConfirm": "Add with this purpose",
  "console.attachment.zipIntentSkip": "Skip this file",
  "console.attachment.zipIntent.archive": "Inspect the archive safely",
  "console.attachment.zipIntent.archiveDescription":
    "Keep it as one archive and read only a bounded inventory without expanding member content.",
  "console.attachment.zipIntent.bundle": "Import an Evidence Bundle",
  "console.attachment.zipIntent.bundleDescription":
    "Safely extract supported ordinary files and create Evidence and Audit for each.",
  "console.attachment.zipIntent.ruleset": "Use as a YARA Ruleset",
  "console.attachment.zipIntent.rulesetDescription":
    "Validate the strict Ruleset Pack contract for a later YARA-X scan.",
  "console.attachment.zipIntentBoundary":
    "TraceUSB never guesses from the .zip extension alone; this choice controls only the bounded handling of this file.",
  "console.attachment.zipArchiveDraft":
    "Import and analyze {filename} as a safe archive inventory; do not expand it as an Evidence Bundle.",
  "console.attachment.zipRulesetDraft":
    "Import {filename} as a YARA Ruleset; do not handle it as an ordinary archive or Evidence Bundle.",
  "console.attachment.bundleImported":
    "{filename} imported {count} Evidence item(s)",
  "console.attachment.bundleDraft":
    "Evidence Bundle {filename} imported {count} Evidence item(s) and skipped {skipped}. Review the message material tray and continue with the refs that remain attached.",
  "handoff.title": "Offline Investigation Handoff",
  "handoff.compactDescription":
    "Carry the complete case to an online computer or another TraceUSB installation.",
  "handoff.sensitiveTitle": "The Handoff contains the complete raw case",
  "handoff.sensitiveDescription":
    "The ZIP includes Raw Evidence, screenshots, commands and output, the database, reports, and investigation history. Store it only on trusted media and share it only with authorized people.",
  "handoff.boundaryTitle": "Generated locally without MiniMax",
  "handoff.boundaryDescription":
    "Open JSON and bilingual READMEs support human or third-party AI review; the embedded same-version Case Archive supports TraceUSB restore. External AI advice does not automatically become a confirmed fact.",
  "handoff.localNoLlm": "LOCAL / NO LLM",
  "handoff.waitForRunTitle": "Wait for the current Agent Run to finish",
  "handoff.waitForRunDescription":
    "Export is disabled until the current Turn finishes so changing ToolCall, Command, or database state is not captured.",
  "handoff.operationFailed": "Offline Investigation Handoff operation failed",
  "handoff.retry": "Retry",
  "handoff.export": "Export Offline Handoff",
  "handoff.refresh": "Refresh history",
  "handoff.exported": "Offline Investigation Handoff generated",
  "handoff.exportFailed": "Failed to generate Offline Investigation Handoff",
  "handoff.historyFailed": "Failed to load Offline Handoff history",
  "handoff.caseMismatch": "Handoff authority does not match the Active Case; export stopped safely.",
  "handoff.gate.ready": "The current Case state is verified; Handoff export is available.",
  "handoff.gate.loading": "Verifying the current Case state; please wait.",
  "handoff.gate.error": "The current Case state could not be read; Handoff export is disabled.",
  "handoff.gate.caseMismatch": "The current Case state is not verified; Handoff export is disabled.",
  "handoff.gate.authorityUnknown": "The current Run authority cannot be proven terminal; Handoff export is disabled.",
  "handoff.history": "Handoff history",
  "handoff.historyCount": "Showing {returned} of {total}",
  "handoff.loading": "Loading Handoff history…",
  "handoff.empty": "No Offline Investigation Handoff has been generated",
  "handoff.historyTruncated":
    "This list is truncated; refresh or use the API to retrieve more history.",
  "handoff.confirmTitle": "Confirm complete case Handoff export",
  "handoff.confirmAction": "Confirm and export",
  "handoff.cancel": "Cancel",
  "handoff.confirmSensitiveTitle": "This file may contain sensitive customer data",
  "handoff.confirmSensitiveDescription":
    "TraceUSB does not remove Raw Evidence by default. Export is local and does not upload data; the operator decides whether to provide it to MiniMax or another third-party AI.",
  "handoff.confirmCase": "Case to export",
  "handoff.confirmBoundary":
    "Do not modify this case from another window during export. A target with the same Case ID will reject overwrite.",
  "handoff.status": "Status: {status}",
  "handoff.status.ready": "Ready to download",
  "handoff.status.invalidPath": "Invalid path",
  "handoff.status.incomplete": "Incomplete files",
  "handoff.status.invalidManifest": "Invalid manifest",
  "handoff.status.unverifiedAudit": "Audit authority unverified",
  "handoff.status.integrityMetadataMismatch": "Integrity metadata mismatch",
  "handoff.status.unknown": "Unknown status ({status})",
  "handoff.readiness": "Continuation readiness: {status}",
  "handoff.readiness.ready": "Ready to continue",
  "handoff.readiness.reviewRequired": "Manual review required",
  "handoff.readiness.unavailable": "Unavailable",
  "handoff.readiness.unknown": "Unknown readiness ({status})",
  "handoff.readiness.title": "Review before continuing",
  "handoff.readiness.nextActions": "Suggested actions: {actions}",
  "handoff.readiness.refs": "Related refs: Claim {claims}; Evidence {evidence}",
  "handoff.readiness.reason.integrityDeferred": "Handoff integrity has not been fully verified.",
  "handoff.readiness.reason.noHandoff": "No handoff has been exported yet.",
  "handoff.readiness.reason.noVerifiedClaims": "No Evidence-backed verified Claim is available.",
  "handoff.readiness.reason.advisoryFindings": "Advisory Findings still require human review.",
  "handoff.readiness.reason.openHypotheses": "Open investigation hypotheses remain.",
  "handoff.readiness.reason.openBlockers": "The Case still has open blockers.",
  "handoff.readiness.reason.snapshotWarnings": "The open snapshot contains validation or scope warnings.",
  "handoff.readiness.reason.reviewWarnings": "Investigation Review contains warnings.",
  "handoff.readiness.reason.runHistoryTruncated": "Agent Run History is a bounded convenience index.",
  "handoff.readiness.reason.invalidClaimAuthority": "Invalid Claim authority requires review.",
  "handoff.readiness.reason.artifactUnavailable": "Handoff structure or integrity verification failed.",
  "handoff.readiness.reason.unknown": "Review required: {code}",
  "handoff.readiness.action.export": "Export an offline investigation Handoff",
  "handoff.readiness.action.continue": "Continue in same-version TraceUSB",
  "handoff.readiness.action.verifyIntegrity": "Verify Handoff integrity first",
  "handoff.readiness.action.collectClaim": "Collect and verify an Evidence-backed Claim",
  "handoff.readiness.action.reviewAdvisory": "Review advisory Findings",
  "handoff.readiness.action.reviewHypotheses": "Review open hypotheses",
  "handoff.readiness.action.resolveBlockers": "Resolve open blockers",
  "handoff.readiness.action.reviewWarnings": "Review Handoff warnings",
  "handoff.readiness.action.reviewInvalidAuthority": "Review invalid Claim authority",
  "handoff.readiness.action.restoreArchive": "Restore the complete Case Archive for full history",
  "handoff.readiness.action.reexport": "Repair and re-export the Handoff",
  "handoff.readiness.action.unknown": "Execute: {code}",
  "handoff.warning.handoffPathInvalid":
    "The Handoff path is invalid or is not a trusted direct child.",
  "handoff.warning.manifestMissing": "manifest.json is missing.",
  "handoff.warning.snapshotMissing": "The open case snapshot is missing.",
  "handoff.warning.readmeZhMissing": "The Chinese README is missing.",
  "handoff.warning.readmeEnMissing": "The English README is missing.",
  "handoff.warning.zipMissing": "The Handoff ZIP is missing.",
  "handoff.warning.manifestInvalid":
    "manifest.json failed format or identity validation.",
  "handoff.warning.auditAuthorityMissing":
    "The unique export Audit authority is missing.",
  "handoff.warning.auditAuthorityAmbiguous":
    "Multiple export Audit authorities were found, so authority is ambiguous.",
  "handoff.warning.auditAuthorityInvalid":
    "The export Audit authority payload is invalid.",
  "handoff.warning.manifestShaMismatch":
    "The Manifest SHA256 does not match the Audit authority.",
  "handoff.warning.auditPathMismatch":
    "The Handoff path does not match the Audit authority.",
  "handoff.warning.integrityVerificationFailed":
    "Handoff integrity or nested Archive verification failed.",
  "handoff.warning.unknown": "Unknown validation warning: {code}",
  "handoff.validationWarningTitle":
    "This Handoff is not currently available for download",
  "handoff.missing": "missing",
  "handoff.fileCount": "{count} files",
  "handoff.sha256": "SHA256: {hash}",
  "handoff.snapshotCounts":
    "Evidence {evidence} · Tasks {tasks} · Commands {commands} · Verified Claims {claims}",
  "handoff.downloadZip": "Download Handoff ZIP",
  "handoff.downloadSnapshot": "Open case snapshot",
  "handoff.downloadReadmeZh": "README Chinese",
  "handoff.downloadReadmeEn": "README English",
  "handoff.downloadManifest": "Download manifest.json",
  "console.turn.userMessage": "User objective",
  "console.turn.openArtifact": "Open Turn Artifact",
  "console.turn.context": "Server-verified context: {count} turns",
  "console.turn.truncated": "Truncated: {counts}",
  "console.turn.plan": "AI plan",
  "console.turn.toolCalls": "Tool Calls",
  "console.turn.evidence": "Evidence",
  "console.turn.evidenceEmpty": "No Evidence refs",
  "console.turn.artifacts": "Artifacts",
  "console.turn.blockers": "Blockers",
  "console.turn.blockersEmpty": "No blocker",
  "console.turn.suggestions": "Next suggestions",
  "console.turnPresentation.evidenceNone": "No verifiable material is cited yet",
  "console.turnPresentation.evidenceCount": "Cites {count} verifiable material item(s)",
  "console.turnPresentation.blockerCount": "{count} information item(s) still needed",
  "console.turnPresentation.blockersTitle": "What is still needed",
  "console.turnPresentation.blocker.customerInput": "More material is needed",
  "console.turnPresentation.blocker.customerInputDescription":
    "Add the original material needed for this investigation. It must still be verified after import.",
  "console.turnPresentation.blocker.unknown": "The investigation cannot continue yet",
  "console.turnPresentation.blocker.unknownDescription":
    "The current record has no specific reason that can be shown safely. Open turn details to review it.",
  "console.turnPresentation.followUpsTitle": "A useful next question",
  "console.turnPresentation.followUp.missingMaterials":
    "List the missing materials by priority and tell me where to obtain each one.",
  "console.turnPresentation.followUp.knownUnknown":
    "Separate what is known from what cannot be confirmed, then give me the highest-priority next step.",
  "console.turnPresentation.followUp.explainEvidence":
    "Explain in plain language which material supports each conclusion.",
  "console.turnPresentation.followUp.nextPriority":
    "Tell me the single highest-priority check now and what material it requires.",
  "console.evidenceResult.title": "Verified results from this turn",
  "console.evidenceResult.boundary":
    "The full AI explanation remains advisory. Only the individual statements below are material-verified.",
  "console.evidenceResult.confirmedCount": "Verified {count}",
  "console.evidenceResult.advisoryCount": "Needs review {count}",
  "console.evidenceResult.confirmedTitle": "What the material supports",
  "console.evidenceResult.advisoryTitle": "What is not confirmed",
  "console.evidenceResult.evidenceLabel": "Basis",
  "console.evidenceResult.relatedEvidenceLabel": "Related material",
  "console.evidenceResult.materialFallback": "Material {index}",
  "console.evidenceResult.openEvidence": "Open {name}",
  "console.evidenceResult.expand": "Show full statement",
  "console.evidenceResult.overflow": "{count} more item(s) are available in Investigation details.",
  "console.runtime.title": "Runtime Agent Run",
  "console.runtime.compactTitle": "Investigation status",
  "console.runtime.runId": "Run ID",
  "console.runtime.threadId": "Thread ID",
  "console.runtime.turnId": "Turn ID",
  "console.runtime.polling":
    "Background investigation is active and polling durable state",
  "console.runtime.paused": "Polling is paused",
  "console.runtime.description":
    "Closing the page does not cancel the Runtime Turn. Refresh and use the Run ID to recover from the durable Store. Cancellation requests cooperative Runtime stop; it does not roll back commands or prove the host is safe.",
  "console.runtime.retry": "Query again",
  "console.runtime.cancel": "Cancel this Run",
  "console.runtime.cancelConfirmTitle": "Cancel the current investigation Run?",
  "console.runtime.cancelConfirmDescription":
    "TraceUSB will record an auditable cancellation request and ask the Runtime to stop cooperatively. Cancellation does not mean the host stopped, a command rolled back, or the host is safe. If the execution boundary cannot be proven, the Run becomes interrupted / outcome unknown and is never retried automatically.",
  "console.runtime.cancelConfirmOk": "Confirm cancel",
  "console.runtime.cancelConfirmDismiss": "Keep running",
  "console.runtime.cancelRequested": "Cancellation requested; waiting for durable Runtime state",
  "console.runtime.cancelUnavailable":
    "No cooperative cancellation channel is available yet. The Run was not marked cancelled; try again later.",
  "console.runtime.cancelFailed": "Cancellation request failed",
  "console.runtime.cancelling": "Cancelling",
  "console.runtime.cancellationPhase": "Cancellation phase: {phase}",
  "console.runtime.phase.requested": "Requested",
  "console.runtime.phase.cancelling": "Cancelling",
  "console.runtime.phase.cancelled": "Cancelled",
  "console.runtime.phase.interrupted": "Interrupted / outcome unknown",
  "console.runtime.phase.completedRace": "Completed race (original preserved)",
  "console.runtime.phase.unavailable": "Cancellation channel unavailable",
  "console.runtime.phase.unknown": "Unknown cancellation phase",
  "console.runtime.cancelledTitle": "Run cancelled",
  "console.runtime.cancelledDescription":
    "Cancellation means Runtime stopped this Run before an unresolved execution boundary was crossed; it does not mean the host stopped, a command rolled back, or the host is safe. No automatic retry, Continue, or replay will occur.",
  "console.runtime.completedRaceTitle": "Run completed; original result preserved",
  "console.runtime.completedRaceDescription":
    "The cancellation request arrived after the Run was already terminal. TraceUSB preserves the original result and does not overwrite, roll back, or re-execute it.",
  "console.runtime.outcomeUnknownTitle": "Run interrupted; outcome requires review",
  "console.runtime.outcomeUnknownDescription":
    "At least one execution boundary could not be proven stopped. TraceUSB will not retry, Continue, or replay automatically; review the ToolCall, Evidence, and Audit before deciding what to do next.",
  "console.runtime.outcomeUnknownToast":
    "Run interrupted without a confirmable terminal result; review the execution boundary first.",
  "console.runtime.failedTitle": "Run did not complete",
  "console.runtime.failedDescription":
    "Runtime returned a failure status. Open investigation details for diagnostics before deciding whether to query again.",
  "console.failureGuidance.runtimeBoundary": "Runtime controlled failure boundary",
  "console.tool.workflowAdvisory":
    "workflow state / advisory / not confirmed fact",
  "console.tool.hypothesisAdvisory":
    "hypothesis / advisory / not confirmed fact",
  "console.tool.graphNode": "Graph Node",
  "console.tool.graphEdges": "Graph Edges",
  "console.tool.arguments": "Arguments",
  "console.tool.audit": "Audit",
  "console.tool.pcapProtocol.title": "Deep PCAP protocol result",
  "console.tool.pcapProtocol.coverage":
    "Current page packets {start}–{end}, {count} projected",
  "console.tool.pcapProtocol.request":
    "Requested from packet {start}, page limit {size}",
  "console.tool.pcapProtocol.hasMore": "Another page is available",
  "console.tool.pcapProtocol.eof": "Capture EOF observed",
  "console.tool.pcapProtocol.scanBoundary":
    "The 250,000-packet scan boundary was reached",
  "console.tool.pcapProtocol.nextPage": "Next page starts at packet {start}",
  "console.tool.pcapProtocol.counts": "Protocol observation counts",
  "console.tool.pcapProtocol.limitations": "Coverage / limitations",
  "console.tool.pcapProtocol.advisory":
    "These are protocol observations from the current completed page only. They do not establish malware, infection, or incident attribution. Zero observations must not be presented as no malicious traffic or historical absence.",
  "console.tool.pcapProtocol.noCounts":
    "No protocol observation counts are available for this result. Interpret it with status, Coverage, and limitations; do not treat it as a safety conclusion.",
  "console.tool.windowsHost.title": "Windows host structured collection",
  "console.tool.windowsHost.host": "Host",
  "console.tool.windowsHost.unknownHost": "Unconfirmed",
  "console.tool.windowsHost.window": "Observed window: {start} to {end}",
  "console.tool.windowsHost.noWindow":
    "No verified observation window is available. Review collector status and the Evidence gap.",
  "console.tool.windowsHost.coverage":
    "Collector Coverage: {requested} requested, {completed} completed, {failed} failed",
  "console.tool.windowsHost.section.processes": "Process snapshot",
  "console.tool.windowsHost.section.tcp_connections":
    "TCP connection snapshot",
  "console.tool.windowsHost.section.services": "Service snapshot",
  "console.tool.windowsHost.rows": "{count} rows / limit {limit}",
  "console.tool.windowsHost.hasMore":
    "Row limit reached; additional records exist",
  "console.tool.windowsHost.evidence": "Evidence",
  "console.tool.windowsHost.command": "Command",
  "console.tool.windowsHost.commandEvidence": "Command Evidence",
  "console.tool.windowsHost.limitations": "Coverage / limitations",
  "console.tool.windowsHost.partialAdvice":
    "Collection is incomplete. Retry the missing section or use Direct Command for supplemental collection; do not present a partial or failed result as complete host forensics.",
  "console.tool.windowsHost.advisory":
    "This is a read-only snapshot of the current host within a bounded observation window. Successful collection, empty rows, and PID joins do not establish host safety, infection, maliciousness, or incident attribution.",
  "console.tool.windowsPersistence.title":
    "Windows persistence structured collection",
  "console.tool.windowsPersistence.advisoryTag":
    "advisory / not confirmed",
  "console.tool.windowsPersistence.adopted": "Recovered existing result",
  "console.tool.windowsPersistence.host": "Host",
  "console.tool.windowsPersistence.unknownHost": "Unconfirmed",
  "console.tool.windowsPersistence.localReadOnly":
    "Local read-only collection",
  "console.tool.windowsPersistence.window":
    "Observed window: {start} to {end}",
  "console.tool.windowsPersistence.noWindow":
    "No verified observation window is available. Review collector status and the Evidence gap.",
  "console.tool.windowsPersistence.coverage":
    "Collector Coverage: {requested} requested, {completed} completed, {failed} failed",
  "console.tool.windowsPersistence.rowLimitReached":
    "At least one section reached its row limit",
  "console.tool.windowsPersistence.loadedHivesBestEffort":
    "Loaded user hive Coverage is best effort",
  "console.tool.windowsPersistence.wmiNamespace": "WMI namespace",
  "console.tool.windowsPersistence.section.scheduled_tasks":
    "Scheduled tasks",
  "console.tool.windowsPersistence.section.startup_commands":
    "Startup commands",
  "console.tool.windowsPersistence.section.run_keys":
    "Run / RunOnce registry values",
  "console.tool.windowsPersistence.section.wmi_persistence":
    "WMI permanent event subscriptions",
  "console.tool.windowsPersistence.rows": "{count} rows / limit {limit}",
  "console.tool.windowsPersistence.hasMore":
    "Row limit reached; additional records exist",
  "console.tool.windowsPersistence.observedAt": "Observed at: {value}",
  "console.tool.windowsPersistence.evidence": "Evidence",
  "console.tool.windowsPersistence.command": "Command",
  "console.tool.windowsPersistence.commandEvidence": "Command Evidence",
  "console.tool.windowsPersistence.commandAudit": "Command Audit",
  "console.tool.windowsPersistence.noSections":
    "No collection section is available for display. Review Tool status and the error code.",
  "console.tool.windowsPersistence.partialAdvice":
    "Persistence collection is incomplete. Use a new ToolCall to collect the missing section or use Direct Command for supplemental collection; do not present a partial or failed result as complete Coverage.",
  "console.tool.windowsPersistence.limitations": "Coverage / limitations",
  "console.tool.windowsPersistence.advisory":
    "This is a read-only snapshot of fixed query surfaces on the current host. Successful collection, empty sections, Run keys, and WMI subscriptions do not establish host safety, infection, maliciousness, or incident attribution. This fixed Coverage does not prove that other persistence mechanisms are absent.",
  "console.tool.authenticode.title":
    "Windows Authenticode offline verification",
  "console.tool.authenticode.advisoryTag":
    "advisory / not a safety verdict",
  "console.tool.authenticode.hresult": "WinTrust HRESULT",
  "console.tool.authenticode.signaturePresent":
    "Embedded signature present",
  "console.tool.authenticode.signatureAbsent":
    "No embedded signature observed",
  "console.tool.authenticode.integrityMatched":
    "Signature matches the current file bytes",
  "console.tool.authenticode.integrityMismatch":
    "Signature does not match the current file bytes",
  "console.tool.authenticode.observedAt": "Verified at: {value}",
  "console.tool.authenticode.noObservationTime":
    "No verified observation time is available.",
  "console.tool.authenticode.noTrustResult":
    "No WinTrust result is available for display. Review Tool status and the error code.",
  "console.tool.authenticode.signer":
    "Primary signer certificate metadata",
  "console.tool.authenticode.subject": "Subject",
  "console.tool.authenticode.issuer": "Issuer",
  "console.tool.authenticode.certificateWindow":
    "Certificate validity: {start} to {end}",
  "console.tool.authenticode.serial": "Serial number",
  "console.tool.authenticode.algorithms": "Algorithm OIDs",
  "console.tool.authenticode.noEku": "No projected EKU",
  "console.tool.authenticode.noSigner":
    "No primary signer certificate metadata is available for this result.",
  "console.tool.authenticode.coverage": "Verification Coverage",
  "console.tool.authenticode.embeddedOnly":
    "Embedded signature only",
  "console.tool.authenticode.offline":
    "Cache only / network retrieval disabled",
  "console.tool.authenticode.noRevocation": "Revocation not checked",
  "console.tool.authenticode.noCatalog":
    "Catalog signature not checked",
  "console.tool.authenticode.primaryOnly": "Primary signature only",
  "console.tool.authenticode.evidenceVerified":
    "Evidence integrity matched before and after verification",
  "console.tool.authenticode.currentHostTrust":
    "Current Windows host trust store",
  "console.tool.authenticode.engine": "Verification engine",
  "console.tool.authenticode.limitations": "Coverage / limitations",
  "console.tool.authenticode.advisory":
    "This result describes only what the current Windows host observed under offline, cache-only, embedded-signature-only verification. valid does not establish file safety, organizational approval, or incident attribution; not_signed does not establish maliciousness. The sample was not executed.",
  "console.tool.imageOcr.title": "Image OCR analysis",
  "console.tool.imageOcr.advisoryTag": "OCR-derived / advisory",
  "console.tool.imageOcr.truncated": "Result bounded and truncated",
  "console.tool.imageOcr.noObservation":
    "No OCR observation is available for display. Review Tool status and the error code.",
  "console.tool.imageOcr.availableLanguages":
    "OCR languages available to the current user: {value}",
  "console.tool.imageOcr.languageCapabilityHint":
    "No Windows OCR language is available to the current user, or the host OCR capability is unavailable. TraceUSB does not install a language pack over the network.",
  "console.tool.imageOcr.decodeFailureHint":
    "Image decoding or format validation failed and no partial OCR result was returned. Review the original Evidence format, integrity, and dimensions for PNG / JPEG.",
  "console.tool.imageOcr.resourceFailureHint":
    "The image or OCR output exceeded a controlled resource bound and no partial OCR result was returned. Use the error code to review file size, pixel count, or output limits.",
  "console.tool.imageOcr.timeoutHint":
    "OCR execution reached its time limit and returned no partial observation. Do not interpret a timeout as absence of text in the source image.",
  "console.tool.imageOcr.cancelledHint":
    "OCR execution was cancelled and returned no partial observation. Do not interpret cancellation as absence of text in the source image.",
  "console.tool.imageOcr.genericFailureHint":
    "OCR execution did not complete and returned no partial observation. Use the error code to review the source Evidence and current host capability; do not interpret failure as absence of text.",
  "console.tool.imageOcr.offline": "Offline Windows Media OCR",
  "console.tool.imageOcr.pngJpegOnly": "PNG / JPEG only",
  "console.tool.imageOcr.currentUserLanguage":
    "Current-user OCR language",
  "console.tool.imageOcr.evidenceVerified":
    "Evidence integrity matched before and after execution",
  "console.tool.imageOcr.engine": "Recognition engine",
  "console.tool.imageOcr.observedAt": "Observed at: {value}",
  "console.tool.imageOcr.textCharacters": "Text characters",
  "console.tool.imageOcr.lines": "Text lines",
  "console.tool.imageOcr.words": "Words",
  "console.tool.imageOcr.angle": "Text angle",
  "console.tool.imageOcr.recognizedText": "Recognized text (copyable)",
  "console.tool.imageOcr.zeroText":
    "The engine recognized no text in this run. This does not prove that the source image contains no readable or meaningful content.",
  "console.tool.imageOcr.lineRegions": "Text lines and region coordinates",
  "console.tool.imageOcr.showingLines":
    "Showing {shown} of {total} returned lines; up to 20 word regions are displayed per line.",
  "console.tool.imageOcr.noLines": "No text line or region is available",
  "console.tool.imageOcr.iocCandidates": "OCR-derived IOC candidates",
  "console.tool.imageOcr.noIocCandidates":
    "No IOC candidate was projected from the recognized text",
  "console.tool.imageOcr.iocReviewWarning":
    "OCR can miss, substitute, or hallucinate characters. Review the original image and verify every IOC candidate through the Evidence and Claim workflow.",
  "console.tool.imageOcr.limitations": "Coverage / limitations",
  "console.tool.imageOcr.advisory":
    "OCR text, coordinates, IOC candidates, zero hits, and successful recognition are advisory observations from the current Windows engine. They do not establish original-image fact, maliciousness, host infection, or incident attribution. The original image Evidence, bytes, and SHA256 remain authoritative.",
  "console.tool.registryHive.title": "Offline Registry Hive analysis",
  "console.tool.registryHive.advisoryTag":
    "Registry observation / advisory",
  "console.tool.registryHive.dirtyTag": "Dirty / recovery required",
  "console.tool.registryHive.truncated": "Result bounded and truncated",
  "console.tool.registryHive.noObservation":
    "No Registry key/value observation is available for display. Review Tool status and the error code.",
  "console.tool.registryHive.preparePackHint":
    "The pinned python-registry Tool Pack is not prepared or the engine is unavailable. Review readiness in Settings and run the local preparation script against a clean repository at the pinned commit.",
  "console.tool.registryHive.repairPackHint":
    "Tool Pack integrity verification failed. Do not fall back to site-packages; remove the invalid Pack and prepare it again from a clean repository at the pinned commit.",
  "console.tool.registryHive.parseFailureHint":
    "Hive header, primary-file, or parser validation failed and no partial key/value result was accepted. Review the original Evidence format, SHA256, and provenance.",
  "console.tool.registryHive.resourceFailureHint":
    "The Hive or parser exceeded a controlled memory or resource bound and no partial observation was accepted. Use the error code to review file size and resource limits.",
  "console.tool.registryHive.outputFailureHint":
    "Parser output exceeded a controlled bound and no partial observation was accepted. Do not interpret an output limit as absence of a key or IOC.",
  "console.tool.registryHive.timeoutHint":
    "Parsing reached its time limit and no partial observation was accepted. Do not interpret a timeout as absence of a key or historical activity.",
  "console.tool.registryHive.cancelledHint":
    "Parsing was cancelled and no partial observation was accepted. Do not interpret cancellation as absence of a key or historical activity.",
  "console.tool.registryHive.genericFailureHint":
    "Registry Hive analysis did not complete and returned no partial observation. Use the controlled error code to review Evidence, the Pack, and current-host capability.",
  "console.tool.registryHive.offlineReadOnly": "Offline · read-only · bounded",
  "console.tool.registryHive.primaryHiveOnly": "Primary Hive only",
  "console.tool.registryHive.noTransactionRecovery": "LOG1 / LOG2 not applied",
  "console.tool.registryHive.evidenceVerified":
    "Evidence integrity matched before and after execution",
  "console.tool.registryHive.engine": "Parser engine",
  "console.tool.registryHive.observedAt": "Observed at: {value}",
  "console.tool.registryHive.hiveHeader":
    "Hive header and recovery status",
  "console.tool.registryHive.checksumValid": "Header checksum valid",
  "console.tool.registryHive.checksumInvalid": "Header checksum invalid",
  "console.tool.registryHive.sequence": "Sequence {first} / {second}",
  "console.tool.registryHive.primaryFile": "Primary file",
  "console.tool.registryHive.nonPrimaryFile": "Not a primary file",
  "console.tool.registryHive.modifiedAt": "Hive modified at: {value}",
  "console.tool.registryHive.dirtyWarningTitle":
    "The base Hive may be stale or inconsistent",
  "console.tool.registryHive.dirtyWarningDescription":
    "Sequence, checksum, or recovery metadata indicates that transaction-log recovery may be required, but v1 did not apply LOG1 / LOG2. Current found, missing, and value results are bounded observations of this base Hive only.",
  "console.tool.registryHive.requestedKeys":
    "Requested key observations",
  "console.tool.registryHive.found": "Found",
  "console.tool.registryHive.missing": "Missing in requested scope",
  "console.tool.registryHive.lastWrite": "Last write: {value}",
  "console.tool.registryHive.subkeys": "Direct subkeys",
  "console.tool.registryHive.values": "Values",
  "console.tool.registryHive.defaultValue": "(Default)",
  "console.tool.registryHive.binaryMetadata":
    "Binary / opaque metadata: {bytes} bytes and SHA256 only",
  "console.tool.registryHive.noReturnedValues":
    "No value projection was returned",
  "console.tool.registryHive.noKeys":
    "No requested-key result is available for display",
  "console.tool.registryHive.missingKeyWarning":
    "Missing means only that this exact key path was not found in the current base-Hive projection. It does not prove historical absence, deletion absence, or absence from another Hive or transaction log.",
  "console.tool.registryHive.iocCandidates":
    "Registry-string-derived IOC candidates",
  "console.tool.registryHive.noIocCandidates":
    "No IOC candidate was projected from bounded Registry strings",
  "console.tool.registryHive.iocReviewWarning":
    "An IOC candidate is only a Registry-string pattern. Validate it against Evidence, its key/value anchor, and the Claim workflow; it is not an automatic maliciousness verdict.",
  "console.tool.registryHive.advisory":
    "Registry keys and values, Run keys, IOC candidates, zero hits, missing keys, and parser success do not establish maliciousness, host infection, persistence, or incident attribution.",
  "console.tool.registryHive.coverageBoundary":
    "v1 reads only 1–8 exact key paths requested by the user. It does not recursively scan the full Hive, apply transaction logs, or return the raw Hive, raw binary values, or host paths.",
  "console.tool.yaraX.title": "Offline YARA-X sample scan",
  "console.tool.yaraX.advisoryTag": "Rule observation / advisory",
  "console.tool.yaraX.noMatchTag": "0 rule matches",
  "console.tool.yaraX.matchCount": "{count} rule matches",
  "console.tool.yaraX.noObservation":
    "No complete YARA-X observation is available. Every partial match was discarded. Review Tool status and the error code.",
  "console.tool.yaraX.preparePackHint":
    "The pinned YARA-X v1.19.0 Tool Pack is not prepared or the Windows x64 engine is unavailable. Review readiness in Settings and run the local preparation script explicitly.",
  "console.tool.yaraX.repairPackHint":
    "YARA-X Tool Pack integrity failed. Do not fall back to the system PATH or another version. Remove the invalid Pack and prepare it again from the pinned official assets.",
  "console.tool.yaraX.rulesetFailureHint":
    "The Ruleset ZIP, manifest, license, payload hash, include policy, or module policy failed. Rebuild it from authorized rules with scripts/build_yara_ruleset_pack.py; do not paste an inline rule or provide a raw path.",
  "console.tool.yaraX.compileFailureHint":
    "The YARA-X compiler or scan failed and no partial match was accepted. Fix the rules without weakening include, module, or resource policy, then import a new yara_ruleset Evidence item.",
  "console.tool.yaraX.memoryFailureHint":
    "The scan exceeded the fixed memory bound and no partial match was accepted. Review sample and Ruleset size; do not interpret a resource failure as zero hits.",
  "console.tool.yaraX.outputFailureHint":
    "Output, matching-rule count, or string-occurrence count exceeded a fixed bound and no partial match was accepted. Narrow the authorized Ruleset and import new Evidence; do not interpret the limit as no match.",
  "console.tool.yaraX.evidenceFailureHint":
    "Current-Case membership, source_type, path, or SHA256 validation failed for the Sample or Ruleset Evidence. Re-import canonical Evidence and start a new ToolCall.",
  "console.tool.yaraX.timeoutHint":
    "The scan reached its time limit and no partial match was accepted. Do not interpret timeout as zero hits or sample safety.",
  "console.tool.yaraX.cancelledHint":
    "The scan was cancelled and no partial match was accepted. Do not interpret cancellation as zero hits or sample safety.",
  "console.tool.yaraX.genericFailureHint":
    "The YARA-X scan did not complete and returned no partial observation. Use the controlled error code to review both Evidence items, the Tool Pack, and resource bounds.",
  "console.tool.yaraX.offlineStatic": "Offline · static · bounded",
  "console.tool.yaraX.twoEvidenceGate": "Sample + Ruleset two-Evidence Gate",
  "console.tool.yaraX.noMatchedBytes": "Matched bytes are not returned",
  "console.tool.yaraX.unsignedEngine": "Upstream engine binary is unsigned",
  "console.tool.yaraX.engine": "Scan engine",
  "console.tool.yaraX.evidenceAndRuleset": "Evidence and Ruleset provenance",
  "console.tool.yaraX.sampleEvidence": "Sample Evidence",
  "console.tool.yaraX.rulesetEvidence": "Ruleset Evidence",
  "console.tool.yaraX.rulesetSource":
    "Source: {kind} · revision {revision}",
  "console.tool.yaraX.license": "License declaration: {value}",
  "console.tool.yaraX.ruleFiles": "{count} rule files · {bytes} bytes",
  "console.tool.yaraX.operatorDeclarationTitle":
    "Ruleset provenance and license are operator declarations",
  "console.tool.yaraX.operatorDeclarationDescription":
    "TraceUSB verifies Pack structure and hashes, but does not establish upstream identity, rule quality, license compatibility, or a legal conclusion. The first source-only release also excludes this engine binary and third-party Rulesets.",
  "console.tool.yaraX.matches": "Matching rules and string anchors",
  "console.tool.yaraX.ruleMatch": "Rule match",
  "console.tool.yaraX.offset": "Offset {value}",
  "console.tool.yaraX.length": "Length {value}",
  "console.tool.yaraX.noStringAnchors":
    "This match returned no string anchor. Matched bytes are never returned.",
  "console.tool.yaraX.noMatches":
    "The current Ruleset returned no match within this complete Coverage",
  "console.tool.yaraX.coverage": "Coverage and fixed execution bounds",
  "console.tool.yaraX.sampleBytes": "Sample {value} bytes",
  "console.tool.yaraX.ruleFilesCount": "{value} rule files",
  "console.tool.yaraX.stringLimit": "String occurrence limit {value}",
  "console.tool.yaraX.namespace": "Namespace: {value}",
  "console.tool.yaraX.fixedPolicy":
    "Fixed single sample, one thread, no include, external variables, or module data, no network, and no sample execution or unpacking. A truncated result cannot be completed.",
  "console.tool.yaraX.noMatchBoundaryTitle":
    "Zero matches do not prove safety or historical absence",
  "console.tool.yaraX.noMatchBoundaryDescription":
    "This means only that the pinned Ruleset did not match the current sample bytes within this Coverage. It does not prove sample safety, absence of infection, absence of historical malicious activity, or absence under other detection rules.",
  "console.tool.yaraX.matchBoundaryTitle":
    "A rule match is not a malware or infection verdict",
  "console.tool.yaraX.matchBoundaryDescription":
    "A match means only that the current rule observed a pattern in the current sample bytes. Ruleset provenance, sample provenance, other Evidence, and the Claim and Review workflow are still required for an evidence-constrained investigation conclusion.",
  "console.tool.safeArchive.title": "Safe archive inventory",
  "console.tool.safeArchive.metadataOnly": "archive structure metadata only",
  "console.tool.safeArchive.evidence": "Evidence",
  "console.tool.safeArchive.members": "Members",
  "console.tool.safeArchive.files": "Files",
  "console.tool.safeArchive.directories": "Directories",
  "console.tool.safeArchive.links": "Link entries",
  "console.tool.safeArchive.encrypted": "Encrypted",
  "console.tool.safeArchive.nested": "Nested candidates",
  "console.tool.safeArchive.unsafePaths": "Unsafe paths",
  "console.tool.safeArchive.unsupported": "Unsupported methods",
  "console.tool.safeArchive.collisions": "Path collision groups",
  "console.tool.safeArchive.localHeaderIssues": "Local header mismatches",
  "console.tool.safeArchive.declaredSize":
    "Declared size: {compressed} compressed / {uncompressed} uncompressed",
  "console.tool.safeArchive.maxRatio": "Maximum declared ratio: {ratio}",
  "console.tool.safeArchive.centralDirectoryComplete":
    "Central-directory Coverage complete",
  "console.tool.safeArchive.centralDirectoryIncomplete":
    "Central-directory Coverage incomplete",
  "console.tool.safeArchive.localHeadersConsistent": "Local headers consistent",
  "console.tool.safeArchive.localHeadersInconsistent": "Local header differences found",
  "console.tool.safeArchive.coverage":
    "Coverage: {returned}/{total} members projected; first {shown} shown",
  "console.tool.safeArchive.truncated": "Member list is bounded and truncated",
  "console.tool.safeArchive.controlledFailure":
    "Archive inventory did not complete. Use the controlled error code to review format, integrity, or resource bounds. No member was extracted.",
  "console.tool.safeArchive.extractionBlocked":
    "Metadata conditions that block automatic extraction were observed. TraceUSB extracted no member.",
  "console.tool.safeArchive.extractionNotConfirmed":
    "No extraction blocker was observed, but safe extraction has not been confirmed.",
  "console.tool.safeArchive.memberList": "Bounded member metadata",
  "console.tool.safeArchive.noMembers":
    "No member metadata is available for display. Zero members is not a safety conclusion.",
  "console.tool.safeArchive.kind.file": "File",
  "console.tool.safeArchive.kind.directory": "Directory",
  "console.tool.safeArchive.kind.link": "Link entry",
  "console.tool.safeArchive.memberSize":
    "{compressed} compressed / {uncompressed} uncompressed",
  "console.tool.safeArchive.method": "Method: {method}",
  "console.tool.safeArchive.flag.encrypted": "Encrypted",
  "console.tool.safeArchive.flag.nested": "Nested candidate",
  "console.tool.safeArchive.flag.pathIssue": "Path issue",
  "console.tool.safeArchive.flag.collision": "Path collision",
  "console.tool.safeArchive.flag.localHeaderIssue": "Local header difference",
  "console.tool.safeArchive.flag.dataDescriptor": "Data descriptor not validated",
  "console.tool.safeArchive.flag.unsupported": "Unsupported by inventory",
  "console.tool.safeArchive.limitations": "Coverage / limitations",
  "console.tool.safeArchive.advisory":
    "This result covers ZIP central-directory, local-header, and bounded layout metadata only and does not read or extract member content. Local-header consistency, filenames, extensions, encryption flags, zero members, and parser success do not establish malware, safety, infection, or incident attribution.",
  "console.artifact.empty": "No Artifact refs",
  "console.artifact.open": "Open Artifact",
  "evidenceSearch.title": "Evidence Search",
  "evidenceSearch.subtitle":
    "Search matches locate raw Evidence and do not establish a confirmed fact.",
  "evidenceSearch.refreshSourceTypes": "Refresh source types",
  "evidenceSearch.boundaryTitle": "Read-only retrieval",
  "evidenceSearch.boundaryDescription":
    "Evidence Search reads metadata, IOC summaries, and bounded raw content. It does not write Graph, Task, or Audit state and does not call MiniMax.",
  "evidenceSearch.queryRequired": "Enter a search term",
  "evidenceSearch.allSources": "All source types",
  "evidenceSearch.search": "Search",
  "evidenceSearch.searchFailed": "Evidence Search failed",
  "evidenceSearch.searchFailedFallback": "evidence search failed",
  "evidenceSearch.empty":
    "Enter a term to search Evidence in the current Active Case.",
  "evidenceSearch.traceabilityDrawer": "Traceability inspector",
  "evidenceSearch.traceabilityFailed": "Traceability retrieval failed",
  "evidenceSearch.traceabilityFailedFallback": "evidence traceability failed",
  "evidenceSearch.traceabilityEmpty":
    "Select Evidence to inspect its traceability.",
  "evidenceSearch.scanSummary": "Scan summary",
  "evidenceSearch.matchedEvidence": "{count} matched Evidence",
  "evidenceSearch.scannedEvidence": "{count} scanned",
  "evidenceSearch.skippedEvidence": "{count} skipped",
  "evidenceSearch.truncated": "truncated",
  "evidenceSearch.skippedTitle": "Skipped Evidence",
  "evidenceSearch.noMatches": "No matching Evidence",
  "evidenceSearch.traceability": "View traceability",
  "evidenceSearch.openRaw": "Open raw Evidence",
  "evidenceSearch.matchedField": "Matched field: {field}",
  "evidenceSearch.rawSnippetsNone": "Raw Snippets: none",
  "evidenceSearch.rawSnippets": "Raw Snippets",
  "evidenceSearch.snippetLine": "{source} line {line}",
  "evidenceSearch.sourceType": "Source Type",
  "evidenceSearch.storedRelPath": "Stored Relative Path",
  "evidenceSearch.confirmedFacts": "Confirmed Facts",
  "evidenceSearch.confirmedFactsEmpty": "No Confirmed Facts",
  "evidenceSearch.hypotheses": "Hypotheses",
  "evidenceSearch.hypothesesEmpty": "No Hypotheses",
  "evidenceSearch.deterministicExplanation": "Deterministic explanation",
  "report.title": "Investigation progress and report",
  "report.subtitle":
    "Progress Notes preserve context, blockers, and next steps. Final Reports export only auditable case material.",
  "report.source.sample": "Progress Note sample",
  "report.source.session": "Latest Progress Note from this session",
  "report.source.case": "Current case Progress Note",
  "report.source.saved": "Saved Progress Note Artifact",
  "report.refresh": "Refresh",
  "report.saveArtifact": "Save Artifact",
  "report.generateDraft": "Generate Final Report Draft",
  "report.exportDocx": "Export DOCX",
  "report.exportPdf": "Export PDF",
  "report.boundary":
    "Current case_id: {caseId}. The progress record separates confirmed facts, current assessments, hypotheses, and Evidence references; it does not replace the final client report.",
  "report.progressSaved": "Progress Note saved to disk",
  "report.draftSaved": "Final Report Draft saved to disk",
  "report.docxSaved": "Final Report DOCX saved to disk",
  "report.pdfSaved": "Final Report PDF saved to disk",
  "report.loadFailed": "Unable to load investigation progress",
  "report.retry": "Retry",
  "report.draftPreview": "Final Report Draft preview",
  "report.progressSaveSuccess": "Progress Note saved",
  "report.draftGenerateSuccess": "Final Report Draft generated",
  "report.docxExportSuccess": "Final Report DOCX exported",
  "report.pdfExportSuccess": "Final Report PDF exported",
  "report.progressRequestFailed": "progress note request failed",
  "report.progressSaveFailed": "progress note artifact save failed",
  "report.draftSaveFailed": "final report draft save failed",
  "report.docxExportFailed": "final report docx export failed",
  "report.pdfExportFailed": "final report pdf export failed",
  "report.delivery.eyebrow": "CASE DELIVERY · AUDITABLE DELIVERY",
  "report.delivery.title": "Case Delivery Workspace",
  "report.delivery.subtitle":
    "Complete a delivery using trusted Review, Report, response guidance, and offline handoff states; every action is explicit.",
  "report.delivery.loading": "Loading case delivery status…",
  "report.delivery.unavailable": "Case delivery status is unavailable",
  "report.delivery.authorityMismatch": "Delivery authority does not match the Active Case; display stopped safely.",
  "report.delivery.refresh": "Refresh case delivery status",
  "report.delivery.nextStep": "Recommended next step",
  "report.delivery.noAction": "No automatically executable next step is available",
  "report.delivery.operatorReview": "Operator review required",
  "report.delivery.operatorReviewDescription":
    "Readiness is an advisory projection; it does not confirm facts, execute response actions, or replace final delivery review.",
  "report.delivery.actionsTitle": "Delivery actions",
  "report.delivery.actionsDescription":
    "Generate and export one item at a time in the recommended order; opening this page never writes to the case.",
  "report.delivery.explicitActions": "Explicit actions",
  "report.delivery.notExecuted": "Response guidance is not executed",
  "report.delivery.notExecutedDescription":
    "Response Guidance is Evidence-linked advisory only. Isolation, blocking, process termination, cleanup, and other host-state changes require a separate operator decision.",
  "report.delivery.chooseFormat": "Choose DOCX or PDF, then explicitly export the report.",
  "report.delivery.contextTitle": "Investigation context and artifact preview",
  "report.delivery.boundary":
    "Current case: {caseId}. Green only means the existing trust consumer verified the material; advisory=true, confirmed_fact=false, and response guidance is not executed automatically.",
  "graph.title": "Investigation Graph",
  "graph.subtitle":
    "Read Graph, Evidence, Task, and Command state from persistent case.db and recover it after a page refresh.",
  "graph.caseIdRequired": "Enter a case_id",
  "graph.load": "Load Graph",
  "graph.refreshCases": "Refresh case list",
  "graph.loadFailed": "Case retrieval failed",
  "graph.requestFailed": "case graph request failed",
  "graph.empty": "No case Graph has been loaded",
  "graph.view": "Graph view",
  "graph.nodes": "{count} nodes",
  "graph.edges": "{count} edges",
  "graph.persistedRead": "persisted read",
  "graph.runCorrelation": "Run Triage Correlation",
  "graph.commitCorrelation": "Commit to Graph",
  "graph.runPersistence": "Run Persistence Analysis",
  "graph.commitPersistence": "Commit Persistence Graph",
  "graph.caseStatus": "Case status",
  "graph.taskStatus": "Task status",
  "graph.commandChain": "Command chain",
  "graph.commandsPersisted": "{count} commands persisted",
  "graph.correlationRequestFailed": "triage correlation request failed",
  "graph.correlationCommitFailed": "triage correlation commit failed",
  "graph.correlationFailed": "Triage Correlation failed",
  "graph.correlationPreview": "Triage Correlation preview",
  "graph.matches": "{count} matches",
  "graph.blockers": "{count} blockers",
  "graph.correlationEmpty": "No IOC connection match",
  "graph.correlationBlockers": "Correlation blockers",
  "graph.persistenceRequestFailed": "persistence analysis request failed",
  "graph.persistenceCommitFailed": "persistence analysis commit failed",
  "graph.persistenceFailed": "Persistence Analysis failed",
  "graph.persistencePreview": "Persistence Analysis preview",
  "graph.confirmedMatchesCount": "{count} Confirmed Matches",
  "graph.hypothesesCount": "{count} Hypotheses",
  "graph.blockersCount": "{count} Blockers",
  "graph.confirmedMatches": "Confirmed Matches",
  "graph.confirmedMatchesEmpty": "No confirmed persistence match",
  "graph.hypotheses": "Hypotheses",
  "graph.hypothesesEmpty": "No persistence hypothesis",
  "graph.blockersTitle": "Blockers",
  "graph.blockersEmpty": "No Persistence Analysis blocker",
  "graph.evidenceSnapshot": "Evidence snapshot",
  "graph.evidenceTableScrollLabel": "Evidence table; scroll horizontally to view all columns",
  "graph.items": "{count} items",
  "graph.commandHistory": "Command history",
  "graph.commands": "{count} commands",
  "graph.commandEmpty": "The current case has no Command record",
  "graph.traceabilityDrawer": "Traceability inspector",
  "graph.traceabilityFailed": "Traceability retrieval failed",
  "graph.traceabilityRequestFailed": "edge traceability request failed",
  "graph.traceabilityEmpty": "Select a Graph edge to inspect its evidence chain",
  "graph.relatedCommands": "Related Commands",
  "graph.relatedCommandsEmpty": "No related Command",
  "graph.relatedTasks": "Related Tasks",
  "graph.relatedTasksEmpty": "No related Task",
  "graph.auditEvents": "Audit Events",
  "graph.auditEventsEmpty": "No related Audit event",
  "graph.deterministicExplanation": "Deterministic explanation",
  "graph.supportingEvidenceEmpty": "No supporting Evidence",
  "graph.factListEmpty": "No {title}",
  "graph.nodeEmpty": "The current case has no Graph node",
  "graph.relatedEdges": "Related edges",
  "graph.relatedEdgesEmpty": "No related edge",
  "graph.selectNode": "Select a Graph node",
  "settings.title": "Settings",
  "settings.subtitle":
    "Inspect the runtime environment, Active Case, MiniMax configuration status, and Agent Loop parameters.",
  "settings.refresh": "Refresh",
  "settings.loadFailed": "Unable to load Settings",
  "settings.requestFailed": "settings request failed",
  "settings.readinessRequestFailed": "system readiness request failed",
  "settings.retry": "Retry",
  "settings.nonAdmin": "Running without administrator privileges",
  "settings.nonAdminDescription":
    "Some Windows Quick Triage and privileged Command capabilities may be limited. Restart as administrator when required.",
  "settings.runtimeWarning": "Runtime Settings warning",
  "settings.runtimeWarningInvalidJson":
    "runtime_settings.json is invalid. A safe fallback Active Case state is in use.",
  "settings.runtimeWarningUnreadable":
    "runtime_settings.json cannot be read. A safe fallback Active Case state is in use.",
  "settings.runtimeWarningNonObject":
    "runtime_settings.json must be a JSON object. A safe fallback Active Case state is in use.",
  "settings.runtimeWarningNoCases":
    "No readable case exists under TRACEUSB_HOME/cases, so no Active Case is selected.",
  "settings.runtimeWarningMissingActiveCase":
    "The previously saved Active Case is unavailable under the current TRACEUSB_HOME. An available case was selected as a fallback.",
  "settings.runtimeWarningUnknown":
    "Runtime Settings returned an unrecognized controlled warning. Refresh and check again.",
  "settings.activeCaseMissing": "Active Case is not in the available case list",
  "settings.activeCaseMissingDescription":
    "Select and save a case from available_cases so every page uses the same case_id.",
  "settings.notSet": "Not set",
  "settings.selectActiveCase": "Select Active Case",
  "settings.unnamedCase": "Unnamed case",
  "settings.saveActiveCase": "Save Active Case",
  "settings.activeCaseSaved": "Active Case saved",
  "settings.activeCaseSaveFailed": "Failed to save Active Case",
  "settings.configured": "Configured",
  "settings.notConfigured": "Not configured",
  "settings.secretBoundary":
    "Only configuration status is shown; the secret value is never displayed.",
  "settings.casesDirectory": "Cases directory",
  "settings.adminStatus": "Administrator status",
  "settings.admin": "Administrator",
  "settings.standardUser": "Standard user",
  "settings.maxSteps": "Agent Loop maximum steps",
  "settings.recentCasesEmpty": "No recent cases",
  "settings.activeCaseNotSet": "Active Case is not set",
  "settings.exportAudit": "Export Audit Log",
  "settings.auditExportSaved": "Audit Log Export saved",
  "settings.auditExportSuccess": "Audit Log exported with {count} events",
  "settings.auditExportFailed": "Failed to export Audit Log",
  "settings.handoffRequired": "Select an Investigation Handoff ZIP",
  "settings.handoffRestoredSelectCase":
    "Offline Investigation Handoff restored; explicitly select an Active Case",
  "settings.handoffRestoreFailed": "Failed to restore Offline Investigation Handoff",
  "settings.handoffRestoreConflict":
    "The target Case ID already exists. TraceUSB rejected the restore without overwriting it.",
  "settings.handoffRestoreInvalid":
    "The Handoff failed format or integrity validation; no Case was restored.",
  "settings.handoffRestoreLabel": "Offline Investigation Handoff Restore",
  "settings.handoffOverwriteDenied":
    "Restore requires successful integrity verification and rejects an existing Case ID",
  "settings.handoffBoundary":
    "Only a same-version TraceUSB Handoff ZIP is accepted. It may contain complete raw customer data; external AI content does not automatically become fact.",
  "settings.selectHandoff": "Select Investigation Handoff ZIP",
  "settings.restoreHandoff": "Restore Offline Handoff",
  "settings.handoffRestored": "Offline Investigation Handoff restored",
  "settings.handoffVerifiedFiles": "Verified {count} case files",
  "settings.handoffRewrittenPaths":
    "Paths rewritten: Case {cases}, Evidence {evidence}, Command {commands}",
  "settings.archiveRequired": "Select a Case Archive ZIP",
  "settings.archiveRestoredSelectCase":
    "Case Archive restored; explicitly select an Active Case",
  "settings.archiveRestoreFailed": "Failed to restore Case Archive",
  "settings.archiveOverwriteDenied":
    "Restore is rejected when the target case_id already exists",
  "settings.archiveBoundary":
    "Restore writes only to the current TRACEUSB_HOME/cases. Explicitly select an Active Case after restore.",
  "settings.selectArchive": "Select Case Archive ZIP",
  "settings.restoreArchive": "Restore Case Archive",
  "settings.archiveRestored": "Case Archive restored",
  "settings.readinessFailed": "First-Run Readiness retrieval failed",
  "settings.readinessEmpty": "No readiness data",
  "settings.readinessTitle": "First-Run Readiness",
  "settings.activeCaseLabel": "Active Case",
  "settings.recentCasesLabel": "Recent Cases",
  "settings.auditLogExportLabel": "Audit Log Export",
  "settings.readinessRuntimeKind": "Runtime kind: {kind}",
  "settings.readinessPackageManifest": "Package Manifest: {status}",
  "settings.readinessConfigHygiene": "Config hygiene: {status}",
  "settings.readinessActionPolicy": "Action Policy: {profile}",
  "settings.readinessManifestLabel": "Package Manifest",
  "settings.readinessManifestCounts":
    "{files} files · missing {missing} · hash mismatch {mismatch} · unexpected {unexpected}",
  "settings.readinessConfigFilesLabel": "Config files",
  "settings.readinessPcapLabel": "PCAP analysis capability",
  "settings.readinessPcapHeader": "Header PCAP analysis: available",
  "settings.readinessPcapDeep": "Deep protocol analysis: {status}",
  "settings.readinessPcapEngine":
    "TShark {version} · {files} files · {bytes} bytes",
  "settings.readinessPcapReadyTitle": "Deep protocol analysis is ready",
  "settings.readinessPcapReadyDescription":
    "The locked TShark Tool Pack passed integrity verification and can dissect DNS, TLS, HTTP, flows, ARP, and ICMP offline.",
  "settings.readinessPcapMissingTitle": "Deep protocol analysis Pack is not prepared",
  "settings.readinessPcapMissingDescription":
    "Header PCAP analysis remains available. Explicitly assemble the Tool Pack locally from a trusted Wireshark 4.6.7 x64 installation directory; TraceUSB never downloads it silently.",
  "settings.readinessPcapInvalidTitle": "Deep protocol analysis Pack failed integrity",
  "settings.readinessPcapInvalidDescription":
    "Do not ignore the failure or fall back to a system PATH. Remove the invalid Pack and prepare it again from a trusted Wireshark 4.6.7 x64 directory.",
  "settings.readinessPcapUnsupportedTitle":
    "Deep protocol analysis Pack is unsupported on this platform",
  "settings.readinessPcapUnsupportedDescription":
    "TShark Tool Pack v1 supports Windows x64 only. Header PCAP analysis remains available.",
  "settings.readinessPcapPrepareLabel": "Local preparation command",
  "settings.readinessPcapReason": "Reason code: {reason}",
  "settings.readinessRegistryLabel": "Offline Registry Hive analysis",
  "settings.readinessRegistryStatus": "Registry Hive analysis: {status}",
  "settings.readinessRegistryEngine":
    "python-registry {commit} · {files} files · {bytes} bytes",
  "settings.readinessRegistryOffline": "Offline · no network",
  "settings.readinessRegistryNoRecovery": "LOG1 / LOG2 not applied",
  "settings.readinessRegistryReadyTitle":
    "Registry Hive Tool Pack is ready",
  "settings.readinessRegistryReadyDescription":
    "The pinned Apache-2.0 python-registry source closure passed integrity verification and can perform bounded read-only key/value analysis on a primary Hive.",
  "settings.readinessRegistryMissingTitle":
    "Registry Hive Tool Pack is not prepared",
  "settings.readinessRegistryMissingDescription":
    "TraceUSB never uses site-packages or downloads the Pack silently. Explicitly assemble it from the python-registry repository at the pinned commit.",
  "settings.readinessRegistryInvalidTitle":
    "Registry Hive Tool Pack failed integrity",
  "settings.readinessRegistryInvalidDescription":
    "Do not fall back to a system Python package. Remove the invalid Pack and prepare it again from a clean repository at the pinned commit.",
  "settings.readinessRegistryUnsupportedTitle":
    "Registry Hive Tool Pack is unsupported on this platform",
  "settings.readinessRegistryUnsupportedDescription":
    "Registry Hive Tool Pack v1 supports the Windows x64 isolated process boundary only.",
  "settings.readinessRegistryPrepareLabel": "Local preparation command",
  "settings.readinessRegistryReason": "Reason code: {reason}",
  "settings.readinessYaraXLabel": "Offline YARA-X sample scan",
  "settings.readinessYaraXStatus": "YARA-X scan: {status}",
  "settings.readinessYaraXEngine":
    "YARA-X {version} · {commit} · {files} files · {bytes} bytes",
  "settings.readinessYaraXOffline": "Offline · no network",
  "settings.readinessYaraXUnsigned": "Upstream binary is unsigned",
  "settings.readinessYaraXSourceOnly":
    "First public release excludes the binary",
  "settings.readinessYaraXReadyTitle": "YARA-X Tool Pack is ready",
  "settings.readinessYaraXReadyDescription":
    "The pinned YARA-X v1.19.0 Pack passed integrity verification and can perform a bounded static rule scan over explicit current-Case file_sample and yara_ruleset Evidence.",
  "settings.readinessYaraXMissingTitle":
    "YARA-X Tool Pack is not prepared",
  "settings.readinessYaraXMissingDescription":
    "TraceUSB never falls back to the system PATH or silently substitutes another version. Run the pinned preparation script explicitly; it can download the fixed official asset or consume a verified offline archive and license.",
  "settings.readinessYaraXInvalidTitle":
    "YARA-X Tool Pack failed integrity",
  "settings.readinessYaraXInvalidDescription":
    "Do not ignore the failure or fall back to another YARA binary. Remove the invalid Pack and prepare it again with the pinned script and official v1.19.0 assets.",
  "settings.readinessYaraXUnsupportedTitle":
    "YARA-X Tool Pack is unsupported on this platform",
  "settings.readinessYaraXUnsupportedDescription":
    "YARA-X scan v1 supports the Windows x64 isolated process boundary only.",
  "settings.readinessYaraXPrepareLabel": "Local preparation command",
  "settings.readinessYaraXReason": "Reason code: {reason}",
  "settings.readinessYaraXLicenseBoundary":
    "The upstream yr.exe has no Authenticode signature and transitive dependency license review is incomplete. This is a local prototype Pack, not a public Windows binary.",
  "settings.readinessChecklistLabel": "Checklist",
  "settings.readinessGuidanceLabel": "Operator Guidance",
  "settings.readinessRealSsdChecklist":
    "Real SSD checklist: docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md",
  "settings.readiness.check.manifest": "Package Manifest verified",
  "settings.readiness.check.runtime": "Runtime is embedded",
  "settings.readiness.check.home": "TRACEUSB_HOME resolved",
  "settings.readiness.check.cases": "Cases under TRACEUSB_HOME",
  "settings.readiness.check.config": "Config hygiene",
  "settings.readiness.check.minimax": "MiniMax boolean status only",
  "settings.readiness.check.admin": "Administrator status reviewed",
  "settings.readiness.guidance.manifestTitle": "Package Manifest",
  "settings.readiness.guidance.runtimeTitle": "Embedded runtime",
  "settings.readiness.guidance.configTitle": "Config hygiene",
  "settings.readiness.guidance.minimaxTitle": "MiniMax configuration",
  "settings.readiness.guidance.adminTitle": "Administrator permission",
  "settings.readiness.guidance.ssdTitle": "Real SSD handoff evidence",
  "settings.readiness.guidance.workflowTitle": "Operator workflow next",
  "settings.readiness.guidance.manifestPass":
    "Package Manifest verification passed; preserve the Settings readiness screenshot or API output.",
  "settings.readiness.guidance.manifestWarning":
    "Recopy the release directory or rebuild the package, then rerun package manifest verification.",
  "settings.readiness.guidance.runtimePass":
    "The embedded Python runtime is recognized; continue the release handoff checks.",
  "settings.readiness.guidance.runtimeWarning":
    "Do not treat development Python or a venv as cross-host release evidence; use the embedded runtime package.",
  "settings.readiness.guidance.configPass":
    "Config hygiene passed; the API returns filenames and configuration status only.",
  "settings.readiness.guidance.configWarning":
    "Inspect the config directory and retain only the local env example, local env, or runtime settings files.",
  "settings.readiness.guidance.minimaxPass":
    "MiniMax is configured; cloud-assisted Recommendations or the Direct Command Loop can continue.",
  "settings.readiness.guidance.minimaxWarning":
    "Local deterministic features remain available. Configure the MiniMax system variable or portable local env before cloud-assisted investigation.",
  "settings.readiness.guidance.adminPass":
    "Administrator permission is confirmed for high-privilege Windows triage.",
  "settings.readiness.guidance.adminWarning":
    "Standard-user mode remains usable. Restart TraceUSB as administrator before high-privilege collection or host commands.",
  "settings.readiness.guidance.ssdAction":
    "Real SSD / cross-host handoff still requires preserving verify_release_on_media.ps1 output according to the operator checklist.",
  "settings.readiness.guidance.workflowAction":
    "After First-Run Readiness, open Operator Workflow Checklist in Investigation notebook, then create or select the Active Case and import Evidence.",
  "settings.manifestVerified": "verified",
  "settings.noKeyLeak": "No key leak: boolean status only",
  "settings.none": "none",
  "notebook.error.caseRequired": "Enter a case_id",
  "notebook.subtitle":
    "Case-level read-only aggregation of Current State, Evidence, Timeline, AI Context, and Task Drafts.",
  "notebook.refresh": "Refresh Notebook",
  "notebook.boundaryTitle": "Read-only case aggregation",
  "notebook.boundaryDescription":
    "Notebook reads existing case.db, Timeline, and AI Context only. It does not call an LLM or automatically write Graph, Task, or confirmed fact state.",
  "notebook.loadFailed": "Unable to load Investigation Notebook",
  "notebook.empty": "No Notebook is available. Select or import a Case first.",
  "notebook.requestPackSaved": "Customer Request Pack generated",
  "notebook.requestPackFailed": "Failed to generate Customer Request Pack",
  "notebook.recoveryIdsRequired": "Enter both a Task ID and an Evidence ID",
  "notebook.recoverySaved": "Blocker Recovery Link saved",
  "notebook.recoveryFailed": "Failed to save Blocker Recovery Link",
  "notebook.webLogCommitted": "Web Log Analysis Artifact saved",
  "notebook.webLogPreviewed": "Web Log Analysis Preview completed",
  "notebook.webLogFailed": "Web Log Analysis failed",
  "notebook.linuxCommitted": "Linux Triage Artifact saved",
  "notebook.linuxPreviewed": "Linux Triage Preview completed",
  "notebook.linuxFailed": "Linux Triage failed",
  "notebook.bundleListFailed": "Failed to load Evidence Bundle history",
  "notebook.bundleExported": "Case Evidence Bundle exported",
  "notebook.bundleExportFailed": "Failed to export Case Evidence Bundle",
  "notebook.archiveListFailed": "Failed to load Case Archive history",
  "notebook.archiveExported": "Case Archive exported",
  "notebook.archiveExportFailed": "Failed to export Case Archive",
  "notebook.reviewGenerated": "Investigation Review generated",
  "notebook.reviewFailed": "Failed to generate Investigation Review",
  "notebook.reportGenerated": "Final Report Draft generated",
  "notebook.reportFailed": "Failed to generate Final Report Draft",
  "notebook.evidencePackQueryRequired": "Enter an Evidence Pack query",
  "notebook.evidencePackRetrieved": "Evidence Pack retrieval completed",
  "notebook.evidencePackFailed": "Evidence Pack retrieval failed",
  "notebook.customerUnknown": "Customer name not provided",
  "notebook.evidencePackTitle": "Local RAG / Evidence Pack",
  "notebook.evidencePackBoundaryTitle": "Evidence Pack query",
  "notebook.evidencePackBoundaryDescription":
    "Deterministic lexical retrieval reads current-Case artifacts only. It does not call an LLM, execute commands, or write Graph, Task, or confirmed fact state.",
  "notebook.evidencePackPlaceholder":
    "Evidence Pack query, for example 203.0.113.23 NAT downstream host",
  "notebook.evidencePackRetrieve": "Retrieve Evidence Pack",
  "notebook.evidencePackResultsEmpty": "No Evidence Pack results",
  "notebook.evidencePackEmpty": "Evidence Pack has not been retrieved",
  "notebook.bundleTitle": "Case Evidence Bundle",
  "notebook.bundleBoundaryTitle": "Case-local deterministic export",
  "notebook.bundleBoundaryDescription":
    "Bundle aggregates current-Case artifacts only. It does not call an LLM, execute commands, or write Graph, Task, Command, or confirmed fact state. Raw Evidence defaults to manifest_only to keep bundle size bounded.",
  "notebook.bundleExport": "Export Evidence Bundle",
  "notebook.bundleWarnings": "Bundle warnings",
  "notebook.bundleHistory": "Evidence Bundle History",
  "notebook.refreshAction": "Refresh",
  "notebook.bundleStatus": "Bundle status: {status}",
  "notebook.previewManifestJson": "Preview manifest.json",
  "notebook.previewManifestMd": "Preview manifest.md",
  "notebook.downloadManifestJson": "Download manifest.json",
  "notebook.downloadManifestMd": "Download manifest.md",
  "notebook.downloadZip": "Download ZIP",
  "notebook.bundleHistoryEmpty": "No Evidence Bundle history",
  "notebook.archiveTitle": "Case Archive / Restore",
  "notebook.archiveBoundaryTitle": "Full case workspace archive",
  "notebook.archiveBoundaryDescription":
    "Use this for host transfer, handoff, and recovery. It does not call an LLM, execute commands, or write Graph, Task, or confirmed fact state.",
  "notebook.archiveExport": "Export Case Archive",
  "notebook.archiveEmpty": "No Case Archive has been exported",
  "notebook.archiveHistory": "Case Archive History",
  "notebook.archiveStatus": "Archive status: {status}",
  "notebook.archiveHistoryEmpty": "No Case Archive history",
  "notebook.reviewTitle": "Investigation Review",
  "notebook.reviewBoundaryTitle": "Deterministic trace review",
  "notebook.reviewBoundaryDescription":
    "Generates an investigation-review artifact with confirmed facts separated from hypotheses / not confirmed. It does not render images, call an LLM, or execute commands.",
  "notebook.reviewGenerate": "Generate Investigation Review",
  "notebook.reviewRenderingBoundary":
    "Review data is the input for report and graph-image production. v1 does not perform browser capture or graph image rendering.",
  "notebook.reviewWarnings": "Investigation Review warnings",
  "notebook.reportTitle": "Final Report Draft",
  "notebook.reportDraftTag": "DRAFT - Human review required",
  "notebook.reportBoundaryTitle": "Confirmed Facts require Evidence IDs",
  "notebook.reportBoundaryDescription":
    "Deterministic report export does not render images, call an LLM, or write Graph, Task, or Command state.",
  "notebook.reportTemplate": "Report Template",
  "notebook.generateMarkdown": "Generate Markdown",
  "notebook.generateDocx": "Generate DOCX",
  "notebook.generatePdf": "Generate PDF",
  "notebook.reportEmpty": "No Final Report Draft has been generated",
  "notebook.requestPackTitle": "Customer Request Pack",
  "notebook.requestPackBoundaryTitle": "Request Pack is advisory",
  "notebook.requestPackBoundaryDescription":
    "Requests missing material from the customer without writing Graph, Task, or confirmed fact state. Import the customer's reply as Evidence through Log Import, Browser Upload, or Paste.",
  "notebook.requestPackGenerate": "Generate Customer Request Pack",
  "notebook.recoveryTitle": "Blocker Recovery",
  "notebook.recoveryBoundaryTitle": "Import the customer reply as Evidence first",
  "notebook.recoveryBoundaryDescription":
    "Blocker Recovery Link is advisory. It does not automatically resume a Task or write a confirmed fact. Use the existing Task transition to resume work.",
  "notebook.recoveryTaskPlaceholder": "Task ID, for example TASK-...",
  "notebook.recoveryEvidencePlaceholder": "Reply Evidence ID, for example EV-...",
  "notebook.recoveryLink": "Link Reply Evidence",
  "notebook.webLogTitle": "Web Log Analysis",
  "notebook.webLogBoundaryTitle": "Web Log Analysis findings are advisory",
  "notebook.webLogBoundaryDescription":
    "Parses imported web_log / auth_log Evidence and presents web_auth_candidate_path hypotheses. It does not call an LLM, execute commands, or write Graph, Task, or confirmed fact state.",
  "notebook.webLogPreview": "Run Web Log Analysis Preview",
  "notebook.webLogCommit": "Save Web Log Analysis Artifact",
  "notebook.findingEmpty": "No findings",
  "notebook.correlationEmpty": "No correlations",
  "notebook.webLogEmpty": "Web Log Analysis has not been run",
  "notebook.linuxTitle": "Linux Quick Triage",
  "notebook.linuxBoundaryTitle": "Linux Quick Triage is an offline parser",
  "notebook.linuxBoundaryDescription":
    "Parses imported linux_processes, linux_network, linux_cron, linux_systemd, and auth_log Evidence only. It does not use SSH, execute commands, call an LLM, or write Graph, Task, or confirmed fact state.",
  "notebook.linuxPreview": "Run Linux Triage Preview",
  "notebook.linuxCommit": "Save Linux Triage Artifact",
  "notebook.linuxWarnings": "Linux Triage warnings",
  "notebook.linuxFindingEmpty": "No Linux findings",
  "notebook.linuxHypothesisEmpty": "No Linux hypotheses",
  "notebook.linuxEmpty": "Linux Quick Triage has not been run",
  "notebook.guidanceTitle": "Workflow Guidance",
  "notebook.guidanceBoundaryTitle": "Deterministic next-step guidance",
  "notebook.guidanceBoundaryDescription":
    "Read-only aggregation of current Case, Task, Evidence, AI Context, and artifacts. It does not call an LLM, execute commands, or write case.db.",
  "notebook.requiredInputs": "Required Inputs",
  "notebook.guidanceEmpty": "No Workflow Guidance actions",
  "notebook.checklistTitle": "Operator Workflow Checklist",
  "notebook.checklistBoundaryTitle": "End-to-end operator workflow stages",
  "notebook.checklistBoundaryDescription":
    "Read-only display of done, active, pending, and manual_check states. It does not call the readiness endpoint or an LLM, and it does not write case.db.",
  "notebook.checklistEmpty": "No Operator Workflow Checklist stages",
  "notebook.openWorkbench": "Open workbench: {label}",
  "notebook.phase.empty": "Waiting for Evidence intake",
  "notebook.phase.evidenceReview": "Evidence Review",
  "notebook.phase.activeInvestigation": "Active Investigation",
  "notebook.phase.blocked": "Blocked / Waiting for Customer",
  "notebook.guidance.summary":
    "Current state: {evidence} Evidence, {tasks} Tasks, {commands} Commands, {blockers} blockers, {ready} actionable Tasks, and {context} recent AI Context.",
  "notebook.guidance.initialEvidenceInput":
    "Notification IOC, customer logs, host collection results, or a synthetic scenario",
  "notebook.guidance.blockerRequest.title":
    "Generate a Customer Request Pack and wait for supplemental Evidence",
  "notebook.guidance.blockerRequest.reason":
    "{count} blockers require specific customer logs, authorization, or device information.",
  "notebook.guidance.readyTasks.title": "Continue ready / in_progress Tasks",
  "notebook.guidance.readyTasks.reason":
    "{count} actionable Tasks can proceed in parallel with blocker follow-up.",
  "notebook.guidance.recentContext.title": "Review advisory next_steps from the latest AI Context",
  "notebook.guidance.recentContext.reason":
    "The latest Agent Loop saved context that can restore investigation reasoning, but it is not a confirmed fact.",
  "notebook.guidance.evidenceReview.title":
    "Review Evidence, Timeline, and Traceability before choosing the next step",
  "notebook.guidance.evidenceReview.reason":
    "Evidence exists but there is no ready Task or blocker; decide whether an explicit Task is needed.",
  "notebook.guidance.importEvidence.title":
    "Import a notification, logs, or a built-in synthetic scenario",
  "notebook.guidance.importEvidence.reason":
    "This Case has no Evidence. Establish traceable input before analysis.",
  "notebook.guidance.reviewArchive.title":
    "Perform human review before generating an Investigation Review or Case Archive",
  "notebook.guidance.reviewArchive.reason":
    "There is no obvious ready Task or blocker; review evidence-gated conclusions before reporting or archiving.",
  "notebook.guidance.commandReview.title":
    "Review recent Command stdout / stderr artifacts",
  "notebook.guidance.commandReview.reason":
    "{count} Command records exist without a recent AI Context; review raw output and Evidence IDs first.",
  "notebook.checklist.summary":
    "Workflow state: {done} done, {active} active, {pending} pending, and {manual} manual checks. Every item is advisory / not confirmed.",
  "notebook.checklist.status.done": "done",
  "notebook.checklist.status.active": "active",
  "notebook.checklist.status.pending": "pending",
  "notebook.checklist.status.manualCheck": "manual check",
  "notebook.checklist.manualCheck": "manual check required",
  "notebook.checklist.advisory": "advisory",
  "notebook.checklist.notAdvisory": "not advisory",
  "notebook.checklist.confirmed": "confirmed",
  "notebook.checklist.notConfirmed": "not confirmed",
  "notebook.checklist.target.settings": "Settings",
  "notebook.checklist.target.dashboard": "Case overview",
  "notebook.checklist.target.logImport": "Evidence import",
  "notebook.checklist.target.graph": "Investigation graph",
  "notebook.checklist.target.command": "Command center",
  "notebook.checklist.target.notebook": "Investigation notebook",
  "notebook.checklist.stage.readiness.label": "First-Run Readiness",
  "notebook.checklist.stage.readiness.reason":
    "Readiness is a system-level check. Notebook does not call the readiness endpoint; the operator must verify the runtime, manifest, paths, MiniMax configuration status, and administrator permission in Settings.",
  "notebook.checklist.stage.readiness.next":
    "Open First-Run Readiness in Settings and preserve verification output from the real medium or target host.",
  "notebook.checklist.stage.caseStarted.label": "Case Started",
  "notebook.checklist.stage.caseStarted.reason":
    "This Notebook is bound to Case {caseId}.",
  "notebook.checklist.stage.caseStarted.next":
    "Verify that the Active Case, customer name, and Case directory match the field context.",
  "notebook.checklist.stage.evidenceIntake.label": "Evidence Intake",
  "notebook.checklist.stage.evidenceIntake.reasonReady":
    "{count} Evidence records are available.",
  "notebook.checklist.stage.evidenceIntake.reasonEmpty":
    "This Case has no Evidence, so the investigation lacks traceable input.",
  "notebook.checklist.stage.evidenceIntake.nextReview":
    "Review Evidence IDs, SHA256, source_type, and raw artifacts; run Field Mapping when needed.",
  "notebook.checklist.stage.evidenceIntake.nextImport":
    "Use Evidence Import, Browser Upload, or ZIP Bundle Import for customer logs and notifications.",
  "notebook.checklist.stage.analysis.label": "Analysis & Traceability",
  "notebook.checklist.stage.analysis.reasonDone":
    "Graph or analysis audit authority exists and can be traced back to Evidence IDs.",
  "notebook.checklist.stage.analysis.reasonActive":
    "Evidence exists, but Graph or analysis audit authority is missing; choose a deterministic analyzer that matches source_type.",
  "notebook.checklist.stage.analysis.reasonPending":
    "Wait for Evidence intake before analysis.",
  "notebook.checklist.stage.analysis.nextReview":
    "Use the Traceability Drawer to verify that each confirmed fact is Evidence-backed.",
  "notebook.checklist.stage.analysis.nextRun":
    "Choose a deterministic analysis preview that matches the Evidence source_type.",
  "notebook.checklist.stage.taskControl.label": "Task / Blocker Control",
  "notebook.checklist.stage.taskControl.reasonBoth":
    "{blockers} blockers exist alongside {ready} ready / in_progress Tasks.",
  "notebook.checklist.stage.taskControl.reasonBlocked":
    "{count} blockers require customer material, authorization, or human judgment.",
  "notebook.checklist.stage.taskControl.reasonReady":
    "{count} ready / in_progress Tasks can continue.",
  "notebook.checklist.stage.taskControl.reasonDone":
    "Tasks exist, with no top recommended blocker or ready work.",
  "notebook.checklist.stage.taskControl.reasonEmpty":
    "No Task exists; create one explicitly from Evidence, AI Context, or human judgment.",
  "notebook.checklist.stage.taskControl.nextBlocked":
    "Continue ready Tasks in parallel and prepare a customer request or authorization for each blocker.",
  "notebook.checklist.stage.taskControl.nextReady":
    "Continue ready / in_progress Tasks while preserving Evidence ID traceability.",
  "notebook.checklist.stage.taskControl.nextIdle":
    "Create an explicit Task for new leads; never promote advisory content to a confirmed fact automatically.",
  "notebook.checklist.stage.customerRequest.label":
    "Customer Request / Blocker Recovery",
  "notebook.checklist.stage.customerRequest.reasonWaiting":
    "A blocker exists and the Customer Request Pack is saved; wait for or import the customer reply as Evidence.",
  "notebook.checklist.stage.customerRequest.reasonBlocked":
    "A blocker exists, but no Customer Request Pack audit is present.",
  "notebook.checklist.stage.customerRequest.reasonRecovered":
    "A Blocker Recovery Link audit exists and there is no current blocker.",
  "notebook.checklist.stage.customerRequest.reasonIdle":
    "There is no current blocker or customer-material workflow.",
  "notebook.checklist.stage.customerRequest.nextBlocked":
    "Generate or review the Customer Request Pack. Import the customer reply as Evidence before linking it to the blocker.",
  "notebook.checklist.stage.customerRequest.nextIdle":
    "If a waiting_customer or blocked Task appears, follow Request Pack → Evidence → Recovery Link.",
  "notebook.checklist.stage.aiContext.label": "AI Context / Command Review",
  "notebook.checklist.stage.aiContext.reasonContext":
    "Recent AI Context {contextId} is saved; next_steps remain advisory / not confirmed.",
  "notebook.checklist.stage.aiContext.reasonCommands":
    "{count} recent Commands require stdout / stderr artifact review.",
  "notebook.checklist.stage.aiContext.reasonEmpty":
    "No recent AI Context or Command is available.",
  "notebook.checklist.stage.aiContext.nextReview":
    "Review AI rationale, next_steps, and Evidence refs; create a Task explicitly when needed.",
  "notebook.checklist.stage.aiContext.nextCollect":
    "When live host state is needed, run an AI Direct Command in Command Center and save the context.",
  "notebook.checklist.stage.review.label": "Investigation Review",
  "notebook.checklist.stage.review.reasonDone":
    "An Investigation Review artifact is saved.",
  "notebook.checklist.stage.review.reasonPending":
    "Review Export is not saved; it supports internal review and is not the final customer report.",
  "notebook.checklist.stage.review.nextDone":
    "Review trace paths and the boundary between confirmed facts and hypotheses.",
  "notebook.checklist.stage.review.nextCreate":
    "Generate an Investigation Review Export in Notebook for human review.",
  "notebook.checklist.stage.finalReport.label": "Final Report Draft",
  "notebook.checklist.stage.finalReport.reasonDone":
    "Final Report Draft / DOCX / PDF audit authority exists.",
  "notebook.checklist.stage.finalReport.reasonPending":
    "The final report draft has not been generated; create and review it after Investigation Review.",
  "notebook.checklist.stage.finalReport.nextDone":
    "Review the DRAFT marker, Evidence ID citations, SHA256, and output paths.",
  "notebook.checklist.stage.finalReport.nextCreate":
    "Generate a Final Report Draft with the full or brief deterministic template.",
  "notebook.checklist.stage.archive.label": "Archive / Handoff",
  "notebook.checklist.stage.archive.reasonDone":
    "A Case Archive is exported with manifest and ZIP downloads.",
  "notebook.checklist.stage.archive.reasonActive":
    "An Evidence Bundle or final report exists, so Case Archive export can proceed.",
  "notebook.checklist.stage.archive.reasonPending":
    "Wait for review or reporting before archive handoff.",
  "notebook.checklist.stage.archive.nextDone":
    "Follow the operator handoff guide and preserve verification output on the real SSD or target Windows host.",
  "notebook.checklist.stage.archive.nextCreate":
    "Generate a Case Archive and verify that restore still targets the current TRACEUSB_HOME/cases only.",
  "notebook.currentState": "Current State",
  "notebook.nextTasks": "{count} next Tasks",
  "notebook.blockerEmpty": "No current blockers",
  "notebook.readyTaskEmpty": "No ready / in_progress Tasks",
  "notebook.recentAiContext": "Recent AI Context",
  "notebook.aiContextBoundaryTitle": "AI rationale / next_steps are advisory",
  "notebook.aiContextBoundaryDescription":
    "Confirmed facts must trace back to Evidence IDs, Command records, and Traceability.",
  "notebook.aiContextEmpty": "No AI Context",
  "notebook.timelineTitle": "Timeline Highlights",
  "notebook.timelineEmpty": "No Timeline highlights",
  "notebook.taskCreated": "Task created",
  "notebook.taskCreateFailed": "Failed to create Task",
  "notebook.taskDraftsTitle": "Advisory Task Drafts",
  "notebook.taskDraftBoundaryTitle": "A Task is created only when you click",
  "notebook.taskDraftBoundaryDescription":
    "requires_explicit_create=true; a draft does not automatically write case.db.",
  "notebook.taskDraftEmpty": "No Advisory Task Drafts",
  "notebook.taskCreate": "Create Task",
  "notebook.evidenceAndCommands": "Evidence & Commands",
  "notebook.recentEvidenceEmpty": "No recent Evidence",
  "notebook.openRawEvidence": "Open raw Evidence",
  "notebook.recentCommands": "Recent Commands",
  "notebook.recentCommandEmpty": "No recent Commands",
  "notebook.openStdout": "Open stdout",
  "notebook.openStderr": "Open stderr",
  "command.title": "Command Center",
  "command.subtitle":
    "AI Direct Command execution workspace. The backend preserves complete command output as Evidence.",
  "command.runTitle": "Run Windows Command",
  "command.validation.caseRequired": "Enter a case_id",
  "command.validation.commandIdRequired": "Enter a command_id",
  "command.validation.timeoutRequired": "Enter a timeout",
  "command.validation.commandTextRequired": "Enter command_text",
  "command.validation.objectiveRequired": "Enter an Agent Loop objective",
  "command.validation.maxStepsRequired": "Enter max_steps",
  "command.policyTitle": "Commercial 5A policy context",
  "command.policyDescription":
    "These fields may remain empty under prototype_full_access. A high-risk commercial_5a action requires target, purpose, and at least one current-Case Evidence ID or Task ID. After approval, the exact retry must be submitted manually once.",
  "command.targetPlaceholder": "For example Synthetic PID 4242 / HOST-A",
  "command.purposePlaceholder": "Explain the investigation purpose of this action",
  "command.evidenceIdsPlaceholder": "EV-..., separated by commas or new lines",
  "command.taskIdsPlaceholder": "TASK-..., separated by commas or new lines",
  "command.approvalIdLabel": "policy_approval_id (exact retry only)",
  "command.execute": "Execute Command",
  "command.reset": "Reset",
  "command.running": "Command is running",
  "command.runningDescription":
    "The backend is executing the command and writing complete stdout, stderr, and evidence files.",
  "command.approvalRequired": "High-risk Action Approval required; Command not executed",
  "command.approvalInstructions":
    "Review the action in High-risk action approvals within AI Investigation Console. Approval does not execute it. Then enter the same approval ID and manually submit the exact same command, target, purpose, timeout, cwd, and Evidence/Task refs.",
  "command.viewApprovals": "View approvals",
  "command.failed": "Command execution failed",
  "command.emptyTitle": "Waiting for execution result",
  "command.emptyDescription":
    "After submission, this panel shows exit_code, evidence_id, output_sha256, and relative plus absolute paths for stdout, stderr, and evidence.",
  "command.quickTriageBoundaryTitle": "One-click host triage",
  "command.quickTriageBoundaryDescription":
    "Collects Host, Network, Process, Service, Startup, Scheduled Task, and Security Log summaries in sequence. A single-step failure does not stop the Playbook.",
  "command.quickTriageRun": "Run Quick Triage",
  "command.minimaxMissing": "MiniMax is not configured",
  "command.minimaxMissingDescription":
    "Confirm MiniMax configuration status in Settings before starting AI Direct Command Loop.",
  "command.loopDefaultObjective":
    "Run Windows Persistence Triage on WIN-FIN-023 and inspect network connections, suspicious processes, startup items, and scheduled tasks.",
  "command.useEvidencePack": "Use Evidence Pack context",
  "command.evidencePackQueryPlaceholder":
    "Leave empty to use the objective; for example 203.0.113.23 NAT downstream host",
  "command.loopStart": "Start Agent Loop",
  "command.quickTriageRunning": "Windows Quick Triage is running",
  "command.quickTriageRunningDescription":
    "The backend is executing each Playbook command. Complete stdout and stderr are persisted as Evidence.",
  "command.quickTriageFailed": "Windows Quick Triage failed to start",
  "command.quickTriageEmptyTitle": "Waiting for Quick Triage",
  "command.quickTriageEmptyDescription":
    "After execution, each collection step shows its Command, exit_code, Evidence ID, manifest Evidence, and Progress Note.",
  "command.loopRunning": "AI Direct Command Loop is running",
  "command.loopRunningDescription":
    "The backend is calling MiniMax, executing commands, and writing every step output as Evidence.",
  "command.loopFailed": "AI Direct Command Loop failed to start",
  "command.loopEmptyTitle": "Waiting for Agent Loop",
  "command.loopEmptyDescription":
    "After an objective is submitted, this panel shows each command, exit_code, Evidence ID, stdout / stderr snippet, and Progress Note.",
  "command.summaryEmpty": "No summary",
  "command.parseErrorDescription":
    "MiniMax returned content that does not satisfy the Agent Loop JSON format. Adjust the objective and start again.",
  "command.maxStepsReached": "Maximum steps reached",
  "command.maxStepsDescription":
    "Review persisted Evidence and Command output before deciding whether to start another Agent Loop.",
  "command.contextWorkbench": "Context / Review Workbench",
  "command.contextBoundaryDescription":
    "AI rationale / next_steps are advisory, not confirmed facts. Confirmed facts must trace back to Evidence IDs and Command records.",
  "command.contextListWarning": "AI context list warning",
  "command.recentContexts": "Recent Agent Loop Contexts",
  "command.evidenceIdsEmpty": "No Evidence IDs",
  "command.evidencePackContext": "Evidence Pack context",
  "command.evidencePackContextDescription":
    "Evidence Pack refs are advisory / not confirmed. They are used only as Agent Loop prompt context and do not automatically write Graph, Task, or confirmed fact state.",
  "command.nextStepsBoundary":
    "next_steps are advisory investigation suggestions, not confirmed facts.",
  "command.openStdout": "Open stdout",
  "command.openStderr": "Open stderr",
  "command.openEvidenceJson": "Open evidence JSON",
  "command.outputTitle": "Command Result",
  "command.openCommandEvidence": "Open Command Evidence",
  "command.outputBoundary":
    "Complete stdout and stderr are persisted. The UI shows summary metadata and file-path entry points.",
  "artifact.title": "Artifact Viewer",
  "artifact.noneSelected": "No artifact selected",
  "artifact.noneSelectedDescription":
    "Select Evidence or Command output before opening Artifact Viewer.",
  "artifact.open": "Open Artifact",
  "artifact.failed": "Artifact Viewer failed",
  "artifact.empty": "Click Open Artifact to read the current case-local artifact.",
  "artifact.copyRelPath": "Copy relative path",
  "artifact.warnings": "Artifact warnings",
  "artifact.binary": "Binary artifact",
  "artifact.binaryDescription":
    "This artifact is binary. v1 shows metadata only; use its file path or an export bundle to inspect the original file.",
  "artifact.loadNext": "Load next chunk",
  "dashboard.caseRequired": "Enter case_id",
  "dashboard.title": "Case Overview",
  "dashboard.subtitle":
    "Read Case Status, Task Board, Evidence, Command, and blockers from durable case.db.",
  "dashboard.refresh": "Refresh Case",
  "dashboard.boundary":
    "This page is a read-only aggregation of persisted case state. It does not add command restrictions, approval gates, or default redaction.",
  "dashboard.loadFailed": "Unable to load Case Status",
  "dashboard.empty":
    "No Case Status is available. Import a scenario or enter a readable case_id.",
  "dashboard.count.evidence": "items",
  "dashboard.count.tasks": "tasks",
  "dashboard.count.commands": "runs",
  "dashboard.count.ioc": "IOCs",
  "dashboard.note.evidence": "Persisted Evidence count",
  "dashboard.note.tasks": "Tasks in the Task state machine",
  "dashboard.note.commands": "AI Direct Command / Playbook executions",
  "dashboard.note.ioc": "ClueNodes in the Graph",
  "dashboard.customerMissing": "Customer name not provided",
  "dashboard.readyEmpty": "No ready Task",
  "dashboard.blockerEmpty": "No current blocker",
  "dashboard.taskEmpty": "No Task",
  "dashboard.evidenceEmpty": "No Evidence",
  "dashboard.commandEmpty": "No Command",
  "dashboard.timelineDescription":
    "Record-level Timeline: Evidence, Command, and Audit sorted by UTC timestamp.",
  "dashboard.timelineRefresh": "Refresh Timeline",
  "dashboard.timelineFailed": "Unable to load Timeline",
  "dashboard.timelineEmpty": "No Timeline events",
  "dashboard.taskCreated": "Task created",
  "dashboard.taskCreateFailed": "Task creation failed",
  "dashboard.taskCreate": "New Task",
  "dashboard.create": "Create",
  "dashboard.cancel": "Cancel",
  "dashboard.taskTitle": "Task title",
  "dashboard.taskTitleRequired": "Enter a Task title",
  "dashboard.blockerReasonRequired":
    "A reason is required for blocker or waiting states",
  "dashboard.evidenceOptional": "Optional, for example EV-20260626-0001",
  "dashboard.taskStatusUpdated": "Task status updated",
  "dashboard.taskTransitionFailed": "Task transition failed",
  "dashboard.taskMetadataUpdated": "Task metadata updated",
  "dashboard.taskMetadataFailed": "Task metadata update failed",
  "dashboard.advance": "Advance",
  "dashboard.edit": "Edit",
  "dashboard.advanceTitle": "Advance Task {taskId}",
  "dashboard.editTitle": "Edit Task {taskId}",
  "dashboard.submit": "Submit",
  "dashboard.save": "Save",
  "dashboard.targetStatusRequired": "Select a target status",
  "dashboard.newEvidenceOptional": "Optional, for example EV-20260626-0004",
  "dashboard.blockerReasonInput": "Enter a blocker reason",
  "nat.caseRequired": "Enter case_id",
  "nat.title": "NAT Trace",
  "nat.subtitle":
    "Correlate firewall_log, router_nat, and dhcp_inventory Evidence by tuple, protocol, and time window. Preview does not write to the Graph.",
  "nat.windowRequired": "Enter a time window",
  "nat.run": "Run NAT Trace",
  "nat.commit": "Write Graph / Task",
  "nat.failed": "NAT Trace failed",
  "nat.emptyTitle": "Waiting for NAT Trace",
  "nat.emptyDescription":
    "Load the multi-hop trace Scenario, run a preview, and write Graph, Task, and Audit only after confirming a unique high-confidence match.",
  "nat.resultTitle": "Trace Results",
  "nat.matchEmpty": "No NAT Trace match",
  "nat.blockerEmpty": "No blocker",
  "nat.commitStatus": "Commit Status",
  "recommendations.defaultFocus":
    "Use current Evidence, Graph, Task, and Command state to recommend the next incident-response investigation steps.",
  "recommendations.title": "AI Recommendations",
  "recommendations.subtitle":
    "Case-aware Recommendations generate read-only advisory output and do not automatically write Graph or Task state.",
  "recommendations.generate": "Generate AI Recommendations",
  "recommendations.boundary":
    "Current case_id: {caseId}. Confirmed facts are reconstructed deterministically from case.db. AI advisory shows High Confidence Judgments, hypotheses, missing info, recommended tasks, and commands in read-only form.",
  "recommendations.refresh": "Refresh Recommendations",
  "recommendations.useEvidencePack": "Use Evidence Pack context",
  "recommendations.queryPlaceholder":
    "Leave evidence_pack_query empty to use Focus",
  "recommendations.failed": "AI Recommendations failed",
  "recommendations.empty": "No AI Recommendations generated yet.",
  "recommendations.focus": "Focus: {focus}",
  "recommendations.unspecified": "Not specified",
  "recommendations.confirmed": "Confirmed Facts",
  "recommendations.hypotheses": "Hypotheses",
  "recommendations.missingInfo": "Missing Information",
  "recommendations.none": "None",
  "recommendations.createTask": "Create Task",
  "recommendations.taskCreated": "Task created from AI Recommendation",
  "recommendations.taskCreateFailed": "Task creation failed",
  "scenario.noneLoadable": "No built-in Scenario is available to load",
  "scenario.title": "Import Scenario",
  "scenario.subtitle":
    "Load a built-in multi-hop trace sample and create a Case, Evidence, Tasks, Graph, and AI progress notes.",
  "scenario.builtIn": "Built-in Scenarios",
  "scenario.refresh": "Refresh",
  "scenario.listFailed": "Failed to load Scenario list",
  "scenario.none": "No built-in Scenario found",
  "scenario.select": "Select",
  "scenario.noSummary": "No README summary",
  "scenario.load": "Load built-in Scenario",
  "scenario.detailFailed": "Failed to load Scenario detail",
  "scenario.detailEmpty": "Waiting for Scenario detail",
  "scenario.validationBoundary":
    "Scenario Validation Workbench runs real NAT Trace preview and commit against an isolated Verification Case. It does not write to the current Active Case.",
  "scenario.ambiguousDescription":
    "The correct trace-002 result is blocker / waiting_customer, not a confirmed downstream-host edge.",
  "scenario.complexDescription":
    "trace-003 covers multi-subnet NAT, web/auth, and Linux triage. The correct result is blocker plus hypothesis / not confirmed, with no confirmed compromise and no Active Case contamination.",
  "scenario.verify": "Run Golden Verify",
  "scenario.verifyFailed": "Golden Verify failed",
  "scenario.loadFailed": "Scenario load failed",
  "scenario.resultEmptyTitle": "Waiting to load a Scenario",
  "scenario.resultEmptyDescription":
    "Select the built-in multi-hop-trace-001 Scenario and load it to inspect the trace summary, Evidence, Tasks, Graph, and Progress Note.",
  "scenario.summaryTitle": "Case and Trace Summary",
  "scenario.taskGroups": "Task Status Groups",
  "scenario.graphTitle": "Investigation Graph",
  "import.bundleFileRequired": "Select a ZIP file to upload",
  "import.bundleImported": "{bundleId} imported {count} Evidence items",
  "import.fileRequired": "Select a file to upload",
  "import.uploadImported": "{evidenceId} uploaded and imported",
  "import.evidenceImported": "{evidenceId} imported",
  "import.graphPromoted": "{label} added to Graph",
  "import.title": "Log Import",
  "import.subtitle":
    "Import real CSV, JSON, or TXT Evidence, extract IOC candidates, and retain the raw content and SHA256.",
  "import.refreshSourceTypes": "Refresh Source Types",
  "import.boundary":
    "P0 imports from local paths or pasted text without default redaction. firewall_log, router_nat, and dhcp_inventory validate the CSV columns required by NAT Trace.",
  "import.failed": "Import failed",
  "import.tab.bundle": "ZIP Bundle Import",
  "import.bundleDescription":
    "Upload a ZIP bundle and import each supported file as raw Evidence with a Bundle Manifest and Audit. This does not automatically write Graph, Task, or confirmed fact state.",
  "import.caseRequired": "Enter case_id",
  "import.sourceTypeRequired": "Select source_type",
  "import.sourceType.fileSample":
    "file_sample (static sample and Authenticode analysis)",
  "import.sourceType.archiveFile": "archive_file (ZIP metadata inventory)",
  "import.sourceType.imageFile": "image_file (PNG / JPEG image OCR)",
  "import.sourceType.registryHive":
    "registry_hive (offline Windows Registry Hive)",
  "import.sourceType.yaraRuleset":
    "yara_ruleset (auditable YARA Ruleset Pack)",
  "import.sourceType.windowsWmiPersistence":
    "windows_wmi_persistence (canonical WMI permanent-subscription JSON)",
  "import.sourceType.windowsPersistenceManifest":
    "windows_persistence_collection_manifest (persistence collection Coverage manifest)",
  "import.archiveFileHint":
    "Choose archive_file in Browser Upload or Path Import to preserve the ZIP as one Evidence item and build a safe metadata inventory. It does not extract, execute, or recursively open members, and Paste Text is unavailable.",
  "import.fileSampleHint":
    "Choose file_sample in Browser Upload or Path Import for bounded static analysis and, on Windows, embedded Authenticode offline verification. The sample is not executed. valid does not establish safety, and not_signed does not establish maliciousness.",
  "import.imageFileHint":
    "Choose image_file in Browser Upload or Path Import to preserve a PNG or JPEG source image and let the AI invoke local Windows Media OCR. Import itself performs no OCR, IOC extraction, network access, or fact promotion, and Paste Text is unavailable.",
  "import.registryHiveHint":
    "Choose registry_hive in Browser Upload or Path Import to preserve a primary Hive binary and let the AI perform offline read-only analysis of exact key paths. Import itself does not walk keys or values or extract IOCs; Paste Text is unavailable, and LOG1 / LOG2 are not applied automatically.",
  "import.yaraRulesetHint":
    "Choose yara_ruleset in Browser Upload or Path Import to validate a deterministic ZIP Pack manifest, license declaration, and rule-file integrity. Paste Text is unavailable. Provenance and license are operator declarations, not cryptographic authentication or legal advice.",
  "import.yaraRulesetPreviewTitle": "YARA Ruleset Pack",
  "import.yaraRulesetIdentityLabel": "Ruleset identity",
  "import.yaraRulesetIdentity": "{name} · {version}",
  "import.yaraRulesetSourceLabel": "Source and revision",
  "import.yaraRulesetSource": "Source: {kind} · revision {revision}",
  "import.yaraRulesetLicenseLabel": "License",
  "import.yaraRulesetLicense": "License declaration: {license}",
  "import.yaraRulesetRulesLabel": "Rule files",
  "import.yaraRulesetRuleSummary":
    "{count} rule files · {bytes} rule bytes",
  "import.yaraRulesetModules": "Imported modules",
  "import.yaraRulesetNoModules": "No imported module",
  "import.yaraRulesetDeclarationTitle": "Operator declaration boundary",
  "import.yaraRulesetOperatorDeclaration":
    "Provenance and license metadata are operator declarations, are not cryptographically authenticated, and are not TraceUSB legal or license-compatibility advice. Rule source is not returned in this preview.",
  "import.selectZip": "Select ZIP",
  "import.uploadZip": "Upload ZIP and import Evidence",
  "import.tab.upload": "Browser Upload",
  "import.browserUpload": "Browser Upload",
  "import.uploadDescription":
    "Select one CSV, JSON, TXT, LOG, or EVTX file in the browser and upload it as raw Evidence. Upload creates Evidence and Audit only; it does not automatically write Graph, Task, or confirmed fact state.",
  "import.selectFile": "Select file",
  "import.uploadEvidence": "Upload and import Evidence",
  "import.tab.path": "Path Import",
  "import.pathRequired": "Enter an absolute local file path",
  "import.importEvidence": "Import Evidence",
  "import.tab.paste": "Paste Text",
  "import.textRequired": "Enter raw text",
  "import.saveAndImport": "Save and import",
  "import.tab.mapping": "Field Mapping",
  "import.resultEmpty":
    "Raw preview, IOC summary, and storage paths appear after Evidence import.",
  "import.bundleResultEmpty":
    "Bundle Manifest, imported Evidence, and skipped entries appear after ZIP Bundle import.",
  "import.skippedEmpty": "No skipped entries",
  "import.iocEmpty": "No IOC candidate extracted",
  "import.promoted": "Added",
  "import.promoteGraph": "Add to Graph",
  "mapping.notVendorCertified": "Not vendor-certified",
  "mapping.targetRequired": "Select a Target Source Type",
  "mapping.templateNameRequired": "Enter a Mapping Template name",
  "mapping.templateContentRequired":
    "Enter at least one field mapping, constant, or transform",
  "mapping.valueMapObjectRequired": "value_map JSON must be an object",
  "mapping.templateSaved": "{templateId} saved as a Mapping Template",
  "mapping.templateRequired": "Select a Mapping Template to apply",
  "mapping.templateApplied": "{templateId} applied as form defaults",
  "mapping.builtinRequired": "Select a Built-in Generic Template to apply",
  "mapping.builtinUnavailable":
    "The Built-in Generic Template is unavailable or not loaded",
  "mapping.evidenceBeforeAssist":
    "Select source Evidence before running Header Assist",
  "mapping.assistPrefilled":
    "Header Assist prefilled the form. Run Preview to verify it.",
  "mapping.requestRequired": "Select source Evidence and Target Source Type",
  "mapping.previewComplete": "Mapping Preview completed",
  "mapping.profileWritten": "{profileId} written as a Mapping Profile",
  "mapping.title": "Generic Mapping Wizard",
  "mapping.description":
    "Deterministic transforms only; not vendor-certified. Map imported CSV Evidence to a Derived normalized CSV consumed by NAT Trace without creating another EvidenceRecord.",
  "mapping.failed": "Field Mapping failed",
  "mapping.builtinTitle": "Built-in Generic Template",
  "mapping.builtinDescription":
    "Built-in generic templates provide starter mappings based on TraceUSB synthetic samples. They do not represent verified vendor support. Preview the fields and time handling before applying.",
  "mapping.builtinPlaceholder": "Select a Built-in Generic Template",
  "mapping.builtinEmpty": "No Built-in Generic Template available.",
  "mapping.refreshBuiltin": "Refresh built-in templates",
  "mapping.applyTemplateTitle": "Apply Template",
  "mapping.applyTemplateDescription":
    "A template only prefills the field mapping. Run Preview before Apply Mapping. Templates are case-local reusable rules, not built-in vendor auto-detection.",
  "mapping.templatePlaceholder": "Select a Mapping Template saved in this Case",
  "mapping.templateEmpty": "No Mapping Template in this Case.",
  "mapping.refreshTemplates": "Refresh templates",
  "mapping.sourceEvidence": "Source Evidence",
  "mapping.sourceEvidenceRequired": "Select source Evidence",
  "mapping.sourceEvidencePlaceholder": "Select CSV Evidence from this Case",
  "mapping.sourceEvidenceEmpty": "No mappable Evidence in this Case.",
  "mapping.assistTitle": "Deterministic Header Suggestion",
  "mapping.assistDescription":
    "Generic sample-backed; verified_vendor=false; not vendor-certified. This only prefills the form. Run Preview and manually Apply Mapping.",
  "mapping.templateNamePlaceholder":
    "Template name, for example Firewall CN headers",
  "mapping.saveTemplate": "Save Template",
  "mapping.valueMapPlaceholder":
    "value_map JSON, for example {\"TCP/allow\":\"TCP\"}",
  "mapping.schemaEmpty": "Mapping Schema not loaded",
  "mapping.derivedDescription":
    "The normalized CSV is derived from raw Evidence and does not create another EvidenceRecord. NAT Trace conclusions must still trace to the source Evidence ID.",
  "mapping.sourceEvidenceId": "Source Evidence ID",
  "mapping.natTraceHint":
    "Switch to NAT Trace and use this Mapping Profile in correlation.",
  "mapping.savedTemplateDescription":
    "This template stores field-mapping rules only. It is not bound to source Evidence and does not create an EvidenceRecord. Run Preview after applying it.",
  "mapping.previewFirst": "Complete the field mapping and run Preview first.",
  "mapping.transformDiffEmpty": "No transform diff in this Preview",
  "mapping.previewRowsEmpty": "Preview returned no normalized rows",
  "egress.required":
    "Authorization source, source ref, operator label, data category, and Evidence scope are required.",
  "egress.created":
    "{authorizationId} created; only bounded managed Evidence excerpts are allowed",
  "egress.revokeTitle": "Revoke Cloud Evidence authorization?",
  "egress.revokeDescription":
    "New transfers will default-deny after revocation. Transfers already marked sent or outcome_unknown are not rolled back.",
  "egress.revoke": "Revoke",
  "egress.cancel": "Cancel",
  "egress.revoked": "{authorizationId} revoked",
  "egress.summary":
    "{activeCount} active authorizations; {transferCount} durable transfers. Raw excerpts do not appear in this panel, ToolOutcome, or Audit.",
  "egress.refresh": "Refresh Egress",
  "egress.boundaryTitle": "Case authorization is not unlimited upload permission",
  "egress.boundaryDescription":
    "Default deny. Scope is limited to selected current-Case Evidence IDs, closed data categories, a TTL of at most 24 hours, 3072 bytes per excerpt, and 65536 bytes total. The operator label is self-declared, not authenticated. This Gate does not cover manual chat paste, Full-Access Command exfiltration, provider retention, or legal compliance decisions.",
  "egress.createTitle": "Create Case authorization",
  "egress.sourcePlaceholder":
    "Authorization source, for example Customer email / signed ticket",
  "egress.sourceRefPlaceholder":
    "Source ref, for example MAIL-2026-001; do not paste an API key",
  "egress.operatorPlaceholder":
    "Self-declared operator label, not an authenticated identity",
  "egress.create": "Create bounded authorization",
  "egress.expandEvidence": "Expand Evidence",
  "egress.authorizationEmpty": "No Cloud Evidence authorization in this Case.",
  "egress.rawHidden":
    "Raw bytes hidden · provider uncertainty must not be retried automatically",
  "egress.transferEmpty": "No Cloud Evidence transfer in this Case.",
  "egress.category.securityLog": "Security log",
  "egress.category.networkCapture": "Network capture text",
  "egress.category.hostTriage": "Host triage text",
  "egress.category.eventRecord": "Event record text",
  "egress.category.configuration": "Configuration text",
  "egress.category.customerNote": "Customer note",
  "egress.category.other": "Other text"
};

export const CATALOGS: Record<AppLocale, Record<I18nKey, string>> = {
  "zh-CN": zhCN,
  "en-US": enUS
};

export function resolveAppLocale(value: unknown): AppLocale {
  return value === "en-US" || value === "zh-CN" ? value : DEFAULT_LOCALE;
}

export function interpolateMessage(
  template: string,
  values: Record<string, string | number> = {}
): string {
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key: string) =>
    Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : match
  );
}
