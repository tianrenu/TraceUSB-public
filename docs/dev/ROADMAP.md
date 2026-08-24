# TraceUSB 开发路线图

<!-- traceusb:runtime_tool_boundary exact=42 -->
<!-- traceusb:latest_completed_slice id=beginner-blocker-continuation-v1 -->

本文档用于记录 TraceUSB 的未来目标和优先级。它不是验收矩阵；已实现能力、测试证据和 release 证据以 `docs/design/22_P0_STATUS_MATRIX.md` 为准。当前位置和最近验证以 `docs/dev/CURRENT_STATE.md` 为准。

## 1. 更新时间

* 更新时间：`2026-08-24 +08:00`
* 最新完成切片：`Beginner Blocker Continuation v1`。current-Case Mission仅在exact `task_blocker +
  waiting_customer + task_id`时显示`补充此项材料 / 暂时拿不到`；generic blocked/authorization/unknown不靠文本
  猜测。两动作只复用existing file picker或幂等追加Composer fixed draft，不自动send/resume，且Drawer关闭完成后
  正确聚焦Composer。post-diff P1 remediation补齐Mission read-epoch/loading/error stale fail closed、Composer full
  原样保留与跨语言幂等，并让eligible blocker使用bounded copy。frontend=`177 + 6 passed`、build/bundle=`pass`，
  Console=`497879 bytes`、Details=`2647 bytes`、
  largest=`498237 bytes`；backend direct/exact42/docs=`18 + 1 + 20 passed`。production Task fixture正负路径、双语双
  视口Browser matrix=`4/4`且无overflow；defer/cancel零mutation，单次synthetic staging只使Audit/Attachment各+1，
  Task/Mission blocker保留，Run/ToolCall/Evidence/Command为0；remediation Browser再证明16000字符不截断/不打开picker、
  cross-locale只1份说明、Mission loading/error不显示CTA且POST=0。未调用provider/Claude Code，尚未push/remote CI。
* 当前新手体验恢复点：审计材料加入message-scoped selection后，blocker卡是否应原地显示“材料已加入但尚未核验”
  并将CTA切换为`回到输入框`；只消费current `turnMaterials`，不得本地解除Mission blocker或自动发送。Turn-only
  `customer_input_required`当前没有production Tool自然生成证据，不得用测试注入冒充真实产品路径。
* 前一完成切片：`Beginner Result Continuation v1`。latest Turn exact same-Run仍有advisory且本次selection为空时，
  next-step直接显示具体补料维度与唯一`添加材料`；材料加入message-scoped selection后改为`回到输入框`并明确只有
  显式发送才会重新核验。历史staged attachment不再假ready，而是直达Drawer Case材料选择区；审计后同时补齐
  Findings读取fail-closed、blocker优先、单材料入口与fresh/no-Turn三步面。frontend=`176 + 6 passed`、build/bundle=
  `pass`，Console=`494198 bytes`、Timeline=`18810 bytes`、largest=`498237 bytes`；backend direct=`16 passed / 1 warning`，
  Runtime config/exact 42=`10 + 1 passed`。四态双语双视口Browser matrix=`16/16`、focus=`4/4`、console=`0/0`、无
  overflow；两次隔离fixture staging均只使Audit/Attachment各+1，Run/ToolCall/Evidence/Command不变，Chat/Command
  POST=`0/0`。未调用provider/Claude Code，尚未push/remote CI。
* 前一完成切片：`Beginner Evidence-Backed Result Summary v1`。latest Turn默认面只关联current-Case exact same-Run
  item-level Findings，并把confirmed/advisory分成“材料支持的判断 / 还不能确认”；Turn narrative继续advisory。
  Evidence filename复用existing Case Evidence read API；item Case错配、读取失败或未解析ref时confirmed fail closed，
  missing/path-like/duplicate filename回退普通材料；默认不显示opaque ID、
  path或SHA256，filename一次点击打开Artifact Viewer。frontend=`176 + 6 passed`、build/bundle=`pass`，Console=
  `490278 bytes`、Timeline=`20126 bytes`、largest=`498237 bytes`；backend=`44 passed / 1 warning`。双语双视口
  Browser直接看到`1 confirmed + 1 advisory + bulletin.txt`、无overflow、fresh console=`0/0`，前后
  Audit/Run/ToolCall/Evidence/Command/Attachment=`6/1/3/1/0/0`不变。未调用provider/Claude Code，尚未push/remote CI。
* 前一完成切片：`Beginner First Result Understanding v1`。无Turn保持Composer-first，有Turn/active Run/loading/
  pending decision切换为result-first且Composer不再覆盖；0 Evidence、Turn record与blocker使用普通语言，closed
  blocker code映射，backend raw suggestion退出默认面，fixed追问只填不发送。空态和completed状态均只有1个当前
  材料CTA。frontend=`175 + 6 passed`、build/bundle=`pass`，Console=`488444 bytes`、largest=`498237 bytes`；
  backend=`43 passed / 1 warning`。双语双视口Browser中assistant进入首屏、无横向溢出、fresh console=`0/0`，
  follow-up前后Audit/Run/ToolCall/Evidence/Command不变。未调用provider/Claude Code，尚未push/remote CI。
* 前一完成切片：`Beginner Recovery and Trust Language v1`。默认首屏使用不弱化风险的普通语言Action Policy、
  结论依据与AI建议边界；History/First-Run/Mission read failure只显示closed diagnostic及only-read恢复。blocker
  single CTA直接显示并聚焦首项原因，技术工作台渐进披露；Case authority失败不再误写“没有案件”，并禁用继续/
  创建/演示/恢复，成功重读后精确恢复原Case与草稿。frontend=`174 + 6 passed`、build/bundle=`pass`，Console=
  `485634 bytes`、largest=`498237 bytes`；backend=`43 passed / 1 warning`。双语双视口正常/中断/恢复/blocker
  Browser QA无横向溢出，fresh console=`0/0`，blocker CTA前后Audit=`3→3`、Run/Evidence/Command=`0→0`。
  未调用provider/Claude Code，尚未push/remote CI。
* 前一完成切片：`Investigation Next Step Strip v1`。Console默认显示current phase、唯一普通语言下一步与最多
  一个CTA；Case/error/degraded/unknown/decision/Run/material/blocker/delivery按冻结优先级fail closed。最终审计
  修复真实CSS order、nested Run/poll/Confirmation/Approval与chat response Case fencing、同 Case latest-read epoch、
  mutation loading ownership、stale Mission pending count与stable live region/focus。frontend=`173 + 6 passed`、
  build/bundle=`pass`，Console=`495901 bytes`、largest=
  `498237 bytes`；backend focused=`43 passed / 1 warning`；双语、1280×720/390×844、single CTA、no-overflow、
  focus-only与Run=`0→0` Browser QA、compileall、docs governance与diff check通过。未调用provider/Claude Code，
  尚未push/remote CI。
* 前一完成切片：`Beginner Guided Investigation Start v1`。Browser实测的First-Run objective丢失race已关闭；
  existing Case draft优先，Case-bound pending/durable objective只预填不发送。空对话新增lazy三步普通语言
  起步面板，History/Run/material authority fail closed，无材料明确可选，移动端回填聚焦Composer。frontend=
  `171 + 4 passed`、build/bundle=`pass`，Console=`497372 bytes`、largest=`498237 bytes`、Beginner=`3933 bytes`；
  backend focused=`43 passed / 1 warning`；双语、1280×720/390×844、direct handoff、prompt no-send与fresh
  console=`0/0`通过。未调用provider/Claude Code，尚未push/remote CI。
* 前一完成切片：`Current-Turn Material Tray v1`。Composer 已从 current Case 完整历史材料中分离，只显示
  最多 8 个有序唯一的本次 attachment/Evidence ref；upload/clipboard/Bundle 自动关联，remove 不删除 Case
  authority，Case inspector 可重新加入，terminal Turn 提供 durable receipt。后端 focused=`67 passed / 1 warning`、
  related=`136 passed / 1 warning`、full=`2735 passed / 11 skipped / 1 warning`；frontend=`166 + 4 passed`、
  build/bundle 与 synthetic 双语双视口 Browser QA 通过。exact 42、10-step、Evidence/Audit/Case/secret boundary、
  no-provider-file-upload 与 production `REJECT` 不变；本切片尚未 push 或运行 remote CI。
* 前一完成切片：`Conversation Attachment Intake UX v1`。默认 Console 已支持clipboard file/image、普通文本
  paste、Drag & Drop、multiple picker、2-concurrent bounded queue、per-file failure和explicit ZIP intent；focused=
  `2 passed`、frontend=`165 passed`、case-fencing=`4 passed`、build/bundle、backend `13 + 33 passed`与synthetic
  双语双视口Browser QA通过。exact 42、10-step、SHA256/Audit/Evidence/Case boundary与no-provider-file-upload不变；
  OS file drag E2E仍未完成，不能由source test替代。Public PR `#4` run `32640441729`三job全绿，backend=
  `2727 passed / 10 skipped / 1 warning`、frontend=`165 + build/bundle`、docs=`pass`；已merge public main=
  `e8fb11282f6eaa1b7300498edda8fcb351e10863`，本功能source/PR Gate闭合。
* 前一完成切片：`Public Backend CI Remediation v1`。首次public main run `31892593244`的backend 5 failures已
  按Windows LF byte-provenance、missing-Case authority ordering与PDF drawing semantics三个根因最小修复；focused=`5
  passed / 1 warning`、related=`81 passed / 1 warning`、clean autocrlf checkout=`5 passed / 1 warning`。PR `#1` run
  `32440827300`三job全绿，backend=`2726 passed / 10 skipped / 1 warning`；remediation implementation commit=`2f17f21000d1a0da3abffaeb35a303f963a69eaf`，
  push run `32561445778`=`success`，backend=`2726 passed / 10 skipped / 1 warning`、docs governance=`pass`。source-only publication/remote CI Gate完成；binary、Release、tag、code signing、
  physical cross-host与真实客户Evidence未扩大。
* 前一完成切片：`GitHub Source-Only First Publication v1`。strategy A final clean root=
  `cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a`、tree=`b65127a04159fe50392d3959fbb6d672a93b7201`已推送至
  `https://github.com/tianrenu/TraceUSB-public`，visibility=`PUBLIC`；原`tianrenu/TraceUSB`继续为private permanent
  archive。final readiness=`pass / 0 blocker / 0 manual / 13 resolved`，fresh backend=`2725 passed / 11 skipped /
  1 warning`、frontend=`163 passed + build`、archive=`958/0 forbidden`。remote source-audit/frontend已success，backend
  CI run `31892593244`后来以5 failures终止并由上方remediation关闭；不发布binary/Release/tag。
* 前一完成切片：`Internal V1 Completion & Pre-Freeze Governance v1`。第一版内部功能闭环已经形成，进入
  **Internal First-Version Functional Complete / Pre-Freeze Stabilization**；Runtime Registry exact 42冻结为internal
  v1 boundary。第43个Tool、新Windows Event schema与新analyzer改为post-v1 evidence-triggered，不再开放式扩张。
  governance focused=`19 passed`、backend full=`2733 passed / 3 skipped / 1 warning`，compileall/docs/diff通过；
  权威契约见`docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md`。
* 当前工程恢复点：只推进pre-freeze缺陷修复、可靠性收敛、治理一致性和有明确现场闭环证据的必要变更。
  `SerialReadBatchPolicy.REJECT`继续作为同一provider message第二个read ToolCall的安全默认，不代表整个Agent主路径
  不可用；设计105的一次candidate仍为`undetermined_from_bounded_v1`，不自动retry或启用serial batch。
  physical cross-host、真实客户Evidence、GitHub visibility/public identity/Human Ledger、code signing与public binary
  继续作为external或post-v1 Gate；不得把internal completion写成public release或release freeze。
* 前一完成切片：`Windows Authentication Failure-Then-Success Candidates v5`。现有第25/30个Tool保持input/version/
  SideEffects与fixed converter digest，output升级v5/native projection v4；只在exact computer/source IP/user context内
  关联严格早于success且300秒内的至少3条failure。focused=`303 passed / 1 warning`、backend full=`2728 passed /
  3 skipped / 1 warning`、frontend=`163 + 4 passed`、manifest=`5145/0/0/0`、portable full smoke=`exit 0`；candidate
  始终advisory，不形成session、credential compromise、account takeover或attribution。
* 更早完成切片：`Current-HEAD Source-only Readiness Refresh v2`。冻结source HEAD=`28e30fc`的private audit=
  `fail / 1 blocker / 105 manual / 85 warnings`；clean placeholder candidate=`0 blocker / 13 manual / 84 warnings`，
  source archive=`895 files / 0 forbidden`。这里的`105 manual`是private-history人工复核计数，不是live失败次数；
  public identity、human Ledger、remote CI与visibility未完成。
* 前一完成切片：`Windows Authentication Status Semantics v3`。现有第25/30个Windows Event/Native EVTX Tool的
  input、SideEffects、writer、Evidence/replay边界及fixed converter v2 digest不变，output升级为v3，只按validated
  canonical 4625 status/sub-status重算closed semantic；伪造semantic、Message/FailureReason/XML不进入authority，
  semantic不是credential verdict。focused=`48 passed / 1 warning`、related aggregate=`318 passed / 1 warning`、
  backend full=`2716 passed / 3 skipped / 1 warning`、UI=`163 passed`；fresh package component/Agent Runtime smoke、
  dedicated EVTX probe、portable full smoke、strict`5143/0/0/0`与hygiene均通过。未调用MiniMax，Registry exact 42与
  production `REJECT`不变；真实客户账号/Event/EVTX、全部NTSTATUS与session/burst未验证。
* 前一完成切片：`Native EVTX Structured Authentication v2`。现有第30个
  `windows_evtx_parse@1.0.0`输入和two-artifact/two-Audit/replay不变，output升级为
  `traceusb.windows_evtx_parse.v2`；fixed converter只对正确Security 4624/4625用禁用resolver的XML document
  读取closed EventData names，Runtime再验证Evidence/anchor/context/ID/closed values。focused=`19 passed / 1
  warning`、related=`304 passed / 1 warning`、backend full=`2702 passed / 3 skipped / 1 warning`、UI=`163 passed`；
  fresh package component=`pass`、manifest=`5142/0/0/0`、dedicated probe、portable full smoke与hygiene通过。未调用
  MiniMax，Registry exact 42与production `REJECT`不变；本机Security EVTX export不可用，真实客户验证未完成。
* 前一完成切片：`Windows Event Structured Authentication v2`。现有第25个
  `windows_event_analyze@1.0.0`输入不变，output schema升级为`traceusb.windows_event_analysis.v2`；只从正确
  Security context的4624/4625显式structured fields投影bounded认证观察，不解析Message/XML或返回credential
  material。parser=`21 passed`、related=`275 passed / 1 warning`、backend full=`2700 passed / 3 skipped /
  1 warning`、UI=`163 passed`；fresh package component=`pass`、manifest=`5141/0/0/0`、portable full smoke与
  hygiene通过，未调用MiniMax，Registry exact 42与production `REJECT`不变。
* 前一完成切片：`Safe Archive Local Header Consistency v2`。现有第37个
  `safe_archive_inventory@1.0.0` schema v2对central/local header与layout做bounded一致性检查；focused=
  `34 passed / 1 warning`、related=`419 passed / 1 warning`、backend full=`2696 passed / 3 skipped /
  1 warning`、fresh package manifest=`5140/0/0/0`、portable smoke/dedicated probe/hygiene通过。
* 更早完成切片：`File Sample PE Linkage v2`。现有第33个 `file_sample_analyze` output schema升级为
  `traceusb.file_sample_analysis.v2`，新增strict RVA-mapped PE import/export linkage；focused=
  `20 passed / 1 warning`、related=`537 passed / 1 warning`、backend full=`2681 passed / 3 skipped / 1 warning`，
  fresh package component/manifest/portable smoke/hygiene通过。
* 前一完成切片：`PowerShell SHA256 module independence v1`。7 个 standalone release/runtime/toolpack/media
  scripts已用local .NET streaming helper替换executable `Get-FileHash`；TShark/YARA-X从当前PowerShell
  `$PSHOME`绝对导入built-in Security module，保留原Authenticode判定。focused/exact=`84 passed`、related=
  `245 passed`、Windows PowerShell 5.1=`52 passed`、未归一化backend full=`2669 passed / 3 skipped /
  1 warning`。fresh package component=`pass`、manifest=`5138/0/0/0`、portable smoke/hygiene通过，未调用
  MiniMax。
* 前一工程恢复点：重新审计provider-free reliability/release backlog。105 live root cause仍为
  `undetermined_from_bounded_v1`；module-independence与本地同型projector修复都不构成provider retry授权。
  若后续另开live candidate，必须先独立冻结source/package preflight、single candidate与failure-code
  coherence Gate，并继续保持production `REJECT`；不得把既有结果写成semantic pass或root-cause proof。
* 前一完成切片：`Runtime projector failure coherence v1`。provider-free matrix修复distinct item/same-ms
  checkpoint误冲突及outcome-unknown后的failure-code coherence；source/package probe byte-identical，related=
  `106 passed`、backend full=`2625 passed / 3 skipped / 1 warning`、fresh package manifest=`5137/0/0/0`，
  component/smoke/hygiene通过。105 root cause保持unknown，production policy保持`REJECT`。
* 前一完成切片：`Findings-first diagnostics failure disposition v1`。双输入 hash-pinned strict CLI 已对
  上一 bounded live artifact + failed index 完成 provider-free classification；source/package byte-identical，
  SHA256=`71140f0d736a7ab788b35d67450f310ea1703951b1c079caed024a75609d79f4`。结论保持
  `not_reliably_finalized`、`outcome_unknown_no_replay`、failure-code mismatch 与
  `root_cause=undetermined_from_bounded_v1`；不猜 checkpoint collision、Claim side effect 或 cancel origin。
  focused + related=`190 passed`；fresh embedded package component/manifest=`5135/0/0/0`/portable smoke/
  hygiene 全部通过，未调用 MiniMax。
* 前一工程恢复点：provider-free deterministic Runtime fault matrix。按独立场景覆盖 projector exception
  after durable ToolCall、pending checkpoint same-millisecond collision、outcome-unknown no-replay 与
  durable/server failure-code coherence；只有 fault evidence 定位具体缺陷后才做最小 remediation。不得
  retry provider、放宽 finalizer、改变 prompt/provider protocol 或 production `REJECT`。
* 前一完成切片：`Findings-first diagnostics-aware finalizer v1`。versioned finalizer/preflight 已对
  completed semantic outcome exact 验证 Claim/terminal diagnostics、required terminal verdict 与
  failure-code parity，并拒绝 non-semantic outcome 伪造 diagnostics authority；historical finalizer
  不变。focused=`19 passed`、related=`254 passed / 1 warning`；source/package 四状态 preflight
  byte-identical，SHA256=`4292257ec540e1de5ed3dbf0e759591fb6bdd715a8bc73b31e713c0d79c3acdf`；
  fresh embedded package component=`pass`、manifest=`5132/0/0/0`、portable smoke 与 hygiene 通过。
  未调用 MiniMax，production policy 继续 `REJECT`。
* 前一工程恢复点：以独立切片冻结新的 single Findings-first semantic candidate。必须复用当前
  diagnostics-aware finalizer，保持唯一 candidate、无 retry/第二场景/prompt rerun/fallback；只有新的
  source/package preflight、health/manifest/component/hygiene 全部通过且只确认 Key 存在时才允许调用一次
  provider。candidate 无论 pass/fail/transport outcome 均由 versioned finalizer 分类后停止，不直接启用
  production。
* 前一完成切片：`Findings-first bounded semantic diagnostics v1`。quality evaluator 已新增两个
  `required=false`、read-only bounded projection：Claim outcome 只保留 validated enum/allowlisted
  warning/status/count，terminal scanner 只保留 closed surface/category/count 且 overflow fail closed；
  不改变 required verdict/authority。provider-free durable fixture、source/package byte parity、
  component、strict manifest=`5129/0/0/0`、portable smoke 与 hygiene 均通过；focused=`20 passed`、
  related=`232 passed / 1 warning`，probe SHA256=
  `159e5c08e24961acbad50d6e321eb38631b8d1ee1af039aabfc39ba2fb93c1a7`。未调用 MiniMax。
* 前一工程恢复点：新增 provider-free、versioned diagnostics-aware live finalizer/preflight，要求两个
  diagnostic check 的 exact key/type/enum/count/status relationship，并保持 historical artifact/finalizer
  不变。完成 source/package deterministic Gate 前不启动新的 live candidate、不修改 prompt/provider
  protocol、不启用 production。
* 前一完成切片：`Findings-first semantic failure disposition v1`。hash-pinned strict CLI 对唯一 live
  candidate 的 bounded artifact 做 provider-free classification：confirmed Claim authority=0；Review
  verified Claim parity=0 且 finding=0，因此 Review empty 是一致下游，不是已确认独立缺陷；terminal
  forbidden failure 未定位。source/package disposition byte-identical，SHA256=
  `e5409bfe64540b2a6de7b0f0295e1adf7560b43286801d7a5db1e223c1a0c1db`；focused=`19 passed`、related=
  `124 passed / 1 warning`；fresh embedded package component=`pass`、manifest=`5127/0/0/0`、portable
  smoke 与 hygiene 通过。未调用 provider，root cause 保持 `undetermined_from_bounded_v1`。
