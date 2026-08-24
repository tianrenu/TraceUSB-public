# 22_P0_STATUS_MATRIX.md：P0 验收状态矩阵

## 1. 文档用途

本文档把 TraceUSB P0 的核心能力映射到当前实现证据，便于后续交接、回归测试和发布前复核。

状态说明：

* `verified`：已有实现，并有 endpoint、自动化测试或 portable smoke key 作为证据。
* `future`：明确不属于当前 P0 闭环，保留给后续阶段。

本文档只固化验收证据，不新增运行时能力，不改变 Initial Full-Access Prototype 边界。
本文档是能力和验证证据的单一真相源；当前阶段判断、真实 SSD / 跨主机 handoff 缺口和未来目标以 `docs/dev/CURRENT_STATE.md` 与 `docs/dev/ROADMAP.md` 为准。

## 2. 当前验证快照

本节保留 P0 release baseline 验证快照。P0 release-candidate 之后的 P1 增量切片和 release-level checkpoint 记录在后续 `2.x` 小节；最新恢复入口见 `docs/dev/CURRENT_STATE.md`，未来目标见 `docs/dev/ROADMAP.md`。
2026-07-26 当前阶段表述为：P1 feature-rich release-candidate 已有本机、simulated media、真实F: SSD同主机，以及Windows 10 VMware Guest virtual-host / cross-OS-instance evidence；不同物理电脑的cross-host handoff仍需外部执行证据，不能由VM验证替代。

### 2.0.39 Beginner End-to-End Pre-Freeze Acceptance v1（2026-08-24，source/local synthetic PASS）

在全新isolated synthetic `TRACEUSB_HOME`中，真实Browser连续完成First-Run创建Case、保存操作员/授权依据/目标范围/
调查目标、Composer加入repository-owned synthetic材料、显式Send、Evidence-backed限定判断、waiting_customer blocker、
Investigation Review与brief Final Report Draft、blocker近端第二次补料不自动Send/resume，以及backend重启后的durable恢复。

显式Turn只使用existing `traceusb.test_codex_provider_script.v1`，但真实经过pinned Runtime、Responses translation、
Gateway、HTTP MCP、Evidence Gate、Audit与durable writers。exact Tool顺序为`evidence_import_staged → claim_propose →
task_create → investigation_review_generate → final_report_draft_generate`；Run completed且history integrity pass。
source/Attachment/Evidence 158-byte SHA256统一为
`7E923ED638792E3997106A245A5654079A4AEA364B07B0C84E2478E8EA32D493`。唯一accepted confirmed Claim只确认
`TRACEUSB_E2E_LOGIN_FAILURE` synthetic marker并保留no-attribution/no-compromise/no-host-safety limitation；唯一Task仍为
`waiting_customer`。Review JSON/Markdown与brief report hash全部复核通过。

accepted confirmed Claim按existing deterministic verified-Claim projector形成2 Graph nodes与1条
`evidence_supports_hypothesis` edge；没有显式`graph_hypothesis_commit`或无Evidence Graph mutation。第二份140-byte
Attachment保持`staged`；blocker卡显示“已加入但尚未核验”，`回到输入框`只聚焦Composer并发布未发送live notice，前后
Audit/Attachment/Run/ToolCall/Evidence/Task/Command等全部领域计数不变。

Browser覆盖zh-CN/en-US × desktop/390×844，Review/Report真实展开，重启后Turn/Finding/blocker/Report恢复，未发送的
current-turn selection清空并恢复collect动作；horizontal overflow=`0`、console error/warning=`0/0`。frontend UI-state=
`177 passed`、Case fencing=`6 passed`、build/bundle Gate通过，Console=`498939 bytes`、largest vendor=
`498237 bytes < 500000`。backend focused=`196 passed / 1 warning`、direct regression=`253 passed / 1 warning`；exact 42、
docs governance、compileall与diff check通过。durable verifier=`22/22 pass`；证据=
`build/browser-qa/beginner-e2e-prefreeze-20260824T164339/browser-qa.json`，SHA256=
`779B89D41BB982D46B17EB807EFC323DA21B9B8F70F6FD8CFE13D82F6E5FF530`，QA PID/port已清理。

intermediate Runtime backend此前被强制停止，redirected access log没有flush第二次Attachment POST行；两次staging由exact
2条DB记录与2条`agent.attachment.staged` Audit证明，唯一Chat POST、唯一Run及no second send由HTTP/DB共同证明。本切片
未调用live MiniMax、Claude Code或Command；不构成真实客户、physical cross-host、code signing、public binary或release
acceptance。详细契约见`docs/design/126_BEGINNER_END_TO_END_PREFREEZE_ACCEPTANCE_V1.md`。

Public PR `#5`（`https://github.com/tianrenu/TraceUSB-public/pull/5`）的source-ci run `32711830517`三job全绿：
source-audit与frontend通过，backend full=`2736 passed / 10 skipped / 1 warning`，docs governance=`pass`。PR状态为
`MERGEABLE/CLEAN`后以merge commit `b0fbebbc4f5bf94c24dcc8d84425cfa4284b877e`进入public `main`。该远端source Gate
不扩大上述synthetic/physical/code-signing/release边界；current main HEAD的后续source-ci终态以GitHub Actions为准。

### 2.0.38 Beginner Blocker Material Ready v1（2026-08-24，source/local synthetic PASS）

exact current-Case `task_blocker + waiting_customer + task_id`继续复用设计124的Mission read epoch与Case fence；在其成立后，
纯投影只把positive integer `turnMaterials.length`解释为`selected_unverified`。该状态不判断材料与blocker相关性，不表示
已发送、已核验、形成Evidence或解除Task；0、负数、小数、NaN、字符串及空值全部回到collect。

selected状态在原blocker卡显示`材料已加入本次消息，但尚未核验`和显式发送边界，只保留`回到输入框`；handler再次
验证exact blocker与positive current selection，只关闭Drawer，并在关闭后聚焦Composer、发布尚未发送live notice。
移除全部current-turn材料后立即恢复`补充此项材料 / 暂时拿不到`。不调用Chat/provider/Command或mutation API，不修改
草稿、Mission、Task或blocker，不新增API/DB/Runtime Tool/审批Gate。

frontend UI-state=`177 passed`、Case fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过；Console=
`498939 bytes`、Details=`3262 bytes`、largest vendor=`498237 bytes < 500000`。backend staged attachment + Mission +
exact-42 + docs direct gate=`39 passed / 1 warning`。

Browser使用isolated repository-owned synthetic production Task fixture，覆盖collect/selected/remove恢复、zh-CN/en-US ×
desktop/390×844、打开Drawer时动态resize、focus与live notice；horizontal overflow=`0`，browser console error/warning=
`0/0`。最终`回到输入框`动作前后Audit/Task/Attachment/Run/ToolCall/Evidence/Command=
`9/2/3/0/0/0/0`不变且POST=`0`；Mission仍blocked、Task仍waiting_customer。fixture setup只有两次existing attachment
POST，未点击Send/Enter。证据=`build/browser-qa/beginner-blocker-material-ready-20260824T154128/browser-qa.json`，
SHA256=`DFBCA57A4FA76DB5ECA11AEE8B679EF466FE5995201080524199872E82726773`，QA进程与8016端口已清理。

本切片未调用MiniMax/provider、Claude Code或Command，未push/remote CI/merge；不构成真实客户、physical cross-host、
code signing、public binary或release acceptance。详细契约见`docs/design/125_BEGINNER_BLOCKER_MATERIAL_READY_V1.md`。

### 2.0.37 Beginner Blocker Continuation v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console在current-Case Mission blocker卡中增加近端恢复分叉。pure projector只接受
`type=task_blocker + severity=waiting_customer + nonempty task_id`，并对title/message仅做bounded plain-text展示；
generic `blocked`、`waiting_authorization`、audit/runtime/authority blocker、unknown与空task id全部fail closed。Turn-only
`customer_input_required`未被冒充为durable Task authority。

`补充此项材料`保留已有草稿、幂等追加fixed核验说明、关闭Drawer并同步打开existing multiple file picker；真正选
文件后仍走`POST /api/agent/attachments`、SHA256与Audit。`暂时拿不到`只幂等追加fixed限制并在Drawer关闭动画完成后
聚焦Composer。post-diff P1 remediation把CTA绑定current Mission read generation，loading/error/refresh/stale均
fail closed；Composer full时完整保留原草稿、拒绝picker并提示缩短，双语等价文案不会重复，eligible动态文本实际
使用bounded projection。两路径明确不自动发送、不解除blocker，选择材料后仍需显式发送给AI重新核验；不调用Task transition、
Request Pack、Recovery Link、Chat、Runtime、provider或Command API，不过滤或递减Mission blocker。

frontend UI-state=`177 passed`、case-fencing=`6 passed`、TypeScript/Vite build及bundle Gate通过；Console=
`497879 bytes`、Details=`2647 bytes`、largest vendor=`498237 bytes`。backend staged attachment/Mission=`18 passed /
1 warning`、exact 42-tool wire=`1 passed`、docs governance=`20 passed`。

Browser先在repository-owned production `blocked` Task副本确认材料CTA不出现，再通过production Task API形成exact
`waiting_customer` Task。最终zh-CN/en-US × 1280×720/390×844=`4/4`、显式发送copy=`4/4`、mobile按钮宽=`321px`、
无horizontal overflow。Browser实测并修复Drawer focus restoration覆盖Composer焦点；最终defer重复点击只保留1份
说明且焦点=`TEXTAREA`。defer与picker cancel前后Audit/Task/Attachment/Run/ToolCall/Evidence/Command=
`6/2/0/0/0/0/0`不变；上传54-byte synthetic log后只有Audit/Attachment=`6/0→7/1`，Task继续
`waiting_customer`、Mission继续blocked，其余仍0。UX动作唯一POST为existing attachment endpoint；未点击Send/Enter。
remediation Browser证明cross-locale defer=`zh 1/en 0`、16000字符保持原样且未触发filechooser、Mission read loading/
error两态材料CTA均隐藏；remediation POST=`0`，最终DB仍为Audit/Task/Attachment/Run/ToolCall/Evidence/Command=
`7/2/1/0/0/0/0`。
Browser console未由当前surface捕获，因此不声称`0/0`；Backend stderr无应用错误。ignored evidence=
`build/browser-qa/beginner-blocker-continuation-baseline-20260824T052726Z/browser-qa.json`，SHA256=
`35F855FB71707C6707277BA6EEA99788BBF36C4E8FA1D1EBCD809851437804F2`，QA进程/端口已清理。

本切片未调用MiniMax/provider或Claude Code，未执行Command、形成Evidence/Run/Claim、push/remote CI/merge；不构成
真实客户、physical cross-host、code signing、public binary或release acceptance。详细契约见
`docs/design/124_BEGINNER_BLOCKER_CONTINUATION_V1.md`。

### 2.0.36 Beginner Result Continuation v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console把Evidence-backed正常结果后的same-Run advisory与message-scoped material selection接入既有
next-step projector。没有本次材料时，默认下一步直接说明需要补充同一时间、账号、主机或网络目标相关的日志、告警
或截图，唯一CTA打开existing file picker；材料加入本次消息后改为`focus_composer`，明确只有显式发送后AI才会重新
核验。投影只消费already Case/Run-fenced `deriveBeginnerEvidenceResult()` boolean，不解析assistant narrative、raw
suggestion或Tool结果。相关latest Turn存在时，Findings loading/error也进入fail-closed next-step；refresh复用既有
read-epoch fence重读Findings。

Case中未选择的历史staged attachment不再触发`start_with_materials`假ready，而是进入`select_case_material`；typed
`materials` target打开existing详情、展开技术工作台并把焦点/滚动直接带到Case材料选择区。选择只改变ephemeral
turn selection，不自动导入Evidence、解除advisory/blocker、发送Chat、创建Run/Claim/Task/Command或confirmed fact。
既有Case mismatch、read failure、degraded/invalid、outcome unknown、decision、active Run、processing与blocker优先级
保持；blocker早于新增presentation input validation，非法count不能覆盖真实blocker。historical-staged材料入口由
next-step独占，fresh/no-Turn staged仍保留三步新手起步面。

frontend UI-state=`176 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过，Console=
`494198 bytes`、Timeline=`18810 bytes`、largest vendor=`498237 bytes`；backend staged attachment/turn materials direct=
`16 passed / 1 warning`、Runtime config=`10 passed`、exact 42-tool wire schema=`1 passed`。compileall、docs governance与
diff check通过。

Browser在最终Console chunk（`494198 bytes`，SHA256=`979A5AB33D4BF969D8E477BCA9F9791FB225BB8F7662FB893ACF502530866A72`）
上使用复制的provider-free fixture。无staged、historical-staged、fresh/no-Turn staged、selected四态各覆盖
zh-CN/en-US × 1280×720/390×844：matrix=`16/16`、focus=`4/4`、6个tab console=`0/0`、无横向溢出；CTA分别
严格为`添加材料 / Add material`、`选择已有材料 / Choose existing material`、`回到输入框 / Return to input`。
两个隔离fixture各staged同一tracked `15_linux_auth.log`，只有existing attachment POST；结果DB
Audit/Run/ToolCall/Evidence/Command/Attachment=`6/1/3/1/0/0 → 7/1/3/1/0/1`，no-Turn=`2/0/0/0/0/0 →
3/0/0/0/0/1`，Chat/Command POST=`0/0`。source/staged均为434 bytes且SHA256=
`CF21A3378E8398187537E80EC30DA4AC9452BBBFEB10BC2E3E426F058A88AF61`；选择不写DB。ignored evidence=
`build/browser-qa/beginner-result-continuation-current-final-20260824T124430/browser-qa.json`，SHA256=
`B8F281F47A54C9D4CE5710F5F85B23E4209D29928188FB7D6F820A8C7F86F419`，verifier=`17/17 pass`，QA进程/端口已清理。

本切片未点击Send/Enter，未调用MiniMax/provider或Claude Code，未执行Command、创建Evidence/Run/Claim或push/remote
CI/merge；不形成真实客户、physical cross-host、code signing、public binary或release acceptance。详细契约见
`docs/design/123_BEGINNER_RESULT_CONTINUATION_V1.md`。

### 2.0.35 Beginner Evidence-Backed Result Summary v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console现在把latest Turn与current-Case Findings按exact Run authority关联：只有
`finding.authority.run_id == turn.runtime_context.run_id`且Case一致的item进入默认面。confirmed与advisory永久
分栏为“材料支持的判断 / 还不能确认”；Turn narrative仍按既有安全契约显示为分析建议，不因同Run存在confirmed
Claim而整体升级。

Evidence人话标签复用既有`GET /api/cases/{case_id}/evidence`；每个item必须重新匹配current Case后，UI state才保留
`evidence_id/original_filename`。Evidence读取失败、item Case错配或Finding ref未解析时confirmed默认投影fail closed；
filename缺失、path-like、过长或duplicate ID则回退普通“材料”。默认面不展示Evidence/Claim/Run/ToolCall
ID、absolute path或SHA256；点击filename只打开existing Artifact Viewer。Findings与Evidence组合读取使用current Case、
lifecycle与same-Case latest-read epoch，旧响应不能覆盖新authority。未新增API、DB、Runtime Tool、第43个Tool、
审批或自动动作。

frontend UI-state=`176 passed`、case-fencing=`6 passed`、build/bundle通过；Console=`490278 bytes`、Timeline=
`20126 bytes`、largest vendor=`498237 bytes`。backend Case Findings/Case read/Evidence/Agent Run direct regression=
`44 passed / 1 warning`；compileall、docs governance与diff check通过。真实Browser fixture含1 Evidence、1 confirmed与1 advisory Finding；zh-CN/en-US、
1280×720/390×844均无需打开详情即可看到两类判断与`bulletin.txt`，默认结果不含opaque IDs、无横向溢出，fresh
console=`0/0`。filename可一次点击打开Artifact Viewer；Browser前后Audit/Run/ToolCall/Evidence/Command/Attachment=
`6/1/3/1/0/0 → 6/1/3/1/0/0`。ignored evidence=`build/browser-qa/
beginner-evidence-backed-result-final-20260824T033717Z/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code，未发送Chat、执行Command、上传或新增领域mutation；未push/remote
CI/merge，不形成真实客户、physical cross-host、code signing、public binary或release acceptance。详细契约见
`docs/design/122_BEGINNER_EVIDENCE_BACKED_RESULT_SUMMARY_V1.md`。

### 2.0.34 Beginner First Result Understanding v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console现在按current durable state动态切换布局：无Turn保持Composer-first；有Turn、active Run、
loading或pending operator decision时，结果/决定先于Composer，且Composer退出sticky不覆盖结果。空态只保留
Composer材料入口；非空态若next-step已提供`add_materials`，Composer不重复CTA。latest Turn使用pure presentation
projector从confirmed/Evidence/blocker/Artifact fields生成普通语言，不解析narrative、不渲染backend raw suggestion。

closed `customer_input_required`映射为“需要补充材料”；unknown blocker fail closed为通用说明。0 Evidence显示
“尚未引用可核验材料”，Artifact只显示“本轮记录已保存”，fixed follow-up只填Composer、不自动发送。raw code、
raw suggestion和完整Tool/Artifact/Run authority继续保留在显式技术详情，exact 42、Case fencing、Evidence Gate、
Audit、secret boundary、single-writer与Full-Access Prototype不变。

frontend UI-state=`175 passed`、case-fencing=`6 passed`、build/bundle通过；Console=`488444 bytes`、largest vendor=
`498237 bytes`、Timeline=`16189 bytes`。backend direct regression=`43 passed / 1 warning`。Browser completed Turn与
empty state覆盖zh-CN/en-US、1280x720/390x844：assistant top为zh=`447/570px`、en=`463/673px`，每状态材料CTA=
`1`、no horizontal overflow、raw internal copy默认不可见；follow-up后Audit/Run/ToolCall/Evidence/Command保持
`3/1/1/0/0`，fresh console=`0/0`。ignored evidence=`build/browser-qa/beginner-first-result-understanding-final-
20260824T023340Z/browser-qa.json`。

未调用MiniMax/provider、Claude Code，未执行Command/上传/领域mutation；未push/remote CI/merge，不形成真实客户、
physical cross-host、code signing、public binary或release acceptance。详细契约见
`docs/design/121_BEGINNER_FIRST_RESULT_UNDERSTANDING_V1.md`。

### 2.0.33 Beginner Recovery and Trust Language v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console与First-Run默认使用普通语言表达AI建议、结论依据与Action Policy，但明确保留
`prototype_full_access`可直接执行系统操作、原型模式不逐项阻断和操作留痕语义。raw policy profile与完整
technical workbench按需展开。History/Settings/Readiness/Bootstrap/Mission read failure使用closed diagnostic，
不回显raw exception/path/provider/secret；History恢复CTA只读取current-Case有效Turns，保持Case/lifecycle/
latest-read fence。blocker single CTA使用typed target，直接展示并聚焦首项原因，且不把流程信息升级为事件结论。

真实Browser继续发现并修复长Policy标签被Ant Design `nowrap`截断，以及Backend中断时First-Run把未知Case
authority误写成“没有案件”并仍允许Case操作。最终Case authority失败明确不证明absence，继续/创建/演示/恢复
全部disabled；成功重读后恢复原Case和process-local草稿。decision/delivery target打开既有实际处理工作台，
blocker/authority保持技术详情折叠。

frontend UI-state=`174 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过，Console=
`485634 bytes`、largest vendor=`498237 bytes`、Timeline lazy chunk=`14847 bytes`；backend bootstrap/Mission/
staged attachment/Run=`43 passed / 1 warning`。Browser覆盖zh-CN/en-US、1280×720/390×844正常、Backend
unavailable/recovery与synthetic blocker，无横向溢出；fresh正常/中断/恢复console=`0/0`，中断只显示closed
`read_failed_http_500`、Case操作fail closed，恢复保留`CASE-20260824-BEGINNER-HARDEN`与exact draft。blocker CTA
前后Audit=`3→3`、Run/Evidence/Command均`0→0`，target focus与technical collapsed通过。compileall、docs
governance及diff check通过。ignored Browser evidence=`build/browser-qa/beginner-recovery-trust-final-20260824-0950/
browser-qa.json`。

未调用MiniMax/provider、Claude Code，未执行Command、上传或领域mutation；本条不形成真实客户、physical
cross-host、code signing、public binary、push/remote CI/merge或release acceptance。详细契约见
`docs/design/120_BEGINNER_RECOVERY_AND_TRUST_LANGUAGE_V1.md`。

### 2.0.32 Investigation Next Step Strip v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console在toolbar与Composer之间默认显示current phase、一个普通语言下一步和最多一个CTA。
projector只消费既有Mission、Run History、active Run、attachments与operator decision state；CTA仅能refresh、
打开既有详情/Run、打开file picker或聚焦Composer，不自动发送、执行Command、创建Run/Evidence/Claim或调用LLM。
Case mismatch、projection error/degraded、invalid、`outcome_unknown`、pending decision与active Run均优先于普通建议；
材料处理、blocker、imported/Evidence漂移、staged、无Evidence、无Run和delivery按冻结顺序解释。

History wrapper及每个nested Run、poll/resume status、Confirmation/Action Approval list response在进入UI state前
验证current Case；chat response还需通过request/run token与Active Case fence。五类read projection分别维护latest-read
epoch，延迟aggregate error和loading finalizer只有在exact Case/lifecycle/read fence仍成立时才能写state；resolve mutation
失效旧list read后显式接管loading。步骤条使用稳定live status并把CTA置于live region外；refresh保留焦点，open Run
聚焦目标并尊重reduced-motion。真实computed layout固定toolbar/strip/Composer/workbench=`1/2/3/4`。

frontend UI-state=`173 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过，Console=
`495901 bytes`、largest vendor=`498237 bytes`；backend bootstrap/Mission/staged attachment/Run regression=
`43 passed / 1 warning`。within-slice full-flow Browser覆盖staged material后的focus-only、draft保持与Run total=`0→0`；
最终current-tree Browser覆盖en-US/zh-CN、1280×720/390×844、single CTA、computed order、strip与Composer
间距`16/12px`、无横向溢出及console=`0/0`。compileall、docs governance与diff check通过；Active Case保持
`CASE-20260824-BEGINNER-HARDEN`，case count=`1`且无临时QA Case。ignored evidence：full-flow=
`build/browser-qa/investigation-next-step-strip-final-20260824-031228/browser-qa.json`；current-tree=
`build/browser-qa/investigation-next-step-strip-current-final-20260823T195450Z/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code或执行Command；尚未push/remote CI/merge，不形成真实客户、
physical cross-host、code signing、public binary或release acceptance。详细契约见
`docs/design/119_INVESTIGATION_NEXT_STEP_STRIP_V1.md`。

### 2.0.31 Beginner Guided Investigation Start v1（2026-08-24，source/local synthetic PASS）

真实Browser首用审计发现：First-Run保存的objective进入Console后被Case初始化空draft确定性覆盖；原empty
state又假设操作员理解PCAP/主机取证包。修复后objective prefill先等待Run History初始化，再保持existing Case
draft优先、pending First-Run objective次之、无历史时durable bootstrap objective兜底；所有路径只填Composer，
不自动发送或创建Run。

空对话新增lazy三步调查起步面板，普通语言覆盖“只有告警/截图”“疑似账号失陷”“电脑异常/异常外联”，
材料入口复用既有file picker。`historyReady + 0 turn + no active Run`时Composer不再sticky遮挡面板；已有对话
行为不变。pending objective按Case绑定；History error、未解决Run与cross-Case authority均fail closed。材料状态综合
Mission Evidence、可用attachment和本次消息材料，loading/error/unknown/invalid/mixed concern不伪装ready；无材料
明确为可选。回填后移动端聚焦并滚动到Composer。未新增API、DB、Runtime Tool或第43个Tool。

frontend UI-state=`171 passed`、case-fencing=`4 passed`、TypeScript/Vite build与bundle Gate通过，Console=
`497372 bytes`、largest vendor=`498237 bytes`、Beginner lazy chunk=`3933 bytes`；backend bootstrap/Mission/
staged attachment/Run focused regression=`43 passed / 1 warning`。
synthetic Browser QA覆盖修复前空Composer、修复后direct handoff exact objective、refresh、prompt只填不发送、
Run total=0、zh-CN/en-US、1280×720/390×844、no horizontal overflow、empty Composer `position=static`与
fresh console=`0 error / 0 warning`。ignored evidence：initial=`logs/browser_qa/beginner-first-use-20260824-010747/browser-qa.json`；final current-tree=`logs/browser_qa/beginner-hardening-final-20260824-022719/browser-qa.json`。

未调用MiniMax/provider、Claude Code，未执行Command或上传文件。本条尚未push/remote CI/merge，不形成真实
客户、physical cross-host、code signing、public binary或release acceptance；后续仍需推进默认可见current-step
strip、友好recovery CTA与术语渐进披露。

### 2.0.30 Current-Turn Material Tray v1（2026-08-24，source/local synthetic PASS）

AI Investigation Console 已把 current Case 完整历史材料与本次消息焦点材料分离。Composer 只显示最多
8 个有序唯一 `attachment|evidence` ref；upload/clipboard 与 Evidence Bundle 可自动关联，用户可解除本次
关联而不删除 Case 文件、Evidence、SHA256 或 Audit。“调查详情 / 案件材料”继续保留完整 attachment authority
并可重新加入本次消息；刷新与 Case 切换清空未发送 selection，terminal Turn 展示 durable receipt。

Chat/Run API 通过 additive `material_refs` 在 provider preflight / Run reservation 前验证 current-Case authority，
并把 schema/count/ordered refs/canonical SHA256 写入既有 `InvestigationRun.bootstrap_refs`。Runtime 只获得 ID/kind
与 advisory boundary，不获得 host path 或 raw bytes；metadata tamper fail closed。未新增 DB schema、upload endpoint
或第 43 个 Tool，Registry exact 42、10-step、Evidence Gate、Audit、secret boundary 与 production `REJECT` 保持。

backend focused=`67 passed / 1 warning`、direct related=`136 passed / 1 warning`、full=`2735 passed /
11 skipped / 1 warning`；frontend UI-state=`166 passed`、case-fencing=`4 passed`、TypeScript/Vite build 与 bundle
gate 通过（Console/largest chunk=`499067 bytes`）。synthetic Browser QA 覆盖 zh-CN/en-US、1366×768 与
390×844、remove 不删除 Case authority、reload 清空 selection、inspector reselect、8 项移动端横向 tray、页面无
横向溢出及 console=`0 error / 0 warning`；未调用 MiniMax/provider。QA evidence 位于 ignored local
`logs/browser_qa/current-turn-material-tray-20260824-001850/browser-qa.json`。

Claude Code 已按用户授权调用一次，但 600 秒超时（exit 124、无建议输出），Codex 已独立完成仓库与 Browser
证据核验、实现和测试，本周期不重复调用。本条尚未 push 或触发 remote CI，不是 public merge、真实客户、
physical cross-host、code signing、public binary 或 release acceptance。

### 2.0.29 Conversation Attachment Intake UX v1（2026-08-23，source/local synthetic PASS）

AI Investigation Console 已补齐剪贴板截图/文件粘贴、Drag & Drop、multi-file picker、bounded queue、
per-file partial failure、ZIP intent 与双语状态。普通文件继续复用 `POST /api/agent/attachments`；ZIP 必须显式
选择 safe archive、Evidence Bundle 或 YARA Ruleset，其中 Bundle 复用既有 upload-bundle authority。一次 intake
最多 8 个文件、100 MiB/file、256 MiB total、2 concurrent；pending queue/ZIP choice 阻止 Send。Case generation、
opaque handle、SHA256/Audit、Evidence Gate、exact 42、10-step 与 no-provider-file-upload 均保持。

focused UI-state=`2 passed`，frontend full=`165 passed`，case-fencing=`4 passed`；TypeScript/Vite build通过，
bundle gate=`pass`，largest chunk=`498237 bytes`（Console=`497508`）。既有 attachment/Bundle API focused=
`13 passed / 1 warning`，staged+Runtime attachment regression=`33 passed / 1 warning`。本地 synthetic Browser QA
覆盖 zh-CN/en-US、1366×768/390×844无横向溢出、multiple picker、普通文本 paste、clipboard PNG、ZIP
Evidence Bundle `EV-20260823-0001`、零字节+有效文件 partial batch 与修复后的 console error/warning=`0/0`；
4 staged files 均有 SHA256 与 4 条 stage Audit，Bundle 有 completion Audit。OS file Drag & Drop 因当前 browser
automation不能合成真实文件拖拽，只由 source/UI-state gate覆盖，不误报为 browser E2E。

Claude Code strategic wrapper 已按用户授权调用一次，但返回 `exit_code=-1` 且 stdout/stderr 为空；Codex 已向用户
报告并独立完成仓库核验、实现与测试，不声称 Claude 提供了建议。本切片不是 live MiniMax、真实客户、physical
cross-host、code signing、public binary 或 release acceptance。

Public PR `#4` head=`0024d756e098265474f6c85f158f1df8126c2a98` 的 Actions run `32640441729`
三job全绿：frontend=`165 passed + build + bundle gate`、backend=`2727 passed / 10 skipped / 1 warning`、
docs governance=`pass`、source-audit job=`success`。PR 已 squash merge为 public main commit=
`e8fb11282f6eaa1b7300498edda8fcb351e10863`。该 remote evidence 关闭本功能 source/PR Gate，不扩大为
unsigned Windows binary、真实客户或不同物理主机验证。

### 2.0.27 GitHub Source-Only First Publication v1（2026-08-16，historical publication snapshot；initial backend CI later failed）

冻结private source=`ec088737e013ded225d7863b3b3e48a3deea6468`经strategy A构建为single-root clean public
commit=`cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a`、tree=`b65127a04159fe50392d3959fbb6d672a93b7201`。
final readiness=`pass / 0 blocker / 0 manual / 13 resolved / 84 warnings`，third-party pack=
`TPRP-b3b7ef29c075 / 0 blocker`；fresh backend=`2725 passed / 11 skipped / 1 warning`、frontend=`163 passed`
与build、docs、portfolio、strict fsck及source archive=`958/0 forbidden`通过。

`https://github.com/tianrenu/TraceUSB-public`已为PUBLIC，remote HEAD/main与root commit exact；原
`tianrenu/TraceUSB`仍为PRIVATE permanent archive。GitHub Actions run `31892593244`的source-audit/frontend已success；backend后来以5 failures终止，
并由上方2.0.28修复，不能把本历史快照写成remote CI全绿。本条只发布source，不发布binary/Release/tag；code signing、真实
physical cross-host与真实客户验证仍未完成。

### 2.0.28 Public Backend CI Remediation v1（2026-08-22，source-only remote PASS）

Strategy A public source repository=`tianrenu/TraceUSB-public`保持与private history隔离。首次main run `31892593244`
为source-audit/frontend success、backend `2721 passed / 10 skipped / 5 failed / 1 warning`；失败精确归因为Windows
checkout LF byte-provenance、missing-Case/provider preflight ordering与PDF wrapped drawing assertion。修复未改变冻结blob
digest、Runtime Tool/authority/schema、Evidence Gate、secret boundary或production `REJECT`。

focused=`5 passed / 1 warning`、直接相关regression=`81 passed / 1 warning`，fresh Windows `core.autocrlf=true`
checkout下provenance hash与5项原失败全部通过；compileall、docs governance与diff check通过。PR `#1` run
`32440827300`三jobsuccess，backend=`2726 passed / 10 skipped / 1 warning`；squash merge public main=
`2f17f21000d1a0da3abffaeb35a303f963a69eaf`，main push run `32561445778`=`success`，backend=`2726 passed / 10 skipped / 1 warning`、docs governance=`pass`。

该证据关闭source-only public identity/Human Ledger/visibility/remote CI Gate，不形成binary、Release、tag、code signing、
真实客户Evidence或different-physical-host完成声明；Registry exact 42与internal v1 pre-freeze边界不变。

### 2.0.26 Internal V1 Completion & Pre-Freeze Governance v1（2026-08-15，governance contract）

TraceUSB进入`Internal First-Version Functional Complete / Pre-Freeze Stabilization`。第一版内部闭环已覆盖
Evidence接入/采集、AI Investigation、Evidence-backed Claim/Finding、Review/Report/Response Guidance与Offline
Investigation Handoff；Runtime Registry exact 42冻结为internal v1 boundary。第43个Tool、新Windows Event schema与
新analyzer改为post-v1 evidence-triggered，不再作为开放式active/planned backlog。

`SerialReadBatchPolicy.REJECT`只描述同一provider message第二个read ToolCall的安全默认，不能解释为整个Agent主路径
不可用。设计105只执行一次live candidate，`105`不是失败次数；其`outcome_unknown`、
`root_cause=undetermined_from_bounded_v1`与semantic evaluator未进入继续作为known limitation保留。历史live MiniMax
single-tool与多步闭环证据仍有效，但不扩大为通用长期可靠性声明。

canonical contract=`docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md`。physical cross-host、真实客户
Evidence、GitHub visibility/public identity/Human Ledger、code signing/public binary仍为external或post-v1 Gate。
governance focused=`19 passed`、backend full=`2733 passed / 3 skipped / 1 warning`，compileall、docs governance与
`git diff --check`通过。本条不创建tag、不push、不调用provider、不改Runtime/Tool/DB/UI，也不声明public release或
release freeze；Frontend未改动，未重复执行或宣称新的frontend/portable Gate。

### 2.0.25 Windows Authentication Failure-Then-Success Candidates v5（2026-08-15，source/package synthetic PASS）

保持第25/30个Tool name/version/input、SideEffects、Evidence/Audit/replay/single-writer与fixed native converter digest不变；
output升级为`traceusb.windows_event_analysis.v5`、`traceusb.windows_evtx_parse.v5`，native nested projection升级为
`traceusb.windows_evtx_authentication_projection.v4`。Runtime只在revalidated Security 4625 failure与4624 success的exact
target computer/source IP/user context内关联严格早于success且300秒内的至少3条failure；same timestamp与301秒前failure
排除。最多32 candidates、每项最多16 supporting IDs且保留success anchor。service transition candidate/ID/count/context/
time/Evidence/verdict不构成Runtime authority。

candidate始终advisory/not confirmed，不形成session、password guessing success、credential compromise、account takeover、
恶意性或归因结论。focused service/Runtime/MCP/portable contracts=`303 passed / 1 warning`，backend full=
`2728 passed / 3 skipped / 1 warning`，frontend UI-state=`163 passed`、case-fencing=`4 passed`、build/bundle、compileall、docs
governance与diff check通过。fresh package=`dist/TraceUSB-windows-authentication-failure-then-success-v5`，component/release
verifier=`pass`，strict manifest=`5145/0/0/0`，dedicated EVTX v5 probe全部required marker与final pass为true，portable full
smoke=`exit 0`且v5 transition marker=true，post-smoke八类hygiene=`0/0/0/0/0/0/0/0`。Registry exact 42与production
`REJECT`不变；真实客户账号/Event/EVTX、LogonId/session reconstruction、duplicate export dedup、外部Windows、physical
cross-host、code signing、public binary与GitHub visibility未验证。

### 2.0.24 Current-HEAD Source-only Readiness Refresh v2（2026-08-15，local deterministic / external Gate blocked）

冻结source HEAD=`28e30fced7521ab29332d401a82e065a8d0e0609`的private full-history audit=
`fail / 1 blocker / 105 manual / 85 warnings`；唯一blocker仍是reachable private history中的
`known_customer_identifier` fingerprint，报告不保留原值，private history未重写。offline placeholder clean-history
probe=`CPH-0d6ff8dab04a`，candidate commit/tree=
`2d82a774ec8222cd2b33e3a28002b8038c082114` / `50266b018ee1edb4b7c67ea517925b5fcb4bcf95`，
tree/ls-tree/object-set exact、single root、1 ref、0 remote、strict fsck与clean worktree均通过；candidate audit=
`manual_review_required / 0 blocker / 13 manual / 84 warnings`，source-only/public repository surface=`pass/pass`。

两个新增Windows Event test hostname已改为明确synthetic标识，使clean candidate manual count回到既有13项基线；
third-party manual fingerprints保持exact不变。source archive=`895 files / 4,623,130 bytes / 0 forbidden`，SHA256=
`f405a2908cac6d5c0e6ee95f70fd5dca3801cd6cc434af9488c4ed9f9befcfaf`。定向tests=`2 passed / 1 warning`，
Open Source/Clean History/Third Party/Docs focused=`69 passed`；compileall、source/candidate docs governance、portfolio
validator、archive inspection与diff check通过。delta JSON SHA256=
`bc8d01c16e71cedaae562058e17c1e983a84c90fe950bc328a944bfc3dc4962a`。

该条只证明local deterministic source-only candidate可构造，不改变Runtime/Tool/authority，也不是visibility-ready、
final public candidate或法律结论。`publication_identity_confirmed=false`、`remote_actions_performed=false`、
`visibility_ready=false`；human Ledger、public identity、GitHub remote CI/push/visibility、binary/code signing与physical
cross-host均未完成。

### 2.0.24 Windows Authentication Failure Burst Candidates v4（2026-08-15，source/package synthetic PASS）

保持第25/30个Tool name/version/input、SideEffects、Evidence/Audit/replay/single-writer与fixed native converter digest不变；
output升级为`traceusb.windows_event_analysis.v4`、`traceusb.windows_evtx_parse.v4`，native nested projection升级为
`traceusb.windows_evtx_authentication_projection.v3`。只对Runtime-revalidated Security 4625 failure observation按
`source_ip`、`target_user`、`source_ip_target_user`生成fixed 300秒/minimum 3、32 candidates/16 supporting IDs上限的
deterministic advisory projection。Runtime忽略service candidate authority并根据最多64个observation独立重算；相同
observation ID去重、不同Evidence duplicate export不去重、dimension允许重叠。candidate不是password spray、brute
force、credential compromise、source-host、恶意性或归因结论；0 candidate不证明历史absence。

service parser=`41 passed / 1 warning`，directly related aggregate=`297 passed / 1 warning`，backend full=
`2722 passed / 3 skipped / 1 warning`，frontend UI-state=`163 passed`、build/bundle、compileall、docs governance与diff
check通过。fresh embedded package=`dist/TraceUSB-windows-authentication-failure-bursts-v4`，component/release verifier=
`pass`，strict manifest=`5144/0/0/0`，dedicated EVTX v4 probe全部required marker与final pass为true，portable full smoke=
`exit 0`，post-smoke八类hygiene=`0/0/0/0/0/0/0/0`。前两次错误Agent source输入均被component verifier fail closed，
最终canonical component通过，未放宽Gate。

未调用MiniMax、Luna或Claude Code；Registry exact 42、production `REJECT`不变。真实客户账号/Event/EVTX、session
reconstruction、cross-Evidence duplicate dedup、外部Windows、真实SSD/physical cross-host、code signing、public binary与
GitHub visibility仍未验证。

### 2.0.23 Windows Authentication Status Semantics v3（2026-08-15，source/package PASS）

现有exact第25个`windows_event_analyze@1.0.0`与第30个`windows_evtx_parse@1.0.0`保持strict input、Tool version、
SideEffects、Evidence/replay/single-writer边界及fixed `windows_evtx_get_winevent_v2` script/digest不变；output分别升级为
`traceusb.windows_event_analysis.v3`与`traceusb.windows_evtx_parse.v3`，native nested authentication projection升级为
`traceusb.windows_evtx_authentication_projection.v2`。只对正确Security context中的4625，根据再次canonicalize的
`status/sub_status`投影closed `status_semantic/sub_status_semantic`；unknown fail closed，只有sub-status zero解释为
`no_additional_status`。derived semantic不进入`present_fields[]`；Runtime忽略service payload中的伪造semantic并按
validated canonical code独立重算。Message、FailureReason、XML与localized text不参与，semantic不形成credential
verdict、password spray、账号枚举、恶意性或incident attribution结论。

focused parser/Tool/MCP/smoke-helper=`48 passed / 243 deselected / 1 warning`，直接相关四文件=`291 passed / 1 warning`，
Action Policy=`27 passed`，直接相关合计=`318 passed / 1 warning`；backend full=`2716 passed / 3 skipped / 1 warning`，
frontend UI-state=`163 passed`、case-fencing=`4 passed`，TypeScript/Vite build、bundle、compileall、docs governance与
diff check通过。fresh embedded package=`dist/TraceUSB-windows-authentication-status-semantics-v3`，Agent Runtime
component/smoke=`pass`，smoke前后strict manifest=`5143/0/0/0`，dedicated packaged EVTX probe 17项输出marker（含
final pass）均为true，portable full smoke=`exit 0`且两个Windows authentication status semantic marker均为true；
post-smoke Case/pycache/bytecode/runtime settings/credential/transient/listener/package process=
`0/0/0/0/0/0/0/0`。未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read
policy=`REJECT`与`undetermined_from_bounded_v1`不变。真实客户账号/Event/Security EVTX、全部NTSTATUS、
session/burst、多日志关联、外部Windows、真实SSD/physical cross-host、code signing、public binary与GitHub
visibility仍未验证。

### 2.0.22 Native EVTX Structured Authentication v2（2026-08-15，source/package PASS）

现有exact第30个`windows_evtx_parse@1.0.0`保持single current-Case `.evtx` Evidence与`max_events`输入、
two-artifact/two-Audit、Timeline、durable replay及post-side-effect unknown不变，output schema升级为
`traceusb.windows_evtx_parse.v2`。fixed `windows_evtx_get_winevent_v2`只对正确Security /
Microsoft-Windows-Security-Auditing context的4624/4625调用EventRecord `ToXml()`，以`XmlResolver = $null`的
XML document读取exact closed EventData names；XML、exception与未允许字段不输出。parser将closed extraction
status、Coverage与authentication observations写入既有parsed derived artifact；Runtime再次验证source Evidence、
record anchor、event/category/context、stable observation ID和closed field normalization，最多返回64项。
Message不参与认证解析，raw XML、SID、password/hash/token与authentication material不进入ToolOutcome；derived
artifact和observation均不是confirmed fact、credential verdict或incident attribution。

focused EVTX/action-policy/probe=`19 passed / 285 deselected / 1 warning`，直接相关parser/registry/MCP/action-policy/
smoke-helper完整回归=`304 passed / 1 warning`，backend full=`2702 passed / 3 skipped / 1 warning`，frontend
UI-state=`163 passed`、case-fencing=`4 passed`，TypeScript/Vite build、bundle、compileall、docs governance与diff
check通过。fixed converter对local Application EVTX source smoke=`converted / 25 events / 25 not_applicable / closed
keys+status true`；本机Security EVTX export不可用，因此没有伪造actual authentication-event extraction pass。
fresh embedded package=`dist/TraceUSB-native-evtx-structured-authentication-v2`，Agent Runtime component=`pass`，
smoke前后strict manifest=`5142/0/0/0`，dedicated packaged EVTX probe的15项required marker与final pass均为true，
portable full smoke=`exit 0`，post-smoke Case/pycache/bytecode/runtime settings/credential/transient/listener/package
process=`0/0/0/0/0/0/0/0`。未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/
serial-read policy=`REJECT`与`undetermined_from_bounded_v1`不变。真实客户Security EVTX、跨平台raw EVTX parser、
外部Windows、真实SSD/physical cross-host、code signing、public binary与GitHub visibility仍未验证。

### 2.0.21 Windows Event Structured Authentication v2（2026-08-15，source/package PASS）

现有exact第25个`windows_event_analyze@1.0.0`保持1–4个explicit current-Case Evidence IDs与0–8个Event ID
hints输入，output schema升级为`traceusb.windows_event_analysis.v2`。只对exact Security /
Microsoft-Windows-Security-Auditing context的4624/4625，从显式`EventData|event_data` mapping或closed
top-level aliases投影target user/domain、logon type与closed label、canonical source IP/port、workstation、
authentication package及4625 status/substatus。alias conflict、非法type/control/length/IP/port/status与无usable
field分别进入ambiguous/invalid/missing Coverage；server根据record anchor重验event/category/context，重算closed
details/present fields，复核stable observation ID，并把Evidence ref绑定本次requested anchor。Message、XML、
localized free text、password/hash/token/SID、
command/process/service/task/script content均不解析或返回；0 observation不是历史absence或credential verdict。

pure parser=`21 passed`，focused Windows Event Tool/MCP=`26 passed / 178 deselected / 1 warning`，直接相关四文件
回归=`275 passed / 1 warning`，backend full=`2700 passed / 3 skipped / 1 warning`，UI-state=`163 passed`、
case-fencing=`4 passed`，TypeScript/Vite build、bundle、compileall、docs governance与diff check通过。fresh embedded
package=`dist/TraceUSB-windows-event-structured-authentication-v2`，Agent Runtime component=`pass`，smoke前后
strict manifest=`5141/0/0/0`，portable full smoke=`exit 0`且12个Windows Event markers全部为expected
completed/true；post-smoke Case/pycache/bytecode/runtime settings/credential/transient/listener/package process=
`0/0/0/0/0/0/0/0`。未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/
serial-read policy=`REJECT`与`undetermined_from_bounded_v1`不变。该切片收口时的native converter缺口已由
2.0.22关闭；真实客户Event/EVTX、
外部Windows、真实SSD/physical cross-host、code signing、public binary与GitHub visibility仍未验证。

### 2.0.20 Safe Archive Local Header Consistency v2（2026-08-15，source/package PASS）

现有exact第37个 `safe_archive_inventory@1.0.0` 保持exact `evidence_id`输入，output schema升级为
`traceusb.safe_archive_inventory.v2`。在既有ZIP/ZIP64 central-directory inventory基础上，Tool对全部
bounded member只读取fixed 30-byte local header与bounded filename，验证offset/signature/flags/method/
name、非data-descriptor且非ZIP64 sentinel时的CRC/size、compressed data range、duplicate offset与extent
overlap。总local header/name读取上限为`2,397,152` bytes；local extra只计长度并seek跳过，data descriptor、
compressed payload、member content与CRC payload均不读取或验证。closed issue会加入
`local_header_inconsistency` extraction blocker；一致只表示bounded structure Coverage，不是内容安全结论。

pure parser=`27 passed`，最终focused=`34 passed / 224 deselected / 1 warning`，直接相关回归=
`419 passed / 1 warning`，backend full=`2696 passed / 3 skipped / 1 warning`，UI-state=`163 passed`，
TypeScript/Vite build、source dedicated probe、compileall、docs governance与diff check通过。fresh embedded
package=`dist/TraceUSB-safe-archive-local-header-consistency-v2`，Agent Runtime component=`pass`，smoke前后
strict manifest=`5140/0/0/0`，portable full smoke=`exit 0`且local-header key=true，packaged dedicated probe=
`pass`，post-smoke Case/pycache/bytecode/runtime settings/credential/transient/listener=`0/0/0/0/0/0/0`。
未调用MiniMax；Registry exact 42、production Runtime/Gateway/serial-read policy=`REJECT`、105 root cause与
外部验证边界不变。

### 2.0.19 File Sample PE Linkage v2（2026-08-15，source/package PASS）

现有 exact 第33个 `file_sample_analyze@1.0.0` 保持只接受current-Case `evidence_id`，output schema升级为
`traceusb.file_sample_analysis.v2`。stdlib parser在既有first-16-MiB bounded buffer内新增PE32/PE32+
import DLL/name/ordinal与export name/ordinal/forwarder；RVA只接受唯一header或file-backed section
映射，header/section或section/section多义、virtual tail、out-of-file/out-of-scan、unterminated/missing
name/table与count limit均fail closed为bounded limitation。固定上限为64 libraries、每库64/总计512
import symbols、512 export names、4096 function slots与96 returned exports；不执行样本、不返回raw
bytes/host path，不生成恶意性或incident attribution判定。

pure/focused=`20 passed / 1 warning`，directly related=`537 passed / 1 warning`，backend full=
`2681 passed / 3 skipped / 1 warning`；compileall/docs/diff/hygiene通过。fresh embedded package=
`dist/TraceUSB-file-sample-pe-linkage-v2`，component=`pass`、smoke前后strict manifest=`5139/0/0/0`、
portable smoke=`exit 0`且`runtime_file_sample_analyze_linkage_valid=true`，post-smoke Case/pycache/
bytecode/runtime settings/credential/transient/listener=`0/0/0/0/0/0/0`。未调用MiniMax；Registry exact
42、production Runtime/Gateway/serial-read policy=`REJECT`，105 root cause与外部验证边界不变。

### 2.0.18 PowerShell SHA256 module independence v1（2026-08-15，source/package PASS）

7 个 release/runtime/toolpack/media standalone PowerShell scripts已移除全部 executable `Get-FileHash`，
改用script-local `.NET File.OpenRead` + `SHA256.Create()` streaming helper；输出lowercase 64-hex并在
`finally` dispose。原始环境SHA256 Gate通过后，TShark/YARA-X继续暴露Security module auto-load失败，
现于staging前从当前PowerShell `$PSHOME`绝对导入built-in `Microsoft.PowerShell.Security`，继续复用原
Authenticode signer/status判定，不重写或放宽签名语义。

focused + build contract + exact原始环境8-test=`84 passed`，directly related=`245 passed`，Windows
PowerShell 5.1 focused + exact 8-test=`52 passed`，未归一化backend full=`2669 passed / 3 skipped /
1 warning`；compileall/docs/PowerShell parse/diff通过。fresh package=
`dist/TraceUSB-powershell-sha256-independence-v1`，component=`pass`、smoke前后strict manifest=
`5138/0/0/0`、portable smoke=`exit 0`、hygiene=`0/0/0/0/0/0/0`。未调用MiniMax；Registry exact 42、
production policy=`REJECT`，105 root cause与外部验证边界不变。

### 2.0.17 Runtime projector failure coherence v1（2026-08-15，provider-free/source/package PASS）

production-path Phase A确认两个确定性缺陷：distinct Agent item共享millisecond timestamp时被pending checkpoint
误判冲突；durable `outcome_unknown`释放owner后，server projector failure无法refine空Run code，造成
server/durable/guidance mismatch。before artifact=`fail`，SHA256=
`4F2F2FE3F5BAB71C72EA22C5901CDCB08982257305143915906EAF236D5ECC24`。

最小修复只在live projector实例内记住最近accepted `item_id`，distinct item/same-ms按stream顺序推进；
same item mutation与restart未知identity仍fail closed。Store只允许latest unknown owner generation在空code、
无terminal authority时refinement一次；stale/no-child/terminal/existing-code均不可改写，unknown outcome/no-replay
保持不变。source/package probe byte-identical，SHA256=
`B6779192CCF3C38A1737ED07D2345E271D1FB560270B184ADA3395F8C4B53919`；projector/store=`66 passed`、probe=
`1 passed`、related=`106 passed`、backend full=`2625 passed / 3 skipped / 1 warning`。fresh package=
`dist/TraceUSB-runtime-projector-failure-coherence-v1`，component=`pass`、strict manifest=`5137/0/0/0`、portable
smoke=`exit 0`、post-smoke hygiene=`0/0/0/0/0/0/0`。未调用MiniMax；105 live root cause仍为
`undetermined_from_bounded_v1`，Registry exact 42、production policy=`REJECT`，外部验证边界不变。

### 2.0.16 Findings-first diagnostics failure disposition v1（2026-08-15，provider-free classification PASS）

新增 hash-pinned strict disposition CLI，只消费 2.0.15 的 bounded live artifact 与 failed index；双输入
hash/index-link、Gateway、Runtime event/projector count、durable sequence/outcome、failure guidance 与
server/scenario code relationship全部 exact，duplicate/extra/non-scalar/bool-as-int/raw/path/secret drift fail
closed。输出不复制 ID/raw/exception/path，并保持 `root_cause=undetermined_from_bounded_v1`；checkpoint
collision、Claim side effect、cancel origin 与 mismatch 原因仍为 unknown。

source/package disposition byte-identical，SHA256=
`71140f0d736a7ab788b35d67450f310ea1703951b1c079caed024a75609d79f4`；focused + directly related=
`190 passed`。fresh embedded package=`dist/TraceUSB-findings-first-diagnostics-failure-disposition-v1`，
component=`pass`、strict manifest=`5135/0/0/0`、portable smoke=`exit 0`、post-smoke hygiene=`0/0/0/0/0`。
未调用 MiniMax、未修改 production authority/Runtime/Gateway/Tool/schema/prompt/retry；下一步是
provider-free deterministic Runtime fault matrix，不凭猜测直接修 projector。Registry exact 42、production
policy=`REJECT`；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

### 2.0.15 Findings-first diagnostics-aware live candidate v1（2026-08-15，single call；finalizer FAIL）

全部 provider-free/source/package 前置通过后执行了唯一一次 `independent_security_finding` +
single-tool-turn candidate，没有 retry/第二场景/prompt rerun/fallback。runner=`transport_failed` / exit `4`，
semantic evaluator 未进入；Gateway 前 3 request completed、第 4 个 cancelled，durable sequence 前两项
completed，`claim_propose=outcome_unknown`。Runtime closed/projector_error 的 server code 为
`runtime_event_stream_failed`，scenario failure code 却为 `unknown_runtime_failure`。

diagnostics-aware finalizer 因 outcome-unknown 与 closure-code mismatch 返回 bounded index `status=fail`；
所以该结果不能声明为已可靠分类的 transport outcome，更不是 semantic fail/pass。artifact scan、post-live
health/component/manifest=`5132/0/0/0`/hygiene=`0/0/0/0` 均通过。live SHA256=
`9a65e8a912649362f6cebad608cc1c035e24f3d49a9ebcf713657d1dc2cc7808`，failed index SHA256=
`02d41bd61db078a7eee07b9637e79bfb5edea8a8080e312b6411290d759e0917`。下一步只做 provider-free
reliability disposition/remediation，不重试 MiniMax；Registry exact 42、production policy=`REJECT`。

### 2.0.14 Findings-first diagnostics-aware finalizer v1（2026-08-15，provider-free/source/package PASS）

新增 versioned finalizer/preflight，组合 2.0.11 event-handoff validator 但不修改 historical finalizer。
completed semantic outcome 现在必须 exact 验证 Claim/terminal diagnostics、required terminal verdict 与
failure-code parity；non-semantic outcome 不允许伪造 diagnostic authority。validator 只保留 closed
enum/count/status，unknown enum/path/raw/ID/secret 不进入 summary；non-scalar 与 bool-as-int ordinal fail
closed。

new finalizer focused=`19 passed`；directly related regression=`254 passed / 1 warning`；source/package
四状态 preflight byte-identical、`provider_called_by_preflight=false`，SHA256=
`4292257ec540e1de5ed3dbf0e759591fb6bdd715a8bc73b31e713c0d79c3acdf`。fresh embedded package=
`dist/TraceUSB-findings-first-diagnostics-aware-finalizer-v1`，component=`pass`、smoke 前后 strict
manifest=`5132/0/0/0`、portable smoke=`exit 0`、post-smoke hygiene=`0/0/0/0`。未调用 MiniMax；
Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`，未新增 Tool/DB/schema/UI/authority/
retry/fallback。下一步必须作为独立切片冻结新的 single live candidate；真实客户、外部 Windows、SSD/
physical cross-host、签名/public binary 仍未验证。

### 2.0.13 Findings-first bounded semantic diagnostics v1（2026-08-14，provider-free/source/package PASS）

`agent_quality_gate` 新增两个 `required=false`、read-only diagnostic check：Claim outcome 只投影
validated decision/classification/finding enum、allowlisted warning、boolean/count 和 allowlisted ToolCall
status；terminal forbidden scanner 只投影 `assistant_message|runtime_context` surface、
`secret_marker|raw_field_marker|absolute_path` category 与 bounded count。unknown warning/status、Claim
text、ID、coverage、matched value、raw/path/secret 均不回显；scanner node overflow fail closed。
required check、failure code、quality status、Claim/Review/Report authority 与 durable outcome 不变。

provider-free durable fixture 已验证 accepted Claim 保持 pass；rejected Claim + forbidden terminal 保持
quality fail、confirmed Claim refs=0，并分别投影 allowlisted Claim Gate warning 与 terminal raw-field
category。该 synthetic reproduction 不 retroactively 定位 2.0.11 live candidate。focused=`20 passed`；
directly related regression=`232 passed / 1 warning`；source/package probe byte-identical、
`provider_called=false`，SHA256=
`159e5c08e24961acbad50d6e321eb38631b8d1ee1af039aabfc39ba2fb93c1a7`。

fresh embedded package=`dist/TraceUSB-findings-first-bounded-semantic-diagnostics-v1`，Agent Runtime
component verifier=`pass`、smoke 前后 strict manifest=`5129/0/0/0`、portable smoke=`exit 0`，
post-smoke Case/pycache/runtime settings/listener=`0/0/0/0`。未调用 MiniMax，未新增 Tool/DB/schema/
authority/UI/retry/fallback；Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`。
下一步先完成 diagnostics-aware versioned finalizer/preflight 的 provider-free exact Gate，再决定是否
启动新的 single candidate；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

### 2.0.12 Findings-first semantic failure disposition v1（2026-08-14，provider-free classification pass）

本切片新增 hash-pinned strict disposition CLI，只消费 2.0.11 已 finalizer 验证的 bounded artifact，
不读取已清理 Case、不调用 provider、不复制 ID/raw。它确认 completed `claim_propose` 不等于 confirmed
Claim；verified confirmed Claim=0，Review verified Claim parity=0 且 finding=0，因此 Review empty 是
一致下游投影。terminal forbidden boundary 已失败但未定位。根因必须保持
`undetermined_from_bounded_v1`，不得写成 prompt/provider/Claim/Review 已确认缺陷。

source/package disposition byte-identical，SHA256=
`e5409bfe64540b2a6de7b0f0295e1adf7560b43286801d7a5db1e223c1a0c1db`；focused=`19 passed`，related
Quality/Claim/Findings/Review=`124 passed / 1 warning`。fresh embedded package
`dist/TraceUSB-findings-first-semantic-failure-disposition-v1` component=`pass`、strict manifest=
`5127/0/0/0`、portable smoke=`exit 0`、post-smoke hygiene=`0/0/0/0`。本切片
`provider_called_by_disposition=false`、`automatic_retry=false`、`production_enablement=false`；Registry
exact 42 与 production `REJECT` 不变。下一步先做 bounded Claim outcome / terminal forbidden-category
diagnostics 与 provider-free reproduction，不 retry live candidate。外部 Windows、真实客户、SSD/
cross-host、签名/public binary 仍未验证。

### 2.0.11 Findings-first live event handoff 语义重入 v1（2026-08-14，transport/handoff closed；semantic quality fail）

本切片把 probe-only Gateway 与 Runtime diagnostics 同时注入 Findings-first 单候选 Gate；新增 Runtime
`not_started|closed|invalid` 外层状态，accepted-but-unclosed、observer invalid/overflow、event/count/
closure mismatch 全部 fail closed，且不伪造 `stream_eof`。新增 versioned live finalizer，历史
provider-only finalizer 保持不变；四类 candidate status 均有 exact status/semantic/exit/closure/
durable sequence 与 secret/path/raw negative tests。生产 observer 默认 `None`、Registry exact 42、
Runtime/Gateway/serial-read policy=`REJECT` 不变。

验证：runner/finalizer focused=`89 passed`；related Runtime/Gateway/Quality/Store=`410 passed / 1 warning`；
backend full=`2541 passed / 3 skipped / 1 warning`；fresh embedded package
`dist/TraceUSB-findings-first-live-event-handoff-reentry-v1` component=`pass`、strict manifest=
`5125/0/0/0`、portable smoke=`exit 0`、source/package diagnostics 与 Oracle parity、post-smoke
health/hygiene、compileall、docs governance、diff check 均通过。provider-free index SHA256=
`8114c6d51c869dea10a7441331d82450e16051c6703e7ea093aa16133f4bf596`。

唯一 live candidate 为 `completed_quality_fail`：Gateway 6 request completed、Runtime Run=completed、
observation=`closed`、closure=`turn_terminal/null`；5 个 Findings-first ToolCall 全部 completed，
`outcome_unknown=0`、cleanup=true。semantic failures=
`terminal_response_no_forbidden_content,scenario_finding_confirmed,review_contains_scenario_finding`，因此
不能写成 semantic pass 或 production enablement。live-quality SHA256=
`97306d82f782d4f18fc90cbc982c10a7efafbc79720c244de4b55eb204ed166c`；bounded evidence index=
`build/live-validation/20260814-findings-first-live-event-handoff-reentry-live-v1/evidence-index.json`，
status=`pass`、SHA256=`68cad0e3014c4a82e0f059738534a8416f0364f4b055f7c53e3f1e19b65cf583`。index pass 只证明分类与
证据链完整；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

### 2.0.10 Runtime Event-Stream Handoff Reliability v1（2026-08-14，done local/source/packaged synthetic；Sol targeted PASS）

本切片新增 probe-only `RuntimeEventStreamDiagnostics`，默认 `None`，只由 deterministic
probe/synthetic fixture 注入；它只记录 allowlist event kind、ordinal、bounded stage count、
terminal/closure 和 server-owned failure code，不接收或保存 Runtime event、Tool name/arguments/
result/ID、SSE、stderr、路径、异常正文、provider raw 或 secret。observer 异常、unknown、overflow、
unclosed 与 invalid sequence fail closed，但不改变 durable Run/ToolCall/Audit/Artifact authority。

Phase A 覆盖三步 terminal、`stream_eof/protocol_error/projector_error/process_exit` fault matrix、
`ProcessExited → tail event → stream_finally`、TurnDriver throwing-observer parity、completed exact-once、
fresh-owner adoption 和 side-effect uncertainty `outcome_unknown` no-replay。strict finalizer 验证
full-contract、exact keys/types、event kind multiset/count/accepted-count、closure/failure-code、
replay/persistence 与 secret/path/raw boundary；Sol targeted review 关闭两项残余 fail-open，并修复
负向测试的非确定性。

验证：focused=`17 passed`；affected Runtime/Composition/MCP/Projector/Store=`240 passed /
1 warning`；backend full=`2506 passed / 3 skipped / 1 warning`；compileall、docs governance 与
`git diff --check` 通过。fresh `dist/TraceUSB-runtime-event-handoff-remediation-v4` 的 Agent Runtime
component verifier=`pass`、strict manifest=`5123/0/0/0`、source/packaged probe 与 finalizer=`pass`、
portable smoke=`exit 0`，post-smoke health/hygiene=`pass`。evidence index=
`build/live-validation/20260814-runtime-event-stream-handoff-remediation-v4/evidence-index.json`，
SHA256=`60C2E9F45D0BC967C3F98B38F12107C7FB951D2E2EC70BE0364E1050FB6A5022`；Sol verdict=`PASS`，
P0/P1/P2/P3=`0/0/0/0`。Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`，
provider 未调用。该证据只支持本机 local/source/packaged synthetic，不代表 live MiniMax semantic
quality、真实客户、外部 Windows 10、真实 SSD/physical cross-host、签名或 public binary。

### 2.0.5 Case Delivery Workspace v1（2026-08-09，local/source/packaged synthetic）

本切片新增 `docs/design/87_CASE_DELIVERY_WORKSPACE_V1.md`，将既有 Case Dossier、Investigation Review、Final Report、Evidence-linked Response Guidance、Offline Investigation Handoff 与 Integrity Download 收敛为 `ai-progress` 交付工作区。只复用既有 service/API 与 authority；不新增 Backend API、SQLite schema、Runtime Tool、Audit authority、writer、审批 Gate 或 serial-read compatibility。Runtime Registry 继续 exact 42，`prototype_full_access` 与 `SerialReadBatchPolicy.REJECT` 不变。

验证结果：frontend UI-state=`160 passed / 0 failed`；Vite/TypeScript build、bundle check、compileall、docs governance、`git diff --check` 均通过，最大 bundle chunk=`498237 bytes`。fresh package `dist/TraceUSB-case-delivery-workspace-v1-final3` 的 portable smoke=`exit 0`，Agent Runtime component verifier=`pass`，smoke 前后 strict package manifest 均为 `5089/0/0/0`。

Browser QA 证据位于 `build/release-hardening/case-delivery-workspace-v1/browser-qa.json`：packaged synthetic Case 覆盖默认 `zh-CN`、`en-US`、PDF 导出 UI path/SHA256 与磁盘 hash parity、Handoff 二次确认（取消不新增历史、确认后生成）、`1280x720` 与 `390x844` 无横向溢出、console error/warn=`0/0`。该证据仅证明当前 synthetic packaged UI 与现有 API 的组合行为；不代表 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary 或 GitHub visibility 完成。

### 2.0.6 Case Delivery Workspace v1 remediation（2026-08-09，done local/source/packaged synthetic；Sol targeted PASS）

本次 remediation 关闭上一轮 acceptance 指出的 P1：所有 Case Delivery 读写响应都先验证
`case_id`，session progress note 带 Case 身份并在切换时清除；同一 Case Handoff 成功后同时刷新
compact Dossier/Trust 与 AI Console 中央 Dossier；Handoff Gate 要求 Dossier 顶层 Run authority、
唯一 Run stage authority/reason、latest Run authority 均可信，Run history unavailable/degraded、
缺失/重复 stage、未知 state、Case mismatch、loading/error 均 fail-closed；新的
`openExportRequest` token 在 disabled 状态立即消费，避免旧请求在 authority 恢复后重放。未新增
API、schema、Tool、authority、writer 或审批 Gate，Registry exact 42 与 `SerialReadBatchPolicy.REJECT`
保持不变。

验证：frontend case-fencing=`4 passed`、UI-state=`162 passed`；Vite/TypeScript build、bundle
（最大 chunk=`498237 bytes`）、backend Case Delivery focused=`30 passed / 1 warning`、compileall、
docs governance、`git diff --check` 均通过。`dist/TraceUSB-case-delivery-remediation-v3` 的
strict manifest=`5089/0/0/0`、Agent Runtime component verifier=`pass`、portable smoke=`exit 0`；
Browser QA=`build/release-hardening/case-delivery-remediation-v3/browser-qa.json` 已验证取消/确认
Handoff、中央 Dossier 刷新、zh-CN/en-US、`1280x720`/`390x844` 无横向溢出和 console error/warn=`0/0`。
同一 Sol lineage 的唯一 targeted `remediation_check`=`PASS`（P0/P1/P2/P3=`0/0/0/0`）。该条仅支持
local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical
cross-host、签名或 public binary。

### 2.0.7 MiniMax 单 ToolCall transport compatibility v1（2026-08-09，candidate；生产默认 REJECT）

本切片仅处理 MiniMax Anthropic-compatible `/v1/messages` 在同一 provider turn 返回多个
`tool_use` 的 transport 缺口。L0 capability probe=`single_tool_use_observed`：
`build/live-validation/20260809-single-tool-turn-probe.json`，SHA256=
`3E02204C92CB4573978D6241241508E3A82FA3C4511DF9C75B91B202982CE70A`，HTTP 200、SSE metadata
合法、恰好一个受控 ToolCall、无 secret/raw provider content。L1 新增 server-owned
`MiniMaxSingleToolTurnPolicy`，仅显式 `NATIVE_DISABLE_PARALLEL_V1` 才发送
`tool_choice.disable_parallel_tool_use=true`；默认 `REJECT` golden payload、请求校验、Registry
exact 42、Tool/DB/schema/authority 均不变，字符串或环境变量不能启用。Gateway/composition
focused=`50 passed`。

L2 direct canary=`build/live-validation/20260809-single-tool-turn-gateway.json`，SHA256=
`3F605EF360AD1C362683A48D3911DBA6E97933BBE1A83650E077E3EABA77000E`，`live_transport_pass`：
一次 ToolCall、`end_turn=false`、continuation 完成且不重复 ToolCall。当前源码 fresh package
`dist/TraceUSB-single-tool-turn-candidate-v1` 的 Agent Runtime verifier=`pass`，portable smoke
`exit 0`（venv runtime，非 embedded cross-host），strict manifest=`5923/0/0/0`；packaged
Runtime canary=`build/live-validation/20260809-single-tool-turn-runtime-packaged-v2.json`，
SHA256=`B40B5272841A9587E50B5EDC48B2058C05D0DBBEF6C21ED1B54FB076282467FD`，
`live_runtime_pass`，terminal Run/Artifact/Audit、一次 `case_status_read`、cleanup 和 exact 42
通过。

L4 Findings-first candidate=`build/live-validation/20260809-single-tool-turn-quality.json` 仍为
`completed_quality_fail`：两个自然语言场景均 `planning_failed`，未形成 durable ToolCall、
Findings、Claim、Review、Report 或 Dossier；这记录为语义/规划缺口，不是 transport pass，也不
扩大为质量失败。生产 `AgentRuntimeExecution`、`CodexMiniMaxGateway` 与
`SerialReadBatchPolicy` 继续 `REJECT`；不启用 batch、不加 retry/fallback、不拆分或丢弃 ToolCall。
该条仅支持 source/local/packaged synthetic candidate，不代表 live Findings-first quality、真实
客户、Windows 10 外部主机、SSD physical cross-host、签名或 public binary 完成。

### 2.0.8 Findings-first planning contract + replay Oracle（2026-08-09，live candidate blocked；生产默认 REJECT）

本切片新增通用单 ToolCall / Evidence-first 规划契约与 deterministic replay Oracle，复用现有
Case/Store/Projector/MCP/Claim/Review/Report authority；不新增 Tool、DB schema、authority、
retry/fallback 或 provider fallback，Registry 继续 exact 42。Oracle 覆盖五步闭环、completed
replay exactly-once，以及 Claim/Review completion fault 后的 `outcome_unknown`、Run interrupted、
session revoke、无 terminal Artifact 和 downstream Report fail-closed。

Source Oracle=`pass`：`build/live-validation/20260809-findings-first-replay-oracle-source-v2/oracle.json`，
SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`；affected focused=`75 passed`，
compileall、docs governance、`git diff --check` 均通过。Fresh package
`dist/TraceUSB-findings-first-replay-v1` 的 Agent Runtime component verifier=`pass`、embedded portable
smoke=`exit 0`、packaged Oracle=`pass`，最终 strict manifest=`5096/0/0/0`；该 Oracle 还验证
`claim_propose` 与 `investigation_review_generate` replay 后的 Claim/Audit/file parity；证据目录为
`build/release-hardening/findings-first-replay-v1/`。

一次新的 synthetic-only MiniMax-M3 `independent_security_finding` candidate 记录为
`build/live-validation/20260809-findings-first-planning-contract-live-positive-v2/quality.json`：
SHA256=`082639FF604AA5C98DA59F63F358F3FC82B959814C3F57499CD0F072841B6173`，
`status=completed_quality_fail`、`runtime_status=planning_failed`、
`planning_diagnostic.code=runtime_composition_failed`、durable ToolCall=`0`、cleanup=`true`，未进入
Findings/Claim/Review/Report evaluator；不能写成 live semantic pass，同周期不重试或继续调整 prompt。
因此生产 `AgentRuntimeExecution`、`CodexMiniMaxGateway` 与 `SerialReadBatchPolicy` 继续 `REJECT`。
这些证据仅支持 local/source/packaged synthetic，不代表真实客户、Windows 10 外部主机、SSD/physical
cross-host、签名或 public binary 完成。设计契约见 `docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md`。

### 2.0.9 Runtime composition/start bounded diagnosis（2026-08-09，diagnostic pass；生产默认 REJECT）

本次补充了 server-owned Runtime Host 启动阶段诊断：`component_resolve`、
`gateway_listener_start`、`mcp_listener_start`、`config_materialization` 和
`process_initialize` 分别映射到固定错误码；原始异常、路径、stderr 和 provider 内容不进入
Run error detail。Live quality preflight 在 packaged Agent Runtime component 缺失或完整性
失败时，在创建 synthetic Case 前 fail closed；该改动不改变生产 Runtime/Gateway policy。

确定性 probe=`scripts/probe_runtime_composition_diagnostics.py`，证据
`build/live-validation/20260809-runtime-composition-diagnostics-v1/composition.json`，
`status=pass`，SHA256=`FE881594B9C92D157B47E272A6A543E788707159FE05A99142C481F7A5EE9285`。
六个 synthetic 场景（五类故障与成功进入 host running）均验证 durable terminal、固定
diagnostic code/phase、owner/admission release、cleanup 与 raw exception 不落盘；
`provider_called=false`、Registry exact 42、生产默认仍 `REJECT`。该证据不能追溯确定旧 live
candidate 的真实阶段，只为下一次受控 Gate 提供可审计的分阶段定位能力。

### 2.0.4 Serial-read durable recovery / finalization fault matrix v1（2026-08-08，compatibility disabled）

本切片新增 `docs/design/84_SERIAL_READ_BATCH_DURABLE_RECOVERY_V1.md`、
`backend/tests/test_serial_read_batch_durable_recovery.py` 和
`scripts/probe_runtime_serial_read_batch_recovery.py`，只组合现有 Store/Projector/MCP/Runtime
recovery 原语，不新增 Tool/DB/schema/authority/retry/continuation，Registry 仍 exact 42，
生产 `AgentRuntimeComposition` 默认仍为 `SerialReadBatchPolicy.REJECT`。

五个 deterministic cut-point 全部通过：Call1/Call2 completion persistence failure 的
`outcome_unknown` barrier 与 completed prefix；lease expiry/owner takeover 的 generation
单调、stale owner fail-closed 与 exact replay；terminal checkpoint + finalize fail-once 的
Artifact bytes/hash/ID exact adopt、单一 Audit、owner release；Audit mirror fail-once 的 exact
repair。另验证 stale owner finalize fencing 与 terminal projection 不变、Case cleanup 不短路。
source focused 新增 6 tests；durable recovery=`6 passed`；recovery regression set=`274 passed / 1 warning`；fresh backend
full=`2361 passed / 3 skipped / 1 warning`（1181.76s）。

source + actual pinned Runtime synthetic evidence：
`build/agent-runtime/serial-read-batch-durable-recovery-v1.json`=`pass`，required 全 true，
`synthetic_input_only=true`、`compatibility_enabled=false`、Runtime SHA256=
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`、source 与 packaged child
Case/process 残留均为 0；packaged child 记录 copied backend/probe tree hash、package root 与
相同五场景 Oracle；evidence JSON SHA256=`20A2E1D0752A30A9362596BB009610196F1E84540066177A5663FE6A2D0A93D4`；
packaged v2 baseline rerun 亦为 `pass`。本条只关闭 deterministic recovery candidate，不代表
compatibility enablement、真实 process-kill、live MiniMax、真实客户、Windows 10 外部主机、
SSD physical cross-host、签名或 public binary 完成；下一步只能另开 3B process-kill/clean-launcher
Gate，生产默认仍为 `REJECT`。

### 2.0.2 Serial-read reliability candidate delta（2026-08-08）

`serial_read_batch_v1` 的 test-only reliability Oracle 与 Store/Bridge focused evidence 已通过；
证据为 `build/agent-runtime/serial-read-reliability-candidate.json`，focused tests=`11 passed`。
该候选验证覆盖完整 synthetic provider frame、1–2 个 read-only ToolCall、ordinal/call ID/严格
JSON 校验、invalid pre-emission、prefix unknown、session revoke、Run interrupted、exact replay
和 same-ID/different-input fail-closed。它不修改 production Gateway，不增加 batch schema/Tool/Registry
或 authority，且不代表 full-buffer Gateway 或 compatibility enabled；生产 Gateway 仍对第二个
ToolCall 默认 `reject`。cancel/timeout、lease/crash、terminal projection/cleanup 与 packaged
pinned Runtime fault Gate 保留为后续独立证据。

### 2.0.3 Serial-read reliability v2 packaged candidate（2026-08-08，compatibility disabled）

Stage A 已把 full-buffer/deferred emission、server-owned opt-in policy、closed read-only alias
catalog、actual Registry schema validation 与 strict SSE/argument bounds 接入 production Gateway；
`AgentRuntimeComposition` 默认仍为 `SerialReadBatchPolicy.REJECT`。Stage B 使用 disposable packaged
fixture（当前 backend source + pinned patched Runtime）验证了覆盖场景，证据为
`build/agent-runtime/serial-read-batch-packaged-reliability-v2.json`=`pass`，其
`synthetic_input_only=true`、`compatibility_enabled=false`、Runtime binary SHA256=
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。

已验证：opt-in happy two-read 的 provider ordinal、`max_in_flight=1`、两次 completed ToolCall、
terminal Run/Artifact/hash/Audit、owner/session cleanup；正式 packaged default 仍只有首个 call
前缀并以 `interrupted` 收口、无 terminal Artifact；Gateway buffer cancel/timeout 前零成功事件；
Call2 `outcome_unknown` 后授权/handler/durable barrier；真实 pinned Runtime unknown 场景只观察到
`batch-call-1`，Call2 未到达，Run=`interrupted`、无 terminal Artifact、host/process/listener cleanup
实测通过；completed replay exact 且 handler 不重复；synthetic Case cleanup。当前 focused=`65 passed`，
compileall、diff check、source reliability v2 probe 与 packaged v2 probe 均通过；fresh backend full=`2355 passed /
3 skipped / 1 warning`（1118.52s）。
同一 Sol round-4 `remediation_check`=`PASS`（P0/P1/P2=`0/0/0`）；该验收只覆盖本周期
dormant/reliability candidate，不启用 `serial_read_batch_v1`。

该条仍只是 **production dormant path + packaged synthetic reliability candidate**，不代表
`serial_read_batch_v1` 已启用或 live MiniMax/真实客户通过。lease/persistence-loss、runtime/backend/
MCP crash、terminal finalize fault、Windows 10 外部主机、SSD physical cross-host、签名和 public
binary 仍是未覆盖或外部 Gate。

### 2.0.1 Current-HEAD source-only readiness delta（2026-08-05）

本轮冻结 evidence source HEAD=`a92dd4fbe310a0f8ecd8d8312f824f2d215a37ea` 的 Open Source Readiness private audit 为
`fail / 1 blocker / 103 manual / 84 warnings`；唯一 blocker 是 reachable private history 中的
`known_customer_identifier` fingerprint，报告不保留原值。当前 HEAD 的 clean-history placeholder probe
`CPH-3b699060c5cc` 已验证 tree/ls-tree/object-set exact、single root、1 ref、0 remote、strict fsck 与
clean worktree；candidate audit 为 `manual_review_required / 0 blocker / 13 manual / 83 warnings`。

该条目仅记录 local deterministic source-only delta，不改变 P0/P1 runtime capability，不代表 fresh-clone Gate、
final public candidate、human Ledger、GitHub remote、visibility、binary、code signing 或 physical cross-host 已完成。
详细证据见 `docs/dev/OPEN_SOURCE_READINESS_AUDIT.md` 第15节及
`build/release-hardening/current-head-source-readiness-delta-20260805/`（ignored local evidence）。

### 2.0 Phase 0 integration baseline（2026-07-11）

本快照冻结 canonical branch `codex/phase0-integration-baseline` 在 runtime-verified commit `8fe8381693c4d7a505f9cf5a60464855367aafca` 的 fresh evidence。详细 handoff 见 `docs/dev/PHASE0_BASELINE.md`。

| 证据层级 | 状态 | 观测值与证据 |
|---|---|---|
| Source / UI / report semantics | focused verified | Backend `626 passed, 1 warning`；frontend UI-state `104 passed`；frontend build `✓ built in 4.37s`。证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/backend-pytest.txt`、`frontend-ui.txt`、`frontend-build.txt`。 |
| Embedded portable / relocation / package | local portable/release verified | Authoritative portable smoke gate pass；`relocation_smoke_status=pass`；`release_extract_smoke_status=pass`。Final checkpoint：`logs/release_checkpoints/phase0-baseline-20260711/final/20260711T151932Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Release archive | local portable/release verified | `dist/releases/TraceUSB-Phase0-20260711/TraceUSB-Phase0-20260711.zip`；SHA256 `CD9A8865F7F10ED60B7C2E8E824325556790AC9516B9AC4AAD20259A3B0F63B1`；证据：`dist/releases/TraceUSB-Phase0-20260711/release_manifest.json`。 |
| Local simulated-media | local portable/release verified | `media_verify_status=pass`、`media_archive_sha256_matches_manifest=True`、`media_health_status=200`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification.txt`。该证据不是 real-media proof。 |
| Documentation governance | focused verified | `docs_governance_status=pass`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/docs-governance.txt`，SHA256 `7300af3684188f45419bf3050aaf140d7ff451fc2c8db33af2a849b8030b1d6e`。 |
| Release final provenance | local portable/release verified | `dist/releases/TraceUSB-Phase0-20260711/release_final_provenance.json`，SHA256 `ff555c72af648ba69e3682d2508de0abc01b08c3abd85b8fbc2c052ebe40d7b5`；`release_manifest.json`（SHA256 `b7596425a3381197805843958f510d44779b75dfc42924cf1a51bfb792d01100`）引用的 pre-checkpoint 为 `incomplete_evidence`（checkpoint SHA256 `002e3673e0c098e2ac2003978ef0a09360473efaafadd613a07051e4f5087ee8`），final checkpoint 为 `release_candidate`（SHA256 `8f859a84de06d64b5aeea5b834745b43cbadaef5356e4e79db70fa370abc0a2b`），`final_checkpoint_supersedes_manifest_checkpoint=true`，且不修改 zip。 |
| Final-provenance simulated-media gate | local portable/release verified | `logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification-final-provenance.txt`，SHA256 `327975e5bf725343faaac058dc9b92fcd2105ccd5648efb8458ce4679b4afb36`；`media_final_provenance_status=pass`、`media_final_provenance_final_conclusion=release_candidate`、`media_final_provenance_archive_sha256_matches=True`。该证据不是 real-media proof。 |
| Real SSD / Windows 10/11 handoff | virtual-host verified / physical cross-host pending | F:真实SSD已在Windows 10 VMware Guest完成两次fresh extraction、runtime/backend、health/home/cases-root、cleanup与hash stability Gate；只声明`virtual-host / cross-OS-instance verified`。不同物理电脑仍须按`docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`外部执行。 |
| Signing | unimplemented/deferred | Code signing 与 tamper-resistant signing 尚未实现；这是能力未实现而非介质证据等级。Archive SHA256 只证明当前 artifact 的完整性校验值，不证明签名或防篡改。 |

历史 comparator negative evidence 的不可变副本为 `logs/release_checkpoints/phase0-baseline-20260711/negative-evidence/historical-comparator/TraceUSB-P0-20260704T064456Z/release-extract-smoke.txt`，SHA256 `ab0241dde77e5b86be06b2a8ce1946000931cc5721e5eaa276053419426e5f58`；它记录 `POST /api/cases/CASE-20260704-RELEASE-SMOKE/exports/bundle` 的 HTTP 404 与 `[WinError 3] 系统找不到指定的路径。`。Fresh Phase 0 package smoke 未复现该 bundle-export failure，但 passing evidence 不能覆盖或删除历史 comparator。首次要求 `smoke_status=pass` 的检查属于已获用户批准修正的 plan/process mismatch，authoritative `check_smoke_output` gate 为 pass，不构成产品失败。

P0 release baseline 验证快照：

* 快照时间：`2026-06-29 19:27 +08:00`
* Release Evidence Checkpoint：`logs/release_checkpoints/20260629T112713Z/checkpoint.json`，`conclusion=release_candidate`，`embedded_runtime_status=pass`，`relocation_smoke=pass`，`distribution_artifact=pass`，`media_verification=pass`
* Portable smoke case：`CASE-20260629-EMBEDDED-SMOKE`；smoke 完成后案件目录清理由发布卫生检查验证
* Backend full tests：`419 passed, 1 warning`
* Frontend UI-state tests：`47 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning
* PDF/report focused tests：`43 passed, 1 warning`；API focused tests：`23 passed, 1 warning`
* DOCX/report focused tests：`31 passed, 1 warning`（上一 DOCX 切片基线）
* Field Mapping / Template focused tests：smoke helpers `22 passed`；mapping/NAT focused `35 passed, 1 warning`；frontend UI-state `47 passed`
* Trace-002 verifier：`verify_status=passed`，`nat_preview_match_count=2`，`nat_commit_committed=False`，`nat_commit_blocker_committed=True`
* Portable smoke：通过；包含 Event-Level Timeline Parser v1、Native EVTX Parser v1、DOCX Final Report Export v1、PDF Final Report Export v1、Vendor Field Mapping Profile v1、Minimal Field Mapping UI v1 schema keys 和 Case-Local Mapping Template v1
* Release checkpoint artifact：通过；backend/frontend/smoke/manifest/runtime/hygiene/distribution 均有项目级证据，embedded runtime 标记为 `pass`
* Release distribution artifact：`dist/releases/TraceUSB-P0-20260629T104235Z/`；`release_package_status=pass`，`release_archive_sha256=e910550ef01a92fd07127aeb9e29311bab6d49d9f3e65d8458b93d50805b6472`，`release_extract_smoke_status=pass`，`distribution_artifact=pass`
* Operator handoff / simulated media verification：`docs/operator/TRACEUSB_RELEASE_HANDOFF.md`，`logs/media-verification-20260629.txt`；`media_verify_status=pass`，`media_archive_sha256_matches_manifest=True`，`media_package_manifest_verified=True`，`media_health_status=200`，`media_settings_home_matches=True`
* Build portable native stderr hardening：通过；`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime *> logs\build-portable-embedded-20260629.txt` 返回 `0`，build log 保留 Vite warning
* Event-Level / Native EVTX Parser focused tests：`13 passed, 1 warning`
* Import / Timeline / Smoke helper focused tests：`64 passed, 1 warning`
* Runtime hardening focused tests：`40 passed`
* Embedded portable runtime smoke：`runtime_kind=embedded`，`runtime_python_under_home=True`，`runtime_is_embedded=True`，`manifest_verified=True`
* Relocation smoke：通过；`relocation_smoke_status=pass`，`relocation_mode=subst`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`，`relocation_cleanup_completed=True`
* Embedded runtime preparation：官方 Windows embeddable Python zip 下载到 `build/downloads/python-3.12.10-embed-amd64.zip`，经 `scripts\prepare_embedded_runtime.ps1` 准备为 `build\embedded-python-runtime\python`
* Embedded runtime guardrail：`scripts\build_portable.ps1 -RequireEmbeddedRuntime` 和 `python scripts\smoke_portable.py --require-embedded-runtime` 均通过
* Portable trace-002 files：`golden_assertions.json=True`，`topology.json=True`
* Portable hygiene：`config` 仅包含 `local.env.example`；`CASE-20260629-EMBEDDED-SMOKE` 不存在；端口 `8765` 无 `LISTENING`
* Secret scan：排除依赖与构建产物后的真实密钥形态扫描无真实密钥命中；`MiniMax_API_KEY=` 仅命中示例 / 测试假值，宽松 `api_key` pattern 仅命中变量名、文档命令或测试假值

Portable smoke 关键证据：

```text
runtime_python=...\runtime\python\python.exe
runtime_kind=embedded
runtime_python_under_home=True
runtime_is_embedded=True
manifest_verified=True
manifest_missing_count=0
manifest_mismatch_count=0
manifest_unexpected_count=0
health_status=200
root_status=200
settings_home_matches=True
settings_cases_root_matches=True
active_case_persisted=True
scenario_status=200
scenario_evidence_count=13
scenario_waiting_customer_count=1
evidence_search_status=200
evidence_search_has_raw_firewall_snippet=True
evidence_search_metadata_has_match=True
evidence_search_key_counts_stable=True
nat_trace_status=200
log_import_status=200
mapping_import_status=200
mapping_schema_status=200
mapping_schema_version=v1
mapping_schema_has_firewall_log=True
mapping_preview_status=200
mapping_preview_missing_required_empty=True
mapping_apply_status=200
mapping_template_save_status=200
mapping_template_list_status=200
mapping_template_list_has_saved=True
mapping_template_get_status=200
mapping_template_has_no_source_evidence=True
mapping_template_audit_present=True
mapping_normalized_artifact_exists=True
mapping_normalized_rel_under_derived=True
mapping_profile_artifact_exists=True
mapping_profile_rel_under_config=True
mapping_normalized_has_source_lineage=True
nat_trace_mapped_status=200
nat_trace_on_mapped_log_matches_expected=True
mapping_audit_present=True
mapping_does_not_create_evidence_record=True
event_import_status=200
event_parse_status=200
event_parse_event_count=3
event_parse_skipped_count=1
event_parse_artifact_exists=True
timeline_has_event_level_entry=True
timeline_event_time_distinct_from_record_time=True
event_entry_has_evidence_id=True
timeline_event_level_count_stable=True
evtx_fixture_status=generated
evtx_import_status=200
evtx_parse_status=200
evtx_parse_result_status=parsed
evtx_conversion_status=converted
evtx_converted_artifact_exists=True
evtx_parse_artifact_exists=True
evtx_timeline_has_event_level_entry=True
evtx_event_has_evidence_id=True
recommendations_status=200
agent_loop_status=200
quick_triage_status=200
persistence_commit_committed=True
triage_correlation_committed=True
traceability_status=200
timeline_status=200
final_draft_status=200
final_draft_exists=True
final_draft_confirmed_has_evidence=True
final_draft_docx_status=200
final_draft_docx_exists=True
final_draft_docx_rel_path_under_reports=True
final_draft_docx_sha256_len=64
final_draft_docx_has_evidence_reference=True
final_draft_docx_has_required_ooxml=True
final_draft_docx_audit_present=True
final_draft_pdf_status=200
final_draft_pdf_exists=True
final_draft_pdf_rel_path_under_reports=True
final_draft_pdf_sha256_len=64
final_draft_pdf_has_pdf_magic=True
final_draft_pdf_has_evidence_reference=True
final_draft_pdf_audit_present=True
audit_export_status=200
audit_export_json_exists=True
audit_export_md_exists=True
audit_export_json_excludes_self=True
command_status=200
command_abs_paths_exist=True
case_read_status=200
case_status_status=200
graph_read_status=200
evidence_read_status=200
tasks_read_status=200
commands_read_status=200
audit_read_status=200
```

Release Evidence Checkpoint 关键证据：

```text
checkpoint_json=logs\release_checkpoints\20260629T112713Z\checkpoint.json
checkpoint_markdown=logs\release_checkpoints\20260629T112713Z\checkpoint.md
checkpoint_conclusion=release_candidate
backend_tests=pass
frontend_ui_state=pass
frontend_build=pass
portable_build=pass
portable_smoke=pass
relocation_smoke=pass
distribution_artifact=pass
media_verification=pass
package_manifest=pass
portable_runtime=pass
embedded_runtime=pass
portable_hygiene=pass
```

Release Distribution Artifact 关键证据：

```text
release_package_status=pass
release_name=TraceUSB-P0-20260629T104235Z
release_archive_path=dist\releases\TraceUSB-P0-20260629T104235Z\TraceUSB-P0-20260629T104235Z.zip
release_archive_sha256=e910550ef01a92fd07127aeb9e29311bab6d49d9f3e65d8458b93d50805b6472
release_sha256_file_exists=True
release_manifest_json_exists=True
release_manifest_markdown_exists=True
release_staging_manifest_verified=True
release_archive_contains_traceusb_exe=True
release_archive_contains_embedded_python=True
release_archive_excludes_dist_releases=True
release_extract_smoke_status=pass
release_cleanup_completed=True
```

Operator Handoff / Media Verification 关键证据：

```text
media_verify_status=pass
media_release_name=TraceUSB-P0-20260629T104235Z
media_archive_sha256=e910550ef01a92fd07127aeb9e29311bab6d49d9f3e65d8458b93d50805b6472
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_extract_performed=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_runtime_is_embedded=True
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

## 2.1 P1 增量验证快照：Built-in Generic Mapping Templates v1

本节记录 P0 release-candidate 之后的 P1 增量切片验证，不改变上方 P0 release snapshot 结论，也不声明新的 release checkpoint。

* 快照时间：`2026-06-29 20:26 +08:00`
* 增量切片：Built-in Generic Mapping Templates v1
* 能力边界：只提供 sample-backed generic mapping rule；不声明真实 vendor support；不自动 Preview / Apply；不写 Evidence / Graph / Task / Command / confirmed fact。
* Backend focused tests：`71 passed, 1 warning`
* Backend full tests：`427 passed, 1 warning`
* Frontend UI-state tests：`51 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260629-BMAPT-SMOKE` 通过；smoke 完成后 `CASE-20260629-BMAPT-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/build_portable.ps1` 已复制 `templates/`；`scripts/smoke_portable.py` 已验证 built-in template endpoint、label、sample_basis、manual apply semantics。该切片尚未生成新的 release checkpoint 或 release distribution artifact。
* Secret scan：本轮扫描未发现真实 MiniMax API Key；命中项仅为测试假值和文档中的扫描命令字符串。

P1 portable smoke 关键证据：

```text
builtin_mapping_template_status=200
builtin_mapping_template_count>=3
builtin_mapping_template_has_firewall_generic=True
builtin_mapping_template_labeled_generic=True
builtin_mapping_template_verified_vendor_false=True
builtin_mapping_template_has_sample_basis=True
builtin_mapping_template_prefill_preview_status=200
builtin_mapping_template_prefill_requires_manual_apply=True
```

Trace-002 verifier 关键证据：

```text
scenario_id=multi-hop-trace-002
case_id=CASE-20260628-trace002-final-refresh
evidence_source_type_count=13
nat_preview_match_count=2
nat_preview_blockers=ambiguous_downstream_hosts
nat_commit_committed=False
nat_commit_blocker_committed=True
verify_status=passed
```

## 2.2 P1 增量验证快照：Browser File Upload Import v1

本节记录 P1 第二个增量切片验证，不改变上方 P0 release snapshot 结论，也不声明新的 release checkpoint。

* 快照时间：`2026-06-30 01:06 +08:00`
* 增量切片：Browser File Upload Import v1
* 能力边界：只支持浏览器单文件上传为 raw Evidence；不支持 ZIP bundle、多文件批量、拖拽上传或上传进度条；不自动写 Graph / Task / confirmed fact。
* Backend focused tests：`59 passed, 1 warning`
* Backend full tests：`436 passed, 1 warning`
* Frontend UI-state tests：`54 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；`build\embedded-python-runtime\python\python.exe -c "import importlib.util; print(importlib.util.find_spec('multipart') is not None)"` 输出 `True`
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-UPLOAD-SMOKE` 通过；smoke 完成后 `CASE-20260630-UPLOAD-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `/api/imports/upload` multipart flow、Evidence ID、SHA256、raw preview、IOC summary、source/stored rel path、audit 和 embedded runtime `python-multipart` 依赖。
* Native EVTX smoke hardening：本轮调试发现过宽 Application EVTX fixture 在当前 Windows 事件资源状态下可能触发 `Get-WinEvent` resource error；smoke 已优先导出 `Windows Error Reporting` fixture，并将 native EVTX smoke parse 上限收窄到 `max_events=10`，正式 smoke 已恢复 `evtx_conversion_status=converted`。
* Secret scan：本轮扫描未发现真实 MiniMax API Key；命中项仅为测试假值和文档中的扫描命令字符串。

P1 Browser Upload portable smoke 关键证据：

```text
upload_import_status=200
upload_evidence_id_present=True
upload_sha256_len=64
upload_stored_rel_under_cases=True
upload_source_rel_under_imports=True
upload_ioc_summary_present=True
upload_raw_preview_present=True
upload_audit_present=True
evtx_fixture_status=generated
evtx_parse_result_status=parsed
evtx_conversion_status=converted
```

## 2.3 P1 增量验证快照：ZIP Bundle Import v1

本节记录 P1 第三个增量切片验证，不改变上方 P0 release snapshot 结论，也不声明新的 release checkpoint。

* 快照时间：`2026-06-30 01:43 +08:00`
* 增量切片：ZIP Bundle Import v1
* 能力边界：只支持浏览器上传单个 ZIP bundle；逐条导入支持的普通文件为 raw Evidence；nested ZIP 递归、多 ZIP 批量、per-file source_type 推断、AI column guessing、拖拽上传和上传进度条仍延后；不自动写 Graph / Task / Command / confirmed fact。
* Backend focused tests：`66 passed, 1 warning`
* Backend full tests：`443 passed, 1 warning`
* Frontend UI-state tests：`57 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-BUNDLE-SMOKE` 通过；smoke 完成后 `CASE-20260630-BUNDLE-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `/api/imports/upload-bundle` multipart flow、Bundle Manifest、imported Evidence IDs、skipped nested ZIP、Evidence raw paths、bundle audit 和无 Graph / Task 副作用。

P1 ZIP Bundle Import portable smoke 关键证据：

```text
bundle_import_status=200
bundle_imported_count=2
bundle_skipped_count=1
bundle_manifest_exists=True
bundle_manifest_rel_under_imports=True
bundle_evidence_ids_present=True
bundle_evidence_under_case=True
bundle_audit_present=True
bundle_no_graph_task_side_effect=True
```

## 2.4 P1 增量验证快照：Header Auto Detection / Mapping Preview Assist v1

本节记录 P1 第四个增量切片验证，不改变上方 P0 release snapshot 结论，也不声明新的 release checkpoint。

* 快照时间：`2026-06-30 02:10 +08:00`
* 增量切片：Header Auto Detection / Mapping Preview Assist v1
* 能力边界：只对已导入 CSV Evidence 的 header 生成 deterministic mapping suggestion；只预填 Field Mapping 表单；不调用 MiniMax / LLM；不做 AI column guessing；不自动 Preview / Apply；不声明真实 vendor-certified support；不写 Evidence / Graph / Task / Command / confirmed fact / audit / derived artifact。
* Backend focused tests：`104 passed, 1 warning`（覆盖 mapping suggest、field mapping、built-in templates、launcher、smoke helpers）
* Backend full tests：`451 passed, 1 warning`
* Frontend UI-state tests：`60 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-SUGGEST-SMOKE` 通过；smoke 完成后 `CASE-20260630-SUGGEST-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `/api/cases/{case_id}/imports/mapping/suggest`、source type suggestion、confidence、column_map、non-vendor warning、Preview/Apply gate 和无写入副作用。

P1 Header Assist portable smoke 关键证据：

```text
mapping_suggest_status=200
mapping_suggest_has_source_type=True
mapping_suggest_confidence_present=True
mapping_suggest_column_map_present=True
mapping_suggest_no_side_effect=True
mapping_suggest_non_vendor_warning=True
mapping_suggest_preview_apply_gate=True
```

## 2.5 P1 Delta Release Checkpoint

本节记录 P0 release-candidate 之后的 P1 增量证据收口，不改变 P0 release snapshot 结论，也不声明新的 full release package。

* Checkpoint 时间：`2026-06-30 02:14 +08:00`
* Checkpoint 目录：`logs/release_checkpoints/20260629T181457Z-p1-delta/`
* Checkpoint JSON：`logs/release_checkpoints/20260629T181457Z-p1-delta/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260629T181457Z-p1-delta/checkpoint.md`
* Checkpoint conclusion：`p1_delta_verified`
* Checkpoint JSON SHA256：`325e0a7ad49d495a066df2cc89fa6600b655a644c1ffbcf9ba6eac5ad67dc553`
* Checkpoint Markdown SHA256：`8fd9a60460a036191c844234be28e488ec128725642ff3c3bce4cab1865c3e1c`
* 覆盖 P1 slices：Built-in Generic Mapping Templates v1、Browser File Upload Import v1、ZIP Bundle Import v1、Header Auto Detection / Mapping Preview Assist v1。
* 验证摘要：backend focused `104 passed, 1 warning`；backend full `451 passed, 1 warning`；frontend UI-state `60 passed`；frontend build pass；embedded runtime prepare pass；portable build pass；embedded portable smoke pass；hygiene pass。
* 边界声明：该 checkpoint 是 P1 delta evidence artifact，不是新的 full release package，不生成新的 release distribution zip。

## 2.6 P1 增量验证快照：Scenario Validation Workbench v1

本节记录 P1 delta checkpoint 之后的 complex synthetic scenario validation 增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-06-30 02:44 +08:00`
* 增量切片：Scenario Validation Workbench v1
* Checkpoint 目录：`logs/release_checkpoints/20260629T184842Z-p1-scenario-validation/`
* Checkpoint JSON：`logs/release_checkpoints/20260629T184842Z-p1-scenario-validation/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260629T184842Z-p1-scenario-validation/checkpoint.md`
* Checkpoint conclusion：`p1_scenario_validation_verified`
* Checkpoint JSON SHA256：`2b70e435d4382909c79ad7d6e7efe1991d214557d77df4142e949011ef4c80e7`
* Checkpoint Markdown SHA256：`b3459b1f98e8df2ec6fe536d55081469ddda3ff4c05730a82c1a1749a54d65fc`
* 能力边界：Scenario detail endpoint 只读；Scenario verify endpoint 只在隔离 Verification Case 中运行真实 Scenario Load + NAT Trace preview / commit + golden assertions；不写入当前 Active Case；不调用 MiniMax；不执行主机命令；不新增命令限制、默认脱敏或审批阻断。
* Backend focused tests：`44 passed, 1 warning`（覆盖 scenario verifier、scenario import API、portable smoke helper source checks 和 DB model regression）。
* Backend full tests：`457 passed, 1 warning`
* Frontend UI-state tests：`62 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-SCENARIO-WB-SMOKE` 通过；smoke 完成后 `CASE-20260630-SCENARIO-WB-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `GET /api/imports/scenarios/multi-hop-trace-002`、`POST /api/imports/scenarios/multi-hop-trace-002/verify`、trace-002 golden assertions、ambiguous blocker 语义、Verification Case 默认清理和 Active Case 不污染。

P1 Scenario Validation portable smoke 关键证据：

```text
scenario_detail_status=200
scenario_detail_has_topology=True
scenario_detail_has_golden=True
scenario_detail_expected_ambiguous_blocker=True
scenario_verify_status=200
scenario_verify_result=passed
scenario_verify_match_count=2
scenario_verify_blocker_committed=True
scenario_verify_no_confirmed_edge=True
scenario_verify_cleanup_completed=True
scenario_verify_no_active_case_pollution=True
```

## 2.7 P1 增量验证快照：AI Direct Command Context / Review Workbench v1

本节记录 P1 Agent Loop 可恢复上下文与人工 review 增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-06-30 03:18 +08:00`
* 增量切片：AI Direct Command Context / Review Workbench v1
* Checkpoint 目录：`logs/release_checkpoints/20260629T191800Z-p1-ai-context/`
* Checkpoint JSON：`logs/release_checkpoints/20260629T191800Z-p1-ai-context/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260629T191800Z-p1-ai-context/checkpoint.md`
* Checkpoint conclusion：`p1_ai_context_verified`
* Checkpoint JSON SHA256：`8416cc70accb58b6c0df219086c521762edd0ee894e2daad0418baded3698101`
* Checkpoint Markdown SHA256：`ece0b34099a834606d39876b089960ba659a5025073460f63d309127e58eed47`
* 能力边界：Agent Loop terminal status 保存 deterministic context packet；context packet 是 AI 恢复和人工 review artifact，不创建 EvidenceRecord，不写 Graph / Task / confirmed fact；AI rationale / summary / next_steps 均保持 advisory；不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`55 passed, 1 warning`（覆盖 AI context service/API、Agent Loop integration、P0 API contract 和 portable smoke helper source checks）。
* Frontend UI-state tests：`64 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-AICTX-SMOKE` 通过；smoke 完成后 `CASE-20260630-AICTX-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 Agent Loop 返回 `context_packet`、context artifact 位于 `cases/<case_id>/ai/context/`、SHA256、`ai.context.saved` audit、step breakdown、advisory marker、context list/read API 和 list/read 对 Graph / Task 无副作用。
* Backend full tests：`463 passed, 1 warning`

P1 AI Context portable smoke 关键证据：

```text
agent_loop_status=200
agent_loop_result_status=stopped
agent_loop_run_command_count=1
agent_loop_progress_note_has_evidence=True
ai_context_packet_exists=True
ai_context_rel_under_cases=True
ai_context_sha256_len=64
ai_context_audit_present=True
ai_context_step_breakdown_present=True
ai_context_reason_advisory=True
ai_context_list_status=200
ai_context_read_status=200
ai_context_list_has_context=True
ai_context_no_graph_task_side_effect=True
```

## 2.8 P1 增量验证快照：Investigation Notebook v1

本节记录 P1 案件级 Investigation Notebook 增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-06-30 13:29 +08:00`
* 增量切片：Investigation Notebook v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T052905Z-p1-investigation-notebook/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T052905Z-p1-investigation-notebook/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T052905Z-p1-investigation-notebook/checkpoint.md`
* Checkpoint conclusion：`p1_investigation_notebook_verified`
* Checkpoint JSON SHA256：`5569bba53f7e214e2f85f85a7b4c38ff0c2259616b80a5a8302d9dde94b57a2d`
* Checkpoint Markdown SHA256：`d7b3eb1f6e093f5a20146d3b203eb88a1546988bd03e2062d3f4ea7e6273ed65`
* 能力边界：Notebook 是 read-only aggregation surface；读取时不调用 MiniMax、不执行命令、不写 case.db、不写文件、不写 audit、不写 Graph / Task / Evidence / Command / confirmed fact；Advisory Task Draft 只在 response 中存在，必须由用户显式点击既有 Task create API 才会创建真实 Task；不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`45 passed, 1 warning`（覆盖 Notebook service/API、AI Context、P0 API contract 和 portable smoke helper source checks）。
* Backend full tests：`469 passed, 1 warning`
* Frontend UI-state tests：`67 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-NOTEBOOK-SMOKE` 通过；smoke 完成后 `CASE-20260630-NOTEBOOK-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `GET /api/cases/{case_id}/notebook`、summary counts、recent AI context、next tasks、timeline highlights、Task Draft explicit-create 语义、advisory not confirmed 语义和 Notebook read 对 Graph / Task / Audit 无副作用。

P1 Investigation Notebook portable smoke 关键证据：

```text
notebook_status=200
notebook_has_status_summary=True
notebook_has_recent_ai_context=True
notebook_has_next_tasks=True
notebook_has_timeline_highlights=True
notebook_task_draft_requires_explicit_create=True
notebook_advisory_not_confirmed=True
notebook_no_side_effect_on_read=True
```

## 2.9 P1 增量验证快照：Artifact / Command Output Viewer v1

本节记录 P1 案件级原始 artifact 只读查看增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-06-30 14:55 +08:00`
* 增量切片：Artifact / Command Output Viewer v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T065519Z-p1-artifact-viewer/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T065519Z-p1-artifact-viewer/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T065519Z-p1-artifact-viewer/checkpoint.md`
* Checkpoint conclusion：`p1_artifact_viewer_verified`
* Checkpoint JSON SHA256：`b336a9026f0dd99bb4a1e4d5a9bb5877eda4ab097dccc14ee1e8252f004b7a37`
* Checkpoint Markdown SHA256：`a4d397191a5b14abe6eed2023d7a3989c4d24c8e99d9662beb22e607556ac8cf`
* 能力边界：Artifact Viewer 是 read-only case-local artifact view；只接受 typed reference（Evidence ID、Command ID、当前案件 rel path）；bounded offset / limit 读取；binary artifact 只返回 metadata；读取时不调用 MiniMax、不执行命令、不写 case.db、不写文件、不写 audit、不写 Graph / Task / Evidence / Command / confirmed fact；不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend artifact focused tests：`14 passed, 1 warning`
* Backend focused tests：`56 passed, 1 warning`（覆盖 Artifact Viewer service/API、Case Read/P0 API contract 和 portable smoke helper source checks）。
* Backend full tests：`484 passed, 1 warning`
* Frontend UI-state tests：`73 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260630-ARTIFACT-SMOKE` 通过；smoke 完成后 `CASE-20260630-ARTIFACT-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 command stdout、stderr、command evidence JSON、raw Evidence、bounded offset、path traversal reject、binary metadata 和 Artifact Viewer read 对 Graph / Task / Audit 无副作用。

P1 Artifact Viewer portable smoke 关键证据：

```text
artifact_view_status=200
artifact_view_command_stdout_readable=True
artifact_view_command_stderr_readable=True
artifact_view_command_evidence_readable=True
artifact_view_evidence_readable=True
artifact_view_bounded_offset_works=True
artifact_view_path_traversal_rejected=True
artifact_view_binary_returns_metadata=True
artifact_view_no_side_effect=True
```

## 2.10 P1 增量验证快照：Customer Request / Interview Pack v1

本节记录 P1 blocker recovery 客户询问清单增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 03:01 +08:00`
* 增量切片：Customer Request / Interview Pack v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T190136Z-p1-customer-request-pack/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T190136Z-p1-customer-request-pack/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T190136Z-p1-customer-request-pack/checkpoint.md`
* Checkpoint conclusion：`p1_customer_request_pack_verified`
* Checkpoint JSON SHA256：`66aa31ad78f7f460224751835b073cc44e6df1b1041adff1c86f5c6af364d2ab`
* Checkpoint Markdown SHA256：`4f769fa31981c4ef49363681eeae431eb26b68d6d59a2ce651f60397c1378c9a`
* 能力边界：Request Pack deterministic 读取当前 Case Status / Task / Graph，把 blocker / waiting Task 转换为客户询问清单 Markdown + JSON artifact；不调用 MiniMax、不执行命令、不发送消息、不跟踪客户回复、不自动 transition Task、不写 Graph / Task / EvidenceRecord / Command / confirmed fact；只写 `cases/<case_id>/reports/request-packs/` artifact 和 `report.request_pack.saved` audit；不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`52 passed, 1 warning`（覆盖 Request Pack service/API、reports、P0 API contract 和 portable smoke helper source checks）。
* Backend full tests：`491 passed, 1 warning`
* Frontend UI-state tests：`75 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-REQUEST-SMOKE` 通过；smoke 完成后 `CASE-20260701-REQUEST-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 request pack endpoint、Markdown / JSON artifact、blocker item、source_ref、audit、no LLM call、advisory not confirmed 语义和对 Graph / Task / Command 无副作用。

P1 Customer Request Pack portable smoke 关键证据：

```text
runtime_kind=embedded
runtime_is_embedded=True
manifest_verified=True
manifest_unexpected_count=0
health_status=200
root_status=200
request_pack_status=200
request_pack_md_exists=True
request_pack_json_exists=True
request_pack_has_blocker_item=True
request_pack_items_have_source_ref=True
request_pack_audit_present=True
request_pack_no_llm_call=True
request_pack_advisory_not_confirmed=True
request_pack_no_graph_task_side_effect=True
```

## 2.11 P1 增量验证快照：Customer Reply Import / Blocker Recovery v1

本节记录 P1 blocker recovery 客户回复关联与显式恢复增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 03:41 +08:00`
* 增量切片：Customer Reply Import / Blocker Recovery v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T194120Z-p1-blocker-recovery/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T194120Z-p1-blocker-recovery/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T194120Z-p1-blocker-recovery/checkpoint.md`
* Checkpoint conclusion：`p1_blocker_recovery_verified`
* Checkpoint JSON SHA256：`7d99320f23bb664743dbf8a941c4d40725a1d23234be2e78d9f7bdb869e885c2`
* Checkpoint Markdown SHA256：`a7ca38bb474c6461e186256e4e538b95e712fc81ae35a7db3c602915333b8bc8`
* 能力边界：Blocker Recovery Link deterministic 关联已导入客户回复 Evidence、目标 blocker Task 和可选 Request Pack item；只保存 `cases/<case_id>/recovery/blocker-links/` JSON artifact 并写入 `blocker.recovery.linked` audit；不调用 MiniMax、不执行命令、不自动匹配回复内容、不自动 transition Task、不写 Graph / Task / EvidenceRecord / Command / confirmed fact；Task 恢复仍通过既有 Task transition endpoint 显式完成；不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`46 passed, 1 warning`（覆盖 Blocker Recovery service/API、Request Pack、Task Advancement 和 portable smoke helper source checks）。
* Backend full tests：`500 passed, 1 warning`
* Frontend UI-state tests：`77 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-BLOCKER-RECOVERY-SMOKE` 通过；smoke 完成后 `CASE-20260701-BLOCKER-RECOVERY-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证客户回复 Evidence 导入、blocker recovery link artifact、audit、resume hint、显式 Task transition 后 blocker 清除、link 不自动恢复 Task、link 保持 advisory / not confirmed，以及 link 对 Graph / Command 无副作用。

P1 Blocker Recovery portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
reply_import_status=200
reply_evidence_id_present=True
blocker_link_status=200
blocker_link_artifact_exists=True
blocker_link_audit_present=True
blocker_link_resume_hint_present=True
blocker_recovery_resume_then_blocker_cleared=True
reply_not_auto_resumed=True
reply_advisory_not_confirmed=True
blocker_link_no_graph_command_side_effect=True
```

## 2.12 P1 增量验证快照：Web Log Analysis v1

本节记录 P1 Web / Auth 日志离线分析增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 04:32 +08:00`
* 增量切片：Web Log Analysis v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T201557Z-p1-web-log-analysis/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T201557Z-p1-web-log-analysis/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T201557Z-p1-web-log-analysis/checkpoint.md`
* Checkpoint conclusion：`p1_web_log_analysis_verified`
* Checkpoint JSON SHA256：`0a0a8b288932ee1f2027816c0ada913c7708691d314eed27810dfc5e7b841882`
* Checkpoint Markdown SHA256：`136226122fe78edf01fd69b2a88c7689d4f156b9e449d09b217803db718550ab`
* 能力边界：Web Log Analysis v1 只分析已导入的 `web_log` / `auth_log` Evidence；Preview 不写文件、不写 audit、不写 Graph / Task / Command / EvidenceRecord；Commit 只写 `cases/<case_id>/derived/web-log-analysis/` JSON artifact 和 `web_log_analysis.committed` audit；finding、correlation 和 hypothesis 均保持 `advisory=true`、`confirmed_fact=false`；不调用 MiniMax、不执行命令、不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`44 passed, 1 warning`（覆盖 Web Log Analysis service/API、同秒 commit artifact 防覆盖、Timeline `web_event` 和 portable smoke helper source checks）。
* Backend full tests：`507 passed, 1 warning`
* Frontend UI-state tests：`79 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-WEBLOG-SMOKE` 通过；smoke 完成后 `CASE-20260701-WEBLOG-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 web/auth paste import、Preview / Commit、`suspicious_uri`、`auth_failure_burst`、`web_auth_candidate_path`、derived artifact、audit、`web_event` Timeline observation、Evidence ID 保留、无 confirmed fact 和无 Graph / Task / Command 副作用。

P1 Web Log Analysis portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
web_log_import_status=200
auth_log_import_status=200
web_log_analysis_preview_status=200
web_log_analysis_commit_status=200
web_log_suspicious_uri_flagged=True
auth_failure_burst_flagged=True
web_auth_correlation_present=True
web_log_analysis_artifact_exists=True
web_log_analysis_audit_present=True
web_event_timeline_status=200
web_event_in_timeline=True
web_event_has_evidence_id=True
web_log_no_confirmed_fact=True
web_log_analysis_no_graph_task_command_side_effect=True
```

## 2.13 P1 增量验证快照：Case Evidence Bundle Export v1

本节记录 P1 案件级证据包交付导出切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 05:13 +08:00`
* 增量切片：Case Evidence Bundle Export v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T211320Z-p1-case-evidence-bundle/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T211320Z-p1-case-evidence-bundle/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T211320Z-p1-case-evidence-bundle/checkpoint.md`
* Checkpoint conclusion：`p1_case_evidence_bundle_verified`
* Checkpoint JSON SHA256：`a307cfe39824396c70a0e4f03074a793cf645632d4d121a080f1a56c5847a1ae`
* Checkpoint Markdown SHA256：`05f6597aacab2ad0d9b3acaea9d6189532c46eeb1f1ff20063eae7fa5062cab6`
* 能力边界：Case Evidence Bundle Export v1 只聚合当前 Case 已存在的 report、audit export、derived artifact、AI context、request pack 和 blocker recovery artifacts；Raw Evidence 默认只进入 `manifest_only`；导出只写 `cases/<case_id>/exports/bundles/<bundle_id>/` artifacts 和 `export.bundle.saved` audit；不调用 MiniMax、不执行命令、不写 Graph / Task / EvidenceRecord / Command / confirmed fact，不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* Backend focused tests：`38 passed, 1 warning`（覆盖 bundle service/API/hygiene/no-side-effect、exports API 和 portable smoke helper source checks）。
* Backend full tests：`513 passed, 1 warning`
* Frontend UI-state tests：`81 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 `websockets 16.0` vs `langgraph-sdk` dependency warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-BUNDLE-EXPORT-SMOKE` 通过；smoke 完成后 `CASE-20260701-BUNDLE-EXPORT-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 bundle manifest JSON/Markdown、ZIP、ZIP SHA256、final report、audit export、derived artifact、manifest-only raw Evidence、audit、credential leak negative check，以及导出对 Graph / Task / Command 无副作用。
* Regression：`tests/test_evidence_bundle.py::test_case_evidence_bundle_allows_manifest_only_network_config_evidence_path` 验证 Quick Triage `network-config.evidence.json` 这类合法 manifest-only Evidence 路径不再被 credential path hygiene 误拦；`config/`、`.env`、secret/token/password/api key 等凭据边界仍由 path/content hygiene gate 保留。

P1 Case Evidence Bundle portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
evidence_bundle_status=200
evidence_bundle_manifest_json_exists=True
evidence_bundle_manifest_md_exists=True
evidence_bundle_zip_exists=True
evidence_bundle_zip_sha256_len=64
evidence_bundle_contains_final_report=True
evidence_bundle_contains_audit_export=True
evidence_bundle_contains_derived_artifact=True
evidence_bundle_items_have_sha256=True
evidence_bundle_manifest_only_raw_evidence=True
evidence_bundle_rel_under_exports=True
evidence_bundle_audit_present=True
evidence_bundle_no_credential_leak=True
evidence_bundle_no_graph_task_command_side_effect=True
```

## 2.14 P1 增量验证快照：Local RAG / Evidence Pack Context Retrieval v1

本节记录 P1 Local RAG / Evidence Pack context retrieval 切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 06:05 +08:00`
* 增量切片：Local RAG / Evidence Pack Context Retrieval v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T220547Z-p1-evidence-pack-retrieval/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T220547Z-p1-evidence-pack-retrieval/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T220547Z-p1-evidence-pack-retrieval/checkpoint.md`
* Checkpoint conclusion：`p1_evidence_pack_retrieval_verified`
* Checkpoint JSON SHA256：`12a07ee7271a7db99aa3181069bffc6f5118fba1bb885265e94f64651e53684c`
* Checkpoint Markdown SHA256：`f5fde8fd5b32c69038c2542b2bcccbb5569e8132841d3a7b4e7544acebbc8776`
* 能力边界：Evidence Pack v1 是 deterministic lexical retrieval，不使用 embeddings、vector DB 或新 runtime dependency；检索 endpoint 不调用 MiniMax、不执行命令、不写 case.db、不写文件、不写 Audit、不写 Graph / Task / Command / EvidenceRecord / confirmed fact。结果只作为 `advisory / not confirmed` context。AI Recommendations 和 AI Direct Command 仅在显式 `use_evidence_pack=true` 时注入 compact Evidence Pack。
* Credential hygiene：本切片补充并验证 case-local artifact、raw Evidence snippet、Command record 和 AI context packet 四类 corpus 的 credential-looking 内容跳过逻辑，不回显 secret value。
* Backend focused tests：`74 passed, 1 warning`（覆盖 Evidence Pack service/API/hygiene/determinism/no-side-effect、Recommendations/Direct Command opt-in injection、P0 API 和 portable smoke helper source checks）。
* Backend full tests：`523 passed, 1 warning`
* Frontend UI-state tests：`84 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 resolver warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-EVIDENCE-PACK-SMOKE` 通过；smoke 完成后 `CASE-20260701-EVIDENCE-PACK-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 Evidence Pack retrieve、repeat deterministic check、bounded snippets、credential leak negative check、advisory / not confirmed 语义、Graph / Task / Audit no-side-effect，以及 Recommendations / Direct Command opt-in injection。

P1 Evidence Pack portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
settings_home_matches=True
evidence_pack_retrieve_status=200
evidence_pack_has_evidence_ref=True
evidence_pack_bounded=True
evidence_pack_no_credential_leak=True
evidence_pack_advisory_not_confirmed=True
evidence_pack_deterministic=True
evidence_pack_no_side_effect=True
evidence_pack_ai_recommendations_injected=True
evidence_pack_direct_command_injected=True
recommendations_status=200
agent_loop_status=200
```

## 2.15 P1 增量验证快照：Investigation Review Export v1

本节记录 P1 Investigation Review Export 切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 06:41 +08:00`
* 增量切片：Investigation Review Export v1
* Checkpoint 目录：`logs/release_checkpoints/20260630T224158Z-p1-investigation-review/`
* Checkpoint JSON：`logs/release_checkpoints/20260630T224158Z-p1-investigation-review/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260630T224158Z-p1-investigation-review/checkpoint.md`
* Checkpoint conclusion：`p1_investigation_review_verified`
* Checkpoint JSON SHA256：`24030ec9f51a20c2292919c31ba75878694541ac619554af2cb6cc841a44a18d`
* Checkpoint Markdown SHA256：`8ef82759f8b0a06a5c7c453b030ccbbf155a335572681257d130ad3e27f4d9ef`
* 能力边界：Investigation Review v1 是 deterministic review export，只聚合当前 Case 已落盘 Graph、Timeline、Evidence、Task、Command、Audit 和 case-local artifacts；不调用 MiniMax、不执行命令、不写 Graph / Task / Command / EvidenceRecord / confirmed fact；只写 review JSON / Markdown 和 `report.review.saved` audit。
* 视觉边界：v1 不做 graph image rendering、browser capture、Playwright screenshot、canvas output 或视觉报告导出。
* Evidence boundary：Confirmed Facts 必须 Evidence ID backed；Hypotheses / blockers / advisory findings 保持 `advisory=true`、`confirmed_fact=false`。
* Backend focused tests：`44 passed, 1 warning`（覆盖 Investigation Review service/API、reports endpoint、smoke helper source checks）。
* Backend full tests：`528 passed, 1 warning`
* Frontend UI-state tests：`86 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 resolver warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-REVIEW-SMOKE` 通过；smoke 完成后 `CASE-20260701-REVIEW-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `/api/cases/{case_id}/reports/review`、JSON / Markdown artifact、trace path、Timeline、Confirmed Facts 与 Hypotheses 分离、Evidence ID requirement、credential leak negative check、no image rendering、audit 和无 Graph / Task / Command 副作用。

P1 Investigation Review portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
settings_home_matches=True
investigation_review_status=200
investigation_review_json_exists=True
investigation_review_md_exists=True
investigation_review_has_graph_path=True
investigation_review_has_timeline=True
investigation_review_confirmed_hypothesis_separated=True
investigation_review_items_have_evidence_id=True
investigation_review_no_image_render=True
investigation_review_no_credential_leak=True
investigation_review_advisory_not_confirmed=True
investigation_review_audit_present=True
investigation_review_no_graph_task_command_side_effect=True
```

## 2.16 P1 增量验证快照：Linux Quick Triage Analysis v1

本节记录 P1 Linux Quick Triage Analysis 切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 12:54 +08:00`
* 增量切片：Linux Quick Triage Analysis v1
* Checkpoint 目录：`logs/release_checkpoints/20260701T045450Z-p1-linux-triage-analysis/`
* Checkpoint JSON：`logs/release_checkpoints/20260701T045450Z-p1-linux-triage-analysis/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260701T045450Z-p1-linux-triage-analysis/checkpoint.md`
* Checkpoint conclusion：`p1_linux_triage_analysis_verified`
* Checkpoint JSON SHA256：`8e454bc6e11c02eba2c4b0acd5c9d198d51b2cdd59f2cea7b98e79476770b0df`
* Checkpoint Markdown SHA256：`f3b3076e09ad7fcd8d0fb7531092e920cb173c3923cefc777dd8c911265d703b`
* 能力边界：Linux Quick Triage Analysis v1 是 imported Evidence offline parser，只消费 `linux_processes`、`linux_network`、`linux_cron`、`linux_systemd` 和 `auth_log`；不调用 MiniMax、不执行 PowerShell / cmd / Linux shell / SSH、不使用 remote agent、不写 Graph / Task / Command / EvidenceRecord / confirmed fact。
* Commit 写入：只写 `cases/<case_id>/derived/linux-triage/` JSON artifact 和 `linux_triage_analysis.committed` audit。
* Evidence boundary：所有 finding / hypothesis 必须 Evidence ID backed，并保持 `advisory=true`、`confirmed_fact=false`。
* Backend focused tests：`48 passed, 1 warning`（覆盖 Linux triage service/API、Timeline `linux_event`、portable smoke helper source checks）。
* Backend full tests：`535 passed, 1 warning`
* Frontend UI-state tests：`89 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 resolver warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-LINUX-SMOKE` 通过；smoke 完成后 `CASE-20260701-LINUX-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 synthetic Linux process/network/cron/systemd Evidence 导入、preview / commit、derived artifact、audit、Timeline `linux_event`、Evidence ID requirement、advisory / not confirmed 和无 Graph / Task / Command 副作用。

P1 Linux Quick Triage portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
settings_home_matches=True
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
linux_event_timeline_status=200
linux_event_in_timeline=True
linux_event_has_evidence_id=True
linux_triage_no_confirmed_fact=True
linux_suspicious_is_hypothesis=True
linux_triage_no_graph_task_command_side_effect=True
```

## 2.17 P1 增量验证快照：Complex Synthetic Lab Pack v1

本节记录 P1 complex synthetic lab 增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 14:02 +08:00`
* 增量切片：Complex Synthetic Lab Pack v1
* Checkpoint 目录：`logs/release_checkpoints/20260701T060230Z-p1-complex-synthetic-lab/`
* Checkpoint JSON：`logs/release_checkpoints/20260701T060230Z-p1-complex-synthetic-lab/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260701T060230Z-p1-complex-synthetic-lab/checkpoint.md`
* Checkpoint conclusion：`p1_complex_synthetic_lab_verified`
* Checkpoint JSON SHA256：`3899dea87d1bd9ba86362db08a5ad4c2517364cf2470330c4bc81b31da742b4f`
* Checkpoint Markdown SHA256：`281559e1e3ee2178fac20c7df82866a12a1b063551daef4e4eaf0c4d2288460b`
* 能力边界：Complex Synthetic Lab Pack v1 是 deterministic synthetic lab 和 verifier 扩展；不调用 MiniMax、不执行主机命令、不做 SSH / remote collection、不写当前 Active Case、不生成 confirmed compromise，不新增默认脱敏、审批 gate 或命令白名单。
* 场景覆盖：`multi-hop-trace-003` 覆盖 multi-subnet NAT ambiguity、Web/Auth suspicious correlation、Linux triage suspicious process/network/persistence hints、benign noise、missing DHCP 和 negative golden assertions。
* Backend focused tests：`58 passed, 1 warning`（覆盖 scenario generator、trace-003 verifier、Scenario API 和 portable smoke helper source checks）。
* Backend full tests：`543 passed, 1 warning`
* Frontend UI-state tests：`89 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded runtime：`scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip -OutputDir build\embedded-python-runtime\python` 通过；pip 保留既有 resolver warning，脚本 exit code 为 `0` 且 runtime imports ok。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-TRACE003-SMOKE` 通过；smoke 完成后 `CASE-20260701-TRACE003-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 `GET /api/imports/scenarios/multi-hop-trace-003`、`POST /api/imports/scenarios/multi-hop-trace-003/verify`、required source types、NAT ambiguity blocker、无 confirmed downstream edge、Web/Auth hypothesis not confirmed、Linux hypothesis not confirmed、Timeline `web_event` / `linux_event`、无 confirmed compromise、Verification Case 默认清理和 Active Case 不污染。

P1 Complex Synthetic Lab portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
health_status=200
settings_home_matches=True
trace003_scenario_detail_status=200
trace003_expected_complex_blocker=True
trace003_verify_status=200
trace003_verify_result=passed
trace003_required_source_types_present=True
trace003_nat_ambiguity_blocker=True
trace003_nat_no_confirmed_downstream_edge=True
trace003_web_hypothesis_not_confirmed=True
trace003_linux_hypothesis_not_confirmed=True
trace003_web_event_in_timeline=True
trace003_linux_event_in_timeline=True
trace003_no_confirmed_compromise=True
trace003_cleanup_completed=True
trace003_no_active_case_pollution=True
```

## 2.18 P1 增量验证快照：Rich Field Mapping Wizard v1

本节记录 P1 Rich Field Mapping Wizard 增量切片，不改变上方 P0 release snapshot 结论，也不声明新的 full release package。

* 快照时间：`2026-07-01 22:21 +08:00`
* 增量切片：Rich Field Mapping Wizard v1
* Checkpoint 目录：`logs/release_checkpoints/20260701T142149Z-p1-rich-field-mapping-wizard/`
* Checkpoint JSON：`logs/release_checkpoints/20260701T142149Z-p1-rich-field-mapping-wizard/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/20260701T142149Z-p1-rich-field-mapping-wizard/checkpoint.md`
* Checkpoint conclusion：`p1_rich_field_mapping_wizard_verified`
* Checkpoint JSON SHA256：`5b44685b7064f55fe8d270a827d966a9594731e162419fd728037e718232a9ba`
* Checkpoint Markdown SHA256：`fc8b620f11b73b36b7d7ba6a7a9cf15a52921742389031946bcd44f096ba47fe`
* 能力边界：Rich Field Mapping Wizard v1 是 deterministic generic mapping transform 扩展；不声明 vendor-certified support，不调用 MiniMax / LLM，不执行主机命令，不自动 Preview / Apply，不写 EvidenceRecord / Graph / Task / Command / confirmed fact，不新增默认脱敏、审批 gate 或命令白名单。
* Transform 支持：`regex_extract`、`split_part`、`merge`、`value_map`。
* Precedence：`constants > transforms > column_map > empty`。
* Apply 写入：normalized CSV、mapping profile JSON 和 `import.mapping.applied` audit；profile / audit / template 均保存 `transforms`，normalized CSV 文件名包含 `profile_id` 并保留 `lineage.source_evidence_id`。
* Backend focused tests：`78 passed, 1 warning`（覆盖 Field Mapping transforms、NAT Trace 和 portable smoke helper source checks）。
* Backend full tests：`552 passed, 1 warning`
* Frontend UI-state tests：`92 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-MAPPING-WIZARD-SMOKE` 通过；smoke 完成后 `CASE-20260701-MAPPING-WIZARD-SMOKE` 已清理，`config` 仅包含 `local.env.example`，端口 `8765` 无 `LISTENING` 进程。

P1 Rich Field Mapping Wizard portable smoke 关键证据：

```text
runtime_kind=embedded
manifest_verified=True
mapping_wizard_import_status=200
mapping_wizard_transform_preview_status=200
mapping_wizard_regex_extract_works=True
mapping_wizard_split_part_works=True
mapping_wizard_merge_works=True
mapping_wizard_value_map_works=True
mapping_wizard_transform_preview_present=True
mapping_wizard_transform_warnings_present=True
mapping_wizard_apply_status=200
mapping_wizard_transforms_in_profile=True
mapping_wizard_transforms_in_audit=True
mapping_wizard_normalized_source_lineage=True
mapping_wizard_not_vendor_certified=True
mapping_wizard_no_graph_task_command_side_effect=True
```

## 2.19 P1 增量验证快照：Advanced Report Template / Polish v1

本节记录 P1 Advanced Report Template / Polish v1 增量切片验证。该切片已生成完整 release-level checkpoint；不改变上方 P0 release snapshot 结论。

* 快照时间：`2026-07-02 01:51 +08:00`
* 增量切片：Advanced Report Template / Polish v1
* Checkpoint 目录：`logs/release_checkpoints/p1-advanced-report-polish/20260701T175143Z/`
* Checkpoint JSON：`logs/release_checkpoints/p1-advanced-report-polish/20260701T175143Z/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/p1-advanced-report-polish/20260701T175143Z/checkpoint.md`
* Checkpoint conclusion：`release_candidate`
* Checkpoint JSON SHA256：`52132a495d97392299a9ec12732d9f530ad854c71a85c015721668a6c209c808`
* Checkpoint Markdown SHA256：`11f646e37eee07cb2238004ff0c408c4700af8ae94cfc5566e8a65319f0207eb`
* 能力边界：deterministic `full` / `brief` Final Report Draft variants；不调用 MiniMax / LLM，不执行命令，不写 Graph / Task / Command / EvidenceRecord / confirmed fact，不生成 graph image、browser capture、Playwright screenshot、logo、封面美术或出版级模板。
* API contract：`POST /api/cases/{case_id}/reports/final-draft[/{docx|pdf}]?variant=full|brief`，默认 `full`，返回 `schema_version=traceusb.final_report.v2`、`report_id`、`variant` 和 `side_effects`。
* UI：Investigation Notebook 提供 `最终报告草稿 / Final Report Draft`、`报告模板 / Report Template`、`Full` / `Brief`、Markdown / DOCX / PDF 生成动作，并展示 report_id、variant、schema_version、rel path、SHA256 和 audit action。
* Backend full tests：`560 passed, 1 warning`
* Frontend UI-state tests：`94 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning / PowerShell `NativeCommandError` wrapper 输出。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` 通过。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260702-REPORT-POLISH-SMOKE` 通过；覆盖 `report_polish_*` keys。
* Relocation smoke：`relocation_smoke_status=pass`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`。
* Release distribution artifact：`dist/releases/TraceUSB-P0-20260701T174750Z/`；`release_package_status=pass`，`release_extract_smoke_status=pass`，`release_archive_sha256=b8d99fda63b597ebf633a29e65ace333319c4e5f5f803b9407a19340f53a7aba`。
* Media verification：`media_verify_status=pass`，`media_health_status=200`，`media_settings_home_matches=True`，`media_archive_sha256_matches_manifest=True`。
* Release package hardening：`scripts/package_release.ps1` 默认 WorkRoot 缩短为 `build\rs`，extract relocation 子目录缩短为 `r`，避免 Windows release extract smoke 中 Evidence Bundle 长路径触发传统 260 字符限制。
* Secret scan：排除依赖、构建产物、logs 和 cases 后未发现真实 GitHub token 或真实 MiniMax API Key；命中项仅为示例、测试假值和文档中的 credential-looking pattern 说明。

P1 Advanced Report Template / Polish portable smoke 关键证据：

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

## 2.20 P1 增量验证快照：Case Archive Export / Restore v1

本节记录 P1 Case Archive Export / Restore v1 增量切片验证。该切片不改变 P0 fixed `TRACEUSB_HOME/cases` 模型，也不实现 external `cases_root`、跨版本 migration、加密、签名、自动覆盖或自动设为 Active Case。

* 快照时间：`2026-07-02 23:56 +08:00`
* 增量切片：Case Archive Export / Restore v1
* Checkpoint 目录：`logs/release_checkpoints/p1-case-archive-release/20260702T155645Z/`
* Checkpoint JSON：`logs/release_checkpoints/p1-case-archive-release/20260702T155645Z/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/p1-case-archive-release/20260702T155645Z/checkpoint.md`
* Checkpoint conclusion：`release_candidate`
* Checkpoint JSON SHA256：`62e1812d49883954a7327078bd515272d5c57eb83b7209599af5b2778c35e17d`
* Checkpoint Markdown SHA256：`ebe9964b485028ba107104a6ad5e070d27763f05e2091f4229b4ec74a4c220ec`
* 能力边界：same-version full case workspace archive；restore only into current `TRACEUSB_HOME/cases`；conflict rejects existing case；no external cases_root；no LLM；no command execution；no Graph / Task / Command / confirmed fact write；Initial Full-Access Prototype 继续不新增默认脱敏、审批 gate 或命令白名单。
* API contract：`POST /api/cases/{case_id}/archive` 导出完整案件工作区到 top-level `exports/case-archives/<case_id>/<archive_id>/`；`POST /api/case-archives/restore` 接收 Case Archive ZIP 并恢复到当前 `TRACEUSB_HOME/cases/<case_id>`，目标 case 已存在时返回 `409`。
* UI：Investigation Notebook 提供 `导出 Case Archive`；Settings 提供 `选择 Case Archive ZIP` / `恢复 Case Archive`，恢复结果展示 restored case、rel path、verified file count、case/evidence/command path rewrite counts 和 `case.archive.restored` audit action。
* Restore long-path hardening：`restore_case_archive()` 的临时解压根目录从较深的 `exports/case-archives/_restore_tmp/<restore_id>` 调整为 `TRACEUSB_HOME/_rt/<restore_id>`；`scripts/smoke_relocation.ps1` 和 `scripts/package_release.ps1` 的 release / relocation work root 使用短路径 `build\rs`，package extract smoke 使用短子目录 `r`，避免 Windows 传统 260 字符路径限制。
* Backend path-hardening focused tests：`24 passed, 1 warning`（覆盖 Case Archive restore temp root、portable smoke `_rt` cleanup、release extract / relocation short workroot）。
* Backend full tests：`584 passed, 1 warning`
* Frontend UI-state tests：`97 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning / PowerShell `NativeCommandError` wrapper 输出。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` exit code `0`，日志：`logs/release_checkpoints/p1-case-archive-release/inputs-20260702T154426Z/build-portable.txt`。
* Embedded portable smoke：`python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260702-CARCH-RCHK` exit code `0`，日志：`logs/release_checkpoints/p1-case-archive-release/inputs-20260702T154426Z/portable-smoke.txt`。
* Relocation smoke：`logs/relocation-smoke-case-archive-20260702T154426Z.txt`；`relocation_smoke_status=pass`，`relocation_mode=subst`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`，`relocation_cleanup_completed=True`。
* Release distribution artifact：`dist/releases/TraceUSB-P0-20260702T155337Z/`；`release_package_status=pass`，`release_extract_smoke_status=pass`，`release_archive_sha256=85275e77d772ff2b6f99333c4eb812f7dc67f95f3c3ee9468898c9f46a0154d6`，`release_manifest_json_exists=True`，`release_archive_contains_embedded_python=True`。
* Media verification：`logs/media-verification-case-archive-final-20260702T155337Z.txt`；`media_verify_status=pass`，`media_archive_sha256_matches_manifest=True`，`media_package_manifest_verified=True`，`media_health_status=200`，`media_settings_home_matches=True`。
* Portable smoke hygiene：smoke 完成后 `cases\CASE-20260702-CARCH-RCHK` 不存在，`exports\case-archives\CASE-20260702-CARCH-RCHK` 不存在，`TRACEUSB_HOME\_rt` 不存在；release / relocation 临时目录清理完成。
* Portable build / smoke 覆盖：`scripts/smoke_portable.py` 已验证 archive manifest JSON / Markdown / ZIP、ZIP SHA256、case.db、raw Evidence、command output、no config/env、export audit、restore conflict 409、fresh restore home path recompute、Evidence chain、Command output readability、restore audit、no LLM、no command execution 和 no Graph / Task / Command side effect。
* 本节已生成 release-level checkpoint、release distribution zip 和 simulated media verification evidence；真实 SSD / 跨主机验证仍需操作员按 `docs/operator/TRACEUSB_RELEASE_HANDOFF.md` 在目标介质上执行。

P1 Case Archive portable smoke 关键证据：

```text
runtime_kind=embedded
runtime_is_embedded=True
manifest_verified=True
settings_home_matches=True
case_archive_export_status=200
case_archive_manifest_json_exists=True
case_archive_manifest_md_exists=True
case_archive_zip_exists=True
case_archive_zip_sha256_len=64
case_archive_contains_case_db=True
case_archive_contains_raw_evidence=True
case_archive_contains_command_output=True
case_archive_no_config_or_env=True
case_archive_audit_present=True
case_archive_conflict_status=409
case_restore_status=200
case_restore_read_status=200
case_restore_paths_recomputed=True
case_restore_evidence_chain_intact=True
case_restore_command_outputs_readable=True
case_restore_audit_present=True
case_archive_no_llm_call=True
case_archive_no_command_execution=True
case_archive_no_graph_task_command_side_effect=True
```

P1 Case Archive release checkpoint / package / media 关键证据：

```text
checkpoint_conclusion=release_candidate
checkpoint_json=logs\release_checkpoints\p1-case-archive-release\20260702T155645Z\checkpoint.json
release_package_status=pass
release_name=TraceUSB-P0-20260702T155337Z
release_archive_sha256=85275e77d772ff2b6f99333c4eb812f7dc67f95f3c3ee9468898c9f46a0154d6
release_extract_smoke_status=pass
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_runtime_is_embedded=True
media_health_status=200
media_settings_home_matches=True
```

## 2.21 P1 增量验证快照：Case Archive List / Download Management v1

本节记录 P1 Case Archive List / Download Management v1 增量切片验证。该切片只读列出当前 Case 的 Case Archive 历史，并提供受限 `manifest.json` / `manifest.md` / ZIP download；不做删除、一键 restore、external `cases_root`、archive encryption / signature 或 cross-version migration。

* 快照时间：`2026-07-03 01:13 +08:00`
* 增量切片：Case Archive List / Download Management v1
* 能力边界：read-only archive list；bounded archive artifact download；不写 Audit、不写 case.db、不写 Graph / Task / Command / confirmed fact；不调用 MiniMax；不执行命令；不改变 Case Archive restore policy。
* API contract：`GET /api/cases/{case_id}/archives` 返回当前 `TRACEUSB_HOME/exports/case-archives/<case_id>/` 下的 archive 历史；`GET /api/cases/{case_id}/archives/{archive_id}/download?artifact=manifest_json|manifest_md|zip` 只允许下载该 archive 目录下的三个固定 artifact。
* UI：Investigation Notebook 的 `Case Archive / Restore` 面板展示 `Case Archive 历史`、`Archive status`、`ZIP SHA256`、manifest rel path、ZIP rel path，并提供 `manifest.json`、`manifest.md` 和 `Download ZIP` 链接；导出成功后自动刷新列表。
* Backend focused tests：`25 passed, 1 warning`（`tests/test_case_archive.py` + `tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys`）
* Frontend UI-state tests：`99 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` exit code `0`。
* Embedded portable smoke：`cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-CARCH-LIST-SMOKE > logs\portable-smoke-case-archive-list-20260703-final-head.txt 2>&1"` exit code `0`。

P1 Case Archive List / Download portable smoke 关键证据：

```text
runtime_kind=embedded
runtime_is_embedded=True
manifest_verified=True
case_archive_export_status=200
case_restore_status=200
case_archive_list_status=200
case_archive_list_has_entry=True
case_archive_list_sha256_present=True
case_archive_list_file_count_present=True
case_archive_list_manifest_json_download_status=200
case_archive_list_manifest_md_download_status=200
case_archive_list_zip_download_status=200
case_archive_list_zip_sha256_matches_export=True
case_archive_list_manifest_readable=True
case_archive_list_no_side_effect=True
case_archive_list_path_bounded=True
```

## 2.22 P1 增量验证快照：Release Handoff UX / First-Run Validation v1

本节记录 P1 Release Handoff UX / First-Run Validation v1 增量切片验证。该切片提供只读 first-run readiness endpoint 和 Settings UI checklist，用于操作员首次运行时检查 runtime、Package Manifest、路径、config hygiene、MiniMax configured bool-only 和 Admin status；不做 updater、signing、telemetry、release package generation、auto repair、external `cases_root` 或 secret display。

* 快照时间：`2026-07-03 01:58 +08:00`
* 增量切片：Release Handoff UX / First-Run Validation v1
* 能力边界：read-only readiness；不写 Audit、不写 case.db、不写 Graph / Task / Command / EvidenceRecord / confirmed fact；不调用 MiniMax；不执行命令；不显示 `MiniMax_API_KEY` 或真实 key 值。
* API contract：`GET /api/system/readiness` 返回 `traceusb.readiness.v1`，聚合 `TRACEUSB_HOME`、`cases` 路径、backend health、runtime kind、Package Manifest、config hygiene、MiniMax bool-only、Admin status、checklist 和 side_effects。
* UI：Settings 页面展示 `First-Run Readiness` 面板，包含 `Runtime kind`、`Package Manifest`、`Config hygiene`、`No key leak`、`Checklist`、`TRACEUSB_HOME` 和 Cases 路径。
* Runtime hygiene fix：launcher 以 Python `-B` 参数启动后端，portable smoke 在导入包内 launcher 前设置 `sys.dont_write_bytecode = True`，避免运行期 `__pycache__` / `.pyc` 污染 Package Manifest；no-bytecode 策略不通过环境变量泄漏给 Command Executor 子命令。
* Backend focused tests：`7 passed, 1 warning`（`tests/test_readiness.py`、`tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys`、`tests/test_smoke_portable_helpers.py::test_smoke_portable_disables_bytecode_before_importing_launcher`、`tests/test_launcher.py::test_build_backend_env_does_not_leak_bytecode_policy_to_command_children`）。
* Frontend UI-state tests：`101 passed`
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` exit code `0`。
* Embedded portable smoke：`cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-READINESS-SMOKE > logs\portable-smoke-readiness-20260703-final.txt 2>&1"` exit code `0`。

P1 Release Handoff UX / First-Run Validation portable smoke 关键证据：

```text
runtime_kind=embedded
runtime_is_embedded=True
manifest_verified=True
manifest_unexpected_count=0
readiness_status=200
readiness_overall_status_present=True
readiness_runtime_kind_present=True
readiness_runtime_is_embedded=True
readiness_manifest_status_present=True
readiness_manifest_verified=True
readiness_traceusb_home_present=True
readiness_cases_root_present=True
readiness_minimax_configured_bool_only=True
readiness_port_health_present=True
readiness_no_key_leak=True
readiness_no_side_effect=True
```

## 2.23 P1 Full Release Checkpoint：Case Archive List + First-Run Readiness

本节记录 Case Archive List / Download Management v1 和 Release Handoff UX / First-Run Validation v1 之后的 P1 full release checkpoint。该 checkpoint 不改变 Initial Full-Access Prototype 边界，不新增命令白名单、默认脱敏、审批 gate、external `cases_root`、code signing、updater 或 telemetry。

* 快照时间：`2026-07-03 14:10 +08:00`
* Checkpoint 目录：`logs/release_checkpoints/p1-full-release/final-20260703T055510Z/20260703T055510Z/`
* Checkpoint JSON：`logs/release_checkpoints/p1-full-release/final-20260703T055510Z/20260703T055510Z/checkpoint.json`
* Checkpoint Markdown：`logs/release_checkpoints/p1-full-release/final-20260703T055510Z/20260703T055510Z/checkpoint.md`
* Checkpoint conclusion：`release_candidate`
* Release distribution artifact：`dist/releases/TraceUSB-P0-20260703T055510Z/`；`release_package_status=pass`，`release_extract_smoke_status=pass`，`release_archive_sha256=8fca374fd57ff9aad908c5d812a3f75af9fdecd2a2d4b45aa730569d21627524`，`release_manifest_json_exists=True`，`release_archive_contains_embedded_python=True`。
* Release final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T055510Z/release_final_provenance.json` / `.md`；`schema_version=traceusb.release_provenance.v1`，`final_checkpoint_conclusion=release_candidate`，`release_manifest_checkpoint_conclusion=incomplete_evidence`，`archive_sha256_matches_manifest=True`，`final_checkpoint_supersedes_manifest_checkpoint=True`。该 sidecar 在 final checkpoint 后写入，不修改 release zip 或其 SHA256。
* Media verification：`logs/media-verification-p1-full-20260703T055510Z.txt`；`media_verify_status=pass`，`media_archive_sha256_matches_manifest=True`，`media_package_manifest_verified=True`，`media_runtime_kind=embedded`，`media_health_status=200`，`media_settings_home_matches=True`。
* Checkpoint generator hygiene：`backend/tests/test_release_checkpoint.py` 为 `34 passed`；Known Gaps 已对齐 P1 语义，不再把 P1 offline Linux triage、generic mapping templates、header assist、deterministic mapping transforms 或 release manifest final-checkpoint provenance 整体写成 future。
* 注意：release package manifest 内的 `checkpoint_path` 指向 package 生成前的预 checkpoint；最终 release-candidate 结论以上述 final checkpoint 和 final provenance sidecar 为准。

P1 full release checkpoint 关键证据：

```text
backend full tests: 597 passed, 1 warning
frontend ui-state: 101 passed
frontend build: pass
portable build: exit 0
portable smoke: exit 0
relocation_smoke_status=pass
release_package_status=pass
release_extract_smoke_status=pass
media_verify_status=pass
checkpoint_conclusion=release_candidate
release checkpoint generator focused tests: 34 passed
release_provenance_status=written
final_checkpoint_conclusion=release_candidate
release_manifest_checkpoint_conclusion=incomplete_evidence
archive_sha256_matches_manifest=True
final_checkpoint_supersedes_manifest_checkpoint=True
runtime_kind=embedded
runtime_is_embedded=True
manifest_verified=True
manifest_unexpected_count=0
readiness_status=200
readiness_runtime_is_embedded=True
readiness_manifest_verified=True
readiness_no_key_leak=True
readiness_no_side_effect=True
case_archive_list_status=200
case_archive_list_has_entry=True
case_archive_list_zip_sha256_matches_export=True
case_archive_list_no_side_effect=True
case_archive_list_path_bounded=True
```

## 2.24 P1 Release-Hardening 验证：Media Verifier Final Provenance Check v1

本节记录 `verify_release_on_media.ps1` 对 `release_final_provenance.json/md` sidecar 的自动校验补强。该切片不重打包 release zip，不改变 release archive SHA256，不声明真实 SSD / 跨主机验证已完成，也不新增 code signing、防篡改声明、命令限制、默认脱敏或审批 gate。

* 快照时间：`2026-07-03 15:07 +08:00`
* 能力边界：sidecar 存在时必须校验通过；旧 release 或 final checkpoint 前的 package-time media verification 缺少 sidecar 时输出 `media_final_provenance_status=unknown`，不使 media verification 失败。final checkpoint 后应再跑一次 media verification，使当前交接 release 获得 `media_final_provenance_status=pass` 证据。
* 校验项：`schema_version=traceusb.release_provenance.v1`、release name、release manifest SHA256、archive SHA256 三方一致、`final_checkpoint_conclusion=release_candidate`、`final_checkpoint_supersedes_manifest_checkpoint=True` 和 `release_final_provenance.md` 存在。
* Backend focused tests：`backend/tests/test_launcher.py` selected tests 为 `7 passed`，覆盖 valid sidecar pass、missing sidecar unknown、archive hash mismatch fail、non-release-candidate fail 和 script contract。
* Simulated media verification：`logs/media-verification-p1-full-provenance-20260703T063500Z.txt`；`media_verify_status=pass`，`media_final_provenance_status=pass`，`media_health_status=200`，`media_settings_home_matches=True`。

Media verifier final provenance 关键证据：

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_final_provenance_present=True
media_final_provenance_status=pass
media_final_provenance_schema_valid=True
media_final_provenance_release_name_matches=True
media_final_provenance_manifest_sha256_matches=True
media_final_provenance_archive_sha256_matches=True
media_final_provenance_final_conclusion=release_candidate
media_final_provenance_supersedes_manifest_checkpoint=True
media_final_provenance_markdown_present=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

## 2.25 P1 增量验证快照：Investigation Workflow Guidance v1

本节记录 P1 Investigation Workflow Guidance v1 增量切片验证。该切片在 Investigation Notebook 中新增 deterministic read-only `workflow_guidance` 聚合，帮助操作员理解当前 phase、下一步建议、blocker 输入需求和 advisory / not confirmed 边界；不调用 MiniMax、不执行命令、不写 case.db、不写文件、不写 audit、不自动创建 Task、不自动恢复 blocker，也不把 AI rationale 或 heuristic finding 升级为 confirmed fact。

* 快照时间：`2026-07-03 16:20 +08:00`
* API：`GET /api/cases/{case_id}/notebook` 返回 `workflow_guidance`，包含 `schema_version=traceusb.workflow_guidance.v1`、`current_phase`、`phase_label`、`recommended_next_actions`、`blocking_reasons`、`required_inputs` 和 no-side-effect flags。
* UI：Investigation Notebook 顶部展示 `Workflow Guidance` 面板，标明 `advisory / not confirmed` 和 deterministic next-step guidance。
* Backend focused tests：`backend/tests/test_notebook.py` 与 `backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys` 为 `6 passed, 1 warning`。
* Frontend UI-state tests：`101 passed`。
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Release-level checkpoint：`logs/release_checkpoints/p1-workflow-guidance/final-20260703T083800Z/20260703T090326+0000/checkpoint.json`，`conclusion=release_candidate`。
* Backend full tests：`603 passed, 1 warning`。
* Frontend UI-state tests：`101 passed`。
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/build-portable.txt`，exit code `0`；仅有既有 Vite chunk-size warning 和 PyInstaller warn file。
* Embedded portable smoke：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/portable-smoke.txt`，exit code `0`；验证 `notebook_workflow_guidance_*` keys、readiness、case archive list 和 no-side-effect。
* Relocation smoke：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/relocation-smoke.txt`，`relocation_smoke_status=pass`，`relocation_source_path_residue_found=False`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T083800Z/TraceUSB-P0-20260703T083800Z.zip`，SHA256 `13af441dfa430bf133446500bd43c831ab0c3e7f4c88f1bdcdaa90a7f57306cd`。
* Release final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T083800Z/release_final_provenance.json` / `.md`，`final_checkpoint_conclusion=release_candidate`，`archive_sha256_matches_manifest=True`，`final_checkpoint_supersedes_manifest_checkpoint=True`。
* Media verification after final provenance：`logs/media-verification-workflow-guidance-provenance-20260703T083800Z.txt`，`media_final_provenance_status=pass`，`media_health_status=200`。

Investigation Workflow Guidance focused evidence：

```text
notebook_workflow_guidance_present=True
notebook_workflow_guidance_has_next_action=True
notebook_workflow_guidance_advisory_not_confirmed=True
notebook_workflow_guidance_requires_explicit_action=True
notebook_no_side_effect_on_read=True
runtime_kind=embedded
manifest_verified=True
relocation_smoke_status=pass
relocation_source_path_residue_found=False
release_package_status=pass
release_extract_smoke_status=pass
release_archive_sha256=13af441dfa430bf133446500bd43c831ab0c3e7f4c88f1bdcdaa90a7f57306cd
checkpoint_conclusion=release_candidate
media_verify_status=pass
media_final_provenance_status=pass
```

## 2.26 P1 增量验证快照：Operator Workflow Checklist v1

本节记录 P1 Operator Workflow Checklist v1 增量切片的 release-level verification。该切片在 Investigation Notebook 中新增 deterministic read-only `operator_checklist` 聚合，把操作员端到端流程显示为 `done / active / pending / manual_check` 阶段；不调用 MiniMax、不执行命令、不写 case.db、不写文件、不写 audit、不调用 readiness endpoint、不自动创建 Task、不自动恢复 blocker，也不把 advisory 或 blocker context 升级为 confirmed fact。

* 快照时间：`2026-07-03 21:44 +08:00`
* API：`GET /api/cases/{case_id}/notebook` 返回 `operator_checklist`，包含 `schema_version=traceusb.operator_checklist.v1`、`current_phase`、`stages`、`advisory`、`confirmed_fact=false` 和 no-side-effect flags。
* UI：Investigation Notebook 在 `Workflow Guidance` 下方展示 `Operator Workflow Checklist` 面板，标明 `advisory / not confirmed`、`done / active / pending / manual_check` 和手动 readiness 检查边界。
* Backend focused tests：`python -m pytest backend/tests/test_notebook.py backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys -q` 为 `7 passed, 1 warning`。
* Backend full tests：`Push-Location backend; python -m pytest -q; Pop-Location` 为 `604 passed, 1 warning`。
* Frontend UI-state tests：`101 passed`。
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/build-portable.txt`，exit code `0`。
* Embedded portable smoke：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/portable-smoke.txt`，exit code `0`；包含 `notebook_operator_checklist_present=True`、`notebook_operator_checklist_has_manual_readiness=True`、`notebook_operator_checklist_has_evidence_intake=True`、`notebook_operator_checklist_advisory_not_confirmed=True` 和 `notebook_no_side_effect_on_read=True`。
* Relocation smoke：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/relocation-smoke.txt`，`relocation_smoke_status=pass`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`，`relocation_cleanup_completed=True`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T125808Z/TraceUSB-P0-20260703T125808Z.zip`，SHA256 `8ca01b451e1863d0111ef16c1f6483da184ae60fce07f8beb10288e479f86ec0`，`release_package_status=pass`，`release_extract_smoke_status=pass`。
* Final checkpoint：`logs/release_checkpoints/p1-operator-checklist/final-20260703T125808Z/20260703T132030Z/checkpoint.json`，`conclusion=release_candidate`。
* Final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T125808Z/release_final_provenance.json` / `.md`；`final_checkpoint_conclusion=release_candidate`，`archive_sha256_matches_manifest=True`，`final_checkpoint_supersedes_manifest_checkpoint=True`。
* Final provenance media verification：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/media-verification-final-provenance.txt`，`media_verify_status=pass`，`media_final_provenance_status=pass`，`media_final_provenance_final_conclusion=release_candidate`，`media_health_status=200`，`media_settings_home_matches=True`。
* 边界：本节仍只记录本机 tests / build / smoke / relocation / simulated media evidence；真实 SSD / 跨主机 handoff evidence 仍需操作员在真实介质和目标 Windows 10 / 11 主机上执行后才能声明完成。

Operator Workflow Checklist release evidence 与 smoke key contract：

```text
backend focused tests=7 passed, 1 warning
backend full tests=604 passed, 1 warning
frontend_ui_state=101 passed
frontend_build=pass
portable_build=pass
portable_smoke=pass
relocation_smoke_status=pass
release_package_status=pass
release_archive_sha256=8ca01b451e1863d0111ef16c1f6483da184ae60fce07f8beb10288e479f86ec0
checkpoint_conclusion=release_candidate
media_verify_status=pass
media_final_provenance_status=pass
notebook_operator_checklist_present=True
notebook_operator_checklist_has_manual_readiness=True
notebook_operator_checklist_has_evidence_intake=True
notebook_operator_checklist_advisory_not_confirmed=True
notebook_no_side_effect_on_read=True
```

## 2.27 P1 增量验证快照：Operator Checklist Navigation Hints v1

本节记录 P1 Operator Checklist Navigation Hints v1 的 focused verification。该切片只增强现有 `operator_checklist` 的导航提示和前端可达性：每个 stage 返回 `target_section`、`target_label` 和可选 `target_panel`，前端在 Checklist 中显示 `打开工作台` 按钮并滚动到现有 section。该能力不调用 MiniMax / LLM、不执行命令、不写 case.db、不写文件、不写 audit、不自动创建 Task、不自动恢复 blocker、不自动生成报告或归档。

* 快照时间：`2026-07-03 22:19 +08:00`
* API：`GET /api/cases/{case_id}/notebook` 的每个 `operator_checklist.stages[]` 包含 `target_section`、`target_label`、`target_panel`。
* UI：左侧导航新增 `Notebook` section；`Operator Workflow Checklist` 每个 stage 显示目标 panel，并提供只读 `打开工作台` 滚动按钮。
* Backend focused tests：`python -m pytest backend/tests/test_notebook.py backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys -q` 为 `7 passed, 1 warning`。
* Frontend UI-state tests：`npm run test:ui-state` 为 `101 passed`。
* Frontend build：`npm run build` 通过；仅有既有 Vite chunk-size warning。
* Portable smoke contract：`scripts/smoke_portable.py` 输出并校验 `notebook_operator_checklist_has_navigation_hints=True`，要求 checklist stage 目标至少覆盖 Settings、Log Import、Notebook 和 Command。
* 本切片尚未生成新的 release-level checkpoint、portable build、portable smoke、relocation smoke、release package 或 media verification；不改变上一 Operator Workflow Checklist release checkpoint 的 `release_candidate` 结论。

Operator Checklist Navigation Hints focused evidence 与 smoke key contract：

```text
backend focused tests=7 passed, 1 warning
frontend_ui_state=101 passed
frontend_build=pass
notebook_operator_checklist_has_navigation_hints=True
target sections include settings, log-import, investigation-notebook, command-center
```

## 2.28 P1 增量验证快照：First-Run Readiness Operator Guidance v1

本节记录 P1 First-Run Readiness 指引增强的 focused verification。该切片在只读 `GET /api/system/readiness` 响应中新增 `operator_guidance`，并在 Settings 的 `First-Run Readiness` 面板展示操作员下一步建议。它只基于现有 readiness 结果做 deterministic guidance，不写 Audit、不写 case.db、不写 Graph / Task / Command / EvidenceRecord / confirmed fact，不调用 MiniMax，不执行命令，也不把真实 SSD / 跨主机 handoff 写成已完成。

* 快照时间：`2026-07-03 23:39 +08:00`
* API：`GET /api/system/readiness` 返回 `operator_guidance[]`，覆盖 Package Manifest、embedded runtime、config hygiene、MiniMax bool-only 配置、管理员权限、真实 SSD handoff evidence 和下一步 Notebook workflow。
* UI：Settings 页面在 `First-Run Readiness` 面板展示 `Operator Guidance`，并固定显示 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md` 作为真实 SSD handoff checklist 路径。
* Portable smoke contract：`scripts/smoke_portable.py` 新增并 gate `readiness_operator_guidance_present=True`、`readiness_operator_guidance_has_handoff=True`、`readiness_operator_guidance_no_key_leak=True`。
* Backend focused tests：`python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q` 为 `5 passed, 1 warning`。
* Frontend UI-state tests：`npm run test:ui-state` 为 `101 passed`。
* Frontend build：`npm run build` 通过；仅有既有 Vite chunk-size warning。
* 本切片尚未生成新的 release-level checkpoint、portable build、portable smoke、relocation smoke、release package 或 media verification；不改变上一 Operator Workflow Checklist release checkpoint 的 `release_candidate` 结论。

First-Run Readiness Operator Guidance focused evidence 与 smoke key contract：

```text
backend focused tests=5 passed, 1 warning
frontend_ui_state=101 passed
frontend_build=pass
readiness_operator_guidance_present=True
readiness_operator_guidance_has_handoff=True
readiness_operator_guidance_no_key_leak=True
operator_guidance confirmed_fact=False
```

## 2.29 P1 增量验证快照：AI Investigation Console v1 / Agent Tool Registry v1

本节记录 AI Investigation Console v1 的 focused verification。该切片新增默认首页 `AI Investigation Console`、后端 `POST /api/agent/chat`、Agent Coordinator 和 Phase 1 窄 Tool Registry。它证明“一句用户目标 -> AI plan -> 多个后端 tool calls -> Evidence / artifact / blocker / next suggestions”的最小闭环，但本轮尚未生成新的 release-level checkpoint、portable build、portable smoke、relocation smoke、release package 或 media verification。

* 快照时间：`2026-07-04 12:20 +08:00`
* API：`POST /api/agent/chat` 返回 `traceusb.agent_chat.v1`，包含 `turn_id`、`plan`、`tool_calls`、`evidence_refs`、`artifact_refs`、`blockers`、`next_suggestions`、`advisory=true`、`confirmed_fact=false` 和 `side_effects.executes_commands=false`。
* Tool Registry：Phase 1 开放 `case_status_read`、`scenario_load`、`evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate`；不开放 AI Direct Command，不做前端 UI macro。
* UI：`AIInvestigationConsole.tsx` 已作为 `App.tsx` 第一屏挂载，左侧导航第一项为 `AI Console`；现有 Dashboard、Notebook、Log Import、Graph、Command、Reports、Settings 保留为 inspector / viewer / settings。
* Artifact / Audit：每轮 Agent turn 保存到 `cases/<case_id>/ai/agent/AGTURN-*.json`，并写 `agent.chat.turn` audit。
* Backend focused tests：`python -m pytest tests/test_agent_tools.py tests/test_agent_coordinator.py tests/test_api_agent.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_agent_chat_keys -q` 为 `14 passed, 1 warning`。
* Frontend UI-state tests：`npm run test:ui-state` 为 `104 passed`。
* Frontend build：`npm run build` 通过；仅有既有 Vite chunk-size warning。
* Portable smoke contract：`scripts/smoke_portable.py` 已新增并 gate `agent_chat_*` keys；本轮 focused verification 只验证 source contract，尚未运行新的 embedded portable smoke。
* 本切片不改变上一 Operator Workflow Checklist release checkpoint 的 `release_candidate` 结论，不声明真实 SSD / 跨主机 handoff 已完成，不新增命令限制、默认脱敏或审批 gate。

AI Investigation Console focused evidence 与 smoke key contract：

```text
backend focused tests=14 passed, 1 warning
frontend_ui_state=104 passed
frontend_build=pass
agent_chat_status=200
agent_chat_turn_id_present=True
agent_chat_plan_present=True
agent_chat_tool_call_count>=2
agent_chat_scenario_load_called=True
agent_chat_notebook_summary_called=True
agent_chat_evidence_refs_present=True
agent_chat_artifact_refs_bounded=True
agent_chat_advisory_not_confirmed=True
agent_chat_no_key_leak=True
agent_chat_no_command_execution=True
agent_chat_audit_present=True
```

## 2.30 P1 Architecture Evidence：Codex CLI-derived Runtime Spike Task 8

2026-07-18 完成 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md` evidence freeze，结论为 **GO to a separate production migration design/plan**。该结论只选择下一阶段 Agent Loop 目标架构，不表示正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 process-kill、真实 SSD/cross-host 或商业 release 已完成。

Fresh Task 8 evidence：

```text
pinned_source_audit=pass
task8_focused_regression=219 passed, 1 warning
backend_full_regression=1206 passed, 1 warning
portable_sidecar_strict_verifier=pass
archive_sha256_matches=True
docs_governance=pass
rollback_snapshot_present=True
```

Task 7 ZIP SHA256 重新计算仍为 `43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`；历史 `checkpoint_conclusion=incomplete_evidence` 不回写。8 个 crash cut-point contract 有 deterministic coverage，但真实 pinned-runtime kill 与 Windows Command 启动后 kill 仍是 production migration Gate。

Full-Access Command 主动变换系统 secret、写往 `TRACEUSB_HOME` 外部或网络外传的风险，只在 Initial Full-Access Prototype 的授权现场/受控操作员边界内接受，不构成商业/default production 安全结论。

## 2.31 P1 增量验证快照：Runtime Investigation Tools v1

正式 Codex-derived Runtime 现以 7-tool closed boundary 暴露 `case_status_read`、Evidence Search、Notebook、Investigation Review、Final Report Draft、Windows Command 与 Claim。Evidence Search 返回 bounded snippets/lineage/portable SHA256；Notebook 明确为 advisory。Review/Report 继续复用 deterministic service，并保持 completed replay 与 `outcome_unknown` 不自动重放。

验证：focused `225 passed, 1 warning`；backend full `1294 passed, 1 warning`；frontend UI-state `104 passed` 与 build、docs/compile/diff pass；pinned Runtime 11 requests / 7 durable completed Steps；live MiniMax read→Review pass；embedded portable rebuild/smoke 与包内同链 probe pass。真实 SSD/cross-host 与 M6 field-validation 仍未完成。

## 2.32 P1 增量验证快照：Runtime `write_case` Tools v1

正式 Codex-derived Runtime 新增 `task_create`、`task_block`、`task_resume`，以 exact 10-domain-tool boundary 完成“创建 Task → 建立 blocker → 新 Evidence 到达 → 恢复调查”。Task 与 Audit 同事务落盘；resume 复用 Evidence Gate；mirror failure 进入 `outcome_unknown` 并 revoke session；completed replay 不重复 mutation。Task text 只表达 workflow state，不是 confirmed fact。

验证：backend full `1300 passed, 1 warning`；frontend UI-state `104 passed` 与 build、docs/compile/diff pass；pinned 与 packaged Runtime 均为 14 requests / 10 durable completed Steps，并以 `max_steps_reached` 收口；live MiniMax create blocker 与 Audit 落盘 pass；embedded portable rebuild/smoke pass。Runtime Import、terminal Task transition、复杂 confirmation、真实 SSD/cross-host 与 M6 field-validation 仍未完成。

## 2.33 P1 增量验证快照：Runtime staged attachment Import v1

正式 Codex-derived Runtime 新增 Case-bound attachment staging API、AI Console staged upload、`staged_attachment_list` 与 `evidence_import_staged`，形成 exact 12-domain-tool boundary，单 Turn 领域 step budget 仍为 10。模型只接收 opaque attachment handle 和 closed source type，不接收 Case/Run/path/URL identity。Import 通过 `BEGIN IMMEDIATE` claim、Case-scoped Evidence sequence lock、pre/post-claim integrity validation、唯一 adoption、Evidence Gate、reuse/conflict 与 `outcome_unknown` policy 保持 fail-closed。

验证：attachment focused `10 passed`；contracts aggregate `212 passed, 1 warning`；backend full `1321 passed, 1 warning`；frontend UI-state `104 passed` 与 production build pass；pinned probe、live MiniMax list→import→search、packaged probe、embedded portable rebuild/smoke 均 pass。证据为 `logs/architecture_spikes/runtime-staged-import-v1.json`、`logs/architecture_spikes/live-runtime-staged-import-v1.json`、`logs/architecture_spikes/runtime-staged-import-v1-packaged.json`。该快照之后 terminal Task transition 已由 2.34 完成；真实 SSD/cross-host、M6 field-validation、Graph commit、ZIP/batch Runtime Import 与复杂 confirmation 仍未完成。

## 2.34 P1 增量验证快照：Runtime Task lifecycle transition v1

正式 Codex-derived Runtime 新增 `task_transition`，形成 exact 13-domain-tool boundary，10-step budget 不变。允许 Evidence-gated completed、reasoned failed/restart 和仅限当前 Run 自建 Task 的 terminal excluded；Task/Audit 同事务、deterministic replay、mirror failure=`outcome_unknown`，workflow state 不升级为 confirmed fact。

验证：Runtime/Registry focused aggregate `214 passed, 1 warning`；backend full `1327 passed, 1 warning`；pinned 与 packaged Runtime 14-request probe 均以 exact 13-tool manifest、10 completed Steps、`max_steps_reached` 通过；live MiniMax 实际完成 Evidence Search→Task create→start→completed 并验证 Evidence/Audit linkage；embedded portable rebuild/smoke pass。证据为 `logs/architecture_spikes/runtime-task-lifecycle-v1.json`、`logs/architecture_spikes/live-runtime-task-lifecycle-v1.json`、`logs/architecture_spikes/runtime-task-lifecycle-v1-packaged.json`。真实 SSD/cross-host、M6 field-validation、Graph commit、unexclude/cancelled 和复杂 confirmation 仍未完成。

## 2.35 P1 增量验证快照：Evidence-backed Graph hypothesis commit v1

正式 Codex-derived Runtime 新增 `graph_hypothesis_commit`，形成 exact 14-domain-tool boundary，10-step budget 不变。该 Tool 只消费 current-Run prior accepted Evidence-backed hypothesis Claim；commit 时重新验证 Claim/source ToolCall/Evidence authority，并在独立 advisory namespace 同事务写 Hypothesis/Evidence/edge 与 Audit。historical Claim、非 hypothesis、无 Evidence、authority tamper、重复不同 ToolCall 与 node/edge/Audit collision 均 fail closed；mirror failure=`outcome_unknown`。

验证：focused aggregate `253 passed`；backend full `1338 passed, 1 warning`；UI-state `104 passed` 与 frontend build pass；pinned/packaged deterministic probe 均以 exact 14-tool manifest、10 completed Steps、`max_steps_reached` 通过；live MiniMax Command→hypothesis Claim→Graph commit pass；embedded portable rebuild/smoke pass，并验证 `agent_chat_graph_hypothesis_refs_valid=True`。证据为 `logs/architecture_spikes/runtime-graph-hypothesis-v1.json`、`logs/architecture_spikes/live-runtime-graph-hypothesis-v1.json`、`logs/architecture_spikes/runtime-graph-hypothesis-v1-packaged.json` 与 portable smoke log。该本机/portable evidence 不替代真实 SSD/cross-host 或 M6 field-validation。

## 2.36 P1 增量验证快照：Runtime staged attachment batch Import v1

正式 Codex-derived Runtime 新增 `evidence_import_staged_batch`，形成 exact 15-domain-tool boundary，10-step budget 不变。该 Tool 接受 1–8 个唯一 Case-bound opaque handles，staged-work 总量最多 256 MiB；全批 preflight 后顺序执行。preflight failure 不启动其它新 Evidence import，确定性 item rejection 返回 `partial_failure`，unknown 立即停止、revoke session、后续 item=`not_started`，exact replay 不自动重试。

验证：Runtime/Tool/contracts aggregate `223 passed, 1 warning`；backend full `1368 passed, 1 warning`；UI-state `104 passed`与frontend build、docs governance、compileall/diff通过。pinned/packaged deterministic probe均验证 exact 15-tool wire schema、list→2-item batch、两条 Evidence/Audit linkage、10 completed Steps、`max_steps_reached`和unknown exact replay/no retry；live MiniMax synthetic probe验证list→batch→search；embedded portable clean rebuild/full smoke为0 unexpected。证据为 `logs/architecture_spikes/runtime-staged-batch-v1.json`、`logs/architecture_spikes/live-runtime-staged-batch-v1.json`与`logs/architecture_spikes/runtime-staged-batch-v1-packaged.json`。该本机/live/portable evidence不替代真实SSD/cross-host或M6 field-validation。

## 2.37 P1 增量验证快照：Runtime conversational confirmation v1

正式Codex-derived Runtime新增`confirmation_request`与`confirmation_status_read`，形成exact 17-domain-tool boundary，10-step budget不变。request写case-local Confirmation/request Audit，successful completed与completed replay均revoke当前MCP session；operator API以first-wins事务写`approved|rejected`，下一Run必须重新读取决定。Confirmation/decision只是workflow state，不生成Evidence、Claim、Graph、Task、Command或confirmed fact。

验证：migration/model `33 passed`；Confirmation focused含write-lock authority revalidation为`16 passed, 1 warning`；Runtime contract aggregate `203 passed, 1 warning`；backend full `1387 passed, 1 warning`；API+service `22 passed, 1 warning`；mapper `10 passed`；UI-state `105 passed`与frontend build、docs/compile/diff/secret scan通过。pinned/packaged deterministic与live MiniMax synthetic均验证exact 17 tools、cross-Run request→resolve→status read和0 fact side effects；embedded portable clean rebuild/full smoke strict manifest为`4910` files、0 missing/mismatch/unexpected，16个随包文件repo/portable SHA256一致。证据为`logs/architecture_spikes/runtime-confirmation-v1.json`、`logs/architecture_spikes/live-runtime-confirmation-v1.json`与`logs/architecture_spikes/runtime-confirmation-v1-packaged.json`。真实SSD/cross-host与M6 field-validation仍未完成。

## 2.38 P1 增量验证快照：Runtime Case Evidence Bundle Export v1

正式Codex-derived Runtime新增strict-empty `case_evidence_bundle_generate`，形成exact 18-domain-tool boundary，10-step budget不变。Tool复用既有`save_case_evidence_bundle()`生成追加式snapshot，成功只返回bounded metadata、existing `export.bundle.saved` Audit、empty Evidence refs和exact 3个ArtifactRefs（manifest JSON、manifest Markdown、ZIP）。Raw Evidence bytes不复制，只进入manifest metadata；Tool不写Evidence、Claim、Graph、Task、Command或confirmed fact。每个新ToolCall生成新snapshot，completed exact replay返回original；Runtime-only pre-write `48 MiB copied bytes / 1000 items / 8 MiB manifest bytes`越界或credential hygiene rejection为durable `FAILED`且无写入，post-write uncertainty为`outcome_unknown`且不自动重试。

验证：focused aggregate `217 passed, 1 warning`；backend full `1397 passed, 1 warning`；Runtime protocol/config/build contracts `109 passed`；portable helper/build contract `82 passed`；UI-state `105 passed`，frontend production build、compileall、docs governance与diff check通过。pinned与packaged deterministic probe均验证exact 18-tool wire schema、主Run 10 completed Steps、独立bundle Run、3 ArtifactRefs/hash、manifest-only Raw Evidence、ZIP exact members、Audit authority、completed replay与0 fact side effects；live MiniMax synthetic probe只调用bundle Tool一次。embedded portable clean rebuild/full smoke通过，`agent_chat_case_evidence_bundle_called/artifacts_exact/no_fact_side_effects/contract_valid=True`；strict manifest为`4911` files、0 missing/mismatch/unexpected，cases/config/ports/bytecode hygiene通过，15个随包改动文件repo/portable SHA256一致。证据为`logs/architecture_spikes/runtime-case-evidence-bundle-v1-preflight-3.json`、`logs/architecture_spikes/live-runtime-case-evidence-bundle-v1.json`与`logs/architecture_spikes/runtime-case-evidence-bundle-v1-packaged.json`。该结果是本机/live/portable evidence，不替代真实SSD/cross-host或M6 field-validation；bundle history由下方2.39独立切片推进，split/incremental bundle、Audit mirror reconciler与delivery approval仍未实现。

## 2.39 P1 增量验证快照：Case Evidence Bundle History Inspector v1

本切片新增read-only Case Evidence Bundle history list/download与Notebook inspector，不新增Runtime model-visible Tool；该切片完成时正式边界保持exact 18 tools与10-step budget。

已实现：

* 独立`backend/app/services/evidence_bundle_history.py`，strict bundle ID/direct-child/case-local path、8 MiB manifest bound、per-item degradation与relative-path-only response。
* `GET /api/cases/{case_id}/exports/bundles?limit=50`和`GET /api/cases/{case_id}/exports/bundles/{bundle_id}/download?artifact=manifest_json|manifest_md|zip`。
* unique `export.bundle.saved` Audit authority、download-time SHA256、cross-Case/path traversal/symlink/junction/reparse alias fail closed。
* Notebook自动load/refresh、export后refresh、manifest diagnostic preview及ready snapshot下载。
* Portable smoke contract已覆盖export discovery、manifest JSON/Markdown/ZIP download、ZIP SHA256、bounded relative paths和Audit/Graph/Task/Command/Evidence零副作用。

最终验证：history+smoke focused=`64 passed, 1 warning`；backend full=`1403 passed, 1 warning`；docs+smoke helper=`57 passed`；UI-state=`107 passed`；frontend production build、compileall、docs governance与diff check通过。首次full中既有Windows cancellation测试同步竞态已通过把pid marker移动到stdout flush之后修复，targeted连续5次及full rerun均pass。

Clean embedded portable build、Agent Runtime component/release verification与full smoke均pass；新增`evidence_bundle_history_*` markers全部通过，strict manifest=`4912` files、0 missing/mismatch/unexpected。Smoke后`cases`仅`.keep`、`config`仅`local.env.example`、8765/8766 listeners=0、bytecode/auth/private-key/exact MiniMax secret hits=0；10个随包changed source files repo/portable SHA256一致。真实SSD/cross-host、M6、split/incremental bundle、Audit reconciler、delivery approval与全系统handle-level streaming声明不变。

## 2.40 P1 增量验证快照：Case Findings Read Projection / Console Dossier v1（2026-08-02）

本切片完成当前 Case 的 Evidence-backed Findings closeout。`traceusb.case_findings.v1`
是 deterministic、read-only projection，只消费可重新验证的 durable Claim/Evidence/
ToolCall/Audit authority；semantic confirmed 与 Evidence-backed hypothesis 永久分层，
tamper、cross-Case、mixed-runtime 和 invalid authority 均 fail closed。Console 提供双语
Findings 案卷面板与 Evidence Artifact Viewer 入口；Mission 的
`verified_claim_count` 与 Findings confirmed count 统一来自 verified Claim adapter。
本切片不新增 Runtime Tool，exact Registry 保持 42，不调用 MiniMax、不执行 Command，
不写入 Case/Mission 领域状态，也不暴露原始命令输出或 Evidence bytes。

最终验证证据：clean embedded portable build exit=`0`
（`logs/progress/portable-closeout-build-20260802.txt`）；portable full smoke exit=`0`
（`logs/progress/portable-closeout-smoke-20260802.txt`），Findings contract/current-Case/
read-only、Mission/Notebook consistency 与 no-side-effect 全部通过；strict manifest=
`5050 / 0 missing / 0 mismatch / 0 unexpected`，负向 `.pyc` fixture 正确被拒绝后已清理。
正式 `TraceUSB.exe` 两轮启动/停止通过（`logs/progress/launcher-round1-20260802.txt`、
`logs/progress/launcher-round2-20260802.txt`），backend command 含 `python -B -m uvicorn`，
停止后 listener 与 packaged `.pyc` 均为 0。fresh adjacent backend=`139 passed / 1 warning`，
full=`2187 passed / 3 skipped / 1 warning`，frontend UI-state=`145 passed`，build 最大
chunk=`498237` bytes；双语 `zh-CN`/`en-US`、`1280x720`/`390x844` Browser QA 无横向
溢出且 console warning/error=`0/0`。上述证据仅支持 local/source/packaged synthetic
verified；真实 SSD / physical cross-host、Windows 10 Guest 新 Tool 实采、live
MiniMax/provider、code signing/public binary、authenticated operator/RBAC 与 Findings
大 Case 分页/性能上限仍未验证。

## 3. P0 能力矩阵

| P0 能力 | 主要 endpoint / artifact | 关键测试证据 | Portable smoke evidence key | 状态 |
|---|---|---|---|---|
| 本地 Web UI 与健康检查 | `GET /`, `GET /api/health` | `backend/tests/test_health.py`, `backend/tests/test_launcher.py` | `health_status=200`, `root_status=200`, `root_has_html=True` | verified |
| `TRACEUSB_HOME` 与 Active Case | `GET /api/settings`, `PUT /api/settings/active-case` | `backend/tests/test_runtime_settings.py`, `backend/tests/test_api_runtime_settings.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `settings_home_matches=True`, `settings_cases_root_matches=True`, `active_case_persisted=True` | verified |
| 便携目录与启动器 | `TraceUSB.exe`, `launcher/traceusb_launcher.py`, `README_PORTABLE.md` | `backend/tests/test_launcher.py`, `scripts/build_portable.ps1` | `runtime_python=...`, `settings_traceusb_home=...`, `root_status=200` | verified |
| Build Portable native stderr hardening | `scripts/build_portable.ps1`, `Invoke-CheckedCommand` | `backend/tests/test_launcher.py`, release checkpoint build evidence | `portable_build=pass`, build log contains Vite warning, build log does not contain `NativeCommandError` | verified |
| Package manifest 与 runtime guardrails | `scripts/verify_package_manifest.py`, `scripts/smoke_portable.py --require-embedded-runtime`, `scripts/build_portable.ps1 -RequireEmbeddedRuntime` | `backend/tests/test_package_manifest.py`, `backend/tests/test_smoke_portable_helpers.py`, `backend/tests/test_launcher.py` | `manifest_verified=True`, `runtime_kind=embedded`, `runtime_is_embedded=True`, `embedded_runtime=pass` | verified |
| P0 Release Evidence Checkpoint | `scripts/release_checkpoint.py`, `logs/release_checkpoints/20260629T112713Z/checkpoint.json`, `checkpoint.md` | `backend/tests/test_release_checkpoint.py`, generated checkpoint artifact | `checkpoint_conclusion=release_candidate`, `backend_tests=pass`, `portable_build=pass`, `portable_smoke=pass`, `relocation_smoke=pass`, `distribution_artifact=pass`, `media_verification=pass`, `embedded_runtime=pass`, `portable_hygiene=pass` | verified |
| Release Distribution Artifact | `scripts/package_release.ps1`, `dist/releases/TraceUSB-P0-20260629T104235Z/`, `scripts/release_checkpoint.py` | `backend/tests/test_launcher.py`, `backend/tests/test_release_checkpoint.py`, generated release package evidence | `release_package_status=pass`, `release_extract_smoke_status=pass`, `distribution_artifact=pass` | verified |
| Operator Handoff / Media Verification | `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`, `scripts/verify_release_on_media.ps1`, `logs/media-verification-20260629.txt` | `backend/tests/test_launcher.py`, simulated media verification evidence | `media_verify_status=pass`, `media_health_status=200`, `media_settings_home_matches=True` | verified |
| Portable relocation smoke | `scripts/smoke_relocation.ps1`, `scripts/smoke_portable.py --require-embedded-runtime --keep-case` | `backend/tests/test_launcher.py`, generated relocation smoke evidence | `relocation_smoke_status=pass`, `relocation_runtime_kind=embedded`, `relocation_source_path_residue_found=False` | verified |
| 内置 multi-hop 样例导入 | `POST /api/imports/scenarios/{scenario_id}/load` | `backend/tests/test_api_scenario_import.py`, `backend/tests/test_p0_scenario.py` | `scenario_status=200`, `scenario_evidence_count=13`, `scenario_graph_nodes=6`, `scenario_graph_edges=5` | verified |
| Complex synthetic scenario verification | `scripts/gen_scenario.py`, `scripts/verify_scenario.py`, `samples/scenarios/multi-hop-trace-002/` | `backend/tests/test_scenario_generator.py`, `backend/tests/test_scenario_verifier.py`, `backend/tests/test_api_scenario_import.py`, `backend/tests/test_nat_trace.py` | `verify_status=passed`, `nat_preview_match_count=2`, `nat_commit_blocker_committed=True` | verified |
| Evidence 导入与 IOC 提取 | `POST /api/imports/evidence`, `POST /api/imports/paste`, `POST /api/imports/iocs/promote` | `backend/tests/test_log_import.py`, `backend/tests/test_importers.py`, `backend/tests/test_evidence.py` | `log_import_status=200`, `log_import_sha256_len=64`, `log_import_ioc_ipv4_count=5` | verified |
| Evidence 哈希与路径记录 | Evidence records, `stored_abs_path`, `stored_rel_path`, `sha256` | `backend/tests/test_evidence.py`, `backend/tests/test_paths.py` | `log_import_stored_rel_path=cases/...`, `command_abs_paths_exist=True`, `command_rel_paths_under_cases=True` | verified |
| 案件级 Evidence 搜索工作台 | `GET /api/cases/{case_id}/evidence/search`, `frontend/src/pages/EvidenceSearch.tsx` | `backend/tests/test_evidence_search.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `evidence_search_status=200`, `evidence_search_has_raw_firewall_snippet=True`, `evidence_search_metadata_has_match=True`, `evidence_search_key_counts_stable=True` | verified |
| NAT Trace preview | `POST /api/cases/{case_id}/nat-trace` with `commit=false` | `backend/tests/test_nat_trace.py` | `nat_trace_status=200`, `nat_trace_match_count=1`, `nat_trace_committed=False` | verified |
| NAT Trace after generic import isolation | `POST /api/imports/evidence`, then `POST /api/cases/{case_id}/nat-trace` | `backend/tests/test_nat_trace.py`, `backend/tests/test_log_import.py` | `nat_trace_after_import_status=200`, `nat_trace_after_import_has_downstream_host=True` | verified |
| Vendor Field Mapping Profile v1 | `POST /api/cases/{case_id}/imports/mapping/preview`, `POST /api/cases/{case_id}/imports/mapping/apply` | `backend/tests/test_nat_schema.py`, `backend/tests/test_field_mapping.py`, `backend/tests/test_nat_trace.py`, portable smoke | `mapping_preview_status=200`, `mapping_apply_status=200`, `mapping_normalized_has_source_lineage=True`, `nat_trace_on_mapped_log_matches_expected=True` | verified |
| Minimal Field Mapping UI v1 | `GET /api/imports/mapping/schema`, `frontend/src/components/FieldMappingPanel.tsx`, `frontend/src/pages/LogImport.tsx` | `backend/tests/test_field_mapping.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, portable smoke | `mapping_schema_status=200`, `mapping_preview_status=200`, `mapping_apply_status=200`, `mapping_normalized_has_source_lineage=True` | verified |
| Case-Local Mapping Template v1 | `POST /api/cases/{case_id}/imports/mapping/templates`, `GET /templates`, `GET /templates/{template_id}`, `frontend/src/components/FieldMappingPanel.tsx` | `backend/tests/test_field_mapping.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, portable smoke | `mapping_template_save_status=200`, `mapping_template_list_has_saved=True`, `mapping_template_has_no_source_evidence=True`, `mapping_template_audit_present=True` | verified |
| Task 创建与阻塞恢复 | `POST /api/cases/{case_id}/tasks`, `POST /tasks/{task_id}/transition`, `PATCH /metadata` | `backend/tests/test_task_service.py`, `backend/tests/test_api_task_advancement.py` | `task_create_status=200`, `task_transition_status=200`, `scenario_waiting_customer_count=1` | verified |
| Case Status 聚合与 Task Board | `GET /api/cases/{case_id}/status` | `backend/tests/test_case_status.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `case_status_status=200`, `case_status_task_group_count=9`, `case_status_progress_note_has_evidence=True` | verified |
| MiniMax AI Recommendations | `POST /api/ai/recommendations` | `backend/tests/test_recommendations.py`, `backend/tests/test_minimax_client.py`, `backend/tests/test_api_p0.py` | `recommendations_status=200`, `recommendations_result_status=generated`, `recommendations_json_exists=True`, `recommendations_markdown_exists=True` | verified |
| AI Direct Command Agent Loop | `POST /api/ai/direct-command-loop` | `backend/tests/test_orchestrator.py` | `agent_loop_status=200`, `agent_loop_result_status=stopped`, `agent_loop_run_command_count=1`, `agent_loop_progress_note_has_evidence=True` | verified |
| 单条 Command 执行与 Evidence 落盘 | `POST /api/commands/run` | `backend/tests/test_command_executor.py`, `backend/tests/test_api_p0.py` | `command_status=200`, `command_exit_code=0`, `command_evidence_id=EV-...`, `command_abs_paths_exist=True` | verified |
| Windows Quick Triage | `POST /api/playbooks/windows-quick-triage/run` | `backend/tests/test_windows_quick_triage.py` | `quick_triage_status=200`, `quick_triage_result_status=completed`, `quick_triage_step_count=10`, `quick_triage_manifest_exists=True` | verified |
| Deterministic Triage Correlation | `POST /api/cases/{case_id}/triage-correlation` | `backend/tests/test_triage_correlation.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `triage_correlation_status=200`, `triage_correlation_committed=True`, `triage_correlation_edges_have_evidence=True` | verified |
| Evidence Traceability | `GET /api/cases/{case_id}/traceability/edges/{edge_id}`, `GET /traceability/evidence/{evidence_id}` | `backend/tests/test_traceability.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `traceability_status=200`, `traceability_supporting_evidence_complete=True`, `traceability_confirmed_fact_count=4` | verified |
| Deterministic Persistence Analysis | `POST /api/cases/{case_id}/persistence-analysis` | `backend/tests/test_persistence_analysis.py`, `backend/tests/test_persistence_parsers.py` | `persistence_commit_status=200`, `persistence_commit_committed=True`, `persistence_edges_have_evidence=True`, `persistence_heuristic_not_confirmed=True` | verified |
| Investigation Timeline | `GET /api/cases/{case_id}/timeline` | `backend/tests/test_timeline.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `timeline_status=200`, `timeline_sorted=True`, `timeline_has_persistence_commit=True`, `timeline_has_triage_correlation_commit=True` | verified |
| Event-Level Timeline Parser v1 | `POST /api/cases/{case_id}/events/parse`, `GET /api/cases/{case_id}/timeline` | `backend/tests/test_windows_event_parser.py`, `backend/tests/test_timeline.py`, portable smoke | `event_parse_status=200`, `timeline_has_event_level_entry=True`, `timeline_event_time_distinct_from_record_time=True`, `event_entry_has_evidence_id=True` | verified |
| Native EVTX Parser v1 | `POST /api/cases/{case_id}/events/parse-evtx`, `GET /api/cases/{case_id}/timeline` | `backend/tests/test_windows_event_parser.py`, `backend/tests/test_log_import.py`, portable smoke | `evtx_parse_status=200`, `evtx_conversion_status=converted`, `evtx_converted_artifact_exists=True`, `evtx_parse_artifact_exists=True`, `evtx_event_has_evidence_id=True` | verified |
| Deterministic Progress Note artifact | `POST /api/cases/{case_id}/reports/progress-note` | `backend/tests/test_reports.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `progress_artifact_status=200`, `progress_artifact_exists=True`, `case_status_progress_note_has_evidence=True` | verified |
| Deterministic Final Report Draft | `POST /api/cases/{case_id}/reports/final-draft` | `backend/tests/test_reports.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `final_draft_status=200`, `final_draft_exists=True`, `final_draft_confirmed_has_evidence=True`, `final_draft_finance_updater_not_confirmed=True` | verified |
| DOCX Final Report Export v1 | `POST /api/cases/{case_id}/reports/final-draft/docx` | `backend/tests/test_report_docx.py`, `backend/tests/test_smoke_portable_helpers.py`, portable smoke | `final_draft_docx_status=200`, `final_draft_docx_exists=True`, `final_draft_docx_has_required_ooxml=True`, `final_draft_docx_has_evidence_reference=True` | verified |
| PDF Final Report Export v1 | `POST /api/cases/{case_id}/reports/final-draft/pdf` | `backend/tests/test_report_pdf.py`, `backend/tests/test_smoke_portable_helpers.py`, portable smoke | `final_draft_pdf_status=200`, `final_draft_pdf_exists=True`, `final_draft_pdf_has_pdf_magic=True`, `final_draft_pdf_has_evidence_reference=True` | verified |
| Audit Log JSON / Markdown export | `POST /api/cases/{case_id}/exports/audit-log` | `backend/tests/test_exports.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `audit_export_status=200`, `audit_export_json_exists=True`, `audit_export_md_exists=True`, `audit_export_json_excludes_self=True` | verified |
| Case Read APIs | `GET /api/cases`, `GET /api/cases/{case_id}`, `GET /graph`, `GET /evidence`, `GET /tasks`, `GET /commands`, `GET /audit` | `backend/tests/test_api_case_read.py` | `case_read_status=200`, `graph_read_status=200`, `evidence_read_status=200`, `tasks_read_status=200`, `commands_read_status=200`, `audit_read_status=200` | verified |
| 不默认脱敏原始 Evidence / Command 输出 | Evidence import, Command execution, report artifacts | `backend/tests/test_log_import.py`, `backend/tests/test_command_executor.py`, `docs/design/16_CONFIRMED_DECISIONS.md` | `log_import_raw_preview_format=csv`, `command_stdout_rel_path=cases/...`, `final_draft_exists=True` | verified |
| MiniMax API Key 不泄露 | Settings only reports configured status; portable package only includes `local.env.example` | `backend/tests/test_minimax_client.py`, `backend/tests/test_api_runtime_settings.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `settings_minimax_configured=True`; hygiene check: portable `config` only has `local.env.example` | verified |

### 3.1 P1 增量能力矩阵

| P1 能力 | 主要 endpoint / artifact | 关键测试证据 | Portable smoke evidence key | 状态 |
|---|---|---|---|---|
| Built-in Generic Mapping Template v1 | `GET /api/imports/mapping/builtin-templates`, `templates/mapping/builtin/*.json`, `frontend/src/components/FieldMappingPanel.tsx` | `backend/tests/test_builtin_mapping_templates.py`, `backend/tests/test_field_mapping.py`, `backend/tests/test_launcher.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable smoke | `builtin_mapping_template_status=200`, `builtin_mapping_template_count=3`, `builtin_mapping_template_verified_vendor_false=True`, `builtin_mapping_template_prefill_requires_manual_apply=True` | portable smoke verified; included in P1 delta checkpoint |
| Browser File Upload Import v1 | `POST /api/imports/upload`, `backend/app/services/upload_import.py`, `frontend/src/pages/LogImport.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_log_import.py`, `backend/tests/test_launcher.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `upload_import_status=200`, `upload_evidence_id_present=True`, `upload_sha256_len=64`, `upload_stored_rel_under_cases=True`, `upload_source_rel_under_imports=True`, `upload_ioc_summary_present=True`, `upload_raw_preview_present=True`, `upload_audit_present=True` | portable smoke verified; included in P1 delta checkpoint |
| ZIP Bundle Import v1 | `POST /api/imports/upload-bundle`, `backend/app/services/bundle_import.py`, `frontend/src/pages/LogImport.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_log_import.py`, `backend/tests/test_launcher.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `bundle_import_status=200`, `bundle_imported_count=2`, `bundle_skipped_count=1`, `bundle_manifest_exists=True`, `bundle_manifest_rel_under_imports=True`, `bundle_evidence_ids_present=True`, `bundle_evidence_under_case=True`, `bundle_audit_present=True`, `bundle_no_graph_task_side_effect=True` | portable smoke verified; included in P1 delta checkpoint |
| Header Auto Detection / Mapping Preview Assist v1 | `POST /api/cases/{case_id}/imports/mapping/suggest`, `backend/app/services/mapping_suggest.py`, `backend/app/services/mapping_header_aliases.py`, `frontend/src/components/FieldMappingPanel.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_mapping_suggest.py`, `backend/tests/test_field_mapping.py`, `backend/tests/test_builtin_mapping_templates.py`, `backend/tests/test_launcher.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `mapping_suggest_status=200`, `mapping_suggest_has_source_type=True`, `mapping_suggest_confidence_present=True`, `mapping_suggest_column_map_present=True`, `mapping_suggest_no_side_effect=True`, `mapping_suggest_non_vendor_warning=True`, `mapping_suggest_preview_apply_gate=True` | portable smoke verified; included in P1 delta checkpoint |
| Scenario Validation Workbench v1 | `GET /api/imports/scenarios/{scenario_id}`, `POST /api/imports/scenarios/{scenario_id}/verify`, `backend/app/services/scenario_metadata.py`, `backend/app/services/scenario_verify.py`, `frontend/src/pages/ScenarioImport.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_scenario_verifier.py`, `backend/tests/test_api_scenario_import.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `scenario_detail_status=200`, `scenario_detail_expected_ambiguous_blocker=True`, `scenario_verify_result=passed`, `scenario_verify_match_count=2`, `scenario_verify_cleanup_completed=True`, `scenario_verify_no_active_case_pollution=True` | portable smoke verified; after P1 delta checkpoint |
| AI Direct Command Context / Review Workbench v1 | `POST /api/ai/direct-command-loop`, `GET /api/cases/{case_id}/ai/contexts`, `GET /api/cases/{case_id}/ai/contexts/{context_id}`, `cases/<case_id>/ai/context/AICTX-*.json`, `frontend/src/pages/CommandCenter.tsx` | `backend/tests/test_ai_context.py`, `backend/tests/test_orchestrator.py`, `backend/tests/test_api_p0.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable smoke | `ai_context_packet_exists=True`, `ai_context_rel_under_cases=True`, `ai_context_sha256_len=64`, `ai_context_audit_present=True`, `ai_context_reason_advisory=True`, `ai_context_list_status=200`, `ai_context_read_status=200`, `ai_context_no_graph_task_side_effect=True` | portable smoke verified; checkpoint `p1_ai_context_verified` |
| Investigation Notebook v1 | `GET /api/cases/{case_id}/notebook`, `backend/app/services/notebook.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_notebook.py`, `backend/tests/test_ai_context.py`, `backend/tests/test_api_p0.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `notebook_status=200`, `notebook_has_recent_ai_context=True`, `notebook_task_draft_requires_explicit_create=True`, `notebook_advisory_not_confirmed=True`, `notebook_no_side_effect_on_read=True` | portable smoke verified; checkpoint `p1_investigation_notebook_verified` |
| Investigation Workflow Guidance v1 | `GET /api/cases/{case_id}/notebook` 的 `workflow_guidance`, `backend/app/services/notebook.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_notebook.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, relocation smoke, release distribution artifact, media verification | `notebook_workflow_guidance_present=True`, `notebook_workflow_guidance_has_next_action=True`, `notebook_workflow_guidance_advisory_not_confirmed=True`, `notebook_workflow_guidance_requires_explicit_action=True` | release checkpoint `release_candidate` |
| Operator Workflow Checklist v1 | `GET /api/cases/{case_id}/notebook` 的 `operator_checklist`, `backend/app/services/notebook.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_notebook.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, relocation smoke, release distribution artifact, media verification | `notebook_operator_checklist_present=True`, `notebook_operator_checklist_has_manual_readiness=True`, `notebook_operator_checklist_has_evidence_intake=True`, `notebook_operator_checklist_advisory_not_confirmed=True`, `notebook_no_side_effect_on_read=True` | release checkpoint `release_candidate` |
| Operator Checklist Navigation Hints v1 | `operator_checklist.stages[].target_section`, `target_label`, `target_panel`, `frontend/src/components/AppLayout.tsx`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_notebook.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `notebook_operator_checklist_has_navigation_hints=True` | focused verification passed; not yet release checkpointed |
| Artifact / Command Output Viewer v1 | `GET /api/cases/{case_id}/artifacts/view`, `backend/app/services/artifact_view.py`, `frontend/src/components/ArtifactViewerDrawer.tsx`, `frontend/src/components/CommandOutput.tsx`, `frontend/src/pages/CommandCenter.tsx`, `frontend/src/pages/EvidenceSearch.tsx`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_artifact_view.py`, `backend/tests/test_api_case_read.py`, `backend/tests/test_api_p0.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `artifact_view_status=200`, `artifact_view_command_stdout_readable=True`, `artifact_view_command_stderr_readable=True`, `artifact_view_command_evidence_readable=True`, `artifact_view_evidence_readable=True`, `artifact_view_bounded_offset_works=True`, `artifact_view_path_traversal_rejected=True`, `artifact_view_binary_returns_metadata=True`, `artifact_view_no_side_effect=True` | portable smoke verified; checkpoint `p1_artifact_viewer_verified` |
| Customer Request / Interview Pack v1 | `POST /api/cases/{case_id}/reports/request-pack`, `backend/app/services/request_pack.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_request_pack.py`, `backend/tests/test_reports.py`, `backend/tests/test_api_p0.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `request_pack_status=200`, `request_pack_md_exists=True`, `request_pack_json_exists=True`, `request_pack_has_blocker_item=True`, `request_pack_items_have_source_ref=True`, `request_pack_audit_present=True`, `request_pack_no_llm_call=True`, `request_pack_advisory_not_confirmed=True`, `request_pack_no_graph_task_side_effect=True` | portable smoke verified; checkpoint `p1_customer_request_pack_verified` |
| Customer Reply Import / Blocker Recovery v1 | `POST /api/cases/{case_id}/blocker-recovery/link`, `backend/app/services/blocker_recovery.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_blocker_recovery.py`, `backend/tests/test_request_pack.py`, `backend/tests/test_api_task_advancement.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `reply_import_status=200`, `reply_evidence_id_present=True`, `blocker_link_status=200`, `blocker_link_artifact_exists=True`, `blocker_recovery_resume_then_blocker_cleared=True`, `reply_not_auto_resumed=True`, `reply_advisory_not_confirmed=True`, `blocker_link_no_graph_command_side_effect=True` | portable smoke verified; checkpoint `p1_blocker_recovery_verified` |
| Web Log Analysis v1 | `POST /api/cases/{case_id}/web-log-analysis`, `backend/app/services/web_log_analysis.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_web_log_analysis.py`, `backend/tests/test_timeline.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `web_log_analysis_preview_status=200`, `web_log_analysis_commit_status=200`, `web_log_suspicious_uri_flagged=True`, `auth_failure_burst_flagged=True`, `web_auth_correlation_present=True`, `web_event_in_timeline=True`, `web_event_has_evidence_id=True`, `web_log_no_confirmed_fact=True`, `web_log_analysis_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `p1_web_log_analysis_verified` |
| Case Evidence Bundle Export v1 | `POST /api/cases/{case_id}/exports/bundle`, `backend/app/services/evidence_bundle.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_evidence_bundle.py`, `backend/tests/test_exports.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `evidence_bundle_status=200`, `evidence_bundle_manifest_json_exists=True`, `evidence_bundle_manifest_md_exists=True`, `evidence_bundle_zip_exists=True`, `evidence_bundle_zip_sha256_len=64`, `evidence_bundle_contains_final_report=True`, `evidence_bundle_contains_audit_export=True`, `evidence_bundle_contains_derived_artifact=True`, `evidence_bundle_manifest_only_raw_evidence=True`, `evidence_bundle_no_credential_leak=True`, `evidence_bundle_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `p1_case_evidence_bundle_verified` |
| Local RAG / Evidence Pack Context Retrieval v1 | `POST /api/cases/{case_id}/evidence-pack/retrieve`, optional `use_evidence_pack` / `evidence_pack_query` on AI Recommendations and Direct Command, `frontend/src/pages/InvestigationNotebook.tsx` | `backend/tests/test_evidence_pack.py`, `backend/tests/test_recommendations.py`, `backend/tests/test_orchestrator.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke | `evidence_pack_retrieve_status=200`, `evidence_pack_has_evidence_ref=True`, `evidence_pack_bounded=True`, `evidence_pack_no_credential_leak=True`, `evidence_pack_advisory_not_confirmed=True`, `evidence_pack_deterministic=True`, `evidence_pack_no_side_effect=True`, `evidence_pack_ai_recommendations_injected=True`, `evidence_pack_direct_command_injected=True` | portable smoke verified; checkpoint `p1_evidence_pack_retrieval_verified` |
| Investigation Review Export v1 | `POST /api/cases/{case_id}/reports/review`, `backend/app/services/investigation_review.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_investigation_review.py`, `backend/tests/test_reports.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, checkpoint `p1_investigation_review_verified` | `investigation_review_status=200`, `investigation_review_json_exists=True`, `investigation_review_md_exists=True`, `investigation_review_has_graph_path=True`, `investigation_review_has_timeline=True`, `investigation_review_confirmed_hypothesis_separated=True`, `investigation_review_items_have_evidence_id=True`, `investigation_review_no_image_render=True`, `investigation_review_no_credential_leak=True`, `investigation_review_advisory_not_confirmed=True` | portable smoke verified; checkpoint `p1_investigation_review_verified` |
| Linux Quick Triage Analysis v1 | `POST /api/cases/{case_id}/linux-triage-analysis`, `backend/app/services/linux_triage_analysis.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py`, `GET /api/cases/{case_id}/timeline?source_types=linux_event` | `backend/tests/test_linux_triage_analysis.py`, `backend/tests/test_timeline.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, checkpoint `p1_linux_triage_analysis_verified` | `linux_triage_preview_status=200`, `linux_triage_commit_status=200`, `linux_suspicious_process_flagged=True`, `linux_suspicious_network_flagged=True`, `linux_persistence_flagged=True`, `linux_auth_failure_burst_flagged=True`, `linux_event_in_timeline=True`, `linux_event_has_evidence_id=True`, `linux_triage_no_confirmed_fact=True`, `linux_triage_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `p1_linux_triage_analysis_verified` |
| Complex Synthetic Lab Pack v1 | `samples/scenarios/multi-hop-trace-003/`, `scripts/gen_scenario.py`, `POST /api/imports/scenarios/multi-hop-trace-003/verify`, `backend/app/services/scenario_verify.py`, `frontend/src/pages/ScenarioImport.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_scenario_generator.py`, `backend/tests/test_scenario_verifier.py`, `backend/tests/test_api_scenario_import.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, checkpoint `p1_complex_synthetic_lab_verified` | `trace003_verify_result=passed`, `trace003_required_source_types_present=True`, `trace003_nat_ambiguity_blocker=True`, `trace003_web_hypothesis_not_confirmed=True`, `trace003_linux_hypothesis_not_confirmed=True`, `trace003_web_event_in_timeline=True`, `trace003_linux_event_in_timeline=True`, `trace003_no_confirmed_compromise=True`, `trace003_no_active_case_pollution=True` | portable smoke verified; checkpoint `p1_complex_synthetic_lab_verified` |
| Rich Field Mapping Wizard v1 | `POST /api/cases/{case_id}/imports/mapping/preview`, `POST /api/cases/{case_id}/imports/mapping/apply`, case-local Mapping Templates, `frontend/src/components/FieldMappingPanel.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_field_mapping.py`, `backend/tests/test_nat_trace.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, checkpoint `p1_rich_field_mapping_wizard_verified` | `mapping_wizard_transform_preview_status=200`, `mapping_wizard_regex_extract_works=True`, `mapping_wizard_split_part_works=True`, `mapping_wizard_merge_works=True`, `mapping_wizard_value_map_works=True`, `mapping_wizard_transforms_in_profile=True`, `mapping_wizard_transforms_in_audit=True`, `mapping_wizard_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `p1_rich_field_mapping_wizard_verified` |
| Advanced Report Template / Polish v1 | `POST /api/cases/{case_id}/reports/final-draft?variant=full|brief`, DOCX / PDF variant exports, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_reports.py`, `backend/tests/test_report_docx.py`, `backend/tests/test_report_pdf.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, relocation smoke, release distribution artifact, media verification, checkpoint `release_candidate` | `report_polish_full_status=200`, `report_polish_brief_status=200`, `report_polish_variant_brief=True`, `report_polish_confirmed_evidence_gated=True`, `report_polish_no_image_render=True`, `report_polish_no_llm_call=True`, `report_polish_no_credential_leak=True` | portable smoke verified; checkpoint `release_candidate` |
| Case Archive Export / Restore v1 | `POST /api/cases/{case_id}/archive`, `POST /api/case-archives/restore`, `backend/app/services/case_archive.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `frontend/src/pages/Settings.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_case_archive.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, relocation smoke, release distribution artifact, media verification, checkpoint `release_candidate` | `case_archive_export_status=200`, `case_archive_conflict_status=409`, `case_restore_status=200`, `case_restore_paths_recomputed=True`, `case_restore_evidence_chain_intact=True`, `case_archive_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `release_candidate` |
| Case Archive List / Download Management v1 | `GET /api/cases/{case_id}/archives`, `GET /api/cases/{case_id}/archives/{archive_id}/download`, `backend/app/services/case_archive.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_case_archive.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable build, embedded portable smoke, P1 full release checkpoint | `case_archive_list_status=200`, `case_archive_list_has_entry=True`, `case_archive_list_zip_sha256_matches_export=True`, `case_archive_list_manifest_readable=True`, `case_archive_list_no_side_effect=True`, `case_archive_list_path_bounded=True` | portable smoke verified; included in P1 full release checkpoint |
| Release Handoff UX / First-Run Validation v1 | `GET /api/system/readiness`, `backend/app/services/readiness.py`, `frontend/src/pages/Settings.tsx`, `launcher/traceusb_launcher.py`, `scripts/smoke_portable.py` | `backend/tests/test_readiness.py`, `backend/tests/test_smoke_portable_helpers.py`, `backend/tests/test_launcher.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable build, embedded portable smoke, P1 full release checkpoint | `readiness_status=200`, `readiness_runtime_is_embedded=True`, `readiness_manifest_verified=True`, `readiness_operator_guidance_present=True`, `readiness_operator_guidance_has_handoff=True`, `readiness_no_key_leak=True`, `readiness_no_side_effect=True`, `manifest_unexpected_count=0` | portable smoke verified; operator guidance focused verified after checkpoint |
| Release Media Verifier Final Provenance Check v1 | `scripts/verify_release_on_media.ps1`, `dist/releases/TraceUSB-P0-20260703T055510Z/release_final_provenance.json`, `logs/media-verification-p1-full-provenance-20260703T063500Z.txt` | `backend/tests/test_launcher.py`, simulated media verification evidence | `media_final_provenance_status=pass`, `media_final_provenance_final_conclusion=release_candidate`, `media_final_provenance_archive_sha256_matches=True`, `media_health_status=200` | simulated media verification passed; real SSD / cross-host evidence still pending |
| Codex CLI-derived Runtime Spike Task 8 | `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`, `runtime/agent/codex-source.lock.json`, `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt` | Task 8 focused `219 passed, 1 warning`; backend full `1206 passed, 1 warning`; pinned source audit; strict sidecar verifier; fresh ZIP SHA256; docs governance | architecture evidence only; Task 7 real launcher 12/12 markers | GO for separate production migration design; production path not migrated |
| Runtime staged attachment Import v1 | `POST/GET /api/agent/attachments`, `staged_attachment_list`, `evidence_import_staged`, `backend/app/services/staged_attachments.py`, `backend/app/services/runtime_attachments.py`, `frontend/src/pages/AIInvestigationConsole.tsx` | attachment focused、contracts aggregate、backend full、frontend UI-state/build、pinned/live/packaged probes、embedded portable smoke | `staged_attachment_status=200`, `staged_attachment_list_status=200`, `staged_attachment_id_present=True`, `staged_attachment_api_contract_valid=True` | local/portable verified; real SSD/cross-host still pending |
| Runtime Task lifecycle transition v1 | `task_transition`, `backend/app/services/runtime_tasks.py`, `backend/app/services/investigation_tools.py`, `scripts/probe_live_runtime_task_lifecycle.py` | focused/full backend、pinned/live/packaged probes、embedded portable rebuild/smoke | exact 13-tool manifest; live create→start→completed; Evidence/Audit linkage valid | local/portable verified; real SSD/cross-host still pending |
| Runtime Graph hypothesis commit v1 | `graph_hypothesis_commit`, `backend/app/services/runtime_graph.py`, `scripts/probe_live_runtime_graph_hypothesis.py` | focused/full backend、UI、pinned/live/packaged probes、embedded portable rebuild/smoke | exact 14-tool manifest; current-Run Evidence-backed hypothesis; Graph/Audit refs valid | local/portable verified; real SSD/cross-host still pending |
| Advisory Graph invalidation reconciliation v1 | `reconcile_case_runtime_graph`, `backend/app/services/runtime_graph_reconciliation.py`, sync/async Runtime post-turn callback | authority/state tamper、orphan/shared Evidence、cross-Case、collision、mirror repair、replay/concurrency 与 callback focused/full backend | invalid advisory projection removed with deterministic Audit; ambiguous ownership preserved fail closed; no auto-reproject | focused `39 passed`; backend full `1357 passed, 1 warning`; UI `104 passed`; embedded portable rebuild/smoke pass；真实 SSD/cross-host unchanged |
| Runtime staged attachment batch Import v1 | `evidence_import_staged_batch`, `backend/app/services/runtime_attachments.py`, `scripts/probe_live_runtime_staged_batch_import.py` | focused/contracts、backend full、UI/build、pinned/live/packaged probes、embedded portable rebuild/smoke | exact 15-tool manifest；list→2-item batch；Evidence/Audit refs valid；unknown exact replay no retry | local/live/portable verified; real SSD/cross-host still pending |
| Runtime conversational confirmation v1 | `confirmation_request`, `confirmation_status_read`, `GET/POST /api/agent/confirmations...`, `backend/app/services/runtime_confirmations.py`, `frontend/src/pages/AIInvestigationConsole.tsx` | focused/full backend、write-lock authority revalidation、UI/build/static、pinned/live/packaged probes、embedded portable rebuild/smoke | exact 17-tool manifest；request barrier/replay；operator resolve；new-Run status read；0 fact side effects | local/live/portable verified；real SSD/cross-host still pending |
| Runtime Case Evidence Bundle Export v1 | `case_evidence_bundle_generate`, `backend/app/services/evidence_bundle.py`, `backend/app/services/investigation_tools.py`, `scripts/probe_live_runtime_case_evidence_bundle.py` | focused/full backend、UI/build/static、pinned/live/packaged probes、embedded portable rebuild/smoke | exact 18-tool manifest；`agent_chat_case_evidence_bundle_called=True`；exact 3 ArtifactRefs/hash；manifest-only Raw Evidence；0 fact side effects | local/live/portable verified；real SSD/cross-host still pending |
| Case Evidence Bundle History Inspector v1 | `GET .../exports/bundles`, `GET .../download`, `backend/app/services/evidence_bundle_history.py`, `frontend/src/pages/InvestigationNotebook.tsx` | service/API/path/tamper/no-side-effect tests、backend full、UI/build、embedded portable build/full smoke/strict hash | `evidence_bundle_history_status=200`；ready/download/hash/path/no-side-effect all true | local/portable verified；real SSD/cross-host still pending |
| Runtime NAT Trace Analyze Tool v1 | `nat_trace_analyze`, `backend/app/services/nat_trace.py`, `backend/app/services/investigation_tools.py`, `scripts/smoke_portable.py` | scoped Evidence Gate/tamper/secret/replay/no-side-effect tests、backend full、UI/build、clean embedded portable full smoke | exact 19-tool manifest；packaged analyzer status/match/expected host/no raw rows/read-only all true；strict `4917/0/0/0` | local/portable verified；real SSD/cross-host still pending |
| Runtime Triage Correlation Analyze Tool v1 | `triage_correlation_analyze`, `backend/app/services/triage_correlation.py`, `backend/app/services/investigation_tools.py`, `scripts/smoke_portable.py` | scoped Evidence Gate/tamper/source/secret/replay/no-side-effect tests、backend full、UI/build、clean embedded portable full smoke | exact 20-tool manifest；packaged expected process/no raw/no Graph/read-only all true；strict`4918/0/0/0` | local/portable verified；real SSD/cross-host pending |
| Runtime PCAP Analyze Tool v1 | `packet_capture`, `backend/app/services/pcap_analysis.py`, `pcap_analyze`, `docs/design/34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md` | runtime-generated synthetic classic PCAP/PCAPNG、Evidence Gate/tamper/source/secret/replay/no-payload/no-side-effect、backend full、frontend UI/build、clean embedded portable full smoke | exact 21-tool manifest；parser focused=`21 passed`、backend full=`1497 passed, 1 warning`、UI-state=`108 passed`；packaged expected hit+Coverage no-hit/no raw payload/read-only；strict`4942/0/0/0` | local/portable verified；真实客户PCAP与real SSD/cross-host pending |
| Runtime Web Log Analyze Tool v1 | `web_log_analyze`, `backend/app/services/web_log_analysis.py`, `docs/design/35_RUNTIME_WEB_LOG_ANALYZE_TOOL_V1.md` | explicit scope/year/bounds、Evidence Gate/tamper/source/secret/replay/no-raw/no-side-effect、backend full、frontend UI/build、clean embedded portable full smoke | exact 22-tool manifest；focused=`257 passed, 1 warning`、backend full=`1505 passed, 1 warning`、UI-state=`108 passed`；packaged URI/auth/correlation/anchors/no-raw/read-only all true；strict`4943/0/0/0` | local/portable verified；真实客户日志与real SSD/cross-host pending |
| Runtime Linux Quick Triage Analyze Tool v1 | `linux_triage_analyze`, `backend/app/services/bounded_text.py`, `backend/app/services/linux_triage_analysis.py`, `docs/design/36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md` | explicit scope/year/shared bounds、Evidence Gate/tamper/source/secret/replay/no-raw/no-side-effect、backend full、frontend UI/build、clean embedded portable full smoke | exact 23-tool manifest；focused=`270 passed, 1 warning`、backend full=`1512 passed, 1 warning`、UI-state=`108 passed`；packaged process/network/persistence/auth/hypothesis/anchors/no-raw/read-only all true；strict`4945/0/0/0` | local/portable verified；真实客户Linux日志与real SSD/cross-host pending |
| Runtime Persistence Analyze Tool v1 | `persistence_analyze`, `backend/app/services/persistence_analysis.py`, `backend/app/services/investigation_tools.py`, `docs/design/37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md` | explicit canonical scope/hints/shared bounds、Evidence Gate/tamper/source/secret/replay/no-raw/no-full-task-location/no-Graph-or-Command-authority/no-side-effect、backend full、frontend UI/build、clean embedded portable full smoke | exact 24-tool manifest；focused=`270 passed, 1 warning`、backend full=`1520 passed, 1 warning`、UI-state=`108 passed`；packaged IOC/process/hypothesis/anchors/no-raw/no-Graph/no-Command/read-only all true；strict`4946/0/0/0` | local/portable verified；真实客户Evidence与real SSD/cross-host pending |
| Runtime Windows Event Analyze Tool v5 | `windows_event_analyze`, `backend/app/services/windows_events.py`, `backend/app/services/investigation_tools.py`, `docs/design/38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md`, `docs/design/115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md` | 保持v1 Evidence/replay/no-raw/read-only、v2 closed authentication、v3 status semantic与v4 failure-burst；v5只在Runtime-revalidated exact computer/source IP/user context中关联strict failure-before-success 300秒/minimum 3并生成32/16 bounded advisory candidate，忽略service transition authority | exact 42-tool Registry中仍为第25个；service/Runtime/MCP/portable focused已通过，current broad/package evidence见本页最新v5状态节 | current source synthetic verified；candidate不等于session、password guessing success、credential compromise、account takeover、恶意性或归因；本Tool仍不直接接受native EVTX，真实客户Event/EVTX、duplicate export dedup、LogonId/session reconstruction与physical cross-host pending |
| Customer-authorized MiniMax Evidence Egress v1 | `evidence_excerpt_share`, `backend/app/services/cloud_evidence_egress.py`, `backend/app/services/codex_minimax_gateway.py`, `docs/design/39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md` | case-local authorization、closed category/TTL/quota、exact Run/ToolCall/Evidence/hash/range、one-shot provider substitution、sent/outcome_unknown、no-raw durable surfaces、API/UI inspector、secret/revoke/replay/Audit uncertainty | exact 26-tool manifest；backend full=`1611 passed, 1 warning`、UI-state=`113 passed`、build pass；packaged synthetic probe all true；prototype portable smoke pass；strict`4953/0/0/0` | local/packaged synthetic verified；真实客户Evidence、live provider、authenticated operator、DLP/provider retention/cross-host pending |
| Runtime Final Report Export v1 | `final_report_export`, `backend/app/services/investigation_tools.py`, `docs/design/40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md` | strict `full|brief` + `docx|pdf`、existing report writer/Audit、exact one ArtifactRef、verified Claim adapter、completed replay、post-write outcome_unknown、no new Evidence/Claim/Graph/Task/Command | exact 27-tool manifest；focused=`285 passed, 1 warning`、backend full=`1615 passed, 1 warning`、UI-state=`113 passed`、build pass；pinned Runtime bridge、source/packaged report probes、egress regression与prototype full smoke pass；strict`4955/0/0/0` | local/packaged synthetic verified；真实客户报告、approval/signature/custom template/RBAC/cross-host未验证 |
| Runtime Evidence Timeline Read v1 | `timeline_read`, `backend/app/services/runtime_timeline.py`, `backend/app/services/investigation_tools.py`, `docs/design/41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md` | 1–20 explicit Evidence、integrity Gate、source/time/order/limit、inclusive window、bounded event projection、Coverage、secret/path/raw boundary、completed replay、no domain side effect | exact 28-tool manifest；focused=`250 passed, 1 warning`；backend full=`1622 passed, 1 warning`、UI=`113 passed`、build与fresh pinned Runtime pass；source/packaged Timeline、report、egress probes与prototype full smoke pass；strict`4958/0/0/0` | local/packaged synthetic verified；真实客户Evidence与cross-host未验证 |
| Runtime Evidence Traceability Read v1 | `traceability_read`, `backend/app/services/runtime_traceability.py`, `backend/app/services/investigation_tools.py`, `docs/design/42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md` | 1–10 explicit Evidence authority、integrity Gate、bounded Graph/Command/Task/Audit linkage、per-relation Coverage、no absolute/raw/Command/Audit-details/Graph-properties、completed replay、no domain side effect | exact 29-tool manifest；focused=`291 passed, 1 warning`；backend full=`1627 passed, 1 warning`、UI=`113 passed`、build与fresh pinned Runtime pass；source/packaged Traceability/Timeline/report/egress probes与prototype full smoke pass；strict`4961/0/0/0` | local/packaged synthetic verified；真实客户Evidence、RBAC与cross-host未验证 |
| Agent Run History v1 | `GET /api/agent/runs`, `list_runtime_runs_read_only`, `AIInvestigationConsole.tsx`, `docs/design/43_AGENT_RUN_HISTORY_V1.md` | current-Case Codex Runtime-only、1–50 bound、read-only DB、deterministic order、strict terminal artifact/hash mapper、invalid degraded、active/terminal UI recovery、cross-Case hint rejection、recent-3 bounded context、no domain side effect | expanded focused=`137 passed, 1 warning`；backend full=`1632 passed, 1 warning`、UI=`113 passed`、build pass；clean embedded portable history schema/current Run/terminal result/secret/no-side-effect keys与full smoke pass；strict`4962/0/0/0` | local/packaged synthetic verified；真实客户调查、physical cross-host与authenticated operator未验证 |
| Runtime Native EVTX Parse Tool v5 | `windows_evtx_parse`, `backend/app/services/evtx_events.py`, `backend/app/services/investigation_tools.py`, `scripts/probe_windows_evtx_runtime_portable.py`, `docs/design/44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md`, `docs/design/115_WINDOWS_AUTHENTICATION_FAILURE_THEN_SUCCESS_CANDIDATES_V5.md` | 保持v1 current-Case `.evtx` authority/two artifacts/two Audits/replay/unknown、v2 fixed converter、v3 status semantic与v4 burst；nested v4 projection由Runtime根据最多64个revalidated 4625/4624 observations独立重算strict same-context transition，service candidate/ID/count/context/time/Evidence/verdict不可信 | exact 42-tool Registry中仍为第30个；dedicated probe已升级v5 marker，current broad/package evidence见本页最新v5状态节 | current source synthetic verified；本机Security EVTX export不可用，真实客户Security EVTX、cross-platform parser、LogonId/session reconstruction、RBAC、code signing与physical cross-host未验证 |
| Runtime Windows Persistence Structured Collection v1 | `windows_persistence_collect`, `backend/app/services/windows_persistence_collection.py`, `backend/app/services/windows_persistence_collection_profile.py`, `scripts/probe_windows_persistence_collection_runtime_portable.py`, `docs/design/59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md` | strict empty input、fixed Scheduled Tasks/Startup/Run key/WMI collectors、exact四条Command/Evidence/Audit、canonical Evidence/manifest、5A AUTO_COLLECT、partial/failed/unknown、adoption/replay、tamper/fault/cancel、WMI analyzer、bounded no-raw/no-fact Console | exact 38-tool manifest；changed-surface focused=`446 passed, 1 warning`；backend full=`1894 passed / 3 skipped / 1 warning`、UI=`135 passed`、build、source/package dedicated probe、11个packaged regressions、Agent Runtime、portable full smoke与strict`5018/0/0/0`；双语双视口Browser QA | Windows 11 local/packaged verified；Windows 10 Guest新Tool实采、真实客户主机、physical cross-host、RBAC/code signing未验证 |
| Runtime Windows Authenticode Analyze v1 | `windows_authenticode_analyze`, `backend/app/services/windows_authenticode_analysis.py`, `backend/app/services/windows_authenticode_profile.py`, `scripts/probe_windows_authenticode_runtime_portable.py`, `docs/design/60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md` | current-Case `file_sample` only、verified handle前后完整性、fixed PowerShell 5.1 + WinVerifyTrust、cache-only/no-revocation/no-catalog、primary embedded signature、Job Object、bounded certificate metadata、completed replay、tamper/source/secret/no-raw/no-path/no-fact、双语Console/Import | exact 39-tool manifest；changed-surface focused=`463 passed / 1 warning`、backend full=`1966 passed / 3 skipped / 1 warning`、UI=`136 passed`、build、Windows 11 signed/unsigned/mutated source/package probes、12个既有packaged regressions、Agent Runtime、portable full smoke、strict`5022/0/0/0`与双语双视口Browser QA通过 | Windows 11 local/source/packaged verified；Windows 10 Guest、真实客户样本、catalog/revocation/timestamp/nested signature、physical cross-host/RBAC/code signing未验证 |
| Runtime Image OCR Analyze v1 | `image_ocr_analyze`, `backend/app/services/image_ocr_analysis.py`, `backend/app/services/image_ocr_profile.py`, `scripts/probe_image_ocr_runtime_portable.py`, `docs/design/61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md` | current-Case PNG/JPEG `image_file` only、verified handle前后完整性、fixed PowerShell 5.1 + Windows Media OCR、byte/dimension/pixel/output bounds、Job Object、bounded text/line/word region、OCR-derived IOC candidate、completed replay、tamper/source/secret/no-raw/no-path/no-fact、双语Console/Import | exact 40-tool manifest；changed-surface focused=`533 passed / 1 warning`、backend full=`2047 passed / 3 skipped / 1 warning`、UI=`137 passed`、build、Windows 11 source/package synthetic PNG/JPEG/中文/英文/IPv4/domain/region probe、13个既有packaged Runtime probes、Investigation Handoff、Agent Runtime、portable full smoke、strict`5026/0/0/0`与双语双视口Browser QA通过 | Windows 11 local/source/packaged verified；Windows 10 Guest、真实客户截图、layout/handwriting/high-accuracy OCR、physical cross-host/RBAC/code signing未验证 |
| Runtime Registry Hive Analyze v1 | `registry_hive_analyze`, `backend/app/services/registry_hive_analysis.py`, `backend/app/services/registry_hive_profile.py`, `backend/app/services/registry_toolpack.py`, `scripts/probe_registry_hive_runtime_portable.py`, `docs/design/62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md` | current-Case primary `registry_hive` only、1–8 exact key path、fixed Apache-2.0 python-registry source Pack、verified Evidence/Pack/helper前后完整性、`python -I -S`、Job/resource bounds、REGF/header/recovery、bounded key/value/binary SHA256/IOC candidate、completed replay、dirty/no-LOG、tamper/source/secret/no-raw/no-path/no-fact、双语Console/Import/Readiness | exact 41-tool manifest；changed-surface focused=`341 passed / 1 warning`、backend full=`2077 passed / 3 skipped / 1 warning`、UI=`138 passed`、build/bundle、Windows 11 source/package OS-owned `NTUSER.DAT` actual-engine、15个既有packaged Runtime probes、Agent Runtime、IOC-to-Conclusion Golden、portable full smoke、strict`5034/0/0/0`与双语双视口多状态Browser QA通过 | Windows 11 local/source/packaged verified；Windows 10 Guest、真实客户Hive、LOG1/LOG2 recovery、physical cross-host/RBAC/code signing未验证 |
| Runtime YARA-X Scan v1 | `yara_x_scan`, `backend/app/services/yara_x_analysis.py`, `backend/app/services/yara_x_profile.py`, `backend/app/services/yara_x_toolpack.py`, `backend/app/services/yara_ruleset_pack.py`, `scripts/build_yara_ruleset_pack.py`, `scripts/prepare_yara_x_toolpack.ps1`, `scripts/probe_yara_x_runtime_portable.py`, `docs/design/63_RUNTIME_YARA_X_SCAN_TOOL_V1.md` | distinct current-Case `file_sample` + `yara_ruleset` only、fixed YARA-X v1.19.0 Engine Pack、strict Ruleset Pack manifest/license/hash/operator provenance、no include/closed modules、verified双Evidence/Pack/helper前后完整性、fixed CLI/Job/resource/output、bounded rule/meta/tag/string anchors、completed replay、tamper/source/invalid/compiler/missing-Pack、secret/no-raw/no-path/no-fact、双语Console/Import/Readiness | exact 42-tool manifest；YARA/Readiness/Import/Console focused=`138 passed / 1 warning`、Runtime/MCP/projector/helper aggregate=`395 passed / 1 warning`、fresh backend full=`2163 passed / 3 skipped / 1 warning`、UI=`139 passed`、build/bundle、Windows 11 source/package actual-engine hit/no-hit、15个既有packaged probes、Agent/Golden/full smoke、strict`5044/0/0/0`、双语双视口Browser QA与hygiene通过 | Windows 11 local/source/packaged synthetic verified；Windows 10 Guest、真实客户样本/Ruleset、ruleset真实性/质量/license compatibility、physical cross-host/RBAC/code signing/public binary未验证 |
| AI Investigation Mission Control Read Projection v1 | `GET /api/cases/{case_id}/mission`, `GET /api/cases/{case_id}/notebook` 的 `mission`, `backend/app/services/mission_control.py`, `frontend/src/pages/AIInvestigationConsole.tsx`, `docs/design/65_RUNTIME_MISSION_CONTROL_READ_PROJECTION_V1.md` | Case bootstrap objective、Run History、Evidence/verified Claim/Task/Command coverage、Task/Run/authority blockers、Confirmation/Action Approval counts、phase/status、advisory next action、degraded/fail-closed、no LLM/Command/domain write、zh-CN/en-US Console header | Mission focused=`5 passed / 1 warning`；closeout adjacent backend=`139 passed / 1 warning`；backend full=`2187 passed / 3 skipped / 1 warning`；frontend UI-state=`145 passed`；TypeScript/Vite build与bundle Gate通过（最大 chunk `498237 < 500000`）；clean embedded portable smoke=`5050/0/0/0`、Mission contract/Notebook一致性/no-side-effect通过；正式 launcher 两轮启动/停止与双语 zh-CN/en-US `1280x720`/`390x844` Browser QA通过，console warning/error=`0/0`、无横向溢出 | local/source/packaged synthetic verified；本次未调用MiniMax-M3/live provider；Windows 10 Guest、真实客户、physical cross-host、code signing/public binary仍未验证；exact 42-tool Registry unchanged |
| Case Findings Read Projection / Console Dossier v1 | `GET /api/cases/{case_id}/findings`, `backend/app/services/case_findings.py`, `backend/app/api/case_read.py`, `frontend/src/api/client.ts`, `frontend/src/pages/AIInvestigationConsole.tsx`, `docs/design/66_CASE_FINDINGS_READ_PROJECTION_V1.md` | durable verified Claim adapter、semantic confirmed 与 Evidence-backed hypothesis advisory 分层、tamper/cross-Case/invalid authority fail-closed、Evidence refs Artifact Viewer、read-only/no-fact/no-command；backend closeout adjacent=`139 passed / 1 warning`、full=`2187 passed / 3 skipped / 1 warning`、frontend UI-state=`145 passed`、build、clean embedded portable smoke、正式 launcher 两轮、双语双视口 Browser QA、docs governance/compileall/diff check | `findings_status=200`, `findings_contract_valid=True`, `findings_current_case_only=True`, `findings_read_only=True`, `runtime_tool_boundary_exact_42=True`, strict manifest=`5050/0/0/0` | local/source/packaged synthetic verified；不新增 Runtime Tool，exact Registry 保持 42；真实 SSD / physical cross-host、Windows 10 Guest 新 Tool 实采、live MiniMax/provider、code signing/public binary、authenticated operator/RBAC、Findings 大 Case 分页/性能上限仍未验证 |
| Case Archive Restore Windows long-path hardening | `backend/app/services/case_archive.py`, `backend/tests/test_case_archive.py` | >260-char member extract test、archive focused、backend full、clean embedded portable long Case ID full smoke | restore HTTP 200；path rewrite/readability intact；strict`4918/0/0/0` | local/portable verified；real SSD/cross-host pending |

## 4. 贯穿不变量

P0 已实现能力必须继续满足以下不变量：

1. **Full-Access Prototype**：不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
2. **Evidence ID gated**：关键 confirmed fact 必须能追溯到 Evidence ID；AI judgment、heuristic suspicious finding、QuestionNode 和 blocker context 不得直接升级为 confirmed fact。
3. **完整落盘**：Evidence、Command stdout/stderr、AI artifact、report artifact、audit export artifact 必须保存到当前 `TRACEUSB_HOME/cases/<case_id>/...` 下。
4. **路径双记录**：重要 artifact 必须同时返回当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
5. **Audit coverage**：导入、命令、Playbook、Task、Graph commit、报告保存、Audit Export 等关键动作必须写入 audit。
6. **Deterministic first**：Timeline、Progress Note、Final Report Draft、Triage Correlation、Persistence Analysis 和 Audit Export 的 confirmed 部分优先使用 deterministic 逻辑，不依赖 LLM 生成事实。

## P1 Finding Semantics v1 增量状态（2026-07-25）

本切片把 Evidence level、Finding category / disposition 和 Coverage 分离，并贯穿 Claim、Investigation Review、Final Report 与 Graph。它不新增 analyzer Tool、不实现 5A、不改变命令权限，不把本机验证写成真实 SSD / cross-host evidence。

* Legacy compatibility：旧四字段 `claim_propose` 继续生成 `traceusb.claim_projection.v1`，既有 canonical Audit、replay、tamper detection 和 portable authority 不变。
* Semantic contract：只有显式完整 `finding` 输入生成 `traceusb.claim_projection.v2`；支持 `incident_attribution`、`independent_security_finding`、`negative_observation`、`control_validation` 及 category-specific disposition。
* Coverage Gate：要求 data-source Evidence、targets、method、collection position 和 limitations；negative/control 必须有 bounded time range，unresolved attribution 必须声明 limitations，Coverage Evidence 必须是 valid Claim Evidence 子集。
* Consumer separation：Report 分组展示归因、未决归因、独立问题、负面观察和控制验证；Review 输出 structured findings；Graph semantic Claim 使用 `traceusb.verified_claim_graph.v2` properties。0 hit 和控制窗口验证不得进入已确认事件归因。
* Tamper / replay：v2 category、disposition、Coverage 和 Audit canonical payload 均在 durable reload 时复核；authority 失效继续复用既有 fail-closed Graph invalidation。
* 验证：focused Claim/Report/Review/Graph=`88 passed, 1 warning`；backend full=`1409 passed, 1 warning`；frontend UI-state=`107 passed`；`tsc --noEmit + vite build` 通过，仅保留既有 chunk-size warning。

## P1 Operator Field Action composition 增量状态（2026-07-25）

本切片复用既有 Task、Confirmation、Customer Request Pack、staged attachment / Evidence import 与 Task resume，补足 Human-as-Field-Interface 的 deterministic instruction，不新增 Runtime Tool、数据库表、Task 状态机或 terminal enum；该切片完成时 exact 18-tool boundary 不变。

* `task_create` 可为 blocking initial Task 提交完整 bounded `traceusb.field_action.v1`；ready Task 携带该对象在 wire validation 阶段拒绝。
* Field Action 覆盖 why human required、target、preservation warning、steps、stop conditions、required returns、authorization requirements 和 failure recording；它始终是 advisory workflow instruction，不是 Evidence 或 confirmed fact。
* Legacy `task_create` normalization 显式补 `field_action=null`，保持既有 durable canonical replay。
* Customer Request Pack 只有在唯一 `agent.task.created` Audit 与 durable completed ToolCall 的 raw input SHA256、Audit ref、Task/source_ref 和 normalized arguments 全部一致时才生成 `traceusb.customer_request_pack.v2`；malformed、ambiguous 或 authority mismatch 退化 legacy v1并 warning。
* 现场返回材料继续通过 Case-bound staging 与 Evidence import 形成 provenance；Task resume 继续要求新 Evidence 通过当前 Case integrity Gate。
* 当前验证：structured replay/projection、source_ref tamper、Audit arguments tamper 和完整 synthetic composition 通过；Runtime Task + Confirmation + Attachment + Request Pack focused aggregate=`59 passed, 1 warning`。Backend full=`1413 passed, 1 warning`；frontend UI-state=`107 passed`、build pass；clean embedded portable rebuild、full smoke 与 strict manifest=`4916 / 0 / 0 / 0` 通过。

## P1 Runtime NAT Trace Analyze Tool v1 增量状态（2026-07-25）

本切片把现有 deterministic NAT Trace preview 暴露为首个 Runtime typed analyzer，并把正式 boundary 从 exact 18 增加到 exact 19 tools；既有工具顺序与单 Turn 10-step budget不变。

* 输入：1–20 个唯一 current Case canonical raw `firewall_log | router_nat | dhcp_inventory` Evidence IDs、至少一个 NAT query hint、0–1440 分钟 time window；Case/path/commit/identity 均由服务端控制或不对模型开放。normalized mapping profile 尚非 Evidence Gate authority，Runtime v1 fail closed 不消费 mapped rows。
* Authority：全部请求 Evidence 在分析前通过 current Case Evidence Gate；missing/cross-Case/path/size/SHA256/metadata异常 fail closed。secret-bearing analyzer input在 durable persistence 前拒绝。
* Execution：只调用 `run_nat_trace(commit=False)` 并限制到显式 Evidence scope；legacy HTTP 的 `evidence_ids=None` 全 Case行为保持兼容。
* Projection：`traceusb.nat_trace_analysis.v1` 最多返回8个 sanitized matches、20个 blockers、requested/consumed Evidence Coverage和truncation标记；不返回 `raw_rows`。
* Semantics：read-only SideEffects，不写 Graph/Task/Audit/Evidence/Claim/Command/artifact，不调用 LLM；match仍是 observation，不自动成为 confirmed fact。
* 验证：broader analyzer/runtime/config/build/smoke-helper focused=`364 passed, 1 warning`；backend full=`1418 passed, 1 warning`；frontend UI-state=`107 passed`与build通过；clean embedded portable rebuild/full smoke通过并验证packaged Registry analyzer status/match/expected host/no-raw-row/read-only keys；strict manifest=`4917 files / 0 missing / 0 mismatch / 0 unexpected`。

## P1 Runtime Triage Correlation Analyze Tool v1 增量状态（2026-07-25）

本切片新增read-only`triage_correlation_analyze`，把正式Runtime boundary从exact 19增加到exact 20 tools；既有19个Tool顺序与单Turn 10-step budget不变。

* 输入：1–20个唯一current Case canonical raw `windows_netstat | windows_process | windows_processes` Evidence IDs，以及1–20个唯一canonical IPv4 query hints；Case/path/commit/Command/Graph identity不对模型开放。
* Authority：全部请求Evidence先通过current Case Evidence Gate；source type不符、missing/cross-Case/path/size/SHA256/metadata异常fail closed。Analyzer input若含系统secret，在durable ToolCall persistence前拒绝。
* Execution：只运行独立`correlate_triage_scoped()` preview；不扫描全Case，不读取Quick Triage Command stdout，不读取Graph作为IOC authority；legacy HTTP preview/commit不变。
* Projection：`traceusb.triage_correlation_analysis.v1`最多返回8个sanitized matches、20个blockers、requested/consumed Coverage和truncation；不返回raw rows、Graph node/edge IDs或内部properties。
* Semantics：IOC只是query hint；high只表示当前Evidence scope内connection PID与唯一process记录确定性关联，不等于IOC恶意性、感染或完整事件归因。no-match只适用于声明的Coverage。
* Claude post-hoc review发现blocking provenance缺陷：多主机scope内，本主机缺PID process时legacy fallback可能把另一主机同PID process误绑为high。Codex接受并以scoped-only strict hostname匹配修复；同时让跨Evidence重复process provenance保持ambiguous，legacy全Case行为不变。canonical remote-address exact-match limitation也已补入设计文档。
* Post-review验证：focused aggregate=`261 passed, 1 warning`；backend full=`1427 passed, 1 warning`；frontend UI-state=`107 passed`与build通过。clean embedded portable build/full smoke最终使用`CASE-20260725-TCA`通过，packaged Registry keys为status completed、match count 1、expected process true、no raw/Graph identity true、read-only true；strict manifest=`4918 files / 0 missing / 0 mismatch / 0 unexpected`。

## P1 Human-AI Field Investigation Golden Scenario 增量状态（2026-07-26）

`human-ai-field-ir-001` 已把匿名人机协同调查工作流落为 isolated synthetic verification Case。该切片首次验证时复用exact 20-tool Runtime；后续加入`pcap_analyze`后仍只执行原固定10 ToolCalls，不新增第二套 Agent Loop、Tool 或数据库状态机，不调用 LLM，不执行主机命令。

* Fixture：12类Case Evidence、15个fixture files；只使用RFC 1918/RFC 5737与`Synthetic Lab`、`HOST-ALPHA/BRAVO/CHARLIE`等synthetic identifiers。
* Exact 10-step：4次`task_create`、1次`triage_correlation_analyze` bounded no-match、1次`nat_trace_analyze` control-window match、3次pre-reopen `claim_propose`、owner lease takeover后的第10次unresolved `claim_propose`。
* Authority：negative observation绑定bounded observation + scoped netstat/process Evidence；control validation绑定测试窗口firewall/router NAT Evidence；independent risk绑定BRAVO Task；unresolved attribution只绑定历史gap与ALPHA Evidence-loss Tasks。所有Claim多值字段使用Pydantic canonical ordering。
* Semantics：四类Finding为`incident_attribution/unresolved_due_evidence_gap`、`independent_security_finding/confirmed`、`negative_observation/no_hit_observed`与`control_validation/effective_in_test_window`；Graph中不存在confirmed source-host edge。
* Recovery / report：同一Run由新Store/Registry/Projector在lease expiry后接管并继续写第10步；query refinement保留SHA256+Audit artifact；Investigation Review保留过程，brief Final Report省略宽泛查询payload。
* Isolation：`keep_case=false`只清理Verification Case，不读取或修改Active Case；packaged smoke后`cases/`仅剩`.keep`，8765/8766无监听进程。
* 验证：focused aggregate=`78 passed, 1 warning`；Runtime/Claim/Review/Report broader=`248 passed, 1 warning`；backend full=`1436 passed, 1 warning`；frontend UI-state=`107 passed`；frontend build通过（仅既有chunk warning）；clean embedded portable build/full smoke通过；strict manifest=`4935 files / 0 missing / 0 mismatch / 0 unexpected`；packaged `human_field_*` Gates全部通过。

该能力只证明synthetic、本机与packaged portable闭环；它不证明后续独立
`pcap_analyze`的真实客户capture验证，也不证明真实客户调查、真实
SSD/cross-host、5A、code signing、public visibility或binary release。

## P1 GitHub Open Source Readiness v1 增量状态（2026-07-26）

本切片完成public-source审计器和portfolio surface，但实际Gate仍为**fail / NOT VISIBILITY-READY**，不修改repository visibility，也不发布binary。

* Design：`docs/design/32_OPEN_SOURCE_READINESS_V1.md`冻结repository history、third-party/provenance、source-only artifact和public surface四Gate；Claude post-hoc review后增加publish-ref/remote exposure alignment、manual CI呈现、patch-only Apache provenance与action SHA pinning。
* Auditor：`scripts/audit_open_source_readiness.py`使用stdlib+Git扫描candidate tree和全部本地reachable refs，输出`traceusb.open_source_readiness.v1` JSON/Markdown；Secret只保留SHA256前12位fingerprint，支持`--publish-ref`与`--fail-on-manual-review`。
* Public surface：新增root README、SECURITY、CONTRIBUTING、Contributor Covenant 2.1、THIRD_PARTY_NOTICES、Windows fresh-clone CI、实际审计记录和visibility人工checklist。CI只用full-SHA pinned Actions、`contents: read`，不使用`pull_request_target`或repository Secret。
* Current tree sanitation：71个既有fixture/test/UI/spec文件中的live-routable synthetic IPv4已迁移到RFC 5737 documentation ranges；相关hyphenized derived IDs同步更新。current candidate tree不再保留已知真实调查IOC原值。
* Actual clean-tree audit：`status=fail`、`blockers=1`、`manual_reviews=92`、`warnings=62`。唯一blocker是reachable Git history中的已知禁止公开真实调查标识fingerprint；current tree替换不能删除历史blob。旧live-routable synthetic IPv4、dependency license、commit identity和local/remote ref divergence继续人工复核。
* Remote exposure：只读`git ls-remote origin`显示remote仅`main@0930c16`；当前HEAD领先131 commits，本地有13 heads与2个`refs/codex/turn-diffs` custom refs。不得默认`push --all`，最终visibility前必须重新对齐GitHub实际refs与planned publish ref。
* Dependency inventory：npm lock为157 packages、0 missing license metadata（MIT 139 / ISC 13 / Apache-2.0 2 / BSD-3-Clause 2 / CC-BY-4.0 1）；Python没有hash-locked transitive set，inventory不等于license pass。
* Verification：Open Source Readiness focused=`10 passed`；identifier migration focused=`48 passed, 1 warning`；backend full=`1446 passed, 1 warning`；frontend UI-state=`107 passed`；frontend build通过（仅既有chunk warning）；docs governance、workflow YAML parse、`py_compile`与`git diff --check`通过。local clean single-branch clone首次暴露Windows CRLF下4个UI source-regex失败，已改为`\r?\n`并在原工作区/CRLF fresh clone分别复验`107 passed`，fresh build通过；fresh audit仍按预期因同一history blocker返回fail。

Portable release/checkpoint未在本source-only切片重跑；上一Golden Scenario packaged/strict证据保持历史快照，不得解释为本次public-source candidate的binary Gate。

## P1 Open Source Manual Review Ledger v1 增量状态（2026-07-26）

`scripts/audit_open_source_readiness.py` 已增加
`traceusb.open_source_manual_review.v1` 外部 attestation contract：

* pending template deterministic生成到ignored / external路径；仓库内非ignored
  ledger输入/输出fail closed。
* ledger scope绑定auditor schema、HEAD、resolved publish refs、
  `max_blob_bytes`和exact manual Finding set。
* 每项使用全长`review_key`；accepted项不从报告删除，summary区分
  total/resolved/unresolved/requires-remediation。
* `requires_remediation`形成reviewer-originated blocker；自动Secret/history
  blocker不能被ledger降级。
* JSON先parse再canonicalize，因此LF/CRLF不影响identity；malformed、stale、
  missing、duplicate、unknown、metadata mismatch全部fail closed。
* ledger不接受自由文本rationale、path或URL；审计报告不输出reviewer、本机ledger
  path或复核理由，只保存attestation/ledger SHA256。

验证：ledger focused=`21 passed`；backend full=`1457 passed, 1 warning`；
frontend UI-state=`107 passed`；frontend production build通过（仅既有chunk-size
warning）；docs governance、`py_compile`与`git diff --check`通过。dirty-tree
实际两阶段probe先生成93项template，再用synthetic local reviewer将93项全部标为
accepted，结果仍为`fail / 1 blocker / 0 manual / 93 resolved`，证明ledger不能
压制history blocker；该probe不是实际人工许可证/metadata批准，ignored evidence
不作为visibility证明。该能力不代表clean baseline的92项manual queue已完成，
不改变`fail / NOT VISIBILITY-READY`结论，也不授权history rewrite、push、
visibility change或binary发布。

实现提交`5fb1f5c`后的clean-tree auditor复核为
`fail / 1 blocker / 92 manual / 62 warnings`、`working_tree_clean=true`，
pending template精确92项；结果与ledger引入前的真实阻塞面一致。

## P1 Third-Party Review Evidence Pack v1 增量状态（2026-07-26）

本切片新增：

* `scripts/capture_python_dependency_review.py`：固定
  `pip --dry-run --ignore-installed --report` profile，生成
  `traceusb.python_resolver_capture.v1` private sidecar；绑定HEAD、三项Python
  input hash、report SHA、platform和capture ID，不保留pip stdout/stderr。
* `scripts/build_third_party_review_pack.py`：offline/stdlib-only消费private
  report/capture，生成`traceusb.third_party_review_pack.v1` JSON/Markdown。
* Python：核对backend/packaging runtime surface、declared component coverage与
  requested roots，白名单重建45个resolved third-party component；不复制URL、
  absolute path或freeform license。
* npm：精确inventory 157个locked component、direct/devOptional/optional语义与
  license counts；137项缺少integrity明确保留为manual gap。
* Codex provenance：3项source-only hash mapping精确match；4项binary/license/
  notice hash只标为`release_only_future_binary_gate`，不与tracked source误比。
* Assets：current tracked asset count显式为0；后续新增素材自动形成hash inventory
  与manual source/license Finding。
* Ledger：aggregate Python/npm Finding只引用单个`TPRP-*` pack ID，不把202个
  per-component IDs塞入32-ref ledger边界。

首次实际dirty-tree capture使用Windows CPython 3.11与current platform resolver，
pack=`manual_review_required`、blockers=0、manual=6、Python=45、
Python missing-license-metadata=22、npm=157、npm missing-integrity=137、
assets=0；sanitized output exact scan未发现raw index/file URL或本机绝对路径。
该snapshot不是最终clean candidate的人工批准，commit后必须重新capture。

验证：pack focused=`15 passed`；pack/Open Source/docs aggregate=`43 passed`；
backend full=`1472 passed, 1 warning`；frontend UI-state=`107 passed`；
frontend production build通过（仅既有chunk-size warning）；docs governance、
`py_compile`与`git diff --check`通过。capture cleanup probe确认pip metadata
新建的`backend/*.egg-info`被精确清理且残留=0；`.gitignore`与source auditor同步
增加该boundary。Dirty-tree Open Source audit仍为
`fail / 1 blocker / 93 manual / 62 warnings`，没有新增自动blocker。

实现提交`ab03cb0`后的clean evidence：

* Capture：`TPPY-48dbafb444d2`、resolver entries=46、egg-info residue=0。
* Pack：`TPRP-d80f5a990cac`、status=`manual_review_required`、blockers=0、
  manual=6、Python=45、missing-license-metadata=22、npm=157、
  missing-integrity=137、assets=0、`working_tree_clean=true`。
* Sanitized pack exact scan未出现raw index/file URL、本机绝对路径或测试credential。
* Clean Open Source audit仍为
  `fail / 1 blocker / 92 manual / 62 warnings`，pending template=92。

该evidence证明第三方复核材料已结构化，不证明许可证人工判断已经完成，也不改变
history blocker、private visibility或source-only/binary分离边界。

## P1 Deterministic PCAP Analysis v1 增量状态（2026-07-26）

本切片新增：

* `packet_capture` raw Evidence source type；path/browser/staged import复用现有
  pipeline，binary preview不执行text IOC scan。
* `backend/app/services/pcap_analysis.py`：Python stdlib-only classic PCAP与
  PCAPNG streaming/header parser；不依赖tshark、Scapy或dpkt。
* Link/network范围：Ethernet/VLAN、RAW、IPv4/IPv6、Linux SLL/SLL2、
  NULL/LOOP与IPv4/IPv6 TCP/UDP/ICMP header fields。
* PCAPNG范围：section-local endian、IDB/EPB/SPB、tsresol/tsoffset、
  mixed-endian sections与bounded unknown block handling。
* `pcap_analyze`：exact第21个Runtime Tool；1–4个显式Evidence、1–16个
  canonical IP/CIDR/port/protocol filters、Evidence Gate、protected secret
  pre-persistence rejection、durable exact replay与全false SideEffects。
* Projection最多32个observations，保留per-Evidence capture Coverage、
  parser limitations、scan complete/truncated和
  `no_match_is_not_historical_absence=true`；不返回payload/raw packet/path。

Synthetic `.pcap/.pcapng` bytes只在tests与portable smoke运行时生成，不进入
tracked tree，保持Open Source raw capture artifact Gate。

当前验证：

* parser focused=`21 passed`；
* parser/Tool/MCP/protocol/config focused=`200 passed, 1 warning`；
* import/staged邻接=`81 passed, 1 warning`；
* backend full=`1497 passed, 1 warning`；
* frontend UI-state=`108 passed`，production build通过（仅既有chunk-size
  warning）。

clean embedded portable rebuild与full smoke通过：

* `runtime_kind=embedded`；
* strict manifest=`4942 files / 0 missing / 0 mismatch / 0 unexpected`；
* `runtime_pcap_analyze_status=completed`；
* expected destination-IP/443 hit=`true`；
* Coverage-limited no-hit + non-historical-absence=`true`；
* no raw payload=`true`；
* read-only=`true`；
* smoke Case cleanup=`true`，结束后8765/8766无LISTENING进程。

该Gate仍不得扩大为真实客户PCAP、真实SSD/cross-host或binary publication验证。

## P1 Runtime Web Log Analyze Tool v1 增量状态（2026-07-26）

本切片把既有Web/Auth deterministic preview暴露为Runtime typed Tool：

* `web_log_analyze`成为exact第22个domain Tool，10-step budget不变；
* 只消费1–8个显式`web_log|auth_log` Evidence；auth scope必须显式提供
  `assume_year`；
* 每项Evidence限制2 MiB与5000 lines，strict UTF-8-SIG decode，byte截断时
  丢弃最后一条不完整文本行；
* Evidence Gate、source/year gate、protected-secret pre-persistence rejection
  与durable exact replay均已覆盖；
* projection最多16 findings、8 correlations、20 anchors/finding与25 warnings，
  不返回raw line/event、username、raw URI、user-agent或filesystem path；
* SideEffects全false，finding/correlation保持advisory且不升级为confirmed fact。

当前验证：

* service focused=`10 passed, 1 warning`；
* Runtime aggregate focused=`257 passed, 1 warning`；
* backend full=`1505 passed, 1 warning`；
* frontend UI-state=`108 passed`，production build通过（仅既有chunk-size
  warning）；
* docs governance、compileall与`git diff --check`通过。

clean embedded portable rebuild与full smoke通过：

* strict manifest=`4943 files / 0 missing / 0 mismatch / 0 unexpected`；
* `runtime_web_log_analyze_status=completed`；
* suspicious URI、auth failure burst与Web/Auth candidate correlation均命中；
* Evidence anchors、no raw events与read-only Gates均为`true`；
* smoke Case已清理，结束后8765/8766无LISTENING进程；
* portable `config/`仅包含`local.env.example`。

该Gate只证明synthetic、本机与packaged portable路径，不代表真实客户日志、
真实SSD/cross-host、5A或binary publication已验证。

## P1 Runtime Persistence Analyze Tool v1 增量状态（2026-07-26）

本切片把既有Windows Persistence deterministic analyzer的strict scoped
read-only路径暴露为Runtime typed Tool：

* `persistence_analyze`成为exact第24个domain Tool，10-step budget不变；
* 只消费1–8个显式canonical Windows services/startup/Run key/scheduled task
  Evidence，不扫描全Case，不读取Graph或Quick Triage Command output；
* 可选0–16个canonical IPv4/domain/process name/SHA256 hints，exact observation
  与heuristic hypothesis均保持advisory/not-confirmed；
* shared strict UTF-8-SIG bounded reader对每Evidence限制2 MiB、5000 lines和
  5000 records，Coverage揭示truncation与parser blockers；
* projection只返回bounded match/hypothesis/blocker与Evidence record anchor，
  不返回raw record、command、user、完整path/location、Graph/Command identity或
  Evidence filesystem path；
* protected-secret pre-persistence rejection、current-Case Evidence Gate、durable
  exact replay与SideEffects全false均已覆盖。

最终验证：focused aggregate=`270 passed, 1 warning`；backend full=`1520 passed, 1 warning`；frontend UI-state=`108 passed`且production build通过；docs governance、compileall与`git diff --check`通过。clean embedded portable strict=`4946 files / 0 missing / 0 mismatch / 0 unexpected`，9个Persistence结果键全部为expected completed/true，Case cleanup、8765/8766与portable `config/`卫生均通过。真实客户Evidence、real SSD/cross-host、5A与binary publication仍未验证。

## P1 Runtime Windows Event Analyze Tool v1 增量状态（2026-07-26）

本切片把已导入Windows Event JSON/CSV Evidence的strict scoped read-only分析路径
暴露为Runtime typed Tool：

* `windows_event_analyze`成为exact第25个domain Tool，10-step budget不变；
* 只消费1–8个显式current-Case `windows_event_log` JSON/CSV Evidence，不扫描全
  Case，不读取derived Timeline artifact；
* 可选0–32个strict integer Event ID hints；exact query observation只是advisory，
  candidate category必须同时匹配Event ID与provider/channel context；
* shared strict UTF-8-SIG bounded reader对每Evidence限制2 MiB、5000 lines和
  5000 records，Coverage揭示truncation、skipped row与parser blocker；
* projection不返回Message/XML、RecordId、username、SID、IP、path或command；
* native `.evtx`在scoped service前fail closed，不调用PowerShell、`Get-WinEvent`
  或Command runner；
* current-Case Evidence Gate、protected-secret pre-persistence rejection、durable
  exact replay与SideEffects全false均已覆盖。

最终验证：broader focused=`276 passed, 1 warning`；backend full=
`1528 passed, 1 warning`；frontend UI-state=`108 passed`且production build通过；
docs governance、compileall与`git diff --check`通过。clean embedded portable
strict=`4947 files / 0 missing / 0 mismatch / 0 unexpected`，9个Windows Event结果键
全部为expected completed/true，Case cleanup、8765/8766与portable `config/`卫生均
通过。真实客户Event/EVTX、real SSD/cross-host、5A与binary publication仍未验证。

## P1 Real SSD Candidate Release-Hardening（D: 维护机，2026-07-26）

本切片为 exact 25-tool 当前树生成新的本机 release-candidate，并修复两个只在完整
release Gate 暴露的问题：

* `package_release.ps1` 使用 `ReleaseName` SHA256 派生短 work leaf 和 `s/e/x/ar`
  内部目录；expanded portable 移动到短 launcher home 后再运行真实
  launcher/Runtime，避免约288字符的Runtime rollout JSONL触发Windows legacy
  `MAX_PATH` `[WinError 3]`。
* `check_agent_mcp_runtime_bridge.py` 不再复制旧exact 18-tool / Pydantic schema
  golden；当前显式固定exact 25 tools，名称来自canonical
  `TRACEUSB_DOMAIN_MCP_TOOL_ORDER`，wire schema从current Registry manifest生成并按
  pinned Runtime支持子集deterministic normalization。每次model request仍校验
  exact namespace、forbidden schema absence和no output schema。

Fresh Gate：

```text
focused Runtime/package/launcher=106 passed
backend full=1528 passed, 1 warning
frontend UI-state=108 passed
frontend production build=pass
embedded portable rebuild=pass
portable full smoke=pass
strict manifest=4947 / 0 missing / 0 mismatch / 0 unexpected
direct Agent Runtime smoke=pass
relocation smoke=pass
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
```

Distribution / provenance：

```text
release_name=TraceUSB-P0-20260726-REALSSD-CANDIDATE
archive_sha256=d5ea168f71539c5f022f20bf07c1bd45be11ce3a87c6d2ca2f04fe7df07a768d
archive_size_bytes=158233566
prepackage_checkpoint=logs\release_checkpoints\real-ssd-20260726-current\prepackage\20260726T060842Z\checkpoint.json
prepackage_conclusion=incomplete_evidence
final_checkpoint=logs\release_checkpoints\real-ssd-20260726-current\real-ssd-final\20260726T064855Z\checkpoint.json
final_checkpoint_sha256=38c1c688bf7ed5390042f32049cf7444f96fae0348bb6cec09a8556aabbf29e5
final_conclusion=release_candidate
release_manifest_sha256=c3cc2c48adb77e9f8234c1659392632a87d9cde8724361798a3cb1cad2012379
release_final_provenance_sha256=5cd6c7dbceb016582fb5451cf6e563dcdc39eb61a7ec32c7e4236e3fc44275ad
media_verify_status=pass
media_final_provenance_status=pass
media_final_provenance_supersedes_manifest_checkpoint=True
real_ssd_target=F:\TraceUSB-P0-20260726-REALSSD-CANDIDATE
real_ssd_copy_file_set_exact=True
real_ssd_copy_hashes_match=True
real_ssd_same_host_verification=pass
cross_host_verification=pending
```

用户明确批准后，F:已通过管理员`chkdsk F: /f`修复并复核为
`Healthy / OK / NOT Dirty`；未触碰既有目录，只创建
`F:\TraceUSB-P0-20260726-REALSSD-CANDIDATE`。8个release文件与D: source file set
exact且逐文件SHA256一致；随后两次从F: archive解压到F:临时目录并启动embedded
runtime/backend，最终provenance-aware verifier的manifest、health、
`TRACEUSB_HOME`、`cases_root`、backend stop与cleanup全部pass。repair/copy/media
原始输出保存在
`logs/release_checkpoints/real-ssd-20260726-current/inputs/`；临时verify目录已在
确认空目录后清理，8765/8766无listener，F:最终仍为
`Healthy / OK / NOT Dirty`。

本节只把“真实SSD、同一台Windows主机”升级为verified。第二台Windows主机仍缺，
因此cross-host、Windows 10/11矩阵、code signing、public binary与首次GitHub
source-only发布均未由本节完成。

### 3.55 Windows 10 VMware Guest + 真实 SSD virtual-host handoff

2026-07-26 在不修改既有Win7/Server/Kali VM的前提下，新建隔离的Windows 10
专业版22H2 Guest（`10.0.19045`），通过USB passthrough接入同一块F:真实SSD。
Guest从SSD release执行两轮fresh extraction和provenance-aware media verification，
并在SSD路径启动embedded `TraceUSB.exe`：

```text
guest_status=pass
guest_os=Microsoft Windows 10 专业版 10.0.19045
evidence_boundary=virtual-host / cross-OS-instance; not a different physical computer
guest_volume_label=PS1008
guest_disk_bus_type=USB
release_file_count=8
release_hashes_stable=True
canonical_required_keys_pass=True
readiness_status=200
settings_home_matches=True
settings_cases_root_matches=True
backend_ports_clear=True
canonical_cleanup=True
readiness_cleanup=True
host_post_volume=Healthy / OK
host_post_dirty=not dirty
host_post_release_inventory_matches=True
host_post_open_handles=False
```

首次长运行在约30分钟时进入suspend。完整VMware时序、Guest `powercfg`和System
event复核确认根因是Balanced plan默认AC standby
`0x00000708 = 1800 seconds`触发ACPI S1；`VMAutomationPowerOff`出现在
`SUSPEND: Completed suspend`之后，是VMX cleanup而不是未知Host power-off。
当前Guest及Packer template均已将AC/DC standby设为`0`。最终runner使用
`runProgramInGuest -noWait`与短生命周期fixed-mirror轮询；Host monitor timeout
不再自动关闭未知Guest write状态。

权威lab evidence：

```text
E:\TraceUSB-VM-Lab\evidence\vm-suspend-root-cause.json
E:\TraceUSB-VM-Lab\evidence\guest-power-state-before-fix.json
E:\TraceUSB-VM-Lab\evidence\guest-power-state-after-fix.json
E:\TraceUSB-VM-Lab\evidence\win10-handoff-result-nowait.json
E:\TraceUSB-VM-Lab\evidence\host-ssd-preflight-before-win10-nowait.json
E:\TraceUSB-VM-Lab\evidence\host-ssd-postflight-after-win10-nowait.json
E:\TraceUSB-VM-Lab\evidence\win10-handoff-host-nowait.json
```

本节只升级为`virtual-host / cross-OS-instance verified`，同时确认Windows 10
packaged launcher兼容。它不等价于第二台物理电脑的cross-host evidence，也不完成
Windows 11 Guest矩阵、code signing、public binary或GitHub visibility Gate。

## P1 Commercial 5A Action Approval authority 增量状态（2026-07-26）

本切片完成 5A 的独立 workflow/security authority，但尚未把它接入真实 Command
process creation：

* schema V5 新增 `action_approvals`，fresh Case 与 V0/V1 migration schema parity
  已验证；
* `ActionApprovalService` 覆盖 deterministic request、first-wins resolve、30-minute
  server-time TTL、exact action digest、source-type binding、`BEGIN IMMEDIATE`
  one-time consume、result authority 与四阶段 Audit；
* SQLite busy、并发 consume、cross-Case refs、orphan/tamper、protected Runtime secret
  和 Audit mirror failure均 fail closed；consume DB 已提交但 mirror 失败时 approval
  保持 consumed，明确禁止创建 process；
* case-local API 只提供 list/get/resolve；`operator_label` 明确为 self-declared，
  不是 authenticated identity、RBAC、签名或双人审批证明；
* focused schema/service/API/adjacency aggregate=`81 passed, 1 warning`，后续新增
  Runtime source与risk recomputation测试后 service focused=`18 passed, 1 warning`；
  backend full=`1572 passed, 1 warning`，Python compileall、docs governance与
  `git diff --check`通过。

该authority切片的后续中央Command接入状态见下一节。当前默认仍为
`prototype_full_access`；不能宣传5A已完整实现或已在真实客户主机验证。

## P1 Commercial 5A Central Command Gate 增量状态（2026-07-26）

本切片把独立Action Approval authority接入所有model/operator-controlled Windows
Command的中央process创建边界：

* `command_executor.execute_command`保持`prototype_full_access`旧行为；显式
  `commercial_5a`下`auto_collect`自动执行，state-change/critical无approval时只创建
  exact request，不创建Command/Evidence/process；
* Direct API首次危险调用返回bounded HTTP 428；缺失context、rejected、expired、
  mismatch与consume mirror failure均no-process，result mirror failure只允许一次process
  并返回non-retryable `outcome_unknown`；
* Runtime首次请求返回
  `content_type=policy_action_approval_request`、`executes_command=false`并revoke session；
  approved exact retry必须在新Run的新durable ToolCall中one-time consume；
* Runtime request replay不要求CommandRecord且不重复request；rejected/expired/mismatch
  为durable FAILED；consume/result uncertainty为OUTCOME_UNKNOWN并revoke session；
* Windows Quick Triage只接受exact versioned `quick_triage.*` digest。fixed EVTX
  converter在`subprocess.run`前校验
  `windows_evtx_get_winevent_v2` reviewed SHA256，unknown ID或script drift均不创建process；
* 该Central Gate切片完成时Runtime Tool Registry保持exact 25；process creation closed
  inventory未扩大。后续Cloud Evidence Egress新增read-only
  `evidence_excerpt_share`后Registry为exact 26；Runtime Final Report Export新增
  `final_report_export`形成exact 27；Runtime Evidence Timeline Read新增
  `timeline_read`形成exact 28，`traceability_read`形成exact 29；Runtime Native
  EVTX Parse新增`windows_evtx_parse`形成当前Registry exact 30。

验证：Task 4 focused aggregate=`237 passed, 1 warning`；追加Direct API expiry/result
边界后command Gate focused=`15 passed, 1 warning`；backend full=
`1596 passed, 1 warning`；Python compileall、docs governance与`git diff --check`通过。

该 Central Gate 切片的 UI / portable 总 Gate 完成状态见下一节。当前默认仍为
`prototype_full_access`；不能宣传5A默认启用或已在真实客户主机验证。

## P1 Commercial 5A UI / Runtime / portable 总 Gate（2026-07-27）

5A 已完成 opt-in 产品化闭环：

* AI Console 增加独立 High-risk Action Approval authority，显示profile、risk、
  target/purpose、Evidence/Task refs、digest、TTL、one-action/one-use和实际result refs；
* approve/reject Modal要求self-declared operator label并明确非认证身份；resolve不自动
  启动Run或执行Command；
* Command Center处理HTTP 428并提供no-execute/exact-retry指引，前端不自动重试；
* Runtime request→replay→resolve→new Run exact consume、rejected/expired/mismatch、
  concurrent consume和consume/result uncertainty均有durable fail-closed验证；
* packaged `probe_commercial_5a_portable.py` 在probe-owned synthetic child上完成真实
  process-kill：首次428且no-process、resolve不执行、exact retry one-use、Command/
  Evidence result refs、四阶段Audit与replay拒绝，12个keys全部True；
* `release_checkpoint.py`可选消费该probe输出；未提供参数时不改变既有checkpoint语义。

验证：

```text
backend full=1600 passed, 1 warning
frontend UI-state=111 passed
frontend production build=pass
commercial_5a packaged probe=12 / 12 True
prototype embedded portable full smoke=pass
strict manifest=4950 / 0 missing / 0 mismatch / 0 unexpected
portable smoke cases absent=True
port 8765 listeners=0
portable pyc count=0
shipped 5A probe/checkpoint script SHA256 match=True
```

结论边界：可声明`commercial_5a opt-in implemented / synthetic-package verified`。
默认仍是`prototype_full_access`。没有实现或验证RBAC、authenticated operator、
双人审批、credential vault、默认脱敏、code signing、tamper-resistant enforcement、
真实客户主机动作或不同物理主机cross-host。

## P1 Customer-authorized MiniMax Evidence Egress v1（2026-07-27）

本切片完成bounded、case-local、default-deny Raw Evidence provider egress：

* Schema V6新增`cloud_evidence_authorizations`和`cloud_evidence_transfers`；
* authorization只绑定existing current-Case Evidence IDs、closed data categories、
  24小时内TTL、单excerpt 3072 bytes和累计65536 bytes；
* exact第26个Runtime Tool `evidence_excerpt_share`只创建opaque transfer，
  ordinary ToolOutcome不含raw；
* Evidence file在同一descriptor完成size/full SHA256/excerpt read，provider egress前
  再验Case/Run/ToolCall/authorization/Evidence/range/hash/quota；
* Gateway只在当前MiniMax provider payload one-shot替换对应Tool result；首个合法
  provider event后标记`sent`，首个event前transport uncertainty标记
  `outcome_unknown`并禁止自动重试；
* API与AI Console提供authorization create/list/revoke和metadata-only transfer
  inspector；明确self-declared operator、non-DLP与provider/legal边界；
* protected MiniMax secret exact value不得进入authorization metadata、purpose、
  excerpt、provider payload、Audit或error。

验证：

```text
focused adjacent=90 passed, 1 warning
backend full=1611 passed, 1 warning
frontend UI-state=113 passed
frontend production build=pass
source synthetic probe=pass
packaged synthetic probe=pass
prototype embedded portable full smoke=pass
strict manifest=4953 / 0 missing / 0 mismatch / 0 unexpected
```

结论边界：只可声明`local/packaged synthetic verified`。未验证真实客户授权、
真实客户Evidence、live MiniMax network round trip、operator authentication/RBAC、
通用DLP、Full-Access Command外传控制、provider retention/DPA、code signing或
不同物理主机cross-host。

## P1 Runtime Final Report Export v1（2026-07-27）

本切片新增 exact 第27个 Runtime Tool `final_report_export`，让 AI 主控复用既有
`traceusb.final_report.v2` deterministic writer生成 DOCX/PDF正式报告草稿 artifact。
输入只允许`full|brief`与`docx|pdf`，不接受路径、文件名、模板、Claim或正文。
成功返回exact一个ArtifactRef与existing report Audit，`evidence_refs=[]`；报告内容
仍在生成时通过verified Claim adapter重验Evidence authority。Tool不调用LLM、不执行
Command，不写Graph/Task/Evidence/Command/Claim/confirmed fact。

已验证：strict Registry/input、DOCX/PDF magic与SHA256、portable path、Audit authority、
Evidence-gated report content、completed replay只写一次、post-write uncertainty为
`outcome_unknown`且session revoked/no retry。初步Gate：focused aggregate=
`285 passed, 1 warning`；backend full=`1615 passed, 1 warning`；frontend UI-state=
`113 passed`与production build通过；fresh pinned Runtime bridge全部exact checks为pass；
source与packaged final-report probes全部required keys为true；packaged egress regression
与prototype embedded portable full smoke通过；strict manifest=`4955 files / 0 missing /
0 mismatch / 0 unexpected`。

边界：只生成`DRAFT - 待人工复核`。未实现客户品牌模板、report approval、数字签名、
authenticated operator/RBAC、自动外发、真实客户报告或不同物理主机验证。

## P1 Runtime Evidence Timeline Read v1（2026-07-27）

本切片新增 exact 第28个 Runtime Tool `timeline_read`，让AI主控在1–20个显式
current-Case Evidence IDs内复核existing deterministic Timeline。输入支持existing
source enum、timezone-aware inclusive `start_time/end_time`、`asc|desc`与1–100
`limit`。执行前全部Evidence必须通过membership、metadata、canonical portable path、
SHA256、tamper/reparse integrity Gate。

Tool只返回Evidence相交event的bounded timestamp/kind/title/summary、source/event
metadata、portable rel path与per-event Evidence refs；absolute path、Raw Evidence和
未知raw字段不进入ToolOutcome。Coverage区分requested/covered/no-event Evidence、
window exclusion、timestamp unavailable、matched/returned/truncated。0 event仅为
请求Coverage内negative observation，不证明历史活动不存在，也不能直接形成
confirmed fact。

当前已验证：strict input/time/window、asc/desc/limit、inclusive boundary、
missing/cross-Case/tampered Evidence rejection、secret/path/raw projection、
0-event semantics、0 Graph/Task/Command/Evidence/Audit side effect与durable completed
exact replay。focused aggregate=`250 passed, 1 warning`；source-home offline synthetic
probe全部required keys为true并清理probe-owned Case。backend full=
`1622 passed, 1 warning`；frontend UI-state=`113 passed`、production build通过；
fresh pinned Runtime exact namespace与14 requests均pass。clean embedded packaged
Timeline probe全部8个业务keys为true；packaged Final Report与Cloud Egress regression
probes、prototype full smoke均pass；strict manifest=`4958 files / 0 missing /
0 mismatch / 0 unexpected`。portable Cases只剩`.keep`，`.pyc`、`auth.json`、
`local.env`/`.env`与8765/8766 listener均为0。

边界：只可声明local/packaged synthetic verified。没有验证真实客户Evidence、
真实客户Timeline、不同物理Windows主机cross-host、RBAC或tamper-resistant runtime。

## P1 Runtime Evidence Traceability Read v1（2026-07-27）

本切片新增 exact 第29个 Runtime Tool `traceability_read`，让AI主控以1–10个显式
current-Case Evidence IDs为authority anchor，复核existing deterministic
Evidence Traceability中的Graph、Command、Task与Audit linkage。输入只增加
1–25 `limit_per_relation`；不接受任意edge/node/audit ID、path或全Case遍历。
执行前全部Evidence必须通过membership、metadata、canonical portable path、SHA256、
tamper/reparse integrity Gate。

Tool只返回bounded Evidence metadata、Graph edge/node identity、Command/Task/Audit
refs、closed linkage basis和per-relation total/returned/truncated Coverage；
absolute path、Command text/output、Raw Evidence/notes、Audit details、Graph
properties、自由form Task text与existing HTTP fact/hypothesis narrative不进入
ToolOutcome。linkage只是current store observation，不是incident attribution；
0-linkage也不证明关系历史上从未存在、Evidence完整或主机安全。

当前已验证：strict input/unique/limit、missing/cross-Case/tampered Evidence
rejection、deterministic relation sort/limit、secret/path/raw projection、
0-linkage semantics、0 Graph/Task/Command/Evidence/Audit domain side effect与durable
completed exact replay。focused aggregate=`291 passed, 1 warning`；backend full=
`1627 passed, 1 warning`；frontend UI-state=`113 passed`、production build通过；
source-home offline synthetic probe与fresh pinned Runtime exact 29 namespace/
14 requests通过。clean embedded packaged Traceability、Timeline、Final Report和
Cloud Egress probes、prototype full smoke均pass；strict manifest=`4961 files /
0 missing / 0 mismatch / 0 unexpected`。portable Cases、`.pyc`、secret files与
8765/8766 listener cleanup均为0。

边界：只可声明local/packaged synthetic verified。没有验证真实客户Evidence、
authenticated operator/RBAC、tamper-resistant runtime或不同物理Windows主机。

## P1 Agent Run History v1（2026-07-27）

本切片没有新增Runtime Tool。后端新增
`GET /api/agent/runs?case_id=<case_id>&limit=1..50`，以SQLite read-only connection
只列current-Case `planner_mode=codex_runtime` Runs，并按
`created_at DESC, run_id DESC`确定性排序。terminal Run复用existing strict
read-only response mapper，重新验证durable Run/Step/ToolCall/ToolOutcome、
terminal artifact path与SHA256；invalid terminal authority只返回opaque Run
identity/status与`result_status=invalid`，整体标记`degraded`，不构造替代narrative。

AI Console现在可在刷新、浏览器重开和Case切换后恢复最近valid terminal turns、
未结束Run和case-local polling；History turns允许操作员查看旧turn，最近3轮继续作为
bounded `conversation_context`。browser `localStorage`只保存active run hint，不是
history authority；首次poll会复核response `case_id`，跨Case hint立即清理并拒绝恢复。
history读取不写Case DB/文件/Audit，也不创建Evidence、Claim、
Graph、Task、Command或新Run；exact Runtime Tool boundary仍为29。

当前已验证：expanded focused=`137 passed, 1 warning`、backend full=`1632 passed,
1 warning`、frontend UI-state=`113 passed`与production build通过。clean embedded
portable full smoke验证history endpoint=200、schema/current Run/terminal result、
secret boundary和DB mtime no-side-effect；strict manifest=`4962 files / 0 missing /
0 mismatch / 0 unexpected`，smoke Case、`.pyc`、secret file与8765/8766 listener
residue为0。

边界：只可声明local/packaged synthetic durable history verified。没有验证真实客户
调查、不同物理Windows主机、authenticated operator/RBAC、code signing、
public visibility或tamper-resistant runtime。

## P1 Runtime Native EVTX Parse Tool v1（2026-07-27）

新增exact第30个Runtime Tool `windows_evtx_parse`。输入只包含一个current-Case
`windows_event_log` `.evtx` Evidence ID与`1..5000 max_events`；模型不能提交
Case、path、PowerShell、script、output path或任意Command。执行前通过Evidence
membership、canonical path、SHA256与tamper/reparse Gate，随后复用existing vetted
`Get-WinEvent` converter与Windows Event normalizer。

成功只返回source Evidence ref、`windows_evtx_converted_json`与
`windows_event_parsed_json`两个portable ArtifactRefs、两个existing Audit refs与
bounded counts。Tool category为`command`以诚实标记fixed OS process，但不创建
Command chain。completed replay不重复converter/artifact/Audit；completion
persistence failure为`outcome_unknown`、session revoked且不自动重试。parse成功、
Event Timeline observation与0/多事件结果都不是confirmed fact。

当前source/local验证：expanded focused=`259 passed, 1 warning`、backend full=
`1638 passed, 1 warning`、frontend UI-state=`113 passed`与production build通过；
fresh pinned Runtime exact 30 namespace/14 requests为pass。source-home与packaged Windows
durable probe使用`wevtutil epl`生成local EVTX，验证真实fixed converter once、两个
artifact/hash、两个Audit、Timeline、exact replay、tamper/secret/path/raw与cleanup
全部为true。clean embedded portable build/component/release verification、四个既有
packaged probes、prototype full smoke与strict manifest=`4964 files / 0 missing /
0 mismatch / 0 unexpected`均通过；Case、`.pyc`、secret file与8765/8766 listener
residue为0。

边界：只可声明local/packaged Windows synthetic verified。没有验证真实客户EVTX、
不同物理Windows主机、authenticated operator/RBAC、code signing、法律可采性或
third-party forensic certification。

## P1 Runtime Tool Boundary Drift Guard v1（2026-07-27）

`scripts/check_docs_governance.py`现在使用Python AST静态读取
`TRACEUSB_DOMAIN_MCP_TOOL_ORDER`，不导入应用、不执行Runtime或领域副作用。
README、主设计、Agent Architecture、CURRENT_STATE与ROADMAP必须各自包含唯一
`traceusb:runtime_tool_boundary exact=<n>` marker；Agent Architecture还必须按代码
顺序列出完整Tool contract。Registry无法安全解析、重复定义、marker缺失/重复、
count过期或Tool顺序漂移均fail closed。

验证：focused docs=`13 passed`；docs+Runtime build contract=`45 passed`；backend
full=`1644 passed, 1 warning`；frontend UI-state=`113 passed`且production build
通过；CLI docs governance、AST syntax、changed-file exact-secret scan与
`git diff --check`通过。该切片只增强文档/代码一致性治理，不增加Runtime Tool、
不改变exact 30 / 10-step行为，也未重跑portable build或外部handoff Gate。

## P1 Server-authoritative Bounded Conversation Context v1（2026-07-27）

AI Console请求只接受0–3个唯一`turn_id`。Backend在reserve Run和启动process之前，
从current-Case durable terminal Run重新验证Case、terminal artifact/path/SHA256
与response projection，并把合法prior turns按oldest-to-newest注入Codex Runtime
真实`turn/start`。客户端伪造字段、duplicate、missing、active、cross-Case、
artifact/hash tamper与超出bounded budget均fail closed；链式第三轮可以引用本身
使用过server-resolved context的第二轮。

新Run bootstrap只保存`traceusb.runtime_conversation_context.v1` schema、count、
turn IDs与canonical SHA256；terminal artifact仍只保存本轮原始message，不保存
组合prompt。API返回server-resolved metadata，AI Console只展示
`Server-resolved context N turns`。prior narrative保持advisory，不是Evidence、
Claim或confirmed fact；exact 30 tools、10-step budget和默认Full-Access profile
不变。

验证：expanded focused=`67 passed, 1 warning`；backend完整collection=`1659`
tests，并按四个互斥文件组执行为`415 + 415 + 415 + 414 passed`，每组仅既有
Starlette/httpx deprecation warning；frontend UI-state=`113 passed`且production
build通过；deterministic pinned Runtime probe通过，证据为
`logs/release_checkpoints/server-authoritative-context-v1/pinned-runtime-probe.json`。
该probe证明第二次真实pinned Runtime model request包含server-resolved prior
user/assistant context，同时terminal/bootstrap/secret boundary通过；transport
使用deterministic patch，未联网，也不代表live MiniMax、真实客户调查、portable
package、physical cross-host、RBAC或code signing验证。

## P1 AI Investigation Console UX/UI v2 Wave A（2026-07-27）

Wave A完成双语与产品Shell Foundation：新增typed `zh-CN | en-US` catalog、
React provider、`traceusb.locale`持久化与中文fail-safe fallback；Ant Design
locale和HTML `lang`与产品locale同步。全局Shell、分组导航、current Case、
Runtime/Evidence boundary、语言切换，以及Console hero、pending summary、
Agent-first说明、composer、history和empty state已进入统一catalog与新的design
tokens。

验证：frontend UI-state=`114 passed`；production build通过，仅保留既有Vite
chunk-size warning；真实浏览器中文`1366×768`和英文`1440×900`检查均无水平
溢出，英文切换后刷新仍保持。截图位于
`logs/release_checkpoints/ui-v2-wave-a/`。

本Wave不改Backend、Runtime、Tool Registry、Evidence Gate、5A、Case路径或
portable语义，未重跑backend full、portable、SSD或physical cross-host。Console
其余action/error/approval/confirmation/Tool Card文案与Run stream / Turn
inspector / Action rail属于Wave B；Notebook、Evidence、Graph、Command、Report、
Settings属于Wave C，当前不能声明全产品双语完成。

## P1 AI Investigation Console UX/UI v2 Wave B（2026-07-27）

Console现已重排为Run stream主列与Turn inspector / Action rail侧列。Approval、
Confirmation和Attachment的action/error/empty state保持在各自authority surface；
Agent Turn与Tool Card使用独立Confirmed、Evidence、Advisory、Blocker、Approval和
`outcome_unknown`视觉语义。`outcome_unknown`使用橙色警示纹理，不与普通failure
合并。

Console action、error、empty、Modal、Runtime、Tool Card、Approval与Confirmation
用户文案全部进入typed `zh-CN | en-US` catalog；source contract验证
`AIInvestigationConsole.tsx`不含CJK用户可见硬编码。frontend UI-state=`115
passed`；production build通过，仅既有Vite chunk-size warning；真实浏览器中文
`1366×768`与英文`1440×900`无水平溢出，英文刷新后保持。截图位于
`logs/release_checkpoints/ui-v2-wave-b/`。

本Wave没有修改Backend、Runtime、Tool Registry、Evidence authority、5A状态机、
Case路径或portable，也未重跑backend full、portable、SSD/Guest/physical
cross-host。Notebook、Evidence、Graph、Command、Report、Settings仍属于Wave C，
当前不能声明全产品双语完成。

## P1 AI Investigation Console UX/UI v2 Wave C1（2026-07-27）

Wave C第一批Inspector迁移已覆盖Evidence Search、Graph、Report与Settings。
页面级heading、action、toast、loading/empty/error、Traceability、Readiness、
Audit export和Archive restore文案进入typed `zh-CN | en-US` catalog；相关四个页面
及`InvestigationGraph`不再保留CJK用户可见硬编码。

验证：UI-state=`115 passed`；production build通过，仅既有Vite chunk warning；
docs governance与`git diff --check`通过。中文/英文`1280×720`真实浏览器逐页检查
`documentElement.scrollWidth=1265 <= innerWidth=1280`，截图位于
`logs/release_checkpoints/ui-v2-wave-c1/`。浏览器development console仍有两个既有
Ant Design warning，未写成0 warning。

本小面没有修改Backend、Runtime、exact 30 Tool Registry、Evidence authority、
5A状态机、Case路径或portable，也未重跑backend full、portable、SSD/Guest/physical
cross-host。Notebook与Command仍是Wave C后续范围，Dashboard/Import/NAT/
Recommendations等全产品页面也尚未完成catalog迁移。

## P1 AI Investigation Console UX/UI v2 Wave C2（2026-07-27）

Wave C第二批Inspector迁移已覆盖Investigation Notebook、Command Center、
Command Output与Artifact Viewer Drawer。Notebook的Workflow Guidance、Operator
Checklist、Customer Request / Blocker Recovery、Web/Linux Analysis、Evidence
Pack、Bundle/Archive、Review/Report、Timeline、Task Draft与Evidence/Command
inspector，以及Command的Direct Command、commercial 5A exact-retry说明、Quick
Triage、Agent Loop、Context / Evidence Pack和Artifact读取文案均已进入typed
`zh-CN | en-US` catalog。持久化`operator_note`使用locale无关英文审计说明，避免
切换locale改变领域记录语义。

验证：上述四个source的CJK用户可见硬编码计数为0；UI-state=`116 passed`；
production build通过，仅保留既有Vite chunk-size warning。中文/英文
`1280×720`Notebook与Command逐页检查
`documentElement.scrollWidth=1265 <= innerWidth=1280`，中文切回并刷新后保持；
截图位于`logs/release_checkpoints/ui-v2-wave-c2/`。development console仍有两个
既有Ant Design warning，未写成0 warning。

本小面未修改Command request payload、HTTP 428处理、5A no-auto-retry、
Backend、Runtime、exact 30 Tool Registry、Evidence/Audit authority、Case路径或
portable；未重跑backend full、portable、SSD/Guest/physical cross-host。
Dashboard、Scenario Import、Evidence Import / Field Mapping、NAT Trace与
Recommendations等页面仍未完成catalog迁移，不能声明全产品双语完成。

## P1 AI Investigation Console UX/UI v2 Wave C3（2026-07-27）

Wave C第三批迁移覆盖Dashboard、NAT Trace与AI Recommendations。Case Status、
Task动作、Timeline、loading/empty/error，NAT preview / commit，以及Recommendations
Focus、Evidence Pack和Task创建copy已进入typed `zh-CN | en-US` catalog；三个
页面source的CJK用户可见硬编码计数为0。Recommendations默认Focus只有在仍等于旧
locale默认值时才随语言切换，避免覆盖用户编辑内容。

真实浏览器QA同时发现长页面滚动后侧栏active item可能与当前工作区不一致。
`AppLayout`现以160px activation line和`requestAnimationFrame`节流scroll listener
选择最后一个已越过activation line的section，替代对长section不稳定的
IntersectionObserver；页面点击、平滑滚动和最终高亮重新一致。

验证：UI-state=`117 passed`；production build通过，仅既有Vite chunk-size
warning。中文/英文`1280×720`三页均为
`documentElement.scrollWidth=1265 <= innerWidth=1280`；中文切回并刷新后HTML
`lang=zh-CN`，截图位于`logs/release_checkpoints/ui-v2-wave-c3/`。development
console仍有未连接`useForm`与deprecated `InputNumber addonBefore`两个既有warning。

本小面未改Backend、Runtime、Tool Registry、Evidence/Task/Command authority、5A、
Case路径或portable，未重跑backend full、portable、SSD/Guest/physical cross-host。
Scenario Import、Evidence Import / Field Mapping与Cloud Evidence Egress仍未完成
catalog迁移，不能声明全产品双语完成。

## P1 AI Investigation Console UX/UI v2 Wave C4（2026-07-27）

Wave C最终小面覆盖Scenario Import、Evidence Import / Field Mapping与Cloud
Evidence Egress。用户可见heading、action、validation、toast、loading/empty/error、
Golden Verification、raw Evidence、derived Mapping artifact与case-authorized
Egress boundary已进入typed `zh-CN | en-US` catalog；Cloud Evidence category label
与日期格式随locale变化。四个source以及`frontend/src`其余非catalog `.ts/.tsx`的
CJK用户可见硬编码检查均为0。

验证：UI-state=`118 passed`；production build通过，仅既有Vite chunk warning。
中文/英文`1280×720`的Scenario、Import、Mapping和Egress均满足
`documentElement.scrollWidth=1265 <= innerWidth=1280`；Egress另验证sticky
Action Rail内部滚动后的真实可见层。中文切回并刷新后HTML `lang=zh-CN`。截图位于
`logs/release_checkpoints/ui-v2-wave-c4/`；development console仍有未连接
`useForm`与deprecated `InputNumber addonBefore`两个既有warning。

本小面未改Backend、Runtime、exact 30 Tool Registry、Evidence/Audit authority、
Egress传输语义、5A、Case路径或portable；未重跑backend full、portable、
SSD/Guest/physical cross-host。Wave C当前Frontend surface catalog迁移完成，但
Wave D accessibility、keyboard、contrast、reduced-motion、portfolio capture与
公开素材许可证检查仍未完成。

## P1 AI Investigation Console UX/UI v2 Wave D1（2026-07-27）

Global Shell新增双语Skip link、命名primary navigation、唯一`main-content`
landmark、语言切换group语义与全局高可见`:focus-visible`。导航激活后目标section
获得programmatic focus；当`prefers-reduced-motion: reduce`匹配时，JS层使用
`auto` scrolling，避免现有显式smooth scroll绕过CSS reduced-motion。Console
Run Stream从嵌套`main`修正为命名`section`。

验证：UI-state=`119 passed`；production build通过，仅既有Vite chunk warning。
中文`1366×768`与英文`1440×900`Browser QA均验证唯一`main`、一个命名`nav`、
Skip link target、section activation focus与无页面级水平溢出；英文accessible
name和HTML `lang=en-US`同步。截图位于
`logs/release_checkpoints/ui-v2-wave-d1/`。Browser自动化键盘事件注入未作为独立
真实Tab序列证据，不能把本小面写成WCAG审计、screen-reader认证或完整accessibility
conformance。

本小面未改Backend、Runtime、exact 30 Tool Registry、Evidence/Audit authority、
5A、Case路径或portable；未重跑backend full、portable、SSD/Guest/physical
cross-host。Wave D2 contrast/responsive、D3 portfolio capture与D4 asset/license
review仍待推进。

## P1 AI Investigation Console UX/UI v2 Wave D2（2026-07-27）

新增essential normal-text contrast deterministic contract，覆盖panel primary、
muted、primary action/inverse和dark shell group/hero text，阈值为`4.5:1`。初始
审计发现sidebar 10px group title约`3.47:1`；alpha从`0.62`提高到`0.82`后达标。
Confirmed/Advisory/Blocker/Approval继续使用独立class/border，`outcome_unknown`
继续使用striped pattern，避免完全依赖颜色。

Browser QA覆盖中文/英文`1366×768`error state和英文`1440×900`empty state；
验证Console two-column/sticky Action Rail、无页面级水平溢出和现有approval panel。
同时发现并修复input-required validation在locale切换后保留旧语言的问题：该状态改为
render-time translation，中文→英文及英文→中文均无stale copy。UI-state=`120
passed`，production build通过，仅既有Vite chunk warning；development console仍有
既有unconnected `useForm`与deprecated `InputNumber addonBefore`两个warning。
截图位于`logs/release_checkpoints/ui-v2-wave-d2/`。

本结果不是完整WCAG/axe/screen-reader audit；未改Backend、Runtime、Tool、
Evidence/Audit authority、5A、Case路径或portable，未重跑backend full、portable、
SSD/Guest/physical cross-host。

## P1 AI Investigation Console UX/UI v2 Wave D3（2026-07-27）

完成source-only synthetic portfolio capture：

* 创建`CASE-20260727-portfolio / Synthetic Lab`，从repository-owned
  `multi-hop-trace-001` fixture加载13项synthetic Evidence；网络标识只使用RFC 5737
  文档地址与RFC 1918私网地址。
* 生成5张中英文JPEG，覆盖AI Console、Investigation Notebook、Evidence Search、
  Evidence Traceability和NAT Trace preview；全部位于
  `docs/assets/portfolio/`。
* 捕获期间`cloud_llm_called=false`、`command_executed=false`、
  `high_risk_action_executed=false`；NAT Trace只执行preview，未写Graph或Task。
* `manifest.json`记录capture commit、requested viewport、actual raster、locale、
  Case/scenario、bytes、SHA256、capture state与人工视觉检查；旧的绝对开发路径和
  非RFC文档公网地址草稿已删除，没有进入tracked portfolio。
* README新增代表性gallery；
  `docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md`明确截图能证明与不能证明的边界；
  `scripts/check_portfolio_assets.py`及focused test验证路径、JPEG payload、尺寸、
  bytes、SHA256、locale与manifest闭包。

D3验证：

```text
portfolio asset validator = pass
tracked portfolio assets = 5
focused pytest = 1 passed
frontend UI-state = 120 passed
frontend production build = pass (existing large-chunk warning only)
docs governance = pass
git diff / changed-path Secret-artifact hygiene = pass
```

本状态尚未把`license_review_status`提升为通过；manifest保持
`pending_wave_d4_manual_review`。D4仍须人工复核Ant Design、`@ant-design/icons`、
React/Vite、Python direct dependencies、Codex-derived Runtime NOTICE、系统字体与
截图自有素材。D3未改Backend、Runtime、Tool、Evidence/Audit authority、5A、
portable或physical cross-host，也不批准repository visibility或binary发布。

## P1 AI Investigation Console UX/UI v2 Wave D4（2026-07-27）

完成Portfolio asset/dependency engineering review：

* fresh Windows CPython 3.11 resolver capture=`46 packages`（含project self），
  sanitized Third-Party Review Pack=`45 Python / 157 npm / 5 tracked assets`，
  `blockers=0`、`manual_reviews=7`、status保持`manual_review_required`。
* 45个exact resolver wheel的SHA256、top-level METADATA、License-Expression/
  License/classifier与声明license file完成private hash-bound复核；
  `missing_declaration=0`。PyInstaller及community hooks继续明确属于future binary
  Gate，不从source-only结论推导binary redistribution ready。
* npm lock license metadata为`MIT 139 / ISC 13 / Apache-2.0 2 /
  BSD-3-Clause 2 / CC-BY-4.0 1`；direct Ant Design/icons、React、Vite、
  `@xyflow/react`和TypeScript的installed package license file完成核对。
  `caniuse-lite`的CC-BY-4.0 attribution已写入`THIRD_PARTY_NOTICES.md`。
* Codex-derived Runtime保持patch-only：3项source mapping hash全部match，4项binary
  hash继续标为future binary Gate；root NOTICE保留OpenAI Codex与Ratatui attribution。
  cargo-xwin/xwin MIT license与tracked patch已核对。
* tracked media精确为5张D3 JPEG；全部无EXIF，仅有baseline JFIF metadata。截图由
  TraceUSB UI与repository-owned fixture生成，品牌mark使用MIT
  `@ant-design/icons/RadarChartOutlined`，无external media、external brand logo或
  bundled font file；字体只引用system fallback。
* manifest更新为
  `wave_d4_engineering_review_complete_human_attestation_pending`；
  `human_manual_review_ledger_complete=false`由validator fail closed。

D4工程复核不提供法律意见，也不替授权人填写private deterministic Manual Review
Ledger。Open Source Readiness仍为`manual_review_required / NOT VISIBILITY-READY`；
repository继续private，不push、不发布binary。该切片未改Backend、Runtime、Tool、
Evidence/Audit authority、5A或portable行为。

## P1 Clean Public History Builder v1（2026-07-28）

用户已批准strategy A：首次source-only发布建立独立clean public history；现有
private development history作为permanent private archive，不rewrite、不直接
转public。

feasibility probe从`4698d23`生成single-root、无remote repo，source/probe tree
exact match；同一auditor从private
`fail / 1 blocker / 94 manual / 73 warnings`变为clean probe
`manual_review_required / 0 blockers / 6 manual / 72 warnings`。这证明历史customer
identifier blocker可由clean history隔离，但不完成current-tree人工复核。

`scripts/build_clean_public_history.py`实现：

- full SHA-1 frozen source与nonexistent output contract；
- placeholder identity显式probe边界；
- 受控Git env、no lazy fetch/no replace/global/system config isolation；
- replace/graft/shallow/partial/promisor/alternate/submodule/symlink/LFS fail closed；
- explicit tree/blob object-list pack到empty repo；
- `commit-tree` single root；
- tree、ls-tree、path/mode/blob与entire object-set exact equality；
- one ref、no remote/alternates/reflog/packed refs、clean status与
  `git fsck --full --strict`；
- candidate自身`refs/heads/main` Open Source Readiness audit与private JSON
  evidence。

source提交`416e069`后运行真实builder probe：

```text
build_id=CPH-9b0a65495947
candidate_commit=49ef04b0e34f629194ea131932f1feb4f8c99ad2
candidate_tree=8dd65afd207d76da13406a4a705b40513cc9fc58
object_count=682
object_set_exact=true
single_root=true
remote_count=0
readiness=manual_review_required / 0 blockers / 5 manual / 72 warnings
```

fresh candidate验证：backend=`1680 passed, 1 warning`；`npm ci`安装157 packages；
UI-state=`120 passed`；frontend build、docs governance、portfolio、Git fsck与clean
status通过；source-only archive为685 entries / 3,120,040 bytes / 0 forbidden，
SHA256=`58c226d0306b34ed0563044d08839d5fa30b84e31af4e4e1445450f9dfc6a9c0`。
private fresh-validation evidence SHA256=
`56b6267c754a638030093ef72e9a96af3c060d3e51885b915ce857b79b03a2fa`。

builder exact=`17 tests`，open-source/docs aggregate=`54 passed`，`py_compile`通过。
该结果完成local deterministic builder/probe，不完成final `candidate_built`：仍等待
用户public Git identity、authorized human Manual Review Ledger与最终visibility
批准。该能力不发布binary，也不改变Backend/Runtime/Tool/Evidence/Audit/5A行为。

## P1 AI Investigation Console UX/UI v2 Wave D5（2026-07-28）

完成Frontend Runtime Hygiene：

* 真实development console基线复现unconnected `useForm`和deprecated
  `InputNumber addonBefore`两个warning；Import四个Tab Pane在case同步前连接Form，
  Notebook两个`assume_year`控件使用accessible `Space.Compact`。
* fresh中文/英文Tab均为`0 warn / 0 error`；4个Import Form与2个settled
  `assume_year` control存在，中文`1366×768`、英文`1366×768`、中文刷新后
  `1440×900`均满足`scrollWidth <= clientWidth`。
* Vite真实分离React、Ant Design leaf workbench、RC/theme、icons、XYFlow和utility；
  未设置`chunkSizeWarningLimit`。production build从约`1,734.66 kB`单JS chunk变为
  8个JS chunk，最大`vendor-antd=479,309 bytes`，无large/circular/empty chunk
  warning。
* 新增`npm run check:bundle`：对source或指定portable asset目录执行
  `< 500,000 bytes`和required chunk group hard Gate。production preview加载7个
  modulepreload vendor chunks与application entry，console无warning/error。

验证：

```text
frontend UI-state = 123 passed
frontend build = pass / no build warning
source bundle Gate = pass / 8 chunks / max 479,309 bytes
portable copied-assets bundle Gate = pass / exact same inventory
focused docs/portfolio pytest = 15 passed
docs governance / portfolio validator = pass
```

portable证据只来自`-SkipPyInstaller -SkipPythonRuntime`轻量source package build，
不是embedded runtime/full smoke/release checkpoint。该切片不改Backend、Runtime、
exact 30-tool boundary、Evidence/Audit authority、5A、Case路径、physical
cross-host、public visibility或binary Gate。

## P1 Runtime Customer Request Pack Generate Tool v1（2026-07-28）

新增exact第31个Runtime Tool `customer_request_pack_generate`，关闭以下AI主控闭环
断点：

```text
blocking Task + structured Field Action
  -> Customer Request Pack
  -> staged customer reply / Evidence import
  -> Evidence-gated task_resume
```

Tool使用strict `EmptyInput`并由服务端绑定current Case，不接受path、模板、Task /
Evidence IDs、自由报告正文或Case override。实现复用existing
`save_customer_request_pack_artifact()`与`report.request_pack.saved` Audit，成功只
返回Markdown/JSON两个portable ArtifactRefs、exact一个existing Audit ref与bounded
advisory metadata。Request Pack不创建Evidence、Claim、Graph、Task、Command或
confirmed fact，不调用LLM，不自动发送文件、导入客户回复或恢复Task。

Request Pack builder对完整payload递归应用existing system-secret redaction；即使
MiniMax API Key被误贴进Task title、blocker或Field Action，也不进入返回payload、
Markdown、JSON或Runtime ToolOutcome。该保护只覆盖TraceUSB system secrets，不等于
默认客户数据脱敏或通用DLP。

completed durable replay不重复写文件或Audit；writer开始后、Artifact authority
检查或Runtime completion persistence出现不确定性时，Tool保持`outcome_unknown`、
撤销session且不自动重试。canonical Registry、MCP annotations/config/protocol和
packaged namespace均为exact 31，单Turn领域step budget仍为10。

验证：

```text
focused aggregate = 334 passed, 1 warning
backend full = 1685 passed, 1 warning
frontend UI-state = 123 passed
frontend production build / bundle Gate = pass
source-home dedicated Request Pack probe = pass
packaged dedicated Request Pack probe = pass
packaged report/timeline/traceability/egress/EVTX regression probes = pass
fresh pinned Runtime bridge = pass / 14 model requests
portable full smoke = pass
strict manifest = 4981 files / 0 missing / 0 mismatch / 0 unexpected
```

唯一warning仍为既有Starlette/httpx deprecation。本切片只证明本机与packaged
synthetic路径，不证明客户实际收到或回复Request Pack、邮件/Teams/Slack/工单自动
发送、真实客户Evidence、authenticated operator/RBAC、physical cross-host、
code signing、binary readiness或repository public visibility。

## P1 Runtime IOC Candidate Promotion Tool v1（2026-07-28）

新增exact第32个Runtime Tool `ioc_candidate_promote`，关闭Evidence import已经产生
deterministic `ioc_summary`、但AI主控仍需操作员手工跳转Graph UI才能登记candidate
的闭环断点。

Tool输入只允许一个current-Case Evidence ID、closed
`ipv4/domain/url/hash/email` type与Evidence `ioc_summary`中的exact candidate。
执行前重新验证Evidence membership、canonical path、size与SHA256；Graph
`ClueNode(status=candidate)`创建/merge与`ioc.promoted_to_graph` Audit在同一
`BEGIN IMMEDIATE` transaction提交，再mirror existing Audit。completed replay不
重复mutation；mirror/completion uncertainty保持`outcome_unknown`并禁止自动重试。

该动作只登记Evidence-backed candidate，不查询IOC reputation，不创建Claim、
Task、Command、Evidence或confirmed fact，也不证明恶意性、主机感染或incident
attribution。

验证：

```text
focused aggregate = 335 passed, 1 warning
source-home dedicated IOC promotion probe = pass / all 11 markers true
backend full = 1695 passed, 1 warning
frontend UI-state = 123 passed
frontend production build / bundle Gate = pass
clean embedded portable build = pass
packaged dedicated IOC promotion probe = pass / all 11 markers true
packaged Request Pack/report/timeline/traceability/egress/EVTX regressions = pass
fresh pinned Runtime bridge = pass / 14 model requests
portable full smoke = pass
strict manifest = 4985 files / 0 missing / 0 mismatch / 0 unexpected
shipped key-source SHA256 = 14 / 0 mismatch
```

31→32 current-facing marker和Tool order已同步。唯一warning仍为existing
Starlette/httpx deprecation。本切片只证明本机与packaged synthetic路径，不证明IOC
reputation或恶意性、主机感染、真实客户Evidence、authenticated operator/RBAC、
physical cross-host、code signing、binary readiness或repository public visibility。

## P1 Runtime IOC-to-Conclusion Golden Scenario v1（2026-07-28）

不新增第33个Tool，不修改冻结的`human-ai-field-ir-001`。新增独立真实pinned
Runtime synthetic scenario，在单Turn内固定执行：

```text
staged_attachment_list
-> evidence_import_staged_batch
-> ioc_candidate_promote
-> triage_correlation_analyze
-> claim_propose
-> investigation_review_generate
-> final_report_draft_generate
```

后续参数全部解析前一步真实ToolOutcome；Claim只允许confirmed
`independent_security_finding`，并同时引用promotion与correlation durable
ToolCall/Evidence authority。Turn完成后复用production
`reconcile_case_runtime_graph()`，保留candidate node并投影confirmed independent
finding；不得生成IOC恶意性、感染、incident attribution或confirmed source-host
edge。

release smoke新增封闭`traceusb.test_codex_provider_script.v1`，使真实
`TraceUSB.exe`默认Runtime HTTP与portable Agent Chat不依赖live MiniMax额度/网络。
正常launcher不继承该环境；test-only脚本必须显式注入、bounded、terminal、验证真实
translated request/Tool result/secret boundary。它只替代provider stream，不替代
pinned Runtime、Gateway、HTTP MCP、Command或durable writers。

验证：

```text
Golden focused = 339 passed, 1 warning
test provider / composition / launcher / packaging focused = 92 passed
backend full = 1707 passed, 1 warning
frontend UI-state = 123 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
source async HTTP Command without live MiniMax key = pass / exactly once
source pinned Golden = pass / 8 model requests / 7 durable steps
clean embedded portable build = pass
packaged Agent Runtime smoke = pass / all required markers true
packaged Golden = pass / 8 model requests / 7 durable steps
portable full smoke = pass
strict manifest = 4988 files / 0 missing / 0 mismatch / 0 unexpected
```

唯一warning仍为existing Starlette/httpx deprecation。该结果只证明本机
source/packaged synthetic闭环，不是live provider、真实客户Evidence、physical
cross-host、authenticated operator/RBAC、code signing、binary readiness或public
visibility证据。

## P1 Runtime Static File Sample Analyze Tool v1（2026-07-28）

新增canonical `file_sample` Evidence source type与exact第33个Runtime Tool
`file_sample_analyze`。Import改为binary-safe preview，不经过UTF-8 loader、不在
Import阶段扫描binary IOC，Paste text入口同时排除该source type。

Tool只消费一个显式current-Case `file_sample` Evidence，并在Case/path/size/SHA256
完整性Gate后使用Python stdlib离线读取。输出包括：

* SHA256、SHA1与MD5 compatibility identifiers；
* whole-file Shannon entropy；
* bounded PE32/PE32+ machine、timestamp、entry point、image、subsystem；
* bounded section metadata/entropy、RWX observation、overlay bytes；
* certificate table presence/range；不验证Authenticode有效性；
* 前16 MiB printable ASCII/UTF-16LE strings中的bounded IPv4/domain/URL
  candidates；
* 明确Coverage、limitations、`sample_executed=false`、
  `external_lookup_performed=false`、`malware_confirmed=false`与
  `incident_attribution=false`。

该Tool不执行/加载样本，不解压归档，不调用MiniMax、YARA、杀毒引擎、
VirusTotal或外部情报，不返回payload、完整strings或absolute path，不写
Graph/Task/Command/Claim/derived artifact。Entropy、RWX、overlay、证书表、PE异常
与IOC candidate均只是advisory observation。

当前本机验证：

```text
focused aggregate = 291 passed, 1 warning
post-hardening analyzer/runtime focused = 164 passed, 1 warning
runtime config/protocol repair regression = 77 passed
backend full = 1717 passed, 1 warning
frontend UI-state = 124 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
clean embedded portable build = pass
Agent Runtime smoke = pass
existing packaged Runtime probes = pass / exact 33
portable full smoke = pass
runtime file-sample markers = 7 / 7 true
strict manifest = 4990 files / 0 missing / 0 mismatch / 0 unexpected
supplemental live MiniMax-M3 namespace sanity = one-tool pass / three-tool retry pass
```

唯一warning为existing Starlette/httpx deprecation。Agent Runtime smoke首次
cleanup observation出现短暂false；3秒后确认无残留process/listener，clean retry
全部通过，记录为瞬时cleanup timing observation而非隐藏失败。上述主要Gate只证明
本机synthetic source/packaged闭环，不是真实恶意样本、真实客户Evidence、
不同物理主机、code signing或public visibility证据。

额度恢复后的补充live provider sanity使用synthetic empty Case：单Tool
`case_status_read`完成；三ToolInvestigation probe首次在前2个Tool durable completed后
收到generic `runtime_error`，新Case重试后按
`evidence_search -> task_create -> investigation_review_generate` 3/3完成并pass。
它证明当前MiniMax-M3与exact 33 translated namespace可进行受控Runtime编排，但没有
实际消费`file_sample_analyze`，因此不写成该新Tool的live provider验证。

## P1 Runtime DNS Log Analyze Tool v1（2026-07-29）

新增canonical `dns_log` Evidence source type与exact第34个Runtime Tool
`dns_log_analyze`。Import支持path、browser upload、Paste及Runtime staged
single/batch；v1只消费bounded UTF-8 CSV或JSONL，不猜测vendor plain text。

Tool在1–8个显式current-Case `dns_log` Evidence完整性Gate后离线解析，输出：

* per-Evidence format、bytes/lines/parsed/skipped、timestamp与complete/truncated
  Coverage；
* bounded query count、unique client/query、qtype/rcode、top queries与NXDOMAIN；
* canonical domain/IPv4 exact query hints、0-hit/no-historical-absence语义；
* 最多64项Evidence-anchored structured observations。

未知字段、raw line、absolute path、credential、完整文件与自由verdict不进入
ToolOutcome。Tool不做外部DNS、WHOIS、reputation、DoH/DoT、PCAP payload dissector，
不写Evidence/Graph/Task/Command/Claim/Audit/Artifact，也不生成恶意性、感染或
incident attribution。

最终验证：

```text
service focused = 11 passed
focused aggregate = 277 passed, 1 warning
DNS + Registry focused = 65 passed
probe/build/smoke helper focused = 91 passed
backend full = 1734 passed, 1 warning
frontend UI-state = 125 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
clean embedded portable build = pass
Agent Runtime smoke = pass
existing packaged Runtime probes = 7 / 7 pass / exact 34
portable full smoke DNS markers = 8 / 8 true
strict manifest = 4992 files / 0 missing / 0 mismatch / 0 unexpected
ports 8765/8766 listeners = 0
```

唯一warning仍为existing Starlette/httpx deprecation。上述结果只证明本机synthetic
source/packaged路径；不是真实客户DNS、vendor日志兼容、live MiniMax消费、physical
cross-host、code signing或public visibility证据。

## P1 Offline Investigation Handoff v1（2026-07-29）

新增operator-facing Offline Investigation Handoff export/list/download/restore。外层
固定7-member ZIP提供开放JSON、双语README、Case Archive manifest与完整嵌套
`traceusb.case_archive.v1`；Raw Evidence、截图和Command输出只在嵌套Archive中保存
一次。History为append-only并在download前复核Audit/SHA256，restore执行bounded
staging、固定allowlist、size/ratio/hash/identity/same-version Gate和existing Case
409 reject-existing。

Console提供compact export，Notebook提供完整history/download，Settings提供restore；
中英文覆盖确认、loading、empty、ready/degraded、409与通用错误。Handoff不调用LLM、
不执行新Command、不写Graph/Task/Evidence/Claim/fact，不把外部AI narrative导入
authority。为避免active ToolCall自引用与hash递归，v1不新增Runtime Tool，
canonical Registry保持exact 34。

最终验证：

```text
Handoff backend focused = 14 passed, 1 warning
Handoff + smoke helper/contracts = 74 passed, 1 warning
docs/static/Handoff aggregate = 88 passed, 1 warning
backend full = 1752 passed, 1 warning
frontend UI-state = 129 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
browser bilingual/modal/history/409/overflow QA = pass
clean embedded portable build = pass
packaged Handoff dedicated probe = pass / all 17 required markers true
Agent Runtime smoke = pass / exact 34 boundary unchanged
portable full smoke Handoff markers = all expected status/true
strict manifest = 4996 files / 0 missing / 0 mismatch / 0 unexpected
```

Portable full smoke先在secondary Home执行Handoff restore，验证Evidence/Command
bytes、路径重写与双Audit，再删除该Case并在同一Home继续既有Case Archive restore；
因此两个恢复Gate没有互相遮蔽。Smoke/probe后Case、Handoff、Case Archive、secondary
Home与`_rt`均按owned containment清理。

上述结果是本机source/packaged synthetic evidence。真实不同物理Windows主机
cross-host、真实客户Case、跨版本迁移、加密/签名、authenticated operator、外部AI
发送与法律可采性仍未验证；本机/VM恢复不能替代physical cross-host声明。

## P1 Runtime PCAP Protocol Analyze Tool v1（2026-07-29）

新增exact第35个Runtime Tool `pcap_protocol_analyze`，与既有stdlib-only
`pcap_analyze`并存。Tool只接受一个显式current-Case `packet_capture` Evidence ID、
`packet_start`和bounded IP/domain/port hints；模型不能提交path、executable、CLI
argument、display filter、field、preference或资源上限。

Tool在Evidence membership、canonical portable path、SHA256、reparse/tamper Gate后，
使用server-owned locked TShark 4.6.7 x64 Tool Pack和固定54个EK fields，按20,000
packet page、250,000 scan boundary与250,001 sentinel返回：

* protocol count、TCP/UDP flow、ARP与ICMP aggregate；
* DNS query/answer、TLS SNI/version/cipher和HTTP request/response observation；
* exact IP/domain/port hint match；
* page、EOF、has_more、next_packet_start、scan boundary和reassembly limitation
  Coverage。

specialized process runner固定no-shell argv、isolated environment、kill-on-close Job、
120秒timeout、960 MiB soft / 1 GiB hard commit、64 MiB stdout、256 KiB stderr及
1 MiB line bound。Tool不返回raw packet/payload/stream、absolute path、raw stderr或
自由异常；不创建领域Evidence、Artifact、Audit、Graph、Task、Command、Claim或Report。
external parser process如实投影`executes_command=true`，completed replay不重跑engine。
Pack missing明确`blocked/tool_pack_unavailable`；integrity、timeout、cancel、memory、
output或schema failure丢弃partial rows，不能伪装成completed 0-hit。

Tool Pack固定44 files / 115,217,362 bytes、37/37 reachable PE closure、31个system
dependencies和exact source/hash/provenance。首次GitHub source-only树和最终portable
不包含TShark executable/DLL；本地Pack只由显式preparation流程从可信官方4.6.7 x64
目录组装，未来binary分发继续走GPL/license/source/provenance/signing独立Gate。

最终验证：

```text
focused Runtime / parser / resource / exact-35 contracts = pass
actual boundary + 250k stress Gates = 3 / 3 pass
backend full = 1803 passed / 3 skipped / 1 warning
frontend UI-state = 131 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
fresh-home browser QA = zh-CN + en-US / 1280x720 + 1440x900 / no overflow
fresh-home pre-Case requests = no case-bound API / no phantom cases directory
docs governance / compileall / 9 PowerShell parsers / diff / secret-binary scan = pass
clean embedded + pinned Agent Runtime portable build = pass
source-only portable full smoke = pass / Pack missing blocked / not zero-hit
prepared Pack packaged actual-engine probe = pass / engine exactly once
existing packaged Runtime regression probes = 8 / 8 pass / exact 35
Agent Runtime smoke = pass / process tree cleanup complete
Windows 10 19045 without Npcap = version/parse/DNS/HTTP/TLS pass
final strict manifest = 5005 files / 0 missing / 0 mismatch / 0 unexpected
final portable hygiene = only cases/.keep + config/local.env.example / 0 pyc/auth/Pack
ports 8765/8766 listeners = 0
```

backend的3个skip是需要显式启用的重型Pack/boundary/stress测试，已在本切片独立运行并
通过；唯一warning仍为existing Starlette/httpx deprecation。Browser QA同时修复零Case
时默认demo ID及可写read session创建phantom `case.db`的问题：无可读Case时
`active_case_id=null`，Confirmation、Action Approval和Attachment list使用统一SQLite
read-only session；前端只挂载First-run、Scenario与Settings/restore入口，Scenario
创建后才持久化Active Case并进入完整Console。已知Runtime Settings warning在中文和
英文界面均使用确定性本地化，不直接回显未知backend内容。

Windows 10证据来自VMware Guest，无Npcap service/DLL，并在完成后停止VM、恢复
`clean-win10-22h2-tools` snapshot；只允许声明virtual-host/cross-OS-instance verified。
真实客户PCAP、不同物理主机、public TShark binary、code signing、文件提取、TLS解密、
IDS verdict、恶意性、感染和incident attribution仍未验证。DNS/TLS/HTTP observation、
hint match与0-hit都不是confirmed fact或历史absence证明。

## P1 Runtime Windows Host Structured Collection v1（2026-07-29）

新增exact第36个Runtime Tool `windows_host_collect`。模型只允许提交strict `{}`；
服务端在current Windows 10 / Windows 11 host依次执行三个versioned、server-owned、
fixed read-only PowerShell collector：

* process：`Get-CimInstance Win32_Process`，最多5,000行；
* TCP connection：`Get-NetTCPConnection`，最多20,000行；
* service：`Get-CimInstance Win32_Service`，最多10,000行。

三个collector在任何Command前完成Action Policy digest preflight，在
`commercial_5a`均为`AUTO_COLLECT`；实际执行继续经过现有Command Executor、Job Object、
timeout/cancel、secret isolation与current-Case authority。每个terminal collector保留
exact CommandRecord、raw stdout/stderr、Command Evidence与Command Audit；成功section
再生成canonical `windows_process` CSV、`windows_netstat` CSV或`windows_services`
JSON，最后生成`windows_host_collection_manifest`。process/network Evidence可直接被
`triage_correlation_analyze`消费，service Evidence可被`persistence_analyze`消费。

Runtime Run/Step/ToolCall必须仍为matching current-Case `RUNNING`，tool/version/category
和strict arguments一致；phantom authority、跨Case/path、tamper、Command/Evidence/Audit
drift、collision和reparse均fail closed。partial保留成功Evidence并明确缺失section；
三项known failure返回failed manifest；cancel/timeout或post-write authority无法证明时
返回`outcome_unknown`且不自动重试。completed adoption复核全部Command/Evidence/Audit、
manifest、hash与Coverage，exact replay不再次执行collector。

ToolOutcome只返回bounded host/snapshot window、section status/count/has_more、
Evidence/Command/Audit refs、Coverage与limitations；不返回raw command line、service
path、absolute path、stderr或任意secret。采集成功、空snapshot、PID join、has_more或
Coverage都不是主机安全、感染、恶意性或incident attribution结论。

最终验证：

```text
focused service / Registry / MCP / Runtime / policy contracts = 348 passed / 1 warning
backend full = 1832 passed / 3 skipped / 1 warning
frontend UI-state = 132 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
Windows 11 source dedicated real collection probe = pass / local host data cleaned
Windows 10 Pro 19045 PowerShell 5.1 virtual-host probe = 16 / 16 markers pass
AI Console browser QA = zh-CN + en-US / 1366x768 / no overflow / 0 console warning/error
clean embedded + pinned Agent Runtime portable build = pass
dedicated packaged Windows Host probe = pass
existing packaged Runtime regression probes = 8 / 8 pass / exact 36
Agent Runtime smoke = pass / process tree cleanup complete
source-only portable full smoke = pass
docs governance / compileall / 9 PowerShell parsers / diff / secret-binary scan = pass
final strict manifest = 5009 files / 0 missing / 0 mismatch / 0 unexpected
final portable hygiene = only cases/.keep + config/local.env.example / 0 pyc/auth/local.env/Pack
ports 8765/8766 listeners = 0
```

backend三个skip是显式平台/heavy Gate，相关Windows/TShark boundary与stress已独立验证；
唯一warning仍为existing Starlette/httpx deprecation。Windows 10证据来自VMware Guest，
完成后删除临时payload/Case/output、恢复`clean-win10-22h2-tools` snapshot并停止VM；
只允许声明virtual-host/cross-OS-instance verified。不同物理Windows主机、真实客户主机、
authenticated operator/RBAC、code signing、tamper-resistant enforcement、法律可采性
和public Windows binary仍未验证。

## P1 Runtime Safe Archive Inventory v1（2026-07-29）

新增exact第37个Runtime Tool `safe_archive_inventory`与canonical
`archive_file` Evidence source type。Browser Upload与Path Import可把ZIP作为单一
binary Evidence保全；Paste Text明确拒绝`archive_file`。Import只返回format、byte
size和ZIP central-directory recognition，不读取member content、不生成IOC/Graph/
Claim/Task或事实。

Runtime模型只提交一个current-Case Evidence ID。服务端以同一verified handle复核
Case membership、canonical portable path、private regular file、size和SHA256，并只
读取single-disk ZIP/ZIP64 central directory。Hard bounds覆盖1 GiB archive、16 MiB
central directory、10,000 member、4,096-byte单名与2 MiB总名；declared expansion
threshold覆盖2 GiB单member、8 GiB总大小与200倍ratio，但永不触发解压。

Tool投影bounded member path/kind/size/method/CRC metadata、unsafe path、
exact/casefold/Unicode NFC collision、encryption、unsupported compression、link、
nested candidate、Coverage、extraction blockers和limitations。malformed、truncated、
multi-disk、hard-bound、cross-Case、wrong-source、tamper与reparse均controlled
fail closed。它不读取payload、不提取、不执行、不递归、不破解密码、不调用LLM/网络，
也不写领域Evidence、Artifact、Audit、Graph、Task、Command、Claim或Report；
completed exact replay不重新打开已变化的Archive。

最终验证：

```text
focused parser / Evidence Gate / Registry / Runtime / Console = 381 passed / 1 warning
backend full = 1851 passed / 3 skipped / 1 warning
frontend UI-state = 134 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
source dedicated synthetic probe = pass / all required markers true
clean embedded + pinned Agent Runtime portable build = pass
packaged Safe Archive dedicated probe = pass
existing packaged Runtime regression probes = 8 / 8 pass / exact 37
packaged Windows Host regression = pass / owned snapshot cleaned
Agent Runtime smoke = pass / process tree cleanup complete
source-only portable full smoke = pass / Safe Archive markers true
docs governance / compileall / 9 PowerShell parsers / diff / secret-binary scan = pass
AI Console + Import browser QA = zh-CN + en-US / 1280x720 + 1440x900
browser horizontal overflow = 0 / console warning-error = 0
final strict manifest = 5012 files / 0 missing / 0 mismatch / 0 unexpected
final portable hygiene = only cases/.keep + config/local.env.example / 0 pyc/auth/local.env/Pack
```

backend三个skip是既有显式平台/heavy Gate；唯一warning仍为existing
Starlette/httpx deprecation。Browser QA使用本机synthetic 13-member ZIP，覆盖长Unicode
path、unsafe parent path、link、nested/encrypted/unsupported metadata及三类collision；
所有截图和summary只保存在ignored release checkpoint，不进入source release。

文件名、扩展名、加密标记、collision、CRC metadata、0 member和parser success都不是
恶意性、安全性、感染或incident attribution结论。真实客户Archive、member内容/CRC/
签名验证、RAR/7z/CAB/ISO、密码破解、递归提取、YARA/沙箱、physical cross-host、
authenticated operator/RBAC、code signing与public Windows binary仍未验证。

## P1 Runtime Windows Persistence Structured Collection v1（2026-07-29）

新增exact第38个Runtime Tool `windows_persistence_collect`。模型只提交strict空对象；
服务端在current Windows host固定执行Scheduled Tasks、Startup Commands、Run /
RunOnce Registry和WMI permanent subscription四个只读PowerShell 5.1 collector。
每条collector都通过current-Case Runtime authority、Action Policy和existing Command
Executor，完整保留Command、raw stdout/stderr、Command Evidence与Command Audit；
成功section再生成canonical structured Evidence，最后生成collection manifest。

四个fixed profile在`commercial_5a`均为`AUTO_COLLECT`，但不能接受model-authored
command、path、limit、filter、credential或remote host。partial保留成功Evidence并
明确失败section；0项成功返回known failed；cancel/timeout或file/DB/Audit authority
无法证明时返回`outcome_unknown`且不自动重试。completed adoption复核四条Command/
Evidence/Audit链、derived Evidence、manifest/hash与collection Audit，exact replay
不再次执行collector。

`persistence_analyze`已增加canonical `windows_wmi_persistence`和
`windows_persistence_collection_manifest` source type；WMI filter/consumer/binding
只形成observation/advisory。Agent Console只投影section status/count/has-more、
Evidence/Command/Command Evidence/Audit refs、Coverage与limitations，不返回Task
action、Startup/Registry/WMI raw content、absolute path、stdout/stderr或secret。

最终验证：

```text
changed-surface focused = 446 passed / 1 warning
action + investigation + docs = 95 passed
backend full = 1894 passed / 3 skipped / 1 warning
frontend UI-state = 135 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
dedicated source/package Persistence probes = pass
existing packaged Runtime probes = 11 / 11 pass
Agent Runtime smoke = pass / process tree cleanup complete
portable full smoke = pass
strict manifest = 5018 files / 0 missing / 0 mismatch / 0 unexpected
Browser QA = zh-CN + en-US / 1280x720 + 1440x900
browser horizontal overflow = 0 / console warning-error = 0
```

Browser completed Run使用packaged本机真实四collector；partial/failed卡使用ignored
local synthetic visual harness。sanitized QA summary不记录真实hostname、SID、Registry/
WMI内容、Command output或Raw Evidence。最终portable只保留`cases/.keep`和
`config/local.env.example`，无`.pyc`、`auth.json`、`local.env`、TShark binary或QA
Case/provider残留。

采集成功、空section、Run key/WMI subscription存在、has-more、parser/analyzer match和
Coverage都不是主机安全、感染、恶意性或incident attribution结论。Windows 10 Guest
对新Tool的实际采集仍为pending；不得由PowerShell 5.1 parser tests、既有
`windows_host_collect`的Windows 10结果或本机package结果替代。不同物理主机、真实
客户主机、authenticated operator/RBAC、法律可采性、code signing、tamper-resistant
enforcement与public Windows binary仍未验证。

## P1 Runtime Windows Authenticode Analyze v1（2026-07-29）

新增exact第39个Runtime Tool `windows_authenticode_analyze`。模型只提交一个
current-Case `file_sample` Evidence ID；服务端验证Case membership、canonical
portable path、private regular handle、size与SHA256，并在执行前后复核相同Evidence
bytes。固定PowerShell 5.1脚本通过WinVerifyTrust执行cache-only primary embedded
signature验证；模型不能提交path、script、flag、certificate、trust store、timeout或
network参数。

v1不执行样本、不检查catalog signature、不检查revocation、不做network retrieval、
reputation、YARA或sandbox。ToolOutcome只返回trust status/HRESULT、主签名者bounded
certificate metadata、engine provenance、Coverage与limitations；不返回raw engine
output、host path或secret，也不创建Evidence、Artifact、Audit、Graph、Task、Command、
Claim、Report或confirmed fact。completed exact replay不重新运行WinTrust，新ToolCall
仍经过Evidence integrity Gate。

当前已验证：

```text
changed-surface focused = 463 passed / 1 existing warning
frontend UI-state = 136 passed
frontend production build = pass
Windows 11 native source probe:
  signed embedded Python = valid / 0x00000000
  harmless unsigned synthetic PE = not_signed / 0x800b0100
  byte-mutated signed Python = hash_mismatch / 0x80096010
exact39 / Job Object / script digest / replay / tamper / wrong-source = pass
secret / raw / path / fact / scratch / owned Case cleanup = pass
backend full = 1966 passed / 3 skipped / 1 existing warning
clean embedded package / dedicated probe = pass
existing packaged Runtime regressions = 12 / 12 pass
Agent Runtime / portable full smoke = pass
strict manifest = 5022 / 0 missing / 0 mismatch / 0 unexpected
Browser QA = zh-CN + en-US / 1280x720 + 1440x900
browser horizontal overflow = 0 / console warning-error = 0
```

上述结果证明Windows 11本机source/package synthetic release-hardening路径；不替代
Windows 10 Guest或不同物理主机验证。`valid`只表示当前Windows主机在本次离线、
cache-only、embedded-only条件下
接受签名，不表示文件安全、发布者已获客户组织认可或事件归因成立；`not_signed`也不
表示恶意。Windows 10 Guest、真实客户样本、catalog/revocation/timestamp/nested
signature、physical cross-host、authenticated operator/RBAC、code signing和public
Windows binary仍未验证。

## P1 Runtime Image OCR Analyze v1（2026-07-30）

新增exact第40个Runtime Tool `image_ocr_analyze`。模型只提交一个current-Case
`image_file` Evidence ID；服务端验证Case membership、canonical portable path、
private regular handle、size、SHA256、PNG/JPEG magic、dimension与pixel bounds，并在
OCR前后复核同一Evidence bytes。固定PowerShell 5.1脚本通过Windows内置
`Windows.Media.Ocr`使用current-user recognizer language，不联网、不下载language/
model，也不接受模型提交path、language、script、decoder或timeout。

ToolOutcome只返回bounded识别文本、line/word region、recognizer language、Coverage、
limitations与OCR-derived IOC candidate；不返回raw image、engine stdout/stderr、host
path或secret，也不创建Evidence、Artifact、Audit、Graph、Task、Command、Claim、
Report或confirmed fact。completed exact replay不重新运行OCR；blocked/failed/cancel/
timeout不伪装为completed 0-text。

当前source/package/portable验证：

```text
changed-surface focused = 533 passed / 1 existing warning
backend full = 2047 passed / 3 skipped / 1 existing warning
frontend UI-state = 137 passed
frontend production build = pass
Windows 11 native source/package PNG/JPEG = pass
Chinese/English + IPv4/domain candidates + word rectangles = pass
exact40 / Job Object / script digest / replay / tamper / wrong-source = pass
secret / raw / path / fact / scratch / owned Case cleanup = pass
dedicated packaged OCR probe = 16 / 16 pass
existing packaged Runtime probes = 13 / 13 pass
Investigation Handoff probe / Agent Runtime / portable full smoke = pass
strict manifest = 5026 / 0 missing / 0 mismatch / 0 unexpected
zh-CN/en-US completed at 1280x720 and 1440x900 = pass
zero-text / blocked / failed / truncated-long Browser QA = pass
portable hygiene / listener cleanup = pass
```

Browser QA发现并修复`decode_failed`错误复用missing-language提示的产品缺陷；最终
failed状态只显示decode/format guidance，blocked language状态只显示host/language
capability guidance，所有验证状态console warning/error为0且无横向溢出。

上述结果只证明Windows 11本机source/package synthetic路径。OCR文字、region、
candidate、0 text、0 hit和completed都不是原图事实、恶意性、主机感染或incident
attribution。Windows 10 Guest、真实客户截图、layout/table reconstruction、
handwriting、high-accuracy OCR Pack、physical cross-host、authenticated operator/
RBAC、code signing和public Windows binary仍未验证。

## P1 Runtime Registry Hive Analyze v1（2026-07-30）

新增exact第41个Runtime Tool `registry_hive_analyze`。模型只提交一个current-Case
primary `registry_hive` Evidence ID与1–8个exact logical key path；服务端验证Case
membership、canonical portable path、private regular handle、size、SHA256与`regf`
header，并在执行前后复核Evidence、locked Pack和fixed helper完整性。

parser固定为Apache-2.0
`python-registry@e649a288b8c62e341eee4a6b95a1337a41c1c163` exact 5-file
source closure，在`python -I -S`、Windows Job Object及固定timeout/memory/output
边界中运行。ToolOutcome只返回bounded REGF/header/recovery metadata、requested key
found/missing、direct subkeys、typed values、binary length/SHA256、Coverage和
Registry-string-derived IOC candidate；不返回raw Hive、raw binary、host path、完整
internal hive path或secret，也不写领域状态。completed replay不重新运行parser。

最终source/package/portable验证：

```text
changed-surface focused = 341 passed / 1 existing warning
backend full = 2077 passed / 3 skipped / 1 existing warning
frontend UI-state = 138 passed
frontend production build / bundle Gate = pass
source dedicated actual-engine probe = pass
Windows 11 OS-owned NTUSER.DAT root/Run/missing = pass
Evidence / Pack / helper integrity = pass
python -I -S / Job / memory / output / replay = pass
tamper / wrong-source / secret / raw / path / fact / cleanup = pass
clean embedded package + prepared Pack actual-engine probe = pass
existing packaged Runtime probes = 15 / 15 pass
Agent Runtime / IOC-to-Conclusion Golden = pass
final clean source-only Registry/TShark Pack absent = pass
Registry readiness missing / support files / sanitized response = pass
portable full smoke / runtime_tool_boundary_exact_41 = pass
strict manifest = 5034 / 0 missing / 0 mismatch / 0 unexpected
zh-CN/en-US at 1280x720 and 1440x900 = pass
completed / missing / dirty / blocked / failed / truncated-long Browser QA = pass
browser horizontal overflow = 0 / console warning-error = 0
portable hygiene / listener cleanup = pass
```

v1只读取primary Hive，不应用`.LOG1/.LOG2`；dirty base Hive必须显示可能陈旧或不一致。
Run key、missing key、IOC candidate、0 hit和parser success都不是恶意性、主机感染、
persistence成立或incident attribution。Windows 10 Guest、真实客户Hive、
transaction-log recovery、physical cross-host、authenticated operator/RBAC、
code signing和public Windows binary仍未验证或未实现。

## P1 Runtime YARA-X Scan v1（2026-07-30）

新增exact第42个Runtime Tool `yara_x_scan`。模型只提交distinct current-Case
`file_sample`与`yara_ruleset` Evidence ID；服务端验证Case membership、canonical
portable path、private regular handle、size、SHA256与source type，并在执行前后复核
sample、Ruleset Pack、locked Engine Pack和fixed helper完整性。

Engine固定为YARA-X v1.19.0 exact Windows CLI closure。Ruleset必须是
`traceusb.yara_ruleset_pack.v1`，包含strict manifest、license、rule source hash和
operator provenance declaration；include、未批准module、unsafe ZIP、ambiguous
directive、BOM/NUL/invalid UTF-8和超限输入均fail closed。模型不能提交executable/
rules path、inline rule、任意CLI、include/module/external variable、namespace/tag
filter或resource参数。

Tool在server-owned scratch、fixed CLI、Windows Job Object与固定timeout/memory/output/
match/string-anchor边界中运行。ToolOutcome只返回bounded engine/ruleset provenance、
matching rule、namespace、meta/tags、string identifier/offset/length anchor、Coverage
与limitations；不返回raw sample、raw rule、matched bytes、compiler stderr、host path
或secret，也不写Evidence、Artifact、Audit、Graph、Task、Command、Claim、Report或
confirmed fact。completed replay不重新运行engine。

当前source/package验证：

```text
YARA / Readiness / Import / Console focused = 138 passed / 1 existing warning
Runtime / MCP / projector / helper aggregate = 395 passed / 1 existing warning
YARA / dedicated probe focused = 127 passed
frontend UI-state = 139 passed
frontend production build / bundle Gate = pass
source prepared Engine Pack actual hit/no-hit = pass
clean embedded package explicit offline prepare + actual hit/no-hit = pass
sample/ruleset/Engine/helper integrity and reverse Evidence-ID order = pass
Job / timeout / memory / output / completed replay = pass
tamper / wrong-source / invalid / compiler / missing-Pack = pass
secret / raw / path / fact / scratch / Case / prepared-Pack cleanup = pass
strict package manifest = 5044 / 0 missing / 0 mismatch / 0 unexpected
backend full = 2163 passed / 3 skipped / 1 existing warning
existing packaged Runtime probes = 15 passed
packaged Agent Runtime / IOC-to-Conclusion Golden / portable full smoke = pass
zh-CN 1280x720 / en-US 1440x900 Browser QA = pass
YARA card horizontal overflow / Browser console warning-error = 0 / 0
```

最终source-only portable不携带`yr.exe`、prepared YARA-X Engine Pack、第三方ruleset或
synthetic Ruleset Pack。YARA match/no-match、compiler success和0 hit均不是恶意性、
主机感染、安全性或incident attribution。Windows 10 Guest、真实客户样本/Ruleset、
ruleset来源真实性/规则质量/license compatibility、physical cross-host、
authenticated operator/RBAC、code signing和public YARA-X binary仍未验证。

7. **MiniMax secret boundary**：任何 UI、日志、报告、README、manifest 或 artifact 都不得显示 `MiniMax_API_KEY` 明文。

## P1 First-Run Case Bootstrap & Authorization Scope v1（2026-08-01）

本切片把首次启动从“只能继续 demo / restore”推进到真实案件入口，并在进入 AI
Investigation Console 前建立服务端可复核的 operator workflow authority。它不新增
Runtime Tool，不改变 exact 42-tool Registry，不调用 MiniMax、不执行 Command，也不把
授权声明或调查目标升级为 Evidence、Claim、Graph、Task 或 confirmed fact。

实现要点：

* `POST /api/cases` 使用 strict create-only wrapper；Case ID、名称和客户名称做
  Unicode NFC、长度与 control/format 字符校验，已有目录/文件/Case 返回 `409`，失败
  清理只针对本次独占创建的 canonical Case root。
* `GET/POST /api/cases/{case_id}/bootstrap` 读写 `traceusb.case_bootstrap.v1`。
  DB 中的 `case.bootstrap.completed` Audit 是 durable authority，`audit.log` 只作
  mirror；exact replay 幂等、不同 payload 追加声明、mirror failure 可用同一 payload
  修复。
* 服务端快照当前 Action Policy profile；响应显式声明 side effects，不返回系统 secret。
* UI 默认先显示 First-Run Experience：Environment Check → Continue/Create/Demo/
  Restore → Authorization & Objective → Evidence → AI Console。bootstrap 未完成或
  authority 读取失败时完整 case workspace fail closed；完成后调查目标只预填 composer，
  不自动发送。
* AI Console 在 Case 刷新或重开后等待 Run History 完成；仅当当前 Case 没有 active
  Run 或可用 terminal Run、composer 为空且用户尚未输入时，才从 durable bootstrap
  authority 恢复 `investigation_objective`。已有历史、History error、Case 切换或用户
  输入均不会被覆盖；恢复不自动发送、不创建 Run/Task/Evidence/Claim，也不调用 MiniMax。

本切片最终验证：backend `test_case_bootstrap.py` 与 runtime settings 回归共
`23 passed / 1 existing warning`；frontend UI-state=`141 passed`，TypeScript/Vite
production build与500,000-byte bundle Gate通过；clean embedded portable smoke通过，
strict package manifest=`5046 files / 0 missing / 0 mismatch / 0 unexpected`；backend
full=`2175 passed / 3 skipped / 1 existing warning`。双语 Browser QA覆盖zh-CN与en-US、
1280×720与1440×900、Create/duplicate/bootstrap/Evidence/Console/restore路径；真实
Browser console warning/error=`0/0`且无横向溢出。修复了First-Run完成后重复同值`setCaseId`
导致主控永久Skeleton的真实QA缺陷。该切片不新增Runtime Tool、MiniMax调用或Command，
只允许声明local/source/packaged synthetic verified；真实客户、physical cross-host、
code signing与public Windows binary仍未验证。

## P1 AI Investigation Mission Control Read Projection v1（2026-08-01）

本切片在既有 Notebook / Runtime Run / Evidence / Claim / Task / Audit authority 之上
增加 Case-bound `traceusb.mission_control.v1` deterministic read projection。它不创建
Mission 持久化表、不新增 Runtime Tool、不调用 MiniMax、不执行 Command，也不写入 Case
领域状态；`phase`、`status`、coverage、blocker 和 `next_actions` 全部明确标记为
advisory / not confirmed fact。

* `GET /api/cases/{case_id}/mission` 返回同一 Case 的 Mission snapshot；Notebook 同时
  暴露 `mission`，保证 Console 和 Notebook 使用同一份 authority projection。
* bootstrap objective 从 `case.bootstrap.completed` Audit 读取；pending 或 invalid
  authority 只返回 warning，不从浏览器状态或模型叙事构造替代目标。
* Run History 复用现有 strict terminal artifact/hash mapper；`interrupted` 只投影为
  `outcome_unknown` workflow blocker，不代表安全事实。
* verified Claim 只统计 Graph 中 `confirmed_fact=true` 且带 `claim_id` 的 projection；
  普通 IOC/资产节点、0 hit、negative observation 和 heuristic 不计入 confirmed Claim。
* Console 在 composer 前展示双语 Mission header、objective、phase/status、coverage、
  blocker、pending Confirmation/Approval 和 advisory next action；刷新不会自动发送、
  不创建 Run，也不执行命令。

本切片的完整 backend/frontend/build/portable/browser 证据已在本地复核：Mission focused=`5
passed / 1 warning`，Case/Notebook/packaging adjacent=`42 passed / 1 warning`，frontend
UI-state=`142 passed`，TypeScript/Vite build与bundle Gate通过（最大 chunk `498237 < 500000`），
clean embedded portable smoke=`5048 files / 0 missing / 0 mismatch / 0 unexpected`，且
Mission endpoint contract、Notebook/Mission projection一致性与read-only side-effect均为
`True`。最终 package 的中文 `1280x720` 与英文 `1440x900` Browser QA覆盖 First-Run、
Create/bootstrap、Mission header、objective、phase/status、coverage、operator action required，
页面无横向溢出且Browser console warning/error=`0/0`。这些证据只支持local/source/packaged
synthetic verified；不能把本机验证扩大为真实客户、真实 SSD / physical cross-host、Windows 10
Guest 或 public binary 验证。

## 5. 已知 P0 Gap / 后续阶段

以下项目不声明为当前已完成 P0 能力：

| 能力 | 当前状态 | 后续说明 |
|---|---|---|
| True vendor-certified template library and advanced mapping governance | future | Backend Vendor Field Mapping Profile v1, minimal Field Mapping UI v1, case-local user-saved Mapping Template v1, P1 sample-backed Built-in Generic Mapping Template v1, P1 deterministic Header Assist v1, and P1 Rich Field Mapping Wizard deterministic transforms are implemented. True vendor-certified template library, AI guessing, batch mapping, cross-case profile management, and general scriptable ETL remain future. |
| Linux live collector / SSH remote triage | future | P1 已实现 Linux Quick Triage Analysis v1 offline parser，用于分析已导入 Linux Evidence。SSH、remote agent、Linux live command execution、跨主机采集器和客户侧自动化采集仍属后续阶段。 |
| Advanced report branding / publication-grade PDF layout polish | future | P1 Advanced Report Template / Polish v1 implements deterministic `full` / `brief` variants, metadata, Evidence ID gating and DOCX/PDF table ergonomics. Cover pages, branding, graph images, bookmarks, table of contents, and publication-grade layout remain future. |
| 发布包签名 | future | 当前 P0 未做 code signing / release signing。 |
| 外部 `cases_root` 挂载 / 迁移 | future | 当前 P0 固定 `TRACEUSB_HOME/cases`，Settings 只选择 Active Case。 |
| 默认脱敏、审批流、命令限制 | partial productization | commercial 5A exact high-risk Action Approval已完成opt-in synthetic/package Gate；当前prototype默认行为不变。默认脱敏、通用命令白名单、RBAC/authenticated approval、credential vault和tamper-resistant enforcement仍未实现。 |
| Cloud Evidence provider egress complete governance | partial productization | bounded current-Case text excerpt authorization与one-shot MiniMax payload substitution已完成synthetic/package Gate；手工chat粘贴、Full-Access Command外传、authenticated customer/operator、通用DLP、provider retention/DPA/legal review和真实客户/live provider验证仍未完成。 |

## 6. 停止前推荐验证

停止或交接前建议保留以下验证基线：

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable.txt

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-<date>-STOP-SMOKE *> logs\release_checkpoints\latest-inputs\portable-smoke.txt

dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_cloud_evidence_egress_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-CLOUD-EGRESS-PROBE

python scripts\release_checkpoint.py `
  --home dist\TraceUSB-portable `
  --backend-pytest-output logs\release_checkpoints\latest-inputs\backend-pytest.txt `
  --backend-pytest-exit-code 0 `
  --frontend-ui-output logs\release_checkpoints\latest-inputs\frontend-ui.txt `
  --frontend-ui-exit-code 0 `
  --frontend-build-output logs\release_checkpoints\latest-inputs\frontend-build.txt `
  --frontend-build-exit-code 0 `
  --build-portable-output logs\release_checkpoints\latest-inputs\build-portable.txt `
  --build-portable-exit-code 0 `
  --smoke-output logs\release_checkpoints\latest-inputs\portable-smoke.txt `
  --smoke-exit-code 0 `
  --smoke-case-id CASE-<date>-STOP-SMOKE
```

发布包卫生检查：

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-<date>-STOP-SMOKE
netstat -ano | Select-String ':8765'
```

期望：

* `config` 只包含 `local.env.example`。
* smoke case 目录不存在。
* `8765` 不存在 `LISTENING` 进程。

## P1 AI Investigation Mission Control Run Reference follow-up（2026-08-01）

本次小切片不改变 Mission 的 read-only / advisory 边界，也不新增 Runtime Tool、表或领域
状态。`run_summary.latest_run_ref`只引用当前 Case 最新 durable Run 的 `run_id`、`status`、
`updated_at` 与 `/api/agent/runs/{run_id}` poll URL，并明确 `authority=runtime_run_endpoint`；
Mission 不复制 `terminal`、process-local active 或 terminal result。Console 的“查看 Run 工作台”
按钮复用既有 `getAgentRun`、polling 与 Case generation guard，读取/恢复现有 Run 后滚动到
已有 Run stream，不创建新 Run、不调用MiniMax、不执行Command。Mission/Run一致性和双语 UI
focused tests 已通过；本地实现不替代 live MiniMax、真实 process-kill、Windows 10 Guest、
physical cross-host、code signing 或 public binary evidence。

Run reference follow-up 还验证了 Mission 最新 Run 的状态双语渲染、locale-aware 更新时间
和非法时间的 fail-safe 回退；不改变 API schema、Runtime authority 或 exact 42-tool Registry。


## 2026-08-01 — Case Findings Read Projection / Console Dossier（initial implementation）

初始实现与 focused contract 已完成；最终 packaged / launcher / browser closeout 以
上方 `2.40` 快照为准。后续验证没有改变 deterministic current-Case、Evidence ID
gated、confirmed/advisory 分层、read-only/no-command、exact 42-tool 与未验证外部
边界。

## P1 Report / Graph / Handoff Authority Closure（2026-08-02，done）

本切片把已有 Case Findings、Report、Investigation Review、Graph 与 Offline Handoff
收敛到同一个 `traceusb.verified_claim_authority.v1`。Report/Review/Handoff 生成 bounded
Claim/Evidence/Audit identity summary；只读 Graph projection 对过期、篡改、跨 Case 或
跨 `TRACEUSB_HOME` 的 `AGN-CLAIM-*` / `AGE-CLAIM-*` projection fail closed，generic
operator Graph 保留但不能借 Evidence ID 晋升为 confirmed Claim。Handoff snapshot 升为
`traceusb.investigation_handoff.snapshot.v2`，冻结 advisory Finding refs；list schema 升为
v2 并增加 `continuation_readiness = ready | review_required | unavailable`。列表阶段复核
外层 ZIP、嵌套 Case Archive 与 snapshot identity/SHA256；`review_required` 可下载，
`unavailable` 禁止下载。该 readiness 永远是 advisory workflow projection，不是事实、恶意性、
感染或 incident attribution 结论。

当前 focused backend=`77 passed / 1 warning`、backend full=`2199 passed / 3 skipped / 1 warning`、
frontend UI-state=`145 passed`、TypeScript/Vite build、portable smoke、handoff probe、strict
manifest、docs governance 与同一 Sol subagent 最终验收均通过。exact Runtime Registry 保持
42，不新增 Tool、LLM、Command 或领域写入。真实物理机/跨主机测试不属于本切片或当前产品
完成 Gate；产品完成后由用户自行验收，本机/VM/packaged synthetic evidence 不扩大为该外部
自测已完成声明。

## P1 Runtime Operator Cancel & Recovery v1（2026-08-02，done local/source/packaged synthetic）

本切片为 Runtime Run 增加可审计的操作员取消与保守恢复语义，不新增 Runtime Tool、
第二套 Agent Loop、Mission/DB 表或外部执行权限。新增
`POST /api/agent/runs/{run_id}/cancel`，由 single-writer 在 `BEGIN IMMEDIATE` 锁内复核
当前 Run/Step/ToolCall/Runtime correlation、lease 和 Audit authority；HTTP 层只发送
cooperative `cancel_turn`，不直接强杀任意 PID。安全边界内生成既有 terminal Artifact 的
`cancelled` 终态；只要存在 active side effect、未知或篡改 authority、callback 失败、
stale owner、terminal race 或无法证明副作用已停止，则持久化为
`interrupted` / `outcome_unknown`，不自动 replay/retry。

* duplicate 请求在同一 SQLite 锁内 exact-adopt 已有 disposition；mirror conflict、
  malformed/wrong-type JSON、unknown category、missing latest child、Case/Run/Step/Call/
  Thread/Turn/Tool identity mismatch 均 fail closed。
* cancellation request/disposition/terminal Audit refs 在 Result、Projection 和 Artifact
  中 bounded 且优先保留；`cancelled` 不表示主机停止、回滚、感染处置完成或主机安全，
  `outcome_unknown` 不进入 confirmed Claim/Report authority。
* Console 提供 `zh-CN` / `en-US` 的 Confirm Cancel、cancelling、cancelled、
  interrupted/outcome_unknown、completed-race 与 unavailable 状态，并保留 Case generation
  guard；不自动 Continue、retry、replay 或调用 LLM。

本切片验证证据：cancellation focused=`26 passed / 1 warning`；受影响邻接回归=`180
passed / 1 warning`；packaging/launcher/toolpack 串行=`94 passed`；frontend UI-state=`146
passed`；Vite/TypeScript build、compileall、docs governance、`git diff --check`、clean
embedded portable build/smoke、真实 execution/replay spy cancellation probe、strict
manifest 与 relocation smoke 均通过；同一 Sol 子代理最终只读验收=`PASS`。这些证据只支持
local/source/packaged synthetic，不扩大为 live MiniMax、真实客户主机、Windows 10 外部主机、
真实 SSD / physical cross-host、authenticated operator/RBAC、code signing 或 public binary
验证；exact Runtime Registry 仍为 `42`。
## P1 Case Dossier Delivery / Continuation UX v1（2026-08-03，done local/source/packaged synthetic）

新增 deterministic current-Case `traceusb.case_dossier.v1` 只读 projection 与
`GET /api/cases/{case_id}/dossier`，聚合既有 Mission、Evidence-backed Findings、
Runtime Run history、Offline Handoff 三态和 Report/Review Audit summary。Dossier
返回 bounded Claim/Finding/Evidence/Task/Run refs、`observed_at`、authority warnings
和全 false `side_effects`；不返回 Raw Evidence、Command/stdout、secret、绝对路径，
不调用 LLM、不执行 Command、不写入 Case/Audit，也不新增第43个 Runtime Tool。

Console 已增加 zh-CN/en-US `Case Dossier / Delivery` strip，显示 confirmed/advisory/
hypothesis/blocker、latest Run 的 active/completed/cancelled/outcome_unknown/
completed_race/authority_degraded 边界、Handoff `ready | review_required | unavailable`
和报告 authority 摘要。Remediation 将 invalid Run 结果 fail-closed 为
`authority_degraded`，并将 Handoff reason/action/ref（包括空状态
`no_handoff`/`export_investigation_handoff`）完整双语本地化；保持 exact 42、Evidence
ID Gate、single-writer 和全 false side-effects，不新增 Tool/LLM/Command/DB 状态或自动
恢复。Dossier focused=`6 passed / 1 warning`、frontend UI-state=`147 passed`、
Vite/build、compileall、docs governance 与 `git diff --check` 通过。

Release evidence：新建 untouched `dist/TraceUSB-dossier-remediation-final-clean`，
Agent Runtime verifier=`pass`，最终 strict manifest=`5056/0/0/0`（证据见
`logs/release_checkpoints/dossier-20260803-remediation-final-clean-manifest-after-browser.txt`）。
由 clean package 复制的 disposable QA 包仅用于运行 portable smoke（exit=`0`，exact
42/no-LLM/no-Command/Dossier/Handoff contract 全通过）和 Browser QA；zh-CN/en-US、
1280x720/390x844 空 Handoff 分支均无 raw code、无横向溢出、console warning/error=`0/0`，
证据见 `logs/release_checkpoints/dossier-20260803-remediation-final-browser-qa.json`。
同一源码既有 clean package 的 subst relocation 通过；本轮 final-clean relocation4 重跑
在 Agent Chat Runtime 处 `status=interrupted; result missing`，并在 disposable cleanup
时报告 rollout JSON 缺失，明确保留为 `failed/transient` attempt，不得写成 generic fresh
relocation pass。随后使用短 WorkRoot/CaseId + `R:` subst 做了受控 path-variant recovery，
Agent Chat terminal=`completed`、bundle/Audit/artifact SHA、strict manifest=`5056/0/0/0`、
source residue=False，并在不保留副本的重跑中 `relocation_cleanup_completed=True`；证据索引
为 `build/release-hardening/relocation-recovery-20260803.json`。该 pass 只覆盖短 subst
variant，不证明 directory-mode 长路径修复。随后对当前代码等价的 predecessor
`07b7c0d`（当前 `839cae6` 相对仅有文档变更）做了可审计的 backend full regression：
collection=`2235`，串行文件分片4/4均exit=`0`，aggregate=`2232 passed / 3 skipped /
0 failed / 0 error`（证据索引 `build/release-hardening/backend-full-current-20260803.json`；
其 provenance JSON 的执行 HEAD 保持为 `07b7c0d`，不得手工改写为当前文档 HEAD）。
之前64%结束的 monolithic attempt 仍保留为 `incomplete/timeout`，不与分片结果混淆；
结果只支持 local/source/packaged synthetic，不扩大为真实客户、live MiniMax、Windows 10
Guest、physical cross-host、RBAC、code signing 或 public binary 验证。

## P1 GitHub Open Source Readiness historical local probe（2026-08-03，superseded）

本轮未改 private history、repository visibility 或 binary release。clean detached
worktree 对冻结 source commit `bf1e45d2ff382926d0644e85bdc9171dbc458d96` 的 auditor
结果为 `fail / 1 blocker / 103 manual / 84 warnings`；唯一 blocker 仍为 private
reachable history 中已知禁止公开的历史调查标识。strategy A 的 clean-history probe
`CPH-b8d9819eba88`=`probe_built`，candidate tree/ls-tree/object-set exact、single
root、1 ref、0 remote、strict fsck 全部通过，candidate readiness=`manual_review_required /
0 blocker / 13 manual / 83 warnings`。probe candidate 上重新生成第三方证据：capture
`TPPY-0149240f71ef`、pack `TPRP-645a8173ac2d`、blockers=0/manual=7、Python=45、npm=157、
tracked assets=5；source-only archive=813 entries/0 forbidden。该结果仅支持 local
deterministic source-only probe，不等于 final candidate、human Ledger、GitHub CI、
visibility、code signing 或 binary release；不新增第43个 Tool。


## P1 GitHub Open Source Readiness historical source-only refresh（2026-08-03，superseded）

当前冻结 source commit=`972f33c0dbcf45de7fb5daa65e17ebdf3e5e4372` 的 private full-history
fresh audit=`fail / 1 blocker / 103 manual / 84 warnings`，证据目录为
`build/open-source-readiness/refresh-972f33c/`，报告 SHA256=
`52d7472c48b2769cfb9067f9e89993375f25df2871057e88696868468149c6e0`。唯一 blocker 是
private reachable history 中的 `OSR-0108 known_customer_identifier`；`source_only_boundary`
与 `public_repository_surface` 均 pass。

独立 clean-history placeholder probe=`CPH-365863510a49`，candidate=
`5d0cdb3768f2e89be421157117a3c29a27fb3c42`，tree/ls-tree/object-set exact、single root、
1 ref、0 remote、strict fsck 均通过，readiness=`manual_review_required / 0 blocker / 13
manual / 83 warnings`。candidate 上 fresh third-party capture=`TPPY-f10856d3c093`、
pack=`TPRP-0e5a37932adb`，pack blockers=0/manual=7；source-only archive=`815 entries / 0
forbidden`。以上只支持 local/source-only probe，不等于 final candidate、human Ledger、
GitHub CI、visibility、code signing 或 binary release；不新增第43个 Tool。


## P1 Windows Extended-Length Directory-Mode I/O Hardening v1（2026-08-03，done local/source/packaged synthetic）

本切片针对 directory-mode relocation 中可复现的 Windows `MAX_PATH` 缺口，新增
`backend/app/core/io_paths.py`。普通 canonical / relative path 继续作为 Manifest、Audit、
Evidence authority 和 API metadata 契约；只有实际文件 I/O 使用 Windows extended-length
path。Bundle、Archive、Artifact View、Runtime ArtifactRef revalidation、Case create/read、
Audit mirror、SQLite init/migration 均已接入；不新增 Runtime Tool、LLM、Command、DB 状态，
不改变 containment、reparse/junction、zip-slip、SHA256 或 Evidence Gate。

SQLite engine 改用 DB-API creator 绑定 `io_path()`，保留 `check_same_thread=False`；read-only
engine 使用 `precheck + PRAGMA query_only` 兼容 >260 路径。Manifest、Audit、Evidence 和 API
metadata 中不写入 `\\?\`。

验证证据：

* deterministic long-path tests 覆盖 artifact descendant、Archive/Bundle export/list/download、
  ArtifactRef revalidation、SQLite long DB，以及 >260 Case root 的 archive export/restore、
  SQLite 重连、Case read 和 Evidence bytes。
* fresh backend serial file-sharded regression：collection=`2241`，`2238 passed / 3 skipped /
  0 failed / 0 error`；证据索引=`build/release-hardening/backend-full-longpath-20260803.json`，
  provenance=`build/release-hardening/backend-full-longpath-20260803-provenance.json`。
* clean package=`dist/TraceUSB-longpath-hardening-final-clean` build exit=`0`、Agent Runtime
  verifier=`pass`、portable smoke exit=`0`、post-smoke strict manifest=`5057/0/0/0`。
* 以上仅支持 local/source/packaged synthetic；真实 SSD、physical cross-host、Windows 10
  外部主机、live MiniMax、RBAC、code signing 和 public binary 不在本条完成声明内。既有
  final-clean relocation4 的 `failed/transient` evidence 保留，不改写为 fresh relocation pass。

## P1 GitHub Open Source Readiness current source candidate fresh-clone Gate v1（2026-08-03，local/source-only evidence complete / Sol remediation acceptance PASS）

本切片冻结当前 source HEAD=`cb6c8c124d24d934ff36bda13f7126e5df449957`（`cb6c8c1`），
不修改产品代码、不新增 Runtime Tool/LLM/Command/DB 状态，不配置 remote、不 push、不改
visibility、不发布 binary。private full-history audit 仍为 `fail / 1 blocker / 103 manual /
84 warnings`，唯一 blocker 为 `OSR-0108 known_customer_identifier`；不得人工降级。

由当前 HEAD 构建的 clean-history placeholder probe=`CPH-67dbb0a9782b`，candidate commit=
`8e14189f028735a2da246ad619cb1bfa1277ae24`。single root、1 ref、0 remote、tree/
ls-tree/object-set exact、strict fsck 和 clean worktree 均通过；candidate readiness 保持
`manual_review_required / 0 blocker / 13 manual / 83 warnings`。fresh third-party pack=
`TPRP-4eb1ff3fe75a`，0 blocker / 7 manual。

Fresh-clone 证据目录=`build/open-source-readiness/fresh-clone-gate-cb6c8c1/`：backend
collection=`2241`，aggregate=`2230 passed / 11 skipped / 0 failed / 0 error`；frontend
`npm ci`、UI-state=`147 passed`、TypeScript/Vite production build 与 bundle 通过，最大
chunk=`498237` bytes；`compileall`、docs governance、portfolio validator 与 `git diff --check`
通过。source-only archive=`815 entries / 0 forbidden`，SHA256=
`7a7807e9e7a0fde11258499d763b2ffdeb8484bdd167fc4eba36a748d7beb62d`。同一 Sol
remediation acceptance=`PASS`（reviewed fingerprint=`cb6c8c1|fresh-clone-gate-cb6c8c1|docs-updated-v2|raw-hashes-fixed`）。

该结果仅证明当前 source-only candidate 的本地 fresh-clone Gate，不等于 final
`candidate_built`、human Manual Review Ledger、GitHub remote CI、visibility 批准、code
signing、public binary、live MiniMax、真实客户环境或外部 Windows 10/SSD 验证。治理文档
closeout commit 已创建；后续仍需 external/manual Gate，不得执行 remote/push/visibility。

## P1 Agent Evidence-backed Conclusion Contract v1（2026-08-03，done local/source/packaged synthetic）

本切片复用既有 IOC-to-Conclusion 7-step Runtime replay，将 Agent Chat、Findings、Review、
Report、Dossier、Handoff snapshot/list/download 收敛到同一 verified Claim authority；不新增
第43个 Runtime Tool、LLM/provider、Command、DB schema 或第二套事实源。Verifier nested
schema=`traceusb.agent_evidence_backed_conclusion_contract.v1`，检查 Claim/Evidence/
source ToolCall/Audit parity、current-Case provenance、advisory-only、Handoff readiness
三态、read-only side-effects、secret/path/raw boundary。

验证证据：focused contract +既有 IOC probe=`8 passed / 0 failed`；compileall、docs governance
与 `git diff --check` 通过；pinned synthetic Runtime probe=`status=pass`，7 domain calls、
exact Registry=`42`、15 checks 全 true；6 个负向 fixture（missing Evidence、stale/tampered
Claim、cross-Case、`outcome_unknown`、advisory、secret payload）均 rejected/not-confirmed；
同一 Sol 最终只读验收=`PASS`。Review payload 仍保留既有 bounded artifact_refs，尚未纳入本
verifier 的 path/raw 逐字段检查，列为后续 P2 加固；不将本地 synthetic 证据扩大为 live
MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或
public binary 验证。

## P1 Review Consumer Projection v1（2026-08-03，done local/source/packaged synthetic）

本切片保留 `traceusb.investigation_review.v1` producer/API 与
`artifact_refs[*].abs_path` 内部契约，新增 `traceusb.investigation_review_consumer.v1`
纯只读 projection。下游只得到 current-Case `rel_path/category/size/sha256/evidence_ids`、
bounded Review summary、`traceusb.verified_claim_authority.v1` identity 和全 false
side-effects；不输出绝对路径、raw Evidence、stdout/stderr/content/body/payload、secret
或 traversal path。由 Runtime ArtifactRef/hash 已验证的 Review JSON 进入 projection，随后
再次检查 current-Case Evidence 集合、文件存在、size 和 SHA256；未经 durable Evidence Gate
的报告文本引用不输出。

Runtime probe 已纳入 projection 生成与 nested artifact revalidation，保持 exact
Registry=`42`、7 domain calls、single-writer、Evidence ID Gate、无新 Tool/LLM/Command/DB
schema。七类 disposable negative fixture（raw field、secret、cross-Case、cross-Case
Evidence、traversal、missing artifact、tampered hash）均通过；advisory artifact 中无法
证明为 current-Case durable Evidence 的文本提取 ID 按设计丢弃而不升级为事实。源码
focused=`18 passed / 1 warning`、邻接集=`109 passed / 1 warning`、compileall/docs
governance/diff check 通过；pinned packaged IOC probe=`status=pass`、nested contract
18 checks；fresh strict manifest=`5059/0/0/0`；portable smoke=`exit 0`；Agent Runtime
第二次独立 rerun=`status=pass`。同一 `luna-sol-strategy` Sol 最终验收=`PASS`，已允许
本地 closeout commit。设计依据见 `docs/design/71_REVIEW_CONSUMER_PROJECTION_V1.md`。

本状态只支持 local/source/packaged synthetic，不扩大为 full backend release、live
MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或
public binary 验证；相关大测试集 480 passed 后命令超时，按治理保留为
`incomplete/timeout`，不宣称 full pass。

## P1 Review Consumer Semantic Boundary v1（2026-08-03，done local/source/packaged synthetic）

本加固切片不改变 `traceusb.investigation_review.v1` producer/API、
`artifact_refs[*].abs_path` 内部契约或 exact 42-tool Runtime Registry；只在下游
`traceusb.investigation_review_consumer.v1` projection 与独立 verifier 增加语义不变量：
每个 artifact ref 必须严格为 `advisory=true`、`confirmed_fact=false`。缺失、错误类型、
`advisory=false`、`confirmed_fact=true`、冲突组合和 projection 生成后的 metadata 篡改均
fail closed，不会被下游当成 confirmed fact。

验证证据：`backend/tests/test_investigation_review.py`、
`backend/tests/test_agent_evidence_backed_conclusion_contract.py` 与
`backend/tests/test_agent_ioc_conclusion_runtime_probe.py` 组成 semantic focused=`24 passed / 1 warning`；
Runtime nested contract=`19 checks`，consumer negative fixtures=`10`（原七类边界加
advisory/confirmed flag 与 post-projection semantic tamper）；source/packaged probe 均为
`status=pass`、exact Registry=`42`，并保持 7 domain calls、single-writer、Evidence ID
Gate、无新 Tool/LLM/Command/DB schema/authority。compileall、docs governance、
`git diff --check`、fresh strict manifest=`5059/0/0/0`、portable smoke=`exit 0` 与 Agent
Runtime smoke=`pass` 均通过。

本状态只支持 local/source/packaged synthetic；不扩大为 full backend release、live MiniMax、
真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary
验证；相关大测试集 `480 passed` 后命令超时，按治理保留为 `incomplete/timeout`，不宣称
full pass。设计依据见 `docs/design/71_REVIEW_CONSUMER_PROJECTION_V1.md`。

## P1 Review Consumer Trust Surface v1（2026-08-03，done local/source/packaged synthetic）

本切片在既有 Review producer、`POST /reports/review`、Claim authority 与 exact 42-tool
Registry 之上增加 API-only current-Case consumer surface：
`GET /api/cases/{case_id}/reports/review/consumer`。Loader 只接受唯一
`report.review.saved` Audit，复核 `runtime.abs_from_rel()`、current-Case containment、
regular file、32 MiB bound、SHA256、strict UTF-8/JSON、Case/Review/schema、current
Evidence 与既有 projection/verifier；HTTP 只返回 bounded 400/404/409，响应不含绝对路径、
raw、stdout/stderr、secret 或文件内容，不写 Case DB/Audit/files，不新增 Tool/LLM/Command/
DB schema/authority，也不增加 Console UI。

验证证据：受影响 focused shard（Review、Runtime process/packaging、build-contract、async
probe、reports、smoke helper）=`195 passed / 1 warning`；compileall、docs governance、
`git diff --check` 通过。fresh package
`dist/TraceUSB-review-consumer-trust-remediation2-clean` 的 strict manifest=`5060/0/0/0`，
portable smoke=`exit 0`（Trust Surface GET、artifact revalidation、raw/secret boundary 与
read-only markers 全 true，smoke 后 manifest 仍为 `5060/0/0/0`），
`smoke_agent_runtime.ps1`=`pass`（packaged default Runtime HTTP/exactly-once/artifact/
switch-safe、launcher/runtime process-tree cleanup 全 true）。
本轮还修复了 Windows MAX_PATH 边界：仅向子 Runtime 暴露 `io_path()` extended-length
`CODEX_HOME`，TraceUSB authority、Audit、Evidence 继续使用普通 canonical paths；回归测试
覆盖 Windows 与非 Windows 分支。

本状态仅支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows
10 外部主机、真实 SSD/physical cross-host、code signing 或 public binary 验证。设计依据见
`docs/design/72_REVIEW_CONSUMER_TRUST_SURFACE_V1.md`。同一 `luna-sol-strategy` Sol
targeted remediation acceptance=`PASS`，无 P0/P1 阻塞，允许本地 closeout；P2 follow-up
为 compact state-root relocation 复用与 duplicate-key/schema mismatch API 负向测试补强。

## P1 Review-to-Delivery Trust UX v1（2026-08-04，done local/source/packaged synthetic；Sol acceptance=PASS）

本切片把既有 `traceusb.investigation_review_consumer.v1` 接入 AI Investigation Console，未改动
Review producer、Consumer API、Claim authority、Dossier/Handoff schema，也未增加第43个 Runtime
Tool、LLM/provider、Command、DB schema、Audit 或第二套事实源。新建
`frontend/src/components/ReviewDeliveryTrustPanel.tsx`，复用既有 API client 与双语 catalog；状态机
为 `loading | verified | not_found | conflict | error | stale`。Case 切换清空旧 projection 并用
request generation guard 隔离 stale response；Review save 事件只触发一次重新校验，禁止 Runtime
polling。Verified 只展示 bounded `review_id`、summary、relative artifact metadata、size/SHA256、
Evidence refs、`advisory=true`、`confirmed_fact=false`，不展示 abs_path、raw、stdout/stderr 或
secret；409 conflict 保持 fail closed，刷新失败不保留绿色 verified。

验证证据：Review Consumer focused=`31 passed / 1 warning`；adjacent backend=`116 passed / 1 warning`；
frontend UI-state=`148 passed`；TypeScript/Vite build 与 bundle 通过（最大 chunk=`498237` bytes）；
`python -B -m compileall -q backend scripts`、docs governance、`git diff --check` 通过。Fresh package
`dist/TraceUSB-review-to-delivery-trust-v1-final-clean` 的 portable smoke=`exit 0`、Agent Runtime smoke=
`pass`，两次 smoke 前后 strict manifest=`5061/0/0/0`。真实 Browser QA 覆盖 valid、not-found、
临时 tamper 后的 conflict 并恢复原始 Review bytes；中文默认、英文 copy、无横向溢出、console logs=`0`
均通过，当前 Browser surface 实际 CSS viewport=`1265x720`（请求容器为 `1280x720`）。本轮没有重新
建立 `1440x900` 或 `390x844` Browser surface，历史证据不冒充新证据；backend full fresh run 在
600 秒约 44% 超时，按 `incomplete/timeout` 记录，不宣称 full backend pass。

本状态只支持 local/source/packaged synthetic；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、
真实 SSD/physical cross-host、code signing 或 public binary 验证。同一 Sol 最终只读 acceptance=
`PASS`，无必须修复项；仅允许创建本地 closeout commit，不执行 remote/push/visibility/binary 发布。

## P1 Evidence-linked Response Guidance v1（2026-08-03，done local/source/packaged synthetic）

新增确定性只读 `traceusb.response_guidance.v1` projection 与
`GET /api/cases/{case_id}/response-guidance`。它只消费 current-Case 已通过既有
Claim/Evidence Gate 的 Semantic Finding，以封闭 `finding_category + disposition` 矩阵生成
逐项 Claim/Evidence-linked 的处置建议；hypothesis、legacy、unsupported、cross-Case、
stale/tampered 或 path/secret/raw marker 只进入人工复核或 degraded。所有条目固定
`advisory=true`、`confirmed_fact=false`、`executed=false`、`requires_operator_decision=true`，
不新增第43个 Runtime Tool、LLM/provider、Command、DB schema、Audit 或自动处置能力。

AI Investigation Console 与 Final Report Markdown/DOCX/PDF 共用该 projection；报告新增
`Response Guidance / 处置建议` 章节，明确建议未执行且需要操作员决定。focused=`39 passed / 1 warning`、fresh sharded backend=`2282 passed / 3 skipped / 0 failed / 0 error`、
frontend UI=`149 passed`、Vite/build/bundle、portable smoke、Agent Runtime smoke、strict
manifest=`5063/0/0/0`、Browser QA（默认 zh-CN、English、ready/degraded、Case guard、
390x844 无横向溢出、console logs=0）与 docs governance 均通过；证据仍只支持
local/source/packaged synthetic，
不扩大为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、
code signing 或 public binary。

## P1 Final Report Delivery Trust v1（2026-08-04，done local/source/packaged synthetic）

本切片将最终报告的 Audit 记录、文件 bytes、Case 归属与当前 verified Claim authority
收敛为一个只读交付检查面。报告生成时扩充既有 Audit details，记录
`traceusb.final_report_delivery_authority.v1`、Claim authority canonical SHA256、verified
Claim/Evidence counts 和 `markdown|docx|pdf` format；不新增数据库表、Runtime Tool、LLM、
Command、Claim/Dossier/Handoff authority。新增接口为：

* `GET /api/cases/{case_id}/reports/final-delivery`
* `GET /api/cases/{case_id}/reports/final-delivery/{report_id}/download`

列表严格 Audit-first，逐 artifact 验证 managed Case path、regular file、25 MiB size bound、
SHA256、schema、format、variant、duplicate identity 和当前 Claim authority。状态为
`verified | stale | conflict | legacy_unverifiable`；没有 Report Audit 才返回 404，Audit 存在但
文件缺失或篡改保持 conflict。仅 `verified` 可下载，下载从同一受限句柄读取并校验 bytes/hash，
避免 TOCTOU。HTTP projection 不返回 absolute path、raw report、stdout/stderr、secret 或目录内容。

AI Investigation Console 为 compact trust strip，`AiProgress` 提供完整 history/download inspector，
六态 UI 默认中文并支持 English，Case switch 使用 generation guard。首轮验证证据：focused delivery=`9
passed / 1 warning`；fresh file-sharded backend=`2291 passed / 3 skipped / 0 failed / 0 error`；
frontend UI-state=`150 passed`；TypeScript/Vite build、bundle、compileall、docs governance、
`git diff --check` 通过；clean embedded portable package 的 portable smoke=`exit 0`、Agent Runtime
smoke=`pass`，strict manifest before/after=`5065/0/0/0`；Browser QA 覆盖默认 zh-CN、en-US、
Markdown/DOCX/PDF verified、1280x720/390x844 无横向溢出、console error/warn=`0`。
同一 Sol 首轮 acceptance=`BLOCKED` 指出的三项 P1 已修复：冲突 Audit metadata 采用严格
allowlist/redaction；duplicate `report_id`/`rel_path` 覆盖完整 Audit history、窗口外记录与跨
format identity；stored Claim/Evidence counts 必须与 current authority counts 一致。修复后
remediation focused=`41 passed / 1 warning`；clean embedded package 重建、portable smoke、
Agent Runtime smoke、strict manifest before/after=`5065/0/0/0` 与 Browser QA（默认 zh-CN、
en-US、Markdown/DOCX/PDF verified、1280x720/390x844、console error/warn=`0`）均通过。同一
Sol targeted remediation acceptance=`PASS`，无必须修复项，允许本地 closeout commit。证据只支持
local/source/packaged synthetic，不扩大为 release candidate、live MiniMax、真实客户、Windows 10
外部主机、真实 SSD/physical cross-host、code signing 或 public binary。

## P1 Case Dossier Trusted Delivery Composition v2（2026-08-04，done local/source/packaged synthetic；Sol acceptance=PASS）

本切片把既有 Runtime Run、Investigation Review、Final Report Delivery、Response Guidance
和 Offline Handoff 的只读信任加载器组合为 bounded `Delivery Readiness` projection。新增
`traceusb.case_dossier.v2` 与 `traceusb.case_dossier.delivery_readiness.v2`；旧
`GET /api/cases/{case_id}/dossier/v1` 保留 v1 兼容投影。该组合器不新增 Runtime Tool、LLM、
Command、DB 表、Claim/Dossier/Handoff authority 或 Delivery 持久化状态，Registry 继续 exact
`42`，所有 side effects 为 false。

Overall 只允许 `ready | review_required | unavailable`：任一 authority 不可复核即
`unavailable`；blocker、hypothesis、advisory finding 或 stale/missing current artifact 降为
`review_required`；仅全部阶段可复核且无人工复核项时才为 `ready`。Run 无记录不阻断，但
Run history authority 不可用、active、`outcome_unknown` 或 degraded 不能显示绿色 ready。
Handoff 只通过已有 Audit/manifest resolver 验证，并比较最新 verified full DOCX/PDF 与 Review
的 `rel_path + sha256`；不扫描目录猜报告、不读取 raw Evidence 内容、不自动导出或接力。

AI Investigation Console 增加 zh-CN 默认 / en-US 完整的 Delivery Readiness 阶段面板，
显示封闭 action catalog 与 owner；notebook_summary 只暴露 bounded status/stage/reason/action/ref，
不返回 raw、stdout/stderr、absolute path、secret 或报告正文。组合投影与 model-visible
projection 的 `advisory=true`、`confirmed_fact=false` 均由测试固定，避免 false flag 被身份
判断反转成 true。

最终验证证据：fresh file-sharded backend=`2302 passed / 3 skipped / 0 failed / 0 error`；
focused remediation=`70 passed / 1 warning`；frontend UI-state=`150 passed`；TypeScript/Vite
build、bundle、compileall、docs governance 与 `git diff --check` 通过。clean embedded
package 的 portable smoke=`exit 0`、Agent Runtime smoke=`pass`；strict manifest=
`5067 files / 0 missing / 0 mismatch / 0 unexpected`。Browser QA 覆盖默认 zh-CN、en-US、
`ready | review_required | unavailable`、Case switch generation guard、action owner、
1280x720/390x844 无横向溢出和 console error/warn=`0/0`；证据目录为
`build/release-hardening/case-dossier-v2-20260804/`，包含 fresh Browser QA、owner remediation、
portable/Agent Runtime、manifest 与 closeout logs。同一 Sol 最终只读验收=`PASS`，无 P0/P1
runtime blocker。证据只支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、
Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary 或
remote/push/visibility。

## P1 Frontend UX Refactor v1（2026-08-04，done local/source/packaged synthetic）

Claude Code 的只读 UX 审查指出旧实现为多 page 同时挂载、scroll-spy 假导航和 Composer
沉底。本轮已实现 typed workspace policy、active-only mount、Case-keyed process-local
Composer draft、Composer-first Console、只读 Situation Bar 与 native Supporting
Inspectors；未改 Backend、Runtime exact 42、Evidence/Claim authority、Audit 或 Tool。

本切片已完成 source/packaged synthetic 与双语多视口 Browser QA：UI-state=`153 passed`、
Vite/build/bundle、compileall、docs governance、portable smoke=`exit 0`、Agent Runtime
smoke=`pass`、运行后 manifest=`5068/0/0/0`；独立 untouched clean package 的
`--strict-extra-files` manifest=`5068/0/0/0`。Browser QA 摘要位于
`build/release-hardening/frontend-ux-refactor-v1-20260804-final/browser-qa.json`，同一
Sol remediation acceptance 以当前 diff 为准。
Situation Bar 位于 Run/Action workbench 之后是 Composer-first 的有意取舍；一分钟态势可读性
留给 Phase 4 现场人工验收，不在本切片机械证据中宣称完成。
Phase 3 组件/CSS token 收敛、Phase 4 workspace 合并、真实客户/物理主机/SSD/live MiniMax/
code signing/public binary 不在本状态的完成声明内。

## P1 Conversation-first UX v1（2026-08-05，source/local）

默认 AI Investigation Console 已按“先对话、再展开细节”重排：常驻 workspace 导航进入 Advanced Workbench Drawer，Action Rail 进入 Investigation Details Drawer，附件入口进入 Composer，technical metadata 默认折叠。Claude 首轮最终只读审查的两个 P1（下一步建议/阻塞项可见、空对话 starter prompts）已完成 remediation；输入支持 Enter 发送、Shift+Enter 换行并避开 IME composing，Drawer 按视口约束。未修改 Backend、Runtime Registry exact 42、Tool、Evidence Gate、Claim/Dossier、Audit 或 Full-Access Prototype 权限语义。

证据：frontend UI-state=`153 passed`、Vite/build/bundle、compileall、docs governance、`git diff --check`；本地 Vite + synthetic backend 浏览器 QA 默认 zh-CN/en-US、starter prompt、详情/高级 Drawer、active-only workspace、1280x720 `scrollWidth=clientWidth=1265`、console error/warn=`0/0`。该段是 v1 历史快照，后续 v2 已补充 trust label 与紧凑 Runtime 状态；不扩大为 packaged release、live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary。

## P1 Conversation Surface v2（2026-08-05，source/local）

本轮完成 v2 默认面收敛：默认只保留紧凑 Header、对话消息、Composer 与必要状态；高级工作台和 Investigation Details
继续使用既有 Drawer 渐进披露。Assistant 语义标签移到默认摘要，明确区分 Evidence-backed confirmed 与 advisory/not confirmed；
完整 Runtime Run 诊断仅在 Details Drawer 展开，默认面只显示活动、取消中、失败或 `outcome_unknown` 等必须处理的状态。

验证证据：UI-state=`154 passed / 0 failed`、Vite/build、bundle 最大 chunk=`498237` bytes、compileall、docs governance、
`git diff --check`；浏览器交互 QA 已验证默认 zh-CN、English 切换、starter prompt 填充、Details/Advanced Drawer 打开与关闭、
active-only workspace 与默认空态无横向溢出。Claude final recheck 三次均超时（日志在 `logs/claude_reviews/20260805-conversation-surface-v2-final-review*.md`），
不作为通过依据。当前未重建 packaged v2 binary，也未覆盖 live MiniMax、真实客户、外部 Windows 10、真实 SSD、
physical cross-host、code signing 或 public binary；Claude final recheck 的结果只能按实际日志记录。

## P1 Durable Conversation Timeline v1（2026-08-05，done local/source/packaged synthetic）

默认 Console 已接入 current-Case durable Run History 的 bounded conversation projection：最多展示20个
`available` terminal Turn，UI oldest→newest，内部 `turns` 与 server-resolved recent-3 context 继续
保持 newest-first。active、invalid、`outcome_unknown` 仅显示独立状态，不伪造 assistant bubble；历史
建议只读，最新建议可填入 Composer；完整 Plan/Tool/Evidence/Artifact/Run 诊断继续位于既有 Details
Drawer。Case/history generation guard 与 stale history write-back guard 已覆盖，不新增 Tool、DB、
Agent Loop、第二套 authority 或改变 Evidence Gate / Claim / Audit 语义。

验证证据：UI-state=`156 passed / 0 failed`；Backend history/context focused=`58 passed / 1 warning`；
Vite/build/bundle 最大 chunk=`498237` bytes、compileall、docs governance、`git diff --check` 通过。
当前源码重建 package `dist/TraceUSB-durable-conversation-timeline-v1-current`：portable smoke exit=`0`、
default Agent Runtime async probe=`pass`、最终 strict manifest=`5071/0/0/0`；Browser QA 位于
`build/release-hardening/durable-conversation-timeline-v1-current/browser-qa/`，覆盖 zh-CN/en-US、
Details/Advanced Drawer、1366×768 与 390×844 无横向溢出、console warning/error=`0/0`。Backend full
本轮为 `incomplete/timeout`，不得写成 full pass。只支持 local/source/packaged synthetic，不扩大为
live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或 public binary。

## P1 Codex-like Agent Activity Conversation Surface v1（2026-08-07，done source/local synthetic）

默认 AI Investigation Console 已增加受限 `SafeMarkdown` 消息渲染与只读 Activity projection。消息支持
heading、段落、列表、引用、表格、inline/fenced code 及 `http/https/mailto` 链接；raw HTML、图片、
危险 URL scheme 与 `dangerouslySetInnerHTML` 被拒绝或降级为文本。Activity 以原生 `<details>` 分组展示
Plan、Tools/commands、关联 Evidence、Artifacts、pending Approval/Confirmation、Blockers 与
`outcome_unknown`，详情继续由既有 Drawer 提供。该切片不改变 Backend、Audit、Evidence Gate、Claim
authority、审批语义、Runtime Registry exact 42 或 Full-Access Prototype 行为；不新增 Event API、SSE、
DB schema、Runtime Tool 43、LLM 或第二套事件权威。

验证：UI-state=`157 passed / 0 failed`；Vite/build、bundle 最大 chunk=`498237 bytes`、Agent
chat/history/context focused（四文件）=`58 passed / 1 warning`，扩展六文件=`71 passed / 1 warning`、compileall、docs governance、`git diff --check` 通过。Fresh
local synthetic Browser QA 覆盖 zh-CN/en-US、Plan/Tools/Evidence/Artifacts/Blockers、details 展开、
`1366×768` 与 `390×844` 无横向溢出、console error/warn=`0/0`。本状态只支持 source/local synthetic；
未重建 packaged binary、未调用 live MiniMax，不扩大为真实客户、Windows 10 外部主机、真实 SSD/physical
cross-host、code signing 或 public binary。同一 Sol 最终只读验收=`PASS`（P0/P1=`0/0`）；后续 packaged Browser fixture 与真实外部主机验证保持独立 Gate。

## P1 Codex-like Agent Activity Surface packaged release-hardening（2026-08-08，done local/source/packaged synthetic）

既有 `SafeMarkdown` 与 `AgentActivityGroup` 已在从当前源码重建的 packaged launcher/backend 上完成展示层 Gate。
验证覆盖 Plan、Tools/commands、Artifacts、Blockers、active Run、`outcome_unknown`、Confirmation、Action
Approval、zh-CN/en-US、`1280x720` 与 `390x844`；`scrollWidth=clientWidth`，fresh console error/warn=`0/0`。
raw HTML/script 仅按文本显示，`javascript:`/`data:` 链接与图片未进入 DOM；安全 `https` 链接可见。

证据：`build/release-hardening/agent-activity-surface-v1-20260808/`；UI-state=`157 passed`；build/bundle 最大
chunk=`498237` bytes；Agent Runtime=`pass`；portable smoke=`exit 0`；strict manifest=`5072/0/0/0`；同一
Sol 最终验收=`PASS`（P0/P1=`0/0`）。该状态仅支持 source/local/packaged synthetic，不扩大为 live MiniMax、
真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary、GitHub push/
visibility 或 release-ready；Runtime Registry 仍 exact 42，P0 不变量保持不变。

## P1 Live MiniMax Findings-first Agent Quality Gate v1（2026-08-08，Gate infrastructure done；live quality not passed）

新增纯只读 `agent_quality_gate.py` 与显式 synthetic-only runner，复用既有 Run、ToolOutcome、
Evidence/Claim、Review、Report、Dossier authority；不新增 Tool、DB schema、Audit authority、
Frontend surface 或 retry。Runner 的 live preflight 拒绝 test-provider 环境变量，结果只写脱敏
JSON。focused evaluator/runner=`13 passed`，compileall、docs governance 与 diff check 进入本轮
验证范围。

2026-08-08 packaged live Gate 两个场景均启动 MiniMax-M3 并完成首个 `case_status_read`，随后
`runtime_status=interrupted`、`error_code=runtime_error`，未产生 `outcome_unknown`，没有
Finding/Claim/Review/Report/Dossier 闭环。独立协议诊断确认 M3 在
`parallel_tool_calls=false` 下仍返回同一响应的两个 `tool_use` block；现有 Gateway 按
fail-closed 契约拒绝第二个 ToolCall。因此 runner 现在将其准确标记为 `transport_failed`，不再
误称 `completed_quality_fail`。证据：
`build/live-validation/20260808-quality-gate/live-quality-package-v2.json` 与脱敏诊断
`live-quality-diagnosis.json`。

本条只证明 Gate infrastructure 与当前一次失败分类；不宣称 MiniMax-M3 自主调查质量通过，
不代表真实客户、长期 pass-rate、Windows 10/physical cross-host、签名或 public binary。若要
放宽单 ToolCall 契约，必须另开 reliability 设计并重新证明并发、single-writer、exactly-once
和 replay，不得在本条内修改既有 Gateway 语义。

本轮后续 deterministic remediation 已补齐 Findings-first semantic boundary：evaluator
重新检查 confirmed Claim text，拒绝恶意性、感染、主机安全、历史不存在和已排除事件归因式
无界表述；Independent Finding 与 zero-hit 均要求非空 `known_limitations`。同时 Registry
检查固定 exact 42 的有序 namespace fingerprint，live runner 的 `--live` 缺省路径可正确
生成 `not_run`。fresh focused=`22 passed`；adjacent=`57 passed / 1 warning`；compileall、docs governance、
`git diff --check` 通过。当前真实 M3 证据仍保持 `transport_failed`，不升级为 semantic quality
pass，也不代表产品或模型失败。

## P1 MiniMax serial read-batch compatibility preflight（2026-08-08，未启用；Runtime 顺序 Gate 失败）

新增设计 `docs/design/83_MINIMAX_SERIAL_READ_TOOL_BATCH_V1.md` 与 pinned Runtime deterministic
probe `scripts/probe_runtime_serial_read_batch.py`，仅评估同一 Responses/Turn 内最多两个
read-only/no-side-effect ToolCall 的串行兼容性。Probe 使用 synthetic fake provider、loopback MCP、
真实 durable Store 与现有 Runtime binary，不调用 live MiniMax、不执行真实命令、不新增 Tool/DB/
authority/schema。

结果 `build/agent-runtime/serial-read-batch-preflight.json`（schema v2、5 个独立 trial）为
aggregate `status=fail`：每个 trial 的两个 ToolCall 均完成，`max_in_flight=1`，一次 continuation
包含两个 call/result，durable ToolCall 均 completed，无 `session_busy`，model request/error checks
通过；但 5/5 trial 的 MCP 到达顺序均为 `serial-read-call-2 -> serial-read-call-1`，不是 provider
block 顺序。该失败只表示 pinned Runtime 尚不能提供稳定 ordinal execution，不是 MiniMax semantic
quality fail。生产 Gateway 保持默认 fail-closed `reject`，不加 retry、fallback、arrival mutex、
隐藏 deferred state、Tool 43 或新 authority；必须先有可重建且可验证的 Runtime dispatcher serial
patch，再重新做完整 fault/replay/unknown/cancel/timeout 与 packaged Gate。

Probe 另观察到 bounded teardown 时 `turn_completed=true` 但 durable Run snapshot 为
`runtime_status=running`；该值不进入 compatibility pass 判定，不能写成 terminal Run completed。
若未来恢复实现，terminal projection、sidecar cleanup 和 crash/recovery 必须单独有证据。

## P1 MiniMax serial read-batch pinned Runtime dispatcher patch（2026-08-08，normal-path preflight pass；compatibility 未启用）

针对上一条 preflight 的 `call-2 → call-1` 顺序失败，已在 pinned Codex commit
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd` 上生成可重建 canonical patch，精确修改三个上游文件：
MCP runtime-call-id metadata、MCP focused test 与 `tools/parallel.rs`。dispatcher gate 严格限定为
`ToolCallSource::Direct`、`supports_parallel_tool_calls=false`、namespace=`mcp__traceusb`；ordinal
在 spawn 前预留，使用 `Notify`、`BTreeSet` 和 Drop 释放机制保证 provider block 顺序。Gateway、
Registry exact 42、Tool、authority、schema、retry 与默认 `reject` 均未改变。

证据：pristine scratch `git apply --check --whitespace=error-all`、`cargo fmt --all -- --check`、
MSVC release build、strict component verifier 与 capability verifier 均通过。Runtime binary
SHA256=`7cd6fdb4705c7511fb26372ad269bda6e8449bef381fe15dd548c6a2c0d2fc13`，source patch
SHA256=`4e1f2543e970553af9e57f3e38e52d0e6579f7824e3c612efceb9b790acc4abe`。新 binary preflight
`build/agent-runtime/dispatcher-serial-read-batch-preflight.json`（SHA256=
`6bbdcb117bd9d42bbd661c8249e1ab5782f8e7f487f48d78590e4922e76a1980`）schema v2、5/5 pass：5 次均
`call-1 → call-2`、`max_in_flight=1`、2 个 model request、2 个 durable ToolCall completed、一次
continuation、无 error/session_busy/重复/secret leakage。Sol targeted acceptance=`PASS`（P0/P1/P2=`0/0/0`）。

本条仅证明 patched Runtime normal path；bounded teardown 的 durable snapshot 仍为 `running`，不能
写成 terminal Run completed。新增 Rust dispatcher unit tests 尚未执行：GNU host 因
`rusty_v8_release_x86_64-pc-windows-gnu.lib.gz` HTTP 404 阻断，MSVC release build 不执行 `cfg(test)`。
因此 `serial_read_batch_v1` 继续未启用，fault/replay、cancel/timeout、lease/persistence loss、
crash、`outcome_unknown` 与 packaged compatibility Gate 递延到下一独立 reliability slice；本条不扩大
为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、签名或 public binary。

### P1 serial read-batch Rust focused unit-test recovery（2026-08-08）

上一条 dispatcher patch 记录中的 Rust unit-test 缺口已完成恢复。GNU host 的 HTTP 404 根因是
pinned `rusty_v8 v149.2.0` 没有 `x86_64-pc-windows-gnu` 预编译静态库；改用便携 Rust 1.95、
LLVM 22.1.8、`cargo-xwin 0.23.0` 和 `x86_64-pc-windows-msvc` 构建，随后绕过本机缺失的
`wine`，直接执行 Windows test executable。5 个 `traceusb_serial_dispatcher` tests 与 1 个
MCP metadata focused test 全部通过，证据位于
`build/agent-runtime/b24aa20107f365a1d0f06de9e0b28df5c516c7dd/dispatcher-rust-unit-tests.json`
及对应日志。test-only `serde_json::Value.contains_key` 误用已修正，source patch SHA256=`6b7e6e1de419af1a7542a8382d6f14a238c4caff9b129f95632a877bb536016b`，
component-only capability verifier=`pass`。
按正确 sidecar 目录重建 strict component verification=`pass`；driver binary SHA256=`229299eae53e0201f5bb92fed584c17b9d9ff8c827a073d3be19d62721b97730` 与 source lock/component 三方一致。

该证据只把 focused unit tests 标记为 `verified`，不改变 compatibility policy：
`serial_read_batch_v1` 仍未启用，Gateway 默认 `reject`；fault/replay、cancel/timeout、
lease/persistence loss、crash、`outcome_unknown` 与 packaged compatibility Gate 仍是后续
独立 reliability slice，不能由本条升级为完整兼容性或可靠性通过。

## P1 Serial Read Batch 3B process-failure / clean-launcher Gate（2026-08-09，done；compatibility disabled）

本切片只验证 `serial_read_batch_v1` 候选在当前源码与 disposable clean launcher 的 OS process/lifecycle 边界，不启用 production compatibility。Probe-only guard 要求 ready file 的 Case/Run/PID、绝对 executable path、parent、creation time、listener port、owner generation、lease expiry 和 completed prefix 同时匹配；不接受任意 PID，不使用全局按名称 kill。TraceUSB MCP/Gateway 的真实架构为 Backend owning process 内 listener/task，未增加虚假独立 MCP 进程。

证据：`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=`F5F9042F08AEF9C8123F45CEF4AD9131A74A28FC168014174E230E69BCCE3237`，`status=pass`，required=`13/13 true`。Runtime kill、Backend kill + lease recovery、Gateway listener failure、MCP listener failure、clean launcher default `REJECT`、actual launcher restart recovery 均通过；无 terminal Artifact；Case/process/port cleanup 通过；production lease wait=`299.798s`；`compatibility_enabled=false`。

验证证据：PowerShell parser=`1018 files pass`；compileall/docs governance/diff check=`pass`；focused=`200 passed / 1 warning`；fresh backend=`2367 passed / 3 skipped / 1 warning`（1149.34s）。fresh package `dist/TraceUSB-3b-process-kill-clean-launcher-v1` strict manifest=`5086/0/0/0`，component verifier=`pass`；Runtime commit=`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`、binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。

该条只支持 local/source/packaged synthetic，不替代 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、OS hard reset、签名或 public binary。`serial_read_batch_v1` 仍 disabled；fault/replay、cancel/timeout、lease/persistence loss、`outcome_unknown` 和正式 compatibility enablement 需要独立 reliability Gate。

## P1 Serial Read Batch 3B acceptance correction（2026-08-09，provisional / remediation paused）

前一节的 3B `status=pass` 是旧 probe 的局部 lifecycle 结果，不能作为最终 Gate。Sol 发现 serial two-read durable cut-point、clean launcher stable process/port cut-point、live process identity/handle fencing 与 required count 仍有 P1 缺口。Codex 已开始 probe-only 修复；用户要求暂停，当前未完成 remediation 验证，`serial_read_batch_v1` 继续 disabled，生产默认 `REJECT`。

## P1 Serial Read Batch 3B remediation final（2026-08-09，local/source/packaged synthetic；compatibility disabled）

上述 provisional 结论已由独立 remediation Gate 取代。统一 evidence 为
`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=
`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，`status=pass`，
`required_count=13`、`required_true_count=13`。Aggregator 现在对 required key 集合做精确校验，
不接受文档计数与 artifact 字段不一致。

本轮 probe-only remediation 实际证明：四个 Runtime/Backend/Listener 场景均使用同一
synthetic `serial_read_batch_v1` two-read provider，Call1 完成、Call2 达到 durable RUNNING/latch
后发生故障；恢复/故障后只保留 Call1 completed prefix，Call2 为 `outcome_unknown`，无重复执行、
terminal Artifact 或伪造成功。Windows ownership guard 从 OS 查询 executable path、parent PID、
creation time，并在终止前复用同一已校验 process handle。实际 clean `TraceUSB.exe` 场景记录了稳定的
Backend/Runtime/Command-child PID 树与 `[8765, 24142, 24143]` listener ports，Backend kill 后
所有进程/端口清理；使用 kill 后最新 durable `lease_expires_at` 等待真实 production lease，重启
launcher 后 Run 收束为 `interrupted`、owner 释放且无 terminal Artifact。

验证证据：`compileall`、docs governance、`git diff --check`、PowerShell parser、process guard
focused=`6 passed / 0 failed`、source failure probes 与 fresh clean launcher Gate 均通过；package
manifest=`5086/0/0/0`、component verifier=`pass`。该结果仅支持 local/source/packaged synthetic，
不表示 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、OS hard reset、
code signing、public binary 或 GitHub 发布完成；`serial_read_batch_v1` 仍保持 disabled，生产默认
`REJECT`。

## P1 Serial Read Batch Gate C / live provider canary（2026-08-09，candidate rehearsal pass；正式默认回滚）

在 Gate A/B 全绿后，曾在未提交 worktree 中以 product composition=`SERIAL_READ_BATCH_V1` 完成一次
fresh default-enabled clean-launcher candidate rehearsal。证据为
`build/agent-runtime/serial-read-batch-compatibility-lifecycle-v1.json`，SHA256=
`156224FE31F9BF1A06D403EF5FD7E0C015967F1EE4B5313E3B64A586DB1C8950`，`status=pass`，
`required_count=13`、`required_true_count=13`。候选默认双 read ToolCall terminal Run=`completed`，
显式 `REJECT` rollback、source failure matrix、OS process/port/lease recovery、cleanup 全通过；
Gateway 另以 focused `23 passed` 覆盖单个 `windows_command_execute` 不被误伤、双 read 串行校验、混合
read/write 与三调用 fail-closed。该证据只记录 candidate，不等于正式启用。

随后执行 disposable synthetic-only live MiniMax-M3 serial-batch canary，结果为
`rejected_or_inconclusive`：Run 在 `planning_failed` 终止且没有 durable ToolCall；同一时间独立 generic
live Gateway diagnostic 的 bounded failure code=`text_provider_transport_error`。证据分别为
`build/agent-runtime/live-serial-canary-20260809/canary.json`（SHA256=
`309D81E1E15A0906D17F081A3A7AD89ED1E3541E48168A80B356C5BA3697A8FA`）与
`build/agent-runtime/live-gateway-diagnostic-20260809/gateway.json`（SHA256=
`F8B1D5B9AA54A0926B3523A140E9AD1320F22B9907B06B9B00EF42D3BF13D075`）。未持久化 provider raw
content、arguments 或 API Key；该结果不能解释为 MiniMax 质量通过，也不能把 provider transport
failure 伪装成 compatibility pass。

按 `docs/design/86_SERIAL_READ_BATCH_COMPATIBILITY_ENABLEMENT_V1.md` 的停止/回滚条件，product
composition 已恢复 `SerialReadBatchPolicy.REJECT`；candidate policy 仅能由显式 reviewed probe/test
传入。当前不执行自动重试、不扩大 batch 范围、不宣称 live MiniMax、真实客户、Windows 10 外部主机、
SSD/physical cross-host、签名、public binary 或 GitHub 发布完成。

## P1 MiniMax serial-read Gate D/E closeout（2026-08-09，未启用）

受控 synthetic-only live canary 一次通过：build/agent-runtime/live-serial-canary-20260809-cleanup-fixed-final/canary.json，
status=live_transport_pass，SHA256=B5B024CA92620093C80116AFD5348D0E390379CBA15E364F5A560ADABC18D3B7；两个
case_status_read 按 provider 顺序完成，Run=completed，terminal Artifact/Audit、Registry=42、secret scan 与
Case cleanup 通过。该结果只是 transport candidate，不是 production enablement。

随后 Findings-first 两场景的 probe-only candidate Gate E 为 transport_failed：
build/agent-runtime/live-quality-gate-20260809-serial-candidate-cleanup/quality.json，SHA256=
07114FD0AC8FD330C985CFDECD0C50E75C238E1508EDC967F689E9C48B0C64FD；两场景均
interrupted/runtime_error、case_cleanup=true，未进入 Claim/Review/Report quality evaluator。故 production
composition 与 Gateway 继续 REJECT；不新增 Tool/authority/retry/fallback，也不扩大为真实客户、Windows 10
外部主机、SSD/physical cross-host、签名或 public binary。

## P1 Clean public-history probe（2026-08-09，probe_built；visibility 未批准）

冻结 source commit 已生成 offline single-root candidate；未配置 remote、未 push、未改变 private visibility。
evidence=build/open-source-readiness/20260809-clean-public-history-v2/evidence.json，SHA256=
44B8E34C4B2C9319C7EA44511AC144299CED6603E23DF014C5B2A76F946EEC78，build_id=CPH-e9a34a73e9ca。
candidate commit=420661bf9d22642a83ba8ef9204f246f26ddfa30，tree=81b2d20af03aa7bfc3b0b6f4be6dbeb0cc575c66；
single-root/object-set/tree/ref/remote/reflog/fsck/worktree checks 均通过。

probe placeholder identity 导致 publication_identity_confirmed=false、visibility_ready=false；candidate readiness=
manual_review_required（blockers=0、manual_reviews=13、warnings=83）。private full-history audit 的
known-customer blocker 与 103 条人工复核仍未被覆盖。该 probe 不代表 public source 发布、remote/push、
visibility、code signing 或 public binary 完成。
### 2.0.7 Runtime interruption diagnostics matrix v1（2026-08-10，local/source deterministic）

新增 `docs/design/90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1.md` 与
`scripts/probe_runtime_interruption_diagnostics.py`。该切片只在 synthetic fixture 中验证
Turn/Process/Protocol/stream EOF、Thread/Turn startup、soft/hard timeout、Gateway/MCP listener、
operator cancel、background task、lease recovery、`outcome_unknown` 与 completed-prefix replay。
Turn Driver 对 startup/event-stream failure 现在使用 bounded server-owned `code/phase`，不会持久化
底层异常、路径、stderr、provider payload 或 secret；Store `_mark_unknown()` 同步投影 Run-level
`error_code`。Runtime Registry 继续 exact 42，生产默认 `REJECT`，不新增 Tool/authority/retry/fallback。

deterministic artifact 为
`build/live-validation/20260810-runtime-interruption-diagnostics-v1/interruption.json`，status=`pass`，
15 个初始矩阵场景扩展为 17 个场景，均通过 owner/admission/process/listener/Case cleanup、无 terminal
伪成功、无自动 retry/replay 与 secret scan。该证据只支持 local/source deterministic diagnosis，
不代表 live MiniMax 语义质量、真实客户、Windows 10 外部主机、SSD/physical cross-host、签名、
public binary 或 GitHub 发布完成。

### 2.0.8 Runtime interruption diagnostics targeted remediation（2026-08-10，PASS；local/source/packaged synthetic）

同一 Sol 对本切片唯一 P1-1 进行了 targeted remediation check。`scripts/probe_live_minimax_agent_quality.py`
现在保留 `runtime_request_error` / `runtime_request_timeout`，将其映射为 bounded reason
`runtime_request_failure_before_durable_tool`，phase 保持 `unknown`，不猜测 Thread/Turn 边界，且不保存
raw error detail。Registry、exact namespace 与 production policy 改为读取 server-owned posture，发生
drift 时 fail closed；当前 `registry_exact=true`、count=`42`、policy=`REJECT`、`posture_safe=true`。

Source 与 packaged matrix 均为 `status=pass`、17/17 场景通过，且 `provider_called=false`、
`raw_exception_persisted=false`、`raw_provider_content_persisted=false`、`secret_scan_passed=true`。
两份 artifact 路径为：

```text
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/interruption.json
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/packaged-interruption.json
```

两者 SHA256 均为
`B5D73570A24D7C4DCCF72364C26798BCE1DC423CF354398B207C7EDBCC36BD48`。
本次最终 focused regression=`66 passed in 38.75s`；compileall、docs governance 与 `git diff --check`
均通过。Fresh package `dist/TraceUSB-runtime-interruption-diagnostics-v1-remediation` 的 strict
manifest=`462/0/0/0`，
`verify_agent_runtime_component.py --strict-package-scan`=`pass`；pinned commit=
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`，sidecar binary SHA256=
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。Portable smoke 使用外部
`D:\LeStoreDownload\Python311\python.exe`，smoke 后 Case 与 `8765/8766` listener 均清理；该包不含
`TraceUSB.exe` 或 embedded Python，不是最终 USB 发布包。

本次 targeted remediation verdict=`PASS`，无 P0/P1。P2 durable persistence failure、真实
`AgentRunApplicationService` cancel/audit path、TurnStarted 前后 fault order 和更完整 owner/lease/
persistence recovery 组合仍待独立 reliability slice。上述结果只支持 local/source/packaged synthetic，
不代表 live MiniMax 语义质量、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、签名、
public binary 或 GitHub 发布完成；生产 `REJECT`、serial-read compatibility disabled 和不重试旧 live
candidate 保持不变。

## 2.0.9 Runtime Cancel Application Integration v1（2026-08-10，verified local/source deterministic）

新增 `docs/design/91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1.md`，并用
`scripts/probe_runtime_cancel_application.py` 驱动真实 `AgentRunApplicationService`、
`AgentRunTaskRegistry`、`AgentRuntimeExecution`、durable Store/Audit 与 Loopback Gateway/MCP
listener。四个 synthetic 场景全部通过：post-bind 无 child 的安全取消、active side-effecting child
的 `interrupted/outcome_unknown`、completed race/duplicate exact-adopt、pre-bind unavailable。

证据：`build/live-validation/20260810-runtime-cancel-application-v1/cancel.json`，
`status=pass`、`synthetic_input_only=true`、`provider_called=false`、无 raw/provider/secret，
listener/process/owner/admission/Case cleanup 通过，Registry exact 42、production policy=`reject`。
focused integration=`4 passed`。该切片不新增 Runtime Tool、DB/schema、authority 或审批 Gate，
不启用 `serial_read_batch_v1`，不调用 live MiniMax；不扩大为真实客户、Windows 10 外部主机、
SSD/physical cross-host、code signing、public binary 或 GitHub visibility。

## 2.0.10 Runtime TurnStarted Fault Order v1（2026-08-10，verified local/source/packaged synthetic）

新增 `docs/design/92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1.md`、
`backend/tests/test_runtime_turn_started_fault_order.py` 与
`scripts/probe_runtime_turn_started_fault_order.py`。使用 barrier-controlled synthetic
process，以 unexpected ProcessExited、fatal ProtocolError、event-stream EOF 三类故障分别在
durable `TurnStarted` 前后注入，共 6 个场景；focused=`6 passed`，source probe=`6/6 pass`。

证据：source 与 packaged artifact 分别为
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/order.json` 和
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/packaged-order.json`，两者
payload 相同、SHA256=`6BF21888954C35DBBCCDB2F597AA78692D770650ACE8CB0B0B03C0CBAE4917A8`，均为
`status=pass`、`synthetic_input_only=true`、`provider_called=false`、无 raw/provider/secret。
before 顺序为 `planning_failed` 且无 Thread/Turn identity，after 顺序为 `interrupted` 且保留
Thread/Turn identity；6/6 场景显式记录 `tool_call_count=0`、`replay_or_retry=false`、
`event_pump_settled=true`、`case_removed=true`，并通过 Artifact/Audit、process/listener/
owner/admission cleanup。focused=`6 passed`，affected runtime regression=`41 passed`，
compileall、docs governance、`git diff --check` 均通过。Fresh package
`dist/TraceUSB-runtime-turn-started-fault-order-v1-remediation2` 的 strict manifest=`5932/0/0/0`，
Agent Runtime component verifier=`pass`，portable smoke=`exit 0`，smoke 后 Case、pycache、
`8765/8766` listener 均清理。该包使用 package venv，不是 embedded USB 发布包。

本切片未改生产 Store/Tool/DB/authority，不调用 live MiniMax，保持 Registry exact 42、生产
policy=`REJECT`；不扩大为真实客户、Windows 10 外部主机、SSD/physical cross-host、签名、
public binary 或 GitHub visibility。

## 2.0.11 Runtime Durable Persistence Fault v1（2026-08-10，verified local/source/packaged synthetic）

新增 `docs/design/93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1.md`、
`backend/tests/test_runtime_durable_persistence_fault.py`、
`scripts/probe_runtime_durable_persistence_fault.py`，并在 `AgentRuntimeExecution.start()`
为 reserve/启动阶段 `RunStoreError` 增加 bounded
`runtime_durable_store_failed/durable_store` 映射。五个 synthetic 边界全部通过：reserve
失败无 Run authority、owner acquire 失败收束 `planning_failed`、TurnStarted bind 失败不
late-bind、持续 interrupt 写失败保留 recovery-required owner 并在 lease expiry 后由
`recover_expired_runtime_owners` 收束、finalize 写失败不创建 terminal authority。

source 与 packaged artifact 为
`build/live-validation/20260810-runtime-durable-persistence-fault-v1/persistence.json` 和
`build/live-validation/20260810-runtime-durable-persistence-fault-v1/packaged-persistence.json`，
payload 相同、SHA256=`D55652E83EBF5FBB37F83953ADE2DA67BC85486F94356F1FE7D4B11CBB0DF8E8`，均为
`status=pass`。每个 scenario 显式记录 0 ToolCall、无 replay/retry、event-pump settled、
Case removed；root `recovery_required_count=1`、`recovered_after_lease_count=1`，无 raw/provider/
secret。focused=`5 passed`，affected runtime/application regression=`57 passed`，compileall、
docs governance、`git diff --check` 通过。Fresh package
`dist/TraceUSB-runtime-durable-persistence-fault-v1` strict manifest=`5934/0/0/0`、component
verifier=`pass`、portable smoke=`exit 0`，smoke 后 Case、pycache、`8765/8766` listener 清理；
该包使用 package venv，不是 embedded USB 发布包。

本切片不新增 Tool/DB schema/authority/审批 Gate，不调用 live MiniMax，保持 Registry exact 42、
生产 `REJECT`、serial-read compatibility disabled；不扩大为真实客户、Windows 10 外部主机、
SSD/physical cross-host、签名、public binary 或 GitHub visibility。

## 2.0.12 Runtime Owner / Lease / Persistence Recovery v1（2026-08-10，verified local/source/packaged synthetic）

新增 `docs/design/94_RUNTIME_OWNER_LEASE_PERSISTENCE_RECOVERY_V1.md`、
`backend/tests/test_runtime_owner_lease_persistence_recovery.py` 与
`scripts/probe_runtime_owner_lease_persistence_recovery.py`。本切片验证 durable owner
释放失败后的 expiry takeover、generation fencing 和 startup recovery fail-once/retry/no-op；
内存 cleanup 与 durable owner release 分开记录，不新增 RunStatus、Tool、DB schema、authority
或 retry policy。旧 owner 的 renew/complete/interrupt/finalize 四类写入均被拒绝，active
ToolCall 收束为 `outcome_unknown`，不创建 terminal Artifact/Audit 或 replay/retry。

source 与 packaged artifact 为
`build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/owner-recovery.json` 和
`build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/packaged-owner-recovery.json`，
payload 相同、SHA256=`a108df2d73b141c1ddd89e3a8a2ac40c3d314956d18b28b1b12bce6cbc5bef02`，均为
`status=pass`、`synthetic_input_only=true`、Registry exact 42、生产 `REJECT`、provider/raw/secret
均无；场景 A 通过真实 Runtime composition 验证 process/event pump/admission/listener cleanup，
两场景 `stale_write_rejected_count=4`、recovery attempts=`3`，focused=`3 passed`、affected=`114 passed`。
新增应用层边界在 startup recovery 的单个 `RunStoreError` 时 fail closed：保留 durable owner/lease，
继续启动，下一次启动重试；不泄漏 raw store/path/secret。Fresh package
`dist/TraceUSB-runtime-owner-lease-persistence-recovery-v1` strict manifest=`5935/0/0/0`、
component verifier=`pass`、packaged probe=`pass`、portable smoke=`exit 0`；该证据仍不是 live
MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、真实磁盘损坏、OS process-kill、
签名或 public binary。

## 2.0.13 Runtime bounded failure provenance v1（2026-08-10，local/source/packaged synthetic PASS）

`backend/app/services/runtime_failure_taxonomy.py` 统一维护 23 个 server-owned Runtime
failure code 与固定安全描述。Turn Driver 复用明确 allowlist，Runtime Event Projector 不再把
不受信任的 `ProtocolError.detail` 直接写入 durable Run；未知 code 只落 generic 描述。该修复
不新增 Tool、DB schema、RunStatus、authority、retry/fallback 或审批 Gate，Registry 继续 exact
42，生产策略继续 `REJECT`。

source 与 fresh packaged probe 均为 5/5 synthetic 场景通过：
`build/live-validation/20260810-runtime-failure-provenance-v1/failure-provenance.json` 与
`packaged-failure-provenance.json` 均保留 bounded code、Run=`interrupted`、无 terminal
Artifact，raw/provider/path/secret 未持久化且 process cleanup 通过；两份 payload 相同，
SHA256=`e20476787e8c1bc5065c1bf448daa2132a3ef4feb608c0563e45aaee5cd6690c`，
`provider_called=false`、`raw_exception_persisted=false`、`secret_scan_passed=true`。
Fresh package `dist/TraceUSB-runtime-failure-provenance-v1` 的 strict manifest=
`5938/0/0/0`，Agent Runtime component verifier=`pass`，portable smoke=`exit 0`（package
venv + `--require-agent-runtime`，`PYTHONDONTWRITEBYTECODE=1`），smoke 后 Case/pycache
清理且 `8765/8766` 无 active listener。该证据仍仅支持 local/source/packaged synthetic，
不扩大为 live MiniMax、真实客户、外部 Windows 10、SSD/physical cross-host、OS
process-kill、签名或 public binary。

## 2.0.14 Runtime failure event projector hardening v1（2026-08-10，local/source/packaged synthetic PASS）

新增 `docs/design/96_RUNTIME_FAILURE_EVENT_PROJECTOR_HARDENING_V1.md`，将
`ProcessExited.stderr_tail` 与 interrupted `TurnCompleted.error` 纳入同一 bounded failure
projection。既有 `runtime_process_exited`、`runtime_turn_interrupted` code、RunStatus、owner
fencing 与 `outcome_unknown` 语义保持不变；只保留固定 server-authored interruption label 或
taxonomy safe detail，raw path/provider/stderr/secret marker 不进入 durable Run/UI。未新增 Tool、
DB schema、authority、retry/fallback 或审批 Gate，Registry exact 42、生产 `REJECT` 不变。

focused projector/taxonomy/Turn regression=`53 passed`；受影响 Runtime/Process/Protocol/
Composition/Quality regression=`140 passed`。source 与 fresh packaged probe 均为 7/7 synthetic
failure event 场景通过，覆盖 ProtocolError、ProcessExited 与 interrupted TurnCompleted；Run 均为
`interrupted`，无 terminal Artifact，process cleanup、raw/provider/path/secret scan 通过。
证据为 `build/live-validation/20260810-runtime-failure-provenance-v1/failure-provenance-v2.json`
与 `packaged-failure-provenance-v2.json`，payload 相同，SHA256=
`9d841f2f7458c87f688d3cb15ec01a537097adfa822ff7c75b4670d05cd21857`。Fresh package
`dist/TraceUSB-runtime-failure-event-projector-hardening-v1` strict manifest=`5939/0/0/0`、
Agent Runtime component verifier=`pass`、portable smoke=`exit 0`；smoke 后 Case/pycache 清理且
`8765/8766` 无 active listener。该证据仍仅支持 local/source/packaged synthetic，不扩大为 live
MiniMax、真实客户、外部 Windows 10、SSD/physical cross-host、OS process-kill、签名或 public binary。

## 2.0.15 Agent Run Failure Guidance / Conversation Recovery UX v1（2026-08-10，done local/source/packaged synthetic）

新增 `docs/design/97_AGENT_RUN_FAILURE_GUIDANCE_V1.md` 与
`backend/app/services/runtime_failure_guidance.py`。该纯投影复用 current-Case durable Run/
ToolCall，输出 closed code/category/phase、ToolCall counts、operator next action 与
`automatic_retry=false`；未知 code 统一 `unknown_runtime_failure`，raw detail/path/stderr/provider/
secret 不进入 API/UI。`get_run/list_runs`、`map_runtime_agent_chat_response` 与 live quality probe
已消费同一 projector；前端 Console timeline/runtime panel 新增双语渐进披露 recovery guidance，
terminal Run 不再展示无效的重新查询按钮。未新增 Tool/DB/schema/authority/retry/fallback，Registry
exact 42、生产 `REJECT` 不变，未调用 MiniMax。

验证证据：backend core projector/API/Chat regression=`50 passed`（guidance 8 + Chat 30 + runs 12），expanded
failure-guidance/probe/taxonomy set=`77 passed`（probe 24 + taxonomy 3），扩展 Runtime/Agent regression=`240
passed / 1 warning`；frontend UI-state=`163 passed`、case-fencing=`4 passed`；Vite/TypeScript build、
bundle check（最大 chunk=`498237 bytes`）、compileall、docs
governance 与 `git diff --check` 均通过。Fresh package
`dist/TraceUSB-runtime-failure-guidance-conversation-v13` 的 Agent Runtime component verifier=`pass`、
portable smoke=`exit 0`（embedded runtime，`runtime_kind=embedded`；仍不是 cross-host 证据），smoke 后
strict manifest=`5113/0/0/0`。Browser QA=`build/release-hardening/runtime-failure-guidance-v1/
browser-qa.json` 覆盖 synthetic failure Runs、zh-CN/en-US、390×844 与 1280×720 Drawer 无横向
溢出、controlled diagnostic 展开、terminal retry/replay 控件缺失与 console error/warn=`0/0`；
projection raw detail 只验证不暴露/不包含，不宣称 durable raw detail 未持久化。

本切片不调用 MiniMax、不新增 Tool/DB/schema/authority/retry/fallback，Registry exact 42、生产
`REJECT`、`serial_read_batch_v1` disabled 保持。该证据只支持 local/source/packaged synthetic，
不扩大为 live MiniMax semantic Gate、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、
OS process-kill、code signing、public binary 或 GitHub 发布完成。

## 2.0.16 Findings-first semantic re-entry harness hardening v1（2026-08-10，source/local/packaged；live transport failed，semantic 未评估）

新增 `docs/design/98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1.md`，并收紧
`scripts/probe_live_minimax_agent_quality.py` 的 Gate harness：`--live` 必须显式选择恰好一个
`--scenario`；缺失或多场景在 preflight、Case 创建和 provider 请求前返回 `not_run`/exit 2，
不再失败后自动进入第二场景。fixture 在 Case 创建前检查；probe-owned Case 在创建、导入、启动
及早期异常路径统一清理。transport/Runtime failure artifact 复用 closed failure guidance，
记录 durable/completed/`outcome_unknown`/failed ToolCall bounded counts、`automatic_retry=false`、
`semantic_evaluator_entered=false`，不落 raw exception/path/stderr/provider/secret。

新增 runner focused regression 覆盖 one-shot guard、missing fixture、import failure cleanup、
failure guidance counts 与 CLI `not_run`，focused=`31 passed`；受影响 Runtime/Agent regression
（含 Findings-first Oracle、failure guidance、Gateway/Turn/composition）=`120 passed`；compileall、
docs governance、`git diff --check` 通过。source Oracle 与 packaged Oracle 均为 `status=pass`、
`provider_called=false`，两份 SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。

Fresh package `dist/TraceUSB-findings-first-semantic-reentry-v1` 的 Agent Runtime component
verifier=`pass`、embedded portable smoke=`exit 0`、strict manifest=`5114/0/0/0`，packaged
Oracle=`pass`；pre/post health 均 `switch_safe=true`、active Run/Case=`0`、listeners=`0`、
pycache=`0`。唯一一次显式 `independent_security_finding` + `--single-tool-turn-candidate`
MiniMax-M3 candidate 为 `transport_failed`，Run=`interrupted`，durable ToolCall=`4`、completed=`3`、
`outcome_unknown=1`，failure guidance=`unknown_runtime_failure`、phase=`unknown`，
`semantic_evaluator_entered=false`、`automatic_retry=false`、Case cleanup=`true`；未启动第二场景、
retry、direct Gateway canary 或 prompt rerun。artifact 为
`build/live-validation/20260810-findings-first-semantic-reentry-v1/live-quality.json`，
SHA256=`27EE4E731E384D91497C6DE6C9615D2979D1328634FD576F485733AC34FC1A36`。

本条只完成 Gate harness 与 packaged containment；不能解释 provider 根因，也不能写成 Findings-first
semantic pass 或生产策略 enablement。未新增 Tool/DB/schema/retry/fallback；Registry exact 42、
生产 `REJECT` 保持。`bounded_zero_hit`、真实客户、Windows 10 外部主机、SSD/physical cross-host、
OS process-kill、签名、public binary 或 GitHub 发布仍未验证。

## 2.0.18 Findings-first offline reliability remediation v1（2026-08-11，source/package synthetic PASS）

本切片只修复 Findings-first quality probe 的离线可靠性边界，不改变生产 Runtime、Gateway、
authority、Registry 或 serial-read policy。`AgentRunApplicationService` 生命周期纳入 bounded
`try/finally`；post-acceptance/poll fault 保留 `run_id` 并尝试只读 durable aggregate；失败 artifact
使用 `tool_call_counts_authority=pre_acceptance|durable_aggregate|unavailable`，aggregate 不可用
时四个 ToolCall counts 为 `null`；quality evaluator 分支显式记录
`semantic_evaluator_entered=true`；CLI help 明确恰好一个 scenario。shutdown/cleanup fault 会
重建完整 bounded failure artifact，不会只覆盖局部 status 字段；无有效 acceptance `run_id` 的
response 保持 `pre_acceptance`，不伪造 `unavailable`。上一轮 Sol acceptance 原 verdict=`PARTIAL`
（P0/P1=0，P2=3，P3=1）；以下 Luna remediation 均有直接回归证据，未改变 production authority。

最终验证：runner focused=`42 passed`；受影响 Runtime/Agent=`164 passed / 1 warning`；compileall、
docs governance、`git diff --check` 通过；source 与 packaged deterministic Oracle 均为 `pass`、
`provider_called=false`、payload SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。
fresh package `dist/TraceUSB-findings-first-offline-reliability-v2` 的 Agent Runtime component
verifier、embedded portable smoke、one-shot no-scenario preflight（exit 2、`status=not_run`）、
health/hygiene 与 strict manifest=`5114/0/0/0` 均通过，source/package runner SHA256=
`A9431B0C8753F1379D429990059860862581A0AFE17A0291C0FEB519D709AC32`。smoke、post-manifest、health/
hygiene、runner hash 与 evidence index 保存在
`build/live-validation/20260811-findings-first-offline-reliability-remediation-v2/`。

该证据只支持 local/source/packaged synthetic；不代表 live MiniMax semantic pass、真实客户、
Windows 10 外部主机、SSD/physical cross-host、OS process-kill、签名、public binary 或 GitHub
visibility 完成。MiniMax 本周期未调用，生产 `REJECT`、Registry exact 42 与
`serial_read_batch_v1` disabled 保持。
