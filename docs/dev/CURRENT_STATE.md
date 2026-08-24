<!-- traceusb:latest_completed_slice id=beginner-blocker-continuation-v1 -->

## 2026-08-24 Beginner Blocker Continuation v1（completed source/local synthetic）

AI Investigation Console已关闭“看见缺口却仍需自己猜附件入口”的新手断点。current-Case Mission blocker只有在
closed authority严格满足`type=task_blocker + severity=waiting_customer + nonempty task_id`时，才在原始原因附近
显示`补充此项材料 / 暂时拿不到`；generic `blocked`、`waiting_authorization`、audit/runtime/authority warning及
unknown全部fail closed，不从title/message关键词猜测材料类型。

补料动作保留已有Composer草稿、幂等追加固定核验说明，并在同一click stack内打开existing multiple file picker；
选择文件继续走现有current-Case staged attachment/SHA256/Audit路径。暂缺动作只幂等追加固定限制、关闭Drawer并在
关闭动画完成后聚焦Composer。真实Browser发现Drawer focus restoration会覆盖首次实现的Composer焦点，现已改为
`afterOpenChange(false)`后再聚焦。post-diff只读复核又关闭了两个P1：CTA现在绑定current Mission read epoch，并在
loading/error/refresh/stale时fail closed；Composer剩余空间不足时保留完整原草稿、拒绝picker并明确提示，不再静默
截断安全说明。双语等价文案共同去重，eligible blocker实际显示bounded title/message。两条路径均明确：不会自动
发送或解除blocker；选择材料后仍需操作员显式发送给AI重新核验。前端不调用Task transition、Request Pack、
Recovery Link、Chat、provider或Command。

验证：frontend UI-state=`177 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过，Console=
`497879 bytes`、Details chunk=`2647 bytes`、largest vendor=`498237 bytes`；backend staged attachment + Mission direct=
`18 passed / 1 warning`、exact 42-tool wire=`1 passed`、docs governance=`20 passed`。Browser先用production `blocked`
Task证明材料CTA负例，再通过production Task API在隔离副本形成`waiting_customer` Task。最终zh-CN/en-US ×
1280×720/390×844 matrix=`4/4`，明确发送copy=`4/4`、mobile双按钮=`321px`、无横向overflow。暂缺前后
Audit/Task/Attachment/Run/ToolCall/Evidence/Command=`6/2/0/0/0/0/0`不变，重复点击只保留1份说明且焦点为
`TEXTAREA`；取消picker也无POST。synthetic log上传只使Audit/Attachment=`6/0→7/1`，Task仍
`waiting_customer`、Mission仍blocked，Run/ToolCall/Evidence/Command保持0，UX动作期间唯一POST为existing
`/api/agent/attachments`。P1 remediation Browser又验证跨语言defer=`zh 1/en 0`、16000字符原样保留且filechooser
timeout、Mission loading/error时材料CTA均隐藏；remediation日志POST=`0`，最终DB仍为`7/2/1/0/0/0/0`。
Browser console未由当前surface捕获，因此按设计记录`not captured`且不作`0/0`声明；Backend stderr无应用错误。
ignored evidence=`build/browser-qa/beginner-blocker-continuation-baseline-20260824T052726Z/browser-qa.json`，SHA256=
`35F855FB71707C6707277BA6EEA99788BBF36C4E8FA1D1EBCD809851437804F2`；QA进程与8016端口已清理。

本切片未点击Send/Enter，QA进程未继承`MiniMax_API_KEY`，未调用MiniMax/provider或Claude Code，未执行Command、
形成Evidence/Run/Claim、push或remote CI。这里只证明source/local synthetic UX，不代表真实客户、physical
cross-host、code signing、public binary或release acceptance。下一轮优先审计“材料已加入本次消息但blocker仍在”
是否需要在blocker卡原地切换为`回到输入框`，继续保持no-auto-send与exact 42。

---

## 2026-08-24 Beginner Result Continuation v1（completed source/local synthetic）

Evidence-backed正常结果后的下一步已从泛化“查看详情”收敛为可直接补料的单一路径。Console只复用latest Turn
current-Case exact same-Run合法advisory projection，不解析narrative/raw suggestion；没有本次材料时显示具体材料类别与
唯一`添加材料`，已有message-scoped selection后改为`回到输入框`，明确只有显式发送后AI才会重新核验，上传/选择
本身不解除advisory、blocker或形成confirmed fact。

历史staged attachment不再被误写为本次消息ready；新`select_case_material`状态用typed `materials` target直接打开
existing Drawer、聚焦并滚动到Case材料区。选择现有材料只改变ephemeral turn selection；既有Case mismatch、read
failure、degraded/invalid、outcome unknown、decision、active Run、processing与blocker优先级保持。提交前审计补齐
相关Turn的Findings loading/error fail-closed与refresh重读，确保非法presentation count不能覆盖blocker，并修复了
historical-staged竞争材料CTA和fresh/no-Turn新手面板退化。

验证：frontend UI-state=`176 passed`、case-fencing=`6 passed`、build/bundle=`pass`，Console=`494198 bytes`、
Timeline=`18810 bytes`、largest vendor=`498237 bytes`；backend staged attachment/turn materials direct=`16 passed /
1 warning`，Runtime config=`10 passed`、exact 42-tool wire schema=`1 passed`。最终Browser把无staged、historical-staged、
fresh/no-Turn staged、selected四态各做zh-CN/en-US × 1280×720/390×844：matrix=`16/16`、focus=`4/4`、
6 tab console=`0/0`、无overflow。两个隔离fixture各只有1次existing attachment POST，结果DB
`6/1/3/1/0/0 → 7/1/3/1/0/1`，no-Turn DB=`2/0/0/0/0/0 → 3/0/0/0/0/1`，Chat/Command POST=`0/0`。
ignored evidence=`build/browser-qa/beginner-result-continuation-current-final-20260824T124430/browser-qa.json`，SHA256=
`B8F281F47A54C9D4CE5710F5F85B23E4209D29928188FB7D6F820A8C7F86F419`，verifier=`17/17 pass`。compileall、
docs governance与diff check通过。

本切片未点击Send/Enter，未调用MiniMax/provider或Claude Code，未执行Command、创建Evidence/Run/Claim或push/remote
CI/merge；只证明source/local synthetic UX。下一轮优先审计真实`customer_input_required`/Mission blocker能否原地
“补充此项材料”或安全说明“暂时拿不到”，继续保持exact 42与全部Evidence/Case/Audit/secret边界。

---

## 2026-08-24 Beginner Evidence-Backed Result Summary v1（completed source/local synthetic）

AI Investigation Console已关闭“confirmed Finding存在但默认结果仍只显示整轮advisory”的新手理解缺陷。latest Turn
现在只消费current-Case、exact same-Run的item-level Findings，并明确分成“材料支持的判断”和“还不能确认”；
Turn narrative本身仍永久保持advisory，不从自由文本或同Run confirmed Claim反推整轮已确认。

Evidence标签复用existing current-Case Evidence read API，item必须再次匹配current Case后才把
`evidence_id/original_filename`带入presentation；Evidence读取失败、item Case错配或Finding ref无法解析时confirmed
默认投影fail closed，missing/path-like/duplicate/过长filename则回退普通“材料”。默认面不暴露Evidence/Claim/Run/ToolCall ID、
absolute path或SHA256；filename一次点击复用Artifact Viewer。Findings+Evidence组合读取有Case/lifecycle/same-Case
latest-read fence，cross-Case/cross-Run/缺少Runtime Run identity全部返回空投影。未新增API、Tool、DB或自动动作。

验证：frontend UI-state=`176 passed`、case-fencing=`6 passed`、build/bundle=`pass`，Console=`490278 bytes`、
Timeline=`20126 bytes`、largest vendor=`498237 bytes`；backend direct=`44 passed / 1 warning`。Browser fixture包含
`1 Evidence + 1 confirmed + 1 advisory`，zh-CN/en-US、1280×720/390×844均直接显示两类判断与`bulletin.txt`，
no horizontal overflow、fresh console=`0/0`；默认filename一次点击打开Artifact Viewer。前后
Audit/Run/ToolCall/Evidence/Command/Attachment=`6/1/3/1/0/0`不变。ignored evidence=`build/browser-qa/
beginner-evidence-backed-result-final-20260824T033717Z/browser-qa.json`。compileall、docs governance与diff check通过。

本切片未调用MiniMax/provider、Claude Code，未发送Chat、执行Command、上传或新增领域mutation，尚未push/remote
CI/merge；只证明source/local synthetic UX，不代表全部简单调查、真实客户、physical cross-host、code signing、
public binary或release acceptance。主Backend恢复后继续真实Browser小白路径，下一优先审计Evidence-backed正常结果
之后的“下一步是否具体、是否能直接补充所需材料并继续”闭环；不新增第43个Tool。

---

## 2026-08-24 Beginner First Result Understanding v1（completed source/local synthetic）

AI Investigation Console已关闭首个有效Turn落在Composer之后的主要新手缺陷。无Turn继续Composer-first；有Turn、
active Run、loading或pending operator decision时先显示结果/决定，Composer位于结果之后并退出sticky。空态只保留
Composer的ChatGPT-like材料入口；非空态若next-step已有`add_materials`，Composer不重复同一CTA。

latest Turn默认面使用pure field-derived projector：0 Evidence显示“尚未引用可核验材料”，Artifact显示“本轮记录
已保存”，blocker count显示“还缺N项信息”。closed `customer_input_required`映射为“需要补充材料”，unknown code
fail closed；backend raw `next_suggestions`不再进入默认面，fixed双语追问只填Composer、不自动发送。raw code、raw
suggestion和完整Tool/Artifact/Run authority仍可在显式技术详情中复核。

验证：frontend UI-state=`175 passed`、case-fencing=`6 passed`、build/bundle=`pass`，Console=`488444 bytes`、
largest vendor=`498237 bytes`、Timeline=`16189 bytes`；backend direct=`43 passed / 1 warning`。Browser completed
Turn与empty state覆盖zh-CN/en-US、1280x720/390x844；assistant top由基线约`680/954px`收敛为zh=`447/570px`、
en=`463/673px`，每状态材料CTA=`1`、no horizontal overflow、fresh console=`0/0`。follow-up前后
Audit/Run/ToolCall/Evidence/Command=`3/1/1/0/0`不变。ignored evidence=`build/browser-qa/
beginner-first-result-understanding-final-20260824T023340Z/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code，未执行Command/上传/领域mutation，尚未push/remote CI/merge；只证明
source/local synthetic UX，不代表所有简单调查、真实客户、physical cross-host、code signing、public binary或
release acceptance。主Backend已恢复`CASE-20260824-BEGINNER-HARDEN`。下一轮优先用包含至少1条synthetic
Evidence的completed Turn验证“依据—结论—下一步”闭环，不新增第43个Tool。

---

## 2026-08-24 Beginner Recovery and Trust Language v1（completed source/local synthetic）

默认首屏已把`prototype_full_access`、`Evidence Gate`、`DURABLE CONVERSATION`、`Run History`与
`advisory / not confirmed`改为不弱化风险的普通语言；raw profile与完整technical workbench按需展开。History、
First-Run Settings/Readiness/Bootstrap及Mission读失败使用closed diagnostic，不回显raw exception/path/provider/
secret。History“重新读取”只恢复current-Case有效Turns；Case/lifecycle/latest-read fence、single-writer、Evidence
Gate、Audit、secret boundary与no-auto-action保持。

blocker的single CTA使用typed target，直接显示并聚焦首项title/message；blocker文本明确为待处理流程信息而非
事件结论。阻塞/authority/decision时不再同时显示三步首次起步卡。真实Browser审计又修复关键权限标签被
Ant Design `nowrap`截断，以及Backend中断时First-Run误写“没有案件”并仍允许Case操作：未知Case authority现在
明确不证明absence，继续/创建/演示/恢复全部disabled，恢复后原Case和Composer草稿精确回归。

验证：frontend UI-state=`174 passed`、case-fencing=`6 passed`、build/bundle=`pass`，Console=`485634 bytes`、
largest vendor=`498237 bytes`、Timeline=`14847 bytes`；backend bootstrap/Mission/staged attachment/Run=`43 passed /
1 warning`。Browser覆盖zh-CN/en-US、1280×720/390×844、正常/Backend unavailable/recovery/synthetic blocker，
无横向溢出；fresh正常/中断/恢复console=`0/0`，中断只显示closed `read_failed_http_500`且Case入口fail closed，
恢复保留`CASE-20260824-BEGINNER-HARDEN`和exact draft。blocker CTA前后Audit=`3→3`、Run/Evidence/Command均`0→0`，
目标焦点与技术详情collapsed通过。compileall、docs governance与diff check通过。
ignored Browser evidence=`build/browser-qa/beginner-recovery-trust-final-20260824-0950/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code，未执行Command/上传/领域mutation，尚未push/remote CI/merge。
它只证明本机source/local synthetic UX，不代表所有新手调查路径、真实客户、physical cross-host、code signing、
public binary或release acceptance。下一轮继续真实Browser小白路径，优先审计空态重复材料CTA与首次有效Turn后的
“看懂结果—补什么—继续问什么”闭环，不新增第43个Tool。

---

## 2026-08-24 Investigation Next Step Strip v1（completed source/local synthetic）

AI Investigation Console现在于toolbar和Composer之间默认展示current phase、一个普通语言下一步与最多一个
CTA。纯projector复用既有Mission、Run History、active Run、attachments与operator decisions；CTA只允许refresh、
打开既有详情/Run、打开file picker或聚焦Composer，不自动发送、执行Command、创建Run/Evidence/Claim或调用LLM。
Case mismatch、error/degraded、invalid、`outcome_unknown`、pending decision、active Run、材料处理、blocker、
Evidence/attachment漂移、staged、无Evidence、无Run、delivery与continuation按冻结优先级fail closed。

最终只读审计关闭了真实computed-order缺陷：同等specificity固定toolbar/strip/Composer/workbench=`1/2/3/4`，
步骤条不再与Composer相隔整个workbench。History nested Run、poll/resume status、Confirmation与Action Approval
response均在消费前验证current Case；chat response使用request/run token与Active Case fence。五类read projection使用
独立latest-read epoch，旧Case或同Case旧aggregate error/loading不得覆盖较新authority；resolve mutation失效旧list read
后接管loading。步骤条直接挂载以保持stable live status，CTA在live region外；refresh保留焦点，open Run聚焦目标并
尊重reduced-motion。未新增API、DB、Runtime Tool或第43个Tool。

验证：frontend UI-state=`173 passed`、case-fencing=`6 passed`、build/bundle=`pass`，Console=`495901 bytes`、
largest vendor=`498237 bytes`；backend bootstrap/Mission/staged attachment/Run=`43 passed / 1 warning`。
within-slice full-flow Browser验证staged material后的focus-only、draft保持与Run total=`0→0`；最终current-tree
Browser验证en-US/zh-CN、1280×720/390×844、single CTA、computed order、strip→Composer gap=`16/12px`、
no horizontal overflow与console=`0 error / 0 warning`。Active Case保持`CASE-20260824-BEGINNER-HARDEN`，case
count=`1`且无临时QA Case；compileall、docs governance与diff check通过。ignored evidence：full-flow=
`build/browser-qa/investigation-next-step-strip-final-20260824-031228/browser-qa.json`；current-tree=
`build/browser-qa/investigation-next-step-strip-current-final-20260823T195450Z/browser-qa.json`。

本切片未调用MiniMax/provider或Claude Code，未执行Command；尚未push/remote CI/merge。它只证明本机
source/local synthetic UX，不扩大为全部新手场景、真实客户、physical cross-host、code signing、public binary或
release acceptance。后续继续真实Browser小白路径审计，优先验证错误/阻塞恢复语言与技术细节渐进披露；不无证据
新增第43个Tool。

---

## 2026-08-24 Beginner Guided Investigation Start v1（completed source/local synthetic）

真实Browser首用流程确认并关闭了objective handoff race：First-Run pending objective不再被后续空Case draft
覆盖。Console等待current-Case Run History初始化后，按existing process-local draft、pending objective、无历史时
durable bootstrap objective的优先级恢复；输入保持可编辑且绝不自动发送。

无历史Turn且无active Run时新增lazy三步起步面板：普通语言引导描述问题、添加手头材料、发送并跟随下一步；
模板覆盖告警/截图、疑似账号失陷、电脑异常/异常外联。模板与objective CTA只填Composer，材料按钮复用既有
picker。empty-state Composer改为normal flow，避免遮挡面板；existing conversation行为不变。未新增API、DB、
Runtime Tool或第43个Tool。pending objective按Case绑定；History error、未解决Run与cross-Case authority均
fail closed。材料状态综合Mission Evidence、可用attachment与本次消息材料；异常与mixed concern不伪装ready，
无材料明确为可选。移动端回填后焦点与视口回到Composer。

验证：frontend UI-state=`171 passed`、case-fencing=`4 passed`、build/bundle=`pass`，Console=`497372 bytes`、
largest vendor=`498237 bytes`、Beginner chunk=`3933 bytes`；backend bootstrap/Mission/staged attachment/Run=
`43 passed / 1 warning`。synthetic Browser覆盖
before空Composer与after direct exact handoff、refresh、prompt只填不发送、Run total=0、双语、1280×720/
390×844、no horizontal overflow、empty Composer non-sticky、fresh console=`0/0`；ignored evidence：
initial=`logs/browser_qa/beginner-first-use-20260824-010747/browser-qa.json`；final current-tree=`logs/browser_qa/beginner-hardening-final-20260824-022719/browser-qa.json`。

本切片未调用MiniMax/provider或Claude Code，未执行Command/文件上传；尚未push/remote CI/merge。下一轮新手
体验优先继续默认可见current-step strip、普通语言recovery CTA与内部术语渐进披露；不能把本切片写成所有新手
调查场景已完成，或扩大为真实客户、physical cross-host、code signing、public binary/release acceptance。

---

## 2026-08-24 Current-Turn Material Tray v1（completed source/local synthetic）

AI Console 已将 Case 级材料 authority 与本次消息 selection 分离。Composer 不再渲染 current Case 全部
历史附件，只显示最多 8 个有序唯一的 attachment/Evidence ref；普通 upload/clipboard 与 Evidence Bundle
会自动关联，用户可从本次消息解除关联而不删除 Case 文件、Evidence、SHA256 或 Audit。完整 attachment
列表仍在“调查详情 / 案件材料”中，并可重新加入；刷新与 Case 切换清空未发送 selection，terminal Turn
在用户消息下展示 durable material receipt。

后端通过 additive `material_refs` 在 provider preflight / Run reservation 前验证 current-Case authority，
把 schema/count/ordered refs/canonical SHA256 写入既有 `InvestigationRun.bootstrap_refs`。Runtime 只获得
ID/kind 与 advisory semantic boundary，不获得 host path 或 raw bytes；tampered metadata fail closed。未新增
DB schema、upload endpoint 或 Runtime Tool，exact 42、10-step、Evidence Gate、Audit、secret boundary 与
production `REJECT` 均保持。

验证：backend focused=`67 passed / 1 warning`、direct related=`136 passed / 1 warning`、full=`2735 passed /
11 skipped / 1 warning`；frontend UI-state=`166 passed`、case-fencing=`4 passed`、build/bundle 通过，Console 与
largest chunk=`499067 bytes`。synthetic Browser QA 覆盖 zh-CN/en-US、1366×768/390×844、remove/reload/
reselect、8 项移动端横向 tray、无页面横向溢出和 console=`0/0`；未调用 provider。ignored evidence=
`logs/browser_qa/current-turn-material-tray-20260824-001850/browser-qa.json`。

Claude Code 按授权调用一次但 600 秒超时（exit 124、无建议输出）；Codex 已独立完成实现与核验，本周期不
重复调用。本切片尚未 push/remote CI/merge，不扩大为真实客户、physical cross-host、code signing、public
binary 或 release acceptance。详细契约见 `docs/design/117_CURRENT_TURN_MATERIAL_TRAY_V1.md`。

---

## 2026-08-23 Conversation Attachment Intake UX v1（completed source/local synthetic）

默认 AI Console 已支持 ChatGPT-like `paste / drag-and-drop / multiple picker`，统一进入 current-Case bounded
upload queue。限制为 8 files/intake、100 MiB/file、256 MiB total、2 concurrent；队列或 ZIP intent pending 时
Send fail-closed。普通文件仍走现有 staged attachment authority；ZIP 必须由用户明确选择 safe archive、Evidence
Bundle 或 YARA Ruleset，Bundle 复用既有 upload-bundle endpoint。UI 隐藏不必要的 staged 枚举，同时继续展示
可追溯的 Evidence ID、SHA256/Audit 语义；普通文字 paste 不被拦截，截图不直接发给 MiniMax。

验证：focused UI=`2 passed`、full UI=`165 passed`、case-fencing=`4 passed`、build与bundle gate通过（largest=
`498237 bytes`，Console=`497508`）；backend focused=`13 passed / 1 warning`、attachment direct regression=
`33 passed / 1 warning`。synthetic Browser QA 覆盖双语、1366×768/390×844、multiple picker、text/image paste、
ZIP Bundle、partial failure、无横向溢出和 fresh console=`0 error / 0 warning`；真实 OS file drag payload仅由
source/UI-state验证，未伪装成browser E2E。QA evidence位于ignored local
`logs/browser_qa/conversation-attachment-intake-20260823-203037/browser-qa.json`。

Claude Code按授权调用一次但 wrapper `exit_code=-1`且无stdout/stderr；已向用户报告，Codex独立完成。
Runtime Registry exact 42、10-step、DB schema、upload endpoints、provider/secret、physical cross-host与public binary
边界未改变。Public PR `#4` Actions run=`32640441729`三job全绿：frontend=`165 + build/bundle`、backend=
`2727 passed / 10 skipped / 1 warning`、docs=`pass`、source-audit job=`success`；已 squash merge为public main
`e8fb11282f6eaa1b7300498edda8fcb351e10863`。本功能source/PR Gate已闭合，后续只剩全项目既有external/post-v1边界。

---

## 2026-08-22 Public Backend CI Remediation v1（completed；PR/main CI PASS）

首次public `main` Actions run `31892593244` 的backend以`2721 passed / 10 skipped / 5 failed / 1 warning`
结束；source-audit/frontend通过但整体failure。五个失败已按精确证据收敛：Windows `core.autocrlf=true`
改写byte-provenance文件、missing Case被provider preflight遮蔽为503、ReportLab将完整SHA256拆为相邻`Tj`绘制片段，
以及两个与LF checkout同源的third-party provenance failure。

修复保持冻结source blob/digest、Evidence/secret/single-writer、Registry exact 42与production `REJECT`不变：
`.gitattributes`只对byte-provenance runtime config/license/patch固定LF；`AgentRuntimeExecution.reserve()`先建立
current-Case authority再进入provider/runtime preflight；PDF test按drawing order连接uncompressed literal strings，
不再把raw-byte连续性误作可见文本完整性。focused=`5 passed / 1 warning`、直接相关regression=`81 passed /
1 warning`、Windows clean checkout `core.autocrlf=true`复验=`5 passed / 1 warning`，compileall/docs governance/diff
与source-lock hash mapping通过。

Public PR `#1`（commit=`77d8e272746f53b4ef36037f1eece3362506e970`）Actions run `32440827300`三job全绿：
backend=`2726 passed / 10 skipped / 1 warning`、docs governance=`pass`、source-audit/frontend=`success`；PR已
squash merge到public `main` commit=`2f17f21000d1a0da3abffaeb35a303f963a69eaf`。main push run=`32561445778`
结论=`success`，backend=`2726 passed / 10 skipped / 1 warning`、docs governance=`pass`。唯一pytest warning仍是既有FastAPI/Starlette `httpx` deprecation；Actions另有Node 20
deprecation annotation，不是产品测试失败。

Public source repository、identity、Human Ledger、visibility与remote source CI Gate至此完成。未发布binary、Release或
tag；code signing、public Windows binary、真实客户Evidence与different-physical-host verification继续是独立external/
post-v1 Gate，不阻塞internal v1或source-only publication完成。本切片未调用MiniMax、Luna或Claude Code。

---

## 2026-08-16 GitHub Source-Only First Publication v1（completed publication；initial backend CI later failed）

用户确认public repo、GitHub no-reply identity和13项Human Manual Review后，已从冻结private source
`ec088737e013ded225d7863b3b3e48a3deea6468`构建strategy A clean history。final candidate build=
`CPH-bb2d3c7ae088`、root commit=`cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a`、tree=
`b65127a04159fe50392d3959fbb6d672a93b7201`；single root/ref、object/tree exact、0 remote、strict fsck与
clean worktree全部通过。公开署名=`Zhicheng Liu <186009584+tianrenu@users.noreply.github.com>`。

final readiness=`pass / 0 blocker / 0 manual / 13 resolved / 84 warnings`；third-party pack=
`TPRP-b3b7ef29c075 / 0 blocker / 7 reviewed manual`。fresh candidate backend=`2725 passed / 11 skipped /
1 warning`，frontend UI-state=`163 passed`且production build通过；docs governance、portfolio validator、source-only
archive=`958 members / 0 forbidden / SHA256 BE51D6A7670499D963DBEEA502EC13DDEF8C776DB2C1C5D962E49DCE9E281E4D`
均通过。

public repository已创建并只推送clean `main`：`https://github.com/tianrenu/TraceUSB-public`，visibility=`PUBLIC`，
remote HEAD/main exact=`cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a`且tree/author identity exact。原
`https://github.com/tianrenu/TraceUSB`继续保持`PRIVATE` permanent archive，未改变visibility或remote refs。
GitHub Actions run=`31892593244`：source-audit/frontend已success，backend后来以5 failures终止；该失败已由上方
Public Backend CI Remediation v1修复，不能把本历史快照写成remote CI全部通过。未发布binary、Release或tag，code signing/physical cross-host/真实客户验证边界不变。

---

## 2026-08-15 Internal V1 Completion & Pre-Freeze Governance v1（completed；governance contract PASS）

TraceUSB 已进入 **Internal First-Version Functional Complete / Pre-Freeze Stabilization**。第一版内部闭环固定为
Evidence → AI Investigation → Evidence-backed Claim/Finding → Review/Report/Response Guidance → Offline Handoff；
Runtime Registry exact 42 作为internal v1 frozen boundary。第43个Tool、新Windows Event schema与新analyzer不再是开放式
backlog，只能由新的现场闭环缺口和独立设计重新触发。

Codex复核确认：production `REJECT`精确指默认`SerialReadBatchPolicy.REJECT`，用于拒绝同一provider message
中的第二个read ToolCall，不表示整个Agent或single-tool-turn不可用；仓库已有多次live MiniMax单Tool与多步闭环通过
证据。设计105只执行一次candidate，`105`不是失败次数；该次`outcome_unknown`与
`root_cause=undetermined_from_bounded_v1`继续作为known limitation，不自动retry、不启用serial batch，也不阻塞
internal functional completion。

权威契约见`docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md`。physical cross-host、真实客户Evidence、
GitHub visibility/public identity/Human Ledger、code signing与public binary继续属于external或post-v1 Gate；本切片不创建
tag、不push、不调用MiniMax、不改Runtime/Tool/DB/UI。governance focused=`19 passed`，backend full=
`2733 passed / 3 skipped / 1 warning`；compileall、docs governance与`git diff --check`通过。Frontend未改动，
本切片不重复声称新的frontend或portable验证。

---

## 2026-08-15 Windows Authentication Failure-Then-Success Candidates v5（completed；source/package synthetic PASS）

保持第25个`windows_event_analyze@1.0.0`与第30个`windows_evtx_parse@1.0.0`的strict input、Tool version、
SideEffects、Evidence/Audit/replay/single-writer及fixed `windows_evtx_get_winevent_v2` script/digest不变；output升级为
`traceusb.windows_event_analysis.v5`与`traceusb.windows_evtx_parse.v5`，native nested projection升级为
`traceusb.windows_evtx_authentication_projection.v4`。只在Runtime重新验证后的Security 4625 failure与4624 success中，
按exact `target_computer + source_ip + target_user` context关联严格早于success且300秒内的至少3条failure；same timestamp
与301秒前failure排除。最多32 candidates，每项最多16个supporting IDs且始终保留success ID。

Runtime忽略service transition candidate及其ID/count/context/time/Evidence/verdict，并从最多64个通过Evidence/context/
anchor/ID/closed-field复核的observation独立重算；invalid、duplicate、time-unusable、raw>64、outer Coverage或native
extraction/projection不完整时`scan_complete=false`。candidate始终advisory/not confirmed，不形成session、password
guessing success、credential compromise、account takeover、source-host、恶意性或incident attribution。

service/Runtime/MCP/portable contract focused=`303 passed / 1 warning`；backend full=`2728 passed / 3 skipped / 1 warning`；
frontend UI-state=`163 passed`、case-fencing=`4 passed`，TypeScript/Vite build与bundle check通过（最大chunk=`498237 bytes`）；
compileall、docs governance与diff check通过。fresh embedded package=
`dist/TraceUSB-windows-authentication-failure-then-success-v5`，Agent Runtime component/release verifier=`pass`，strict
manifest=`5145/0/0/0`。dedicated native EVTX probe的v5 schema/status/burst/transition/recompute/no-verdict/exact-42/replay/
tamper/cleanup marker与final pass全部为true；portable full smoke=`exit 0`，且
`runtime_windows_event_failure_then_success_v5=True`。post-smoke Case/pycache/bytecode/runtime settings/credential/
non-fixture transient/listener/package process=`0/0/0/0/0/0/0/0`。

未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=`REJECT`不变。
真实客户账号/Event/Security EVTX、session reconstruction、LogonId correlation、cross-Evidence duplicate dedup、外部Windows、
physical cross-host、code signing、public binary与GitHub visibility未验证。下一恢复点是重新审计provider-free deterministic
analysis/release gap，不无证据新增第43个Tool。

---

## 2026-08-15 Windows Authentication Failure Burst Candidates v4（completed；source/package synthetic PASS）

保持第25个`windows_event_analyze@1.0.0`与第30个`windows_evtx_parse@1.0.0`的strict input、Tool version、
SideEffects、Evidence/Audit/replay/single-writer及fixed `windows_evtx_get_winevent_v2` script/digest不变；output升级为
`traceusb.windows_event_analysis.v4`与`traceusb.windows_evtx_parse.v4`，native nested projection升级为
`traceusb.windows_evtx_authentication_projection.v3`。只对Runtime重新验证后的Security 4625、timezone-aware且
`time_uncertain=false`的failure observation，按`source_ip`、`target_user`和二者组合执行fixed 300秒window、
minimum 3、最多32 candidates、每项最多16 supporting observation IDs的deterministic聚合。相同observation ID去重，
不同Evidence duplicate export不去重，三个dimension允许重叠。

Runtime忽略service candidate及其ID/group/count/time/Evidence/verdict，并从最多64个通过Evidence/context/anchor/ID/
closed-field复核的observation独立重算；invalid、duplicate、time-unusable、raw>64、outer Coverage或native extraction/
projection不完整时`scan_complete=false`。candidate始终advisory/not confirmed，不表示password spray、brute force、
credential compromise、source-host、恶意性或incident attribution；0 candidate不证明历史absence。

service pure parser=`41 passed / 1 warning`；Windows parser/Runtime/MCP/smoke-helper直接相关aggregate=`297 passed /
1 warning`；backend full=`2722 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`，TypeScript/Vite build与
bundle check通过（最大chunk=`498237 bytes`）；compileall、docs governance与diff check通过。fresh embedded package=
`dist/TraceUSB-windows-authentication-failure-bursts-v4`，Agent Runtime component/release verifier=`pass`，strict
manifest=`5144/0/0/0`，dedicated native EVTX probe的v4 schema/status/burst/recompute/no-verdict/exact-42/replay/tamper/
cleanup marker与final pass全部为true，portable full smoke=`exit 0`。post-smoke Case/pycache/bytecode/runtime settings/
credential/non-fixture transient/listener/package process=`0/0/0/0/0/0/0/0`。

前两次package build分别因错误Agent source root缺少`component.json`、复制包中的component不满足toolchain provenance而
fail closed；最终仅使用canonical `build/agent-runtime/<commit>` component通过，没有放宽verifier。未调用MiniMax、
Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=`REJECT`不变。真实客户账号/
Event/Security EVTX、password spray/brute force detection、session reconstruction、cross-Evidence duplicate dedup、外部
Windows、真实SSD/physical cross-host、code signing、public binary与GitHub visibility仍未验证。下一恢复点是重新审计
provider-free deterministic analysis/release gap，不无证据新增第43个Tool。

---

## 2026-08-15 Current-HEAD Source-only Readiness Refresh v2（completed；local deterministic / external Gate blocked）

针对冻结source HEAD=`28e30fced7521ab29332d401a82e065a8d0e0609`重新运行private full-history audit，并以
placeholder identity构建offline single-root clean-history probe。private audit仍为
`fail / 1 blocker / 105 manual / 85 warnings`；唯一blocker继续是reachable private history中的
`known_customer_identifier` fingerprint，报告不保留原值，未重写/filter/rebase/squash private history。

clean probe=`CPH-0d6ff8dab04a`，candidate commit=`2d82a774ec8222cd2b33e3a28002b8038c082114`、tree=
`50266b018ee1edb4b7c67ea517925b5fcb4bcf95`；tree/ls-tree/object-set exact、single root、1 ref、0 remote、
strict fsck、clean worktree均通过。candidate audit=`manual_review_required / 0 blocker / 13 manual / 84 warnings`，
`source_only_boundary=pass`、`public_repository_surface=pass`。source archive=`895 files / 4,623,130 bytes /
0 forbidden`，SHA256=`f405a2908cac6d5c0e6ee95f70fd5dca3801cd6cc434af9488c4ed9f9befcfaf`；third-party manual
fingerprints相对2026-08-09基线保持exact不变。

为避免两个新增synthetic Windows Event hostname扩大clean candidate人工复核面，test fixture已改为明确
`TRACEUSB-*-SYNTHETIC`标识；定向tests=`2 passed / 1 warning`，Open Source/Clean History/Third Party/Docs
focused=`69 passed`，compileall、source/candidate docs governance、portfolio validator、archive inspection与
`git diff --check`均通过。delta evidence位于
`build/release-hardening/current-head-source-readiness-delta-20260815-v2/`，JSON SHA256=
`bc8d01c16e71cedaae562058e17c1e983a84c90fe950bc328a944bfc3dc4962a`。

`publication_identity_confirmed=false`、`remote_actions_performed=false`、`visibility_ready=false`保持；未填写human
Ledger，未运行network/remote/push/GitHub visibility/Release/binary动作，也未给出许可证法律结论。因此本切片只
证明local deterministic clean candidate可构造，不是final public candidate。final public identity、human Ledger、
remote CI与visibility仍需用户外部决策/动作；内部工程恢复点继续审计下一项provider-free deterministic
analysis/release gap。

---

## 2026-08-15 Windows Authentication Status Semantics v3（completed；source/package PASS）

现有第25个`windows_event_analyze@1.0.0`与第30个`windows_evtx_parse@1.0.0`未增加输入、Tool、SideEffects、writer
或authority；output分别升级为`traceusb.windows_event_analysis.v3`与`traceusb.windows_evtx_parse.v3`，native nested
projection升级为`traceusb.windows_evtx_authentication_projection.v2`。只对正确Security context的4625，根据
validated canonical `status/sub_status`派生closed semantic；Runtime忽略service payload中的伪造semantic并独立
重算。semantic不进入`present_fields[]`，不解析Message/FailureReason/XML/localized text，也不形成credential
verdict、password spray、账号枚举、恶意性或incident attribution结论。fixed
`windows_evtx_get_winevent_v2` script/digest保持不变。

focused=`48 passed / 243 deselected / 1 warning`，directly related aggregate=`318 passed / 1 warning`，backend full=
`2716 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`、case-fencing=`4 passed`，build/bundle、
compileall、docs governance与diff check通过。fresh embedded package=
`dist/TraceUSB-windows-authentication-status-semantics-v3`，component/Agent Runtime smoke=`pass`、smoke前后strict
manifest=`5143/0/0/0`、dedicated EVTX probe 17项输出marker（含final pass）均为true、portable full smoke=`exit 0`，
post-smoke hygiene=`0/0/0/0/0/0/0/0`。

本切片未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=
`REJECT`与`undetermined_from_bounded_v1`不变。真实客户账号/Event/Security EVTX、全部NTSTATUS、session/burst、
多日志关联、外部Windows、真实SSD/physical cross-host、code signing、public binary与GitHub visibility仍未验证。
下一恢复点是重新审计下一项provider-free deterministic analysis/release gap，优先深化现有42个Tool，不无证据新增
第43个Tool。

---

## 2026-08-15 Native EVTX Structured Authentication v2（completed；source/package PASS）

现有第30个`windows_evtx_parse@1.0.0`未增加输入、Tool、writer或authority；output schema升级为
`traceusb.windows_evtx_parse.v2`。fixed `windows_evtx_get_winevent_v2`只对正确Security /
Microsoft-Windows-Security-Auditing context的4624/4625调用EventRecord `ToXml()`，以禁用resolver的XML
document读取exact closed EventData names；XML、exception和未允许字段不输出。parser把closed extraction status、
Coverage与authentication observations写入既有parsed derived artifact，Runtime再按source Evidence、record anchor、
category/context、stable ID和closed normalization复核最多64项。Message不参与认证解析；raw XML、SID、password/
hash/token与authentication material不进入ToolOutcome。

focused=`19 passed / 285 deselected / 1 warning`，directly related=`304 passed / 1 warning`，backend full=
`2702 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`、case-fencing=`4 passed`，build/bundle、
compileall、docs governance与diff check通过。local Application EVTX fixed converter source smoke=`converted / 25 /
25 not_applicable / closed keys+status true`；本机Security EVTX export不可用，未声明actual authentication extraction
pass。fresh embedded package=`dist/TraceUSB-native-evtx-structured-authentication-v2`，component=`pass`、smoke前后
strict manifest=`5142/0/0/0`、dedicated EVTX probe 15项required marker与final pass均为true、portable full smoke=
`exit 0`，post-smoke hygiene=`0/0/0/0/0/0/0/0`。

本切片未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=
`REJECT`与`undetermined_from_bounded_v1`不变。真实客户Security EVTX、跨平台parser、外部Windows、真实SSD/
physical cross-host、code signing、public binary与GitHub visibility仍未验证。下一恢复点是继续审计下一项
provider-free deterministic analysis/release gap，优先深化现有42个Tool而不是无证据新增第43个Tool。

---

## 2026-08-15 Windows Event Structured Authentication v2（completed；source/package PASS）