* 前一工程恢复点：bounded Claim outcome / terminal forbidden-category diagnostics 已由上述 v1 切片完成并
  supersede；旧 live artifact 仍保持 hash-pinned unknown，不 retroactively 补字段。
* 最新完成切片：`Findings-first live event handoff 语义重入 v1`。runner 同时注入 probe-only Gateway/
  Runtime diagnostics，accepted-but-unclosed 与 invalid/overflow/count/closure drift fail closed；新增
  versioned finalizer，历史 finalizer 不变。focused=`89 passed`、related=`410 passed / 1 warning`、
  full backend=`2541 passed / 3 skipped / 1 warning`；fresh embedded package component=`pass`、
  manifest=`5125/0/0/0`、portable smoke、source/package diagnostics+Oracle、health/hygiene 均通过。
  唯一 live candidate transport/handoff 完整闭合（6 Gateway request、5 durable ToolCall completed、
  Runtime=`completed/turn_terminal`），但 semantic evaluator 因 3 个 bounded check 返回
  `completed_quality_fail`。live bounded index status=`pass` 仅表示分类可靠，不是 semantic pass；
  生产 policy 继续 `REJECT`、Registry exact 42。
* 前一工程恢复点：provider-free semantic failure disposition 已由上述 v1 切片完成并 supersede。
* 最新完成切片：`Runtime Event-Stream Handoff Reliability v1`（Phase A；Sol targeted
  `PASS`，P0/P1/P2/P3=`0/0/0/0`）。finalizer 已关闭 event kind multiset/count 与 completed
  closure/failure-code fail-open，tail/sentinel 和 TurnDriver throwing-observer parity 直接通过真实
  projector seam。focused=`17 passed`、affected=`240 passed / 1 warning`、full backend=
  `2506 passed / 3 skipped / 1 warning`。fresh
  `dist/TraceUSB-runtime-event-handoff-remediation-v4` component=`pass`、strict manifest=
  `5123/0/0/0`、source/packaged probe/finalizer=`pass`、portable smoke=`exit 0`、post-smoke
  health/hygiene=`pass`；v4 index SHA256=
  `60C2E9F45D0BC967C3F98B38F12107C7FB951D2E2EC70BE0364E1050FB6A5022`，review fingerprint=
  `a330cef785f1c18172542a756f774ae183a6c0b10654b2abb62e5a5815ea3ec6`。
  Registry exact 42、生产 Runtime/Gateway/serial-read policy=`REJECT`，未调用 MiniMax；不扩大为
  真实客户、外部 Windows 10、SSD/physical cross-host、签名或 public binary。
* 前一工程恢复点：Runtime Event-Stream Handoff closeout 后重新审计 backlog；现已由上述 live event
  handoff 语义重入切片 supersede。
* 后续开发工作流采用 Sol-first：小型、强耦合、推理密集或安全关键工作由 Sol 端到端完成；只有
  frozen、substantial、low-coupling、机械重复且委派收益明确超过交接成本时才使用一个 Luna。
  broad/full acceptance 只在 feature/milestone 边界运行；Claude Code 仅用于用户允许的重大架构、
  产品范式、信任边界或大规模 UX/UI 决策。
* 当前切片：`Findings-first provider diagnostics v1` 的 deterministic Gate 与同一 Sol lineage targeted
  acceptance 均通过（strategy=`PARTIAL`，acceptance=`PASS`，P0/P1/P2/P3=`0/0/0/0`）；随后已按约束执行
  唯一一次 live candidate，结果为 `transport_failed`，语义未评估；已修复 finalizer
  硬编码 `provider_called=false` 的 P1，并加入 diagnostics/Oracle/preflight 状态与 source/package parity 校验、
  7 类篡改负向测试和 BOM-less UTF-16 测试。fresh package
  `dist/TraceUSB-findings-first-provider-diagnostics-v1` 的 component verifier=`pass`、manifest=`5946/0/0/0`、
  health/hygiene/runner-hash/artifact-scan/index=`pass`，focused=`139 passed`；证据索引为
  `build/live-validation/20260814-findings-first-provider-diagnostics-remediation-v2/evidence-index.json`。
  live 脱敏证据为 `build/live-validation/20260814-findings-first-provider-diagnostics-live-v1/live-quality.json`
  （SHA256=`b81ed6f8795006e59b691ab58c329b26a3e0d08665f9db813342162599560648`）；Run=`interrupted`、
  `failure_code=runtime_event_stream_failed`、`semantic_evaluator_entered=false`、`case_cleanup=true`、
  `outcome_unknown=0`、`automatic_retry=false`。post-live health/manifest/component/hygiene 全部通过。
  `scripts/finalize_live_provider_quality_evidence.py` 已生成 bounded `artifact-scan.json` 与
  `evidence-index.json`（均=`pass`；index SHA256=`c27ada82aea88f1e09d294c658bd4f5a7b4f3c76c2d4e0d5c13ca580868e963e`），
  component 原始 verifier 路径字段未进入 index。
  结果不得解释为语义质量失败、MiniMax 根因或生产启用；observer 默认关闭，不改变 production
  Runtime/Gateway/serial-read `REJECT`、Registry exact 42、Tool/DB/schema/authority/UI；不 retry、
  不跑第二场景、不做 direct Gateway canary。设计契约见 `docs/design/99_FINDINGS_FIRST_PROVIDER_DIAGNOSTICS_V1.md`。
* 最新完成切片：`Findings-first offline reliability remediation v1`。上一轮 Sol acceptance 的 P2/P3
  已由 Luna 直接修复：无效 acceptance 保持 `pre_acceptance`；shutdown/cleanup failure 重建完整
  bounded artifact；P0 matrix 只保留 2.0.18 canonical；smoke/manifest/health/hygiene transcript
  与 SHA256 已持久化。最终 runner focused=`42 passed`，受影响 Runtime/Agent=`164 passed / 1 warning`，
  source/package Oracle=`pass`，fresh embedded package
  `dist/TraceUSB-findings-first-offline-reliability-v2` 的 component verifier、portable smoke、
  one-shot preflight、health/hygiene 与 strict manifest=`5114/0/0/0` 均通过，source/package runner
  SHA256 一致。该周期未调用 MiniMax，生产 `REJECT`、Registry exact 42 与 `serial_read_batch_v1`
  disabled 保持；Sol review 原 verdict 为 `PARTIAL`，P2/P3 已有直接回归证据，不再重复 full review。
* 最新完成切片：`Agent Run Failure Guidance / Conversation Recovery UX v1`。生产 pure projector
  `traceusb.agent_run_failure_guidance.v1` 已接入 Run poll/history、AgentChatResponse、Console
  timeline/runtime panel 与 live quality probe；只读、Evidence/Case fenced、unknown code generic
  fallback、`automatic_retry=false`。backend core projector/API/Chat=`50 passed`（guidance 8 + Chat 30 +
  runs 12），expanded failure-guidance/probe/taxonomy=`77 passed`（probe 24 + taxonomy 3）；扩展 Runtime/Agent
  regression=`240 passed / 1 warning`；frontend UI-state=`163 passed`、
  case-fencing=`4 passed`、Vite/build/bundle、compileall、docs governance、diff check 均通过；fresh
  package `dist/TraceUSB-runtime-failure-guidance-conversation-v13` 的 component verifier=`pass`、
  portable smoke=`exit 0`、smoke 后 strict manifest=`5113/0/0/0`。Packaged Browser QA 证据为
  `build/release-hardening/runtime-failure-guidance-v1/browser-qa.json`，覆盖 synthetic failure
  Runs、zh-CN/en-US、390×844 与 1280×720 无横向溢出、controlled diagnostic 展开与 console
  error/warn=`0/0`。v13 使用最新 frontend asset；projection 只宣称 raw detail 不暴露/不包含，
  不把它扩写成 durable raw detail 未持久化。MiniMax 本周期不调用，生产 `REJECT` 不变。
* 最新 Runtime composition/start bounded diagnosis：已增加 server-owned 的 component、Gateway
  listener、MCP listener、config materialization、process initialize 阶段分类；live quality
  preflight 会先验证 packaged Agent Runtime sidecar，缺失/篡改在创建 Case 前 fail closed。
  deterministic probe=`scripts/probe_runtime_composition_diagnostics.py`，证据
  `build/live-validation/20260809-runtime-composition-diagnostics-v1/composition.json`，
  `status=pass`，SHA256=`FE881594B9C92D157B47E272A6A543E788707159FE05A99142C481F7A5EE9285`，
  六场景均通过 cleanup、owner/admission release 与 raw exception 不落盘检查，provider 未调用。
  这不能 retroactively 定位上一轮 live candidate；下一次 Gate 必须使用 fresh packaged
  `TRACEUSB_HOME`，生产默认仍为 `REJECT`。
* 最新 Findings-first reliability slice：通用单 ToolCall / Evidence-first planning contract 与
  deterministic replay Oracle 已完成 source/package synthetic Gate。Source Oracle=`pass`，affected
  focused=`75 passed`；fresh `dist/TraceUSB-findings-first-replay-v1` 的 Agent Runtime verifier、
  embedded portable smoke、packaged Oracle 与最终 strict manifest=`5096/0/0/0` 均通过；Oracle 已覆盖
  Claim/Review replay 后的 Claim/Audit/file parity。一次新的
  synthetic-only MiniMax-M3 positive candidate 在进入 provider/semantic evaluator 前以
  `planning_failed` / `runtime_composition_failed` 结束，durable ToolCall=`0`，因此 live semantic
  Gate 仍 blocked；生产 Gateway、Runtime composition 与 `SerialReadBatchPolicy` 继续 `REJECT`。
  下一周期若重开必须先独立诊断 Runtime composition/launch failure，不得重试 prompt 或把 Oracle
  当作 live quality pass。详细契约与证据见 `docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md`。
* 最新 transport candidate：`MiniMax 单 ToolCall compatibility v1` 已完成 L0 capability probe、
  L1 provider-native translator/golden、L2 direct Gateway canary 与一次 fresh packaged-sidecar
  Runtime canary。L0=`single_tool_use_observed`；L2=`live_transport_pass`；packaged Runtime
  `live_runtime_pass`，terminal Run/Artifact/Audit、恰好一次 `case_status_read`、cleanup、exact 42、
  portable smoke=`exit 0`、strict manifest=`5923/0/0/0`。证据与 SHA256 见
  `docs/design/88_MINIMAX_SINGLE_TOOL_TURN_COMPATIBILITY_V1.md`、
  `build/live-validation/20260809-single-tool-turn-*.json`。L4 Findings-first 两场景仍为
  `completed_quality_fail/planning_failed`，未形成 Evidence→Claim→Review/Report/Dossier 闭环；
  因此生产 Gateway、Runtime composition 与 `SerialReadBatchPolicy` 继续 `REJECT`，不启用 batch、
  不加 retry/fallback、不拆分或丢弃 ToolCall。下一步是独立 reliability + semantic slice，不把
  transport candidate 扩大为产品质量、真实客户或外部主机验证。
* 最新产品交付切片：`Case Delivery Workspace v1` 已完成 local/source/packaged synthetic Gate，收敛 Review、Final Report、Response Guidance、Offline Handoff 与 Integrity Download；fresh package `dist/TraceUSB-case-delivery-workspace-v1-final3` 的 portable smoke=`exit 0`、Agent Runtime verifier=`pass`、strict manifest=`5089/0/0/0`。Browser QA 证据为 `build/release-hardening/case-delivery-workspace-v1/browser-qa.json`，PDF UI 导出、Handoff 二次确认、双语和双视口无横向溢出均通过。
* 当前最新 remediation：Case Delivery Workspace v1 的 P1 remediation 已在源码、focused tests 与既有 packaged synthetic fixture 上完成；Case fencing、中央 Dossier/Trust refresh、unknown Run authority fail-closed 和 stale Handoff request consumption 均已实现。同一 Sol lineage 的唯一 `remediation_check` 已返回 `PASS`（P0/P1/P2/P3=`0/0/0/0`），本周期已收口为 `idle`。
* 最新 reliability recovery slice：`serial_read_batch_v1` 的 deterministic durable recovery /
  finalization fault matrix v1 已通过 source + disposable packaged child + actual pinned Runtime
  synthetic Gate。证据为
  `build/agent-runtime/serial-read-batch-durable-recovery-v1.json`=`pass`，required 全 true，覆盖
  Call1/Call2 persistence unknown、completed prefix、lease takeover/stale owner completion/finalize
  fencing、terminal checkpoint exact adopt、Audit mirror repair 与 cleanup；durable recovery=`6 passed`、
  recovery regression set=`274 passed / 1 warning`，Evidence JSON SHA256=`20A2E1D0752A30A9362596BB009610196F1E84540066177A5663FE6A2D0A93D4`。packaged v2 baseline rerun
  亦为 `pass`。compatibility 仍 disabled，Gateway 默认 `reject` 不变；真实 Runtime/backend/MCP
  process-kill 与 clean-launcher Gate 已在本地 synthetic 环境完成，但不因此启用正式策略。
* 最新 3B process/lifecycle remediation evidence：`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，
  SHA256=`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，`status=pass`，
  required=`13/13 true`。它覆盖 serial two-read durable cut-point、OS process identity/handle、
  stable clean-launcher process/port tree、post-kill latest production lease expiry/startup recovery；
  仅支持 local/source/packaged synthetic，compatibility 仍 disabled、默认 `REJECT`。
* Gate C candidate rehearsal 已通过；Gate D 在修复 Windows long-path cleanup、durable ToolCall
  ID 读取与 probe Oracle 后，一次 controlled synthetic-only MiniMax-M3 canary 已
  live_transport_pass：build/agent-runtime/live-serial-canary-20260809-cleanup-fixed-final/canary.json，
  两个 case_status_read 按 provider 顺序完成、Run=completed、terminal Artifact/Audit 与 cleanup 通过。
  随后 Gate E 的两个 Findings-first candidate 场景仍为 transport_failed/interrupted/runtime_error，
  未进入 semantic evaluator。因此 product composition 与 Gateway 继续 REJECT；不扩大 v1 catalog、不加
  retry/fallback，若未来重开必须是新的 reliability/compatibility slice。
* 最新 reliability candidate：`serial_read_batch_v1` 已完成 Stage A production dormant boundary
  与 Stage B 覆盖场景的 packaged synthetic candidate。最新证据为
  `build/agent-runtime/serial-read-batch-packaged-reliability-v2.json`=`pass`；覆盖 opt-in
  full-buffer/deferred emission、packaged default reject、buffer cancel/timeout、happy terminal、
  `outcome_unknown` barrier、replay 与 cleanup；真实 pinned Runtime unknown 场景只观察到首个
  call，第二个 call 未到达，Run=`interrupted` 且无 terminal Artifact。compatibility 仍 disabled，
  Gateway 默认 `reject` 不变。lease/persistence-loss、runtime/backend/MCP crash、terminal finalize
  fault 和 live MiniMax 仍未覆盖；未完成独立 Gate 前不得放宽正式策略。
  本周期同一 Sol round-4 `remediation_check`=`PASS`（P0/P1/P2=`0/0/0`）；该结论只收口
  dormant/reliability candidate，不启用 `serial_read_batch_v1`。
* 当前阶段：既有产品能力继续按 **P1 feature-rich release-candidate** 管理；第42个
  Runtime Tool `yara_x_scan`与First-Run Case Bootstrap & Authorization Scope v1均已
  完成source/package/portable/release-hardening Gate。First-Run已闭合strict Case
  create-only、durable bootstrap authority、双语首次启动、授权范围/调查目标、Evidence
  入口、AI Console prefill与真实Browser QA；Registry仍为exact 42，单Turn领域step
  budget仍为10。AI Investigation Console UX/UI v2 Wave A–D5、Offline Investigation
  Handoff v1、Deep PCAP与Clean Public History local builder/probe亦已完成；final public
  candidate、human Ledger与public identity仍未完成。权威checkout为`D:\Projects\TraceUSB`；
  仓库保持private，private history作为permanent archive。
* 当前动作：`Frontend UX Refactor v1` 已完成 local/source/packaged synthetic Gate；其后的
  `Conversation Surface v2` 已完成 source/local 收口，默认面以对话为主，复杂能力通过既有 Drawer 按需展开。
  按 Claude
  Code 建议把主区从长滚动列改为单 workspace，Composer/Run/Action 置于首屏，Situation 与
  supporting inspector 降级为只读审查面。未改 Backend、Runtime Registry、Tool 或
  Evidence/Claim authority。`Case Dossier Trusted Delivery Composition v2` 已完成
  local/source/packaged
  synthetic closeout；fresh backend=`2302 passed / 3 skipped / 0 failed / 0 error`，frontend
  UI=`150 passed`，portable/Agent Runtime smoke、strict manifest=`5067/0/0/0`、双语双视口
  Browser QA 与同一 Sol final acceptance=`PASS`。它只组合既有 authority，不修改 producer、
  Runtime Registry 或 DB authority。证据目录为
  `build/release-hardening/case-dossier-v2-20260804/`。UX fresh evidence 位于
  `build/release-hardening/frontend-ux-refactor-v1-20260804-final/`。不执行 live MiniMax、真实客户、
  Windows 10 外部主机、真实 SSD/physical cross-host、code signing、public binary 或
  remote/push/visibility；这些保持独立 Gate。

  2026-08-09 `Case Delivery Workspace v1` 已完成：默认 AI Console 不增加复杂常驻面，
  `ai-progress` inspector 提供 Review → Report → Response Guidance → Handoff 的显式交付顺序，
  Readiness 只读组合已有 authority，Handoff 保留二次确认，PDF/DOCX 结果展示路径与 SHA256。
  该切片不新增 Runtime Tool/API/schema/authority，不把 Response Guidance 变成自动处置；下一步
  继续维护 Findings-first / Case Dossier / conversation-first 体验，只有现场闭环无法由现有 Tool
  表达时才另立新 Tool 设计。

  2026-08-09 Case Delivery remediation 已完成实现并通过定向 Sol `remediation_check`：`frontend` case-fencing=`4 passed`、
  UI-state=`162 passed`、backend Case Delivery focused=`30 passed / 1 warning`、build/bundle、
  compileall、docs governance 与 diff check 通过；复用 `dist/TraceUSB-case-delivery-remediation-v3`
  的 component verifier=`pass`、portable smoke=`exit 0`、strict manifest=`5089/0/0/0`，Browser QA
  已观察 Handoff 二次确认和中央 Dossier 刷新；Sol verdict=`PASS`（P0/P1/P2/P3=`0/0/0/0`）。
  状态为 `idle`；不新增 Tool/API/schema/authority，不启用 serial-read。

  2026-08-15 已完成 `Current-HEAD Source-only Readiness Refresh v2`：冻结source HEAD=
  `28e30fced7521ab29332d401a82e065a8d0e0609` 的private audit=`fail / 1 blocker / 105 manual / 85 warnings`；
  offline single-root placeholder probe=`CPH-0d6ff8dab04a`，candidate audit=`manual_review_required / 0 blocker /
  13 manual / 84 warnings`，source-only/public surface与895-file archive Gate通过。该结果不代表final candidate、
  human Ledger、remote CI或visibility-ready。

* 路线原则：复用 Apache-2.0 开源 Codex CLI 的通用 Agent Loop，TraceUSB 保持 Investigation/Evidence/Audit/Command/Claim single-writer；产品定位为 AI 主控、Evidence-constrained、Human-as-Field-Interface。任何迁移、Golden Scenario 或开源发布声明必须来自可复核 evidence。需要外部介质、证书、真实厂商样本或新安全边界的目标继续显式标注。

## 2. 状态说明

* `done`：已有实现，并能在 `docs/design/22_P0_STATUS_MATRIX.md`、checkpoint、portable smoke 或 media verification 中找到证据；尚未进入生产迁移的 architecture spike 可以引用对应工作日志、focused/full regression 与 deterministic probe evidence。
* `active`：持续约束或正在维护的工程原则。
* `planned`：下一阶段可执行目标，尚未声明完成。
* `planned external`：目标重要但需要用户提供外部资源、真实介质、目标主机、证书或样本后才能完成。
* `deferred`：明确暂不做，需后续产品化决策、外部资源或新的安全边界。
* `deferred productization`：明确等产品化安全减法阶段再设计，不属于 Initial Full-Access Prototype。
* `deferred until external evidence`：在外部证据出现前只允许记录为缺口，不能声明完成。
* `pending decision`：用户已确认方向，但仍有会实质改变许可证、安全或发布边界的具体选择未完成；不得擅自固化。

## 3. 常驻不变量

