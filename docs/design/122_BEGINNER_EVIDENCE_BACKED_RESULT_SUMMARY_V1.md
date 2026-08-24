# Beginner Evidence-Backed Result Summary v1

<!-- traceusb:beginner_evidence_result presentation_only=true no_auto_action=true -->

## 1. 触发证据

2026-08-24 使用repository-owned、provider-free fixture在真实Browser审计。current Case含1条Evidence、同一
terminal Run含1条accepted confirmed Claim与1条accepted hypothesis；Case Findings正确投影为
`confirmed=1/advisory=1`，而terminal Turn按安全契约仍为`advisory=true/confirmed_fact=false`。

审计确认：zh-CN/en-US、1280×720与390×844的latest Turn默认面只显示Turn narrative、活动计数与“引用1条
可核验材料”，不显示同Run的item-level confirmed/advisory Finding，也不显示Evidence filename。新手需打开长
`调查详情`Drawer、滚动并展开Findings，再点击Evidence和`打开 Artifact`，才能知道
`EV-20260801-0001`对应`bulletin.txt`。Browser前后Audit/Run/ToolCall/Evidence/Command/Attachment保持
`6/1/3/1/0/0`，console=`0/0`。

## 2. 目标

- latest Turn默认面直接分开“材料支持的判断”与“还不能确认”，不要求先理解Claim、ToolCall或Evidence ID。
- 只展示`finding.authority.run_id == turn.runtime_context.run_id`的current-Case Findings；不得把其他Run或其他Case
  的Finding挂到当前回答。
- Turn narrative继续明确为advisory；item-level confirmed Finding才可显示为已核验，二者不得互相升级。
- Evidence标签优先显示existing current-Case Evidence read API中的`original_filename`，并可复用Artifact Viewer追溯；
  不在默认面展示absolute path、SHA256、Claim ID、Run ID或ToolCall ID。
- 没有filename authority、Evidence read失败、Case/Run不匹配或Finding无有效Evidence时fail closed，不伪造名称、
  不把Finding写成confirmed。

## 3. Authority与投影规则

新增pure presentation projector，只消费：

- current `case_id`、Turn的`case_id`与`runtime_context.run_id`；
- `CaseFindingsResponse.case_id/findings[]`中的`confirmed_fact`、`advisory`、`text`、`evidence_refs`和
  `authority.case_id/run_id`；
- existing `GET /api/cases/{case_id}/evidence`返回的item-level
  `case_id/evidence_id/original_filename`。

投影必须满足：

1. Findings response Case与当前Case不一致时返回空结果；
2. Turn缺少Run ID时返回空结果；
3. 只纳入同Case、同Run的Finding；
4. confirmed item还必须`confirmed_fact=true`、`advisory=false`且至少有1个Evidence ref，否则不进入confirmed；
5. advisory item必须`confirmed_fact=false`且`advisory=true`；unknown组合丢弃；
6. Evidence响应失败或任一item不属于current Case时不建立verified Evidence映射；confirmed item必须至少解析到1个
   current-Case Evidence，不能只凭Finding中的opaque ref显示为已核验；
7. Evidence filename映射只保存bounded basename；duplicate ID、缺失、空值或path-like filename使用固定双语“材料”
   标签，Evidence ID仅作为打开Artifact所需opaque ref；
8. 按原Findings deterministic顺序显示，latest Turn每组最多3项，多余项显示bounded count，不从narrative、
   Tool result或raw path推断内容。

## 4. 默认面与交互

- latest assistant card在narrative之后、技术活动组之前显示compact“本轮核验结果”。
- confirmed与advisory使用不同标题、色彩和普通语言；mixed结果同时显示，不能用一个全局confirmed标签覆盖整段回答。
- 每条confirmed/advisory文本来自verified Findings projection。Evidence按钮优先显示filename；点击只打开existing
  Artifact Viewer，不写Audit、Run、Evidence或Command。
- older Turns、无同Run Finding、Findings loading/error/degraded状态保持现有Turn展示；不把缺失Finding解释为
  “没有安全问题”。