现有第25个`windows_event_analyze@1.0.0`未增加输入、Tool、writer或authority；output schema升级为
`traceusb.windows_event_analysis.v2`。只在Security / Microsoft-Windows-Security-Auditing context的
4624/4625中读取显式`EventData|event_data` mapping或closed top-level aliases，投影bounded target user/
domain、logon type、canonical source IP/port、workstation、authentication package及4625 status/substatus。
Message、XML、localized text、SID、password/hash/token与command/process内容不解析或返回；server再次验证
record anchor/category/context并重算closed details、label、present fields和Evidence refs。

parser=`21 passed`，Windows Event focused=`26 passed / 178 deselected / 1 warning`，直接相关=`275 passed /
1 warning`，backend full=`2700 passed / 3 skipped / 1 warning`；frontend UI-state=`163 passed`、case-fencing=
`4 passed`，build/bundle、compileall、docs governance与diff check通过。fresh embedded package=
`dist/TraceUSB-windows-event-structured-authentication-v2`，component=`pass`、smoke前后strict manifest=
`5141/0/0/0`、portable full smoke=`exit 0`且12个Windows Event markers全部通过，post-smoke hygiene=
`0/0/0/0/0/0/0/0`。

本切片未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=
`REJECT`与`undetermined_from_bounded_v1`不变。该切片收口时的native converter gap已由上方Native EVTX v2关闭；
真实客户日志/账号、
外部Windows、真实SSD/physical cross-host、code signing、public binary与GitHub visibility仍未验证。下一恢复点
是重新审计下一项provider-free deterministic analysis/release gap，优先深化现有Tool而不是新增第43个Tool。

---

## 2026-08-15 Safe Archive Local Header Consistency v2（completed；source/package PASS）

现有第37个 `safe_archive_inventory@1.0.0` 未新增输入、Tool或authority；output schema升级为
`traceusb.safe_archive_inventory.v2`。在既有ZIP/ZIP64 central-directory inventory基础上，parser对全部
bounded member读取fixed 30-byte local header与filename，验证offset/signature/flags/method/name、适用的
CRC/size、compressed data range、duplicate offset与extent overlap。local extra只计长度并seek跳过；data
descriptor、compressed payload、member content与CRC payload均不读取或验证。closed issue会阻断extraction，
但local-header一致仍不是内容安全、恶意性、感染或incident attribution结论。

pure parser=`27 passed`，最终focused=`34 passed / 224 deselected / 1 warning`，directly related=
`419 passed / 1 warning`，backend full=`2696 passed / 3 skipped / 1 warning`，UI-state=`163 passed`，
TypeScript/Vite build、source probe、compileall、docs governance与diff check通过。fresh package=
`dist/TraceUSB-safe-archive-local-header-consistency-v2`，component=`pass`、smoke前后strict manifest=
`5140/0/0/0`、portable full smoke=`exit 0`、packaged dedicated probe=`pass`、post-smoke hygiene=
`0/0/0/0/0/0/0`。

本切片未调用MiniMax、Luna或Claude Code；Registry exact 42、production Runtime/Gateway/serial-read policy=
`REJECT`，`undetermined_from_bounded_v1`不变。真实客户Archive、外部Windows、真实SSD/physical cross-host、
code signing、public binary与GitHub visibility仍未验证。下一恢复点是重新审计下一项provider-free
deterministic analysis/release gap，优先深化现有Tool而不是新增第43个Tool。

---

## 2026-08-15 File Sample PE Linkage v2（completed；source/package PASS）

现有第33个 `file_sample_analyze@1.0.0` 未新增输入或Tool；output schema升级为
`traceusb.file_sample_analysis.v2`。stdlib parser现在支持PE32/PE32+ bounded import DLL/name/ordinal
与export name/ordinal/forwarder；RVA只能唯一映射到header或file-backed section。overlap ambiguity、
virtual tail、out-of-file/out-of-scan、missing/unterminated name/table和scan/count/return limit全部
形成deterministic limitation，不能被解释为0-hit或完整解析。

固定上限为64 import libraries、每库64/总计512 symbols、512 export names、4096 function slots和96
returned exports。Tool仍Evidence-scoped、offline/read-only，不执行样本、不返回raw bytes/host path，
不调用YARA/AV/情报/LLM，不写Evidence/Artifact/Graph/Task/Claim/Command/Audit，也不形成恶意性、感染或
incident attribution verdict。completed replay继续只复用durable ToolOutcome。

final focused=`20 passed / 1 warning`，directly related=`537 passed / 1 warning`，backend full=
`2681 passed / 3 skipped / 1 warning`；compileall、docs governance与diff/hygiene通过。fresh package=
`dist/TraceUSB-file-sample-pe-linkage-v2`，component=`pass`、smoke前后strict manifest=`5139/0/0/0`、
portable smoke=`exit 0`，v2 import/export linkage/hash/IOC/no-raw/no-verdict/read-only keys全部为true，
post-smoke hygiene=`0/0/0/0/0/0/0`。

本切片未调用MiniMax，Registry exact 42、production Runtime/Gateway/serial-read policy=`REJECT`，
`undetermined_from_bounded_v1`不变。真实客户、真实恶意样本、外部Windows、真实SSD/physical
cross-host、code signing、public binary与GitHub visibility仍未验证。下一恢复点是重新审计下一项
provider-free deterministic analysis/release gap；默认继续深化现有Tool而不是新增第43个Tool。

---

## 2026-08-15 PowerShell SHA256 module independence v1（completed；source/package PASS）

107 full regression在未归一化环境曾有8个PowerShell integration failure；ASCII system module path只证明
root cause是module discovery，不是可接受的产品修复。当前7个 release/runtime/toolpack/media standalone
scripts已移除全部 executable `Get-FileHash`，改用script-local `.NET File.OpenRead` +
`SHA256.Create()` bounded streaming helper；结果exact lowercase 64-hex并在`finally` dispose。

SHA256修复后的首轮原始环境Gate为`6 passed / 2 failed`：TShark/YARA-X随后到达的
`Get-AuthenticodeSignature`仍无法auto-load。两个脚本现于staging前从当前PowerShell `$PSHOME`绝对导入
built-in Security module，仍复用原cmdlet与signer/status判断。最终focused + build contract + exact
8-test=`84 passed`，directly related=`245 passed`，Windows PowerShell 5.1 focused + exact 8-test=
`52 passed`，未归一化backend full=`2669 passed / 3 skipped / 1 warning`。compileall、docs governance、
7-script parse与diff check通过。

fresh embedded package=`dist/TraceUSB-powershell-sha256-independence-v1`，component=`pass`、smoke前后strict
manifest=`5138/0/0/0`、portable smoke=`exit 0`，post-smoke Case/pycache/bytecode/runtime settings/credential/
transient/listener=`0/0/0/0/0/0/0`。未调用MiniMax，不新增Tool/DB/schema/authority/retry/fallback或UI；
Registry exact 42、生产Runtime/Gateway/serial-read policy=`REJECT`，105 live root cause继续为
`undetermined_from_bounded_v1`。真实客户、外部Windows、SSD/physical cross-host、签名/public binary仍未
验证。下一恢复点是重新审计provider-free reliability/release backlog，不把本修复当成provider retry授权。

---

## 2026-08-15 Runtime projector failure coherence v1（completed；provider-free/source/package PASS）

未调用provider的production-path fault matrix确认：distinct Agent message共享millisecond timestamp时，既有pending
checkpoint会错误冲突；durable `outcome_unknown`释放owner后，后续server projector failure无法把
`runtime_event_stream_failed`refine到空Run code，guidance因而降级为`unknown_runtime_failure`。before
artifact=`fail`，SHA256=`4F2F2FE3F5BAB71C72EA22C5901CDCB08982257305143915906EAF236D5ECC24`。

最小修复不改pending schema：当前projector实例以内存`item_id`区分same-ms顺序消息；same item mutation与
restart未知identity继续fail closed。Store只允许latest unknown owner generation在空code、无terminal
authority时refinement一次；stale owner、无unknown child、existing code和terminal authority保持不可改写，
unknown ToolOutcome/no-replay/无terminal artifact不变。

after source/package probe byte-identical且`status=pass`，SHA256=
`B6779192CCF3C38A1737ED07D2345E271D1FB560270B184ADA3395F8C4B53919`；projector/store=`66 passed`、probe=
`1 passed`、related Runtime=`106 passed`、backend full=`2625 passed / 3 skipped / 1 warning`。compileall、docs
governance与diff check通过。fresh embedded package=`dist/TraceUSB-runtime-projector-failure-coherence-v1`，
component=`pass`、smoke前后strict manifest=`5137/0/0/0`、portable smoke=`exit 0`、post-smoke Case/pycache/
pyc/runtime settings/auth-or-local-env/listener=`0/0/0/0/0/0/0`。

本切片未调用MiniMax，未新增Tool/DB/schema/authority/retry/fallback，也未修改finalizer、prompt/provider
protocol或UI。deterministic同型缺陷不等于105 live根因证明；live root cause继续为
`undetermined_from_bounded_v1`。Registry exact 42、生产Runtime/Gateway/serial-read policy=`REJECT`；真实
客户、外部Windows、SSD/physical cross-host、签名/public binary仍未验证。下一步重新审计provider-free
reliability backlog；若另开live candidate，必须作为独立Gate重新冻结，不能把本结果当成retry授权。

---

## 2026-08-15 Findings-first diagnostics failure disposition v1（completed；bounded root cause unknown）

已新增双输入 hash-pinned strict disposition，只消费上一 candidate 的 bounded `live-quality.json` 与 failed
`evidence-index.json`。它 exact 验证 Gateway 前三次 completed/第四次 cancelled、Runtime
projector_error/server code、4 observed vs 3 accepted Agent message、三个 durable ToolCall 与
`claim_propose=outcome_unknown`、failure guidance/scenario code 及 index link；duplicate/extra/non-scalar、
bool-as-int、raw/path/secret 等均 fail closed，输出不复制 ID、时间戳、raw 或 exception detail。

source/package disposition byte-identical，SHA256=
`71140f0d736a7ab788b35d67450f310ea1703951b1c079caed024a75609d79f4`；结论为
`transport_classification_authority=not_reliably_finalized`、`claim_outcome=outcome_unknown_no_replay`、
`failure_code_coherence=mismatch_observed`、`root_cause=undetermined_from_bounded_v1`。checkpoint collision、
Claim side effect、cancel origin 与 failure-code mismatch 原因都没有被猜成事实。

focused + directly related finalizer/runner/Quality/Runtime regression=`190 passed`；fresh embedded package=
`dist/TraceUSB-findings-first-diagnostics-failure-disposition-v1`，component=`pass`、smoke 前后 manifest=
`5135/0/0/0`、portable smoke=`exit 0`、post-smoke Case/pycache/pyc/runtime settings/listener=`0/0/0/0/0`。
本周期未调用 MiniMax，未修改 production authority/Runtime/Gateway/Tool/schema/prompt/retry。

下一恢复点是 provider-free deterministic Runtime fault matrix：projector exception after durable ToolCall、
pending checkpoint same-millisecond collision、outcome-unknown no-replay、durable/server failure-code coherence。
在该矩阵给出证据前不直接修改 projector、不 retry provider。Registry exact 42、生产 Runtime/Gateway/
serial-read policy=`REJECT`；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-15 Findings-first diagnostics-aware live candidate v1（single call；finalizer FAIL）

source/package finalizer preflight、package component、strict manifest=`5132/0/0/0`、Runtime health 与
pre-live hygiene 全部通过后，只执行了一次 `independent_security_finding` + single-tool-turn candidate；
没有 retry、第二场景、prompt rerun、serial-read candidate 或 direct Gateway canary。

runner=`transport_failed` / exit `4`，semantic evaluator 未进入。Gateway 前 3 request completed、第 4 个
cancelled；durable sequence 为 `case_status_read(completed) → triage_correlation_analyze(completed) →
claim_propose(outcome_unknown)`。Runtime observation closed、closure=`projector_error`、server code=
`runtime_event_stream_failed`，scenario failure code=`unknown_runtime_failure`。

diagnostics-aware finalizer 因 `durable:outcome_unknown`、`scenario:durable_outcome_unknown` 与
`outcome:closure_code_mismatch` 返回 index `status=fail`。因此该次不能写成已可靠分类的 transport outcome，
也不是 semantic fail/pass。artifact scan、post-live health/component/manifest/hygiene 均通过；live SHA256=
`9a65e8a912649362f6cebad608cc1c035e24f3d49a9ebcf713657d1dc2cc7808`，failed index SHA256=
`02d41bd61db078a7eee07b9637e79bfb5edea8a8080e312b6411290d759e0917`。

下一恢复点是 provider-free reliability disposition/remediation，只定位 projector/server/scenario failure-code
coherence 与 outcome-unknown contract；禁止 retry provider。Registry exact 42、生产 Runtime/Gateway/
serial-read policy=`REJECT`；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-15 Findings-first diagnostics-aware finalizer v1（completed；provider-free/source/package PASS）

已新增 versioned diagnostics-aware finalizer/preflight，复用 event-handoff validator 但保持两个 historical
finalizer 不变。completed pass/fail 必须 exact 验证 Claim 与 terminal diagnostics、required terminal
verdict 及 failure-code parity；provider unavailable/transport failed 不接受伪造 diagnostics authority。
bounded summary 仅保留 closed enum/count/status，unknown enum、path、raw、ID、secret 不回显；non-scalar 与
bool-as-int ordinal 均 fail closed。

new finalizer focused=`19 passed`；directly related regression=`254 passed / 1 warning`；source/package
四状态 preflight byte-identical、`provider_called_by_preflight=false`，SHA256=
`4292257ec540e1de5ed3dbf0e759591fb6bdd715a8bc73b31e713c0d79c3acdf`。fresh embedded package=
`dist/TraceUSB-findings-first-diagnostics-aware-finalizer-v1`，component=`pass`、smoke 前后 manifest=
`5132/0/0/0`、portable smoke=`exit 0`、post-smoke Case/pycache/runtime settings/listener=`0/0/0/0`。

本周期未调用 MiniMax，未修改 prompt/provider protocol、生产 authority、Tool/DB/schema/UI 或
retry/fallback；Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`。当前恢复点是将新的
single live semantic candidate 作为独立切片冻结前置条件；finalizer pass 只表示分类可靠，不表示 semantic
pass、根因已确认或生产启用。真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-14 Findings-first bounded semantic diagnostics v1（completed；provider-free/source/package PASS）

`agent_quality_gate` 已增加两个 optional/read-only diagnostic projection：Claim outcome 只输出 validated
decision/classification/finding enum、allowlisted warning/status、boolean 与 count；terminal forbidden
scanner 只输出 closed surface/category/count，node overflow fail closed。两者均 `required=false`，不改变
既有 required failure code、quality status、Claim/Review/Report authority 或 durable outcome，也不保存
Claim text、ID、coverage、matched value、raw/path/secret/unknown status。

provider-free durable fixture 已证明 accepted Claim 仍 pass；rejected Claim + forbidden terminal 仍为
quality fail、confirmed Claim refs=0，并安全投影 Claim Gate warning 与 terminal raw-field category。
focused=`20 passed`；directly related Quality/Claim/Findings/Review/Chat/live-harness regression=
`232 passed / 1 warning`；source/package probe byte-identical、`provider_called=false`，SHA256=
`159e5c08e24961acbad50d6e321eb38631b8d1ee1af039aabfc39ba2fb93c1a7`。

fresh embedded package=`dist/TraceUSB-findings-first-bounded-semantic-diagnostics-v1`，component=`pass`、
smoke 前后 strict manifest=`5129/0/0/0`、portable smoke=`exit 0`、post-smoke Case/pycache/runtime
settings/listener=`0/0/0/0`。错误 runtime source 层级与未禁用 packaged probe bytecode 的两次 harness
调用均由 embedded/manifest Gate fail closed，clean rebuild 后全部通过；不作为产品失败。

本周期没有调用 MiniMax，没有修改 prompt/provider protocol、生产 authority、Tool/DB/schema/UI 或
retry/fallback；Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`。这些 synthetic
diagnostics 不能 retroactively 定位上一 live candidate；当前恢复点是在新的 provider-free、versioned
finalizer/preflight 中把两个 diagnostic schema 设为 exact required evidence，再决定是否放行新的单一
live candidate。真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-14 Findings-first semantic failure disposition v1（completed；root cause remains bounded unknown）

已新增 `scripts/disposition_findings_first_semantic_failure.py`，对上一切片的 exact SHA256
`live-quality.json` 做 provider-free strict classification。结果确认：transport/handoff complete；
completed `claim_propose` 不能解释为 confirmed Claim；verified confirmed Claim=0，Review verified Claim
parity=0 且 finding=0，所以 Review empty 是一致下游投影。terminal forbidden-content boundary 已失败，
但现有 v1 artifact 不含 Claim decision/warnings 或 forbidden match category，因此 root cause 必须为
`undetermined_from_bounded_v1`，不得猜成 MiniMax、prompt、Claim 或 Review defect。

source/package disposition byte-identical，SHA256=
`e5409bfe64540b2a6de7b0f0295e1adf7560b43286801d7a5db1e223c1a0c1db`；script SHA256=
`fb95ede6437fe52f684eaad6084713ef43627bf22fb4661c9f941db48d29e996`。focused=`19 passed`；直接相关
Quality/Claim/Findings/Review=`124 passed / 1 warning`。fresh embedded package=
`dist/TraceUSB-findings-first-semantic-failure-disposition-v1`，component=`pass`、smoke 前后 manifest=
`5127/0/0/0`、portable smoke=`exit 0`、post-smoke Case/pycache/runtime settings/listener=`0/0/0/0`。

本周期没有调用 MiniMax，没有修改生产 authority/app/schema/Tool/Runtime/provider protocol；
`automatic_retry=false`、`production_enablement=false`、Registry exact 42、production policy=`REJECT`。
下一恢复点是 bounded Claim outcome / terminal forbidden-category diagnostics 与 provider-free deterministic
reproduction；在该诊断完成前禁止 retry/prompt rerun/provider protocol change。真实客户、外部 Windows、
SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-14 Findings-first live event handoff 语义重入 v1（completed；semantic quality fail）

本切片已将 probe-only `MiniMaxGatewayDiagnostics` 与 `RuntimeEventStreamDiagnostics` 同时注入唯一
Findings-first candidate，并新增 `not_started|closed|invalid` Runtime observation state 与 versioned
live finalizer。历史 finalizer 未修改；生产 observer 默认 `None`，Registry exact 42，生产
Runtime/Gateway/serial-read policy=`REJECT`。

代码验证：runner/finalizer focused=`89 passed`，related Runtime/Gateway/Quality/Store=`410 passed /
1 warning`，backend full=`2541 passed / 3 skipped / 1 warning`；compileall、docs governance、diff check
通过。fresh embedded package=`dist/TraceUSB-findings-first-live-event-handoff-reentry-v1`，component=
`pass`、manifest=`5125/0/0/0`、portable smoke=`exit 0`、source/package diagnostics/Oracle parity、
health/hygiene/runner hash=`pass`。provider-free evidence index SHA256=
`8114c6d51c869dea10a7441331d82450e16051c6703e7ea093aa16133f4bf596`。

只确认 Key 存在后执行的唯一 MiniMax-M3 candidate 为 `completed_quality_fail`，不是 transport failure：
Gateway 6 request completed；Runtime Run=completed、observation=`closed`、closure=`turn_terminal/null`；
5 个 ToolCall 按 Findings-first 顺序全部 completed，`outcome_unknown=0`。semantic evaluator 未通过
`terminal_response_no_forbidden_content`、`scenario_finding_confirmed`、
`review_contains_scenario_finding`。没有 retry、第二场景、prompt rerun、serial-read candidate 或
direct Gateway canary。

live artifact SHA256=`97306d82f782d4f18fc90cbc982c10a7efafbc79720c244de4b55eb204ed166c`；
`build/live-validation/20260814-findings-first-live-event-handoff-reentry-live-v1/evidence-index.json`
status=`pass`、SHA256=`68cad0e3014c4a82e0f059738534a8416f0364f4b055f7c53e3f1e19b65cf583`；post-live
manifest/component/health/hygiene/artifact scan 均通过。index pass 只证明候选分类可靠，不能写成
semantic pass 或生产启用。下一恢复点是 provider-free semantic failure disposition，不立即重试
MiniMax；真实客户、外部 Windows、SSD/cross-host、签名/public binary 仍未验证。

---

## 2026-08-14 Runtime Event-Stream Handoff Reliability v1（Phase A；completed；Sol targeted PASS）

本切片已完成 probe-only `RuntimeEventStreamDiagnostics`、Runtime/Turn Driver/MCP 接入、
deterministic fault matrix、completed replay exact-once、fresh-owner adopt、side-effect uncertainty
persistence cut、source/package parity 与 secret/path/raw 扫描。诊断器默认 `None`，不是 authority；
生产 Runtime/Gateway/serial-read policy 继续 `REJECT`，Registry exact 42，未调用 MiniMax。

Sol targeted `remediation_check` 在 v3 基础上又发现并修复两项 P1 finalizer fail-open：happy-path
event kind multiset 现在必须与 `event_counts` exact 一致；completed `turn_terminal` 必须使用
`server_failure_code=None`。同时修复对应负向测试依赖 frozenset iteration order 的非确定性。
最终 verdict=`PASS`，P0/P1/P2/P3=`0/0/0/0`；review fingerprint=
`a330cef785f1c18172542a756f774ae183a6c0b10654b2abb62e5a5815ea3ec6`，算法为
`traceusb.sol_targeted_review_fingerprint.v2`（branch、HEAD、porcelain entry set、非文档
tracked/staged diff、非文档 untracked 内容 SHA256、v4 evidence index 与 package manifest；
closeout 文档内容由 docs governance 独立验证，避免 fingerprint 自引用）。

当前验证：focused=`17 passed`；affected Runtime/Composition/MCP/Projector/Store=`240 passed /
1 warning`；full backend=`2506 passed / 3 skipped / 1 warning`；compileall、docs governance、
`git diff --check` 均通过。fresh package=`dist/TraceUSB-runtime-event-handoff-remediation-v4`：
component=`pass`、strict manifest=`5123/0/0/0`、source/packaged probe 与 strict finalizer=`pass`、
portable smoke=`exit 0`，post-smoke health/hygiene=`pass`。v4 index=
`build/live-validation/20260814-runtime-event-stream-handoff-remediation-v4/evidence-index.json`，
SHA256=`60C2E9F45D0BC967C3F98B38F12107C7FB951D2E2EC70BE0364E1050FB6A5022`；index 引用的
`source_probe.json` / `packaged_probe.json` 均存在，canonical payload SHA256 均为
`ff3eff90f0dfa54192615d5c522b2028fe17e83beee4c5c9f328fb5f1f5a26ec`。

该结论只证明本机 source/package synthetic handoff reliability，不 retroactively 定位旧 live
MiniMax candidate，也不代表 live semantic quality、真实客户、外部 Windows 10、真实 SSD /
physical cross-host、code signing、public binary 或 GitHub visibility 已完成。后续恢复点以
`docs/dev/TASK_PROGRESS.md` 和 `docs/dev/ROADMAP.md` 顶部为准。

---

## 2026-08-14 Findings-first provider diagnostics v1（deterministic Gate、Sol acceptance 与唯一 live candidate 已收口）

同一 Sol 的首次 acceptance 发现 P1：证据 finalizer 硬编码 `provider_called=false`，未验证 diagnostics/Oracle/
preflight 的状态、调用标志和 source/package parity；另有 BOM-less UTF-16 测试缺口。现已修复并新增严格
`gate-input-summary`、7 类篡改负向测试、BOM-less UTF-16 测试，以及 preflight 的显式
`provider_called=false`。

remediation-v2 fresh package 为 `dist/TraceUSB-findings-first-provider-diagnostics-v1`；证据索引见
`build/live-validation/20260814-findings-first-provider-diagnostics-remediation-v2/evidence-index.json`。
当前证据：focused=`139 passed`，完整 backend remediation 重跑=`2485 passed / 3 skipped / 1 warning`，portable
smoke=`exit 0`，component=`pass`，manifest=`5946/0/0/0`，health/hygiene/
runner-hash/artifact-scan/index=`pass`，source/package diagnostics 与 Oracle parity=`pass`，preflight=
`not_run/provider_called=false`。随后按放行条件执行了唯一一次 MiniMax-M3 candidate。

同一 Sol targeted acceptance=`PASS`，P0/P1/P2/P3=`0/0/0/0`；仅执行一次
`independent_security_finding` + `--single-tool-turn-candidate`，没有 retry、第二场景、prompt rerun、
serial-read candidate 或 direct Gateway canary。结果为 `transport_failed`，Run=`interrupted`，
`failure_code=runtime_event_stream_failed`，`semantic_evaluator_entered=false`；因此语义质量未评估，不能
解释为语义失败或 MiniMax 根因。bounded diagnostics=`valid`（candidate=`1`、closure=`true`、overflow=`false`），
durable Tool sequence=`valid`（2 completed、`outcome_unknown=0`），`case_cleanup=true`、
`automatic_retry=false`、`raw_provider_content_persisted=false`、`secret_scan_passed=true`。

live 脱敏证据：`build/live-validation/20260814-findings-first-provider-diagnostics-live-v1/live-quality.json`，
SHA256=`b81ed6f8795006e59b691ab58c329b26a3e0d08665f9db813342162599560648`。post-live bounded scan/index
见同目录 `artifact-scan.json` 与 `evidence-index.json`（均=`pass`；index SHA256=`c27ada82aea88f1e09d294c658bd4f5a7b4f3c76c2d4e0d5c13ca580868e963e`），
由 `scripts/finalize_live_provider_quality_evidence.py` 生成；component 原始 verifier（含路径字段）不进入
bounded index。post-live health、manifest、component verifier、Case/listener/pycache/runtime settings hygiene
全部通过（health/manifest/component exit=`0`，manifest=`5946/0/0/0`，hygiene=`clean_package`）。生产 Runtime/Gateway/serial-read policy
继续 `REJECT`，Registry exact 42，不新增 Tool 43、DB/schema/authority/审批 Gate 或 UI。真实客户、外部
Windows 10、SSD/physical cross-host、OS process-kill、签名和 public binary 仍未验证。

## 2026-08-11 Findings-first offline reliability remediation v1（source/package synthetic；Sol PARTIAL 后已修复）

上一轮 Sol acceptance 返回 `PARTIAL`（P0/P1=0，P2=3，P3=1）。本次 Luna remediation 已关闭
全部指出的直接缺口：无效 `start_run` response 在非空 `run_id` 校验前保持 `pre_acceptance`；
shutdown/cleanup fault 通过同一 bounded failure projector 重建完整 artifact，并保留 durable counts
authority、`automatic_retry=false`、raw/secret marker 和 evaluator marker；P0 matrix 只保留
2.0.18 canonical 条目；fresh Gate 原始 smoke、manifest、health/hygiene transcript 与 SHA256
已写入 `build/live-validation/20260811-findings-first-offline-reliability-remediation-v2/`。

最终验证：runner focused=`42 passed`；受影响 Runtime/Agent=`164 passed / 1 warning`；compileall、
docs governance、`git diff --check` 通过。fresh package
`dist/TraceUSB-findings-first-offline-reliability-v2` 的 component verifier=`pass`、source/package
Oracle 均 `status=pass` 且 payload SHA256 相同（`612124F...DB2B`）、packaged help exact-one、
无 scenario preflight=`not_run`/exit 2、embedded portable smoke=`exit 0`、最终 strict manifest=
`5114/0/0/0`、health=`switch_safe=true`、active Run/Case=`0`、8765/8766 无监听、Case/pycache/
`runtime_settings.json` 清理完成；source/package runner SHA256 相同（`A9431B...AC32`）。

本周期不调用 MiniMax、不重试上一 candidate、不执行第二场景或 direct Gateway canary，不改变
production Runtime/Gateway/authority、Registry exact 42、`SerialReadBatchPolicy.REJECT`。证据仅支持
local/source/packaged synthetic reliability；不扩大为 live semantic pass、真实客户、Windows 10
外部主机、真实 SSD/physical cross-host、OS process-kill、签名、public binary 或 GitHub visibility
完成。Sol acceptance 的 P2/P3 已由上述直接回归与 Gate 证据处理，未触发新的 full acceptance；下一步
是记录 disposition、最终提交本地 commit（不 push）。

## 2026-08-10 Agent Run Failure Guidance / Conversation Recovery UX v1（done local/source/packaged synthetic）

本周期把 Runtime 的受控失败边界投影为只读 `traceusb.agent_run_failure_guidance.v1`，并接入
`get_run/list_runs`、`map_runtime_agent_chat_response`、live quality probe 与 AI Investigation
Console 的 timeline/history/runtime panel。投影只消费 current-Case durable Run/ToolCall：closed
code/category/phase/reason/action、ToolCall counts、`automatic_retry=false`；未知值 generic
fail-closed。raw error/path/stderr/provider payload/secret 不进入 API/UI，不创建 Run/Tool/Task，
不自动 retry/replay，现有 Case Dossier 不被失败 Run 覆盖。

前端 `RuntimeFailureGuidance` 提供 zh-CN/en-US 渐进披露与 controlled diagnostic details；terminal
Run 不再显示无效 retry/replay 控件。backend core projector/API/Chat regression=`50 passed`（guidance 8 +
Chat 30 + runs 12），expanded failure-guidance/probe/taxonomy set=`77 passed`（probe 24 + taxonomy 3），扩展
Runtime/Agent regression=`240 passed / 1 warning`；frontend UI-state=`163 passed`、case-fencing=`4
passed`；Vite/build/bundle、compileall、docs governance、diff check 均
通过。fresh package=`dist/TraceUSB-runtime-failure-guidance-conversation-v13`，component verifier=`pass`、
portable smoke=`exit 0`（embedded runtime；仍不是 cross-host 证据），smoke 后 strict manifest=`5113/0/0/0`。
Packaged Browser QA=`build/release-hardening/runtime-failure-guidance-v1/browser-qa.json`：synthetic
failure Runs、390×844 与 1280×720 的 zh-CN/en-US、Drawer 无横向溢出、controlled diagnostic 可展开、
console error/warn=`0/0`；v13 package 使用最新 `app-investigation-console-CvGz0-L-.js` asset，
raw detail 只验证 projection 不暴露/不包含，不宣称 durable raw detail 从未持久化。

本证据仅支持 local/source/packaged synthetic；不代表 live MiniMax semantic quality、真实客户、
Windows 10 外部主机、真实 SSD/physical cross-host、OS process-kill、签名、public binary 或 GitHub
visibility。生产 `REJECT`、Registry exact 42、`serial_read_batch_v1` disabled 保持。

## 2026-08-09 Runtime composition/start bounded diagnosis（diagnostic pass；生产默认 REJECT）

针对上一轮 Findings-first live candidate 只留下 `runtime_composition_failed`、无法确认是
sidecar、listener、config 还是 process startup 的问题，已在 Runtime Host 边界增加固定的
server-owned phase/code 分类，并保持 raw exception、路径、stderr、provider 原文不持久化。
Live quality Gate 现在会先校验 packaged Agent Runtime component；缺失或 hash/lock 不一致时
在创建 synthetic Case 前返回 `runtime_component_unavailable`。

确定性诊断证据：`build/live-validation/20260809-runtime-composition-diagnostics-v1/composition.json`，
`status=pass`，SHA256=`FE881594B9C92D157B47E272A6A543E788707159FE05A99142C481F7A5EE9285`。
五类 startup fault 与成功 host-running 场景均验证 durable `planning_failed`/正常 close、
固定错误码与 phase、owner/admission release、cleanup 和 raw exception 不落盘；
`provider_called=false`，Registry exact 42，生产 `AgentRuntimeExecution`、Gateway 与
`SerialReadBatchPolicy` 仍为 `REJECT`。该 synthetic evidence 不能 retroactively 认定旧 live
candidate 的真实失败阶段；下一次 live Gate 必须使用含 sidecar 的 fresh packaged `TRACEUSB_HOME`。

## 2026-08-09 MiniMax 单 ToolCall transport compatibility v1（L0–L3 candidate；生产默认 REJECT）

本周期完成 provider-native `disable_parallel_tool_use` 的受控 transport candidate。L0
synthetic probe=`build/live-validation/20260809-single-tool-turn-probe.json`，SHA256=
`3E02204C92CB4573978D6241241508E3A82FA3C4511DF9C75B91B202982CE70A`：HTTP 200、SSE metadata
合法、恰好一个受控 `tool_use`、无未知工具/协议错误/secret/raw provider content。新增
`backend/app/services/minimax_single_tool_turn_policy.py` 与 Gateway translator 显式策略；
默认 `REJECT` golden payload 不变，只有 server-owned
`MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1` 才发送
`tool_choice.disable_parallel_tool_use=true`，字符串或环境变量不能启用。

L2 direct Gateway canary=`build/live-validation/20260809-single-tool-turn-gateway.json`，
SHA256=`3F605EF360AD1C362683A48D3911DBA6E97933BBE1A83650E077E3EABA77000E`，
`live_transport_pass`：一次 ToolCall、`end_turn=false`、continuation 完成且不重复 ToolCall。
Gateway/composition focused=`50 passed`。从当前源码重建的
`dist/TraceUSB-single-tool-turn-candidate-v1` 通过 Agent Runtime component verifier；portable
smoke=`exit 0`（package venv，`runtime_kind=venv`，不是 embedded cross-host 证据），strict
manifest=`5923/0/0/0`；fresh packaged Runtime canary=
`build/live-validation/20260809-single-tool-turn-runtime-packaged-v2.json`，SHA256=
`B40B5272841A9587E50B5EDC48B2058C05D0DBBEF6C21ED1B54FB076282467FD`，
`live_runtime_pass`，terminal Run/Artifact/Audit、恰好一次 `case_status_read`、cleanup 与 exact
42 均通过。

L4 Findings-first candidate=`build/live-validation/20260809-single-tool-turn-quality.json` 仍为
`completed_quality_fail`：两个自然语言场景均 `planning_failed`，没有 durable ToolCall/Findings/
Claim/Review/Report/Dossier；该结果记录为语义/规划缺口，不写成 provider transport pass 或产品
质量失败。生产 `AgentRuntimeExecution`、`CodexMiniMaxGateway` 和 `SerialReadBatchPolicy` 默认
仍为 `REJECT`；不启用 batch、不加 retry/fallback、不拆分/丢弃 ToolCall。下一恢复点是独立
reliability + Findings-first semantic slice。

## 2026-08-09 Case Delivery Workspace v1 remediation final（local/source/packaged synthetic；Sol targeted PASS）

Case Delivery Workspace v1 的 acceptance remediation 已完成实现与本机验证，收口了上一轮
Sol 指出的三项 P1：progress/session note 绑定 Active Case、Review/Guidance/Handoff
响应做 Case identity fencing；Handoff 成功后刷新 AI Console 中央 Dossier 与 Delivery Trust；
Dossier/Run authority 未知、Run history unavailable/degraded、缺失或重复 Run stage 时
Handoff fail-closed。`openExportRequest` 新 token 在 disabled 状态也立即消费，不会在 authority
恢复后重放旧确认。

源码验证：`frontend` case-fencing=`4 passed`、UI-state=`162 passed`；Vite/TypeScript
build、bundle check（最大 chunk=`498237 bytes`）、backend Case Delivery focused=`30 passed /
1 warning`、compileall、docs governance 与 `git diff --check` 均通过。现有 packaged
`dist/TraceUSB-case-delivery-remediation-v3` 复核：strict manifest=`5089/0/0/0`、Agent Runtime
component verifier=`pass`、portable smoke=`exit 0`；Browser QA=`build/release-hardening/
case-delivery-remediation-v3/browser-qa.json` 已验证 Handoff 取消/确认、中央 Dossier 刷新、
zh-CN/en-US、`1280x720`/`390x844` 无横向溢出与 console error/warn=`0/0`。

同一 Sol fingerprint lineage 的唯一定向 `remediation_check` 已返回 `PASS`（P0/P1/P2/P3=`0/0/0/0`），
不重复完整验收。该证据仍只支持 local/source/packaged synthetic，
不扩大为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、签名、
public binary 或 GitHub visibility。

## 2026-08-09 Case Delivery Workspace v1 final3 Browser QA（local/source/packaged synthetic）

已对 `dist/TraceUSB-case-delivery-workspace-v1-final3` 重新启动 packaged launcher，并使用 synthetic `CASE-20260809-DELIVERYQA2` 复跑 `ai-progress` 交付面。证据：`build/release-hardening/case-delivery-workspace-v1/browser-qa.json`。

PDF UI 路径与 final3 磁盘文件 SHA256=`e41cf4213ae081529dac2754b07668aef16f3361be777b187d29324c06d56b7e`、48,351 bytes 一致；Handoff 取消保持历史 `2 / 2`，确认后新增 `IHO-20260809T094745Z-639cc20f`，历史 `3 / 3`，ZIP SHA256=`8b5ea926effa1e5799c3cd6cffa496b3b2e58fee4c1c96a87c121c293717ba7c`。English / zh-CN、`1280x720` / `390x844`、无横向溢出与 console error/warn=`0/0` 均通过。该证据仍只支持 synthetic；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、physical cross-host、签名或 public binary。

收口复核：Case Delivery backend focused=`46 passed / 1 warning`；清理 Browser QA 生成物后的 final3 strict manifest=`5089/0/0/0`，Agent Runtime strict component verifier=`pass`。
## 2026-08-09 Clean public-history probe（probe_built，visibility 未批准）

在不配置 remote、不 push、不改变当前 private repository visibility 的前提下，使用当前冻结 commit
773de88f191f11002e3678b94f8d468573afa357 生成离线 single-root clean public-history candidate。
证据 build/open-source-readiness/20260809-clean-public-history-v2/evidence.json，SHA256=
44B8E34C4B2C9319C7EA44511AC144299CED6603E23DF014C5B2A76F946EEC78；build_id=CPH-e9a34a73e9ca，
candidate_commit=420661bf9d22642a83ba8ef9204f246f26ddfa30，candidate_tree=
81b2d20af03aa7bfc3b0b6f4be6dbeb0cc575c66。candidate verification 的 single-root、one-ref、
object-set/tree exact、remote/alternates/reflog absent、fsck strict 与 clean worktree 均通过。

本次使用 probe placeholder identity，因此 status=probe_built、publication_identity_confirmed=false、
visibility_ready=false；candidate readiness=manual_review_required，blockers=0、manual_reviews=13、
warnings=83。当前 private full-history audit 仍为 blocker=1、manual_reviews=103，不能把 probe candidate
写成最终公开版本。public author identity、authorized human Manual Review Ledger、fresh final validation、
remote/push/visibility 与 binary 发布仍需单独 Gate 和用户最终批准。
## 2026-08-09 Gate D/E serial-read candidate closeout（保持默认 REJECT）