| 目标 | 状态 | 说明 |
|---|---|---|
| Initial Full-Access Prototype | active | 当前默认profile不启用商业危险动作阻断、命令白名单或默认脱敏；`commercial_5a`只作为显式opt-in产品化能力。 |
| Evidence ID gated conclusions | active | confirmed fact 必须追溯到 Evidence ID；AI judgment、heuristic finding、blocker context 不能直接升级为事实。 |
| Fixed `TRACEUSB_HOME/cases` | active | P0/P1 固定使用当前移动硬盘目录下的 `cases`；不实现 external `cases_root`。 |
| Portable path recovery | active | 关键 artifact 同时记录绝对路径和相对 `TRACEUSB_HOME` 的相对路径。 |
| MiniMax secret boundary | active | UI、日志、报告、manifest、归档和文档不得展示 API Key 明文。 |
| Real evidence before release claims | active | release-hardening 结论必须来自 tests / build / smoke / checkpoint / media verification。 |
| Agent-first default interaction | active | 默认入口已转为 `AI Investigation Console`；现有页面保留为 inspector / viewer / settings。 |
| Bilingual product UI | done current frontend surface | Wave A/B完成Shell与Console，Wave C1–C4完成当前inspectors与Import/Egress；typed catalog、CJK全树guard和中英文browser QA通过。stable IDs、paths、hashes、status与security terms按契约保留原文。 |
| AI Investigation Console UX/UI v2 | done Wave D engineering scope | Wave D1/D2完成accessibility/contrast，D3完成synthetic portfolio，D4完成asset/dependency engineering review，D5完成runtime/build warning与bundle hygiene；完整WCAG、human license attestation、visibility和binary Gate不在完成声明内。 |
| Human-as-Field-Interface | active | Agent 自动化 durable context、Tool、Evidence/Task/Audit 和报告链；Operator 继续承担物理访问、设备操作、授权、事实确认和最终交付。 |
| Open-source release policy | active | 仓库采用 Apache-2.0；首次 GitHub 只公开源码。Root `LICENSE` / `NOTICE` 不替代第三方审计，仓库 visibility 仍需 public-readiness Gate 和用户最终批准。 |
| Commercial high-risk policy 5A | done opt-in | 设计、profile/classifier、V5 authority、中央Gate、Direct API、Runtime cross-Run exact retry、Quick Triage/fixed EVTX vetted路径、UI、Audit/replay/recovery和packaged synthetic process-kill Gate均已完成；默认Full-Access Prototype不变，真实客户/RBAC/签名/防篡改不在完成声明内。 |

## 4. 已完成基线

| 能力 | 状态 | 证据锚点 |
|---|---|---|
| Phase 0 branch reconciliation | done | Canonical branch `codex/phase0-integration-baseline`；reconciliation verdict 见 `docs/dev/PHASE0_BASELINE.md`。 |
| Phase 0 baseline verification | done | Runtime commit `8fe8381693c4d7a505f9cf5a60464855367aafca`；final checkpoint `logs/release_checkpoints/phase0-baseline-20260711/final/20260711T151932Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Phase 0 docs governance / final provenance gates | done | `logs/release_checkpoints/phase0-baseline-20260711/inputs/docs-governance.txt`（SHA256 `7300af3684188f45419bf3050aaf140d7ff451fc2c8db33af2a849b8030b1d6e`）记录 `docs_governance_status=pass`；`dist/releases/TraceUSB-Phase0-20260711/release_final_provenance.json`（SHA256 `ff555c72af648ba69e3682d2508de0abc01b08c3abd85b8fbc2c052ebe40d7b5`）记录 `release_manifest.json`（SHA256 `b7596425a3381197805843958f510d44779b75dfc42924cf1a51bfb792d01100`）引用的 pre-checkpoint `incomplete_evidence`（checkpoint SHA256 `002e3673e0c098e2ac2003978ef0a09360473efaafadd613a07051e4f5087ee8`）由 final checkpoint `release_candidate`（SHA256 `8f859a84de06d64b5aeea5b834745b43cbadaef5356e4e79db70fa370abc0a2b`）取代，且不修改 zip。 |
| Phase 0 media final provenance gate | done | `logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification-final-provenance.txt`（SHA256 `327975e5bf725343faaac058dc9b92fcd2105ccd5648efb8458ce4679b4afb36`）记录 `media_final_provenance_status=pass`、`media_final_provenance_final_conclusion=release_candidate`、`media_final_provenance_archive_sha256_matches=True`；仅为 simulated-media evidence。 |
| Phase 0 historical comparator negative evidence | preserved | `logs/release_checkpoints/phase0-baseline-20260711/negative-evidence/historical-comparator/TraceUSB-P0-20260704T064456Z/release-extract-smoke.txt`，SHA256 `ab0241dde77e5b86be06b2a8ce1946000931cc5721e5eaa276053419426e5f58`；记录 `POST /api/cases/CASE-20260704-RELEASE-SMOKE/exports/bundle` 的 HTTP 404 / `[WinError 3]`。Fresh Phase 0 package smoke 未复现，但不能覆盖该历史记录。 |
| P0 baseline release-candidate | done | `docs/design/22_P0_STATUS_MATRIX.md` 的 P0 release snapshot。 |
| Embedded portable runtime 与 relocation smoke | done | `runtime_kind=embedded`、`relocation_smoke_status=pass`、`manifest_verified=True`。 |
| Advanced Report Template / Polish v1 | done | `logs/release_checkpoints/p1-advanced-report-polish/20260701T175143Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Case Archive Export / Restore v1 | done | `logs/release_checkpoints/p1-case-archive-release/20260702T155645Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Case Archive List / Download Management v1 | done | `case_archive_list_status=200`、`case_archive_list_no_side_effect=True`、`case_archive_list_path_bounded=True`。 |
| Release Handoff UX / First-Run Validation v1 | done | `readiness_status=200`、`readiness_runtime_is_embedded=True`、`readiness_manifest_verified=True`、`readiness_no_key_leak=True`。 |
| First-Run Readiness Operator Guidance v1 | done | `operator_guidance[]`、Settings `Operator Guidance`；focused tests `5 passed, 1 warning`，UI-state `101 passed`，smoke contract 包含 `readiness_operator_guidance_present=True`。 |
| First-Run Case Bootstrap & Authorization Scope v1 | done local/source/packaged synthetic | `docs/design/64_FIRST_RUN_CASE_BOOTSTRAP_V1.md`；strict Case create-only、durable bootstrap Audit、双语 First-Run Experience、Evidence入口与 AI Console prefill 已完成。backend full=`2175 passed / 3 skipped / 1 warning`、UI=`141 passed`、build/bundle、clean embedded portable smoke、strict`5046/0/0/0`与双语双视口Browser QA通过；不代表真实客户、physical cross-host、code signing或public binary；objective recovery遵守Run History且不覆盖已有上下文。 |
| P1 | Bootstrap Investigation Objective Recovery v1 | done local/source | AI Console重开Case时等待Run History；只有无active/terminal Run、composer为空且无用户输入时才从durable bootstrap恢复`investigation_objective`。History error、已有Run、Case切换均不覆盖上下文；UI-state=`141 passed`、build/bundle通过，不新增Backend/Runtime Tool/MiniMax调用。 |
| P1 | AI Investigation Mission Control Read Projection v1 | done local/source/packaged synthetic | Case-bound `traceusb.mission_control.v1` read projection与`GET /api/cases/{case_id}/mission`；Notebook返回同一Mission snapshot，Console显示objective、phase/status、Evidence/Claim/Task/Command/Run/blocker coverage、authority warning和advisory next action。Mission focused=`5 passed / 1 warning`、Case/Notebook/packaging adjacent=`42 passed / 1 warning`、backend full=`2181 passed / 3 skipped / 1 warning`、UI=`142 passed`、build/bundle通过、clean embedded portable smoke=`5048/0/0/0`、Mission contract/Notebook一致性/no-side-effect通过；最终 packaged zh-CN `1280x720`与en-US `1440x900` Browser QA无横向溢出且console warning/error=`0/0`。不新增Runtime Tool、MiniMax调用、Command或Mission持久化；Windows 10 Guest、真实客户、physical cross-host、code signing/public binary仍未验证。 |
| 最新 P1 release checkpoint | done | `logs/release_checkpoints/p1-operator-checklist/final-20260703T125808Z/20260703T132030Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Release manifest final-checkpoint provenance | done | `dist/releases/TraceUSB-P0-20260703T125808Z/release_final_provenance.json`，`final_checkpoint_conclusion=release_candidate`，`archive_sha256_matches_manifest=True`。 |
| Release media verifier final provenance check | done | `logs/release_checkpoints/p1-operator-checklist/inputs-20260703T125808Z/media-verification-final-provenance.txt`，`media_final_provenance_status=pass`，`media_health_status=200`。 |
| Documentation / Governance deep review | done | `logs/claude_reviews/traceusb_deep_retrospective_20260703T153309.review.md`；本文件、`CURRENT_STATE.md`、`AGENTS.md` 和 operator workflow guide 已对齐深度复盘结论。 |
| Navigation Hints 后续治理复盘 | done | `logs/claude_reviews/20260703-late-governance-retrospective-review.md`；结论是先做文档治理和单机小切片，不为 Navigation Hints 单独重跑 release-level checkpoint。 |
| Documentation Consistency Check Script v1 | done | `scripts/check_docs_governance.py`；focused tests `backend/tests/test_docs_governance.py` 为 `3 passed`；CLI 输出 `docs_governance_status=pass`。 |
| Runtime Tool Boundary Drift Guard v1 | done | AST静态读取canonical Registry；五份current-facing文档exact count marker和Agent Architecture完整顺序fail closed。focused docs=`13 passed`、docs+build contract=`45 passed`、backend=`1644 passed, 1 warning`、UI=`113 passed`、build/docs/static通过；无Runtime变更，portable未重跑。 |
| Server-authoritative Bounded Conversation Context v1 | done local deterministic | 客户端只提交0–3个unique turn IDs；Backend复核current-Case terminal artifact/path/hash并真实注入Runtime。expanded focused=`67 passed, 1 warning`、分组backend full=`1659 passed`、UI=`113 passed`、build与pinned deterministic probe通过；未重跑portable/live provider/physical cross-host。 |
| Operator Guide / Checklist Order Consistency v1 | done | `docs/operator/OPERATOR_WORKFLOW_GUIDE.md` 的 `traceusb:operator_checklist_order` contract 与 `backend/app/services/notebook.py` 的 `_checklist_stage` 顺序一致；focused tests `5 passed`；CLI 输出 `operator_guide_checklist_order=pass`。 |
| Real SSD Handoff Checklist 文档 | done | `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`；focused tests `backend/tests/test_docs_governance.py` 为 `7 passed`；CLI 输出 `real_ssd_handoff_checklist=pass`。 |
| Investigation Workflow Guidance v1 | done | `GET /api/cases/{case_id}/notebook` 返回 `workflow_guidance`；release checkpoint `logs/release_checkpoints/p1-workflow-guidance/final-20260703T083800Z/20260703T090326+0000/checkpoint.json`，`conclusion=release_candidate`。 |
| Operator Workflow Checklist v1 | done | `GET /api/cases/{case_id}/notebook` 返回 `operator_checklist`；release checkpoint `logs/release_checkpoints/p1-operator-checklist/final-20260703T125808Z/20260703T132030Z/checkpoint.json`，`conclusion=release_candidate`。 |
| Operator Checklist Navigation Hints v1 | done | `operator_checklist.stages[]` 返回 `target_section` / `target_label` / `target_panel`；focused tests `7 passed, 1 warning`，UI-state `101 passed`，frontend build pass。 |
| AI-first 产品范式确认 | done | 用户 2026-07-04 明确确认默认入口应改为 `AI Investigation Console`；外部审查见 `logs/claude_reviews/20260704-chat-first-agent-review.md`。 |
| AI Investigation Console v1 | done | `POST /api/agent/chat`、`AIInvestigationConsole.tsx`、默认首页和 Agent turn artifact 已实现；focused tests `14 passed, 1 warning`，UI-state `104 passed`，frontend build pass。 |
| Agent Tool Registry v1 | done | Phase 1 registry 已开放 `case_status_read`、`scenario_load`、`evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate`；不做 UI macro，不自动执行 AI Direct Command。 |

## 5. P1 / Release-Hardening 目标