- 不增加自动追问、自动发送、自动Command、自动打开Drawer或新的默认CTA。

## 5. 安全与非目标

- 不修改backend Claim/Findings/Turn contract，不把terminal Turn的`confirmed_fact`改为true。
- 不新增API、DB schema、Runtime Tool、第43个Tool、provider调用、审批Gate或领域mutation。
- 不解析assistant narrative，不从Evidence文件内容、filename或Tool summary推断事实。
- 不把synthetic fixture写成真实客户结论，不形成physical cross-host、code signing、public binary或release acceptance。

## 6. 验收

- pure projector表驱动覆盖same-Run/cross-Run/cross-Case、confirmed/advisory/invalid组合、Evidence缺失、Evidence item
  cross-Case、filename path-like与bounded 3-item overflow。
- source/UI-state覆盖existing Evidence API复用、Case generation fence、latest-only rendering、Artifact Viewer复用、
  no raw path/Claim/Run/ToolCall默认展示与no-auto-action。
- Browser覆盖zh-CN/en-US、1280×720/390×844：无需打开详情即可看到confirmed与advisory item、filename与对应关系；
  无横向溢出，console error/warning=`0/0`。
- 点击Evidence前后Audit/Run/ToolCall/Evidence/Command/Attachment计数不变；Chat不发送、provider/Command不调用。
- frontend focused/full UI-state、case-fencing、TypeScript/Vite build、500000-byte bundle Gate、backend direct
  regression、compileall、docs governance与`git diff --check`通过。

## 7. 实现与验收结果

实现新增pure `deriveBeginnerEvidenceResult()`：要求Turn Case、Findings Case与current Case一致，并按
`turn.runtime_context.run_id`过滤item-level authority。confirmed必须`confirmed_fact=true/advisory=false`且至少有
1个Evidence ref；advisory必须为相反的合法组合，未知flag、缺Run、cross-Case/cross-Run、空/超界Claim均fail
closed。每组保留deterministic前三项并显式显示overflow；4000字符Claim保持完整语义，长文本只通过可展开UI收起，
不在projector中静默截断。

Console将Findings与existing Case Evidence API作为一次latest-read组合提交；Findings做Case identity assertion，
Evidence响应每个item必须重新匹配current Case后才提取ID与filename。Evidence读取失败、item Case错配或Finding ref
无法解析到current-Case Evidence时，confirmed默认投影fail closed；advisory文本仍可显示但不提供未验证Artifact入口。
duplicate Evidence ID、path-like/control/过长filename不采用first-wins，而回退普通“材料”。latest assistant card新增
“本轮核验结果”，desktop mixed结果双栏、mobile单栏；filename直接打开existing Artifact Viewer。Turn全局trust、
原Findings Drawer与全部技术authority保持不变。

current-tree Gate：frontend UI-state=`176 passed`、case-fencing=`6 passed`；backend Case Findings/Case read/Evidence/
Agent Run regression=`44 passed / 1 warning`。TypeScript/Vite build与bundle Gate通过，Console=`490278 bytes`、
Timeline=`20126 bytes`、largest vendor=`498237 bytes`；compileall、docs governance与`git diff --check`通过。

真实Browser fixture覆盖zh-CN/en-US、1280×720/390×844：默认面直接显示1条confirmed、1条advisory与
`bulletin.txt`，不显示Evidence/Claim/Run/ToolCall ID，无横向溢出，filename一次点击进入Artifact Viewer；fresh
console=`0 error / 0 warning`。Browser前后Audit/Run/ToolCall/Evidence/Command/Attachment=
`6/1/3/1/0/0 → 6/1/3/1/0/0`。ignored evidence=`build/browser-qa/
beginner-evidence-backed-result-final-20260824T033717Z/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code，未发送Chat、执行Command、上传文件或新增领域mutation；不扩大为
真实客户、physical cross-host、code signing、public binary、remote CI或release acceptance。