受控 synthetic-only live MiniMax-M3 serial-read canary 已在现有 candidate Runtime fixture 中通过一次：
build/agent-runtime/live-serial-canary-20260809-cleanup-fixed-final/canary.json，
status=live_transport_pass，SHA256=B5B024CA92620093C80116AFD5348D0E390379CBA15E364F5A560ADABC18D3B7。
结果为两个 case_status_read 按 provider 顺序完成、Run=completed、terminal Artifact/Audit 存在、
Registry exact 42、secret scan 与 Case cleanup 通过；该结果只证明一次受控传输兼容性，不改变正式默认。

随后使用仅供 probe 的显式 candidate execution factory 重跑 Findings-first 两个 synthetic 场景：
build/agent-runtime/live-quality-gate-20260809-serial-candidate-cleanup/quality.json，
整体 status=transport_failed，SHA256=07114FD0AC8FD330C985CFDECD0C50E75C238E1508EDC967F689E9C48B0C64FD。
两个场景均为 runtime_status=interrupted、failure_codes=[runtime_error]、case_cleanup=true，未进入
Findings/Claim/Review/Report quality evaluator，不能写成 semantic quality pass，也不能写成 enabled。

按 86_SERIAL_READ_BATCH_COMPATIBILITY_ENABLEMENT_V1 的 Gate E 回滚条件，production composition、
generic Gateway 与 serial policy 均保持 REJECT， 不扩大 v1 catalog、不自动 retry/fallback、不新增 Tool 或 authority。
后续若重开必须是新的 reliability/compatibility 切片；本条不代表真实客户、Windows 10 外部主机、SSD/physical
cross-host、签名或 public binary 验证完成。

## 2026-08-09 Serial Read Batch Gate C/D closeout（正式默认保持 REJECT）

在 Gate A/B 全绿后，candidate product composition 临时切换为 `SERIAL_READ_BATCH_V1`，完成 fresh
clean-launcher/default-enabled rehearsal；证据
`build/agent-runtime/serial-read-batch-compatibility-lifecycle-v1.json`=`pass`，required=`13/13 true`，
SHA256=`156224FE31F9BF1A06D403EF5FD7E0C015967F1EE4B5313E3B64A586DB1C8950`。Gateway focused=`23 passed`，
新增单个 `windows_command_execute` 保持可执行、双 read exact validation、read/write 混合和三调用拒绝。

随后执行一次 disposable synthetic-only live MiniMax-M3 serial-batch canary，Run=`planning_failed`、无
Durable ToolCall，结果=`rejected_or_inconclusive`；generic live Gateway diagnostic 亦返回
`text_provider_transport_error`。证据：`build/agent-runtime/live-serial-canary-20260809/canary.json` 与
`build/agent-runtime/live-gateway-diagnostic-20260809/gateway.json`，均无 raw provider content、arguments
或 API Key。按设计停止/回滚条件，`SERIAL_READ_BATCH_POLICY` 已恢复 `REJECT`；不自动重试、不执行
Findings-first live Gate，不宣称 live provider/真实客户/Windows 10 外部主机/SSD cross-host 完成。

恢复点：继续保持 product default=`REJECT`，保留 candidate/local evidence；后续只有在 provider
transport 可用且重新满足 Gate D 前置条件时，才由独立切片重新评估 canary。其余产品运行时、42-tool
Registry 和 existing Evidence/Claim/Audit authority 不变。
# TraceUSB 当前开发状态

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 2026-08-09 Findings-first planning contract + replay Oracle（live candidate blocked；生产默认 REJECT）

本周期将自然语言调查入口收敛为通用单 ToolCall / Evidence-first 规划契约，并新增
`scripts/probe_findings_first_replay_oracle.py` 与对应测试。确定性 Oracle 复用现有
Case/Store/Projector/MCP/Claim/Review/Report authority，覆盖五步 Findings-first 闭环、completed
replay exactly-once，以及 Claim/Review completion fault 后的 `outcome_unknown` fail-closed；不新增
Tool、DB schema、authority、retry/fallback 或 production provider fallback，Registry 继续 exact 42。

Source Oracle=`pass`：`build/live-validation/20260809-findings-first-replay-oracle-source-v2/oracle.json`，
SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`；affected focused=`75 passed`，
compileall、docs governance 与 `git diff --check` 通过。一次新的 synthetic-only MiniMax-M3
`independent_security_finding` candidate 记录为
  `build/live-validation/20260809-findings-first-planning-contract-live-positive-v2/quality.json`，
  SHA256=`082639FF604AA5C98DA59F63F358F3FC82B959814C3F57499CD0F072841B6173`，
  `status=completed_quality_fail`、`runtime_status=planning_failed`、
`planning_diagnostic.code=runtime_composition_failed`、durable ToolCall=`0`、cleanup=`true`；未进入
Findings/Claim/Review/Report evaluator，不能写成 live semantic pass，同周期不重试或继续调 prompt。

Fresh package `dist/TraceUSB-findings-first-replay-v1` 通过 Agent Runtime component verifier，
embedded portable smoke=`exit 0`，最终 strict manifest=`5096/0/0/0`，packaged replay Oracle=`pass`；
证据目录为 `build/release-hardening/findings-first-replay-v1/`。这些结果只支持
local/source/packaged synthetic；真实客户、外部 Windows 10、真实 SSD/physical cross-host、签名、
public binary 或 GitHub 发布仍未验证。下一恢复点是新的独立 Runtime composition/launch reliability
诊断，再决定是否重开 live semantic Gate；生产 `AgentRuntimeExecution`、`CodexMiniMaxGateway` 与
`SerialReadBatchPolicy` 仍保持 `REJECT`。

## 2026-08-09 completed slice — Case Delivery Workspace v1（local/source/packaged synthetic）

本切片完成 `Review → Final Report → Response Guidance → Handoff → Integrity Download` 的案件交付工作区收敛。默认入口仍是 AI Investigation Console；`ai-progress` 作为 inspector / delivery surface，复用已有 Dossier、Review、Final Report、Response Guidance 与 Handoff API，不新增 Backend API、SQLite schema、Runtime Tool、Audit authority 或 writer。

实现与设计：`docs/design/87_CASE_DELIVERY_WORKSPACE_V1.md`、
`frontend/src/pages/AiProgress.tsx`、`frontend/src/components/CaseDeliveryReadinessPanel.tsx`、
`frontend/src/components/InvestigationHandoffPanel.tsx`。交互保持双语（默认 `zh-CN`）、Case fencing、stale response fail-closed、未知 Readiness 状态降级为 unavailable；Handoff 仍需显式点击并二次确认，Response Guidance 仍为 advisory，不自动执行处置动作。

验证证据：frontend UI-state=`160 passed / 0 failed`；Vite/TypeScript build=`pass`；bundle check=`pass`，最大 chunk=`498237 bytes`；fresh package `dist/TraceUSB-case-delivery-workspace-v1-final3` 的 Agent Runtime component verifier=`pass`、portable smoke=`exit 0`、smoke 后 strict manifest=`5089/0/0/0`。Browser QA evidence=`build/release-hardening/case-delivery-workspace-v1/browser-qa.json`，覆盖 packaged synthetic Case 的 zh-CN/en-US、PDF UI path+SHA256 与磁盘 hash parity、Handoff 取消不导出/确认后历史增长、`1280x720` 与 `390x844` 无横向溢出、console error/warn=`0/0`。PDF 最初“未显示”的观察已独立复跑为 UI 观察遗漏，未复现前端缺陷。

该状态只支持 local/source/packaged synthetic；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary 或 GitHub visibility。下一恢复点是维护 Findings-first / Dossier / 对话体验，不新增第43个 Runtime Tool；serial-read compatibility 继续保持默认 `REJECT`。

## 2026-08-08 completed slice — serial-read durable recovery / finalization fault matrix v1（compatibility disabled）

本切片在不改变 production Gateway、Registry exact 42、Tool、DB/schema、authority、retry 或
continuation 的前提下，组合现有 Store/Projector/MCP/Runtime recovery 原语，覆盖 Call1/Call2
completion persistence failure、lease expiry/owner takeover/stale owner、terminal checkpoint
finalize fail-once exact adopt、terminal Audit mirror fail-once repair。`serial_read_batch_v1`
仍未启用，默认 `SerialReadBatchPolicy.REJECT`，未调用 live MiniMax。

设计契约见 `docs/design/84_SERIAL_READ_BATCH_DURABLE_RECOVERY_V1.md`；focused 实现见
`backend/tests/test_serial_read_batch_durable_recovery.py`，新增 6 tests。Source + actual
pinned Runtime synthetic probe 为 `scripts/probe_runtime_serial_read_batch_recovery.py`，证据
`build/agent-runtime/serial-read-batch-durable-recovery-v1.json`：`status=pass`、required 全 true、
`compatibility_enabled=false`、pinned Runtime binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`、source 与 packaged child fixture 的 Case/process 残留均为 0；packaged child 记录 copied backend/probe tree hash 与 package root。
Evidence JSON SHA256=`20A2E1D0752A30A9362596BB009610196F1E84540066177A5663FE6A2D0A93D4`。

覆盖事实：Call1 unknown 时 Call2 listener/handler/durable 均为 0；Call2 unknown 时 Call1
completed prefix 保留且不重跑；stale owner completion 与 finalize 均被拒且 terminal projection 不变；checkpoint 重启采用相同 Artifact
bytes/hash/ID、terminal Audit 恰好一条并删除 checkpoint；Audit mirror 失败后 exact replay
只修复 mirror、不重复 Artifact/Audit。pinned Runtime unknown barrier 实测只到达 Call1，Run
为 `interrupted`、无 terminal Artifact、host/process/listener cleanup 通过。

Fresh 验证：durable recovery focused=`6 passed`；recovery regression set=`274 passed / 1 warning`；backend full=`2361 passed / 3 skipped / 1 warning`（1181.76s）；compileall、docs governance、component-only provenance、
`git diff --check` 均通过。另重跑 packaged v2 baseline=`pass`，并修复 Windows extended-length
Case cleanup 的探针缺口。该结果只关闭 deterministic recovery candidate，不代表 compatibility
enablement、真实 process-kill、真实客户、Windows 10 外部主机、SSD physical cross-host、签名、
public binary 或 GitHub visibility 完成；同一 Sol remediation acceptance=`PASS`（P0/P1/P2=`0/0/0`）。
下一步只能单独设计 3B 真实 process-kill/clean-launcher Gate。

## 2026-08-08 completed slice — serial-read reliability v2 packaged candidate（compatibility disabled）

本切片已把 `serial_read_batch_v1` 的 Stage A dormant boundary 接入 production Gateway，并用
disposable packaged fixture（当前 backend source + pinned patched Runtime `b24aa20107f365a1d0f06de9e0b28df5c516c7dd`）
完成 Stage B 的覆盖场景验证。正式 `AgentRuntimeComposition` 默认仍为
`SerialReadBatchPolicy.REJECT`；没有启用 compatibility、没有调用 live MiniMax，也没有修改
Runtime Registry exact 42、Tool、DB/schema、authority、retry 或 launcher 默认值。

packaged evidence：`build/agent-runtime/serial-read-batch-packaged-reliability-v2.json`=`pass`，
`synthetic_input_only=true`、`compatibility_enabled=false`，Runtime binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。
覆盖并通过：

* opt-in happy two-read：provider ordinal `batch-call-1 → batch-call-2`、两次 ToolCall completed、
  terminal Run `completed`、terminal Artifact/hash、terminal Audit、owner release、session revoke；
* 正式 packaged default：仍只保留首个 call 的历史兼容前缀，第二个 call 不被放宽，Run 为
  `interrupted`、无 terminal Artifact；
* Gateway full-buffer/deferred emission、default reject、buffer cancel/timeout 前零成功事件；
* Call2 `outcome_unknown` barrier、session revoke、queued call 不建 durable record；completed replay
  exact 且 handler 不重复；synthetic Case cleanup 无残留。真实 pinned Runtime 场景实际只观察到
  `batch-call-1` 到达，Call2 未到达；durable 只保留 unknown 前缀、Run=`interrupted`、无 terminal Artifact，
  且 host/process/listener cleanup 实测通过。Packaged fault matrix 还实际验证了
  same-ID/different-input 的 `runtime_projection_conflict` 与无第二次 handler attempt。

验证：当前 focused=`65 passed`；source reliability v2 probe=`pass`；packaged v2 probe=`pass`；
`python -B -m compileall -q backend scripts`、`git diff --check`通过；fresh backend full=`2355 passed / 3 skipped / 1 warning`
（1118.52s）。该结果只是 **production dormant path + packaged synthetic reliability candidate**，不等于
compatibility enabled。lease/persistence-loss、
runtime/backend/MCP crash、terminal finalize fault、live MiniMax、真实客户、Windows 10 外部主机、
SSD physical cross-host、签名、public binary 和 GitHub visibility 仍未完成；本周期已由 Sol
`remediation_check` 收口，下一恢复点是另行决定是否设计更深 fault harness。

同一 Sol 的 round-4 `remediation_check`=`PASS`（P0/P1/P2=`0/0/0`）。最新 packaged evidence SHA256=
`6A66FD8871D47592E8C65A437D08360352CC1CE6AC62680AE19D8124EF9BAE2D`；该 PASS 只收口本周期 dormant
boundary/reliability candidate，不启用 `serial_read_batch_v1`。

## 2026-08-08 completed slice — serial-read reliability candidate（compatibility disabled）

新增 test-only provider-frame Oracle 与 deterministic probe：13 个 synthetic 场景中 happy two-read
通过，malformed/duplicate JSON key/index/call ID、unknown alias、mixed read/write、count>2、
truncated、stop-reason mismatch、buffer cancel/timeout 均在 emission 前拒绝。Oracle 使用实际
`InvestigationToolRegistry` 复核 READ/zero-SideEffects 边界，read/write alias 由实际 manifest 派生；没有修改 production Gateway、
Runtime Registry exact 42、Tool、authority、schema、retry，也没有启用 `serial_read_batch_v1`。

新增 durable focused tests 覆盖：Call1 completed + Call2 outcome_unknown 时保留前缀、Run interrupted、
session revoke、queued Call3 不建 Step/ToolCall；completed exact replay 不重复 handler；同一
runtime call ID 不同输入 fail-closed。验证：reliability focused=`11 passed`、Gateway adjacent=`33 passed`、
Python compileall、probe=`pass`、`git diff --check`。证据：
`build/agent-runtime/serial-read-reliability-candidate.json`。

这只是 candidate reliability evidence，不是 production full-buffer/Gateway compatibility Gate；
未执行 live MiniMax、真实客户、Windows 10 外部主机、SSD physical cross-host、签名或发布。下一
恢复点是独立实现 packaged pinned Runtime/Store/MCP fault harness（含 cancel/timeout、lease/crash、
terminal projection/cleanup）；在其完成前 Gateway 继续默认 `reject`。

## 2026-08-05 completed slice — Current-HEAD Source-Only Readiness Delta Refresh（local deterministic）

针对本轮冻结的 evidence source HEAD=`a92dd4fbe310a0f8ecd8d8312f824f2d215a37ea`，重新生成了 private full-history
Open Source Readiness audit 与 offline single-root clean-history placeholder probe，修复旧 readiness
snapshot 与当前 HEAD 漂移，但不修改 private history、不改变产品运行时语义。

private worktree audit 仍为 `fail / 1 blocker / 103 manual / 84 warnings`；唯一 blocker 是 reachable private
history 中的 `known_customer_identifier` fingerprint，报告不保留原值，不能由 Ledger 降级。证据目录：
`build/release-hardening/open-source-readiness-current-20260805-final/`。

当前 HEAD clean-history probe 为 `CPH-3b699060c5cc`：candidate commit=`bae29e239fe316460c48ec2d5f97f8620c0df7c5`，
tree/ls-tree/object-set exact、single root、1 ref、0 remote、strict fsck、clean worktree 均通过；
`publication_identity_confirmed=false`、`remote_actions_performed=false`、`visibility_ready=false`。candidate audit
为 `manual_review_required / 0 blocker / 13 manual / 83 warnings`，因此只是 probe，不是 final candidate 或 visibility-ready。
delta evidence 位于 `build/release-hardening/current-head-source-readiness-delta-20260805/`。

验证：Open Source / clean-history / third-party / docs focused=`69 passed`；compileall、docs governance、portfolio
validator、`git diff --check` 均 exit 0。该切片不宣称 fresh-clone Gate、full backend pass、live MiniMax、真实客户、
Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary、GitHub remote/push/visibility。
2–4 Turn packaged Browser fixture 仍为非阻塞 P2 增强。

## 2026-08-05 completed slice — Conversation Surface v2（source/local）

根据现场新手“像 ChatGPT 一样从对话开始”的产品反馈，默认 AI Investigation Console 已进一步收敛为
“消息 + 必要信号 + Composer”。重复产品标题、常驻 Run/Thread/Turn 工程 metadata、Case Situation、
principle alert 与 supporting inspectors 不再占用默认对话面；它们保留在既有 Investigation Details / Advanced
Workbench Drawer 中按需展开。Assistant 摘要现在直接显示 `Evidence-backed confirmed` 或 `Analysis suggestion · not confirmed`，
blocker、next suggestion、pending confirmation/approval、Evidence 数量和异常状态保持可见或可达。

本切片只改前端展示层与双语文案，不修改 Backend、Runtime Registry exact 42、Tool、Evidence Gate、Claim/Dossier、
Audit、Command 或 Full-Access Prototype 权限语义。`RuntimeRunPanel` 在默认面只保留紧凑状态；完整 Run/Thread/Turn 诊断仍在
Investigation Details Drawer 可见，正常 terminal Run 不再常驻默认面。

验证：UI-state=`154 passed / 0 failed`、Vite/build、bundle（最大 chunk=`498237` bytes）、Python compileall、docs governance、
`git diff --check` 均通过；本地 Vite + synthetic backend 的浏览器 QA 已验证 zh-CN/en-US 切换、3 条 starter prompt、
Composer、详情 Drawer、Advanced Workbench 与无横向溢出。Claude 针对本轮最终 diff 的三次只读复审均因 180–240 秒超时不可用，
已记录日志，不得当作通过依据。该证据不扩大为 packaged v2 binary、live MiniMax、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、
code signing 或 public binary。

## 2026-08-04 completed slice — Frontend UX Refactor v1（Phase 1 + bounded Phase 2）

按 Claude Code 的只读产品/UX审查实现了前端信息架构重构：一个 Case 只挂载一个
workspace，AI Investigation Console 作为主驾驶舱；Composer、Run Stream、Action Rail
不再被长页面的六个 authority 面板压到下方。新增 typed `WorkspaceContext` 和统一
availability policy，First-Run/Notebook/Command/Situation 跨 workspace 入口不再使用
跨页面 scroll-spy；Console 使用 Case-keyed process-local draft store（32 Case、单条
16,000 字符、不写浏览器持久化存储），Supporting Inspectors 改为原生 details disclosure。

本轮还把首屏实际收敛为 `compact hero → Composer → Run/Action → Situation → supporting`
并补充中性紧凑的 Situation/Inspector 样式；未修改 Backend、Runtime exact 42、Evidence
Gate、Claim/Dossier authority、Audit 或 Tool。验证中必须区分“首屏 Composer 可达”与
“完整 Phase 3 视觉系统/组件拆分”，后者仍 planned。

本切片已完成 source/packaged synthetic Gate。UI-state=`153 passed`、Vite/build/bundle、
compileall、docs governance、`git diff --check`通过；clean2 portable smoke=`exit 0`、
Agent Runtime smoke=`pass`、运行后 manifest=`5068/0/0/0`；独立 clean3 untouched package
的 `--strict-extra-files` manifest=`5068/0/0/0`。Browser QA 覆盖 zh-CN/en-US、
1366×768/1440×900/390×844、active-only mount、Case draft restore、native details、
Situation static tile、无横向溢出与 console error/warn=`0/0`，摘要见
`build/release-hardening/frontend-ux-refactor-v1-20260804-final/browser-qa.json`。
当前实现已按 Sol remediation 意见收口；本轮不执行 remote/push/visibility/binary/live MiniMax。
最终状态以本节和 `docs/dev/TASK_PROGRESS.md` 的最新记录为准。

## 2026-08-04 completed slice — Case Dossier Trusted Delivery Composition v2

本切片已完成 local/source/packaged synthetic 的 `Delivery Readiness` 收口：组合既有 Runtime
Run、Investigation Review、Final Report Delivery、Response Guidance 和 Offline Handoff trust
loader，新增 `traceusb.case_dossier.v2` / `traceusb.case_dossier.delivery_readiness.v2`，并
保留 `/dossier/v1` 兼容投影。它不新增第43个 Runtime Tool、LLM、Command、DB/Claim/Dossier
authority 或持久化 Delivery 状态；Registry 仍 exact 42，所有读取 side effects 为 false。

最终证据：fresh file-sharded backend=`2302 passed / 3 skipped / 0 failed / 0 error`；focused
remediation=`70 passed / 1 warning`；frontend UI-state=`150 passed`；TypeScript/Vite build、
bundle、compileall、docs governance 与 `git diff --check` 通过。clean embedded package 的
portable smoke=`exit 0`、Agent Runtime smoke=`pass`、strict manifest=`5067/0/0/0`；fresh
Browser QA 覆盖 zh-CN/en-US、ready/review_required/unavailable、Case switch generation guard、
action owner、1280x720/390x844 无横向溢出、console error/warn=`0/0`。同一 Sol 最终验收=`PASS`，
无 P0/P1 runtime blocker。证据目录：`build/release-hardening/case-dossier-v2-20260804/`。

状态仅支持 local/source/packaged synthetic；不扩大为 live MiniMax、真实客户、Windows 10 外部
主机、真实 SSD/physical cross-host、code signing、public binary 或 remote/push/visibility。
这些仍是独立 Gate；下一次恢复从产品化 backlog 与当前 roadmap 开始。

## 2026-08-04 completed slice — Final Report Delivery Trust v1

本切片已完成 local/source/packaged synthetic 的最终报告交付完整性闭环：报告 Audit 现在
保存 `traceusb.final_report_delivery_authority.v1`、Claim authority digest、verified Claim/
Evidence counts 和 Markdown/DOCX/PDF format。新增只读
`GET /api/cases/{case_id}/reports/final-delivery` 与 verified-only download；Audit-first
重验 Case/path、regular file、size、SHA256、schema、format、variant 和当前 Claim authority。
`stale`、`conflict`、`legacy_unverifiable` 均禁止下载，下载从同一受限句柄读取并校验 bytes/hash。
不新增第43个 Runtime Tool、LLM、Command、DB/Claim/Dossier authority，也不做签名、审批、自动外发。

首轮验证证据：fresh backend file-sharded regression=`2291 passed / 3 skipped / 0 failed / 0 error`；
frontend UI-state=`150 passed`，TypeScript/Vite build、bundle、compileall、docs governance 与
`git diff --check` 通过。首轮 clean embedded package
`dist/TraceUSB-final-report-delivery-v1-final-clean` 的 portable smoke=`exit 0`、Agent Runtime
smoke=`pass`、strict manifest before/after=`5065/0/0/0`，Browser QA 通过默认 zh-CN、en-US、
Markdown/DOCX/PDF verified、1280x720/390x844 无横向溢出、console error/warn=`0`。

同一 Sol 首轮 final acceptance=`BLOCKED` 的 3 项 P1 已完成修复：冲突 Audit 投影采用
allowlist/redaction，duplicate 检查覆盖完整 Audit history、跨 format 与窗口外记录，stored
Claim/Evidence counts 必须与 current authority counts 一致。修复后 remediation focused=`41
passed / 1 warning`；clean embedded package、portable smoke、Agent Runtime smoke、strict
manifest 与 Browser QA 已全部重跑，同一 Sol targeted remediation acceptance=`PASS`，无必须
修复项。修复后证据目录为
`build/release-hardening/final-report-delivery-20260804/`，包含 `summary.json`、
`portable-smoke-remediation.log`、`agent-runtime-smoke-remediation.log`、
`manifest-remediation-before-browser.txt`、`manifest-remediation-post-clean.txt` 与
`browser-qa/browser-qa-remediation.json`。

首轮 `BLOCKED` 仅作为历史审查记录保留，不代表当前状态；本切片已完成 local/source/packaged
synthetic closeout；实现与文档 closeout commits 已创建。

本切片证据不扩大为 release candidate 或外部环境验证：真实客户、live MiniMax、Windows 10
外部主机、真实 SSD/physical cross-host、code signing、public binary 与 remote/push/visibility
仍是独立 Gate。

## 2026-08-03 completed slice — Evidence-linked Response Guidance v1

本切片已完成 local/source/packaged synthetic 验证：复用 verified Claim/Finding authority，
以封闭 action catalog 生成 current-Case、Evidence-linked、只读的处置建议，并接入
`GET /api/cases/{case_id}/response-guidance`、AI Investigation Console 与 Final Report
Markdown/DOCX/PDF。所有建议固定为 advisory / 未执行 / 需操作员决定，不创建第43个 Tool、
Task、Command、Audit 或 confirmed fact；unsupported、cross-Case、stale/tampered、path/
secret/raw metadata fail closed。fresh sharded backend、portable smoke、Agent Runtime smoke、
strict manifest、Browser QA、build 与治理检查均通过；同一 Sol 最终 acceptance=`PASS`，允许
本地 closeout。最终 manifest 成功证据见
`build/release-hardening/response-guidance-final-governance-20260803/manifest-post-clean.txt`。

本文档用于在 Codex 上下文压缩、线程恢复或长时间开发后快速恢复项目状态。它不是完整设计文档，也不是验收矩阵；详细设计和权威验收状态仍以 `docs/design/` 下的设计文档为准。

## 2026-08-03 current slice — Review Consumer Trust Surface v1

本切片已完成 local/source/packaged synthetic 验证；同一 Sol 只读 remediation acceptance 已为
`PASS`，无 P0/P1 阻塞，允许本地 closeout。新增只读 `GET /api/cases/{case_id}/reports/review/consumer`，直接返回
`traceusb.investigation_review_consumer.v1` projection；不修改 Review producer 或
`POST /reports/review`，不新增第43个 Runtime Tool、LLM、Command、DB schema、authority，
不增加 Console UI。

Trust loader 只信 current Case 的唯一 `report.review.saved` Audit，复核
`runtime.abs_from_rel()`、current-Case containment、regular file、32 MiB size、SHA256、
strict UTF-8/JSON、Case/Review/schema、current Evidence 与既有 projection/verifier。读取
失败只返回 bounded `400 invalid_case_id`、`404 review_consumer_not_found` 或
`409 review_consumer_conflict`；响应不含绝对路径、raw、stdout/stderr、secret 或文件内容，
所有 side effects 仍为 false。

最终验证（2026-08-03）：受影响 focused shard=`195 passed / 1 warning`（其中 review、
Runtime process、packaging、build-contract、async probe、reports、smoke helper 均覆盖），
compileall、`check_docs_governance.py`、`git diff --check` 均通过；fresh package
`dist/TraceUSB-review-consumer-trust-remediation2-clean` 的 strict manifest=`5060/0/0/0`，
portable smoke=`exit 0`（Trust Consumer markers 全 true，smoke 后 manifest 仍为
`5060/0/0/0`），`smoke_agent_runtime.ps1`=`pass`，包括 packaged default Runtime
HTTP/exactly-once/artifact/switch-safe 与 launcher/runtime tree cleanup 全 true。MAX_PATH
根因已由 `io_path()` 为子 Runtime 的 `CODEX_HOME` 修复；TraceUSB authority 仍使用普通
canonical paths。Sol 另外标记两个不阻塞 P2 follow-up：紧凑 state-root 布局可在不同根目录
深度间切换，后续可优先复用已有布局；Review consumer 的 duplicate-key/schema mismatch
可补同层级 API 负向测试。证据只支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实
客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或 public binary。

## 2026-08-03 current slice — Review Consumer Semantic Boundary v1

本切片已完成本地实现，当前工作树包含待 closeout 的代码与文档改动。保持既有
`traceusb.investigation_review.v1` producer/API、`artifact_refs[*].abs_path` 契约和 exact
Runtime Registry=`42` 不变；在 `traceusb.investigation_review_consumer.v1` projection
生成阶段与独立 verifier 阶段分别强制每个 artifact ref 为 `advisory=true`、
`confirmed_fact=false`。缺失、错误类型、冲突 flag 或 projection 后 metadata 篡改均
fail closed，不会被下游视为 confirmed fact。

验证：semantic focused=`24 passed / 1 warning`；nested contract=`19 checks`、consumer
negative fixtures=`10`；source/packaged IOC probe=`status=pass`、7 domain calls、exact42；
compileall、docs governance、`git diff --check`、fresh strict manifest=`5059/0/0/0`、
portable smoke=`exit 0`、Agent Runtime smoke=`pass`。该证据只支持 local/source/packaged
synthetic；相关大测试集 `480 passed` 后命令超时，保持 `incomplete/timeout`，不宣称 full
backend pass。同一 Sol 最终只读验收=`PASS`（P0/P1 无阻塞）；允许创建本地 closeout
commit；不执行
remote/push/visibility/binary/live MiniMax、真实客户、Windows 10 外部主机或真实 SSD/
physical cross-host 动作。

## 2026-08-03 current slice — Current Source Candidate Fresh-Clone Gate v1

本切片冻结的 evidence source HEAD=`cb6c8c124d24d934ff36bda13f7126e5df449957`
（`cb6c8c1`），来源分支为 `codex/github-open-source-productization`；证据生成时 source
tree clean。本切片治理文档收口已完成本地提交，当前工作树 clean。本切片只做 source-only
candidate 的本地可复核证据刷新，不修改产品代码，不新增 Tool/LLM/Command/DB 状态，
不配置 remote、不 push、不改 visibility、不发布 binary。

由冻结 source HEAD 生成的 clean-history placeholder probe 位于
`build/open-source-readiness/clean-history-probe-cb6c8c1-v1/`，candidate commit=
`8e14189f028735a2da246ad619cb1bfa1277ae24`。single root、1 ref、0 remote、tree/
ls-tree/object-set exact、strict fsck 和 clean worktree 均通过；candidate readiness 保持
`manual_review_required / 0 blocker / 13 manual / 83 warnings`。private full-history audit
仍为 `fail / 1 blocker / 103 manual / 84 warnings`，唯一 blocker 是 `OSR-0108
known_customer_identifier`，不得人工降级，也不等于产品代码失败。

Fresh candidate Gate 证据位于 `build/open-source-readiness/fresh-clone-gate-cb6c8c1/`：
backend collection=`2241`，aggregate=`2230 passed / 11 skipped / 0 failed / 0 error`；
frontend `npm ci`、UI-state=`147 passed`、TypeScript/Vite production build 和 bundle
check 通过（最大 chunk=`498237` bytes）；`compileall`、docs governance、portfolio
validator、`git diff --check` 均通过。source-only archive=`815 entries / 0 forbidden`，
SHA256=`7a7807e9e7a0fde11258499d763b2ffdeb8484bdd167fc4eba36a748d7beb62d`。

同一 Sol 子代理 remediation acceptance 已为 `PASS`（reviewed fingerprint=
`cb6c8c1|fresh-clone-gate-cb6c8c1|docs-updated-v2|raw-hashes-fixed`）；本地
docs/evidence closeout commit 已创建。该证据只支持 local/source-only fresh-clone Gate；不等于 human
Manual Review Ledger 完成、GitHub CI/remote 对齐、visibility 批准、code signing、public
binary、live MiniMax、真实客户环境或外部 Windows 10/SSD 验证。

## 2026-08-03 completed slice — Case Dossier Delivery / Continuation UX v1

当前已实现 `backend/app/services/case_dossier.py` 与
`GET /api/cases/{case_id}/dossier`，以及 Console 双语 Delivery strip。Projection
只读聚合既有 Mission、verified Findings、Runtime Run history、Handoff readiness
和 Report/Review Audit summary，返回 bounded refs、Run cancel boundary、Handoff
三态、warnings、`observed_at` 与全 false side effects；不新增 Runtime Tool、LLM、
Command、DB 状态或自动恢复，不暴露 raw/path/secret。Remediation 已将 invalid Run
authority fail-closed 为 `authority_degraded`，并完成 Handoff reason/action/ref 的
中英文交付（包括空 Handoff code）。同一 Sol acceptance round 5=`PASS`。

Release closeout 证据：untouched `dist/TraceUSB-dossier-remediation-final-clean` build
exit=`0`、Agent Runtime verifier=`pass`、最终 strict manifest=`5056/0/0/0`；disposable
copy 的 portable smoke exit=`0`；空 Handoff Browser QA 覆盖 zh-CN/en-US、1280x720/
390x844，raw code 不可见、移动端 scrollWidth=`375`、console warning/error=`0/0`。
Dossier 基线曾在 predecessor `07b7c0d`（之后的 `839cae6` 仅包含文档变更）上完成
backend full regression：collection=`2235`，`2232 passed / 3 skipped / 0 failed / 0 error`；
当前 long-path-hardening-v1 已在本工作树重新执行 fresh file-sharded regression：
collection=`2241`，`2238 passed / 3 skipped / 0 failed / 0 error`，证据索引为
`build/release-hardening/backend-full-longpath-20260803.json`，不是把之前
64% 的 monolithic `incomplete/timeout` 尝试误写成 pass。final-clean relocation4 在
Agent Chat 处再次 `status=interrupted; result missing`，并在 disposable cleanup 时报告
rollout JSON 缺失，已记录为 `failed/transient`（`logs/release_checkpoints/dossier-20260803-remediation-final-clean-relocation4-failure.txt`），
不得宣称 fresh relocation pass；同一源码既有 clean package relocation 证据仍有效。
随后使用短 WorkRoot/CaseId 与 `R:` subst 做了受控 path-variant recovery：Agent Chat
`terminal=completed`、bundle/Audit/artifact SHA/manifest=`5056/0/0/0`、source residue=False，
并在不保留副本的重跑中 `relocation_cleanup_completed=True`（证据索引
`build/release-hardening/relocation-recovery-20260803.json`）。该 pass 只覆盖短 `subst`
variant；随后 `long-path-hardening-v1` 又以 fresh directory-mode fixture 覆盖了 >260
字符 Case root、SQLite、Archive export/restore、Case read 与 Evidence bytes。该 slice 的
backend fresh aggregate=`2238 passed / 3 skipped / 0 failed / 0 error`，clean embedded
package smoke exit=`0`，post-smoke strict manifest=`5057/0/0/0`；证据索引为
`build/release-hardening/backend-full-longpath-20260803.json`。这关闭了本机可复现的
directory-mode MAX_PATH 缺口，但不把它扩大为真实 SSD/跨主机证据。
该切片仅支持 local/source/packaged synthetic；真实客户、live MiniMax、Windows 10 Guest、
physical cross-host、RBAC、code signing 与 public binary 仍是独立 Gate。恢复时先读
`docs/design/69_CASE_DOSSIER_DELIVERY_CONTINUATION_UX_V1.md`、`docs/dev/TASK_PROGRESS.md`，
不新增第43个 Tool。

62. Open Source Readiness v1 historical source-only refresh（2026-08-03，superseded）：冻结
    source commit=`972f33c0dbcf45de7fb5daa65e17ebdf3e5e4372`
    的 fresh private audit 位于 `build/open-source-readiness/refresh-972f33c/`，结果为
    `fail / 1 blocker / 103 manual / 84 warnings`，报告 SHA256=
    `52d7472c48b2769cfb9067f9e89993375f25df2871057e88696868468149c6e0`。唯一 blocker
    仍为 `OSR-0108 known_customer_identifier`；`source_only_boundary=pass`、
    `public_repository_surface=pass`。这只证明当前 private tree 的自动 Gate 结果，不能
    把 private history 直接转为 public。

    由该 source commit 生成的独立 clean-history placeholder probe 为
    `CPH-365863510a49`，candidate=`5d0cdb3768f2e89be421157117a3c29a27fb3c42`，
    tree=`887f5bba151960be3c45b6c6040dd0e5ce860d71`；tree/ls-tree/object-set exact、
    single root、1 ref、0 remote、strict fsck 均通过，readiness=`manual_review_required /
    0 blocker / 13 manual / 83 warnings`。candidate 只用于本地 probe，不是 final candidate。

    probe candidate 上 fresh resolver capture=`TPPY-f10856d3c093`、sanitized pack=
    `TPRP-0e5a37932adb`，pack=`manual_review_required / 0 blocker / 7 manual`，
    Python=45、npm=157、npm missing integrity=137、Python missing license metadata=22、
    tracked assets=5。source-only archive=`815 entries / 3,904,503 bytes / 0 forbidden`，
    SHA256=`0df64572c8e7f7d96e483a3f963bf4357a1453fd4c8c55569a87d9babb14688f`；candidate
    docs governance 与 portfolio validator 均 pass。仍不生成 final `candidate_built`、不填写
    human Ledger、不运行 GitHub CI/push/visibility/binary release。


## 2026-08-03 completed slice — Windows Extended-Length Directory-Mode I/O Hardening v1

本切片新增 `backend/app/core/io_paths.py`，把 Windows extended-length path 限制在实际
文件 I/O；Manifest、Audit、Evidence authority 和 API metadata 继续使用普通 canonical /
relative path。Bundle、Archive、Artifact View、Runtime ArtifactRef revalidation、Case
create/read、Audit mirror、SQLite init/migration 均已接入 helper；不新增 Runtime Tool、
LLM、Command、DB 状态，不放宽 containment、reparse/junction、zip-slip、SHA256 或 Evidence
Gate。SQLite engine 使用 DB-API creator，read-only 采用 `PRAGMA query_only` 以兼容 >260
路径；`mode=ro` 与 query-only 的竞态差异保留为 P2 记录。

验证：long-path focused/adjacent tests、4 shard backend fresh regression（collection
`2241`，`2238 passed / 3 skipped / 0 failed / 0 error`）、`compileall`、`git diff --check`、
docs governance、clean package、Agent Runtime verifier、portable smoke 与 strict manifest
均通过。clean package 为 `dist/TraceUSB-longpath-hardening-final-clean`，post-smoke
manifest=`5057/0/0/0`。同一 slice 仍只支持 local/source/packaged synthetic；真实客户、
live MiniMax、Windows 10 Guest、physical cross-host、RBAC、code signing 和 public binary
不在本地完成声明内。此前 final-clean relocation4 的 `failed/transient` 证据保留，不改写成
fresh relocation pass。

## 1. 更新时间