| 优先级 | 目标 | 状态 | 下一步 |
|---|---|---|---|
| P1 | 文档恢复锚点治理 | active | `AGENTS.md`、`CURRENT_STATE.md`、本路线图、状态矩阵和 operator docs 必须继续作为上下文压缩后的恢复锚点。 |
| P1 | GitHub Open Source Readiness | done source-only public / remote CI pass | Strategy A clean root `cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a`已发布到`tianrenu/TraceUSB-public`；首次backend run `31892593244`的5 failures由PR `#1`修复，remediation implementation commit=`2f17f21000d1a0da3abffaeb35a303f963a69eaf`，PR run `32440827300`与main push run `32561445778`三job均success。原private history未公开；binary、Release、tag、code signing与physical cross-host未完成。 |
| P1 | Case Dossier release-hardening fresh regression | done local/source; short subst relocation pass; long directory-mode fixture pass | 既有 Dossier evidence 保留 `build/release-hardening/backend-full-current-20260803.json`（predecessor code tree）；当前长路径 slice 的 fresh evidence 为 `build/release-hardening/backend-full-longpath-20260803.json`，collection=`2241`，aggregate=`2238 passed / 3 skipped / 0 failed / 0 error`。短 `build\fr-recovery2` + `CASE-20260803-R2` + `R:` subst fresh clean relocation=`pass`、cleanup=`True`；此前长路径 final-clean relocation4 继续保留为`failed/transient`，不改写为 fresh pass。 |
| P1 | Case Delivery Workspace v1 | done local/source/packaged synthetic | `docs/design/87_CASE_DELIVERY_WORKSPACE_V1.md`；UI-state=`160 passed`、Vite/build/bundle、fresh package `dist/TraceUSB-case-delivery-workspace-v1-final3` portable smoke=`0`、Agent Runtime verifier=`pass`、strict manifest=`5089/0/0/0`；Browser QA=`build/release-hardening/case-delivery-workspace-v1/browser-qa.json`。不扩大为 live MiniMax、真实客户、physical cross-host、签名或 public binary。 |
| P1 | Case Delivery Workspace v1 remediation | done local/source/packaged synthetic | Case-bound fencing、Handoff success 后中央 Dossier/Trust refresh、unknown/degraded Run authority fail-closed、stale `openExportRequest` consumption；frontend=`4 + 162 passed`、backend focused=`30 passed / 1 warning`、packaged remediation-v3 verifier/smoke/strict manifest=`pass / 0 / 5089/0/0/0`；同一 Sol lineage 定向 `remediation_check`=`PASS`（P0/P1/P2/P3=`0/0/0/0`）。 |
| P1 | Windows Extended-Length Directory-Mode I/O Hardening v1 | done local/source/packaged synthetic | `backend/app/core/io_paths.py` 接入 Case/SQLite/init/migration/Audit/read、Archive/Bundle/Artifact I/O；long-root archive round-trip 与 DB tests 通过；clean package=`dist/TraceUSB-longpath-hardening-final-clean`，portable smoke=`0`，post-smoke strict manifest=`5057/0/0/0`。`\\?\` 不进入 Manifest/Audit/Evidence authority；真实 SSD、physical cross-host 和 Windows 10 外部主机仍是独立 Gate。 |
| P1 | Review Consumer Trust Surface v1 | done local/source/packaged synthetic; Sol remediation acceptance PASS | API-only `GET /api/cases/{case_id}/reports/review/consumer` 已实现：从唯一 `report.review.saved` Audit 读取最新 Review JSON，复核 current-Case containment、size/SHA256/strict JSON/schema/Case/Review/Evidence 与既有 projection/verifier；bounded 400/404/409，no-side-effect，exact Runtime Registry=`42` 不变。受影响 focused shard=`195 passed / 1 warning`；compileall、docs governance、diff check、portable smoke=`0`、smoke 后 strict manifest=`5060/0/0/0`、fresh package `dist/TraceUSB-review-consumer-trust-remediation2-clean` 与 Agent Runtime smoke=`pass` 均通过。Sol targeted remediation_check=`PASS`，无 P0/P1 阻塞。设计见 `docs/design/72_REVIEW_CONSUMER_TRUST_SURFACE_V1.md`。 |
| P1 | Clean Public History Builder v1 | done local deterministic / external identity blocked | 当前冻结source HEAD=`28e30fced7521ab29332d401a82e065a8d0e0609`的probe=`CPH-0d6ff8dab04a`，candidate=`2d82a774ec8222cd2b33e3a28002b8038c082114`；tree/ls-tree/object-set exact、single root/1 ref/0 remote/strict fsck均通过；source archive=`895 files / 0 forbidden`。final identity/human Ledger/visibility仍为external Gate。 |
| P1 | Open Source Manual Review Ledger v1 | done | `traceusb.open_source_manual_review.v1`生成ignored pending template并消费exact Finding attestation；scope绑定HEAD/publish refs/scan parameters/manual set，accepted项保留可审计，requires-remediation形成reviewer-originated blocker，stale/tamper/tracked-path fail closed。它不处理history blocker或自动给出许可证法律结论。 |
| P1 | Third-Party Review Evidence Pack v1 | done | 当前 clean probe candidate fresh capture=`TPPY-b60ec79135d7`、pack=`TPRP-4eb1ff3fe75a`；Python=45、npm=157、tracked assets=5、npm missing-integrity=137、Python missing-license-metadata=22。pack blockers=0、manual=7，仍需人工许可证/归属复核；不自动给出法律结论或binary readiness。 |
| P1 | Open-source portfolio surface | done engineering-reviewed source draft | README架构/Golden Scenario/truth matrix、SECURITY、CONTRIBUTING、CODE_OF_CONDUCT、THIRD_PARTY_NOTICES、source CI与5张synthetic产品截图已完成；截图provenance/EXIF/icon/font工程复核完成。GitHub remote CI、authorized human Ledger与最终声明审阅仍属于visibility Gate。 |
| P1 | Open-source license selection / root baseline | done | 用户已确认 Apache-2.0，根 `LICENSE` / `NOTICE` 已建立。该完成项只关闭许可证选择和 repository baseline，不关闭 vendored source、Python/npm/Rust/binary、素材或 release payload 的第三方许可证审计。 |
| P1 | Public source / binary release split | active | 首次 GitHub 发布只公开源码，不附带 unsigned `TraceUSB.exe`、portable ZIP 或其他 Windows binary；code signing 不是源码公开前置条件，公开 binary 必须单独通过 SmartScreen、publisher identity、provenance、license 和 hygiene Gate。 |
| P1 | Customer-authorized MiniMax raw excerpts | done synthetic/package | Schema V6 authority、exact第26个`evidence_excerpt_share`、current-Case Evidence/category/TTL/quota、one-shot provider substitution、sent/outcome_unknown、API/AI Console与metadata inspector已完成；backend=`1611 passed, 1 warning`、UI=`113 passed`、portable full smoke与strict`4953/0/0/0`通过。真实客户Evidence、live provider、authenticated operator、通用DLP与provider retention仍未验证。 |
| P1 | Runtime Final Report Export v1 | done local/packaged synthetic | exact第27个`final_report_export`复用existing DOCX/PDF writer与verified Claim adapter；strict input、one ArtifactRef、existing Audit、replay/unknown/no-fact-side-effect已实现。focused=`285 passed, 1 warning`、backend=`1615 passed, 1 warning`、UI=`113 passed`、build、fresh pinned Runtime bridge、source/packaged report probes、egress regression、prototype full smoke与strict`4955/0/0/0`通过。真实客户报告、approval/signature/custom template/RBAC/cross-host未验证。 |
| P1 | Runtime Evidence Timeline Read v1 | done local/packaged synthetic | exact第28个`timeline_read`复用existing Timeline builder；explicit Evidence Gate、source/time/order/limit、inclusive window、Coverage、secret/path/raw boundary、read-only与completed replay已实现。focused=`250 passed, 1 warning`、backend full=`1622 passed, 1 warning`、UI=`113 passed`、build、source/packaged probes、fresh pinned Runtime、prototype full smoke与strict`4958/0/0/0`通过。真实客户Evidence、physical cross-host与RBAC未验证。 |
| P1 | Runtime Evidence Traceability Read v1 | done local/packaged synthetic | exact第29个`traceability_read`复用existing Evidence Traceability聚合；1–10 explicit Evidence authority、integrity Gate、bounded Graph/Command/Task/Audit linkage、per-relation Coverage、secret/path/raw/Command/Audit-details/Graph-properties boundary、read-only与completed replay已实现。focused=`291 passed, 1 warning`、backend full=`1627 passed, 1 warning`、UI=`113 passed`、build、source/packaged Traceability/Timeline/report/egress probes、fresh pinned Runtime、prototype full smoke与strict`4961/0/0/0`通过。真实客户Evidence、RBAC与physical cross-host未验证。 |
| P1 | Agent Run History v1 | done local/packaged synthetic | `GET /api/agent/runs`以read-only connection bounded列出current-Case Runtime Runs；terminal result复用durable artifact/hash mapper，invalid authority显式degraded；AI Console刷新恢复terminal turns、active Run与History turns，最近3轮继续作为bounded context。expanded focused=`137 passed, 1 warning`、backend full=`1632 passed, 1 warning`、UI=`113 passed`、build、clean embedded portable full smoke与strict`4962/0/0/0`通过；不新增Tool或领域side effect。真实客户调查与physical cross-host未验证。 |
| P1 | Commercial high-risk action policy 5A | done opt-in | 普通读取/采集自动执行，改变主机状态须exact one-use approval；UI、Runtime/Direct、Audit/replay/recovery、packaged synthetic process-kill与strict portable Gate已通过。当前Full-Access Prototype默认不变；真实客户主机、authenticated operator/RBAC与tamper-resistant enforcement仍属后续。 |
| P1 | Human-AI Investigation Reference Workflow | done | `docs/design/26_HUMAN_AI_INVESTIGATION_WORKFLOW.md` 已完成匿名产品研究抽象、动态 phase concepts、七条不变量和能力映射；真实复盘不是 TraceUSB Evidence。 |
| P1 | Finding Semantics v1 | done | `traceusb.claim_projection.v1` 与旧四字段 durable input 保持 exact；显式完整 `finding` 生成 v2。四类 category、category-specific disposition、Coverage、Report 分组、Review structured findings 与 Graph v2 properties 已贯通；focused `88 passed`、backend full `1409 passed`、UI-state `107 passed` 与 build 通过。 |
| P1 | Operator Field Action composition | done | 以现有 `task_create` optional `traceusb.field_action.v1` 补足 structured instruction；Request Pack 验证 durable ToolCall/Audit authority，现场返回仍走 staged Evidence import 与 Evidence-gated resume；不新增 Tool、表或状态机。focused aggregate `59 passed`，backend full `1413 passed, 1 warning` 已通过，frontend UI-state `107 passed`、build、clean portable rebuild/full smoke 与 strict manifest 已通过。 |
| P1 | Deterministic analyzer Runtime Tool exposure first wave | done | NAT Trace与Triage Correlation已分别完成typed input、ToolOutcome、Evidence Gate、replay和portable smoke；其他analyzer如需暴露，继续作为独立Phase 2切片。 |
| P1 | Runtime NAT Trace Analyze Tool v1 | done | explicit 1–20 Evidence scope、pre-analysis Evidence Gate、`commit=false`、bounded no-raw-row projection、read-only exact replay、secret rejection与19-tool contract已实现；focused `364 passed`、backend `1418 passed`、UI `107 passed`、clean portable smoke与strict `4917/0/0/0`通过。 |
| P1 | Runtime Triage Correlation Analyze Tool v1 | done | explicit Windows Evidence scope、canonical IPv4 query hints、no Graph/Command authority、bounded projection、tamper/source/secret fail-closed与exact replay已实现；post-review focused=`261 passed`、backend=`1427 passed`、UI=`107 passed`、clean portable smoke与strict`4918/0/0/0`通过。 |
| P1 | Case Archive Restore Windows long-path hardening | done | extract/verify/cleanup文件I/O使用Windows extended-length path但保持普通路径containment校验；Case Archive focused=`25 passed`、backend=`1428 passed`，原失败长Case ID portable full smoke与strict`4918/0/0/0`通过。 |
| P1 | Human-AI Field Investigation Golden Scenario | done | `human-ai-field-ir-001`使用12类Evidence/15 files与exact 10 ToolCalls，覆盖共享出口、历史Evidence gap、typed no-hit/control analyzer、独立风险、volatile Evidence loss、query refinement、unresolved attribution、durable reopen和Review/Report边界；focused=`78 passed`、backend=`1436 passed`、UI=`107 passed`、portable strict=`4935/0/0/0`。 |
| P1 | 最新 P1 release checkpoint | done | exact 25-tool full Gate与F:真实SSD同主机Gate已完成：`logs/release_checkpoints/real-ssd-20260726-current/real-ssd-final/20260726T064855Z/checkpoint.json`，`conclusion=release_candidate`；backend=`1528 passed, 1 warning`、UI=`108 passed`、portable strict=`4947/0/0/0`、direct Runtime/relocation/package/extract/真实launcher Runtime均pass。 |
| P1 | Release manifest final-checkpoint provenance | done | `TraceUSB-P0-20260726-REALSSD-CANDIDATE` archive SHA256=`d5ea168f71539c5f022f20bf07c1bd45be11ce3a87c6d2ca2f04fe7df07a768d`；real-SSD-aware `release_final_provenance.json` SHA256=`5cd6c7dbceb016582fb5451cf6e563dcdc39eb61a7ec32c7e4236e3fc44275ad`，记录final checkpoint supersedes package-time incomplete checkpoint且不修改zip。 |
| P1 | Release media verifier final provenance check | done | D:维护机基线与F:真实SSD上的逐文件SHA256、fresh extraction、embedded runtime/backend、manifest、health/home/cleanup均通过；F:最终`Healthy / OK / NOT Dirty`。该证据仍不是cross-host pass。 |
| P1 | Investigation Workflow Guidance v1 | done | 已实现为 Notebook 内 `workflow_guidance`，并通过 backend full tests、embedded portable smoke、relocation smoke、release package、media verification 和 final provenance sidecar 校验。 |
| P1 | Operator Workflow Checklist v1 | done | 已实现为 Notebook 内 `operator_checklist`，以 done / active / pending / manual_check 展示操作员端到端阶段；已纳入最新 release-level checkpoint。 |
| P1 | Operator Checklist Navigation Hints v1 | done | 已为 Checklist stage 增加 read-only navigation hints，左侧导航新增 Notebook，Checklist 可滚动到现有工作台；尚未纳入新的 release-level checkpoint。 |
| P1 | Navigation Hints 后文档治理收口 | done | 已刷新 `CURRENT_STATE.md` 和本路线图，明确 Navigation Hints 是 focused verified、暂不单独 checkpoint，并给出下一批单机小切片排序。 |
| P1 | Operator Guide 与 Checklist 顺序一致性 | done | 已在 operator guide 中加入机器可读 stage order contract，并由 `scripts/check_docs_governance.py` 验证其与后端 `operator_checklist.stages[]` 顺序一致。 |
| P1 | 文档一致性检查脚本 | done | 已实现 `scripts/check_docs_governance.py`，检查核心治理文档中的阶段、deferred、release claim 和真实 SSD 缺口表述；后续文档收口或 release-hardening 前应运行。 |
| P1 | First-Run Readiness 指引增强 | done | 已在不改变 readiness 只读边界的前提下，加强 Settings / operator docs 对首次运行、handoff 和 Notebook checklist 的指引。 |
| P1 | Real SSD Handoff Checklist 文档 | done | 已准备真实 SSD / 跨主机验证 checklist，列出用户拿到真实介质和目标机后应执行的命令、输出文件和 evidence keys；不把它写成已完成验证。 |
| P1 | AI Investigation Console v1 | done | 默认首页已改为对话主控；Phase 1 Agent Coordinator、窄 Tool Registry、tool call cards、Evidence / artifact chips 和 Agent smoke keys 已完成 focused verification。 |
| P1 | Agent Tool Registry v1 | done | 已开放 `case_status_read`、`scenario_load`、`evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate`，不做 UI macro，不自动执行 AI Direct Command。 |
| P1 | Durable InvestigationRun Task 1–5 baseline | done | `d6edd74` 已包含 migration、domain、store、CaseSnapshot/Evidence Gate 和 typed Planner/Tools；不代表 Durable Coordinator 已完成。 |
| P1 | Task 6 Durable Coordinator snapshot | preserved | `codex/task6-durable-coordinator-snapshot@b4a09fd`，聚焦测试 `234 passed, 1 warning`；只作为 No-Go 回退。 |
| P1 | Codex CLI-derived Runtime Architecture Spike | done | Task 1–8 已完成，Task 8 为 GO；权威 evidence freeze 是 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。GO 不表示生产 API 或产品 release 已迁移。 |
| P1 | Spike Task 1–2 source/build/capability baseline | done | Pinned source audit、Windows runtime build、component provenance、stable default stdio round trip、bounded manifest 和 disabled Tool rejection 已通过；未接入 MiniMax 或生产 API。 |
| P1 | Spike Task 3 MiniMax protocol golden contract | done | Typed Responses 子集、Anthropic request/SSE translation、Tool continuation 和 secret-free errors 为 `30 passed`；fixture 是 sanitized synthetic，尚无 live MiniMax network round trip。 |
| P1 | Spike Task 4 stable MCP / Case binding | done | Case/Run/runtime-bound capability、两个 TraceUSB MCP Tool、Origin/notification/threadpool transport contracts、resource exact fail-closed 和 strengthened real pinned runtime 6-request probe 已通过；expanded focused `120 passed`、backend full `940 passed`、docs governance/compile/diff check 均通过。正式 `/api/agent/chat` 未迁移；既有 `/api/commands/run` additive 增加 `audit_id`，Command child env 全局排除 MiniMax/MCP secret 且不改写原始 Evidence bytes。真实 MiniMax network、durable run projection 和 crash/replay 未声明完成。 |
| P1 | Spike Task 5 preflight: model-visible Command result | done | Strict ToolOutcome 已提供 secret-safe bounded `stdout_preview` / `stderr_preview` 和 byte/truncation/encoding metadata，原始 Evidence bytes 不改写；Command schema 180 秒、MCP deadline 240 秒、margin 60 秒。Expanded focused `127 passed`、backend full `947 passed`，真实 pinned runtime probe 的指定 output marker、exact outcome 与 deadline checks 全部通过。 |
| P1 | Spike Task 5 runtime projection / recovery | done | schema V2、runtime call correlation、动态 Step/attempt、UUID + generation + lease/heartbeat、completed exact replay、Command chain reconciliation 与 deterministic terminal Artifact/Audit 已完成。Focused `311 passed`、backend full `1123 passed`；fresh durable/capability probes 均 pass。8 个 cut point 是 deterministic contract / abstraction-restart coverage，不是 OS process-kill matrix；live MiniMax 与真实 process-kill 仍未验证。 |
| P1 | Spike Task 6 Claim Gate | done | `claim_propose`、runtime/durable source alias、Evidence Gate、durable Claim projection、store-backed verified Report/Graph input adapter、canonical Home authority、caller-forgery/TOCTOU rejection、authority unavailable 与 Audit orphan fail-closed 已实现；无 durable Projector 的旧 Bridge 隐藏 Claim。Claim focused `39 passed`、MCP Tool focused `70 passed, 1 warning`、邻接 `171 passed, 1 warning`、legacy focused subset `28 passed, 1 warning`、build contract `31 passed`、backend full `1182 passed, 1 warning`；fresh pinned runtime 7-request/3-step Claim probe pass。独立提交边界已完成；不代表 legacy surfaces 或正式 API 已迁移。Full-Access Command residual risk 已由 Task 8 仅在受控原型边界有限接受。 |
| P1 | Spike Task 7 Sidecar Packaging / Launcher | done | Versioned sidecar、完整 release provenance、静态 allowlist staging、host environment allowlist、Windows Job Object、12/12 real launcher markers、extract/relocation 和 release cleanup 均通过。对比 smoke：cold start `1508 -> 2598 ms`（delta `+1090`），launcher peak WS `132530176 -> 140656640` bytes（delta `+8126464`），runtime probe peak `227229696` bytes（baseline `0`），portable tree `169168604 -> 441574251` bytes（delta `+272405647`）；release ZIP SHA256 `43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`，大小 `157776637` bytes。Fresh extracted strict manifest `4871` entries、0 missing/mismatch/unexpected，component strict verifier pass；forbidden/mutable non-`.keep`/probe/reparse 均为 0，agent exact 6，release 顶层 6 文件/0 目录。Windows 尾随点/DOS reserved device `ReleaseName`、空 forbidden directory、SourceHome/Checkpoint overlap、junction clean-delete 和 browser-open cleanup 已 fail-closed 验证；11 个 shipped implementation/design/provenance 文件 repo/portable/ZIP 逐哈希一致。Artifact-specific 数值只保存在 ZIP 外；focused `156 passed`、backend full `1206 passed, 1 warning`，其余 build/compile/parser/docs/diff/secret Gate 均通过。Checkpoint 仍为 `incomplete_evidence`，不是 Task 8 Go。 |
| P1 | Spike Task 8 Go/No-Go Evidence Freeze | done | 决策为 GO，只允许另写 production migration design/plan。Fresh source audit、strict sidecar verifier、ZIP SHA256、focused `219 passed, 1 warning`、backend full `1206 passed, 1 warning` 与 docs governance 通过；Full-Access residual risk 只在受控原型边界接受。 |
| P1 | Codex Runtime Production Migration M0–M5 | done | Facade、per-Run host、live Command→Claim、crash recovery、verified Claim surfaces、async polling、Runtime UI、default=`codex_runtime` 与本机 portable/release reverification 已完成；M5 final checkpoint 为 `logs/release_checkpoints/m5-default-runtime/final/20260722T053118Z/checkpoint.json`，结论 `release_candidate`。 |
| P1 | Runtime Investigation Tools v1 | done | 正式 Runtime 已开放 Evidence Search、Notebook、Investigation Review 与 Final Report Draft；7-tool manifest、10-step、portable artifact hash/Audit、replay/unknown-outcome、pinned deterministic、live MiniMax 与 portable smoke Gates 均通过。 |
| P1 | Runtime `write_case` Tools v1 | done | `task_create/task_block/task_resume`、10-tool boundary、Task/Audit transaction、Evidence-gated resume、pinned/packaged Runtime、live MiniMax、portable smoke 与 full regression 已通过。 |
| P1 | Runtime staged attachment Import v1 | done | Case-bound staging API、AI Console upload、`staged_attachment_list/evidence_import_staged`、12-tool manifest、opaque handle、claim/adoption、tamper/Evidence Gate、replay/unknown-outcome、pinned/live/packaged 与 portable Gates 已通过；10-step budget 不变。 |
| P1 | Runtime Task lifecycle transition v1 | done | `task_transition`、13-tool manifest、Evidence-gated completed、reasoned failed/restart、current-Run-only excluded、Task/Audit transaction、replay/unknown-outcome、pinned/live/packaged 与 portable Gates 已通过；10-step budget 不变。 |
| P1 | Evidence-backed Graph hypothesis commit v1 | done | `graph_hypothesis_commit`、14-tool manifest、current-Run Claim authority、commit-time Evidence Gate、advisory Graph/Audit transaction、replay/conflict/unknown-outcome、UI refs、pinned/live/packaged 与 embedded portable Gates 已通过；10-step budget 不变。 |
| P1 | Advisory Graph invalidation reconciliation v1 | done | `reconcile_case_runtime_graph()`、confirmed→advisory fail-fast、full authority/state revalidation、owned projection deletion、ambiguous edge preservation、deterministic Audit、mirror repair、replay/concurrency 与 sync/async callback 已完成；focused `39 passed`、backend full `1357 passed, 1 warning`、UI `104 passed`、frontend build、embedded portable rebuild/smoke 与静态 Gates 均通过。 |
| P1 | Runtime staged attachment batch Import v1 | done | `evidence_import_staged_batch`、15-tool manifest、1–8 unique handles、256 MiB bound、preflight/partial/unknown、per-item Audit、single compatibility、unknown replay no retry 已实现；focused/contracts `223 passed, 1 warning`、backend full `1368 passed, 1 warning`、UI/build/static、pinned/live/packaged与embedded portable Gates均通过。 |
| P1 | Conversation Attachment Intake UX v1 | done source/local synthetic + remote PR PASS | Console支持clipboard file/image、普通文本paste、Drag & Drop、multiple picker、2-concurrent queue、8 files/256 MiB、partial failure与explicit Archive/Bundle/Ruleset ZIP intent；复用既有attachment/upload-bundle authority，pending时阻止Send。UI=`165`、case-fencing=`4`、build/bundle、backend=`13+33`与双语双视口Browser QA通过；PR `#4` run=`32640441729`全绿并merge=`e8fb112`。OS file drag browser E2E仍pending。 |
| P1 | Beginner Evidence-Backed Result Summary v1 | done source/local synthetic | latest Turn默认展示same-Case/same-Run item-level confirmed与advisory Findings，Turn narrative仍advisory；existing Evidence API提供filename，invalid/duplicate filename fail closed，opaque authority保留在技术详情。UI=`176+6`、build/bundle、backend=`44 passed / 1 warning`及双语双视口Browser QA通过；no provider/Command/auto-action，未push/remote CI。 |
| P1 | Investigation Next Step Strip v1 | done source/local synthetic | 默认展示current phase、唯一下一步与single CTA；Case/error/unknown/decision/Run/material/blocker/delivery deterministic fail closed，CSS computed order、stable live region/focus、chat/nested Run/poll/decision Case fencing、latest-read epoch与mutation loading ownership均已修复。UI=`173+6`、build/bundle、backend=`43 passed / 1 warning`及双语双视口Browser QA通过；未调用provider/Command，未push/remote CI。 |
| P1 | Runtime conversational confirmation v1 | done | `confirmation_request/confirmation_status_read`、case-local resolve API、AI Console cards、cross-Run barrier/continuation、exact 17-tool contract与write-lock authority复核已完成；focused/full backend、UI/static、pinned/live/packaged、embedded portable与source hash Gates均通过。 |
| P1 | Runtime Case Evidence Bundle Export v1 | done | `case_evidence_bundle_generate`、strict EmptyInput、Runtime-only pre-write bounds、3 ArtifactRefs、manifest-only Raw Evidence、snapshot/replay/unknown与exact 18-tool contracts已实现；focused/full/UI/static、pinned/live/packaged、embedded portable、strict hygiene与source hash Gates均通过。 |
| P1 | Case Evidence Bundle History Inspector v1 | done | 独立history service、list/download API、unique Audit authority、download-time SHA256、per-item degradation、relative-path-only response与Notebook inspector已实现；focused `64 passed, 1 warning`、backend full `1403 passed, 1 warning`、UI `107 passed`、clean embedded portable/full smoke、strict `4912/0/0/0` manifest与10个随包source hash均通过。 |
| P1 | Runtime M6 legacy cleanup | planned external | 仅在真实 field-validation window 达到约定试点次数且无 P0 defect 后执行；当前继续保留 `TRACEUSB_AGENT_BACKEND=legacy_deterministic` 部署级 rollback。 |
| Final external acceptance | 真实 SSD / 跨主机 handoff evidence | 产品完成后的用户自测（不属于当前开发 Gate） | F:同主机与Windows 10 VMware Guest均已通过；当前只支持`virtual-host / cross-OS-instance verified`。用户有可用电脑和时间后再执行不同物理Windows主机验证；该自测不阻塞主体开发、source-only开源准备或求职作品集建设。 |
| P1 | Operator workflow guide polish | active | 继续维护 operator docs，但不再把“让用户知道点哪里”作为主产品方向；后续应服务于 AI Console 和 inspector 工作流。 |
| P1 | Agent Tool Expansion / Phase 2 后续 | frozen for internal v1 / post-v1 evidence-triggered | Runtime Registry exact 42已覆盖第一版核心闭环并冻结；完整清单和authority边界见`docs/design/25_AGENT_ARCHITECTURE.md`。第43个Tool只能由现有42个Tool无法处理的真实现场闭环缺口、独立设计和验收证据重新触发。不得把query/negative observation、status semantic、structured authentication observation、failure-burst/failure-then-success candidate、Timeline/Traceability linkage、parse/collection success、authorization/transfer、Request Pack、IOC candidate、file-sample/DNS/PCAP/Authenticode/OCR/Registry/YARA heuristic或match、host/persistence snapshot或aggregate当作attack、session、credential compromise或incident attribution confirmed fact。 |
| P1 | Runtime Static File Sample Analyze Tool v1 | done | `file_sample` binary-safe import与第33个read-only Tool已实现；stdlib计算hash、bounded PE/entropy/overlay/certificate-table metadata与printable-string IOC candidates，不执行样本、不调用外部服务、不写领域状态。backend full=`1717 passed, 1 warning`、UI-state=`124 passed`、build/bundle、Agent Runtime、既有packaged probes、clean embedded portable full smoke与strict manifest=`4990/0/0/0`通过。 |
| P1 | Runtime DNS Log Analyze Tool v1 | done local/packaged synthetic | `dns_log` path/upload/paste/staged import与第34个read-only Tool已实现；bounded UTF-8 CSV/JSONL、Coverage、aggregate、canonical domain/IPv4 exact hint、NXDOMAIN、0-hit truthfulness、no-raw/no-verdict与read-only已验证。focused=`277 passed, 1 warning`、backend full=`1734 passed, 1 warning`、UI=`125 passed`、build/bundle、clean embedded portable、Agent Runtime、7个既有packaged probes、full smoke与strict`4992/0/0/0`通过。真实客户DNS、vendor plain text、PCAP payload DNS、DoH/DoT与live MiniMax消费未验证。 |
| P1 | Runtime IOC Candidate Promotion Tool v1 | done local/packaged synthetic | exact第32个Tool只允许把一个current-Case Evidence `ioc_summary`中的exact candidate提升为Graph `ClueNode(status=candidate)`；Evidence Gate、Graph/Audit原子transaction、merge、replay、collision和unknown-outcome已实现。focused=`335 passed, 1 warning`、backend full=`1695 passed, 1 warning`、UI=`123 passed`、build/bundle、source/package dedicated probe、六个existing packaged regressions、fresh pinned Runtime、portable full smoke与strict`4985/0/0/0`通过。不证明IOC恶意性、真实客户Evidence、RBAC、code signing或physical cross-host。 |
| P1 | Runtime IOC-to-Conclusion Golden Scenario v1 | done local/packaged synthetic | 不新增Tool；真实pinned Runtime固定7步完成staged Evidence、candidate promotion、typed correlation、confirmed independent Finding、Graph reconciliation、Review与brief Report。candidate保留且不生成恶意性/感染/incident attribution/source-host归因。Golden focused=`339 passed, 1 warning`、test harness=`92 passed`、backend full=`1707 passed, 1 warning`、UI=`123 passed`、source无live key async Command exactly-once、clean embedded build、packaged Agent Runtime/Golden/full smoke与strict`4988/0/0/0`通过。test provider不进入正式MiniMax路径。 |
| P1 | Runtime Customer Request Pack Generate Tool v1 | done local/packaged synthetic | exact第31个Tool复用existing Request Pack writer，把blocking Task / structured Field Action投影为current-Case Markdown/JSON advisory artifacts；strict EmptyInput、system-secret redaction、portable Artifact/Audit authority、completed replay、post-write unknown与no-fact side effect已完成。focused=`334 passed, 1 warning`、backend full=`1685 passed, 1 warning`、UI=`123 passed`、build/bundle、source/packaged dedicated probe、五个packaged regression probes、fresh pinned Runtime、portable full smoke与strict`4981/0/0/0`通过。未验证客户实际收发、真实客户Evidence、RBAC、code signing或physical cross-host。 |
| P1 | Runtime Native EVTX Parse Tool v5 | done local/source/packaged synthetic | v1 current-Case `.evtx` authority、two derived artifacts/two Audits、completed replay、post-write unknown与no-confirmed-fact保持；v2 fixed converter、v3 closed status semantic与v4 bounded burst保持；v5根据最多64个Runtime-revalidated 4625/4624 observations，在exact computer/source IP/user context内独立重算strict failure-before-success 300秒/minimum 3、32/16上限的advisory candidate。focused=`303 passed / 1 warning`、backend full=`2728 passed / 3 skipped / 1 warning`、UI=`163 passed`、fresh package component/probe/full smoke/strict`5145/0/0/0`通过。candidate不是session、password guessing success、credential compromise、account takeover、恶意性或归因结论。本机Security export不可用；真实客户EVTX、cross-platform parser、LogonId/session reconstruction、RBAC、code signing与physical cross-host未验证。 |
| P1 | AI Investigation Console UX/UI v2 Wave A | done frontend foundation | typed `zh-CN | en-US` catalog、中文默认与fail-safe persistence、Ant Design/HTML locale同步、全局Shell和Console首屏重构已完成；UI-state=`114 passed`、build、中英文双分辨率browser QA通过。未改Backend/Runtime/Tool/Evidence Gate/5A/portable；全产品双语仍未完成。 |
| P1 | AI Investigation Console UX/UI v2 Wave B | done console workbench | Run stream、Turn inspector、Action rail、Console完整copy catalog与Confirmed/Evidence/Advisory/Blocker/Approval/`outcome_unknown`视觉语义已完成；UI-state=`115 passed`、build、中英文browser QA通过。未改Backend/Runtime/Tool/Evidence Gate/5A/portable；Wave C仍未完成。 |
| P1 | AI Investigation Console UX/UI v2 Wave C1 | done partial inspectors | Evidence Search、Graph、Report与Settings typed catalog、CJK source guard和中英文`1280×720`overflow QA完成；UI-state=`115 passed`、build/docs governance通过。Notebook、Command与其余产品页面尚未完成，不能声明Wave C或全产品双语完成。 |
| P1 | AI Investigation Console UX/UI v2 Wave C2 | done partial inspectors | Notebook、Command、Command Output与Artifact Viewer typed catalog、CJK source guard和中英文`1280×720`overflow QA完成；UI-state=`116 passed`、build通过。Dashboard、Import、NAT、Recommendations等页面尚未完成，不能声明全产品双语完成。 |
| P1 | AI Investigation Console UX/UI v2 Wave C3 | done partial inspectors | Dashboard、NAT、Recommendations typed catalog、默认Focus locale同步、侧栏active-section修复及中英文`1280×720`QA完成；UI-state=`117 passed`、build通过。Import/Field Mapping/Egress仍待迁移。 |
| P1 | AI Investigation Console UX/UI v2 Wave C4 | done current frontend surface | Scenario Import、Evidence Import / Field Mapping与Cloud Evidence Egress typed catalog、CJK全树guard和中英文`1280×720`QA完成；UI-state=`118 passed`、build通过。Wave D accessibility/portfolio/license polish仍待推进。 |
| P1 | AI Investigation Console UX/UI v2 Wave D1 | done accessibility foundation | 双语Skip link、唯一main/命名nav landmark、focus-visible、section focus与reduced-motion-aware navigation完成；UI-state=`119 passed`、build及中英文`1366×768`/`1440×900`Browser QA通过。未声明WCAG或辅助技术认证。 |
| P1 | AI Investigation Console UX/UI v2 Wave D2 | done contrast and state QA | essential `4.5:1` contrast contract、sidebar group contrast修复、responsive empty/error/approval QA与validation locale-staleness修复完成；UI-state=`120 passed`、build和双分辨率Browser QA通过。未声明完整WCAG。 |
| P1 | AI Investigation Console UX/UI v2 Wave D3 | done synthetic portfolio capture | 5张中英文真实本地UI JPEG、machine-readable provenance manifest、README gallery、产品walkthrough与deterministic validator完成；asset/focused/UI-state/build/docs/diff/hygiene Gates通过。只使用repository-owned fixture和RFC文档/私网地址，未调用云端LLM或执行Command/高风险动作。 |
| P1 | AI Investigation Console UX/UI v2 Wave D4 | done engineering review / human attestation pending | fresh private resolver与review pack、45 Python exact wheel license declaration、157 npm license inventory、Codex/cargo-xwin provenance、5 JPEG EXIF/icon/font/source复核完成；blocker=0。状态保持`manual_review_required`，不替代authorized human Ledger、法律意见或visibility批准。 |
| P1 | AI Investigation Console UX/UI v2 Wave D5 | done runtime/build hygiene | 两个既有Ant Design warning已关闭；Vite真实分为8个JS chunk、最大479,309 bytes且不提高warning threshold；source与portable copied-assets bundle Gate、UI-state=`123 passed`、双语browser/production preview QA通过。portable证据是轻量source package，不是embedded/full release Gate。 |
| P1 | Frontend UX Refactor v1 | done local/source/packaged synthetic — Phase 1 + bounded Phase 2 | Claude Code 诊断已落地：typed workspace policy、active-only page mount、First-Run/Notebook/Command统一导航、Case-keyed process-local Composer draft、Composer-first Console、Situation Bar 与 native Supporting Inspectors。UI-state=`153 passed`、build/bundle、compileall、docs governance、portable smoke、Agent Runtime smoke、manifest=`5068/0/0/0`、双语多视口 Browser QA 与 Sol/Claude remediation acceptance 已完成。Situation Bar 置于 workbench 之后是有意取舍，一分钟态势可读性留给 Phase 4 现场人工验收。Phase 3 视觉 token/组件拆分、Phase 4 workspace 合并继续 planned；不扩大为 live MiniMax、真实客户、Windows 10/SSD/physical cross-host、code signing 或 public binary。 |
| P1 | Conversation Surface v2 | done source/local | 根据新手用户反馈，默认 Console 收敛为消息、必要信号与 Composer；Advanced Workbench / Investigation Details 保留为按需 Drawer。Assistant 默认摘要显示 Evidence-backed confirmed 或 advisory/not confirmed；正常 terminal Run 不在默认面对话中常驻，活动/失败/`outcome_unknown` 仍显著可见。UI-state=`154 passed`、Vite/build/bundle、compileall、docs governance、`git diff --check` 与本地 synthetic browser interaction QA 通过；未重建 packaged v2 binary，不扩大为 live MiniMax、真实客户、外部 Windows 10、SSD/physical cross-host、code signing 或 public binary。 |
| P1 | Durable Conversation Timeline v1 | done local/source/packaged synthetic | 复用既有 current-Case Runtime Run History，在默认 Console 展示最近最多20个 `available` terminal Turn 的 oldest→newest 轻量对话时间线；active、invalid、`outcome_unknown` 保持独立状态卡，完整技术详情继续位于既有 Drawer。保持 newest-first recent-3 server context、Case generation/history write-back guard、Evidence Gate、single-writer 与 exact 42，不新增 Tool/DB/Agent Loop。UI-state=`156 passed`、Backend history/context focused=`58 passed / 1 warning`、Vite/build/bundle、compileall、docs governance、diff check、fresh packaged portable/Agent Runtime smoke、strict manifest=`5071/0/0/0` 与双语双视口 Browser QA 通过；full backend 本轮 `incomplete/timeout`，不得称 full pass。设计见 `docs/design/80_DURABLE_CONVERSATION_TIMELINE_V1.md`。不扩大为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary。 |
| P1 | Offline Investigation Handoff v1 | done local/packaged synthetic | 固定7-member开放接力包、完整same-version Case Archive、Console/Notebook export/history/download与Settings restore完成；existing Case 409、integrity/Audit/path rewrite、双语UI和clean portable Gate通过；不新增Runtime Tool。physical cross-host、跨版本、签名/加密仍未验证。 |
| P1 | Runtime PCAP Protocol Analyze Tool v1 | done local/source/packaged synthetic + Windows 10 virtual-host | exact第35个Tool、locked TShark 4.6.7、bounded runner/pagination/Coverage、DNS/TLS/HTTP/flow/ARP/ICMP/hints、Readiness/双语UI、replay/no-fact与source-only binary边界已完成；backend=`1803 passed / 3 skipped / 1 warning`、UI=`131 passed`、source/full/package/Agent Runtime/Windows10无Npcap/strict`5005/0/0/0`通过。真实客户PCAP、physical cross-host、public Pack binary与code signing未验证。 |
| P1 | Windows Host Structured Collection v1 | done local/source/packaged + Windows 10/11 | exact第36个`windows_host_collect`只接受strict `{}`，执行server-owned process/TCP/service只读采集；Command/Evidence/Audit authority、canonical derived Evidence、partial/unknown/replay、双语Console与Windows 10/11 Gate完成。backend=`1832 passed / 3 skipped / 1 warning`、UI=`132 passed`、packaged/full/strict`5009/0/0/0`通过。不同物理机和真实客户主机仍未验证。 |
| P1 | Safe Archive Inventory v2 | done local/source/packaged synthetic | exact第37个`safe_archive_inventory`保持exact `evidence_id`输入，bounded读取current-Case ZIP/ZIP64 central directory、fixed local header与filename并检查member layout；Evidence integrity、unsafe path、三类collision、encryption/unsupported/link/nested、resource/extraction blocker、closed local-header mismatch/overlap、controlled failure、replay、双语Console/Import与no-content/no-fact均完成。v2 backend=`2696 passed / 3 skipped / 1 warning`、UI=`163 passed`、source/package dedicated probe、Agent Runtime、portable full smoke与strict`5140/0/0/0`通过。真实客户Archive、payload/CRC/data-descriptor/extra-field验证、其他archive格式和public binary未验证。 |
| P1 | Windows Persistence Structured Collection v1 | done Windows 11 local/source/packaged；Windows 10 Guest实采pending | exact第38个`windows_persistence_collect`只接受strict `{}`，执行server-owned Scheduled Tasks、Startup Commands、Run/RunOnce和WMI permanent subscription只读采集；四条Command/Evidence/Audit、canonical Evidence/manifest、5A AUTO_COLLECT、partial/unknown/replay、WMI analyzer、双语Console/Import与no-raw/no-fact完成。backend=`1894 passed / 3 skipped / 1 warning`、UI=`135 passed`、dedicated source/package、11个packaged regressions、Agent Runtime、portable full smoke、strict`5018/0/0/0`及双语双视口Browser QA通过。真实客户主机、physical cross-host、RBAC/code signing/public binary未验证。 |
| P1 | Windows Authenticode Analyze v1 | done Windows 11 local/source/packaged；Windows 10 Guest pending | exact第39个`windows_authenticode_analyze`只接受current-Case `file_sample` Evidence ID；固定PowerShell 5.1 + WinVerifyTrust、cache-only/no-revocation/no-catalog、primary embedded signature、Job Object、Evidence前后完整性、completed replay、bounded证书metadata、双语Console/Import及no-raw/no-path/no-fact已实现。Windows 11 source/package signed/unsigned/mutated probe、changed-surface=`463 passed / 1 warning`、backend full=`1966 passed / 3 skipped / 1 warning`、UI=`136 passed`、build、12个packaged regressions、Agent Runtime、portable full smoke、strict`5022/0/0/0`与双语双视口Browser QA通过。Windows 10 Guest、真实样本、catalog/revocation/timestamp/nested signature、physical cross-host、code signing/public binary未验证。 |
| P1 | Image OCR Analyze v1 | done Windows 11 local/source/packaged synthetic；Windows 10 Guest pending | exact第40个`image_ocr_analyze`只接受current-Case PNG/JPEG `image_file` Evidence ID；固定PowerShell 5.1 + Windows Media OCR、byte/dimension/pixel/output bounds、Job Object、Evidence前后完整性、completed replay、bounded text/line/word region、OCR-derived IOC candidate、双语Console/Import及no-raw/no-path/no-fact已实现。Windows 11 source/package synthetic PNG/JPEG、中文/英文、IPv4/domain、region与cleanup probe、changed-surface=`533 passed / 1 warning`、backend full=`2047 passed / 3 skipped / 1 warning`、UI=`137 passed`、13个既有packaged Runtime probes、Investigation Handoff、Agent Runtime、portable full smoke、strict`5026/0/0/0`与双语双视口Browser QA通过。Windows 10 Guest、真实截图、high-accuracy OCR/layout/handwriting、physical cross-host、code signing/public binary未验证。 |
| P1 | Registry Hive Analyze v1 | done Windows 11 local/source/packaged；Windows 10 Guest pending | exact第41个`registry_hive_analyze`只接受current-Case primary `registry_hive` Evidence ID与1–8个exact key path；fixed Apache-2.0 python-registry source Pack、`python -I -S`、Job/resource、Evidence/Pack/helper完整性、REGF/header/recovery、bounded key/value/binary SHA256/IOC candidate、dirty/no-LOG、replay、双语Console/Import/Readiness与no-raw/no-path/no-fact已实现。changed-surface=`341 passed / 1 warning`、backend full=`2077 passed / 3 skipped / 1 warning`、UI=`138 passed`、build/bundle、Windows 11 source/package OS-owned `NTUSER.DAT` actual-engine、15个既有packaged Runtime probes、Agent Runtime、IOC-to-Conclusion Golden、portable full smoke、strict`5034/0/0/0`与双语双视口多状态Browser QA通过。Windows 10 Guest、真实客户Hive、LOG1/LOG2 recovery、physical cross-host、code signing/public binary未验证。 |
| P1 | YARA-X Scan v1 | done Windows 11 local/source/packaged actual-engine；Windows 10 Guest pending | exact第42个`yara_x_scan`只接受distinct current-Case `file_sample` + `yara_ruleset` Evidence ID；fixed YARA-X v1.19.0 Engine Pack、strict Ruleset Pack manifest/license/hash/operator provenance、no include/closed module、server-owned CLI/Job/resource/output、双Evidence/Pack/helper完整性、bounded match anchors、replay、tamper/wrong-source/invalid/compiler/missing-Pack、双语Console/Import/Readiness与no-raw/no-path/no-fact已实现。fresh backend full=`2163 passed / 3 skipped / 1 warning`、UI=`139 passed`、build/bundle、Windows 11 source/package actual-engine hit/no-hit、15个既有packaged probes、Agent/Golden/full smoke、strict`5044/0/0/0`、双语双视口Browser QA与hygiene通过。Windows 10 Guest、真实客户样本/Ruleset、ruleset真实性/质量/license compatibility、physical cross-host、code signing/public binary未验证。 |
| P1 | Analysis 增量 | frozen for internal v1 / post-v1 evidence-triggered | 不继续开放式新增analyzer或Windows Event schema。只有新的现场闭环缺口证明现有能力不足时，才按独立spec、Evidence Gate、bounded Coverage与source/package verification重新排期。 |