* 更新时间：`2026-08-03 +08:00`
* 当前分支：`codex/github-open-source-productization`；本切片冻结 evidence source HEAD=`cb6c8c1`
* 当前用途：YARA-X exact第42个Runtime Tool、First-Run Case Bootstrap v1、Mission
  Control Read Projection v1与Case Findings / Console Dossier v1均已完成
  source/package/portable/release-hardening Gate。Dossier 基线的 backend full=`2232 passed / 3 skipped / 0 failed`；最新 long-path-hardening
  fresh backend=`2238 passed / 3 skipped / 0 failed`（collection=`2241`）、frontend UI-state=`147 passed`、
  clean embedded portable smoke与strict manifest=`5057/0/0/0`、正式 `TraceUSB.exe` 两轮启动/
  停止、双语双视口 Browser QA 与 hygiene 均通过；最大 frontend chunk=`498237` bytes。
  当前Registry仍为exact42，单Turn领域step budget仍为10。
  仓库保持PRIVATE，不push、不改visibility，不发布unsigned binary、TShark/Registry/
  YARA-X prepared Pack；真实客户、code signing与public Windows binary仍属外部或后续
  Gate。真实物理机/跨主机测试不再计为产品未完成项或开发阻塞；产品完成后由用户按操作清单
  自行在其他主机验收，本机/VM/packaged synthetic 证据足以支持当前工程验证。
  当前 source-only fresh-clone Gate 已在上方首个 section 收口测试；治理文档 closeout commit
  已完成本地提交，不把它写成最终公开候选或 visibility-ready。

## 2. 必读恢复顺序

每次上下文压缩后，优先按以下顺序恢复：

1. `docs/design/00_MAIN.md`
2. `docs/design/15_CODEX_DEVELOPMENT_RULES.md`
3. `docs/design/16_CONFIRMED_DECISIONS.md`
4. `docs/design/17_TECH_STACK_AND_RUNTIME.md`
5. 与当前任务直接相关的 `docs/design/NN_*.md`
   * Cloud Evidence Egress优先读取
     `docs/design/39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md`
   * Runtime Final Report Export优先读取
     `docs/design/40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md`
   * Runtime Evidence Timeline Read优先读取
     `docs/design/41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md`
   * Runtime Evidence Traceability Read优先读取
     `docs/design/42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md`
   * Agent Run History优先读取
     `docs/design/43_AGENT_RUN_HISTORY_V1.md`
   * Runtime Customer Request Pack Generate优先读取
     `docs/design/48_RUNTIME_CUSTOMER_REQUEST_PACK_GENERATE_TOOL_V1.md`
   * Runtime IOC Candidate Promotion优先读取
     `docs/design/49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md`
   * Runtime IOC-to-Conclusion Golden Scenario优先读取
     `docs/design/50_RUNTIME_IOC_TO_CONCLUSION_GOLDEN_SCENARIO_V1.md`
   * Runtime Static File Sample Analyze优先读取
     `docs/design/51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md`
   * Runtime DNS Log Analyze优先读取
     `docs/design/52_RUNTIME_DNS_LOG_ANALYZE_TOOL_V1.md`
    * Offline Investigation Handoff优先读取
      `docs/design/53_OFFLINE_INVESTIGATION_HANDOFF_V1.md`
    * Tool Capability Matrix优先读取
      `docs/design/54_TOOL_CAPABILITY_MATRIX_V1.md`
    * Runtime PCAP Protocol Analyze优先读取
      `docs/design/55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md`
    * Runtime Windows Host Structured Collection优先读取
      `docs/design/56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md`
     * Runtime Safe Archive Inventory优先读取
       `docs/design/57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md`与
       `docs/design/110_SAFE_ARCHIVE_LOCAL_HEADER_CONSISTENCY_V2.md`
     * Runtime Windows Persistence Structured Collection优先读取
       `docs/design/59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md`
     * Runtime Windows Authenticode Analyze优先读取
       `docs/design/60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md`
     * Runtime Image OCR Analyze优先读取
       `docs/design/61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md`
      * Runtime Registry Hive Analyze优先读取
        `docs/design/62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md`
      * Runtime YARA-X Scan优先读取
        `docs/design/63_RUNTIME_YARA_X_SCAN_TOOL_V1.md`
6. `docs/design/22_P0_STATUS_MATRIX.md`
7. `docs/dev/PHASE0_BASELINE.md`（最新 takeover checkpoint）
8. 本文件 `docs/dev/CURRENT_STATE.md`
9. `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`
10. `docs/dev/ROADMAP.md`

读取时优先用 `rg` 定位相关章节，再读局部片段；避免为了恢复状态反复读取整份大文档和长日志。

## 3. 当前产品边界

* TraceUSB 仍处于 Initial Full-Access Prototype / P1 增量推进阶段。
* 不提前加入命令白名单、默认脱敏、审批 gate 或危险命令阻断。
* AI Direct Command 仍必须支持在 Windows 主机上执行任意命令，并完整落盘 stdout / stderr / evidence / audit。
* 云端 LLM 使用 MiniMax，API Key 从 `MiniMax_API_KEY` 或便携 `config/local.env` 读取；任何 UI、日志、报告、归档或文档中都不得显示 API Key 明文。
* UI 语言为中文 UI + English security terms。
* P0/P1 当前固定使用当前 `TRACEUSB_HOME/cases`，不实现 external `cases_root`。
* 启动器和运行时必须根据自身所在目录解析 `TRACEUSB_HOME`，不能假设盘符固定。
* 2026-07-04 用户确认产品范式转向：后续默认入口应是 `AI Investigation Console`，由 AI 通过对话规划并调用现有工具推进调查；现有页面保留为 inspector / viewer / settings。
* 2026-07-24 产品研究进一步明确：TraceUSB 是“AI 主控、Evidence-constrained、Human-as-Field-Interface”的便携式调查系统。Operator 继续承担物理访问、设备操作、授权、事实确认和最终交付；Agent 不得伪造现场动作或在 Evidence gap 下强行归因。
* 2026-07-24 开源发布策略已确认：仓库采用 Apache License 2.0，首次 GitHub 发布只公开源码，不附带 unsigned executable 或 portable binary artifact；visibility change 继续等待 public-readiness Gate 和用户最终批准。
* 商业版 / 公开稳定版高风险策略 5A 已完成 opt-in 产品化闭环：closed profile/classifier、V5 `ActionApprovalRecord` authority、中央 Command process Gate、Direct API、Runtime cross-Run barrier/exact retry、Windows Quick Triage/fixed EVTX vetted路径、AI Console / Command Center UI、Audit/replay/recovery和packaged synthetic process-kill均已接入。当前默认仍为`prototype_full_access`；只允许声明synthetic/package verified，不得写成真实客户主机、认证审批、RBAC、code signing或防篡改已验证。
* 5A总Gate最终验证：backend full=`1600 passed, 1 warning`，新增release-checkpoint/helper focused=`90 passed`，frontend UI-state=`111 passed`、production build通过；clean embedded portable prototype full smoke与commercial 5A probe均pass，12个5A keys全部True，strict manifest=`4950 / 0 / 0 / 0`，smoke Case/8765/`.pyc` cleanup与shipped script SHA256一致；Python compileall、docs governance与`git diff --check`均通过。
* Customer-authorized MiniMax Evidence Egress v1已完成：Schema V6、case-local
  authorization/transfer authority、exact第26个Tool `evidence_excerpt_share`、
  same-descriptor Evidence verification、provider-bound one-shot substitution、
  `sent/outcome_unknown`、API/AI Console与metadata inspector均已接入。
* Egress总Gate：focused adjacent=`90 passed, 1 warning`，backend full=
  `1611 passed, 1 warning`，frontend UI-state=`113 passed`、production build通过；
  source/package synthetic probe与prototype embedded portable full smoke通过，strict
  manifest=`4953 / 0 / 0 / 0`。只允许声明local/packaged synthetic verified；真实
  客户Evidence、live provider、authenticated operator、通用DLP、provider retention
  和Full-Access Command外传控制仍未验证。
* Runtime Final Report Export v1已完成source implementation和本机主要Gate：exact
  第27个Tool `final_report_export`只接受`full|brief`与`docx|pdf`，复用existing
  `traceusb.final_report.v2` writer/Audit，成功返回exact一个ArtifactRef且不创建
  Evidence/Claim/Graph/Task/Command/fact。focused=`285 passed, 1 warning`、backend
  full=`1615 passed, 1 warning`、UI=`113 passed`、frontend build与fresh pinned
  Runtime bridge、clean embedded portable report/egress/full smoke与strict manifest=`4955/0/0/0`均通过。
* Runtime Evidence Timeline Read v1已完成：exact第28个Tool `timeline_read`
  要求1–20个显式current-Case Evidence IDs，支持existing source enum、
  timezone-aware inclusive window、asc/desc与1–100 limit。所有Evidence执行前
  integrity Gate；输出只含bounded event metadata、portable rel path、per-event
  Evidence refs与Coverage，不含absolute/raw bytes，不写领域状态。focused=
  `250 passed, 1 warning`、backend full=`1622 passed, 1 warning`、UI=`113 passed`、
  build、source/packaged Timeline/report/egress probes、fresh pinned Runtime、
  prototype full smoke与strict`4958/0/0/0`已通过。只可声明local/packaged
  synthetic verified，不代表真实客户Evidence或physical cross-host。
* Runtime Evidence Traceability Read v1已完成：exact第29个Tool
  `traceability_read`要求1–10个显式current-Case Evidence IDs作为authority
  anchor，支持每类1–25 relation limit。所有Evidence执行前通过integrity Gate；
  输出只含bounded Evidence metadata与Graph/Command/Task/Audit linkage及Coverage，
  不含absolute path、Command text/output、Raw Evidence/notes、Audit details、
  Graph properties或existing fact/hypothesis narrative。focused=`291 passed,
  1 warning`、backend full=`1627 passed, 1 warning`、UI=`113 passed`、build、
  source/packaged Traceability/Timeline/report/egress probes、fresh pinned Runtime、
  prototype full smoke与strict`4961/0/0/0`已通过。只可声明local/packaged
  synthetic verified；linkage不是incident attribution，0-linkage不是absence
  proof，也不代表真实客户Evidence、RBAC或physical cross-host。
* Agent Run History v1已完成首轮Gate：`GET /api/agent/runs`以1–50 limit、
  read-only connection列出current-Case Codex Runtime Runs，按创建时间/ID倒序。
  terminal result继续验证durable Run/Step/ToolCall/ToolOutcome、artifact与SHA256；
  invalid authority只保留opaque status并返回degraded，不构造替代narrative。
  AI Console可在刷新/重开/Case切换后恢复valid terminal turns、active Run与
  History turns，并把最近3轮作为bounded context；browser hint首次poll复核
  current Case，跨Case立即拒绝。expanded focused=`137 passed,
  1 warning`、backend full=`1632 passed, 1 warning`、UI=`113 passed`、build、
  clean embedded portable full smoke与strict`4962/0/0/0`通过。该切片不新增
  Tool/DB schema/领域side effect；真实客户调查与physical cross-host未验证。
* Runtime Customer Request Pack Generate Tool v1已完成：exact第31个Tool
  `customer_request_pack_generate`使用strict `EmptyInput`，从current-Case durable
  Task/Audit authority生成Markdown/JSON portable artifacts与existing
  `report.request_pack.saved` Audit ref。Request Pack仍是advisory workflow
  instruction，不是Evidence或confirmed fact；Tool不创建Claim、Graph、Task、
  Command或Evidence，不调用LLM，也不自动发送、导入客户回复或恢复Task。
  completed replay不重复文件/Audit，post-write uncertainty保持`outcome_unknown`。
  focused=`334 passed, 1 warning`、backend full=`1685 passed, 1 warning`、
  UI=`123 passed`、build/bundle、source/packaged dedicated probe、五个既有packaged
  regression probes、fresh pinned Runtime bridge、portable full smoke与strict
  manifest=`4981/0/0/0`均通过。
* Runtime IOC Candidate Promotion Tool v1已完成source/local/packaged synthetic Gate：
  exact第32个Tool `ioc_candidate_promote`把Evidence `ioc_summary`中的exact candidate
  提升为Graph `ClueNode(status=candidate)`；Evidence Gate、Graph/Audit原子transaction、
  merge、collision fail-closed、completed replay、mirror/completion
  `outcome_unknown`与system-secret pre-persistence rejection均已覆盖。该动作不查询
  reputation，不创建Claim或confirmed fact。focused=`335 passed, 1 warning`、
  backend full=`1695 passed, 1 warning`、UI=`123 passed`、build/bundle、source与
  packaged dedicated probe、六个existing packaged regression probes、fresh pinned
  Runtime bridge、portable full smoke、strict manifest=`4985/0/0/0`与14个shipped
  key-source SHA256均通过。
* Runtime IOC-to-Conclusion Golden Scenario v1已完成：不新增Tool，真实pinned
  Runtime以7个领域step消费staged Evidence、candidate promotion、typed
  correlation和Evidence-backed Claim authority，生成Review/brief Report并触发
  production Graph reconciliation。结论只允许confirmed
  `independent_security_finding`；candidate、IOC恶意性、感染与incident attribution
  语义保持分离。`traceusb.test_codex_provider_script.v1`只服务packaged
  deterministic smoke，正常launcher不继承，正式Runtime仍用MiniMax。Golden
  focused=`339 passed, 1 warning`、test harness focused=`92 passed`、backend
  full=`1707 passed, 1 warning`、UI=`123 passed`、source无live key async Command、
  clean embedded build、packaged Agent Runtime/Golden/full smoke与strict
  `4988/0/0/0`均通过。
* Runtime PCAP Protocol Analyze Tool v1已完成：exact第35个
  `pcap_protocol_analyze`只消费显式current-Case `packet_capture` Evidence，使用
  locked TShark 4.6.7按20,000-packet page返回bounded协议/flow/hint与Coverage。
  Pack missing明确blocked，partial failure不返回0-hit；Tool不返回raw packet/stream、
  path或stderr，不写领域事实。backend full=`1803 passed / 3 skipped / 1 warning`、
  UI=`131 passed`、build/bundle、source-only smoke、actual Pack probe、8个packaged
  regression、Agent Runtime与Windows 10无Npcap均通过，final strict=`5005/0/0/0`。
  真实客户PCAP、physical cross-host、public Pack binary与code signing仍未验证。
* Runtime Windows Host Structured Collection v1已完成：exact第36个
  `windows_host_collect`只在current Windows host执行固定只读process、TCP
  connection与service采集。每个collector保留exact Command/Evidence/Audit authority；
  成功section生成canonical `windows_process` / `windows_netstat` /
  `windows_services` Evidence和manifest，供existing triage/persistence analyzer消费。
  Windows 11 source probe、Windows 10 19045 PowerShell 5.1 VMware Guest、packaged
  dedicated probe、8个existing packaged regressions、Agent Runtime和portable full
  smoke均通过；final strict=`5009/0/0/0`。采集成功、空snapshot、PID join和Coverage
  都不是主机安全、感染、恶意性或incident attribution结论；physical cross-host、
  真实客户主机、认证操作者/RBAC、code signing仍未验证。
* Runtime Safe Archive Inventory v1已完成：exact第37个
  `safe_archive_inventory`只消费一个current-Case `archive_file` Evidence ID，以
  verified handle读取ZIP/ZIP64 central directory，不读取或提取member payload。
  Tool投影bounded member metadata、unsafe path、exact/casefold/Unicode NFC
  collision、encryption、unsupported method、link、nested candidate、declared
  expansion blocker与Coverage；malformed/truncated/multi-disk以controlled failure
  fail closed。source/package probes、Agent Runtime、portable full smoke、strict
  manifest和双语Browser QA均通过。文件名、metadata、0 member和parser success都不是
  恶意性、安全性、感染或incident attribution结论；真实客户Archive、RAR/7z/CAB/ISO、
  内容扫描、密码破解、递归提取和public binary仍未验证。

## 4. 当前阶段

2026-07-15 用户批准先执行 `Codex CLI-derived Agent Runtime Architecture Spike`，不继续把原 Task 6 自研 Coordinator 直接收尾为最终架构。当前状态：

* Phase 1 Task 1–5 已提交到 `codex/phase1-durable-investigation-run@d6edd74`：migration、InvestigationRun domain、durable persistence、CaseSnapshot/Evidence Gate、typed Planner/Tools。
* 原 Task 6 未提交实现已通过 `234 passed, 1 warning`，并完整冻结到 `codex/task6-durable-coordinator-snapshot@b4a09fd`；该分支只作为成果快照和 No-Go 回退，不是最终架构。
* 新 Spike 分支为 `codex/codex-cli-runtime-spike`，从 `d6edd74` 建立。
* Spike 目标是从 Apache-2.0 开源 `openai/codex` Codex CLI 源码构建 `traceusb-agent-runtime.exe`；不使用闭源 Codex App、Codex Cloud、ChatGPT 登录、个人 `auth.json` 或 Python Codex SDK。
* Codex-derived runtime 只负责 conversation/Agent Loop；TraceUSB 继续作为 InvestigationRun、ToolCall、Evidence、Command、Audit、Artifact、Claim 和 replay decision 的 single writer。
* Spike 通过前不替换正式 `/api/agent/chat`，不声明 Codex-derived runtime 已进入 release，也不声明完整调查闭环已经迁移完成。
* Canonical Spike 设计：`docs/superpowers/specs/2026-07-15-traceusb-codex-cli-runtime-spike-design.md`。
* 实施计划：`docs/superpowers/plans/2026-07-15-traceusb-codex-cli-runtime-spike.md`。
* 持续工作台账：`docs/dev/CODEX_RUNTIME_SPIKE_WORKLOG.md`；长时间开发和上下文恢复优先读取该文件的看板、证据与确认队列。
* Spike Task 1 已在 `fb7ceaf` 完成 pinned source lock/audit；Task 2 已在 `73ea4a9` 完成最小 Windows runtime build 与 fail-closed capability manifest。
* Task 2 pre-source-patch 历史 runtime 为 `traceusb-agent-runtime.exe`，SHA256 `651e457296842048336427dbb87e93c5d661894f82c02407509fcf2118c9a7b5`，大小 `283896320` bytes；当时的 component provenance、stable default stdio round trip 和七类 disabled Tool rejection 均通过。Task 5 当前 patched runtime SHA256 为 `e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576`，大小 `283930624` bytes；source patch SHA256 为 `74d6a7781de2de34c6cbd29b11d7228a3a2c11666568ff8b729c8c724ebde701`。
* Stable product candidate 不使用 experimental `environments: []`；runtime 子进程通过 allowlisted `CODEX_EXEC_SERVER_URL=none` 取消 host execution/filesystem environment，并用顶层 `web_search = "disabled"` 关闭 pinned 默认 Cached hosted tool。Fail-closed manifest probe 同时检查 function name 和 hosted tool type，actual model-visible manifest 只剩已审计的 non-domain `update_plan`。Task 7 launcher smoke 必须复现这一环境边界。
* Spike Task 3 已完成 MiniMax protocol golden contract：typed Responses 子集、request translation、Anthropic SSE state machine、Tool result continuation、usage/error/cancellation、raw SSE parser 和 secret-free transport 通过 `30 passed`。证据矩阵见 `docs/dev/CODEX_MINIMAX_PROTOCOL_MATRIX.md`。
* Task 3 fixtures 是 `sanitized_synthetic`，不等于真实 MiniMax network round trip。
* Spike Task 4 已完成：短生命周期 capability 服务端绑定 Case/Run/runtime instance，只开放 `case_status_read` 和 `windows_command_execute`；同一 Case 单 active owner、in-flight rotation/concurrent call gate、10-step session gate、malformed JSON-RPC、partial side-effect `outcome_unknown` 和 raw Command Evidence 均已有 contract tests。Internal MCP 允许无 Origin 的原生 client，只允许 loopback Origin；合法 notification 返回空 202，同步领域 handler 在线程池执行，因此 event-loop liveness 与同 Case concurrent busy gate 已由 focused tests 证明。
* Task 4 真实 pinned runtime probe 为 `status=pass`、`model_request_count=6`：每轮 manifest、TraceUSB Tool wire schema 和 forbidden-field absence 均精确通过；三个 MCP resource bookkeeping Tool 精确以 `-32601 Method not found` fail closed；两个 Tool result 通过 strict JSON 校验。指定 Command 的 bytes、Evidence JSON、组合 SHA256、portable refs、三个 Artifact hash、ToolOutcome、Command/Evidence DB、Audit DB/日志和 Case linkage 全部通过，capability 不进入 model requests、Case/runtime state 或 runtime stdout/stderr，且没有 `auth.json`。证据：`logs/architecture_spikes/task4-agent-mcp-runtime-probe.json`。
* Task 4 expanded focused tests 为 `120 passed, 1 warning`，backend full regression 为 `940 passed, 1 warning`，docs governance、Python compile、`git diff --check` 和 strengthened real pinned runtime probe 均通过。下一步进入 Task 5 Runtime Events / Durable Projection / Crash Recovery。
* Task 4 probe 仍使用 deterministic fake Responses server，不等于真实 MiniMax network round trip；10-step terminal 也仍只是 session state，Task 5 必须投影到权威 InvestigationRun。正式 `/api/agent/chat` runtime path 未迁移；但 `CommandResult.audit_id` 使既有 `/api/commands/run` response additive 增加 `audit_id`，且所有 `execute_command()` child environment 现在排除 `MiniMax_API_KEY` 与 `TRACEUSB_MCP_*`，同时保持原始 Evidence bytes 不改写。
* Task 5 Preflight 历史 Gate 已通过：`windows_command_execute` strict ToolOutcome 提供 `stdout_preview` / `stderr_preview`，包含原始 byte count、`utf-8-errors-replace`、truncation 和最多各 1000 字符的 head/tail；只清理系统 MiniMax key/name 与 `TRACEUSB_MCP_*` assignment，原始 Evidence bytes 不改写。Command schema 上限为 180 秒，MCP deadline 为 240 秒并保留 60 秒余量；当时 expanded focused tests 为 `127 passed, 1 warning`，backend full regression 为 `947 passed, 1 warning`，pinned runtime probe 的指定 output marker、exact ToolOutcome 和 deadline checks 均为 pass。后续 durable projection/recovery Gate 的最终证据见下列 Task 5 completed 条目。
* Spike Task 5 Runtime Projection / Recovery 已完成实现与最终验证：schema V2、model-hidden runtime call correlation、动态 Step/attempt、UUID + generation + lease/heartbeat、completed exact replay、Command/Evidence/Artifact/Audit chain reconciliation、deterministic `AGTURN-<run_id>.json`、terminal Audit mirror repair 和 strict JSONL process supervision 均已落地。Fresh focused aggregate 为 `311 passed, 1 warning`；legacy fixed-plan / Coordinator 邻接集为 `167 passed, 1 warning`；backend full regression 为 `1123 passed, 1 warning`。
* Task 5 crash evidence 分三层：一是真实 patched runtime + deterministic fake Responses server happy path；二是 deterministic fault injection、backend/runtime abstraction restart、fake stdio child 与 `thread/resume` exact replay；三是尚未完成的 live MiniMax、真实 pinned-runtime/process kill 与 Windows Command 启动后 kill。当前证据不能表述为“8/8 真实 crash/resume 已验证”。
* Fresh durable runtime probe 在 `build/agent-runtime-probes/task5-durable-final-20260717T011300000` 为 `status=pass`、`model_request_count=6`，2 个 durable Steps / 2 个 completed ToolCalls、terminal completed、runtime correlation、exact outcomes、owner release、terminal Artifact/Audit、Command executed once 与 capability isolation 全部通过。Fresh capability probe 在 `build/agent-runtime-probes/task5-capabilities-final-20260717T011300000/codex-home` 为 pass，model-visible manifest 仅 `update_plan`，七类 disabled Tool 与 component/source-patch provenance 全部通过。
* Store-level `retry_runtime_read_call(...)` 只供未来可信恢复控制面调用；调用该专用方法本身即表示显式 `retry_safe` 决策。当前 Bridge/API 不调用该 read 原语，因此 read unknown 的 runtime 重送不会自动创建 attempt 2。Command unknown 的 exact replay 会自动校验完整 durable chain：链完整时创建 completed reconciliation attempt 2 但不重新执行，链不完整时保持 unresolved。终审还补齐了正常 Command 与 crash reconciliation 两侧的 descendant junction/reparse alias 拒绝，以及 Projector 的 Turn 内 MiniMax key 轮换清洗。正式 `/api/agent/chat` 仍未迁移。
* Spike Task 6 Claim Gate 已完成实现、本地 final Gate verification 和独立提交边界。`claim_propose@1.0.0` 已进入 Spike MCP/domain allowlist；`source_tool_call_ids` 支持 runtime call ID / durable ToolCall ID 的当前 Run 唯一解析与 latest completed attempt 规范化。Claim Evidence 必须是 prior completed source durable outcome `evidence_refs` 的子集，并通过 Case membership、metadata、SHA256、portable/canonical path 和 descendant junction/reparse alias Gate。
* Task 6 采用 `traceusb.claim_projection.v1`，保存在 completed durable `ToolOutcome.details.claim_projection`；确定性 `agent.claim.proposed` Audit 不是 confirmed authority。只有 completed Claim ToolCall、`evidence_gate_status=passed`、completed durable ToolOutcome 与 exact Claim/Audit/Evidence refs 才能构造 opaque verified projection。raw projection、孤立 Audit、`outcome_unknown`、downgraded/rejected Claim 和自由 narrative 都不能进入 confirmed adapter。
* Task 6 不新增 `investigation_claims` table，也未把 adapter 接入既有 `reports.py`、Graph service/DB 或正式 `/api/agent/chat`。Confirmed adapter 使用 store-backed durable reload，不接受 caller 提供的 ToolCall/ToolOutcome 作为 authority；Runtime/Store/EvidenceGate 必须共享 canonical `TRACEUSB_HOME`，mixed Home、authority rebinding 或 authority DB/path 不可用均 fail closed；每次 factory 调用都重新验证当前 Evidence/Audit，detached projection mutation 不改变 wrapper。无 durable RuntimeEventProjector 的旧 Bridge 不展示或执行 Claim Tool。Fresh Task 6 Claim focused tests 为 `39 passed`；MCP Tool focused 为 `70 passed, 1 warning`；Task 6 邻接 aggregate 为 `171 passed, 1 warning`；legacy API/Coordinator/Report/Review/Traceability focused subset 为 `28 passed, 1 warning`；build contract 为 `31 passed`；backend full regression 为 `1182 passed, 1 warning`。Fresh pinned runtime probe root 为 `build/agent-runtime-probes/task6-claim-final-20260717T053536`，结果为 `status=pass`、7 次 model requests、3 个 durable Steps/ToolCalls，并实际验证 Case read、Command、Claim、Audit、confirmed adapter 与 narrative boundary。Task 6 已按独立边界收口为 `completed`，但不能声明完整 Spike 或生产迁移完成。
* Task 6 的 secret hygiene 是 exact-value 边界，不是完整产品安全边界。Full-Access Command 仍可主动编码或变换系统 secret、写往 `TRACEUSB_HOME` 外部路径或经网络外传；exact-value 清理不能防御蓄意变换。Task 8 必须对此作显式 Go/No-Go 决策。
* Spike Task 7 的 versioned sidecar packaging 与真实 launcher 已完成最终 Gate，并保持为独立提交边界。Runtime 交付路径为 `runtime/agent/<pinned-commit>/`，不进入 PyInstaller onefile；build/release pipeline 复验 binary/config/source patch/driver/LICENSE/NOTICE provenance，并从静态 allowlist 重建 staging。mutable Case/log/audit/export root 只包含 `.keep`，credential/token/session/cache、空 forbidden directory、`auth.json`、`local.env`、Codex state、Windows 尾随点/DOS reserved device `ReleaseName`、SourceHome/Checkpoint overlap、Source/Output/Work overlap 和 reparse point 均 fail closed；clean build 删除旧 output 时不沿 junction target 递归。
* Launcher backend 使用显式 environment allowlist，透传由 application facade 封闭校验的 `TRACEUSB_AGENT_BACKEND`，强制 `CODEX_EXEC_SERVER_URL=none`，不继承宿主 Codex/OpenAI/Anthropic/MCP state；`TRACEUSB_FAKE_MINIMAX_RESPONSES` 只允许 portable smoke 通过显式 test-only 参数注入。Windows launcher 使用 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` 管理 backend 进程树，browser-open 异常路径也会清理并等待 backend tree。
* Task 7 真实 launcher 对比 smoke `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt` 为 `status=pass`，12/12 required markers 与完整进程观测均通过。baseline/new cold start 为 `1508/2598 ms`（delta `+1090`），launcher peak working set 为 `132530176/140656640` bytes（delta `+8126464`），Agent Runtime probe peak working set 为 `227229696` bytes（baseline `0`），portable directory tree 为 `169168604/441574251` bytes（delta `+272405647`）。
* Extracted release `dist/releases/TraceUSB-Task7-AgentRuntime-20260717/` 的 package、extract relocation、Agent Runtime smoke、archive content 与 cleanup 均为 pass；ZIP SHA256 为 `43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`，大小 `157776637` bytes。Fresh extracted strict manifest `4871` entries、missing/mismatch/unexpected `0/0/0`，component strict verifier pass；forbidden、mutable non-`.keep`、probe、reparse 均为 `0`，agent exact `6`，release 顶层只有 `6` 文件、`0` 目录。11 个 shipped implementation/design/provenance 文件在 repo、portable 与 ZIP 三处逐哈希一致。Artifact-specific 数值只保存在 ZIP 外 sidecar/manifest/worklog，随包 design docs 不自引用当前 ZIP。其 `checkpoint_conclusion=incomplete_evidence`，因此不是新的产品 release-candidate 或 Task 8 Go。
* Task 7 没有改变正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 pinned-runtime/Windows Command process-kill 和真实 SSD/cross-host 的未完成边界；它只为后续 Task 8 决策建立独立证据起点。
* Spike Task 8 已于 2026-07-18 完成 evidence freeze，权威结果为 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`，决策是 **GO to a separate production migration design/plan**。Fresh source audit、strict portable sidecar verifier、Task 7 ZIP SHA256 复算、Task 8 focused `219 passed, 1 warning`、backend full `1206 passed, 1 warning` 与 docs governance 均通过；回退快照 `b4a09fd` 存在。
* Production migration Task 4 于 2026-07-20 新增 live Command→Claim Gate：真实 MiniMax/pinned runtime exactly once 执行 synthetic Windows Command，复用 ToolOutcome 暴露的 durable `source_tool_call_id` 提交 Evidence-gated confirmed Claim，并自动进入 Graph projection/Audit 与 Final Report。ignored evidence 为 `logs/architecture_spikes/live-codex-command-claim.json`；该通过不覆盖真实 provider 429/503/timeout/network error、其余 crash matrix、最长同步 Turn budget、默认 backend 或 portable release。
* 同日 `scripts/probe_live_minimax_failures.py` 关闭 actual MiniMax endpoint timeout 与受控 OS network failure mapping：前者为 bounded `GatewayTimeout`，closed-loopback socket failure 为 `GatewayTransportError`，且 secret scan 通过。该 loopback 失败不是 provider response；真实 provider 429/503 仍未声明完成。ignored evidence 为 `logs/architecture_spikes/live-minimax-failures.json`。
* 2026-07-21 Turn driver 增加 Gateway/MCP listener task supervision。真实 pinned runtime/live MiniMax 的两个独立 active Turn 分别关闭 Gateway/MCP listener 后，Run 为 `interrupted/runtime_<listener>_listener_failed`，无 terminal artifact，两个 listener 均关闭；focused `33 passed, 1 warning`、backend full `1266 passed, 1 warning`。ignored evidence 为 `logs/architecture_spikes/gateway-listener-crash.json` 与 `logs/architecture_spikes/mcp-listener-crash.json`；backend 独立 crash 仍未关闭。
* 2026-07-22 Production migration Task 7A 已实现 additive async Run + polling：`POST /api/agent/runs` atomic create+claim 后返回 202，显式 Runtime 模式 `/api/agent/chat` 返回同一 202 wrapper，`GET /api/agent/runs/{run_id}` 只读 durable state/terminal artifact；legacy `/chat` 仍同步 200。Backend startup 回收 expired owner，预算为 15 分钟 cumulative soft stop 与 30 分钟 hard ceiling。真实 Uvicorn/pinned Runtime/live MiniMax/PowerShell `Start-Sleep -Seconds 4` probe 已观察 `planning`、`running`、`completed`，Command exactly-once 与 terminal Artifact hash 通过；ignored evidence 为 `logs/architecture_spikes/async-runtime-http.json`。该 Gate 不代表默认 backend、Runtime UI、portable release、真实 provider 429/503 或真实 SSD/cross-host 已完成。
* 同日 Task 7B Runtime UI observability 已实现：Frontend 处理 Runtime `202 accepted` 和 durable polling，展示 Run/Thread/Turn、terminal status、Tool/Evidence/Artifact、terminal artifact 与 truncation metadata；Case 切换/卸载阻止 stale update，刷新可按 Case 恢复 active Run 查询，polling 失败可重新查询。UI-state `104/104`、frontend build 通过；真实浏览器观察 `planning→running→completed / terminal=true`，并显示 exactly-once Command、Evidence ID、artifact 与最终 marker。Legacy turn 保持同步渲染；Turn Artifact 通过 `rel_path + file` 实际读取 JSON、SHA256 与 portable path，browser console 0 error/warning。关闭页面不自动 cancel，operator cancel endpoint deferred。
* Task 7C/7D 已完成 Launcher deployment selection 与 default switch：Launcher allowlist 透传 `TRACEUSB_AGENT_BACKEND`，application 默认改为 `codex_runtime`，显式 `legacy_deterministic` rollback 仍 strict no-fallback。新增严格只读 Runtime health CLI/service 与 rollback runbook；默认路径 live probe 在未设置 backend 环境变量时返回 202，观察 `planning/running→completed`、Command exactly-once、terminal Artifact SHA256，并在结束后为 0 active/owned、`switch_safe=true`。Focused default/health `71 passed, 1 warning`，backend full `1282 passed, 1 warning`，frontend UI-state `104/104` 与 build、docs/compile/diff/secret Gates 通过。自然 provider 429/503 因无安全可控 fault mechanism 改为 observational；deterministic exact 429/503 mapping、真实 success/timeout/network/crash evidence 仍是 blocking Gate。Ignored evidence：`logs/architecture_spikes/default-runtime-http.json`。
* 同日独立 backend worker OS-kill probe 通过：active Turn backend 非零退出，Windows Job Object 清理 pinned sidecar，Gateway/MCP ports 关闭；30 秒 probe lease 到期后新 Store 实例回收 owner，Run=`interrupted` 且无 terminal artifact。生产默认 lease 仍为 300 秒。focused `34 passed, 1 warning`；首次 full 在既有 Command cancellation timing test 出现一次空 partial stdout，隔离复跑 pass，第二次 full `1267 passed, 1 warning`。ignored evidence 为 `logs/architecture_spikes/backend-process-crash.json`。
* Production migration M5 已完成：focused aggregate `120 passed`、backend full `1287 passed, 1 warning`、frontend UI-state `104 passed` 与 build、default Runtime broad smoke、short-root relocation、真实 packaged launcher/sidecar、strict manifest/component/license、compile/parser/docs/diff/secret Gates 全部通过。Release `dist/releases/TraceUSB-M5-Runtime-20260722/` 的 ZIP SHA256 为 `f7d1f3e883b6e2851482150e59f6ae9d7f477f00bf8aab9ca20912c11ac95564`；final checkpoint `logs/release_checkpoints/m5-default-runtime/final/20260722T053118Z/checkpoint.json` 为 `release_candidate`，post-checkpoint media verification 的 final provenance 全部 pass。该 media evidence 是本机受控短路径模拟，不是真实 SSD/cross-host。
* Runtime Investigation Tools v1 已把 `evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate` 加入正式 Codex-derived Runtime；其 7-tool portable/release Gates 已通过。
* Runtime `write_case` Tools v1 已在此基础上增加 `task_create`、`task_block`、`task_resume`，形成 exact 10-domain-tool boundary。Task/Audit 同一 transaction、Evidence-gated resume、completed replay、mirror failure=`outcome_unknown`、session revoke、并发状态冲突与 secret rejection 均已实现。pinned 与 packaged Runtime 均为 14 requests / 10 completed Steps；live MiniMax 已完成 Evidence Search→Task create blocker→Review并验证 Task/Audit/blocker 落盘。Backend full `1300 passed, 1 warning`、frontend UI-state `104 passed`、build、docs/compile/diff、portable rebuild/smoke 均通过。Import、terminal Task transition 与复杂 confirmation 仍未开放。证据：`logs/architecture_spikes/runtime-write-case-tools-v1.json`、`logs/architecture_spikes/live-write-case-tools-v1.json`、`logs/architecture_spikes/runtime-write-case-tools-v1-packaged.json`。
* Runtime staged attachment Import v1 已增加 Case-bound staging API、AI Console upload、`staged_attachment_list` 与 `evidence_import_staged`，形成当时的 exact 12-domain-tool boundary；10-step Turn budget 不变。Import 使用 opaque handle、closed source type、claim/adoption、Case-scoped Evidence sequence lock、pre/post-claim tamper validation、Evidence Gate、reuse/conflict 与 `outcome_unknown` fail-closed。Backend full `1321 passed, 1 warning`、contracts `212 passed, 1 warning`、attachment focused `10 passed`、frontend UI-state `104 passed` 与 build均通过；pinned、live MiniMax、packaged probes 和 embedded portable smoke 均 pass。证据：`logs/architecture_spikes/runtime-staged-import-v1.json`、`logs/architecture_spikes/live-runtime-staged-import-v1.json`、`logs/architecture_spikes/runtime-staged-import-v1-packaged.json`。
* Runtime Task lifecycle transition v1 已增加 `task_transition`，形成 exact 13-domain-tool boundary，10-step Turn budget 不变。AI 可启动 ready/failed Task、以当前 Case Evidence 完成 in-progress Task、记录 failed，并且只能排除当前 Run 自建 Task。Task/Audit transaction、Evidence Gate、reason matrix、terminal/current-Run create ToolOutcome authority、replay 与 `outcome_unknown` 已实现。Backend full `1327 passed, 1 warning`、focused aggregate `214 passed, 1 warning`；pinned/live MiniMax/packaged 与 embedded portable rebuild/smoke均 pass。证据：`logs/architecture_spikes/runtime-task-lifecycle-v1.json`、`logs/architecture_spikes/live-runtime-task-lifecycle-v1.json`、`logs/architecture_spikes/runtime-task-lifecycle-v1-packaged.json`。Graph commit、unexclude/cancelled 与复杂 confirmation 仍未开放。
* Evidence-backed Graph hypothesis commit v1 已增加 `graph_hypothesis_commit`，形成 exact 14-domain-tool boundary，10-step Turn budget 不变。只允许 current-Run prior accepted Evidence-backed hypothesis Claim；commit 时重新验证 Claim/source ToolCall/Evidence authority，并在独立 `AGH-*` advisory namespace 同事务写 Graph/Audit。Focused aggregate `253 passed`、backend full `1338 passed, 1 warning`、UI-state `104 passed`、frontend build、pinned/live/packaged、embedded portable rebuild/smoke 均通过；AI Console 展示 server-issued Graph node/edge refs 并固定标注 advisory/not confirmed。该结果仍不是新的 release-level checkpoint，也不替代真实 SSD/cross-host。
* Advisory Graph invalidation reconciliation v1 已实现 `reconcile_case_runtime_graph()` 组合入口，按 confirmed→advisory 两个独立 transaction fail-fast；sync/async Runtime 默认 post-turn callback 均已接入。系统重新验证 Claim/Graph ToolCall、ToolOutcome、Audit、current Evidence 与 Graph state，失效后删除 owned active advisory projection 并写 deterministic invalidation Audit；shared Evidence、unexpected edge、mirror repair、replay/concurrency、cross-Case 和 authority outage 均有 fail-closed 覆盖。Focused `39 passed`、backend full `1357 passed, 1 warning`、UI-state `104 passed`、frontend build、docs/compile/diff/secret Gate、embedded portable rebuild/smoke 与 source hash 均通过。该切片不改变 14-tool manifest、10-step budget 或 UI payload，删除后不自动 reproject；结果仍只是本机/portable evidence。
* Runtime staged attachment batch Import v1 已增加 `evidence_import_staged_batch`，形成 exact 15-domain-tool boundary，10-step budget 不变。1–8 unique handles、256 MiB staged-work bound、全批 preflight、sequential partial/unknown、per-item Audit、single backward compatibility 和 unknown exact replay/no retry 已覆盖。Runtime/Tool/contracts aggregate `223 passed, 1 warning`、backend full `1368 passed, 1 warning`、UI-state `104 passed`与build/static Gates均通过；pinned/live/packaged和embedded portable clean rebuild/full smoke均pass。首次portable smoke发现packaged probe生成pyc污染，改用`python -B`并clean rebuild后strict manifest恢复0 unexpected。真实SSD/cross-host与M6不变。
* Runtime conversational confirmation v1 已完成：新增`confirmation_request`与`confirmation_status_read`，形成exact 17-domain-tool boundary，10-step budget不变。request成功/completed replay会revoke当前MCP session；operator API first-wins resolve；下一Run必须status read。Confirmation/decision不生成Evidence、Claim、Graph、Task、Command或confirmed fact。resolve持有`BEGIN IMMEDIATE`后复核source authority。Confirmation focused=`16 passed, 1 warning`、Runtime contracts=`203 passed, 1 warning`、backend full=`1387 passed, 1 warning`、UI-state=`105 passed`；pinned/live/packaged与embedded portable clean rebuild/full smoke均pass，strict manifest 4910 files且0 unexpected，16个随包源文件hash一致。真实SSD/cross-host与M6不变。
* Runtime Case Evidence Bundle Export v1 已完成：新增strict-empty `case_evidence_bundle_generate`并形成exact 18-domain-tool boundary，10-step budget不变。Tool复用既有exporter，成功只返回3个ArtifactRefs、existing Audit与empty Evidence refs；Raw Evidence manifest-only，不写Evidence/Claim/Graph/Task/Command/confirmed fact。Runtime-only pre-write 48 MiB/1000 items/8 MiB边界、snapshot/replay与unknown已实现。Focused aggregate=`217 passed, 1 warning`、backend full=`1397 passed, 1 warning`、UI-state=`105 passed`；pinned/live/packaged、embedded portable clean rebuild/full smoke、strict `4911/0/0/0` manifest、hygiene与15个随包source hash Gates均通过。证据：`logs/architecture_spikes/runtime-case-evidence-bundle-v1-preflight-3.json`、`logs/architecture_spikes/live-runtime-case-evidence-bundle-v1.json`、`logs/architecture_spikes/runtime-case-evidence-bundle-v1-packaged.json`。portable chat实际使用当前MiniMax transport，不是offline deterministic fake；真实SSD/cross-host与M6不变。
* Case Evidence Bundle History Inspector v1 已完成：新增独立`evidence_bundle_history.py`、`GET .../exports/bundles`与`GET .../download`，以unique `export.bundle.saved` Audit和download-time SHA256作为正式authority；list只返回portable relative paths并对旧snapshot per-item degradation。Notebook支持自动加载/刷新、diagnostic manifest preview及ready downloads；不新增Runtime Tool、不写Audit/Graph/Task/Evidence/Command/confirmed fact。Focused=`64 passed, 1 warning`、backend full=`1403 passed, 1 warning`、UI-state=`107 passed`；clean embedded portable/full smoke pass，strict manifest=`4912/0/0/0`，cases/config/ports/bytecode/credential hygiene通过，10个随包changed source hash一致。真实SSD/cross-host与M6不变。
* Task 8 GO 只选择目标架构，不改变正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 process-kill、真实 SSD/cross-host 和商业 release 的未完成状态。Task 7 artifact 的 `checkpoint_conclusion=incomplete_evidence` 保持不变。
* Full-Access Command 主动编码/变换系统 secret、`TRACEUSB_HOME` 外写和网络外传风险，仅在 Initial Full-Access Prototype 的授权现场/受控操作员边界内接受；它继续阻断不可信 prompt、互联网暴露、无人值守客户环境和商业/default production 安全声明。