## 5.1 下一阶段默认排序

1. Spike Task 1–2：已完成 source lock/audit、最小 runtime build 和 stable capability manifest。
2. Spike Task 3：已完成 MiniMax protocol gateway golden contract；live provider round trip 保留为后续集成 Gate。
3. Spike Task 4：已完成实现、transport hardening、strengthened real pinned runtime probe、full regression 和文档治理。
4. Spike Task 5：RuntimeEventProjector、durable run terminal、exact replay 与分层 crash/recovery evidence 已完成；live MiniMax / process-kill 缺口继续显式保留。
5. Spike Task 6：实现、focused/adjacency/full regression、legacy isolation、fresh pinned runtime Claim probe、静态/secret Gate 与独立提交边界均已完成。
6. Spike Task 7：sidecar package、静态 release、真实 launcher smoke、extract/relocation、performance evidence 与最终回归 Gate 已完成。
7. Spike Task 8：已完成，结论为 GO，权威结果见 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。
8. 正式 Agent API production migration design/plan、默认 Codex Runtime 接入与 durable Run History/context 已实现；`CODEX_RUNTIME_SPIKE_RESULT.md` 仅是历史 evidence freeze，不再作为待迁移断点。legacy rollback 继续保留至 Phase D external Gate。
9. `Durable Conversation Timeline v1` 已完成：只做 terminal-authoritative bounded UI projection，不改 backend schema、Runtime Tool、DB 或 Agent Loop；下一步按 fresh Gate 重新排序产品化与 Open Source Readiness。
10. 默认切换前继续补真实 provider 429/503、最长同步 Turn budget与完整 release Gate；live MiniMax Command→verified Claim→Graph/Report、actual endpoint timeout、受控 OS network failure、Gateway/MCP/backend crash 和真实 process-kill 已通过对应本机 Gate。
11. Documentation / Governance hardening继续作为常驻目标；physical cross-host只保留证据边界和最终外部验收入口，不再进入当前开发排序。
12. 用户已确认 GitHub 开源 / 求职作品集方向、Apache-2.0 与首次 source-only。Open Source Readiness 仍是独立后续切片：先审计 full Git history、secret/customer data、第三方许可证和 artifact 边界，再建设 public repository surface；visibility change 必须等待最终人工批准，binary 继续走独立 Gate。
12. 匿名人机协同调查复盘已形成 reference workflow；不复制真实客户内容，不把复盘当作 TraceUSB Evidence。
13. Finding Semantics v1 已完成。
14. Operator Field Action composition 已实现最小 optional structured metadata；Task/Confirmation/Request Pack/Evidence Import/Evidence-gated resume synthetic walkthrough、full backend、frontend、clean portable smoke 与 strict manifest 均已通过。
15. `human-ai-field-ir-001` fixture、isolated verifier、durable recovery 与 embedded portable smoke 已完成；后续独立`pcap_analyze`不会把该场景冻结的synthetic observation追溯改写成PCAP Evidence。
16. AI Investigation Console UX/UI v2 Wave A/B、Wave C1–C4与Wave D1–D5已完成
    当前Frontend双语surface、global shell accessibility、essential
    contrast/responsive QA、synthetic portfolio、asset/dependency engineering review
    与runtime/build hygiene。
17. Open Source history decision已完成：采用strategy A，不rewrite private
    archive。Open Source Readiness继续处于external/manual Gate；需要authorized
    human Manual Review Ledger、public commit identity与用户最终visibility批准，
    任何push/visibility change仍不得由Codex自行执行。
18. Runtime IOC-to-Conclusion Golden Scenario已完成真实pinned Runtime
    7-step闭环与packaged deterministic release smoke。test-only provider不替代
    live MiniMax Gate；额度恢复后可独立复验live provider，但不得把它设为本地
    regression和portable smoke的硬依赖。
19. Offline Investigation Handoff v1已完成operator export/history/download/restore、
    固定7-member、完整Case Archive、双语UI、focused/full regression、clean embedded
    packaged dedicated probe、Agent Runtime、portable full smoke与strict manifest。
    exact Registry保持34；physical cross-host继续作为最终外部验收。
20. Tool Capability Matrix与`pcap_protocol_analyze`已完成actual Pack、
    source/package/portable、Windows 10无Npcap与release Gate，形成exact第35个Tool。
21. Windows Host Structured Collection v1已完成fixed process/TCP/service采集、
    canonical Evidence、5A/Command/Audit/recovery、双语Console、Windows 10/11与
    portable/release Gate，切片完成时Registry为exact 36。
22. Safe Archive Inventory v2已完成：保留exact第37个Tool及输入，binary-safe/no-extraction parser从
    central-directory inventory深化为bounded local-header/name与member-layout consistency；Evidence Gate、
    closed mismatch/overlap、bounded projection、双语Console/Import、durable replay、backend full、clean
    embedded package、dedicated source/package probe、Agent Runtime、portable full smoke与strict manifest通过。
23. Windows Persistence Structured Collection v1已完成exact第38个Tool迁移、
    Scheduled Tasks/Startup/Run key/WMI四collector、Command/Evidence/Audit、
    canonical Evidence、partial/recovery/replay、WMI analyzer、双语Console/Import、
    source/package/portable/full/strict与Browser QA；Windows 10 Guest新Tool实际采集
    继续pending，不阻塞当前exact Registry但不得宣称已验证。
24. Windows Authenticode Analyze v1已完成exact第39个Tool迁移、固定WinVerifyTrust
    cache-only engine、Evidence前后完整性、bounded证书metadata、replay/no-fact、
    source/package/portable/full/strict与双语Browser QA；Windows 10 Guest、真实样本、
    catalog/revocation/timestamp/nested signature继续pending。
25. Image OCR Analyze v1已完成exact第40个Tool、Windows 11 source native probe、
    `image_file` Import、Windows Media OCR fixed profile、bounded text/region/candidate、
    Evidence完整性、replay/no-fact、clean embedded package、existing regressions、
    Agent Runtime、portable full smoke、strict manifest和双语双视口Browser QA；Windows
    10 Guest实际OCR、真实截图、high-accuracy OCR与physical cross-host继续pending。
26. Registry Hive Analyze v1已完成exact第41个Tool、Windows 11 source/package
    OS-owned Hive actual-engine、Evidence/Pack/helper integrity、resource/replay/no-fact、
    backend full、既有packaged Runtime/Agent/Golden regressions、final clean source-only
    portable full smoke、strict manifest与双语多状态Browser QA。Windows 10 Guest、真实
    客户Hive、transaction-log recovery与physical cross-host继续pending。
27. YARA-X Scan v1已完成exact第42个Tool的Core、Runtime、Readiness、双语UI和
    Windows 11 source/package actual-engine hit/no-hit；fixed Engine Pack、strict
    Ruleset Pack、双Evidence integrity、fixed CLI/Job/resource/output、replay、
    invalid/compiler/missing-Pack、no-raw/no-path/no-fact与source-only边界已闭合。
    完整packaged regressions、Agent/Golden/full smoke、双语Browser QA、hygiene与
    本地最终回归均已通过。Windows 10 Guest、真实客户样本/Ruleset、physical
    cross-host、code signing/public binary继续pending；下一独立切片重新按Capability
    Matrix选择，不在YARA-X提交中混入新Tool。
28. 2026-08-01 production migration design baseline已完成一次Codex初步方案与一次
    Claude事后架构/产品体验审查；审查意见已分类并保存于
    `logs/claude_reviews/20260801-production-migration-ux-review.md`。本地最终判断为：
    Mission 继续作为read-only reference layer，只增加`run_summary.latest_run_ref`
    指向既有`/api/agent/runs/{run_id}` authority；不复制terminal/result，不新增Mission
    state table。Console已提供“查看 Run 工作台”入口。现有`reports.py`已消费
    store-backed verified Claim adapter，Claude关于“尚未迁移”的判断与当前代码冲突，
    不重复实现。operator cancel延期至后续Phase C，复用已有CANCELLED/cancel_turn/lease
    原语并区分operator/shutdown审计。M3额度冻结期间只做deterministic/local验证；live
    MiniMax、真实kill、Windows 10 Guest、physical cross-host、code signing/public binary
    继续pending。
29. Mission Run reference UX follow-up已完成：最新 Run 状态使用双语 catalog，更新时间按
    locale 格式化并保留 raw ISO tooltip，非法时间 fail-safe；UI-state=`142 passed`、build/
    bundle通过；不改变 API、Tool、Mission state 或 side effect。下一步仍优先 production
    migration Phase B 与 Console vertical closure，不无证据新增第43个 Tool。

`Checklist Stage 状态持久化` 暂不作为默认目标。当前 `operator_checklist` 的产品边界是 read-only / no-side-effect；任何持久化 stage 状态的设计都会引入写状态和 workflow state semantics，需要后续单独确认。

## 5.2 AI Investigation Console v1 边界

做：

* 新增默认首页 `AI Investigation Console`。
* 用户通过自然语言输入目标。
* AI 返回 plan、tool calls、Evidence refs、artifact refs、blockers 和 next suggestions。
* 后端新增 Agent Coordinator 和窄 Tool Registry。
* Phase 1 至少串联两个 tool calls，证明不是自然语言按钮别名。
* 现有页面保留为 inspector / viewer / settings。

不做：

* 不删除现有页面。
* 不做 UI macro。
* 不做完整多轮持久化 Agent Run。
* 不自动执行 AI Direct Command。
* 不新增命令限制、默认脱敏或审批 gate。
* 不把 AI rationale、hypothesis 或 advisory 写成 confirmed fact。
* 不把 Agent Console 写成真实 SSD / 跨主机 handoff evidence。

## 5.3 Investigation Workflow Guidance v1 边界

做：

* 只读聚合 `Case Status`、Task blockers、Recent Evidence、Recent Commands、Recent AI Context、Archive / Readiness 状态。
* 返回 `current_phase`、`recommended_next_actions`、`blocking_reasons`、`required_inputs`、`evidence_refs`、`task_refs` 和 `advisory / not confirmed` 标记。
* 在 Investigation Notebook 顶部提供紧凑 panel，让操作员看到“当前到哪一步、建议下一步是什么、为什么这样建议”。
* 增加 focused tests、UI-state tests 和 portable smoke keys，证明 no side effect。

不做：

* 不重构 Investigation Notebook。
* 不新增调查分析器或新 evidence parser。
* 不做 wizard engine 或审批状态机。
* 不自动执行命令、不自动创建 Task、不自动恢复 blocker。
* 不调用 MiniMax / LLM，不把 AI rationale、heuristic finding 或 advisory draft 写成 confirmed fact。

## 5.4 Operator Workflow Checklist v1 边界

做：

* 在 `GET /api/cases/{case_id}/notebook` 中返回 `operator_checklist`。
* 展示 First-Run Readiness、Case、Evidence、Analysis、Task / Blocker、Customer Request、AI Context、Review、Final Report 和 Archive / Handoff 阶段。
* 每个阶段只使用 case.db 已有聚合状态和 audit action，标记为 `done / active / pending / manual_check`。
* 将 First-Run Readiness 固定为 `manual_check`，提醒操作员到 Settings 做系统级检查。
* 增加 focused tests、UI-state tests 和 portable smoke keys。

不做：

* 不调用 readiness endpoint，不把 Notebook 结果当成系统 readiness 证明。
* 不调用 MiniMax / LLM，不执行命令。
* 不写 case.db、不写文件、不写 audit。
* 不自动创建 Task、不自动恢复 blocker、不自动生成 Request Pack / Report / Archive。
* 不做新的 workflow state machine、wizard engine 或审批 gate。

## 5.5 Operator Checklist Navigation Hints v1 边界

做：

* 在 `operator_checklist.stages[]` 中返回 `target_section`、`target_label` 和可选 `target_panel`。
* 左侧导航显示 `Notebook`，便于操作员从任意页面回到 workflow review surface。
* Checklist stage 显示目标 panel，并提供 `打开工作台` 按钮滚动到现有 section。
* 在 portable smoke contract 中增加 `notebook_operator_checklist_has_navigation_hints=True`。

不做：

* 不新增 router、不新增 wizard engine、不新增 workflow state machine。
* 不调用 MiniMax / LLM，不执行命令。
* 不写 case.db、不写文件、不写 audit。
* 不自动创建 Task、不自动恢复 blocker、不自动生成 Request Pack / Report / Archive。
* 不把导航 hint 解释为 readiness 通过、事实确认或真实 SSD / 跨主机 handoff evidence。

## 6. 明确延后目标