Phase 0 branch reconciliation 与 integration baseline verification 已完成，最新 durable handoff 见 `docs/dev/PHASE0_BASELINE.md`。Runtime-verified commit 为 `8fe8381693c4d7a505f9cf5a60464855367aafca`，final checkpoint 为 `logs/release_checkpoints/phase0-baseline-20260711/final/20260711T151932Z/checkpoint.json`，结论为 `release_candidate`。这份 fresh Phase 0 evidence 已覆盖 Agent Console、final report、embedded portable、relocation、package/extract 与 local simulated-media。

既有产品阶段表述仍是 **P1 feature-rich release-candidate**；本机 tests / build / portable smoke / relocation smoke / simulated media verification 证据充分。真实 SSD / 不同物理 Windows 主机 handoff 是产品完成后的用户外部自测，不是当前产品未完成项或开发阻塞；在用户实际执行前，文档不得把本机/VM/portable 证据写成该外部自测已完成。Code signing 与防篡改签名也仍未完成。

权威能力状态以 `docs/design/22_P0_STATUS_MATRIX.md` 为准，当前位置以本文件为准，未来目标以 `docs/dev/ROADMAP.md` 为准。

当前复盘结论：

* 文档体系已经从“P0 从零实现”转入“维护 P0 不变量 + P1 feature-rich release-candidate 治理”语境。
* `docs/design/22_P0_STATUS_MATRIX.md` 是已实现能力和验证证据的单一真相源。
* `docs/dev/CURRENT_STATE.md` 记录当前位置，`docs/dev/ROADMAP.md` 记录未来目标；上下文压缩后不要只依赖聊天历史。
* 任何 release 已验证声明必须能追溯到 release checkpoint、package、portable smoke 或 media verification 证据。
* 真实 SSD / 跨主机 handoff 只保留为产品完成后的用户外部自测；code signing、防篡改签名、external `cases_root`、默认脱敏、审批流和命令限制都不能被后续 Codex 误写成已完成。
* 2026-07-04 验收反馈表明，仅把操作员“现在到哪一步、下一步点哪里”讲清楚仍不够；下一阶段应把编排权从操作员手动点击转移给 AI 对话主控，让 AI 调用已有工具完成调查推进。

近期外部审查：

* 已按 `strategic-claude-review` 调用 Claude Code 做路线复盘。
* Request：`logs/claude_reviews/traceusb_deep_retrospective_20260703T153309.md`
* Review：`logs/claude_reviews/traceusb_deep_retrospective_20260703T153309.review.md`
* Codex 采纳结论：先做 Documentation / Governance hardening；下一步若继续产品能力，选择 deterministic read-only 增量；真实 SSD / 跨主机验证不再作为开发任务，产品完成后由用户按 checklist 自行验收。
* 本轮补充审查 Request：`logs/claude_reviews/20260703-late-governance-retrospective-request.md`
* 本轮补充审查 Review：`logs/claude_reviews/20260703-late-governance-retrospective-review.md`
* Codex 采纳结论：Navigation Hints 已 focused verified，但不立即单独重跑 release-level checkpoint；本轮只做文档治理收口，刷新恢复锚点、未来目标和下一批单机小切片。
* Codex 未采纳项：不把 `Checklist Stage 状态持久化` 作为默认下一步，因为它会把当前只读 `operator_checklist` 变成写状态能力，破坏 no-side-effect 边界；若未来确需持久化，需要单独 spec、测试和边界确认。
* AI-first 转向审查 Request：`logs/claude_reviews/20260704-chat-first-agent-review-request.md`
* AI-first 转向审查 Review：`logs/claude_reviews/20260704-chat-first-agent-review.md`
* Codex 采纳结论：接受用户反馈，将下一阶段默认产品入口调整为 `AI Investigation Console`；采用 `Chat-first Agent Shell over existing tools`，先做 Phase 1 最小闭环，再扩展 Tool Registry、confirmation 和持久化 Agent Run。

文档治理锚点包括：

* `AGENTS.md`
* `docs/design/00_MAIN.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/15_CODEX_DEVELOPMENT_RULES.md`
* `docs/design/17_TECH_STACK_AND_RUNTIME.md`
* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/design/25_AGENT_ARCHITECTURE.md`
* `docs/dev/PHASE0_BASELINE.md`（最新 takeover checkpoint）
* `docs/dev/CURRENT_STATE.md`
* `docs/dev/ROADMAP.md`
* `docs/operator/TRACEUSB_RELEASE_HANDOFF.md` 的 First-Run Readiness 操作员检查说明
* `docs/operator/OPERATOR_WORKFLOW_GUIDE.md` 的操作员端到端工作流说明
* `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md` 的真实 SSD / 跨主机 handoff verification 执行清单

最新 Phase 0 integration baseline：

* Canonical branch：`codex/phase0-integration-baseline`；runtime-verified commit：`8fe8381693c4d7a505f9cf5a60464855367aafca`。
* Fresh source verification：backend `626 passed, 1 warning`；frontend UI-state `104 passed`；frontend build 通过。
* Fresh runtime verification：embedded portable、relocation、package/extract 与 local simulated-media 均通过 authoritative gates；final checkpoint 为 `release_candidate`。
* Release archive：`dist/releases/TraceUSB-Phase0-20260711/TraceUSB-Phase0-20260711.zip`；SHA256 `CD9A8865F7F10ED60B7C2E8E824325556790AC9516B9AC4AAD20259A3B0F63B1`。
* Documentation / provenance gates：`logs/release_checkpoints/phase0-baseline-20260711/inputs/docs-governance.txt` 记录 `docs_governance_status=pass`（SHA256 `7300af3684188f45419bf3050aaf140d7ff451fc2c8db33af2a849b8030b1d6e`）；`dist/releases/TraceUSB-Phase0-20260711/release_final_provenance.json`（SHA256 `ff555c72af648ba69e3682d2508de0abc01b08c3abd85b8fbc2c052ebe40d7b5`）把 `release_manifest.json`（SHA256 `b7596425a3381197805843958f510d44779b75dfc42924cf1a51bfb792d01100`）引用的 pre-checkpoint `incomplete_evidence`（checkpoint SHA256 `002e3673e0c098e2ac2003978ef0a09360473efaafadd613a07051e4f5087ee8`）与 final checkpoint `release_candidate`（SHA256 `8f859a84de06d64b5aeea5b834745b43cbadaef5356e4e79db70fa370abc0a2b`）持久化关联，且不修改 release zip。
* Final-provenance simulated-media gate：`logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification-final-provenance.txt`（SHA256 `327975e5bf725343faaac058dc9b92fcd2105ccd5648efb8458ce4679b4afb36`）记录 `media_final_provenance_status=pass`、`media_final_provenance_final_conclusion=release_candidate`、`media_final_provenance_archive_sha256_matches=True`；它仍不是 real SSD / cross-host proof。
* Negative evidence：历史 comparator 不可变副本为 `logs/release_checkpoints/phase0-baseline-20260711/negative-evidence/historical-comparator/TraceUSB-P0-20260704T064456Z/release-extract-smoke.txt`，SHA256 `ab0241dde77e5b86be06b2a8ce1946000931cc5721e5eaa276053419426e5f58`；其失败端点为 `POST /api/cases/CASE-20260704-RELEASE-SMOKE/exports/bundle`，错误为 HTTP 404 / `[WinError 3] 系统找不到指定的路径。`。Fresh Phase 0 package smoke 未复现该失败，但不能覆盖或删除历史 comparator；原始 `smoke_status=pass` mismatch 是已获用户批准修正的 plan/process evidence，不是产品失败，authoritative `check_smoke_output` gate 为 pass。
* 边界：只声明 local simulated-media；真实 SSD、Windows 10/11 cross-host handoff、code signing 与 tamper-resistant signing 仍未完成。

上一 release-hardening 切片：

* Release Media Verifier Final Provenance Check v1
* 目标：`scripts/verify_release_on_media.ps1` 在 release final provenance sidecar 存在时必须校验 sidecar，并输出 `media_final_provenance_status=pass`。
* 边界：不重打包 release zip，不改变 release archive SHA256，不声明真实 SSD / 跨主机验证已完成，不新增 code signing、防篡改声明、命令限制、默认脱敏或审批 gate。
* Focused tests：`backend/tests/test_launcher.py` selected final provenance tests 为 `7 passed`。
* Simulated media verification：`logs/media-verification-p1-full-provenance-20260703T063500Z.txt`，`media_final_provenance_status=pass`，`media_final_provenance_final_conclusion=release_candidate`，`media_final_provenance_archive_sha256_matches=True`，`media_health_status=200`。

最新产品切片：

* AI Investigation Console v1 / Agent Tool Registry v1
* 目标：把默认产品入口从多页面手工编排调整为 AI 对话主控；用户输入调查目标，后端 Agent Coordinator 生成 plan 并调用现有 service/API，前端展示 Tool Call、Evidence、Artifact、Blocker 和 Next suggestions。
* 已实现：`POST /api/agent/chat`、`backend/app/services/agent_coordinator.py`、`backend/app/services/agent_tools.py`、`frontend/src/pages/AIInvestigationConsole.tsx`；`App.tsx` 第一屏挂载 Console，左侧导航第一项为 `AI Console`。
* Phase 1 Tool Registry：`case_status_read`、`scenario_load`、`evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate`。
* Artifact / Audit：每轮 Agent turn 保存到 `cases/<case_id>/ai/agent/AGTURN-*.json`，并写 `agent.chat.turn` audit。
* Focused verification：backend agent focused tests 为 `14 passed, 1 warning`；frontend UI-state 为 `104 passed`；frontend build 通过，仅有既有 Vite chunk-size warning；`scripts/smoke_portable.py` 已新增 `agent_chat_*` keys，但本切片尚未运行新的 embedded portable smoke。
* 边界：本轮为 focused verified implementation，不声明新的 release checkpoint、portable smoke、relocation smoke、release package、media verification 或真实 SSD / 跨主机验证；不新增命令限制、默认脱敏、审批 gate 或 external `cases_root`；Phase 1 不自动执行 AI Direct Command。
* 设计文档：`docs/superpowers/specs/2026-07-04-ai-investigation-console-v1-design.md`、`docs/design/25_AGENT_ARCHITECTURE.md`；实现计划：`docs/superpowers/plans/2026-07-04-ai-investigation-console-v1.md`。

上一产品切片：

* First-Run Readiness Operator Guidance v1
* 目标：在只读 `GET /api/system/readiness` 响应和 Settings `First-Run Readiness` 面板中给操作员明确下一步建议，覆盖 Package Manifest、embedded runtime、config hygiene、MiniMax 配置、管理员权限、真实 SSD handoff evidence 和下一步 Notebook workflow。
* 边界：只基于 readiness 结果做 deterministic guidance；不调用 MiniMax / LLM、不执行命令、不写 case.db、不写文件、不写 audit、不创建 Task、不写 confirmed fact、不把真实 SSD / 跨主机 handoff 写成已完成。
* Backend contract：`operator_guidance[]` 包含 `id`、`title`、`status`、`evidence_key`、`action`、`confirmed_fact=False`；API 响应继续不包含 `MiniMax_API_KEY` 字符串或真实密钥值。
* Frontend：Settings 页面在 `First-Run Readiness` 面板展示 `Operator Guidance`，并固定提示 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`。
* Portable smoke contract：新增 `readiness_operator_guidance_present=True`、`readiness_operator_guidance_has_handoff=True`、`readiness_operator_guidance_no_key_leak=True`。
* TDD RED：`python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q` 首次为 `4 failed, 1 passed, 1 warning`；`npm run test:ui-state` 首次为 `99 passed, 2 failed`。
* Focused tests：`python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q` 为 `5 passed, 1 warning`。
* Frontend UI-state：`npm run test:ui-state` 为 `101 passed`。
* 本切片尚未重新生成 release-level checkpoint、portable package、portable smoke 或 relocation smoke；不能替代最新 Operator Workflow Checklist release checkpoint。

上一产品切片：

* Operator Checklist Navigation Hints v1
* 目标：让现有 `Operator Workflow Checklist` 不只显示阶段状态，还能为每个 stage 指向下一步应打开的现有工作台。
* 边界：只读 UI navigation hint；不调用 MiniMax / LLM、不执行命令、不写 case.db、不写文件、不写 audit、不自动创建 Task、不自动恢复 blocker、不自动生成报告或归档、不把 advisory 写成 confirmed fact。
* Backend contract：每个 `operator_checklist.stages[]` 包含 `target_section`、`target_label` 和可选 `target_panel`。
* Frontend：左侧导航新增 `Notebook`；Checklist 每个 stage 显示目标 panel，并提供 `打开工作台` 按钮滚动到现有 section。
* Backend focused tests：`python -m pytest backend/tests/test_notebook.py backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys -q` 为 `7 passed, 1 warning`。
* Frontend UI-state：`npm run test:ui-state` 为 `101 passed`。
* Frontend build：`npm run build` 通过，仅有既有 Vite chunk-size warning。
* Portable smoke contract：`notebook_operator_checklist_has_navigation_hints=True` 已加入 `scripts/smoke_portable.py`，要求目标覆盖 Settings、Log Import、Notebook 和 Command。
* 本切片尚未重新生成 release-level checkpoint、portable package、portable smoke 或 relocation smoke；不能替代最新 Operator Workflow Checklist release checkpoint。

最新治理切片：