| 能力 | 状态 | 延后原因 |
|---|---|---|
| external `cases_root` 挂载 / 迁移 | deferred | 会改变路径恢复、证据链、归档恢复和安全边界；P0/P1 当前固定 `TRACEUSB_HOME/cases`。 |
| release signing / code signing | deferred | 需要证书、签名流程和发布策略；当前 SHA256 只证明复制完整性，不证明防篡改。 |
| archive encryption / signature | deferred | 需要密钥管理和恢复流程设计；当前 Case Archive 只做 same-version workspace archive / restore。 |
| true vendor-certified template library | deferred | 当前 built-in templates 是 sample-backed generic mapping rule，不声明真实厂商认证。 |
| Linux live collector / SSH remote triage | deferred | P1 已有离线 Linux Quick Triage Analysis；远程采集和 live command execution 需要单独授权与执行模型。 |
| 默认脱敏、通用命令限制与认证审批 | partial productization | commercial 5A exact high-risk Action Approval已完成opt-in synthetic/package Gate；默认脱敏、通用命令白名单、authenticated operator/RBAC、credential vault和tamper-resistant enforcement仍延后。 |
| updater / telemetry | deferred | 不属于当前便携取证闭环，且会引入网络、隐私和发布信任问题。 |
| PCAP deterministic parser / Runtime analyzer Tool | done | `packet_capture` binary import、stdlib-only classic PCAP/PCAPNG、Evidence Gate、bounded filter projection、durable replay和exact 21-tool contract已实现；synthetic capture只在tests/smoke运行时生成，不进入Git。Parser focused=`21 passed`、backend full=`1497 passed, 1 warning`、frontend UI-state=`108 passed`、portable strict=`4942/0/0/0`；真实客户PCAP仍未验证。 |
| 真实物理机 / 跨主机用户验收 | planned external (post-product self-test) | 不作为当前产品开发阻塞或完成条件；产品完成后由用户在其他 Windows 主机按 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md` 自行验证。工程侧只声明本机 / VM / packaged synthetic evidence，不把它扩大为外部证据。 |
| Checklist Stage 状态持久化 | deferred | 当前 `operator_checklist` 是 deterministic read-only / no-side-effect surface；持久化阶段状态会改变产品语义，需单独 spec 和用户确认。 |

## 7. 排序规则

后续切片优先级按以下顺序判断：

1. 能维护或增强 P0 不变量和 release-hardening 证据。
2. 能在单机 Windows 环境 deterministic 验证。
3. 能直接增强真实应急溯源闭环，而不是只增加展示层复杂度。
4. 能被 portable smoke、focused tests 或 release checkpoint 捕获。
5. 不引入 external `cases_root`、默认脱敏、通用审批/命令限制或未验证 release 声明；显式 `commercial_5a` 只按已冻结的中央 exact-action Gate扩展。

35. Current Source Candidate Fresh-Clone Gate v1（2026-08-03，local/source-only evidence
    complete，Sol remediation acceptance=`PASS`）：冻结 source HEAD=`cb6c8c1` 的 placeholder candidate=
    `8e14189f028735a2da246ad619cb1bfa1277ae24`，single root/1 ref/0 remote/tree-object
    exact/strict fsck通过；backend=`2230 passed / 11 skipped / 0 failed`，frontend UI=
    `147 passed`、npm/build/bundle通过，compileall/docs governance/portfolio/diff通过，
    source-only archive=`815 entries / 0 forbidden`。证据目录为
    `build/open-source-readiness/fresh-clone-gate-cb6c8c1/`。该切片不修改产品代码，
    不新增第43个 Tool，不填写 human Ledger，不执行 remote/push/visibility/binary；下一步
    已创建本地 docs/evidence closeout commit。private history blocker
    `OSR-0108` 与 manual license/identity/remote/visibility Gate 保持未解决。

## 7.1 Evidence-linked Response Guidance v1（2026-08-03，已完成）

下一增量已确定为 deterministic analysis，而不是新增 Runtime Tool：复用 verified
Semantic Finding authority，生成封闭 action catalog 的 Evidence-linked 处置建议，并同时
服务 API、AI Investigation Console 和 Final Report 三格式。该能力只读、advisory、未执行、
需操作员决定；不新增 LLM、Command、DB schema、Audit、Task 或审批状态机。

实现、authority negative tests、portable smoke、Agent Runtime smoke、exact42、strict manifest、
frontend/build、sharded backend regression、Browser QA、docs governance 与同一 Sol 最终 acceptance
均已完成；Sol=`PASS`，允许创建本地 closeout commit。最终 manifest 成功证据见
`build/release-hardening/response-guidance-final-governance-20260803/manifest-post-clean.txt`。

真实客户、live MiniMax、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、
public binary 与 remote/push/visibility 仍是独立 Gate，不在本切片宣称完成。

## 7.2 Final Report Delivery Trust v1（2026-08-04，done local/source/packaged synthetic）

本切片把“报告已生成”与“报告可可信交付”明确分开。既有报告 Audit 扩充为
`traceusb.final_report_delivery_authority.v1`，记录生成时 Claim authority canonical digest、
verified Claim/Evidence bounded counts 和 Markdown/DOCX/PDF format。新增 Audit-first 只读列表
与 verified-only bounded download，逐 artifact 重验 Case/path、regular file、size、SHA256、
schema、format、variant 和当前 authority；旧 Audit 标记 `legacy_unverifiable`，stale/conflict
禁止下载。UI 在 AI Investigation Console 提供 compact trust strip，在 `AiProgress` 提供历史与
下载 inspector，完整支持 zh-CN/en-US 和 Case switch generation guard。

首轮验证证据：focused delivery=`9 passed / 1 warning`；fresh file-sharded backend=`2291 passed / 3
skipped / 0 failed / 0 error`；frontend UI-state=`150 passed`；TypeScript/Vite build、bundle、
compileall、docs governance、`git diff --check` 通过。首轮 Sol acceptance=`BLOCKED` 的三项
P1 已完成修复，remediation focused=`41 passed / 1 warning`；修复后 clean embedded package
重建、portable smoke=`exit 0`、Agent Runtime smoke=`pass`、strict manifest before/after=
`5065/0/0/0`，Browser QA 覆盖默认 zh-CN、en-US、Markdown/DOCX/PDF verified、1280x720/390x844
无横向溢出、console error/warn=`0`。同一 Sol targeted remediation acceptance=`PASS`，无必须
修复项；本地实现与文档 closeout commits 已创建。该切片不新增第43个 Tool、LLM、Command、DB/Claim/Dossier
authority，不做签名、审批、自动外发或真实客户/外部主机验证。

## 7.3 Case Dossier Trusted Delivery Composition v2（2026-08-04，done local/source/packaged synthetic；Sol acceptance=PASS）

本切片完成统一 `Delivery Readiness` 只读投影：组合既有 Runtime Run、Investigation Review、
Final Report Delivery、Response Guidance 和 Offline Handoff trust loader，让 Console 与
`notebook_summary` 使用同一 bounded 状态判断交付是否仍可复核。Dossier v2 的总体状态只允许
`ready | review_required | unavailable`；`ready` 仅表示当前 artifact 可交付/可继续接力，
不表示案件关闭、客户接受、数字签名或事实确认。

实现保持 exact 42、Evidence Gate、single-writer，不新增 Tool/LLM/Command/DB/Claim/Dossier/
Handoff authority 或 Delivery 持久化状态；所有读取 side effects 为 false。Review、Report、
Response Guidance 与 Handoff 均复用既有 trust loader，notebook_summary 只暴露 bounded
status/stage/reason/action/ref，UI 默认 zh-CN、完整 en-US，显示封闭 action owner，并对
unknown、cross-Case、path/raw/secret 和 authority 漂移 fail closed。

最终验证：fresh file-sharded backend=`2302 passed / 3 skipped / 0 failed / 0 error`；focused
remediation=`70 passed / 1 warning`；frontend UI-state=`150 passed`；Vite/build/bundle、
compileall、docs governance 与 `git diff --check` 通过；portable smoke=`exit 0`、Agent Runtime
smoke=`pass`、strict manifest=`5067/0/0/0`。Browser QA 覆盖 zh-CN/en-US、ready/review_required/
unavailable、Case switch generation guard、action owner、1280x720/390x844 无横向溢出和
console error/warn=`0/0`；同一 Sol final acceptance=`PASS`，无 P0/P1 runtime blocker。证据目录：
`build/release-hardening/case-dossier-v2-20260804/`。

真实客户、live MiniMax、Windows 10 外部主机、真实 SSD/physical cross-host、code signing、
public binary 与 remote/push/visibility 仍是独立 Gate；本切片不扩大这些声明。

## 8. 下一次启动建议

上下文压缩或重新启动后，先读取：

```powershell
git status --short
git branch --show-current
rg -n "Offline Investigation Handoff v1|Tool Capability Matrix|TShark|TRACEUSB_HOME/cases|release_candidate|ROADMAP" docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md docs/dev/ROADMAP.md AGENTS.md
```

如果继续 release-hardening，优先从“最新 P1 full release checkpoint”开始；如果继续产品能力，先写小切片 spec，并明确 no side effect、evidence_id 和 smoke evidence keys。

如果继续 GitHub 开源方向，先读取 `docs/design/16_CONFIRMED_DECISIONS.md` 的第 18–21 节和本文件的 `GitHub Open Source Readiness` 条目；不得在 public-readiness Gate 和用户最终批准前把现有 private repository 改为 public。首次发布必须保持 source-only，公开 Windows binary 继续等待独立 binary-readiness Gate。


30. Case Findings / Case Dossier v1 已完成：以已有 Claim Gate 为权威，将 verified Claim/Finding 通过 deterministic read projection 暴露给 AI Console；confirmed 与 advisory/hypothesis 永久分层，Evidence refs 可追溯，Mission count 与 projection 对齐。下一优先级是 handoff 三态/接力就绪度和 Report/Graph confirmed regression；不新增第43个 Tool，live MiniMax、Windows 10 Guest、physical cross-host、code signing 与 public binary 仍为独立 Gate。

31. Case Findings / Console Dossier v1 release-hardening closeout（2026-08-02）已完成：
    clean embedded build 与 portable full smoke exit=`0`；strict manifest=`5050/0/0/0`，
    Findings keys `findings_status=200`、`findings_contract_valid=True`、
    `findings_current_case_only=True`、`findings_read_only=True`，Mission/Notebook
    consistency、no-side-effect 与 `runtime_tool_boundary_exact_42=True` 通过；正式
    launcher 两轮启动/停止、负向 `.pyc` manifest Gate、停止后 listener/bytecode 清理均
    通过。Fresh adjacent backend=`139 passed / 1 warning`、full=`2187 passed / 3 skipped /
    1 warning`、frontend UI-state=`145 passed`、build 最大 chunk=`498237`；双语双视口
    Browser QA 无横向溢出且 console warning/error=`0/0`。下一切片只做 Report/Graph
    verified Claim downstream closure 与 handoff 三态/接力就绪度；真实 SSD / physical
    cross-host、Windows 10 Guest 新 Tool、live MiniMax/provider、code signing/public
    binary、authenticated operator/RBAC 与 Findings 大 Case 分页/性能上限继续独立 Gate；
    真实物理机 cross-host 仅保留为产品完成后的用户自测，不再列为产品开发阻塞。

32. Report/Graph/Handoff authority closure（2026-08-02，done）：Report、Review、Findings、
    Graph、Handoff 统一消费 `traceusb.verified_claim_authority.v1`；stale/tampered Claim
    Graph projection 只读 fail closed，Handoff snapshot v2 冻结 advisory Finding refs，
    list v2 提供 `ready | review_required | unavailable` continuation readiness。focused
    focused=`77 passed / 1 warning`、backend full=`2199 passed / 3 skipped / 1 warning`、
    frontend UI-state=`145 passed`、Vite/build/bundle、portable smoke、handoff probe、strict
    manifest、docs governance 与 Sol 最终验收均通过。保持 exact 42-tool、no new
    Tool/LLM/Command/domain write；用户物理机验收不纳入本切片或当前产品完成 Gate。

33. Runtime Operator Cancel & Recovery v1（2026-08-03，done local/source/packaged synthetic）：
    新增 `/api/agent/runs/{run_id}/cancel` 与 cooperative `cancel_turn`，采用
    `cancelled` safe terminal Artifact 或 `interrupted/outcome_unknown` 保守恢复，不自动
    replay/retry。Store 在 `BEGIN IMMEDIATE` 锁内重查并 exact-adopt duplicate disposition；
    unknown category、Run/Step/ToolCall/Runtime correlation mismatch、missing latest child、
    completed/failed authority tamper、malformed/wrong-type JSON、mirror conflict、stale
    owner、terminal race 与 callback false/异常均 fail closed。Console 双语状态说明明确取消
    不等于主机停止、命令回滚或安全。cancellation=`26 passed / 1 warning`，受影响邻接=
    `180 passed / 1 warning`，packaging/launcher/toolpack 串行=`94 passed`，frontend UI=
    `146 passed`、Vite/build、compileall、docs governance、diff check、clean embedded
    portable build/smoke/probe、strict manifest、relocation 与同一 Sol 最终只读验收均通过。
    保持 exact 42-tool、Evidence ID Gate、single-writer、固定 `TRACEUSB_HOME/cases`；真实
    MiniMax、真实客户主机、Windows 10 外部主机、physical cross-host、RBAC、code signing
    与 public binary 仍不在本地完成声明内。
34. Case Dossier Delivery / Continuation UX v1（2026-08-03，done local/source/packaged synthetic）：
    新增 current-Case deterministic `traceusb.case_dossier.v1` projection 与
    `GET /api/cases/{case_id}/dossier`，聚合 Findings、Mission、Runtime Run、Handoff
    readiness 三态和 Report/Review Audit summary；Console 已增加双语 Delivery strip。
    不新增第43个 Tool、LLM、Command、DB 状态或自动恢复，不返回 raw/path/secret。
     Remediation focused=`6 passed / 1 warning`、UI=`147 passed`、Vite/build/compileall/
     docs governance/diff check 通过；同一 Sol acceptance round 5=`PASS`。新建 untouched
     `dist/TraceUSB-dossier-remediation-final-clean`，Agent Runtime verifier=`pass`，最终
     strict manifest=`5056/0/0/0`；disposable copy portable smoke exit=`0`，Browser QA
     覆盖 zh-CN/en-US、1280x720/390x844 空 Handoff 分支，raw code 不可见、无横向溢出、
     console warning/error=`0/0`。同一源码既有 clean package relocation 通过；本轮
     final-clean relocation 重跑在 Agent Chat 处 `status=interrupted; result missing`，
    明确保留为 failed/transient attempt，不写 fresh relocation pass。Backend full 本轮
    没有可审计 fresh 结果，按治理记录为 `incomplete/timeout`。仅支持 local/source/
    packaged synthetic，不扩大为真实客户、live MiniMax、Windows 10 Guest、physical
    cross-host、RBAC、code signing 或 public binary 验证。

35. Agent Evidence-backed Conclusion Contract v1（2026-08-03，done local/source/packaged
    synthetic）：复用既有 IOC-to-Conclusion 7-step Runtime replay，新增跨表面 verifier，
    统一检查 Agent Chat、Findings、Review、Report、Dossier、Handoff 的 Claim/Evidence/
    source ToolCall/Audit authority、current-Case provenance、advisory-only、read-only
    side-effects、Handoff readiness、secret/path/raw boundary；nested schema=
    `traceusb.agent_evidence_backed_conclusion_contract.v1`。不新增第43个 Tool、LLM、
    Command、DB schema 或第二套 authority。focused=`8 passed`、compileall/docs governance/
    diff check通过；pinned synthetic probe=`pass`（7 domain calls、exact 42、15 checks 全
    true）；6 negative fixtures（missing Evidence、stale/tampered Claim、cross-Case、
    outcome_unknown、advisory、secret payload）均 rejected/not-confirmed；同一 Sol 最终只读
    验收=`PASS`。Review payload 尚未纳入 path/raw 逐字段检查，保留为后续 P2 加固；其余
    证据只支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户、Windows
    10 外部主机、SSD/physical cross-host、code signing 或 public binary；不执行 remote/
    push/visibility。

36. Review Consumer Projection v1（2026-08-03，done local/source/packaged synthetic）：
    在不改动现有 Review producer/API 的前提下，新增
    `docs/design/71_REVIEW_CONSUMER_PROJECTION_V1.md` 与
    `project_investigation_review_for_consumption()` /
    `verify_investigation_review_consumer_artifacts()`。下游 bounded projection 只保留
    current-Case rel_path、artifact size/hash、已验证 Evidence IDs、bounded summary 和
    verified Claim authority identity；绝对路径仅留在内部 Review metadata，raw/stdout/
    stderr/content/body/payload/secret/traversal 均不出 projection。Runtime 7-step probe
    已接入 projection、nested artifact revalidation 和七类 fail-closed negative fixture；
    focused=`18 passed / 1 warning`、邻接集=`109 passed / 1 warning`，compileall/docs
    governance/diff check、pinned packaged IOC probe=`pass`、exact42、18 checks、7 negatives、
    fresh strict manifest=`5059/0/0/0`、portable smoke=`exit 0`、Agent Runtime 第二次
    rerun=`pass`；同一 Sol 最终验收=`PASS`，已允许本地 closeout commit。advisory artifact
    中无法证明为 current-Case durable Evidence 的文本提取 ID 按设计丢弃而不升级为事实。
    相关大测试集 480 passed 后命令超时，保持 `incomplete/timeout`，不称 full pass；不执行
    remote/push/visibility/binary/live MiniMax 或真实客户/外部主机动作。

37. Review Consumer Semantic Boundary v1（2026-08-03，done local/source/packaged synthetic）：
    在不修改 Review producer/API、`artifact_refs[*].abs_path` 契约或 exact 42-tool Registry
    的前提下，projection 生成器与独立 verifier 均强制 artifact ref 为
    `advisory=true`、`confirmed_fact=false`；缺失、错误类型、冲突 flag 与 post-projection
    metadata 篡改全部 fail closed。semantic focused=`24 passed / 1 warning`；nested
    contract=`19 checks`、consumer negatives=`10`；source/packaged IOC probe=`status=pass`、
    fresh strict manifest=`5059/0/0/0`、portable smoke=`exit 0`、Agent Runtime smoke=`pass`；
    compileall、docs governance、`git diff --check` 与同一 Sol 最终验收通过。保持 no new
    Tool/LLM/Command/DB schema/authority；相关大测试集 `480 passed` 后超时继续记为
    `incomplete/timeout`。仅支持 local/source/packaged synthetic，不扩大为 live MiniMax、
    真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary。

38. Review-to-Delivery Trust UX v1（2026-08-04，done local/source/packaged synthetic；Sol acceptance=PASS）：
    Console 已消费既有 Review Consumer authority projection，新增双语六态 Review 交付完整性面板，
    用 bounded metadata 让操作员区分“曾保存”“当前完整性通过”“冲突/未生成”“仍需人工复核”。
    不新增 Tool、LLM、Command、DB schema、Audit 或第二套 authority；保持 exact 42-tool、Evidence
    Gate、single-writer 与 Full-Access Prototype。不调用 live MiniMax。Review focused=`31 passed /
    1 warning`、adjacent=`116 passed / 1 warning`、UI=`148 passed`、build/bundle、compileall、docs
    governance、diff check、fresh portable/Agent Runtime smoke 与 strict `5061/0/0/0` 均通过；Browser
    QA valid/not-found/conflict 及中文/英文实际页面通过，当前 Browser surface 为 `1265x720` CSS
    viewport、无横向溢出、console logs=`0`。本轮 backend full 在 600 秒约 44% 超时，保留
    `incomplete/timeout`，不把历史 full 计数或局部进度写成 fresh full pass。1440x900/390x844 本轮
    未重新建立；真实客户、live provider、Windows 10/SSD/physical cross-host、code signing、public
    binary、remote/push/visibility 仍是独立 Gate。无必须修复项；仅创建本地 closeout commit，不执行
    外部发布。


39. Evidence-linked Response Guidance v1（2026-08-03，done local/source/packaged synthetic）：
    以既有 verified Claim/Finding authority 生成 deterministic、Evidence-linked、只读处置
    建议，并接入 AI Investigation Console 与 Final Report 三格式。保持 exact 42-tool、
    single-writer、Evidence ID Gate 与 Initial Full-Access Prototype；不新增 Tool/LLM/
    Command/DB authority，不自动执行高风险动作。fresh sharded backend=`2282 passed /
    3 skipped`，focused=`39 passed / 1 warning`，UI=`149 passed`，portable/Agent Runtime
    smoke、strict manifest=`5063/0/0/0`、Browser QA（zh/en、degraded、Case guard、
    390x844）和治理检查均通过。下一步回到产品化 backlog：维护现有证据链、报告交付与
    离线接力体验；live MiniMax、真实客户/Windows 10 外部主机、真实 SSD/physical
    cross-host、code signing、public binary 与商业 5A 仍是独立 Gate。

40. Conversation-first UX v1（2026-08-05，历史实现快照；已由 v2 supersede）：按现场新手的 ChatGPT-like 使用路径重排前端信息架构。默认仅展示 AI Console 对话、Composer、简洁 Run 流和按需入口；12 项 workspace 通过 Advanced Workbench Drawer 调用既有 `openWorkspace()`，Action Rail 通过 Investigation Details Drawer 渐进披露。Claude 首轮最终审查提出 P1：下一步建议/阻塞项必须默认可见、空对话必须有 starter prompts；已在 v1 remediation 修复。UI-state=`153 passed`、Vite/build/bundle、compileall、docs governance、diff check 通过；后续 v2 又补充了默认 trust label 与紧凑 Runtime 状态，最终 UI-state=`154 passed`。不改 Backend、exact 42、Tool、Evidence Gate、Claim/Dossier、Audit；不宣称 packaged release、live MiniMax、真实客户/Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary。
41. Durable Conversation Timeline v1（2026-08-05，done local/source/packaged synthetic）：Console 复用 current-Case durable Run History 展示最近最多20个有效 terminal Turn，oldest→newest 渲染而 recent-3 context 继续 newest-first 交给 server authority；active、invalid、`outcome_unknown` 不伪造 assistant bubble，历史建议只读，最新建议可填入 Composer，完整详情保留在既有 Drawer。Case/history generation guard 与 stale history write-back guard 已覆盖，未新增 Tool、DB、Agent Loop 或第二套 authority。UI-state=`156 passed`、Backend history/context focused=`58 passed / 1 warning`、Vite/build/bundle、compileall、docs governance、diff check 通过；fresh package `dist/TraceUSB-durable-conversation-timeline-v1-current` portable smoke exit=`0`、default Agent Runtime async probe=`pass`、strict manifest=`5071/0/0/0`；Browser QA 覆盖 zh-CN/en-US、Details/Advanced Drawer、1366×768/390×844、overflow 与 console=`0/0`。full backend 本轮 `incomplete/timeout`，不称 full pass；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、SSD/physical cross-host、code signing 或 public binary。

42. Codex-like Agent Activity Conversation Surface v1（2026-08-07，source/local synthetic）：新增安全
`SafeMarkdown` 与只读 `AgentActivityGroup`，让 Console 以 ChatGPT/Codex-like 会话面展示 Markdown、
Plan、Tool/Command、Evidence、Artifact、Approval/Confirmation、Blocker 与 `outcome_unknown`；原生
`<details>` 渐进披露，深度参数/Audit 仍走现有 Details Drawer。只消费既有 terminal Turn / Run / server
approval 数据，不伪造 active Tool 事件，不新增 Backend API、SSE、DB、Runtime Tool 43、LLM 或 authority。
UI-state=`157 passed`；Vite/build、bundle 最大 chunk=`498237` bytes、Agent chat/history/context focused（四文件）=`58
passed / 1 warning`，扩展六文件=`71 passed / 1 warning`、compileall、docs governance、diff check 均通过。Fresh local Browser QA 覆盖 zh-CN/en-US、
1366×768/390×844、activity details 与 `scrollWidth=clientWidth`、console=`0/0`。本轮不声明 packaged
release、live MiniMax、真实客户/Windows 10 外部主机、SSD/physical cross-host、code signing 或 public
binary；同一 Sol 最终只读验收=`PASS`（P0/P1=`0/0`）；后续可在独立 release-hardening 切片重建 package 并做 packaged Browser fixture。

## 7.3 Codex-like Agent Activity Surface packaged hardening（2026-08-08，done local/source/packaged synthetic）

2026-08-07 完成的安全 Markdown 与只读 Activity projection 已从冻结源码重建 packaged fixture，并通过
portable launcher、Agent Runtime、strict manifest 与双视口 Browser QA。默认 Console 现在可在 packaged synthetic
环境中展示 Plan、Tools/commands、Evidence、Artifacts、Approval/Confirmation、Blockers 与 `outcome_unknown`，
不把 active Run 猜成 Tool 事件，不把 `approved` 当作 `executed`，不把 `outcome_unknown` 当作成功。SafeMarkdown
拒绝 raw HTML、script、图片和危险 URL scheme，仅保留有界 Markdown 与 `http/https/mailto` 安全链接。

证据目录：`build/release-hardening/agent-activity-surface-v1-20260808/`；UI-state=`157 passed`、build/bundle、
compileall、docs governance、diff check、portable smoke、Agent Runtime smoke、strict manifest=`5072/0/0/0`、
Browser QA（zh-CN/en-US、1280x720/390x844、console=`0/0`）均通过；同一 Sol acceptance=`PASS`，P0/P1=`0/0`。
本条只支持 local/source/packaged synthetic，不代表 live MiniMax、真实客户/Windows 10 外部主机、真实 SSD/
physical cross-host、code signing、public binary 或 GitHub 发布。下一步默认维持既有证据链与交付体验，任何外部
Gate 必须单独启动并保留可复核证据。

## 7.4 Live MiniMax-M3 Findings-first Agent Quality Gate v1（2026-08-08，基础设施完成；首次真实 Gate transport failed）

本轮新增纯只读 `agent_quality_gate.py`、显式 synthetic-only live runner、设计契约与
操作员 runbook，使用生产异步 Agent Runtime 路径验证两个不枚举 Tool 顺序/参数/Evidence ID
的自然语言场景：independent security finding 与 bounded zero-hit。保持 Runtime Registry
exact 42，不新增 Tool、DB/Audit authority、Frontend surface、第二套 authority 或自动
retry；不把 assistant prose 当成 confirmed fact。

focused evaluator/runner=`22 passed`；fresh adjacent=`57 passed / 1 warning`；compileall、docs governance 与 diff check 作为本轮
closeout Gate。首次真实 packaged MiniMax-M3 Gate 的两个场景都完成首个 `case_status_read`，
随后因 M3 在 `parallel_tool_calls=false` 下仍可能返回同一响应中的多个 `tool_use` block，按
现有 Gateway fail-closed 单 ToolCall 契约结束为 `interrupted/runtime_error`。Runner 已将该
结果正确归类为 `transport_failed`，没有 `outcome_unknown`，也没有形成 Findings/Claim/
Review/Report/Dossier 闭环；这不是 semantic quality fail，也不是 TraceUSB 工程失败。

脱敏证据：`build/live-validation/20260808-quality-gate/live-quality-package-v2.json`、
`live-quality-diagnosis.json`；操作说明见
`docs/operator/LIVE_MINIMAX_AGENT_QUALITY_GATE.md`。后续若要放宽多 ToolCall，另开独立
reliability slice，重新验证并发、single-writer、ToolOutcome exactly-once、replay/recovery
和 `outcome_unknown`。真实客户、Windows 10 外部主机、SSD/physical cross-host、商业 5A、
签名、public binary 与 GitHub 发布仍是独立 Gate。

随后完成 deterministic remediation：confirmed Claim text 现在拒绝恶意性、感染、主机安全、
历史不存在和已排除事件归因的无界断言；所有场景要求非空 `known_limitations`；Registry 固定
exact 42 有序 fingerprint；无 `--live` 时可写 `not_run` JSON/exit 2。fresh adjacent
focused=`22 passed`、adjacent=`57 passed / 1 warning`，不改变首次真实 Gate 的 `transport_failed` 结论，也不新增
Tool、authority、LLM 或 retry。
semantic boundary 最终采用 protected-target default-deny；`but/但` 仅作为 clause boundary，
不会把前半句否定传播到转折后的安全/感染断言。

## 7.5 MiniMax serial read-batch compatibility preflight（2026-08-08，blocked by Runtime order）

本轮只做兼容性 preflight，不放宽生产 Gateway。候选 `serial_read_batch_v1` 约束为最多两个
read-only/no-side-effect ToolCall，同一 Response/Turn、完整缓冲验证后按 provider block index
串行执行；不支持 write/barrier batch、retry、provider fallback、Tool 43 或新 authority。现有
Gateway 继续默认 `reject`。

`scripts/probe_runtime_serial_read_batch.py` 已使用现有 pinned Runtime、fake Responses server、
loopback MCP 与真实 durable Store 运行 5 个独立 trial；`build/agent-runtime/serial-read-batch-preflight.json`
（schema v2）显示每个 trial 两个调用均完成、`max_in_flight=1`、一次 continuation、durable steps +2、
无 `session_busy`、model request/error checks 通过，但 5/5 trial 的 MCP 到达顺序均为 call-2 后 call-1，
无法证明 provider ordinal 顺序，整体 aggregate `status=fail`。因此
本候选被阻断，未修改 Gateway/Runtime production code，也未进入 Gateway buffer 或 packaged
enablement。下一步只有在获得可重建、可验证的 pinned Runtime dispatcher serial patch 后，才可
重新执行 order/exactly-once/replay/recovery/unknown/cancel/timeout Gate；否则长期保持 fail-closed。

Probe 还在 bounded teardown 时观察到 `turn_completed=true` 但 durable Run snapshot 为
`runtime_status=running`；这不是成功信号，也不是本轮生产缺陷结论。未来若重开该 slice，必须把
terminal projection、sidecar cleanup 与 crash/recovery 作为独立检查，不能仅凭 ToolCall completed
关闭整条 Run 终态 Gate。

## 7.6 MiniMax serial read-batch pinned Runtime dispatcher patch（2026-08-08，done source/build/preflight；compatibility disabled）

针对 7.5 的 provider ordinal 乱序，已在 pinned Codex commit `b24aa20107f365a1d0f06de9e0b28df5c516c7dd`
上完成最小 TraceUSB dispatcher patch，精确修改三个上游文件：MCP runtime-call-id metadata、MCP
focused test、`tools/parallel.rs`。dispatcher 只在 `ToolCallSource::Direct`、
`supports_parallel_tool_calls=false`、namespace=`mcp__traceusb` 时生效；在 `tokio::spawn` 前预留
provider ordinal，以 `Notify`/`BTreeSet`/Drop 释放处理顺序等待、middle drop 和取消安全；普通 Tool、
CodeMode 与 parallel provider 路径 bypass。未改 Gateway、Registry exact 42、Tool、authority、schema、
retry 或生产 compatibility policy。

canonical patch 在 pristine scratch 上 `git apply --check --whitespace=error-all`、`cargo fmt --all -- --check`
通过；仓库便携 Rust 1.95 + LLVM 22.1.8 + `cargo-xwin 0.23.0` 的 MSVC release build 通过，Runtime
binary SHA256=`7cd6fdb4705c7511fb26372ad269bda6e8449bef381fe15dd548c6a2c0d2fc13`，source patch
SHA256=`4e1f2543e970553af9e57f3e38e52d0e6579f7824e3c612efceb9b790acc4abe`。新 binary 的
`dispatcher-serial-read-batch-preflight.json`（SHA256=`6bbdcb117bd9d42bbd661c8249e1ab5782f8e7f487f48d78590e4922e76a1980`）
schema v2 5/5 pass：MCP 均按 `call-1 → call-2`、`max_in_flight=1`、每次 2 个 model request、2 个
durable ToolCall completed、一次 continuation、无 error/session_busy/重复/secret 泄露。Sol targeted
acceptance=`PASS`，P0/P1/P2=`0/0/0`。

该切片只证明 normal-path dispatcher preflight；bounded teardown 的 durable snapshot 仍为
`runtime_status=running`，不能写成 terminal Run completed。新增 Rust unit tests 尚未实际执行（GNU
host 的 V8 预编译包 HTTP 404；MSVC release build 不执行 `cfg(test)`），因此
`serial_read_batch_v1` 继续保持未启用，Gateway 默认 `reject`。fault/replay、cancel/timeout、
persistence/lease loss、crash、`outcome_unknown` 与 packaged compatibility Gate 递延到下一独立
reliability slice；不重跑 live MiniMax，不涉及真实客户、Windows 10 外部主机、SSD/physical cross-host、
签名或 public binary。

## 7.7 MiniMax serial read-batch Rust focused unit-test recovery（2026-08-08，done；compatibility disabled）

7.6 中 Rust unit tests 未执行的状态已关闭。GNU host 因 pinned `rusty_v8 v149.2.0` 没有
`x86_64-pc-windows-gnu` 预编译静态库而收到 HTTP 404；这不是 TraceUSB 业务代码错误。改用
便携 Rust 1.95、LLVM 22.1.8、`cargo-xwin 0.23.0` 构建 `x86_64-pc-windows-msvc`，由于本机
没有 `wine`，直接运行生成的 Windows test executable。

证据：5 个 `traceusb_serial_dispatcher` tests `passed=5/failed=0`，MCP metadata focused
test `passed=1/failed=0`；日志和汇总在
`build/agent-runtime/b24aa20107f365a1d0f06de9e0b28df5c516c7dd/dispatcher-rust-unit-tests.log*`
与 `dispatcher-rust-unit-tests.json`。test-only 的 `serde_json::Value.contains_key` 误用已修正，
canonical source patch SHA256=`6b7e6e1de419af1a7542a8382d6f14a238c4caff9b129f95632a877bb536016b`，
component-only capability verifier=`pass`。
按正确 sidecar 目录重建 strict component verification=`pass`；driver binary SHA256=`229299eae53e0201f5bb92fed584c17b9d9ff8c827a073d3be19d62721b97730` 已与 source lock/component 对齐。

本条只关闭 focused unit-test 缺口；生产 Gateway 仍默认 `reject`，`serial_read_batch_v1` 未启用。
fault/replay、cancel/timeout、lease/persistence loss、crash、`outcome_unknown` 与 packaged
compatibility Gate 仍在下一独立 reliability slice，且不重跑 live MiniMax。

## 7.8 Serial Read Batch 3B process-failure / clean-launcher Gate（2026-08-09，done；compatibility disabled）

本轮完成 `serial_read_batch_v1` 的 3B failure Gate：Runtime OS kill、Backend owning-process kill + lease recovery、Gateway/MCP listener failure、实际 `TraceUSB.exe` clean launcher default-reject、Backend kill 后 production lease expiry/startup recovery。MCP 术语保持架构真实含义：它是 Backend 内 listener/task，不存在独立 MCP service process。

统一证据：`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=`F5F9042F08AEF9C8123F45CEF4AD9131A74A28FC168014174E230E69BCCE3237`，`status=pass`，required 13/13 true。clean launcher package `dist/TraceUSB-3b-process-kill-clean-launcher-v1` 的 strict manifest=`5086/0/0/0`，component verifier=`pass`，production lease wait=`299.798s`；默认 policy=`REJECT`，compatibility=`false`，无 terminal Artifact，Case/process/port cleanup 通过。

质量 Gate：PowerShell parser 1018 个脚本通过；compileall、docs governance、diff check 通过；focused=`200 passed / 1 warning`；fresh backend=`2367 passed / 3 skipped / 1 warning`（1149.34s）。本轮不改变 Gateway production compatibility、不新增 Tool/authority/schema/retry，不调用 live MiniMax，不扩大为真实客户、Windows 10 外部主机、SSD/physical cross-host、签名或 public binary。下一步如继续该候选，只能另开 reliability slice，补齐 packaged compatibility、fault/replay、cancel/timeout、lease/persistence loss 与 `outcome_unknown` Gate；在此之前长期保持 fail-closed `REJECT`。

## 7.9 3B acceptance correction（2026-08-09，active / paused）

7.8 的 `done` 标记被同一 Sol 最终验收降为 provisional：旧 evidence 虽为 `status=pass`，但没有证明 serial-read two-call cut-point、stable clean-launcher kill 前置条件和 live process identity/handle fencing。Codex 已开始定向 remediation，用户随后要求暂停；在 remediation focused/probe、fresh evidence 与定向 Sol recheck 通过前，不得把 3B 写成完成，也不得启用 `serial_read_batch_v1`。

## 7.10 3B remediation final（2026-08-09，done local/source/packaged synthetic；compatibility disabled）

7.9 的 provisional 状态已关闭。fresh aggregator evidence 为
`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，SHA256=
`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，`status=pass`，
`required_count=13`、`required_true_count=13`。Aggregator 现在精确校验 required key 集合，避免
文档计数与实际 artifact 漂移。

本轮只在 probe/test seam 加强 Oracle：四个 source failure probe 使用真实 synthetic two-read
provider，在 Call1 completed 与 Call2 durable RUNNING/latch 后分别验证 Runtime/Backend/Listener
故障；所有故障路径保留 completed prefix、将 Call2 置为 `outcome_unknown`，拒绝 retry/重复执行和
terminal Artifact。Windows guard 对 live executable path、parent、creation time 做重新查询，并在
终止与等待期间使用同一持有式 handle。Clean `TraceUSB.exe` 场景记录稳定 Backend/Runtime/Command
child 与 `[8765, 24142, 24143]` ports，Backend kill 后使用最新 durable lease expiry 等待，再重启并
观察旧 Run=`interrupted`、owner 释放和完整 cleanup。

验证：compileall、PowerShell parser、docs governance、diff check、process guard focused=`6 passed`、
source probes、fresh package strict manifest=`5086/0/0/0`、component verifier 与 clean-launcher
Gate 均通过。产品边界不变：不启用 `serial_read_batch_v1`，不调用 live MiniMax，不宣称真实客户、
Windows 10 外部主机、SSD/physical cross-host、OS hard reset、code signing、public binary 或 GitHub
发布完成。下一步仍是维护现有证据链与交付体验；若要启用 serial-read compatibility，必须另开更高层
reliability/compatibility Gate。

## 7.11 MiniMax serial-read Gate D/E closeout（2026-08-09，保持默认 REJECT）

受控 synthetic-only live MiniMax-M3 serial-read canary 在既有 candidate Runtime fixture 中一次通过：
build/agent-runtime/live-serial-canary-20260809-cleanup-fixed-final/canary.json=status live_transport_pass，
SHA256=B5B024CA92620093C80116AFD5348D0E390379CBA15E364F5A560ADABC18D3B7；两个 case_status_read 按
provider 顺序完成、Run=completed、terminal Artifact/Audit 存在、Registry exact 42、secret scan 与 Case
cleanup 均通过。该证据不允许直接启用 production default。

随后通过 probe-only --serial-read-batch-candidate execution factory 重跑 Findings-first 两个 synthetic
场景。build/agent-runtime/live-quality-gate-20260809-serial-candidate-cleanup/quality.json=status transport_failed，
SHA256=07114FD0AC8FD330C985CFDECD0C50E75C238E1508EDC967F689E9C48B0C64FD；两个场景均为
runtime_status=interrupted、failure_codes=[runtime_error]、case_cleanup=true，没有进入 Findings/Claim/
Review/Report evaluator。按 Gate E 回滚条件，SerialReadBatchPolicy.REJECT、generic Gateway 默认和
production composition 均保持不变；不扩大 catalog、不加 retry/fallback，不把该结果写成 quality pass 或 enabled。
本条只支持一次 live transport candidate 与一次失败的 semantic-entry probe，不代表真实客户、外部 Windows 10、
SSD/physical cross-host、签名或 public binary。

## 7.12 Clean public-history probe（2026-08-09，probe_built；未发布）

使用冻结 source commit 773de88f191f11002e3678b94f8d468573afa357 离线生成 single-root candidate，
未配置 remote、未 push、未改变 private visibility。证据为
build/open-source-readiness/20260809-clean-public-history-v2/evidence.json，SHA256=
44B8E34C4B2C9319C7EA44511AC144299CED6603E23DF014C5B2A76F946EEC78，build_id=CPH-e9a34a73e9ca；
candidate commit=420661bf9d22642a83ba8ef9204f246f26ddfa30，tree=81b2d20af03aa7bfc3b0b6f4be6dbeb0cc575c66。
single-root/object-set/tree/ref/remote/reflog/fsck/worktree checks 均通过。

这是 probe_built，不是 visibility-ready：placeholder identity 使 publication_identity_confirmed=false；
candidate readiness=manual_review_required（blockers=0、manual_reviews=13、warnings=83）。private full-history
audit 的 known-customer blocker 与 103 条人工复核仍保留；最终 public author identity、authorized human Ledger、
fresh final validation、remote/push/visibility 和 binary Gate 仍未执行。

## 7.13 Findings-first fresh package / live semantic candidate（2026-08-10，transport_failed；未启用）

按一次 Sol strategy 周期的停止条件，以 pinned sidecar `b24aa20107f365a1d0f06de9e0b28df5c516c7dd` 构建 fresh
`dist/TraceUSB-live-preflight-20260810`。component verifier=`pass`，strict manifest=`5926/0/0/0`，
portable smoke（`--require-agent-runtime`、venv runtime，非 embedded cross-host）=`exit 0`，packaged
Findings-first Oracle=`pass`，health `switch_safe=true` 且无 active Run/Case。Oracle artifact：
`build/live-validation/20260810-findings-first-fresh-preflight-v1/packaged-oracle.json`，SHA256=
`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。

前置全绿后仅调用一次 synthetic-only MiniMax-M3 `independent_security_finding` single-tool-turn candidate。
`build/live-validation/20260810-findings-first-live-candidate-v1/quality.json`（SHA256=
`0EBA3BD9526D1E2768BA5D4F99ADD2D7668CE03D68B506FE14DCB5528649A389`）为 `status=transport_failed`、
`runtime_status=interrupted`、`failure_codes=[runtime_status_interrupted]`、`case_cleanup=true`；没有进入
Findings/Claim/Review/Report evaluator，未保存 provider raw content，secret scan 通过。按停止条件不重试、不
改变 prompt/contract、不启用 production `REJECT` 以外的策略，也不把 transport 失败解释成语义质量失败或通过。
post-live manifest、health、process/port cleanup 均通过。下一恢复点：只做离线、deterministic 的
`runtime_status_interrupted` 根因/诊断边界定位；之后另开独立 live Gate。该证据不代表真实客户、外部
Windows 10、SSD/physical cross-host、embedded runtime、代码签名、public binary 或 GitHub 发布完成。

## 7.14 Runtime interruption diagnostics matrix（2026-08-10，done local/source deterministic）

为处理 `runtime_status_interrupted` 无法区分安全边界的问题，新增
`docs/design/90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1.md` 与
`scripts/probe_runtime_interruption_diagnostics.py`。probe 不调用 provider，逐一注入 17 个
synthetic fault：Turn/Process/Protocol、stream EOF、Thread/Turn startup、soft/hard timeout、
Gateway/MCP listener、operator cancel、background failure/cancel、lease recovery、
`outcome_unknown` 和 completed-prefix replay。

Turn Driver 的 startup/event-stream failure 现在只保留 allowlisted `code/phase` 并在抛出 bounded
error 前完成 durable fail/cleanup；Store `_mark_unknown()` 同步投影 Run-level `error_code`。验证 artifact
`build/live-validation/20260810-runtime-interruption-diagnostics-v1/interruption.json` 为 `status=pass`，
17/17 场景均通过 owner/admission/process/listener/Case cleanup、无 raw/provider/secret、无 terminal
伪成功和自动 retry/replay。affected focused=`123 passed`、extended focused=`35 passed`，compileall、
docs governance 与 diff check 通过。生产 `REJECT`、Registry exact 42、serial-read compatibility disabled
不变；下一步如重开 live Gate，必须在新的独立周期使用 fresh packaged preflight，不能把本地 matrix 当成
MiniMax semantic pass。真实客户、Windows 10 外部主机、SSD/physical cross-host、签名和 public binary
仍是未完成外部 Gate。

### 7.14.1 Runtime interruption diagnostics targeted remediation（2026-08-10，done；PASS）

同一 Sol 对 7.14 的唯一 P1-1 进行了定向复核。quality probe 保留
`runtime_request_error` / `runtime_request_timeout`，将其映射为
`runtime_request_failure_before_durable_tool`，phase 保持 `unknown`，不猜测 Thread/Turn 边界，
不保存 raw error detail。Registry、exact namespace 与 production policy 从 server-owned posture
读取并在 drift 时 fail closed；当前 `registry_exact=true`、count=`42`、policy=`REJECT`、
`posture_safe=true`。

Source 与 packaged matrix 均为 `status=pass`、17/17 场景通过。artifact 为
`build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/interruption.json`
与
`build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/packaged-interruption.json`，
两者 SHA256 均为
`B5D73570A24D7C4DCCF72364C26798BCE1DC423CF354398B207C7EDBCC36BD48`；关键安全标志
`provider_called=false`、`raw_exception_persisted=false`、`raw_provider_content_persisted=false`、
`secret_scan_passed=true`。

最终 focused regression=`66 passed in 38.75s`；compileall、docs governance 与 `git diff --check` 均通过。

Fresh package `dist/TraceUSB-runtime-interruption-diagnostics-v1-remediation` 的 strict manifest=`462/0/0/0`，
Agent Runtime component verifier（`--strict-package-scan`）=`pass`，pinned commit=
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`，sidecar binary SHA256=
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。Portable smoke 使用外部
`D:\LeStoreDownload\Python311\python.exe`，Case 与 `8765/8766` listener 已清理；该包不含
`TraceUSB.exe` 或 embedded Python，不是最终 USB 发布包。

本次 targeted remediation verdict=`PASS`，无 P0/P1；P2 durable persistence failure、真实
`AgentRunApplicationService` cancel/audit path、TurnStarted 前后 fault order 与更完整 owner/lease/
persistence recovery 组合留待独立 reliability slice。该结果只支持 local/source/packaged synthetic，
不扩大为 live MiniMax 语义质量、真实客户、Windows 10 外部主机、真实 SSD/physical cross-host、
签名、public binary 或 GitHub 发布；生产 `REJECT` 与 serial-read compatibility disabled 不变。

### 7.15 Runtime Cancel Application Integration v1（2026-08-10，source deterministic；生产边界不变）

按 Sol 的下一 bounded reliability 计划，新增 `docs/design/91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1.md`
和 `scripts/probe_runtime_cancel_application.py`，把 `start_run → TaskRegistry → cooperative cancel →
Store/Audit → poll/history → cleanup` 组成单一可复核链路。四个 synthetic 场景（post-bind 无 child、
active side-effecting child、completed race/duplicate、pre-bind unavailable）全部通过；证据为
`build/live-validation/20260810-runtime-cancel-application-v1/cancel.json`，status=`pass`，
`provider_called=false`、无 raw/provider/secret，listener/process/owner/admission/Case cleanup 通过，
Registry exact 42，production policy=`reject`。focused integration=`4 passed`；该证据不启用
`serial_read_batch_v1`、不调用 live MiniMax、不新增 Tool/DB/schema/authority，不代表真实客户、
Windows 10 外部主机、SSD/physical cross-host、签名或 public binary。下一独立顺序为 TurnStarted
前后 fault-order，再考虑 durable persistence fault 与 owner/lease recovery 组合。

### 7.16 Runtime TurnStarted Fault Order v1（2026-08-10，done local/source/packaged synthetic）

按 Sol 的 bounded reliability 计划，新增 `docs/design/92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1.md`、
focused test 与 probe。3 类故障（unexpected process exit、fatal protocol error、stream EOF）在
durable `TurnStarted` 前后各注入一次，共 6/6 synthetic 场景通过；source 与 packaged artifact
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/order.json`、
`build/live-validation/20260810-runtime-turn-started-fault-order-v1/packaged-order.json` payload
相同，SHA256=`6BF21888954C35DBBCCDB2F597AA78692D770650ACE8CB0B0B03C0CBAE4917A8`，均为 `status=pass`。
before 映射 `planning_failed`、无 identity；after 映射 `interrupted`、保留 Thread/Turn identity；
artifact 每场景显式记录 `tool_call_count=0`、`replay_or_retry=false`、
`event_pump_settled=true`、`case_removed=true`，无 Artifact/Audit/ToolCall/replay/retry，清理与
exact 42/REJECT 均通过。focused=`6 passed`，affected runtime regression=`41 passed`，
compileall、docs governance、diff check 通过。fresh package
`dist/TraceUSB-runtime-turn-started-fault-order-v1-remediation2` strict manifest=`5932/0/0/0`、
component verifier=`pass`、portable smoke=`exit 0`；该包使用 package venv，不是 embedded USB 发布包。

本切片已完成 local/source/packaged synthetic Gate。durable persistence fault、owner/lease/
persistence recovery、live MiniMax 和所有外部主机/SSD Gate 留到后续独立切片；不自动重试旧 live
candidate，生产策略继续保持 `REJECT`。

### 7.17 Runtime Durable Persistence Fault v1（2026-08-10，done local/source/packaged synthetic）

新增 `docs/design/93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1.md`、focused test 与 probe，并在
`AgentRuntimeExecution.start()` 为 reserve/启动阶段 `RunStoreError` 增加 bounded
`runtime_durable_store_failed/durable_store` 映射。五个 synthetic 边界全部通过：reserve 无
Run authority、owner acquire=`planning_failed`、TurnStarted bind 不 late-bind、持续 interrupt
写失败保留 recovery-required owner 并在 lease expiry 后收束、finalize 写失败不创建 terminal
authority。

source 与 packaged artifact 为
`build/live-validation/20260810-runtime-durable-persistence-fault-v1/persistence.json` 和
`build/live-validation/20260810-runtime-durable-persistence-fault-v1/packaged-persistence.json`，
payload 相同，SHA256=`D55652E83EBF5FBB37F83953ADE2DA67BC85486F94356F1FE7D4B11CBB0DF8E8`，均为
`status=pass`。focused=`5 passed`，affected runtime/application regression=`57 passed`，
compileall、docs governance、diff check 通过。fresh package
`dist/TraceUSB-runtime-durable-persistence-fault-v1` strict manifest=`5934/0/0/0`、component
verifier=`pass`、portable smoke=`exit 0`；该包使用 package venv，不是 embedded USB 发布包。

每个 scenario 显式记录 0 ToolCall、无 replay/retry、event-pump settled、Case removed、
provider/raw/secret 均无；root recovery-required 场景 `1/5` 且 lease recovery `1/1`。本切片不
新增 Tool/DB/schema/authority/审批 Gate，不调用 live MiniMax，保持 Registry exact 42、生产
`REJECT`、serial-read compatibility disabled。下一步另开 owner/lease/persistence recovery
组合；真实客户、外部 Windows 10、SSD/physical cross-host、签名和 public binary 仍不在本地 Gate。

### 7.18 Runtime Owner / Lease / Persistence Recovery v1（2026-08-10，done local/source/packaged synthetic）

新增 `docs/design/94_RUNTIME_OWNER_LEASE_PERSISTENCE_RECOVERY_V1.md`、focused test 与 probe，
覆盖 owner-release write failure → lease expiry → fresh takeover、stale generation fence 以及
startup recovery fail-once/retry/no-op。内存 process/listener/admission cleanup 与 durable owner
release 分开记录；旧 owner 的四类写操作全部拒绝，active ToolCall 保持
`outcome_unknown`，不创建 terminal Artifact/Audit、不 replay/retry。应用层对 recovery
`RunStoreError` 做 bounded fail-closed，保持旧 owner/lease 供下一次启动重试。

source 与 packaged artifact 为
`build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/owner-recovery.json` 和
`build/live-validation/20260810-runtime-owner-lease-persistence-recovery-v1/packaged-owner-recovery.json`，
payload 相同、SHA256=`a108df2d73b141c1ddd89e3a8a2ac40c3d314956d18b28b1b12bce6cbc5bef02`，均为
`status=pass`。场景 A 通过真实 `AgentRuntimeExecution` + `CodexRuntimeTurnDriver` +
`AgentRuntimeHost` 组合验证 synthetic process、loopback Gateway/MCP listeners、event pump、
admission cleanup 与 durable owner-release failure 的分离；stale rejection=`4`、generation=`1→2`、
running ToolCall→`outcome_unknown`。场景 C recovery attempts=`3`、结果=`0/1/0`、失败快照不变、
成功后 `interrupted/outcome_unknown`、第三次 exact no-op；无 terminal Artifact/Audit、replay/retry/
provider/raw/secret。focused=`3 passed`，affected runtime/application regression=`114 passed`，
compileall、docs governance、diff check 通过。Fresh package
`dist/TraceUSB-runtime-owner-lease-persistence-recovery-v1` strict manifest=`5935/0/0/0`、
component verifier=`pass`、portable smoke=`exit 0`；smoke 后 Case、pycache、`8765/8766` listener
清理。该证据仍不扩大为 live MiniMax、真实客户、Windows 10、SSD/physical cross-host、真实磁盘
损坏、OS process-kill、签名或 public binary；生产 Registry exact 42、policy=`REJECT`、
`serial_read_batch_v1` disabled 不变。

### 7.19 Runtime bounded failure provenance v1（2026-08-10，local/source/packaged synthetic PASS）

上一周期 owner/lease/persistence recovery v1 已在 HEAD `c348733` 完成。本周期不重复 recovery，
而是收口一个影响现场诊断和安全边界的 Runtime 缺口：Process/Protocol failure code 的保留集合
不完整，且 Projector 直接把不受信任的 `ProtocolError.detail` 写入 durable Run。

新增 `backend/app/services/runtime_failure_taxonomy.py`，集中维护 23 个 server-owned failure code
及固定安全描述；Turn Driver 复用 allowlist，Projector 对 ProtocolError 统一固定描述，未知 code
使用 generic fallback。新增 Turn/Projector/Chat 回归和
`scripts/probe_runtime_failure_provenance.py`；source probe 已通过 5/5 synthetic 场景：bounded
code 保留、Run=`interrupted`、无 terminal Artifact、raw/provider/path/secret 不落盘、process
cleanup 通过，Registry exact 42、生产 `REJECT`。fresh packaged probe 复现同一 5/5 结果，
source/packaged payload 相同，SHA256=`e20476787e8c1bc5065c1bf448daa2132a3ef4feb608c0563e45aaee5cd6690c`；
strict manifest=`5938/0/0/0`、Agent Runtime component verifier=`pass`、portable smoke=`exit 0`。

本条不新增 Tool、DB schema、RunStatus、authority、retry/fallback 或审批 Gate；不调用 live MiniMax，
不重试旧 Findings-first candidate。该 Gate 只支持 local/source/packaged synthetic，不代表真实
客户、Windows 10 外部主机、SSD/physical cross-host、OS process-kill、签名和 public binary；
后续如需 live/外部验证，必须另开独立 Gate。

### 7.20 Runtime failure event projector hardening v1（2026-08-10，local/source/packaged synthetic PASS）

在 7.19 bounded taxonomy 收口后继续检查事件投影边界，发现 `ProcessExited.stderr_tail` 与
interrupted `TurnCompleted.error` 仍可能在直接 projector 路径进入 durable Run。新增
`docs/design/96_RUNTIME_FAILURE_EVENT_PROJECTOR_HARDENING_V1.md`，复用 taxonomy fixed detail，
只保留两个 server-authored interruption label；既有 error code、RunStatus、owner fencing、
`outcome_unknown` 和事件顺序不变。未新增 Tool、DB schema、authority、retry/fallback 或审批 Gate，
Registry exact 42、生产 `REJECT`、`serial_read_batch_v1` disabled 保持。

focused projector/taxonomy/Turn regression=`53 passed`，受影响 Runtime/Process/Protocol/Composition/
Quality regression=`140 passed`。source 与 packaged probe 均为 7/7 failure event 场景通过，Run=`interrupted`、
无 terminal Artifact、raw/provider/path/stderr/secret marker 不落盘，process/Case cleanup 通过；
payload SHA256=`9d841f2f7458c87f688d3cb15ec01a537097adfa822ff7c75b4670d05cd21857`。Fresh package
`dist/TraceUSB-runtime-failure-event-projector-hardening-v1` strict manifest=`5939/0/0/0`、component
verifier=`pass`、portable smoke=`exit 0`，smoke 后无 active listener。该证据只支持 local/source/
packaged synthetic，不代表 live MiniMax、真实客户、外部 Windows 10、SSD/physical cross-host、
OS process-kill、签名或 public binary；后续外部验证另开独立 Gate。

### 7.21 Findings-first semantic re-entry harness v1（2026-08-10，source/local/packaged；live transport failed，semantic 未评估）

根据 `docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md` 的下一恢复点，本周期先不直接调用 provider，
而是收口 live Gate harness。新增 `docs/design/98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1.md`；
`probe_live_minimax_agent_quality.py` 现在要求 `--live` 下恰好一个显式 `--scenario`，在 preflight、
Case 创建和 provider 请求前拒绝缺失/多场景；fixture 在 Case 创建前验证；probe-owned Case 的创建、
Evidence 导入、service 初始化与 Runtime 早期异常统一进入 cleanup。失败 artifact 复用 production
failure guidance，记录 closed code/category/phase/reason、durable/completed/`outcome_unknown`/
failed ToolCall counts、`automatic_retry=false`、`semantic_evaluator_entered=false`，不保存 raw
exception/path/stderr/provider/secret。operator runbook 已改为单场景 + `--single-tool-turn-candidate`。

runner focused=`31 passed`；受影响 Runtime/Agent regression=`120 passed`；compileall、docs governance、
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