* Real SSD Handoff Checklist 文档
* 目标：新增 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`，给操作员提供真实移动 SSD 和目标 Windows 10 / 11 主机上的逐项 handoff verification 清单。
* 边界：这是执行清单和 evidence 保存要求，不是已完成证明；不把 simulated media verification 写成真实 SSD / 跨主机 evidence，不引入 code signing、防篡改签名、external `cases_root`、默认脱敏、命令限制或审批 gate。
* 检查项：`scripts/check_docs_governance.py` 已把该文档纳入 required docs，并验证其包含 `verify_release_on_media.ps1`、`OutputPath`、关键 `media_*` success keys、`simulated media verification 不能替代真实 SSD / 跨主机 evidence`、`SHA256 不是 code signing` 和 deferred 边界标记。
* TDD RED：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 首次失败，结果 `3 failed, 4 passed`，失败点为缺少 `real_ssd_handoff_checklist` 检查项和 `check_real_ssd_handoff_checklist` 函数。
* Focused tests：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 为 `7 passed`。
* CLI 验证：`python scripts/check_docs_governance.py` 输出 `real_ssd_handoff_checklist=pass`。

上一治理切片：

* Operator Guide / Checklist Order Consistency v1
* 目标：让 `docs/operator/OPERATOR_WORKFLOW_GUIDE.md` 的现场流程顺序与后端 `operator_checklist.stages[]` 顺序保持机器可验证一致。
* 边界：只增加 operator guide 的机器可读 stage order contract，并扩展 `scripts/check_docs_governance.py`；不改 Notebook runtime 行为、不写 case.db、不写 audit、不调用 MiniMax / LLM、不执行命令、不新增 workflow state。
* 检查项：从 `backend/app/services/notebook.py` 提取 `_checklist_stage(stage_id=...)` 顺序，从 operator guide 的 `traceusb:operator_checklist_order` 表提取 stage 顺序，并要求完全一致。
* TDD RED：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 首次因缺少 `operator_guide_checklist_order` 和解析函数失败，结果 `3 failed, 2 passed`。
* Focused tests：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 为 `5 passed`。
* CLI 验证：`python scripts/check_docs_governance.py` 输出 `operator_guide_checklist_order=pass`。

再上一治理切片：

* Documentation Consistency Check Script v1
* 目标：新增只读 `scripts/check_docs_governance.py`，在上下文压缩或 release-hardening 前检查核心治理文档是否仍保持一致。
* 边界：只读取 `AGENTS.md`、`docs/dev/CURRENT_STATE.md`、`docs/dev/ROADMAP.md` 和关键 `docs/design/*.md`；不读取案件数据、不写文件、不写 audit、不调用 MiniMax / LLM、不执行主机采集命令。
* 检查项：必读治理文档存在、`P1 feature-rich release-candidate` 阶段表述一致、真实 SSD / 跨主机 handoff evidence 缺口仍被保留、ROADMAP deferred 边界仍显式、禁止无条件写成真实 SSD 已验证 / release 已签名 / external cases_root 已实现 / 默认脱敏或命令限制已实现。
* TDD RED：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 首次因 `scripts/check_docs_governance.py` 缺失报 `FileNotFoundError`。
* Focused tests：`Push-Location backend; python -m pytest tests/test_docs_governance.py -q; Pop-Location` 为 `3 passed`。
* CLI 约定：`python scripts/check_docs_governance.py` 输出 `docs_governance_status=pass` 和各检查项状态；`--json` 输出完整 report。

上一产品切片：

* Operator Workflow Checklist v1
* 目标：在 Investigation Notebook 顶部新增 deterministic read-only checklist，按操作员端到端流程显示 `done / active / pending / manual_check` 阶段。
* 覆盖阶段：First-Run Readiness、Case Started、Evidence Intake、Analysis & Traceability、Task / Blocker Control、Customer Request / Blocker Recovery、AI Context / Command Review、Investigation Review、Final Report Draft、Archive / Handoff。
* 边界：不调用 MiniMax / LLM、不执行命令、不写 case.db、不写文件、不写 audit、不调用 readiness endpoint、不自动创建 Task、不自动恢复 blocker、不自动生成报告或归档、不把 advisory 写成 confirmed fact。
* Backend focused tests：`python -m pytest backend/tests/test_notebook.py backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys -q` 为 `7 passed, 1 warning`。
* Backend full tests：`Push-Location backend; python -m pytest -q; Pop-Location` 为 `604 passed, 1 warning`。
* Frontend UI-state：`npm run test:ui-state` 为 `101 passed`。
* Frontend build：`npm run build` 通过，仅有既有 Vite chunk-size warning。
* Release-level checkpoint：`logs/release_checkpoints/p1-operator-checklist/final-20260703T125808Z/20260703T132030Z/checkpoint.json`，`conclusion=release_candidate`。
* Embedded portable build：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/build-portable.txt`，exit code `0`。
* Embedded portable smoke：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/portable-smoke.txt`，exit code `0`；`notebook_operator_checklist_present=True`，`notebook_operator_checklist_has_manual_readiness=True`，`notebook_operator_checklist_has_evidence_intake=True`，`notebook_operator_checklist_advisory_not_confirmed=True`。
* Relocation smoke：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/relocation-smoke.txt`，`relocation_smoke_status=pass`，`relocation_source_path_residue_found=False`，`relocation_cleanup_completed=True`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T125808Z/TraceUSB-P0-20260703T125808Z.zip`，SHA256 `8ca01b451e1863d0111ef16c1f6483da184ae60fce07f8beb10288e479f86ec0`。
* Final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T125808Z/release_final_provenance.json` / `.md`，`final_checkpoint_conclusion=release_candidate`，`archive_sha256_matches_manifest=True`。
* Final provenance media verification：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/media-verification-final-provenance.txt`，`media_final_provenance_status=pass`，`media_health_status=200`。

再上一产品切片：

* Investigation Workflow Guidance v1
* 目标：在 Investigation Notebook 顶部提供 deterministic read-only guidance，回答当前 phase、下一步建议、blocker required inputs 和 advisory / not confirmed 边界。
* 边界：不调用 MiniMax / LLM、不执行命令、不写 case.db、不写文件、不写 audit、不自动创建 Task、不自动恢复 blocker、不把 advisory 写成 confirmed fact。
* Backend focused tests：`python -m pytest backend/tests/test_notebook.py backend/tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_notebook_keys -q` 为 `6 passed, 1 warning`。
* Backend notebook focused tests：`python -m pytest backend/tests/test_notebook.py -q` 为 `5 passed, 1 warning`。
* Frontend UI-state：`npm run test:ui-state` 为 `101 passed`。
* Frontend build：`npm run build` 通过，仅有既有 Vite chunk-size warning。
* Release-level checkpoint：`logs/release_checkpoints/p1-workflow-guidance/final-20260703T083800Z/20260703T090326+0000/checkpoint.json`，`conclusion=release_candidate`。
* Backend full tests：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/backend-pytest.txt`，`603 passed, 1 warning`。
* Embedded portable build：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/build-portable.txt`，exit code `0`。
* Embedded portable smoke：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/portable-smoke.txt`，exit code `0`；`notebook_workflow_guidance_present=True`，`notebook_workflow_guidance_has_next_action=True`，`notebook_workflow_guidance_advisory_not_confirmed=True`，`notebook_workflow_guidance_requires_explicit_action=True`，`notebook_no_side_effect_on_read=True`。
* Relocation smoke：`logs/release_checkpoints/p1-workflow-guidance/inputs-20260703T163800Z/relocation-smoke.txt`，`relocation_smoke_status=pass`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`，`relocation_cleanup_completed=True`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T083800Z/TraceUSB-P0-20260703T083800Z.zip`，SHA256 `13af441dfa430bf133446500bd43c831ab0c3e7f4c88f1bdcdaa90a7f57306cd`。
* Final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T083800Z/release_final_provenance.json` / `.md`，`final_checkpoint_conclusion=release_candidate`，`archive_sha256_matches_manifest=True`。
* Final provenance media verification：`logs/media-verification-workflow-guidance-provenance-20260703T083800Z.txt`，`media_final_provenance_status=pass`，`media_health_status=200`。

最近完成的 P1 切片：

* Release Handoff UX / First-Run Validation v1
* 目标：提供只读 `GET /api/system/readiness` 和 Settings 页 `First-Run Readiness` 面板，让操作员首次运行时检查 runtime、Package Manifest、路径、config hygiene、MiniMax configured bool-only 和 Admin status。
* 边界：不做 updater、signing、telemetry、release package generation、auto repair、external `cases_root` 或 secret display；不写 Audit / case.db / Graph / Task / Command / EvidenceRecord / confirmed fact；不调用 MiniMax；不执行命令。
* Runtime hygiene：launcher 以 Python `-B` 参数启动后端，portable smoke 在导入包内 launcher 前设置 `sys.dont_write_bytecode = True`，避免运行期 `__pycache__` / `.pyc` 污染 Package Manifest；no-bytecode 策略不通过环境变量泄漏给 Command Executor 子命令。
* Portable smoke：`logs/portable-smoke-readiness-20260703-final.txt`，`readiness_status=200`，`readiness_runtime_is_embedded=True`，`readiness_manifest_verified=True`，`readiness_no_key_leak=True`，`readiness_no_side_effect=True`，`manifest_unexpected_count=0`。

上一 P1 切片：

* Case Archive List / Download Management v1
* 目标：只读列出当前 Case Archive 历史，并提供 bounded `manifest.json` / `manifest.md` / ZIP download。
* 边界：不删除 archive；不一键 restore；不实现 external `cases_root`；不改变 Case Archive restore policy；不写 Audit / Graph / Task / Command / confirmed fact；不调用 MiniMax；不执行命令。
* Portable smoke：`logs/portable-smoke-case-archive-list-20260703-final-head.txt`，`case_archive_list_status=200`，`case_archive_list_has_entry=True`，`case_archive_list_zip_sha256_matches_export=True`，`case_archive_list_no_side_effect=True`，`case_archive_list_path_bounded=True`。

最新 release-level checkpoint：

* P1 Operator Workflow Checklist release checkpoint
* 目标：把 Operator Workflow Checklist v1 收敛进 full release 证据链。
* Final checkpoint：`logs/release_checkpoints/p1-operator-checklist/final-20260703T125808Z/20260703T132030Z/checkpoint.json`，`conclusion=release_candidate`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T125808Z/TraceUSB-P0-20260703T125808Z.zip`，SHA256 `8ca01b451e1863d0111ef16c1f6483da184ae60fce07f8beb10288e479f86ec0`。
* Media verification：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/media-verification.txt`，`media_verify_status=pass`。
* Final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T125808Z/release_final_provenance.json` / `.md`，`schema_version=traceusb.release_provenance.v1`，`final_checkpoint_conclusion=release_candidate`，`release_manifest_checkpoint_conclusion=incomplete_evidence`，`archive_sha256_matches_manifest=True`，`final_checkpoint_supersedes_manifest_checkpoint=True`。
* Final provenance media verification：`logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/media-verification-final-provenance.txt`，`media_final_provenance_status=pass`，`media_final_provenance_final_conclusion=release_candidate`，`media_health_status=200`，`media_settings_home_matches=True`。

上一 release-level checkpoint：

* P1 Workflow Guidance release checkpoint
* 目标：把 Investigation Workflow Guidance v1 收敛进 full release 证据链。
* Final checkpoint：`logs/release_checkpoints/p1-workflow-guidance/final-20260703T083800Z/20260703T090326+0000/checkpoint.json`，`conclusion=release_candidate`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T083800Z/TraceUSB-P0-20260703T083800Z.zip`，SHA256 `13af441dfa430bf133446500bd43c831ab0c3e7f4c88f1bdcdaa90a7f57306cd`。
* Media verification：`logs/media-verification-workflow-guidance-20260703T083800Z.txt`，`media_verify_status=pass`。
* Final provenance sidecar：`dist/releases/TraceUSB-P0-20260703T083800Z/release_final_provenance.json` / `.md`，`schema_version=traceusb.release_provenance.v1`，`final_checkpoint_conclusion=release_candidate`，`release_manifest_checkpoint_conclusion=incomplete_evidence`，`archive_sha256_matches_manifest=True`，`final_checkpoint_supersedes_manifest_checkpoint=True`。
* Final provenance media verification：`logs/media-verification-workflow-guidance-provenance-20260703T083800Z.txt`，`media_final_provenance_status=pass`，`media_final_provenance_final_conclusion=release_candidate`，`media_final_provenance_archive_sha256_matches=True`，`media_health_status=200`，`media_settings_home_matches=True`。

再上一 release-level checkpoint：

* P1 full release checkpoint
* Final checkpoint：`logs/release_checkpoints/p1-full-release/final-20260703T055510Z/20260703T055510Z/checkpoint.json`，`conclusion=release_candidate`。
* Release distribution：`dist/releases/TraceUSB-P0-20260703T055510Z/TraceUSB-P0-20260703T055510Z.zip`，SHA256 `8fca374fd57ff9aad908c5d812a3f75af9fdecd2a2d4b45aa730569d21627524`。
* Release media verifier final provenance check：`logs/media-verification-p1-full-provenance-20260703T063500Z.txt`，`media_final_provenance_status=pass`，`media_final_provenance_final_conclusion=release_candidate`，`media_final_provenance_archive_sha256_matches=True`，`media_health_status=200`，`media_settings_home_matches=True`。

更早 release-level 切片：

* Case Archive Export / Restore v1
* 目标：同版本完整案件工作区归档和恢复。
* 边界：restore only into current `TRACEUSB_HOME/cases`；目标 case 已存在时拒绝覆盖；不实现 cross-version migration、encryption、signature、automatic overwrite 或 automatic active-case selection。
* Release-level checkpoint：`logs/release_checkpoints/p1-case-archive-release/20260702T155645Z/checkpoint.json`，`conclusion=release_candidate`。
* Release distribution：`dist/releases/TraceUSB-P0-20260702T155337Z/TraceUSB-P0-20260702T155337Z.zip`，SHA256 `85275e77d772ff2b6f99333c4eb812f7dc67f95f3c3ee9468898c9f46a0154d6`。

## 5. 最近提交

最近相关提交：

```text
23ae97c feat(agent): add runtime windows event analyzer
4c69099 docs: record persistence analyzer checkpoint
2078736 feat(agent): add runtime persistence analyzer
560cd3d feat: project runtime events into investigation state
1a86952 feat: expose bounded command results to runtime
f05860e feat: bind runtime tools to traceusb cases
354db6a feat: translate codex responses for minimax
73ea4a9 build: produce minimal codex-derived runtime
fb7ceaf docs: pin and audit codex runtime source
d47afc9 docs: define codex-derived runtime spike
d6edd74 feat: add typed investigation planner tools
57d372d feat: add case snapshot and evidence gate
c436323 feat: persist investigation run state
f4aea8c docs: add ai investigation console implementation plan
7234917 docs: define agent-first console direction
2018060 test: add docs governance check
9c1395c feat: add checklist navigation hints
7942588 docs: record operator checklist release checkpoint
807fed1 feat: add operator workflow checklist
a234acd docs: record workflow guidance release checkpoint
300755f feat: add investigation workflow guidance
ad4ee3f release: verify final provenance on media
88df0c8 release: add final checkpoint provenance sidecar
89e9a41 docs: record latest p1 release checkpoint
a5b2418 docs: refresh roadmap and development state
cf492f7 docs: record first-run readiness verification
41b0e11 fix: prevent portable manifest bytecode drift
ac86185 test: cover first-run readiness in smoke
d8d2b75 feat: show first-run readiness
f0208ce feat: add first-run readiness api
c6456c4 docs: add first-run readiness implementation plan
a88253f docs: add first-run readiness design
6f2f81e docs: refresh case archive list verification
e7217ba fix: validate listed case archive ids
```

## 6. 最近验证证据

最新 exact 25-tool D: 维护机 full release-candidate：

```text
release_name=TraceUSB-P0-20260726-REALSSD-CANDIDATE
release_archive_sha256=d5ea168f71539c5f022f20bf07c1bd45be11ce3a87c6d2ca2f04fe7df07a768d
release_archive_size_bytes=158233566
focused Runtime/package/launcher=106 passed
backend full=1528 passed, 1 warning
frontend UI-state=108 passed
frontend build=pass
embedded portable rebuild/full smoke=pass
strict manifest=4947 / 0 missing / 0 mismatch / 0 unexpected
direct Agent Runtime smoke=pass
relocation_smoke_status=pass
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
final_checkpoint_conclusion=release_candidate
media_verify_status=pass
media_final_provenance_status=pass
```

权威证据根为
`logs/release_checkpoints/real-ssd-20260726-current/`；final checkpoint 为
`real-ssd-final/20260726T064855Z/checkpoint.json`，SHA256
`38c1c688bf7ed5390042f32049cf7444f96fae0348bb6cec09a8556aabbf29e5`；
`release_manifest.json` SHA256
`c3cc2c48adb77e9f8234c1659392632a87d9cde8724361798a3cb1cad2012379`；
`release_final_provenance.json` SHA256
`5cd6c7dbceb016582fb5451cf6e563dcdc39eb61a7ec32c7e4236e3fc44275ad`。

用户批准后已执行管理员`chkdsk F: /f`，F:从
`Warning / Full Repair Needed / Dirty`恢复为`Healthy / OK / NOT Dirty`。只创建
`F:\TraceUSB-P0-20260726-REALSSD-CANDIDATE`；8个release文件与D:逐哈希一致。
从F: archive到F:临时路径的fresh extraction、embedded runtime/backend、manifest、
health、home/cases-root和cleanup Gate两次通过；最终
`real-ssd-media-verification-final-provenance.txt` SHA256=
`f8ac8a1a6f251e5ce5a2933bd6ce7273f81709c380da453e7b87429c5fc4c01a`。
临时verify目录已清理，8765/8766无listener，F:最终仍Healthy/OK/NOT Dirty。

该证据把真实SSD同主机Gate升级为verified，但没有第二台Windows主机，不能声明
cross-host或完整Windows 10/11矩阵。首次GitHub发布仍为source-only，当前unsigned
ZIP不得公开。

最新 Spike Task 7 Sidecar Packaging / Real Launcher 核心 Gate：

```text
real launcher smoke: logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt
agent_runtime_smoke_status=pass
12/12 required markers=True
process_observation_complete=True
baseline/new launcher cold start=1508/2598 ms; delta=+1090 ms
baseline/new launcher peak WS=132530176/140656640 bytes; delta=+8126464 bytes
agent runtime probe peak WS=227229696 bytes; baseline=0
baseline/new portable directory tree=169168604/441574251 bytes; delta=+272405647 bytes
release_name=TraceUSB-Task7-AgentRuntime-20260717
release_archive_sha256=43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73
release_archive_size_bytes=157776637
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
release_cleanup_completed=True
checkpoint_conclusion=incomplete_evidence
fresh_extracted_manifest_entries=4871
fresh_extracted_manifest_missing/mismatch/unexpected=0/0/0
component_strict_verifier=pass
forbidden/mutable_non_keep/reparse=0/0/0
agent_exact_files=6
release_top_level_files/directories=6/0
release_secret_or_probe=False
```

Release 证据位于 `dist/releases/TraceUSB-Task7-AgentRuntime-20260717/`。ZIP sidecar 精确包含 source lock、runtime config、binary、component、LICENSE 和 NOTICE；mutable roots 仅有 `.keep`，未发现 auth/local.env/session/cache/codex-home/probe/build-tool state。最终 focused `156 passed`、backend full `1206 passed, 1 warning`，frontend build、PyInstaller、compileall、8 个 PowerShell parser、docs governance、diff 与 secret Gate 均通过。该证据只关闭 Task 7 packaging/launcher Gate；Task 8 的后续 GO 决策也不等于生产迁移。

最新 Spike Task 6 Claim Gate focused verification：

```powershell
python -m pytest backend/tests/test_investigation_claims.py -q
```

结果：

```text
Task 6 Claim focused tests: 39 passed
MCP Tool focused tests: 70 passed, 1 warning
Task 6 adjacency aggregate: 171 passed, 1 warning
legacy API/Coordinator/Report/Review/Traceability focused subset: 28 passed, 1 warning
build contract: 31 passed
backend full regression: 1182 passed, 1 warning
fresh pinned runtime probe: pass, 7 model requests / 3 durable Steps
fresh pinned runtime probe root: build/agent-runtime-probes/task6-claim-final-20260717T053536
formal /api/agent/chat migration: false
legacy Report/Graph Claim consumption: false
```

Focused tests 覆盖 valid confirmed、empty-Evidence downgrade、fake/cross-Case/tampered/unrecoverable/descendant-alias Evidence rejection、runtime/durable source alias 规范化、unknown/self/non-completed/cross-Run source rejection、source record/durable outcome mismatch、Service proposal/durable input binding、Runtime/Store/EvidenceGate canonical Home binding、Home A/B mixed-authority rejection、authority DB/path unavailable fail-closed、store-backed verifier caller-forgery rejection、detached projection mutation 隔离、accepted 后 Evidence/Audit mutation 的下一次验证 fail-closed、secret hygiene、强肯定 narrative 仍 advisory、verified durable adapter 和 Audit orphan `outcome_unknown`。Fresh runtime probe 额外实际执行 `case_status_read -> windows_command_execute -> claim_propose -> final narrative`；该证据仍不替代 Task 7 packaging、release checkpoint、live MiniMax 或生产 API migration。

最新 AI Investigation Console v1 focused verification：

```text
Push-Location backend
python -m pytest tests/test_agent_tools.py tests/test_agent_coordinator.py tests/test_api_agent.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_agent_chat_keys -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts/check_docs_governance.py
git diff --check
```

结果：

```text
backend agent focused tests: 14 passed, 1 warning
frontend ui-state: 104 passed
frontend build: pass, existing Vite chunk-size warning only
docs_governance_status=pass
git diff --check: pass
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

说明：本轮只做 focused verification 和 smoke source contract 更新，尚未运行新的 embedded portable smoke、relocation smoke、release package、release checkpoint 或真实 SSD / 跨主机 handoff verification。

最新 P1 Operator Workflow Checklist release checkpoint 验证：

```text
Push-Location backend
python -m pytest -q *> ..\logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\backend-pytest.txt
Pop-Location

Push-Location frontend
npm run test:ui-state *> ..\logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\frontend-ui.txt
npm run build *> ..\logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\frontend-build.txt
Pop-Location

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime *> logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\build-portable.txt
cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-OPCHK-SMOKE > logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\portable-smoke.txt 2>&1"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\smoke_relocation.ps1 -SourceHome dist\TraceUSB-portable -CaseId CASE-20260703-OPCHK-RELOC -OutputPath logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\relocation-smoke.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\package_release.ps1 -SourceHome dist\TraceUSB-portable -ReleaseName TraceUSB-P0-20260703T125808Z -CheckpointPath logs\release_checkpoints\p1-operator-checklist\pre-20260703T125808Z\20260703T125808Z\checkpoint.json -CaseId CASE-20260703-OPCHK-PKG *> logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\release-package.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 -ReleaseDir dist\releases\TraceUSB-P0-20260703T125808Z -Extract -ExtractRoot build\media-verification -OutputPath logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\media-verification.txt
python scripts\release_checkpoint.py ... --distribution-output logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\release-package.txt --media-verification-output logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\media-verification.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 -ReleaseDir dist\releases\TraceUSB-P0-20260703T125808Z -Extract -ExtractRoot build\media-verification -OutputPath logs\release_checkpoints\p1-operator-checklist\inputs-20260703T125808Z\media-verification-final-provenance.txt
```

结果：

```text
backend full tests: 604 passed, 1 warning
frontend ui-state: 101 passed
frontend build: pass, existing Vite chunk-size warning only
portable build: exit 0, embedded runtime required
portable smoke: exit 0
relocation smoke: relocation_smoke_status=pass
release package: release_package_status=pass, release_extract_smoke_status=pass
release_archive_sha256=8ca01b451e1863d0111ef16c1f6483da184ae60fce07f8beb10288e479f86ec0
media verification: media_verify_status=pass
final provenance media verification: media_final_provenance_status=pass
final checkpoint: release_candidate
notebook_operator_checklist_present=True
notebook_operator_checklist_has_manual_readiness=True
notebook_operator_checklist_has_evidence_intake=True
notebook_operator_checklist_advisory_not_confirmed=True
notebook_no_side_effect_on_read=True
```

上一 P1 full release checkpoint 验证：

```text
Push-Location backend
python -m pytest -q *> ..\logs\release_checkpoints\p1-full-release\inputs-20260703T055510Z\backend-pytest.txt
Pop-Location

Push-Location frontend
npm run test:ui-state *> ..\logs\release_checkpoints\p1-full-release\inputs-20260703T055510Z\frontend-ui.txt
npm run build *> ..\logs\release_checkpoints\p1-full-release\inputs-20260703T055510Z\frontend-build.txt
Pop-Location

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime *> logs\release_checkpoints\p1-full-release\inputs-20260703T055510Z\build-portable.txt
cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-P1-FULL-RCHK > logs\release_checkpoints\p1-full-release\inputs-20260703T055510Z\portable-smoke.txt 2>&1"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\smoke_relocation.ps1 -SourceHome dist\TraceUSB-portable -CaseId CASE-20260703-P1-FULL-RCHK *> logs\relocation-smoke-p1-full-20260703T055510Z.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\package_release.ps1 -SourceHome dist\TraceUSB-portable -ReleaseName TraceUSB-P0-20260703T055510Z -CheckpointPath logs\release_checkpoints\p1-full-release\20260703T055510Z\20260703T055510Z\checkpoint.json -CaseId CASE-20260703-P1-FULL-PKG *> logs\release-package-p1-full-20260703T055510Z.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 -ReleaseDir dist\releases\TraceUSB-P0-20260703T055510Z -Extract -ExtractRoot build\media-verification -OutputPath logs\media-verification-p1-full-20260703T055510Z.txt
python scripts\release_checkpoint.py ... --distribution-output logs\release-package-p1-full-20260703T055510Z.txt --media-verification-output logs\media-verification-p1-full-20260703T055510Z.txt
```

结果：

```text
backend full tests: 597 passed, 1 warning
frontend ui-state: 101 passed
frontend build: pass, existing Vite chunk-size warning only
portable build: exit 0, embedded runtime required
portable smoke: exit 0
relocation smoke: relocation_smoke_status=pass
release package: release_package_status=pass, release_extract_smoke_status=pass
release_archive_sha256=8fca374fd57ff9aad908c5d812a3f75af9fdecd2a2d4b45aa730569d21627524
media verification: media_verify_status=pass
final checkpoint: release_candidate
release checkpoint generator focused tests: 34 passed
readiness_status=200
readiness_runtime_is_embedded=True
readiness_manifest_verified=True
readiness_no_key_leak=True
case_archive_list_status=200
case_archive_list_no_side_effect=True
case_archive_list_path_bounded=True
```

Checkpoint generator hygiene：

* `scripts/release_checkpoint.py` 的 Known Gaps 已对齐当前 P1 语义：P1 offline Linux Quick Triage Analysis、sample-backed generic templates、header assist、deterministic mapping transforms 和 release manifest final-checkpoint provenance 不再被误写成整体 future。
* 仍标为 future 的是 true vendor-certified template governance、Linux live collector / SSH remote triage、release signing、publication-grade report branding 和 external `cases_root`。
* Release final provenance focused tests：`backend/tests/test_release_checkpoint.py` 为 `34 passed`；重新生成 final checkpoint 后写出 `release_final_provenance.json/md`，未改变 release archive SHA256 `8fca374fd57ff9aad908c5d812a3f75af9fdecd2a2d4b45aa730569d21627524`。
* Release media verifier provenance focused tests：`backend/tests/test_launcher.py` selected tests 为 `7 passed`；覆盖 valid sidecar pass、missing sidecar unknown、archive hash mismatch fail、non-release-candidate fail 和 script contract。

最近一次 Release Handoff UX / First-Run Validation v1 增量验证：

```text
python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys tests/test_smoke_portable_helpers.py::test_smoke_portable_disables_bytecode_before_importing_launcher tests/test_launcher.py::test_build_backend_env_does_not_leak_bytecode_policy_to_command_children -q
npm run test:ui-state
npm run build
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-READINESS-SMOKE > logs\portable-smoke-readiness-20260703-final.txt 2>&1"
```

结果：

```text
backend focused tests: 7 passed, 1 warning
frontend ui-state: 101 passed
frontend build: pass, existing Vite chunk-size warning only
portable build: exit 0, embedded runtime required
portable smoke: exit 0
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

上一 Case Archive release-level 收口验证：

```text
python -m pytest -q
npm run test:ui-state
npm run build
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260702-CARCH-RCHK
scripts\smoke_relocation.ps1 -SourceHome dist\TraceUSB-portable -CaseId CASE-20260702-CARCH-RCHK
scripts\package_release.ps1 -SourceHome dist\TraceUSB-portable -CheckpointPath logs\release_checkpoints\p1-case-archive-release\20260702T155337Z\checkpoint.json -CaseId CASE-20260702-CARCH-PKG2
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 -ReleaseDir dist\releases\TraceUSB-P0-20260702T155337Z -Extract -ExtractRoot build\media-verification -OutputPath logs\media-verification-case-archive-final-20260702T155337Z.txt
python scripts\release_checkpoint.py ... --distribution-output logs\release-package-case-archive-final-20260702T155337Z.txt --media-verification-output logs\media-verification-case-archive-final-20260702T155337Z.txt
```

结果：

```text
backend full tests: 584 passed, 1 warning
frontend ui-state: 97 passed
frontend build: pass, existing Vite chunk-size warning only
portable build: exit 0, embedded runtime required
portable smoke: exit 0
relocation smoke: relocation_smoke_status=pass
release package: release_package_status=pass, release_extract_smoke_status=pass
media verification: media_verify_status=pass
final checkpoint: release_candidate
```

更重的验证证据已记录在 `docs/design/22_P0_STATUS_MATRIX.md` 的 `Case Archive Export / Restore v1` 章节中，包括 backend full tests、embedded portable build、embedded portable smoke、relocation smoke、release distribution zip、media verification 和 final release checkpoint。

## 7. 当前工作方式约定

* 当前开发不依赖已卸载的 superpowers plugin；`docs/superpowers/` 只作为既有 spec/plan 归档路径继续使用。
* 主智能体按批准的 spec/plan 顺序执行，负责目标、约束、集成、最终验证、提交和状态文档更新。
* 只有存在真正独立、边界明确且可并行验证的任务时才使用内置子智能体；共享核心文件不得并行修改。
* 子智能体若被使用，只接收聚焦任务上下文，输出结论、改动文件、验证命令和风险点。
* 每个切片完成后更新 `docs/design/22_P0_STATUS_MATRIX.md` 或本文件，避免依赖聊天历史。
* 路线、优先级和 deferred 能力更新到 `docs/dev/ROADMAP.md`；已完成项必须引用真实证据，不用“应该可以”替代验证结果。

## 8. 下一步候选

### 2026-07-27 Server-authoritative Bounded Conversation Context v1

* 客户端请求只接受0–3个唯一`turn_id`；浏览器不能提交assistant narrative、
  Evidence refs、Artifact refs、path、hash或Case authority。
* Backend从current-Case durable terminal Run重新验证terminal artifact/path/hash；
  missing、active、cross-Case、duplicate与tamper全部fail closed。
* prior turns按oldest-to-newest进入真实Runtime input；terminal artifact仍只保存
  本轮原始message，bootstrap只保存schema/count/IDs/SHA256。
* prior narrative保持advisory，不是Evidence、Claim或confirmed fact。
* expanded focused=`67 passed, 1 warning`；四个互斥backend分组分别
  `415/415/415/414 passed`，合计完整collection `1659 passed`；UI-state=`113
  passed`、production build与deterministic pinned Runtime probe通过。
* 下一独立切片：`AI Investigation Console UX/UI v2`。先完成公开参考矩阵、用户
  场景、信息架构、关键状态、wireframe、design tokens和统一`zh-CN`/`en-US`
  catalog，再实施与真实浏览器视觉QA；默认中文，unknown/missing/corrupt locale
  必须确定性回退中文。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave A

* 新增typed `zh-CN | en-US` catalog与React provider；默认`zh-CN`，locale通过
  `traceusb.locale`持久化，missing/unknown/corrupt storage确定性回退中文。
* Ant Design locale、HTML `lang`、全局Shell、分组导航、current Case、
  Runtime/Evidence boundary与语言切换已统一。
* Console hero、pending summary、Agent-first边界、composer、history与empty state
  已双语化并完成产品级视觉重构。
* UI-state=`114 passed`；production build通过；中文`1366×768`与英文
  `1440×900`真实浏览器检查无水平溢出，英文刷新后仍保持。
* 本Wave没有修改Backend、Runtime、Tool、Evidence Gate、5A或portable边界；
  backend full、portable、SSD/Guest/physical cross-host未重跑。
* 下一独立切片为Wave B：重排Run stream、Turn inspector与Action rail，将Console
  全部action/error/empty/approval/confirmation/Tool Card文案迁入catalog，并完成
  Evidence/Confirmed/Advisory/Blocker/Approval/`outcome_unknown`完整视觉语义。
  Notebook、Evidence、Graph、Command、Report、Settings留到Wave C。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave B

* Console重排为Run stream主列与Turn inspector / Human decisions Action rail侧列；
  Approval、Confirmation、Attachment状态保持各自authority surface。
* Confirmed、Evidence、Advisory、Blocker、Approval与`outcome_unknown`建立独立
  视觉语义；`outcome_unknown`不与普通failure合并。
* Console action/error/empty/Modal/Runtime/Tool Card/Approval/Confirmation文案全部
  进入typed catalog；source contract禁止Console CJK用户可见硬编码。
* UI-state=`115 passed`、production build通过；中文`1366×768`与英文
  `1440×900`真实浏览器检查无水平溢出，英文刷新后保持，console error/warn=0。
* 本Wave未改Backend、Runtime、Tool、Evidence authority、5A或portable，也未重跑
  backend full、portable、SSD/Guest/physical cross-host。
* 下一独立切片为Wave C：按Notebook、Evidence、Graph、Command、Report、Settings
  顺序迁移catalog并做页面级loading/empty/error/overflow视觉回归；全产品双语尚未
  完成。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave C1

* Evidence Search、Graph、Report、Settings及`InvestigationGraph`已完成typed
  `zh-CN | en-US` catalog迁移；heading、action、toast、loading/empty/error、
  Traceability、Readiness、Audit export与Archive restore状态均已覆盖。
* 相关四个页面和Graph组件CJK用户可见硬编码计数为0；UI-state=`115 passed`，
  production build、docs governance与`git diff --check`通过。
* 中文/英文`1280×720`逐页browser QA无页面级水平溢出；截图位于
  `logs/release_checkpoints/ui-v2-wave-c1/`。development console仍有两个既有
  Ant Design warning，未宣称0 warning。
* 本小面未改Backend、Runtime、Tool、Evidence Gate、5A、Case路径或portable；
  backend full、portable、SSD/Guest/physical cross-host未重跑。
* 下一恢复点：继续Wave C的Notebook与Command，再扩展Dashboard、Import、NAT、
  Recommendations等剩余页面；当前仍不能声明Wave C或全产品双语完成。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave C2

* `InvestigationNotebook`、`CommandCenter`、`CommandOutput`与
  `ArtifactViewerDrawer`已完成typed `zh-CN | en-US` catalog迁移；Notebook与
  Command的heading、action、validation、toast、loading/empty/error、Workflow、
  Checklist、Evidence/Command inspector、commercial 5A exact retry、Quick Triage、
  Agent Loop、Context / Evidence Pack和Artifact读取状态均已覆盖。
* 上述四个source的CJK用户可见硬编码计数为0；UI-state=`116 passed`，
  production build通过，仅保留既有Vite chunk-size warning。
* 中文/英文`1280×720`Notebook与Command browser QA无页面级水平溢出；中文切回
  并刷新后保持。截图位于`logs/release_checkpoints/ui-v2-wave-c2/`；
  development console仍有两个既有Ant Design warning，未宣称0 warning。
* 本小面未改Backend、Runtime、Tool、Evidence/Audit authority、5A、Case路径或
  portable；backend full、portable、SSD/Guest/physical cross-host未重跑。
* 下一恢复点：继续Dashboard、Scenario Import、Evidence Import / Field Mapping、
  NAT Trace与Recommendations等剩余页面的catalog迁移和双语browser QA；不能提前
  声明全产品双语完成。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave C3

* Dashboard、NAT Trace与AI Recommendations完成typed catalog迁移；三个source的
  CJK用户可见硬编码计数为0。Recommendations默认Focus在未被用户修改时随locale
  切换，不覆盖自定义调查Focus。
* Browser QA发现并修复长页面侧栏active item误判：改为160px activation line与
  `requestAnimationFrame`节流scroll listener，点击页面后菜单最终高亮与目标section
  一致。
* UI-state=`117 passed`；production build通过，仅既有Vite chunk warning。中英文
  `1280×720`三页均满足`scrollWidth=1265 <= innerWidth=1280`；截图位于
  `logs/release_checkpoints/ui-v2-wave-c3/`。
* development console仍有未连接`useForm`与deprecated `InputNumber addonBefore`
  两个既有warning，未宣称0 warning。
* 本小面未改Backend、Runtime、Tool、Evidence/Task/Command authority、5A、Case
  路径或portable；backend full、portable、SSD/Guest/physical cross-host未重跑。
* 下一恢复点：迁移Scenario Import、Evidence Import / Field Mapping与Cloud
  Evidence Egress；全产品双语仍未完成。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave C4

* Scenario Import、Evidence Import / Field Mapping与Cloud Evidence Egress已完成
  typed `zh-CN | en-US` catalog迁移；Golden Verification、raw Evidence import、
  derived Mapping artifact与case-authorized Egress boundary均覆盖。
* 四个source与`frontend/src`其余非catalog `.ts/.tsx`的CJK用户可见硬编码检查为
  0；Cloud Evidence category label与日期格式随locale切换。
* UI-state=`118 passed`；production build通过，仅既有Vite chunk warning。中英文
  `1280×720`四个surface均满足`scrollWidth=1265 <= innerWidth=1280`；Egress
  同时验证sticky Action Rail内部滚动后的可见层。截图位于
  `logs/release_checkpoints/ui-v2-wave-c4/`。
* 中文切回并刷新后`lang=zh-CN`；development console仍有未连接`useForm`与
  deprecated `InputNumber addonBefore`两个既有warning，未宣称0 warning。
* 本小面未改Backend、Runtime、Tool、Evidence/Audit authority、Egress传输、5A、
  Case路径或portable；backend full、portable、SSD/Guest/physical cross-host未重跑。
* Wave C当前Frontend surface迁移完成；下一恢复点为Wave D accessibility、keyboard、
  contrast、reduced-motion、portfolio capture与公开素材许可证检查。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave D1

* Global Shell新增双语Skip link、命名primary navigation、唯一`main-content`、
  language switch group与高可见`:focus-visible`；section navigation把焦点交给
  目标section，并在reduced-motion preference下禁用显式smooth scroll。
* Console Run Stream从嵌套`main`修正为命名`section`，Browser DOM现为一个`main`
  和一个命名`nav`。
* UI-state=`119 passed`；production build通过，仅既有Vite chunk warning。中文
  `1366×768`与英文`1440×900`均无页面级水平溢出；section activation focus、
  bilingual accessible name和`lang=en-US`已验证。截图位于
  `logs/release_checkpoints/ui-v2-wave-d1/`。
* Browser自动化键盘事件注入未作为真实Tab序列证据；本状态不等同WCAG审计、
  screen-reader认证或完整accessibility conformance。
* 本小面未改Backend、Runtime、Tool、Evidence/Audit authority、5A、Case路径或
  portable；下一恢复点为Wave D2 contrast/responsive与状态面QA。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave D2

* deterministic contrast contract覆盖六组essential foreground/background pair，
  normal text阈值为`4.5:1`；sidebar group title从约`3.47:1`修至达标。
* Browser QA覆盖中文/英文`1366×768`error state与英文`1440×900`empty state；
  two-column/sticky Action Rail和页面级无水平溢出均通过。
* 发现并修复input-required validation的locale-staleness：错误状态改为current-locale
  render-time translation，中文/英文双向切换均不残留旧语言。
* UI-state=`120 passed`；production build通过，仅既有Vite chunk warning；
  development console仍有两个既有Ant Design warning。截图位于
  `logs/release_checkpoints/ui-v2-wave-d2/`。
* 本结果不是完整WCAG/axe/screen-reader audit；未改Backend、Runtime、Tool、
  Evidence/Audit authority、5A、Case路径或portable。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave D3

* 新建本地ignored Case `CASE-20260727-portfolio / Synthetic Lab`，从
  `multi-hop-trace-001`加载synthetic Evidence；网络标识只使用RFC 5737与RFC 1918。
* 生成5张tracked中英文JPEG：Console、Notebook、Evidence Search、Traceability与
  NAT Trace preview。人工像素检查未发现真实客户数据、Secret、个人绝对路径、外部
  品牌素材或非文档用途可路由公网地址。
* 捕获期间未调用云端LLM、未执行Command/高风险动作；NAT Trace只preview，未写
  Graph/Task。旧的绝对开发路径和非RFC文档公网地址草稿已删除。
* 新增`docs/assets/portfolio/manifest.json`、
  `docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md`、
  `scripts/check_portfolio_assets.py`和focused test；README增加代表性gallery。
* manifest如实记录actual raster为4张`1425×891`和1张`1440×900`，并保持
  `license_review_status=pending_wave_d4_manual_review`。
* 最终验证：asset validator=`pass`、focused pytest=`1 passed`、UI-state=`120
  passed`、production build=`pass`（仅既有Vite large-chunk warning）、
  docs governance=`pass`、`git diff --check`与17-path Secret/artifact hygiene=`pass`。
* 本切片未改Backend/Runtime/Tool/Evidence/Audit authority、5A或portable；不扩大为
  真实客户、physical cross-host、code signing、完整WCAG或repository visibility。
  D4工程复核状态见下一节。

### 2026-07-27 AI Investigation Console UX/UI v2 Wave D4

* fresh private Python resolver capture通过；sanitized review pack识别45个第三方
  Python component、157个npm component与5个tracked assets，blocker为0，status
  诚实保持`manual_review_required / NOT VISIBILITY-READY`。
* 45个exact Windows CPython 3.11 wheel的SHA256、top-level METADATA、
  license declaration与声明license files已核对，`missing_declaration=0`。
* npm license metadata为MIT 139、ISC 13、Apache-2.0 2、BSD-3-Clause 2、
  CC-BY-4.0 1；Ant Design/icons、React、Vite、React Flow/XYFlow与TypeScript direct
  package license file已核对，`caniuse-lite` attribution已写入Notices。
* Codex patch-only 3项source hash mapping全部match；release-only binary hash继续
  留在future Gate。root NOTICE与cargo-xwin/xwin MIT license已核对。
* 5张JPEG无EXIF；只含TraceUSB UI、synthetic fixture、MIT Ant Design icon与system
  font rendering，无external media/logo或font binary。
* `THIRD_PARTY_NOTICES.md`、Portfolio manifest、walkthrough和validator已更新；
  manifest状态为engineering review完成、human attestation pending。
* 本结果不是法律意见；Codex不以自己替代授权人填写private deterministic Manual
  Review Ledger。Open Source Readiness因此仍未通过，repository继续private。

### 2026-07-28 Clean Public History Builder v1

* 用户已批准strategy A：独立clean public history；现有private development
  history作为permanent private archive，不rewrite、不直接转public。
* `4698d23`隔离probe生成single root、source/probe tree exact match、clean
  worktree与0 remote；同一auditor从private
  `fail / 1 blocker / 94 manual / 73 warnings`变为clean probe
  `manual_review_required / 0 blockers / 6 manual / 72 warnings`。
* 新增`traceusb.clean_public_history.v1` builder：只复制冻结source tree/blob
  closure，不复制private commit/ref/history；验证entire target object-set exact
  equality、single root/ref、no remote/alternates/reflog/packed refs、clean status和
  fsck。
* source preflight拒绝dirty、mutable/short ref、replace/graft/shallow/partial/
  promisor/alternate、submodule/symlink/LFS；所有Git subprocess清理继承`GIT_*`并
  禁用global/system config、lazy fetch与replace。
* builder exact=`17 tests`，open-source/docs aggregate=`54 passed`，
  `py_compile`通过。existing auditor同时修复LFS signature
  self-match和numeric toolchain version self-match。
* source提交`416e069`后真实builder probe=`CPH-9b0a65495947`：
  candidate=`49ef04b`、tree=`8dd65af`、682 objects、object-set exact、single root、
  no remote；readiness=`0 blockers / 5 manual / 72 warnings`。
* fresh candidate backend=`1680 passed, 1 warning`；`npm ci`=157 packages；
  UI=`120 passed`；build/docs/portfolio/fsck/clean status均pass。source archive=685
  entries / 3,120,040 bytes / 0 forbidden，SHA256=
  `58c226d0306b34ed0563044d08839d5fa30b84e31af4e4e1445450f9dfc6a9c0`。
  private validation evidence SHA256=
  `56b6267c754a638030093ef72e9a96af3c060d3e51885b915ce857b79b03a2fa`。
* final `candidate_built`继续等待用户确认public Git name/email；human Ledger、
  GitHub remote/push/visibility和binary发布都未完成。

### 2026-07-28 AI Investigation Console UX/UI v2 Wave D5

* 真实development console复现并关闭unconnected `useForm`与deprecated
  `InputNumber addonBefore`两个既有Ant Design warning；fresh中文/英文Tab均
  `0 warn / 0 error`。
* Import四个Tab Pane在case同步前连接Form；Notebook两个`assume_year`改用
  accessible `Space.Compact`。中文/英文`1366×768`和中文刷新后`1440×900`
  均无页面级水平溢出。
* Vite使用真实vendor/application splitting且不设置`chunkSizeWarningLimit`；
  约`1,734.66 kB`单JS chunk变为8个chunk，最大`479,309 bytes`，build无
  large/circular/empty chunk warning。
* 新增`npm run check:bundle`作为500,000-byte hard Gate；source build与轻量
  portable copied assets均为8 chunks / max 479,309 bytes。production preview
  加载7个vendor modulepreload与application entry，console clean。
* UI-state=`123 passed`；focused docs/portfolio=`15 passed`；docs governance与
  portfolio validator通过。portable只执行`-SkipPyInstaller -SkipPythonRuntime`
  source-package build，不扩大为embedded/full smoke/release checkpoint。
* 本切片不改Backend、Runtime、Tool、Evidence/Audit authority、5A、Case路径或
  Open Source external Gate。

默认排序：

1. Spike Task 1–3：已完成 source audit、最小 runtime build 和 MiniMax protocol golden contract。
2. Spike Task 4：已完成 stable MCP Case binding、resource fail-closed、真实 pinned runtime probe 和全量回归。
3. Spike Task 5：Runtime event durable projection、分层 crash/replay evidence 与最终 Gate 已完成；不扩大解释为 live MiniMax 或真实 process-kill。
4. Spike Task 6：已完成实现、分层/full regression、fresh pinned runtime Claim probe、静态/secret Gate 和独立提交边界；不扩大解释为生产迁移。
5. Spike Task 7：versioned sidecar、静态 release、真实 packaged launcher、extract/relocation、12/12 marker 与最终回归 Gate 已完成，并按独立切片收口。
6. Spike Task 8：已完成，结论为 GO；权威 evidence freeze 为 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。
7. Production migration M5：已完成本机 portable/release reverification；M6 legacy cleanup 只在真实 field-validation window 达标且无 P0 defect 后执行。
8. Runtime staged attachment Import v1 与 Task lifecycle transition v1：实现及本机/live/portable Gates 已完成。
9. Evidence-backed Graph hypothesis commit v1：实现、authority/collision tests、UI refs、full、pinned/live/packaged 与 portable Gates 已完成。
10. Advisory Graph invalidation reconciliation v1：实现、sync/async callback、full backend、UI 与 embedded portable Gates 已完成。
11. Runtime staged attachment batch Import v1：实现、focused/full、pinned/live/packaged与embedded portable Gates已完成，切片已闭合。
12. Runtime conversational confirmation v1：实现、full backend、UI/static、pinned/live/packaged、embedded portable与source hash最终Gates均已完成。
13. Runtime Case Evidence Bundle Export v1：service/Registry/contracts/durable、focused/full/UI/static、pinned/live/packaged、embedded portable与strict source/hash Gates均已完成，切片已闭合。
14. Case Evidence Bundle History Inspector v1：service/API/UI/backend full、docs/static、clean portable/full smoke与strict source/hash Gates均已完成并已提交。
15. Commercial high-risk policy 5A：done as opt-in synthetic/package verified；设计、profile/classifier、独立 Action Approval V5 authority/API、中央 Command Gate、UI、Runtime/Direct exact retry、Audit/replay/recovery、synthetic process-kill与embedded portable Gate已完成。当前prototype默认行为不变；真实客户主机、authenticated operator/RBAC、code signing与tamper-resistant enforcement仍未验证。
16. Human-AI Investigation Reference Workflow：匿名 product-research abstraction 与动态调查不变量已形成 canonical design；真实复盘仍不是 TraceUSB Evidence。
17. Finding Semantics v1：已完成。兼容设计见 `docs/design/27_FINDING_SEMANTICS_V1.md`；focused `88 passed, 1 warning`、backend full `1409 passed, 1 warning`、UI-state `107 passed` 与 frontend build 通过。
18. Operator Field Action composition：已用现有 blocking Task + Request Pack + staged Evidence import + Evidence-gated resume 实现 `traceusb.field_action.v1`；不新增 Tool、表或第二套状态机。Request Pack 对 durable ToolCall/Audit authority fail closed，structured/tamper focused tests 与 aggregate `59 passed`，backend full `1413 passed, 1 warning` 已通过，frontend UI-state `107 passed`、build、clean portable rebuild/full smoke 与 strict manifest 已通过。
19. Runtime NAT Trace Analyze Tool v1：done；已实现 explicit Evidence scope、Evidence Gate preflight、bounded sanitized projection、exact replay、secret rejection 与 exact 19-tool/config/protocol contracts。Broader focused=`364 passed, 1 warning`、backend full=`1418 passed, 1 warning`、UI-state=`107 passed`、frontend build、clean portable rebuild/full smoke与strict manifest=`4917/0/0/0`均通过；portable smoke验证packaged Registry expected host、no raw rows与read-only。
20. Runtime Triage Correlation Analyze Tool v1：done；explicit Windows Evidence scope、canonical IPv4 query hints、no Command/Graph authority、bounded projection、tamper/source/secret fail-closed与durable exact replay已实现。Claude post-hoc review发现跨主机同PID可能误绑high confidence；已接受并用scoped-only strict hostname匹配修复，同时把跨Evidence重复process provenance保持ambiguous。Post-review focused=`261 passed, 1 warning`、backend full=`1427 passed, 1 warning`、frontend UI-state=`107 passed`与build通过；clean embedded portable full smoke与strict manifest=`4918/0/0/0`通过。
21. Case Archive Restore Windows long-path hardening：done；extended-length path只用于extract/verify/cleanup文件I/O，zip member规范化与containment仍fail closed。Case Archive focused=`25 passed, 1 warning`、backend full=`1428 passed, 1 warning`；原失败长Case ID clean portable full smoke与strict`4918/0/0/0`通过。
22. Human-AI Field Investigation Golden Scenario：done；12类Evidence/15 files、exact 10 ToolCalls、typed Triage no-match、typed NAT control match、四类Finding、durable第10步unresolved Claim、Review/brief Report边界和no-active-case-pollution均通过。Focused=`78 passed, 1 warning`，broader=`248 passed, 1 warning`，backend full=`1436 passed, 1 warning`，UI=`107 passed`，portable strict=`4935/0/0/0`。
23. GitHub Open Source Readiness v1：审计器、公开仓库表面、source CI、RFC 5737 migration、实际current/history/ref/dependency inventory已完成；private history自动Gate因reachable history中已知真实调查标识为`fail`。用户已批准独立clean public history strategy A，builder实现与probe正在收口；现有private history不得rewrite或直接转public。
24. Open Source Manual Review Ledger v1：已实现deterministic pending template、exact Finding attestation、stale/tamper fail-closed、accepted/resolved accounting和requires-remediation blocker；ledger本身必须保持ignored/private，不能压制自动history blocker。
25. Third-Party Review Evidence Pack v1：已实现private resolver capture sidecar、sanitized offline pack、Python/npm/provenance/asset inventory与single pack-id Ledger引用；许可证兼容性仍需真实人工复核。
26. Deterministic PCAP Analysis v1：done；
    `packet_capture` import不扫描binary IOC，`pcap_analyze`支持classic PCAP与
    PCAPNG、IP/CIDR/port/protocol filter、capture Coverage与0-hit
    truthfulness；parser focused=`21 passed`、backend full=`1497 passed, 1 warning`、
    frontend UI-state=`108 passed`、build/docs和clean embedded portable strict
    `4942/0/0/0`已通过。真实客户PCAP仍未验证。
27. Runtime Web Log Analyze Tool v1：done；
    exact 22 tools、explicit Web/Auth Evidence、auth-year、bounded Coverage、
    no-raw heuristic/correlation projection、secret/replay/no-side-effect focused
    tests已通过；backend full=`1505 passed, 1 warning`、frontend UI-state=`108 passed`、
    clean embedded portable rebuild/full smoke与strict manifest=`4943/0/0/0`均通过。
28. Runtime Linux Quick Triage Analyze Tool v1：done；
    exact 23 tools、explicit Linux/Auth Evidence、auth-year、shared bounded reader、
    no-raw heuristic/hypothesis projection、secret/replay/no-side-effect focused tests
    已通过；backend full=`1512 passed, 1 warning`、frontend UI-state=`108 passed`、
    clean embedded portable rebuild/full smoke与strict manifest=`4945/0/0/0`均通过。
29. Runtime Persistence Analyze Tool v1：done；exact 24 tools、explicit canonical Windows persistence Evidence、structured hints、shared bounded reader、no Graph/Command authority、bounded no-raw/no-full-task-location projection、secret/replay/no-side-effect均已验证。focused=`270 passed, 1 warning`、backend full=`1520 passed, 1 warning`、UI=`108 passed`、portable strict=`4946/0/0/0`。真实客户Evidence与real SSD/cross-host仍未验证。
30. Runtime Windows Event Analyze Tool v1：done；exact 25 tools、explicit JSON/CSV Event Evidence、strict Event ID hints、provider/channel-aware category、shared bounded reader、no raw/native-EVTX/derived-authority/command与secret/replay/no-side-effect均已验证。focused=`276 passed, 1 warning`、backend full=`1528 passed, 1 warning`、UI=`108 passed`、portable strict=`4947/0/0/0`。真实客户Event/EVTX与real SSD/cross-host仍未验证。
31. Customer-authorized MiniMax Evidence Egress v1：done；exact 26 tools、
    Schema V6、current-Case authorization/category/TTL/quota、opaque ToolOutcome、
    one-shot provider substitution、sent/outcome_unknown、secret/revoke/replay/Audit
    uncertainty、API/UI和packaged synthetic Gate均已验证。backend full=
    `1611 passed, 1 warning`、UI=`113 passed`、portable strict=`4953/0/0/0`。
    真实客户Evidence、live provider、认证身份/DLP/provider retention仍未验证。
32. Documentation / Governance hardening：持续维护本文件、`docs/dev/ROADMAP.md`、`docs/design/22_P0_STATUS_MATRIX.md` 和 operator docs。
33. 真实 SSD handoff evidence：F:真实USB SSD已完成修复、逐文件SHA256、
    同主机与Windows 10 VMware Guest两轮fresh extraction、embedded runtime/backend、
    manifest、home/cases-root与final provenance Gate，最终保持
    `Healthy / OK / NOT Dirty`。Windows 10 Guest结论为
    `virtual-host / cross-OS-instance verified`；第二台物理Windows主机仍缺，
    physical cross-host继续pending。Guest此前“异常关闭”已确认是Balanced plan默认
    1800秒AC standby触发ACPI S1 suspend，不是TraceUSB或VIX主动power-off；当前Guest和
    Packer template均已禁用自动sleep。
34. 2026-07-26用户确认：不同物理Windows主机的physical cross-host测试放到项目主体
    开发完成后的最终外部验收；用户以后有时间和可用电脑时再执行。该项继续
    `pending`但不再阻塞当前开发、source-only开源准备或求职作品集建设。
35. Runtime Final Report Export v1：source slice已完成。strict input、DOCX/PDF、
    verified Claim adapter、artifact hash/path、existing Audit、completed replay与
    `outcome_unknown`均已覆盖；exact 27 manifest、fresh pinned bridge、clean embedded
    portable report/egress/full smoke与strict`4955/0/0/0`均通过。下一恢复点是完成
    hygiene/static final check、更新进度文档并本地提交。
36. Runtime Evidence Timeline Read v1：done local/packaged synthetic。source
    implementation、exact 28 contracts、
    focused=`250 passed, 1 warning`、backend full=`1622 passed, 1 warning`、
    UI=`113 passed`、build、docs/static、source-home probe与fresh pinned Runtime
    已通过；clean embedded Timeline/report/egress probes、prototype full smoke与
    strict`4958/0/0/0`通过，Case/pyc/secret/listener cleanup均为0。下一恢复点是
    完成最终一致性复验并本地提交；不push。
37. Runtime Evidence Traceability Read v1：done local/packaged synthetic。
    Evidence-only authority、exact 29 contracts、focused=`291 passed, 1 warning`、
    backend full=`1627 passed, 1 warning`、UI=`113 passed`、build、docs/static、
    source-home probe与fresh pinned Runtime均通过；clean embedded
    Traceability/Timeline/report/egress probes、prototype full smoke与strict
    `4961/0/0/0`通过，Case/pyc/secret/listener cleanup均为0。下一恢复点是本地提交
    后继续评估主体产品闭环缺口；不push。
38. Agent Run History v1：done local/packaged synthetic。current-Case bounded
    read-only list、terminal authority mapper、invalid degraded、AI Console
    durable turn/active Run恢复、cross-Case hint rejection与History turns已实现；
    expanded focused=`137 passed,
    1 warning`、backend full=`1632 passed, 1 warning`、UI=`113 passed`、build、
    clean embedded portable full smoke与strict`4962/0/0/0`通过。exact Runtime
    Tool boundary仍为29；最终docs/static/clean rebuild复验已完成，下一步仅本地提交。
39. Runtime Native EVTX Parse Tool v1：done local/packaged Windows synthetic。
    `windows_evtx_parse`只接受一个current-Case
    `.evtx` Evidence ID与bounded max_events，复用fixed vetted `Get-WinEvent`
    converter，返回两个portable derived ArtifactRefs与两个existing Audit refs；
    completed replay不重复converter/Audit，unknown不自动重试。exact 30 contracts、
    focused=`259 passed, 1 warning`、backend full=`1638 passed, 1 warning`、
    UI=`113 passed`、build、fresh pinned Runtime和source-home real Windows durable
    probe均通过；clean embedded portable dedicated EVTX probe、四个既有packaged
    probes、full smoke与strict`4964/0/0/0`通过，Case/pyc/secret/listener卫生均为0。
    包含最终design文档的clean rebuild、dedicated reprobe、full smoke与strict
    hygiene复验已完成；下一恢复点仅为本地提交后选择下一独立切片，不push。
40. Runtime Tool Boundary Drift Guard v1：done。治理脚本以AST静态读取唯一literal
    Registry，不导入应用；README/MAIN/Agent Architecture/CURRENT_STATE/ROADMAP的
    exact count marker和Agent Architecture完整顺序均受fail-closed检查。focused
    docs=`13 passed`、docs+build contract=`45 passed`、backend full=`1644 passed,
    1 warning`、UI=`113 passed`与build通过。该切片无Runtime/domain side effect，
    未重跑portable，exact 30 tools / 10-step保持不变。
41. Runtime DNS Log Analyze Tool v1：done local/packaged synthetic。
    `dns_log`与exact第34个read-only `dns_log_analyze`已完成CSV/JSONL、canonical
    domain/IPv4 hint、Coverage、aggregate、NXDOMAIN、0-hit/no-absence、no-raw/
    no-verdict、Evidence Gate、tamper/cross-Case/wrong-source、replay与secret边界。
    focused=`277 passed, 1 warning`、backend full=`1734 passed, 1 warning`、
    UI=`125 passed`、build/bundle、clean embedded portable、Agent Runtime、7个既有
    packaged probes、portable full smoke与strict`4992/0/0/0`通过。真实客户DNS、
    vendor plain text、PCAP DNS dissector、DoH/DoT与live MiniMax消费未验证。
42. Offline Investigation Handoff v1：done local/packaged synthetic。
    operator-facing export/list/download/restore、固定7-member、开放快照、双语README、
    完整nested Case Archive、append-only History、download authority、same-version
    restore与409 reject-existing已完成；Console/Notebook/Settings双语产品路径通过
    浏览器QA。focused=`74 passed, 1 warning`、backend full=`1752 passed, 1 warning`、
    UI=`129 passed`、build/bundle、clean embedded portable、dedicated packaged probe、
    Agent Runtime smoke、portable full smoke与strict`4996/0/0/0`通过。exact Registry
    仍为34；真实physical cross-host、跨版本、加密/签名和真实客户Case未验证。
43. Runtime PCAP Protocol Analyze Tool v1：done local/source/packaged synthetic +
    Windows 10 virtual-host。exact第35个Tool、44-file locked Pack、54-field EK、
    bounded runner/pagination/Coverage、Readiness/双语UI、fresh-home zero-phantom、
    replay/secret/no-fact与Pack missing blocker均已完成。backend full=`1803 passed /
    3 skipped / 1 warning`、UI=`131 passed`、build/bundle、source-only full smoke、
    actual-engine packaged probe、8个existing packaged probes、Agent Runtime smoke、
    Windows 10 19045无Npcap与strict`5005/0/0/0`通过。最终portable无Pack binary；
    physical cross-host、真实客户PCAP和public binary仍未验证。
44. Runtime Windows Host Structured Collection v1：done local/source/packaged
    synthetic + Windows 10/11。exact第36个Tool、strict empty input、三类固定只读
    PowerShell、Action Policy `AUTO_COLLECT`、current-Case Run/Step/ToolCall authority、
    exact Command/Evidence/Audit链、canonical derived Evidence、partial/failed/
    `outcome_unknown`、completed adoption/replay、tamper/path/secret/no-fact边界均完成。
    focused aggregate=`348 passed / 1 warning`；backend full=`1832 passed /
    3 skipped / 1 warning`；UI=`132 passed`；build/bundle、Windows 11 real source
    collection、Windows 10 19045 virtual-host、dedicated packaged probe、8个existing
    packaged regressions、Agent Runtime、portable full smoke与strict`5009/0/0/0`
    通过。中英文`1366×768` Console视觉/console Gate通过。最终portable仅
    `cases/.keep`与`config/local.env.example`，无`.pyc`、`auth.json`、`local.env`
    或TShark Pack binary；8765/8766无listener。不同物理主机、真实客户主机、
    authenticated operator/RBAC、code signing与public Windows binary仍未验证。
45. Runtime Safe Archive Inventory v1：done local/source/packaged synthetic。
    exact第37个Tool、`archive_file` binary-safe import、ZIP/ZIP64 central-directory-only
    parser、same-handle Evidence integrity、member/name/central-directory/archive
    bounds、unsafe path、三类collision、encryption/unsupported/link/nested、
    extraction blocker、controlled failure、no-extraction/no-raw/no-fact和completed
    replay均完成。focused=`381 passed / 1 warning`；backend full=`1851 passed /
    3 skipped / 1 warning`；UI=`134 passed`；build/bundle、clean embedded、
    dedicated packaged probe、8个existing packaged regressions、Windows Host
    regression、Agent Runtime、portable full smoke与strict`5012/0/0/0`通过。中英文
    `1280×720`与`1440×900` Console/Import Browser QA无页面横向溢出、console
    warning/error为0；长Unicode path按边界换行。最终portable仅`cases/.keep`与
    `config/local.env.example`，无`.pyc`、`auth.json`、`local.env`或TShark binary。
    真实客户Archive、member内容扫描、其他archive格式、physical cross-host、
    authenticated operator/RBAC、code signing与public Windows binary仍未验证。
46. Runtime Windows Persistence Structured Collection v1：done Windows 11
    local/source/packaged；Windows 10 Guest新Tool实采pending。exact第38个Tool、
    strict空输入、Scheduled Tasks/Startup Commands/Run-RunOnce/WMI permanent
    subscriptions四个server-owned PowerShell 5.1 collector、四条Command/Command
    Evidence/Audit authority、最多五条canonical Evidence、5A `AUTO_COLLECT`、
    partial/failed/`outcome_unknown`、adoption/replay、tamper/fault/cancel、WMI
    analyzer和bounded no-raw/no-fact Console均已完成。changed-surface focused=`446 passed /
    1 warning`；backend full=`1894 passed / 3 skipped / 1 warning`；UI=`135 passed`；
    build/bundle、dedicated source/package probes、11个packaged regressions、Agent
    Runtime、portable full smoke与strict`5018/0/0/0`通过。中英文`1280×720`与
    `1440×900`completed/partial/failed Console和Import Browser QA无水平溢出，
    console warning/error为0。最终portable仅`cases/.keep`与
    `config/local.env.example`，无`.pyc`、`auth.json`、`local.env`、TShark binary
    或QA Case/provider residue。采集成功、空section、Run key/WMI subscription、
    parser/analyzer match或Coverage不构成主机安全、感染、恶意性或incident
    attribution。真实客户主机、physical cross-host、authenticated operator/RBAC、
    法律可采性、code signing与public Windows binary仍未验证。
47. Runtime Windows Authenticode Analyze v1：done Windows 11
    local/source/packaged。exact第39个Tool只
    消费current-Case `file_sample` Evidence ID，使用固定PowerShell 5.1 +
    WinVerifyTrust cache-only profile验证primary embedded signature；不执行样本、不
    检查catalog/revocation/reputation。signed/unsigned/mutated source probe、Job
    Object、script digest、Evidence前后完整性、completed replay不重跑WinTrust、
    tamper/wrong-source、secret/no-raw/no-path/no-fact和scratch cleanup通过。
    changed-surface focused=`463 passed / 1 existing warning`、UI=`136 passed`、
    frontend build通过；backend full=`1966 passed / 3 skipped / 1 existing warning`，
    clean package、dedicated packaged probe、12个existing regressions、Agent Runtime、
    portable full smoke、strict`5022/0/0/0`与zh-CN/en-US
    `1280×720`/`1440×900`Browser QA均通过。最终portable仅`cases/.keep`与
    `config/local.env.example`，无QA Case、runtime settings、`_rt`、bytecode、
    secret或listener。Windows 10 Guest、真实客户样本、catalog/revocation/timestamp/
    nested signature、physical cross-host、RBAC、code signing和public binary继续
    pending。
48. Runtime Image OCR Analyze v1：source/package/portable synthetic verified。
    exact第40个
    `image_ocr_analyze`只消费current-Case PNG/JPEG `image_file` Evidence ID，使用
    固定PowerShell 5.1 + Windows Media OCR，返回bounded text chunks、line/word
    region、recognizer language、Coverage与OCR-derived IOC candidate。Windows 11
    source/package synthetic PNG/JPEG、中文/英文、IPv4/domain、word rectangle、script
    digest、Evidence前后完整性、completed replay、tamper/wrong-source、secret/path/
    raw/no-fact和scratch/owned Case cleanup通过；changed-surface focused=`533 passed /
    1 existing warning`、backend full=`2047 passed / 3 skipped / 1 existing warning`、
    UI=`137 passed`、build、dedicated packaged OCR、13个existing Runtime probes、
    Investigation Handoff、Agent Runtime、portable full smoke、strict`5026/0/0/0`与
    双语双视口Browser QA均通过。Browser QA发现并修复`decode_failed`错误复用
    language-pack提示的问题；最终portable卫生与listener cleanup通过。Windows 10
    Guest、真实客户截图、handwriting、table/layout reconstruction、physical
    cross-host、RBAC/code signing/public binary未验证。
49. Runtime Registry Hive Analyze v1：source/package/portable release-hardening
    verified。exact第41个`registry_hive_analyze`只消费current-Case
    primary `registry_hive` Evidence ID与1–8个exact logical key path，使用固定
    Apache-2.0
    `python-registry@e649a288b8c62e341eee4a6b95a1337a41c1c163`
    exact source closure，在`python -I -S`与Windows Job Object中运行；返回bounded
    REGF/header/recovery、key/value、binary length/SHA256、Coverage与Registry-string
    IOC candidate。Windows 11 source/package OS-owned `NTUSER.DAT` actual-engine、
    Evidence/Pack/helper integrity、replay/tamper/resource/no-fact、15个existing
    packaged Runtime probes、Agent Runtime、IOC-to-Conclusion Golden与双语双视口
    completed/missing/dirty/blocked/failed/truncated Browser QA已通过。changed-surface=
    `341 passed / 1 warning`、backend full=`2077 passed / 3 skipped / 1 warning`、
    UI=`138 passed`、build/bundle、final clean source-only portable full smoke、
    strict`5034/0/0/0`、hygiene/listener cleanup通过。Windows 10 Guest、真实客户Hive、
    `.LOG1/.LOG2` recovery、physical cross-host、RBAC/code signing/public binary未验证。
50. Runtime YARA-X Scan v1：source/package/portable release-hardening verified。
    exact第42个
    `yara_x_scan`只消费distinct current-Case `file_sample`与`yara_ruleset` Evidence
    ID；固定YARA-X v1.19.0 Engine Pack与strict Ruleset Pack，禁止include/未批准
    module，server-owned CLI/Job/resource/output返回bounded rule/meta/tag/string
    anchors与Coverage。YARA/Readiness/Import/Console focused=`138 passed / 1 warning`，
    Runtime/MCP/projector/helper aggregate=`395 passed / 1 warning`，UI=`139 passed`、
    build/bundle、source/package actual-engine hit/no-hit、15个既有packaged Runtime
    probes、Agent Runtime、IOC-to-Conclusion Golden、portable full smoke与strict
    `5044/0/0/0`通过；fresh backend full=`2163 passed / 3 skipped / 1 warning`。
    `zh-CN` 1280×720与`en-US` 1440×900已实看hit/no-hit、integrity/invalid/compiler/
    missing-Pack、timeout/memory/output与long-text状态，YARA卡无横向溢出且console
    warning/error为0。最终source-only portable仅保留`cases/.keep`与
    `config/local.env.example`，无prepared Pack、QA Case、secret、bytecode或listener。
    Windows 10 Guest、真实客户样本/Ruleset、ruleset来源真实性/质量/license
    compatibility、physical cross-host、RBAC/code signing/public binary未验证。
51. First-Run Case Bootstrap & Authorization Scope v1：done local/source/packaged
    synthetic。设计见 `docs/design/64_FIRST_RUN_CASE_BOOTSTRAP_V1.md`。Backend strict
    `POST /api/cases` create-only、`GET/POST /api/cases/{case_id}/bootstrap` durable
    authority、server Action Policy snapshot、exact replay与Audit mirror repair均完成；
    focused Case/bootstrap + settings=`23 passed / 1 warning`，backend full=`2175
    passed / 3 skipped / 1 warning`。Frontend双语 First-Run Experience、Continue/Create/
    Demo/Restore、bootstrap fail-closed、bootstrap前Evidence入口、完成后AI Console
    objective prefill与CaseContext同值幂等均完成；UI-state=`140 passed`、build/bundle、
    clean embedded portable smoke、strict`5046/0/0/0`和双语`1280×720`/`1440×900`
    Browser QA（console warning/error=`0/0`、无横向溢出）通过。该切片不新增Runtime
    Tool、MiniMax调用或命令执行；真实客户、physical cross-host、code signing与public
    binary仍未验证。

52. Bootstrap Investigation Objective Recovery v1：done local/source verified。AI Console
    在History加载完成后只在没有active/terminal Run、composer为空且无用户输入时从当前
    Case durable bootstrap authority恢复`investigation_objective`；History error、已有Run、
    Case切换和用户输入均fail closed，不自动发送或创建Run。UI-state=`141 passed`、
    TypeScript/Vite build与bundle Gate通过；该切片不改Backend、Runtime Tool、Evidence、
    Audit或MiniMax调用。

53. AI Investigation Mission Control Read Projection v1：done local/source/packaged
    synthetic verified。新增Case-bound deterministic `traceusb.mission_control.v1`
    read projection与`GET /api/cases/{case_id}/mission`，Notebook同步返回同一snapshot；
    projection只读取bootstrap authority、Run History、Case Status、Graph verified Claim、
    Confirmation/Action Approval、Report/Archive Audit，不创建第二套Mission authority。
    Console在composer前展示objective、phase/status、Evidence/Claim/Task/Command/Run/
    blocker coverage、authority warnings和advisory next action；跨Case stale response、
    zero-Evidence phase与operator action required均有回归覆盖。Mission focused=`5 passed /
    1 warning`；Case/Notebook/packaging adjacent=`42 passed / 1 warning`；frontend UI-state=
    `142 passed`；TypeScript/Vite build与bundle Gate通过，最大 chunk=`498237` bytes；clean
    embedded portable smoke=`5048/0/0/0`，Mission contract、Notebook/Mission projection一致性
    和read-only side-effect均为`True`；最终package Browser QA覆盖zh-CN `1280×720`与en-US
    `1440×900` First-Run/Create/bootstrap/Mission header，页面无横向溢出，console warning/
    error=`0/0`。该切片不新增Runtime Tool、不调用MiniMax、不执行Command、不写Mission领域
    状态；Windows 10 Guest、真实客户、physical cross-host、code signing与public binary仍未验证。

54. Mission Control final release-hardening closeout（2026-08-01）：clean embedded
    `build_portable.ps1 -Clean -RequireEmbeddedRuntime`通过；`smoke_portable.py`完整回归
    通过，manifest=`5048/0/0/0`，Mission endpoint contract、Notebook/Mission一致性与
    read-only side-effect均通过，smoke Case、runtime settings、`.pyc`和8765/8766 listener
    均已清理。校正 Windows PowerShell 非UTF-8子进程输出后，backend full=`2181 passed /
    3 skipped / 1 warning`；frontend UI-state=`142 passed`，TypeScript/Vite build通过，
    最大 chunk=`498237` bytes。最终 packaged Browser QA 在 zh-CN `1280×720` 与 en-US
    `1440×900` 覆盖 First-Run/Create/bootstrap/Mission objective、phase/status、coverage、
    Operator action required；无横向溢出且 browser warning/error=`0/0`。本次未调用
    MiniMax-M3/live provider。`audit_open_source_readiness.py`仍为预期 fail（已知真实调查
    标识 `OSR-0109`，104 项人工复核未完成），仓库保持 private、source-only边界不变。

暂不立即推进：

* 单独为 `Operator Checklist Navigation Hints v1` 重跑 release-level checkpoint。建议攒 2-3 个 focused verified 小切片后统一 checkpoint，避免 checkpoint 噪声大于价值。
* `Checklist Stage 状态持久化`。当前 `operator_checklist` 是 read-only / no-side-effect surface；持久化会引入写状态和 workflow state semantics，需要后续单独确认。
* 把 `b4a09fd` Task 6 snapshot 直接合入生产主线。只有 Spike No-Go 后才恢复该路线并先修正已知 Audit/finalization 问题。

继续明确暂不推进的边界：

* external `cases_root`
* archive encryption / signing
* cross-version archive migration
* automatic overwrite restore
* automatic active-case switch after restore

## 9. 恢复检查清单

上下文压缩后继续开发前，先运行：

```powershell
git status --short
git branch --show-current
python scripts/check_docs_governance.py
rg -n "Release Handoff UX / First-Run Validation v1|readiness_status|readiness_no_key_leak|Case Archive Export / Restore v1|checkpoint release_candidate|release_candidate|TRACEUSB_HOME/cases|external cases_root|ROADMAP" docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md docs/dev/ROADMAP.md AGENTS.md
```

如果要继续实现新切片，再读取对应设计文档、写 spec / plan，并按计划推进。

55. Agent production migration design baseline / Mission Run reference slice（2026-08-01）：
    在不调用MiniMax-M3的前提下完成Codex初步架构/UX方案与一次Claude事后审查；最终采纳
    read-first、single-writer、no-second-loop，并拒绝Mission复制Runtime terminal/result
    authority。新增`docs/dev/AGENT_PRODUCTION_MIGRATION_PLAN.md`，把cancel/recovery延期到
    Phase C，现有`reports.py`已消费store-backed verified Claim adapter这一事实覆盖了
    Claude的过时建议。Mission `run_summary.latest_run_ref`现在只返回durable
    `run_id/status/updated_at/poll_url/authority=runtime_run_endpoint`，Console提供双语
    “查看Run工作台”入口并复用现有get/poll/generation guard；不新增Tool、表、Audit或
    side effect。Mission backend focused=`5 passed / 1 warning`，Agent Run/Chat邻接=`51
    passed / 1 warning`，frontend UI-state=`142 passed`，TypeScript/Vite build与bundle
    Gate通过（最大chunk=`498237` bytes）。本轮正确 embedded Python source 的 clean
    portable build/smoke、strict manifest=`5048/0/0/0`、backend full=`2181 passed / 3
    skipped / 1 warning`、docs governance、compileall与diff check均已通过；未调用M3。
    一次额外的完整上下文 Claude 战略审查请求因脚本 exit code 1 且无 stdout/stderr
    快速失败，未产生可采纳意见，不能伪造审查结论。live MiniMax、真实kill、Windows 10
    Guest、physical cross-host、code signing/public binary继续pending。

56. Mission Run reference UX follow-up（2026-08-01）：Console 最新 Run 引用现在使用
    `zh-CN`/`en-US` catalog 渲染 Runtime status，按当前 locale 格式化 `updated_at`，并在
    tooltip 保留 raw ISO；非法时间回退原文。UI-state=`142 passed`、TypeScript/Vite build
    与 bundle Gate通过；不改变 API、Tool、Mission state 或 side effect。


57. Case Findings Read Projection / Console Dossier v1（2026-08-01）：done local/source verified。新增 `backend/app/services/case_findings.py`、`GET /api/cases/{case_id}/findings` 与 `docs/design/66_CASE_FINDINGS_READ_PROJECTION_V1.md`；仅读取 current-Case verified Claim authority，支持 semantic confirmed 与 Evidence-backed hypothesis advisory，tamper/cross-Case/no-fact/read-only side-effect 有回归。Mission `verified_claim_count` 改为直接来自 verified Claim authority，与 Findings confirmed count 对齐。Console 新增双语 Findings 案卷面板、category/disposition、Evidence refs 可打开 Artifact Viewer、empty/loading/degraded 状态。Focused=`10 passed / 1 warning`，frontend UI-state=`143 passed`，Vite/build/bundle=`498237` 通过；exact Registry 未增加。

58. Case Findings closeout（2026-08-02）：上述初始实现已完成 packaged/release-hardening
    收口。Clean embedded build exit=`0`，portable full smoke exit=`0`（分别见
    `logs/progress/portable-closeout-build-20260802.txt` 与
    `logs/progress/portable-closeout-smoke-20260802.txt`）；Findings endpoint/schema/
    current-Case/read-only、Mission/Notebook projection consistency 与 no-side-effect
    全部通过。Strict manifest=`5050/0/0/0`，负向 `.pyc` fixture 正确拒绝并清理；正式
    `TraceUSB.exe` 两轮启动/停止与 `/`、`/api/health`、`/api/settings`、`/api/system/readiness`、
    `/api/cases` 200 均通过，backend command 含 `python -B -m uvicorn`，停止后 listener /
    packaged `.pyc` 为 0（`logs/progress/launcher-round1-20260802.txt`、
    `logs/progress/launcher-round2-20260802.txt`）。Fresh adjacent backend=`139 passed /
    1 warning`，full=`2187 passed / 3 skipped / 1 warning`，frontend UI-state=`145 passed`，
    build 最大 chunk=`498237`；`zh-CN`/`en-US`、`1280x720`/`390x844` Browser QA 无横向
    溢出且 console warning/error=`0/0`。本轮不调用 MiniMax、不新增 Tool、不改变外部发布
    状态；真实 SSD / physical cross-host、Windows 10 Guest 新 Tool、live provider、code
    signing/public binary、authenticated operator/RBAC 与 Findings 大 Case 性能上限仍是
    deferred 或独立 Gate。下一恢复入口：独立 Report/Graph verified Claim downstream
    closure 与 handoff 三态/接力就绪度，不新增第43个 Runtime Tool。

59. Report/Graph/Handoff authority closure（2026-08-02，done）：新增统一
    `traceusb.verified_claim_authority.v1` identity summary；Report、Review、Findings、
    Graph 与 Handoff 复用 current-Case verified Claim authority。只读 Graph projection 对
    stale/tampered Claim node/edge fail closed，generic Graph 保留；Handoff snapshot v2
    冻结 advisory Finding refs，list v2 增加 `continuation_readiness` 三态并在列表阶段
    复核外层 ZIP、嵌套 Case Archive 与 snapshot identity/SHA256。focused backend=`77
    passed / 1 warning`、full backend=`2199 passed / 3 skipped / 1 warning`、frontend
    UI-state=`145 passed`、Vite/build/bundle、portable smoke、handoff probe、strict
    manifest、docs governance 与 Sol 最终验收均通过。真实物理机 cross-host 继续仅作为
    用户产品完成后的外部自测，不作为本切片或当前开发完成条件。

60. Runtime Operator Cancel & Recovery v1（2026-08-03，done local/source/packaged synthetic）：
    `POST /api/agent/runs/{run_id}/cancel` 已形成 single-writer、operator Audit、cooperative
    `cancel_turn`、safe `cancelled` terminal Artifact 与 `interrupted/outcome_unknown`
    recovery 语义。取消 duplicate 在 `BEGIN IMMEDIATE` 锁内 exact-adopt，terminal race、
    mirror conflict、stale owner、callback false/异常、unknown category、Step/Call/Run/
    Thread/Turn/Tool identity mismatch、missing latest child 和 malformed/wrong-type
    durable JSON 均 fail closed，不自动 replay/retry；取消 Audit refs 在 result/projection/
    Artifact 中 bounded 且优先保留。Console 已提供 zh-CN/en-US Confirm Cancel、cancelling、
    interrupted/outcome_unknown、completed-race 与 unavailable 状态说明，明确不表示主机
    停止、命令回滚或安全。
    证据：cancellation focused=`26 passed / 1 warning`；受影响邻接=`180 passed / 1 warning`；
    packaging/launcher/toolpack 串行=`94 passed`；frontend UI-state=`146 passed`、Vite/build、
    compileall、docs governance、git diff check、clean embedded portable build/smoke、真实
    cancellation probe、strict manifest 与 relocation smoke 均通过；同一 Sol 子代理最终只读
    验收=`PASS`。并行 full-shard 中若干 packaging/toolpack 失败来自共享构建/脚本 fixture，
    已由串行回归复核，不作为产品失败证据。
    本切片保持 exact 42-tool、固定 `TRACEUSB_HOME/cases`、Evidence ID Gate、single-writer
    与 Full-Access Prototype；不代表 live MiniMax、真实客户主机、Windows 10 外部主机、
    真实 SSD/physical cross-host、authenticated operator/RBAC、code signing 或 public
    binary 已完成。

61. Open Source Readiness v1 historical local probe（2026-08-03，superseded by the
    current refresh at the top）：以 clean detached worktree 的
    `bf1e45d2ff382926d0644e85bdc9171dbc458d96` 运行 private full-history auditor，结果为
    `fail / 1 blocker / 103 manual / 84 warnings`；blocker 仍是 private reachable history
    中已知禁止公开的历史调查标识，不能手工降级。证据为
    `build/open-source-readiness/current-head.json` 与 `.md`。
    同一冻结 source commit 的 clean-history builder probe=`CPH-b8d9819eba88`，状态
    `probe_built`，candidate=`a6f54ea390349afcd2ac243d62cce0b9c9ac95ba`；tree/ls-tree/
    object-set exact、single root、1 ref、0 remote、strict fsck 均通过；candidate readiness=
    `manual_review_required / 0 blocker / 13 manual / 83 warnings`。证据目录为
    `build/open-source-readiness/clean-history-probe-bf1e45d-v1/`。
    在 probe candidate 上重新 capture Python resolver=`TPPY-0149240f71ef`（46 entries），
    生成 sanitized third-party pack=`TPRP-645a8173ac2d`，状态
    `manual_review_required / 0 blocker / 7 manual`，Python=45、npm=157、npm missing
    integrity=137、Python missing license metadata=22、tracked assets=5；raw capture 仍只在
    ignored/private 路径。source-only archive=813 entries、3,897,267 bytes、0 forbidden，
    SHA256=`47aee2a62d89d02df7b80faed0158b6dd45d114a9d110255e698236f3a3efba7`；docs governance
    与 portfolio validator 均 pass。该结果只支持 local/source-only probe，不等于 final
    candidate、human Ledger、GitHub CI、visibility、code signing 或 binary release；不 push、
    不改 visibility、不发布 binary。

62. Agent Evidence-backed Conclusion Contract v1（2026-08-03，当前 cycle，local/source/
    packaged synthetic）：复用既有 IOC-to-Conclusion 7-step Runtime replay，新增跨表面
    verifier 与 deterministic negative fixtures；不新增第43个 Tool、LLM、Command、DB
    schema 或第二套 authority。Console Agent Chat、Findings、Review、Report、Dossier、
    Handoff snapshot/list/download 均复核同一 Claim authority 的 Claim/Evidence/
    source ToolCall/Audit refs、current-Case provenance、advisory-only、Handoff readiness
    三态、read-only side-effects、secret/path/raw boundary。nested schema=
    `traceusb.agent_evidence_backed_conclusion_contract.v1`，synthetic probe=`pass`，
    exact Runtime Registry=`42`，7 domain calls，15 checks 全 true；8 focused tests、
    compileall、docs governance、diff check 通过；6 个负向 fixture（missing Evidence、
    stale/tampered Claim、cross-Case、outcome_unknown、advisory、secret payload）均
    rejected/not-confirmed。Chat 既有 terminal artifact 的 abs_path 仅在 Chat surface
    保留既有 API 契约，path/raw 检查作用于下游 bounded surfaces；不宣称 live MiniMax、
    真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或 public
    binary。当前待同一 Sol 最终只读验收后本地提交；不执行 remote/push/visibility。

63. Review Consumer Projection v1（2026-08-03，done local/source/packaged synthetic）：
    保留 `traceusb.investigation_review.v1` producer/API 及 `artifact_refs[*].abs_path` 内部
    契约，新增纯函数 `traceusb.investigation_review_consumer.v1` bounded projection。
    Projection 只输出 current-Case `rel_path/category/size/sha256/evidence_ids`、bounded
    summary、verified Claim authority identity 和全只读 side effects；不输出 abs_path、
    raw/stdout/stderr/content/body/payload、secret 或 traversal。Runtime probe 已接入
    projection 生成、nested artifact existence/size/SHA256/Evidence revalidation，以及
    raw field、secret、cross-Case、cross-Case Evidence、traversal、missing artifact、
    tampered hash 七类 disposable negative fixtures。保持 exact Runtime Registry=`42`、
    Evidence ID Gate、single-writer、既有 Review API 与无新 Tool/LLM/Command/DB schema。
    当前源码 focused=`18 passed / 1 warning`、邻接集=`109 passed / 1 warning`、compileall、
    docs governance、diff check、pinned packaged IOC probe=`status=pass`（7 domain calls、
    exact42、18 checks、7 consumer negative fixtures）、fresh strict manifest=`5059/0/0/0`、
    portable smoke=`exit 0`，Agent Runtime 第二次独立 rerun=`status=pass`，同一 Sol 最终
    验收=`PASS`，已允许本地 closeout commit。advisory artifact 中无法证明为 current-Case
    durable Evidence 的文本提取 ID 按设计丢弃而不升级为事实；相关大测试集 480 passed 后
    300 秒超时，保留为 `incomplete/timeout`，不宣称 full backend pass。未扩大为 live
    MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或
    public binary。

64. Review-to-Delivery Trust UX v1（2026-08-04，done local/source/packaged synthetic）：在不改动
    Review producer、Consumer API、Claim authority、Dossier schema 或 exact 42-tool Registry 的
    前提下，新增 `ReviewDeliveryTrustPanel` 并接入 AI Investigation Console。Frontend 复用
    `GET /api/cases/{case_id}/reports/review/consumer`，状态机固定为 loading / verified /
    not_found / conflict / error / stale；Case generation guard 防止旧 Case 响应覆盖新 Case，
    刷新失败不会继续显示绿色 verified，409 不降级为 404。Review 生成成功后通过一次性事件
    刷新，不接入 Runtime polling；展示 bounded review_id、summary、relative artifact metadata、
    Evidence refs、`advisory=true` / `confirmed_fact=false` 与人工复核边界，不显示 abs_path、
    raw、stdout/stderr 或 secret。
    证据：Review Consumer focused=`31 passed / 1 warning`；adjacent backend=`116 passed /
    1 warning`；frontend UI-state=`148 passed`；TypeScript/Vite build、bundle（最大 chunk=
    `498237` bytes）、`python -B -m compileall -q backend scripts`、docs governance、`git diff --check`
    均通过。Fresh package `dist/TraceUSB-review-to-delivery-trust-v1-final-clean` portable smoke=`exit 0`、
    Agent Runtime smoke=`pass`，两次 smoke 前后 strict manifest 均为 `5061/0/0/0`。Browser QA
    实测 valid / not-found / conflict 三态，中文默认与英文文案均通过，当前 Browser surface 报告
    CSS viewport=`1265x720`（容器请求 `1280x720`），`scrollWidth=clientWidth` 且 console logs=`0`；
    1440x900 与 390x844 未在本轮 Browser surface 中重新建立，既有历史双视口证据不冒充本轮新证据。
    Backend full fresh run 在 600 秒达到约 44% 后超时，无失败摘要，按治理记为 `incomplete/timeout`，
    不宣称 full backend pass。未调用 live MiniMax，不执行 remote/push/visibility/binary 发布、真实
    客户、Windows 10 外部主机、真实 SSD 或 physical cross-host；同一 Sol 最终只读 acceptance=
    `PASS`，无必须修复项，允许本地 closeout。


65. Evidence-linked Response Guidance v1（2026-08-03，done local/source/packaged synthetic）：
    新增 deterministic `traceusb.response_guidance.v1` current-Case read projection 与
    `GET /api/cases/{case_id}/response-guidance`；只消费已复核 Semantic Finding，以封闭
    action catalog 生成 Claim/Evidence-linked advisory 建议。Console 与 Markdown/DOCX/PDF
    Final Report 共用 projection；所有条目固定 `advisory=true`、`confirmed_fact=false`、
    `executed=false`、`requires_operator_decision=true`，不创建新 Tool/LLM/Command/DB
    authority，也不执行隔离、封禁、杀进程、清除或恢复。unsupported、cross-Case、
    stale/tampered、path/secret/raw marker 均 fail closed；Console 双语 mapping、未知
    status->degraded 与 Case guard 已完成。
    证据：backend fresh shards=`2282 passed / 3 skipped / 0 failed / 0 error`（153 files）；
    response/report focused=`39 passed / 1 warning`；frontend UI=`149 passed`；Vite/build/
    bundle、compileall、docs governance、diff check 通过；fresh package
    `dist/TraceUSB-response-guidance-final2-clean` portable smoke=`0`、Agent Runtime smoke=
    `pass`、post-clean strict manifest=`5063/0/0/0`。Browser QA 覆盖 packaged 默认 zh-CN、
    English、ready guidance、tampered Evidence degraded、Case switch isolation、390x844
    `scrollWidth=375` 与 console logs=`0`；临时 Case、进程、标签页已清理。证据只支持
    local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows 10 外部主机、
    真实 SSD/physical cross-host、code signing 或 public binary。

## 2026-08-05 completed slice — Conversation-first UX v1（历史实现快照，已由 v2 supersede）

用户反馈默认入口功能过多，本切片把 AI Investigation Console 收敛为对话主驾驶舱：常驻 12 项导航移入 Advanced Workbench Drawer；Action Rail 移入 Investigation Details Drawer；Composer 内联附件；assistant 技术 metadata / Plan / Tool Calls / Evidence / Artifacts 默认折叠；pending Approval / Confirmation 仍显著可达；supporting inspectors 保留原生 `<details>`，不改变既有 fetch 生命周期。P1 remediation 将 `blockers` 与 `next_suggestions` 提升到 assistant 摘要后按内容显示，并在空对话接入 3 条双语 starter prompts；Enter 发送、Shift+Enter 换行且避开中文输入法组合态，Drawer 宽度按视口约束。

最终只读 Claude 审查记录：`logs/claude_reviews/20260805-conversation-first-ux-final-review.md`。首轮结论为 `CONDITIONAL PASS`，P1 已由 Codex 修复；v2 又补充默认 trust label 与紧凑 Runtime 状态。展示层调整不改变 Backend、Runtime Registry exact 42、Tool、Evidence Gate、Claim/Dossier、Audit、Full-Access Prototype 或高风险动作语义。

验证：frontend `npm run test:ui-state`=`153 passed / 0 failed`；Vite TypeScript/build 通过；`npm run check:bundle` 通过，最大 chunk=`498237 bytes`；compileall、docs governance、`git diff --check` 通过。当前源码通过本地 Vite + existing synthetic backend proxy 的浏览器验收：默认 zh-CN / English 切换、starter prompt 填充、详情 Drawer、Advanced Workbench 只挂载一个 workspace、viewport `1280x720` 下 `scrollWidth=clientWidth=1265`、console error/warn=`0/0`。未宣称 packaged binary 重建、live MiniMax、真实客户、Windows 10 外部主机、真实 SSD / physical cross-host、code signing 或 public binary。

## 2026-08-05 completed slice — Durable Conversation Timeline v1（local/source/packaged synthetic）

正式 `/api/agent/chat` Codex Runtime 接入、`/api/agent/runs` durable history 和 server-authoritative
recent-3 context 已存在；`CODEX_RUNTIME_SPIKE_RESULT.md` 只是历史 GO / evidence freeze，不是待重做的
production migration。本切片补齐默认 Console 的 terminal-authoritative bounded timeline：复用
current-Case Run History，最近最多20个有效 terminal Turn 在默认面对话按 oldest→newest 展示；active、
invalid、`outcome_unknown` 保持状态卡；完整 Run/Plan/Tool/Evidence/Artifact 详情继续在 Drawer。保持
newest-first `turns.slice(0, 3)` context、Case generation guard、Evidence Gate、single-writer 和 exact42，
不新增 Tool、DB、Agent Loop 或跨 Case memory。额外收紧 history refresh 的 Case 写回 guard，避免
Case 切换窗口旧请求污染当前 Case。设计见 `docs/design/80_DURABLE_CONVERSATION_TIMELINE_V1.md`。

验证证据：frontend UI-state=`156 passed / 0 failed`；Backend history/context focused=`58 passed / 1 warning`；
Vite/build、bundle（最大 chunk=`498237 bytes`）、compileall、docs governance、`git diff --check` 均通过。
从当前源码重建的 `dist/TraceUSB-durable-conversation-timeline-v1-current` 已通过 portable smoke
exit=`0`、default Agent Runtime async probe=`pass`、最终 strict manifest=`5071/0/0/0`；源码与 package
Console asset SHA256 一致。fresh packaged Browser QA 位于
`build/release-hardening/durable-conversation-timeline-v1-current/browser-qa/`，覆盖
zh-CN/en-US、Investigation Details、Advanced Workbench、`1366×768`/`390×844` 无横向溢出与
console warning/error=`0/0`。Backend full regression 本轮保持 `incomplete/timeout`，不得宣称 full pass。
以上只支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows 10 外部主机、
真实 SSD/physical cross-host、code signing 或 public binary。

## 2026-08-07 completed slice — Codex-like Agent Activity Conversation Surface v1（source/local synthetic）

AI Investigation Console 现在对 assistant 消息使用受限 `SafeMarkdown` React renderer，支持 heading、
段落、列表、引用、表格、inline/fenced code 与 `http/https/mailto` 安全链接；raw HTML、图片、危险
URL scheme、`dangerouslySetInnerHTML` 均不进入渲染路径，输入长度与代码块行数有界。新增
`AgentActivityGroup` 只做 presentation projection：按固定顺序渐进展示 Investigation plan、
Tools/commands、Evidence、Artifacts、pending Confirmation/Approval 与 Blockers；原生 `<details>`
负责折叠，完整 arguments/Audit/专业工具详情仍留在现有 Investigation Details Drawer。active Run
只显示 Run 级状态；不新增 Backend Event API、SSE、DB schema、Runtime Tool 43 或第二套 authority，
也不把 `approved` 当作 `executed`、把 `outcome_unknown` 当作成功。

验证证据：frontend `npm run test:ui-state`=`157 passed / 0 failed`；Vite TypeScript/build 通过；
`npm run check:bundle` 通过，最大 chunk=`498237 bytes`（未提高 500000 Gate）；Agent chat/history/context
focused（四文件）=`58 passed / 1 warning`，扩展六文件=`71 passed / 1 warning`；`compileall`、docs governance、
`git diff --check` 通过。Fresh local Browser QA
使用 synthetic Case 与 deterministic backend，覆盖英文/中文、Plan/Tools/Evidence/Artifacts/Blockers、
details 展开、`1366×768` 与 `390×844`，两种尺寸均 `scrollWidth=clientWidth`，console error/warn=`0/0`。
当前仅支持 source/local synthetic；未重建 packaged binary，未调用 live MiniMax，不扩大为真实客户、
Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或 public binary。同一 Sol 最终只读
验收=`PASS`，P0/P1=`0/0`；已允许本地 closeout commit，不执行 remote/push/visibility/release。

## 2026-08-08 completed slice — Codex-like Agent Activity Surface packaged release-hardening（local/source/packaged synthetic）

本轮将 2026-08-07 的 source/local synthetic Activity Surface 从冻结源码重建为 packaged synthetic Gate。
只验证既有前端 presentation projection 与 packaged launcher/backend 的一致性，不新增 Backend、Event API、SSE、
DB schema、Runtime Tool、LLM provider 或第二套 authority；不调用 live MiniMax，不执行真实命令、进程终止或客户数据上传。

验证证据：UI-state=`157 passed / 0 failed`；Vite/build=`exit 0`；bundle 最大 chunk=`498237 bytes`，未超过
`500000` Gate；Agent chat/history/context focused=`58 passed / 1 warning`，扩展集=`71 passed / 1 warning`；
compileall、docs governance、`git diff --check` 均通过。fresh packaged Browser QA 位于
`build/release-hardening/agent-activity-surface-v1-20260808/`，覆盖 `1280x720` / `390x844`、zh-CN/en-US、
Plan、Tools/commands、Artifacts、Blockers、active Run、`outcome_unknown`、Confirmation、Action Approval、
SafeMarkdown 危险输入和安全链接；无横向溢出，fresh console error/warn=`0/0`。portable smoke=`exit 0`，
Agent Runtime smoke=`pass`，清理临时 Case 与 runtime settings 后 strict manifest=`5072/0/0/0`。

同一 Sol 子 Agent 最终只读验收=`PASS`（P0/P1=`0/0`）。唯一非阻塞 P2 是 catalog 中少量旧 approval keys
仍未使用。当前状态提升为 `source/local/packaged synthetic`，但不得扩大为 packaged release-ready；live MiniMax、
真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary、GitHub push/
visibility 和外部发布仍是独立 Gate。下一步回到维护现有 Findings-first、Case Dossier、离线接力与对话体验。

## 2026-08-08 live MiniMax Findings-first Quality Gate（分类完成；质量未通过）

本轮新增 `docs/design/82_LIVE_MINIMAX_AGENT_QUALITY_GATE_V1.md`、只读 evaluator
`backend/app/services/agent_quality_gate.py`、显式 synthetic-only runner
`scripts/probe_live_minimax_agent_quality.py` 与 focused tests。Gate 不新增 Runtime Tool、DB/Audit
authority、Frontend surface 或自动 retry。

首次真实 packaged Gate 的两个 synthetic 场景均成功启动 MiniMax-M3、完成首个 `case_status_read`，
随后以 `interrupted/runtime_error` 结束；没有 `outcome_unknown`，也没有 Findings-first 闭环。
复核 Runtime 日志并用同一 exact 42-tool namespace 做独立协议诊断后确认：M3 即使收到
`parallel_tool_calls=false`，仍可能在同一响应返回两个 `tool_use` block；现有 Gateway 按
fail-closed 契约拒绝第二个 ToolCall，导致 Runtime 协议失败。该结果不是 Evidence 质量判分，
也不是 TraceUSB 工程失败。

Runner 已修正分类：`runtime_error` 等非质量终态为 `transport_failed`；明确无 ToolCall 的
`provider_timeout/provider_transport_error` 才为 `provider_unavailable`；`completed`、
`max_steps_reached`、`planning_failed` 才进入质量 evaluator。新证据为：
`build/live-validation/20260808-quality-gate/live-quality-package-v2.json`、
`live-quality-diagnosis.json`；focused=`13 passed`。旧 `live-quality-package.json` 保留为
分类修正前的历史 comparator，不覆盖、不伪装成当前结果。

本轮不修改 Gateway、Prompt、Runtime 或重试策略；后续若放宽单 ToolCall 契约，必须另开
reliability slice，重新验证并发、single-writer、exactly-once、replay 与多 ToolCall durable
projection。质量结果不扩大为 MiniMax 通用能力、真实客户或长期稳定性通过。

随后完成同一 Gate 的 deterministic remediation：`agent_quality_gate.py` 现在对所有 confirmed
Claim 的 text 执行有界语义检查，拒绝恶意性、感染、主机安全、历史不存在或已排除事件归因的
无界断言；所有场景的 Finding Coverage 均要求非空 `known_limitations`。Runner 还固定 exact 42
有序 Registry fingerprint，并恢复无 `--live` 时的 `not_run` JSON/exit 2 分支。fresh adjacent
focused=`22 passed`，adjacent=`57 passed / 1 warning`，compileall、docs governance、`git diff --check` 通过。该修复
不改变已有 live M3 `transport_failed` 证据，未调用第二个 LLM、未新增 Tool/authority/retry。

## 2026-08-08 current slice — MiniMax serial read-batch compatibility（preflight failed；保持默认 reject）

为处理真实 M3 在 `parallel_tool_calls=false` 下仍返回同一响应多个 `tool_use` block 的协议兼容性
缺口，新增设计契约 `docs/design/83_MINIMAX_SERIAL_READ_TOOL_BATCH_V1.md` 与 deterministic pinned
Runtime probe `scripts/probe_runtime_serial_read_batch.py`。候选策略仅允许最多两个、全 read-only/
no-side-effect ToolCall，在同一 Response/Turn 内按 provider block index 串行执行；它不是对写入、
Command、Claim、Review、Report 或 Confirmation batch 的放行。

Probe 使用 synthetic fake Responses、loopback MCP、真实 durable Store 和现有 Runtime binary，进行
5 个独立 trial；结果保存在 ignored `build/agent-runtime/serial-read-batch-preflight.json`（schema v2）：
每个 trial 的 provider/function-call 顺序、一次 continuation、两个 durable ToolCall 完成、
`max_in_flight=1`、无 `session_busy`、恰好两个 model request、无 probe error 和 secret scan 均通过；
但 5/5 trial 的 MCP 到达顺序均为 `serial-read-call-2 -> serial-read-call-1`，不等于 provider block
顺序，因此 aggregate `status=fail`。当前不能启用 compatibility；生产 Gateway、Runtime、MCP、Registry exact
42 均未改变，继续 fail-closed `reject`，不加 retry、fallback、arrival-order mutex、隐藏状态、
Tool 43 或新 authority。下一恢复点是重新设计并验证可重建的 pinned Runtime dispatcher serial
patch；在此之前不进入 Gateway buffer、fault/replay matrix 或 packaged enablement，也不重跑 live
MiniMax。

补充边界：本次 probe 的 `turn_completed=true` 与两个 durable ToolCall completed 只证明调用/continuation
局部证据；sidecar teardown 前快照仍为 `runtime_status=running`，因此不声明 terminal Run completed。
该观察已记录在设计文档，后续 dispatcher/故障矩阵必须单独验证 terminal projection、cleanup 与
crash/recovery。

## 2026-08-08 completed slice — pinned Runtime dispatcher serial patch（compatibility disabled）

已使用仓库内便携 Rust 1.95、LLVM 22.1.8 与 `cargo-xwin 0.23.0`，在 pinned Codex commit
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd` 上构建 TraceUSB 最小 dispatcher patch。canonical patch
只修改 `mcp_tool_call.rs`、`mcp_tool_call_tests.rs`、`tools/parallel.rs`；exact file-set、marker、
component/source lock hash 均通过，`git apply --check --whitespace=error-all` 与 `cargo fmt --all -- --check`
通过。patch SHA256=`4e1f2543e970553af9e57f3e38e52d0e6579f7824e3c612efceb9b790acc4abe`，新 Runtime
binary SHA256=`7cd6fdb4705c7511fb26372ad269bda6e8449bef381fe15dd548c6a2c0d2fc13`。

新 binary 的 `scripts/probe_runtime_serial_read_batch.py` 证据为
`build/agent-runtime/dispatcher-serial-read-batch-preflight.json`，SHA256=
`6bbdcb117bd9d42bbd661c8249e1ab5782f8e7f487f48d78590e4922e76a1980`：schema v2、5/5 trial pass，
MCP 顺序均为 `serial-read-call-1 → serial-read-call-2`，`max_in_flight=1`，每次恰好 2 个 model
request、2 个 durable ToolCall completed、一次 continuation，无 error、`session_busy`、重复执行
或 secret leakage。该结果证明此前 `call-2 → call-1` 的 normal-path 顺序缺口已由可重建 patch 修复。

当前仍不启用 `serial_read_batch_v1`：Gateway 默认 `reject` 不变。bounded teardown 的 durable snapshot
仍为 `runtime_status=running`，不宣称 terminal Run completed；新增 Rust unit tests 因 GNU V8 预编译包
HTTP 404 尚未执行，MSVC release build 也不执行 `cfg(test)`。fault/replay、cancel/timeout、lease/
persistence loss、crash、`outcome_unknown` 与 packaged compatibility Gate 留待下一独立 reliability
slice。Sol targeted acceptance=`PASS`（P0/P1/P2=`0/0/0`）。

## 2026-08-08 completed slice — Rust dispatcher focused unit-test recovery

上一条记录中“GNU V8 404、MSVC release 不执行 `cfg(test)`”是当时未执行状态，现已完成恢复。
GNU host (`x86_64-pc-windows-gnu`) 缺少 pinned `rusty_v8 v149.2.0` 预编译静态库，HTTP 404
属于 upstream/toolchain 兼容性限制；改用便携 Rust 1.95、LLVM 22.1.8、`cargo-xwin 0.23.0`
和 `x86_64-pc-windows-msvc` 完成构建。`cargo-xwin test` 的默认 `wine` runner 在本机不存在，
因此改为直接运行生成的 Windows test executable。

focused evidence：`codex-core` 的 5 个 `traceusb_serial_dispatcher` tests 全部通过，MCP
runtime-call-id metadata test `1/1` 通过；日志与汇总位于
`build/agent-runtime/b24aa20107f365a1d0f06de9e0b28df5c516c7dd/dispatcher-rust-unit-tests.log*`
和 `dispatcher-rust-unit-tests.json`。期间修正 test-only 的 `serde_json::Value.contains_key`
误用，source patch SHA256=`6b7e6e1de419af1a7542a8382d6f14a238c4caff9b129f95632a877bb536016b`，
新 Runtime binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b`；
source apply、format、build 和 component-only capability verifier 均通过。
按正确的 `runtime/agent` sidecar 目录重建 strict component verification=`pass`；driver binary
SHA256=`229299eae53e0201f5bb92fed584c17b9d9ff8c827a073d3be19d62721b97730` 与 source lock/component
三方一致。

这只关闭 focused Rust unit-test 缺口；`serial_read_batch_v1` 仍保持未启用，Gateway 默认
`reject`，fault/replay、cancel/timeout、lease/persistence loss、crash、`outcome_unknown` 和
packaged compatibility Gate 留待下一独立 reliability slice。

## 2026-08-09 completed slice — Serial Read Batch 3B process-failure / clean-launcher Gate（compatibility disabled）

本切片关闭了 `serial_read_batch_v1` 在真实 OS process/lifecycle 边界上的 3B failure Gate。实现与证据均为 probe-only：新增 process ownership / atomic ready-file guard、Runtime/Backend/Listener crash probe 编排和 disposable clean launcher aggregator；没有新增 Runtime Tool、DB/schema、authority、retry、独立 MCP service 或生产 fault/short-lease 开关。TraceUSB 的 MCP/Gateway 仍是 Backend owning process 内的 listener/task，测试没有虚构独立 MCP 进程。

统一证据为 `build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=`F5F9042F08AEF9C8123F45CEF4AD9131A74A28FC168014174E230E69BCCE3237`，`status=pass`，`required=13/13 true`。它证明：当前 pinned Runtime 被 probe-owned OS process kill 后不伪造 terminal success；Backend owning process kill 后 Runtime、Gateway/MCP listener 和子进程清理，lease expiry/startup recovery 将 Run 收束为 `interrupted`；Gateway/MCP listener failure fail-closed；实际 clean launcher 默认 two-read batch 仍为 `REJECT`；production lease 等待实测 `299.798s`；无 terminal Artifact；Case/process/port cleanup 通过；compatibility 仍为 `false`。

本轮验证：PowerShell parser=`1018 files pass`、`compileall=pass`、docs governance=`pass`、`git diff --check=pass`；focused=`200 passed / 1 warning`；fresh backend=`2367 passed / 3 skipped / 1 warning`（1149.34s，退出码0）。fresh package 为 `dist/TraceUSB-3b-process-kill-clean-launcher-v1`，strict manifest=`5086/0/0/0`，component verifier=`pass`；Runtime commit=`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`，binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。

该结果只支持 local/source/packaged synthetic，不扩大为 live MiniMax 成功、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、OS hard reset、code signing、public binary 或 GitHub 发布。`serial_read_batch_v1` 继续保持 disabled；fault/replay、cancel/timeout、lease/persistence loss、`outcome_unknown` 与正式 compatibility enablement 仍须另开 reliability slice。

## 2026-08-09 acceptance correction — 3B Gate provisional / remediation paused

上一节记录的 3B aggregator `status=pass` 只代表旧 probe 的局部 lifecycle smoke。随后同一 Sol 只读验收判定 `PARTIAL`（无 P0，3 项 P1）：旧 Runtime/Backend/Listener probe 没有真正证明 serial two-read durable cut-point；clean launcher kill 前没有证明 Runtime/Command child/随机 listener ports 已稳定存在；PID guard 没有 fresh OS path/parent/creation-time 与持有式 handle fencing；且 required 文档计数与 artifact 实际字段不一致。因此上一节不能作为 3B 最终完成声明。

Codex 已开始 probe-only remediation，但用户于本日要求暂停；当前工作树尚未通过 remediation focused/probe 验证，也未创建 closeout commit。`serial_read_batch_v1` 继续 disabled，生产默认 `REJECT`。恢复入口与未验证改动见 `docs/dev/TASK_PROGRESS.md`。

## 2026-08-09 completed remediation — Serial Read Batch 3B process-failure / clean-launcher Gate（compatibility disabled）

上一节的 provisional 结论已关闭。统一 fresh evidence 为
`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=
`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，`status=pass`，
`required_count=13`、`required_true_count=13`。本轮只改 probe/Oracle 与测试，不改变生产 Gateway、
Registry exact 42、Tool、DB/schema、authority、retry 或 compatibility policy；
`serial_read_batch_v1` 仍未启用，默认 `SerialReadBatchPolicy.REJECT`。

Remediation 结果：Runtime/Backend/Gateway/MCP 四个 source failure probe 均运行同一 synthetic
serial two-read batch，在 Call1 completed、Call2 durable RUNNING/latch 后故障；Call1 completed
prefix 保留，Call2 收束为 `outcome_unknown`，无重复、retry、terminal Artifact 或伪造成功。Windows
ownership guard 对 ready claim 做 Case/Run/PID/path/parent/creation-time 校验，并在 kill/wait 时
持有同一 OS process handle。实际 clean `TraceUSB.exe` 场景先等待稳定 Backend/Runtime/Command
child 与 listener ports `[8765, 24142, 24143]`，再 kill exact Backend；所有 process/port 清理后，
使用 kill 后最新 durable `lease_expires_at` 等待 production lease，重启 launcher 后旧 Run=`interrupted`、
owner empty、无 terminal Artifact。

验证：`compileall`、docs governance、`git diff --check`、PowerShell parser、process guard focused
`6 passed`、source probes、fresh clean package、manifest=`5086/0/0/0` 与 component verifier 均通过。
该证据仅支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows 10 外部主机、
SSD/physical cross-host、OS hard reset、签名或 public binary；下一阶段如继续 serial-read 候选，仍须
另开 reliability/compatibility Gate，当前长期 fail-closed `REJECT`。

## 2026-08-10 completed slice — fresh package Findings-first live Gate（transport failed；生产保持拒绝）

按 Sol Strategy 的单周期计划，使用 pinned Agent Runtime `b24aa20107f365a1d0f06de9e0b28df5c516c7dd` 构建了 fresh package
`dist/TraceUSB-live-preflight-20260810`。该包包含 `TraceUSB.exe`（SHA256=`5CA2D32C2148CC5AA9DFCA804D75B9D186970019FD1296161227AA61F18AF783`）和 pinned sidecar；component verifier=`pass`，strict manifest=`5926/0/0/0`，包内无 `.pyc`，portable smoke（`--require-agent-runtime`，venv runtime，非 embedded cross-host）退出码=`0`，packaged Findings-first Oracle=`pass`（`build/live-validation/20260810-findings-first-fresh-preflight-v1/packaged-oracle.json`，SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`），health=`switch_safe=true`、active run/case=`0`。

在上述前置 Gate 全部通过后，仅执行一次 synthetic-only `independent_security_finding` 的 MiniMax-M3 single-tool-turn candidate。结果保存在 `build/live-validation/20260810-findings-first-live-candidate-v1/quality.json`，SHA256=`0EBA3BD9526D1E2768BA5D4F99ADD2D7668CE03D68B506FE14DCB5528649A389`：`status=transport_failed`、`runtime_status=interrupted`、`failure_codes=[runtime_status_interrupted]`、elapsed 约 44.8s、durable ToolCall 未进入 Findings/Claim/Review/Report evaluator、`case_cleanup=true`、`raw_provider_content_persisted=false`、`secret_scan_passed=true`。这不是 semantic pass，也不能归因于具体 provider 或 startup phase；不重试、不启用 production、不改变 Findings-first contract、Registry exact 42、Evidence/Audit/single-writer/Case fencing 或任何 REJECT policy。

post-live health=`switch_safe=true`、active run/case=`0`、listener=`0`，manifest 仍 `5926/0/0/0`。该结果仅说明 fresh packaged transport candidate 仍未完成语义闭环；下一恢复点是离线定位 `runtime_status_interrupted` 的安全诊断/运行时边界，再另开周期决定是否需要新的受控 live Gate。真实客户、Windows 10 外部主机、SSD/physical cross-host、embedded runtime、签名、public binary/GitHub 发布仍未完成。

## 2026-08-10 completed slice — Runtime interruption diagnostics matrix（local/source deterministic）

本周期没有重试 MiniMax，也没有改变 Findings-first prompt/contract、Runtime Registry exact 42、
Evidence/Audit/single-writer/Case fencing 或 production `REJECT`。新增设计契约
`docs/design/90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1.md` 和 deterministic probe
`scripts/probe_runtime_interruption_diagnostics.py`，使用 synthetic-only fixture 覆盖 17 个单故障场景：
Turn/Process/Protocol、stream EOF、Thread/Turn startup、soft/hard timeout、Gateway/MCP listener、
operator cancel、background failure/cancel、lease recovery、`outcome_unknown` 与 completed-prefix replay。

Turn Driver 现在对 startup/event-stream failure 暴露 bounded server-owned `code/phase`，先通过既有
`AgentRuntimeExecution.fail/close` 做 durable interruption 和清理，不持久化 raw exception、路径、stderr、
provider payload 或 secret；`CodexRuntimeTurnTimeout` 固定为 `runtime_hard_ceiling_exceeded/hard_timeout`，
listener failure 固定为 Gateway/MCP allowlist。`SQLiteRunStore._mark_unknown()` 同步投影 Run-level
`error_code`，不会改变 unknown 不得自动 retry/replay 的既有语义。

证据：`build/live-validation/20260810-runtime-interruption-diagnostics-v1/interruption.json`，
`status=pass`、17/17 场景通过 owner/admission/process/listener/Case cleanup、无 terminal 伪成功、
无自动 retry/replay、`provider_called=false`、`raw_exception_persisted=false`、secret scan 通过。
验证基线：affected focused=`123 passed`，extended focused=`35 passed`，compileall、docs governance、
`git diff --check` 均通过。该证据仅支持 local/source deterministic diagnosis，不代表 live MiniMax 语义
质量、真实客户、Windows 10 外部主机、SSD/physical cross-host、embedded runtime、code signing、
public binary 或 GitHub visibility 完成。

## 2026-08-10 targeted remediation check — Runtime interruption diagnostics（PASS；local/source/packaged synthetic）

同一 Sol 对本周期 `acceptance=PARTIAL` 的唯一 P1-1 进行了定向复核。quality probe 现在保留
`runtime_request_error` / `runtime_request_timeout`，统一映射为
`runtime_request_failure_before_durable_tool`，phase 保持 `unknown`，不猜测 Thread/Turn 边界，
不保存 raw error detail。Registry、exact namespace 与 production policy 改为读取 server-owned
posture，并在 drift 时 fail closed；当前 `registry_exact=true`、count=`42`、policy=`REJECT`、
`posture_safe=true`。

Source 与 packaged deterministic matrix 均为 `status=pass`、17/17 场景通过，且
`provider_called=false`、`raw_exception_persisted=false`、`raw_provider_content_persisted=false`、
`secret_scan_passed=true`。证据路径与 SHA256：

- `build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/interruption.json`
- `build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/packaged-interruption.json`
- 两者 SHA256 均为 `B5D73570A24D7C4DCCF72364C26798BCE1DC423CF354398B207C7EDBCC36BD48`。

最终 focused regression=`66 passed in 38.75s`；compileall、docs governance 与 `git diff --check` 均通过。

Fresh package `dist/TraceUSB-runtime-interruption-diagnostics-v1-remediation` 的 strict manifest 为
`462/0/0/0`；`verify_agent_runtime_component.py --strict-package-scan`=`pass`，pinned commit 为
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`，sidecar binary SHA256 为
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。portable smoke 使用外部
`D:\LeStoreDownload\Python311\python.exe`，smoke 后 Case 与 `8765/8766` listener 均清理；该包
不含 `TraceUSB.exe` 或 embedded Python，只支持 source/package synthetic，不是最终 USB 发布包。

本次 targeted remediation verdict=`PASS`，无 P0/P1。P2 durable persistence failure、真实
`AgentRunApplicationService` cancel/audit path、TurnStarted 前后 fault order 与更完整 owner/lease/
persistence recovery 组合仍留待独立 reliability slice。该结果不扩大为 live MiniMax 语义质量、真实
客户、Windows 10 外部主机、真实 SSD/physical cross-host、embedded runtime、code signing、public
binary 或 GitHub visibility；生产 `REJECT`、serial-read compatibility disabled 和“不重试旧 live
candidate”保持不变。

## 2026-08-10 Runtime Cancel Application Integration v1（source deterministic；PASS）

本周期按 Sol strategy 补齐了真实 `AgentRunApplicationService` 取消/审计应用链路，未重开 live
MiniMax。新增设计 `docs/design/91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1.md`、focused
integration `backend/tests/test_runtime_cancel_application_integration.py` 与 probe
`scripts/probe_runtime_cancel_application.py`。post-bind 无 child、active side-effecting child、
completed race/duplicate、pre-bind unavailable 四个 synthetic 场景均通过：

```text
build/live-validation/20260810-runtime-cancel-application-v1/cancel.json
status=pass
provider_called=false
raw_provider_content_persisted=false
raw_exception_persisted=false
secret_scan_passed=true
Registry=42 / production_policy=reject
```

证据证明 cooperative `cancel_turn` 只调用一次且不 PID kill；请求/处置 Audit deterministic
exact-adopt；安全取消生成可校验 terminal Artifact，活动 side-effecting child 收束为
`interrupted/outcome_unknown` 且无 terminal Artifact；completed race 保留原结果；pre-bind
返回 `unavailable`。process、listener、background Task、owner、admission 与临时 Case 均清理。
focused=`4 passed`。这只支持 local/source deterministic，不代表 live MiniMax、真实客户、Windows
10 外部主机、SSD/physical cross-host、签名、public binary 或 GitHub visibility；生产 `REJECT`、
serial-read compatibility disabled、Registry exact 42 与 Findings-first authority 不变。

下一恢复点：先做独立 TurnStarted 前后 process/stream fault-order matrix，再决定是否做 durable
persistence fault 与 owner/lease recovery 组合；不自动重试旧 live candidate。

## 2026-08-10 Runtime TurnStarted Fault Order v1（local/source/packaged synthetic；PASS）

按同一 Sol strategy=`GO`，新增 `docs/design/92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1.md`、
`backend/tests/test_runtime_turn_started_fault_order.py` 与
`scripts/probe_runtime_turn_started_fault_order.py`。barrier-controlled synthetic process 将
unexpected ProcessExited、fatal ProtocolError、event-stream EOF 分别放在 durable `TurnStarted`
前后，共 6 个场景；focused=`6 passed`，affected runtime regression=`41 passed`。source 与
packaged artifact
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/order.json`、
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/packaged-order.json` payload
相同，SHA256=`6BF21888954C35DBBCCDB2F597AA78692D770650ACE8CB0B0B03C0CBAE4917A8`，均为 `pass`。

矩阵确认：故障在 `TurnStarted` 前收束为 `planning_failed` 且没有 Thread/Turn identity；故障在
`TurnStarted` 后收束为 `interrupted` 并保留 identity。六个场景均无 terminal Artifact/Audit、
ToolCall、replay/retry 或 raw/provider/secret；并在 artifact 中显式记录每个场景
`tool_call_count=0`、`replay_or_retry=false`、`event_pump_settled=true`、`case_removed=true`。
process、listener、owner、admission、Case cleanup 通过，Registry exact 42、生产 `REJECT` 保持
不变。compileall、docs governance、`git diff --check` 通过；fresh package
`dist/TraceUSB-runtime-turn-started-fault-order-v1-remediation2` 的 strict manifest=`5932/0/0/0`、
Agent Runtime component verifier=`pass`、portable smoke=`exit 0`，smoke 后 Case、pycache 与
`8765/8766` listener 清理。该包使用 package venv，不是 embedded USB 发布包。

本切片已完成 local/source/packaged synthetic Gate，不扩大为 live MiniMax、真实客户、Windows
10 外部主机、SSD/physical cross-host、签名或 public binary。下一独立可靠性切片为 durable
persistence fault，再考虑 owner/lease/persistence recovery 组合；不自动重试旧 live candidate。

## 2026-08-10 Runtime Durable Persistence Fault v1（local/source/packaged synthetic；PASS）

本周期新增 `docs/design/93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1.md`、
`backend/tests/test_runtime_durable_persistence_fault.py` 与
`scripts/probe_runtime_durable_persistence_fault.py`，并修复 `AgentRuntimeExecution.start()`
在 reserve/启动阶段 `RunStoreError` 可能泄漏 raw exception 的边界：现在统一映射为
`runtime_durable_store_failed` / `durable_store`。

五个 synthetic 边界全部通过：reserve 失败无 Run authority；owner acquire 失败为
`planning_failed`；TurnStarted bind 失败不 late-bind；持续 interrupt 写失败先保留
recovery-required owner，进程/listener/admission 清理后由 lease expiry/startup recovery 收束为
`interrupted/expired_owner_recovered`；finalize 写失败不创建 terminal Artifact/Audit。每个场景
显式记录 0 ToolCall、无 replay/retry、event-pump settled、Case removed，无 provider/raw/secret。

source 与 packaged artifact：

```text
build/live-validation/20260810-runtime-durable-persistence-fault-v1/persistence.json
build/live-validation/20260810-runtime-durable-persistence-fault-v1/packaged-persistence.json
SHA256=D55652E83EBF5FBB37F83953ADE2DA67BC85486F94356F1FE7D4B11CBB0DF8E8
```

两份 payload 相同、`status=pass`；focused=`5 passed`，affected runtime/application regression=`57 passed`，
compileall、docs governance、`git diff --check` 通过。Fresh package
`dist/TraceUSB-runtime-durable-persistence-fault-v1` strict manifest=`5934/0/0/0`、Agent Runtime
component verifier=`pass`、portable smoke=`exit 0`；smoke 后 Case、pycache、`8765/8766` listener
清理。该包使用 package venv，不是 embedded USB 发布包。

本切片不新增 Tool/DB schema/authority/审批 Gate，不调用 live MiniMax，保持 Registry exact 42、
生产 `REJECT`、serial-read compatibility disabled；下一独立方向为 owner/lease/persistence
recovery 组合，真实客户、外部 Windows 10、SSD/physical cross-host、签名和 public binary 仍未验证。

## 2026-08-10 Runtime Owner / Lease / Persistence Recovery v1（local/source/packaged synthetic；PASS）

本周期新增 `docs/design/94_RUNTIME_OWNER_LEASE_PERSISTENCE_RECOVERY_V1.md`、
`backend/tests/test_runtime_owner_lease_persistence_recovery.py` 与
`scripts/probe_runtime_owner_lease_persistence_recovery.py`。场景 A 使用真实
`AgentRuntimeExecution`、`CodexRuntimeTurnDriver`、`AgentRuntimeHost`、loopback Gateway/MCP
listeners、event pump 与 admission，synthetic process 产生 ToolCall 后注入 owner-release
durable write failure；内存 cleanup 已完成但 durable owner 仍保留，lease expiry 后 fresh owner
takeover 原子递增 generation，并将 running ToolCall 置为 `outcome_unknown`。旧 owner 的 renew、
complete、interrupt、finalize 均被拒绝，Run/ToolCall/artifact/audit 快照不变。

startup recovery fail-once 场景已加应用层 fail-closed：第一次 `RunStoreError` 不改变快照且不
泄漏 raw detail，第二次成功收束为 `interrupted/outcome_unknown`，第三次为 exact no-op；旧 owner
可通过 runtime health 的 durable owner/expired lease 观察并在下一次启动重试。source 与 packaged
artifact 为：

```text
build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/owner-recovery.json
build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/packaged-owner-recovery.json
SHA256=a108df2d73b141c1ddd89e3a8a2ac40c3d314956d18b28b1b12bce6cbc5bef02
```

两份 payload 相同、`status=pass`；场景 A 显式记录 process/event pump/admission/listener
cleanup，stale rejection=`4`、generation=`1→2`；场景 C recovery attempts=`3`、结果=`0/1/0`；
无 terminal Artifact/Audit、replay/retry/provider/raw/secret。focused=`3 passed`，affected
runtime/application regression=`114 passed`；compileall、docs governance、`git diff --check`
通过。Fresh package `dist/TraceUSB-runtime-owner-lease-persistence-recovery-v1` strict
manifest=`5935/0/0/0`、component verifier=`pass`、portable smoke=`exit 0`；smoke 后 Case、
pycache、`8765/8766` listener 清理。

本切片仅为 local/source/packaged synthetic Store/process/listener seam，不扩大为 live MiniMax、
真实客户、Windows 10 外部主机、SSD/physical cross-host、真实磁盘损坏、OS process-kill、签名
或 public binary；生产 Registry exact 42、policy=`REJECT`、`serial_read_batch_v1` disabled 不变。

## 2026-08-10 Runtime bounded failure provenance v1（已完成；local/source/packaged synthetic PASS）

上一周期 owner/lease/persistence recovery v1 已在实际 HEAD `c348733` 收口。本周期根据源码断点
选择一个不扩张产品边界的可靠性切片：`AgentRuntimeProcess` 产生的 process/protocol failure code
此前只有部分会被 Turn Driver 保留，`RuntimeEventProjector` 还会直接持久化不受信任的
`ProtocolError.detail`。这会让路径、stderr 或 provider payload 进入 durable Run/UI，并削弱 live
failure diagnosis。

新增 `backend/app/services/runtime_failure_taxonomy.py`，集中维护 23 个 server-owned failure code
及固定安全描述；Turn Driver 复用同一 allowlist，Projector 对 ProtocolError 只写 taxonomy 描述，
未知 code 使用 generic 描述。既有 `error_code/error_detail` authority、RunStatus、Tool/DB/schema、
single-writer、Case fencing 和 `outcome_unknown` 语义均不变。

focused/source evidence：`backend/tests/test_runtime_failure_taxonomy.py` 与 Turn/Projector/Chat
回归共 `81 passed`，受影响 Runtime/Process/Protocol/Composition/Quality 回归为 `139 passed`；
deterministic source 与 fresh packaged probe 均为 5/5 `interrupted` 场景，保留 bounded code，
raw/provider/path/secret 均未持久化，无 terminal Artifact，process cleanup 通过，Registry exact
42、生产 `REJECT`。证据位于
`build/live-validation/20260810-runtime-failure-provenance-v1/`，source/packaged payload 相同，
SHA256=`e20476787e8c1bc5065c1bf448daa2132a3ef4feb608c0563e45aaee5cd6690c`；fresh package
`dist/TraceUSB-runtime-failure-provenance-v1` strict manifest=`5938/0/0/0`、Agent Runtime
component verifier=`pass`、portable smoke=`exit 0`，smoke 后 Case/pycache 清理且无 active
listener。该证据仍不扩大为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical
cross-host、OS process-kill、签名或 public binary；如需这些验证，另开独立 Gate。


## 2026-08-10 Runtime failure event projector hardening v1（已完成；local/source/packaged synthetic PASS）

在 bounded failure provenance v1 后继续复核 Runtime 事件投影，补齐两条仍可能接收不受信任
文本的路径：`ProcessExited.stderr_tail` 与 interrupted `TurnCompleted.error`。新增设计
`docs/design/96_RUNTIME_FAILURE_EVENT_PROJECTOR_HARDENING_V1.md`；Projector 现在复用
`safe_runtime_failure_detail()` 与 `safe_runtime_interruption_detail()`，只保留固定安全描述或
两个 server-authored interruption label。`runtime_process_exited`、`runtime_turn_interrupted`、
RunStatus、owner fencing、`outcome_unknown` 和事件顺序保持不变，不新增 Tool/DB/schema/
authority/retry/fallback/审批 Gate。

focused projector/taxonomy/Turn regression=`53 passed`；受影响 Runtime/Process/Protocol/
Composition/Quality regression=`140 passed`。source 与 packaged probe 均为 7/7 synthetic failure
event 场景通过，覆盖 ProtocolError、ProcessExited 与 interrupted TurnCompleted；Run 均为
`interrupted`，无 terminal Artifact，raw/provider/path/stderr/secret marker 未持久化，process/
Case cleanup、Registry exact 42、生产 `REJECT` 通过。证据：
`build/live-validation/20260810-runtime-failure-provenance-v1/failure-provenance-v2.json`、
`packaged-failure-provenance-v2.json`，payload 相同，SHA256=
`9d841f2f7458c87f688d3cb15ec01a537097adfa822ff7c75b4670d05cd21857`。Fresh package
`dist/TraceUSB-runtime-failure-event-projector-hardening-v1` strict manifest=`5939/0/0/0`、
Agent Runtime component verifier=`pass`、portable smoke=`exit 0`，smoke 后 Case/pycache 清理、
`8765/8766` 无 active listener。该证据仍不扩大为 live MiniMax、真实客户、Windows 10 外部主机、
SSD/physical cross-host、OS process-kill、签名或 public binary；如需这些验证，另开独立 Gate。

## 2026-08-10 Findings-first semantic re-entry harness v1（source/local/packaged；live transport failed，semantic 未评估）

本周期根据 `docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md` 与 Sol strategy 选择单场景、单候选
MiniMax semantic re-entry 作为下一 Gate。先完成 `scripts/probe_live_minimax_agent_quality.py` 的
one-shot harness hardening：`--live` 必须配合恰好一个显式 `--scenario`，缺失/多场景在
preflight、Case 创建和 provider 请求前 `not_run`；fixture 在 Case 创建前验证；probe-owned Case
从创建、Evidence 导入、service 初始化到 Runtime 早期异常均进入统一 cleanup。失败 artifact 复用
`runtime_failure_guidance`，保存 bounded code/category/phase/reason 与 durable/completed/
`outcome_unknown`/failed ToolCall counts，并固定 `automatic_retry=false`、
`semantic_evaluator_entered=false`，不保存 raw exception/path/stderr/provider/secret。

新增 `docs/design/98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1.md` 与 runner focused regression；focused
runner=`31 passed`，受影响 Runtime/Agent regression=`120 passed`；compileall、docs governance、
`git diff --check` 通过。source/package deterministic Oracle 均 `status=pass`、`provider_called=false`，
SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。Fresh package
`dist/TraceUSB-findings-first-semantic-reentry-v1` 的 component verifier=`pass`、embedded portable
smoke=`exit 0`、strict manifest=`5114/0/0/0`、packaged Oracle=`pass`；pre/post health 均
`switch_safe=true`、active Run/Case=`0`、listeners=`0`、pycache=`0`。

唯一一次显式 `independent_security_finding` + `--single-tool-turn-candidate` MiniMax-M3 candidate
为 `transport_failed`，Run=`interrupted`，durable ToolCall=`4`、completed=`3`、`outcome_unknown=1`，
failure guidance=`unknown_runtime_failure`、phase=`unknown`、`semantic_evaluator_entered=false`、
`automatic_retry=false`、Case cleanup=`true`；未启动第二场景、retry、direct Gateway canary 或
prompt rerun。artifact 为 `build/live-validation/20260810-findings-first-semantic-reentry-v1/
live-quality.json`，SHA256=`27EE4E731E384D91497C6DE6C9615D2979D1328634FD576F485733AC34FC1A36`。

本周期完成 Gate harness 与 packaged containment，但未完成 Findings-first semantic pass，也不把
transport failure 解读为 provider 根因。生产 Runtime/Gateway/serial-read policy 继续 `REJECT`、
Registry exact 42 不变；`bounded_zero_hit`、真实客户、外部 Windows 10、SSD/physical cross-host、
OS process-kill、签名和 public binary 仍未验证。下一恢复点是另开独立 reliability/provider
diagnostics slice，不在本周期重试 MiniMax。
## 2026-08-14 Runtime Event-Stream Handoff Reliability v1（历史 remediation 前快照；不作为当前状态）

本周期新增 `RuntimeEventStreamDiagnostics`、事件流 handoff probe 与 bounded evidence
finalizer。当前 pinned Runtime + Store/Projector/MCP synthetic seam 已覆盖三步 terminal、
`stream_eof/protocol_error/projector_error/process_exit` fault matrix、observer on/off/
throwing parity、completed replay exact-once，以及 persistence cut：第三个 ToolCall 已
durable 后由 fresh owner adopt；side-effect uncertainty 则收束为 `outcome_unknown`，恢复后
不自动 replay。

focused handoff tests=`9 passed`；受影响 Runtime/Composition/MCP/Store regression=`244 passed /
1 warning`；`compileall`、docs governance、`git diff --check`、fresh package component verifier、
strict manifest=`5123/0/0/0`、embedded portable smoke、post-smoke health/hygiene 均通过。证据：
`build/live-validation/20260814-runtime-event-stream-handoff-v1/evidence-index.json`，
`status=pass`、source/package parity=`true`、actual configured secret/path/raw scan=`pass`、
Registry exact 42、production policy=`REJECT`。

该段仅保留 remediation 前的历史证据；由于 finalizer fail-open，不能作为当前 revision 的最终 PASS。当前状态、恢复点和下一步以本文件顶部的 in-progress 章节及 `docs/dev/TASK_PROGRESS.md` 为准。
