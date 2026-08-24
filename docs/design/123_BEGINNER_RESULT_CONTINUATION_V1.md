# Beginner Result Continuation v1

<!-- traceusb:beginner_result_continuation presentation_only=true no_auto_send=true exact_tools=42 -->

## 1. 触发证据

2026-08-24在repository-owned、provider-free completed Turn fixture上继续真实Browser审计。latest Turn已能直接显示
`1 confirmed + 1 advisory + bulletin.txt`，但结果上方“调查下一步”仍为：

```text
可以继续让 AI 关联现有材料，并解释一个明确的下一步。
CTA=查看详情
```

此时同一Run已有明确“还不能确认”项，Turn narrative也建议补充日志；新手仍需自己推断应回到Composer、找到材料入口、
上传后再显式发送。结果、缺口、补料与继续没有形成单一可操作路径。代码审计同时确认Case中任意历史`staged`
attachment即被解释为`start_with_materials`，即使它没有加入本次消息，可能形成假ready。

Browser基线：Case=`CASE-20260801-FINDINGS`、Run=`AGRUN-b38af00337434f8bb68a2cd4202bb2c3`；
默认下一步唯一CTA=`查看详情`，no horizontal overflow，console=`0/0`。只执行GET，前后
Audit/Run/ToolCall/Evidence/Command/Attachment=`6/1/3/1/0/0`。

## 2. 目标

- 当latest Turn的current-Case exact same-Run projection仍含合法advisory Finding时，下一步直接说明应补充能核对同一
  时间、账号、主机或网络目标的日志、告警或截图，并提供唯一“补充材料”CTA。
- 当至少1项材料已经加入current-turn message selection时，下一步改为“材料已加入本次消息；显式发送后AI才会重新
  核验”，CTA只聚焦Composer。
- 上传/选择本身不得解除advisory、blocker或Evidence gap，不创建Run、Evidence、Claim、Task、Command或confirmed fact。
- Case历史中未被选择的`staged` attachment不得再写成“本次消息已经准备好”；只能引导用户打开既有案件材料并选择。

## 3. Authority与状态输入

不新增fetch或持久化authority。Console复用：

1. `deriveBeginnerEvidenceResult()`输出的same-Case/same-Run advisory item count；该投影已验证Turn Case、Findings Case、
   Finding authority Run与合法flag，不从narrative/raw suggestion推断。
2. current component中的message-scoped `turnMaterials` selection；它在Case切换时清空，上传成功后才加入，发送成功后只
   清除已dispatch refs。
3. existing current-Case attachment list，仅用于识别“存在未选择的staged材料”，不能替代current-turn selection。

`deriveInvestigationNextStep()`新增两个presentation-only结果输入，并把既有Findings读取状态纳入相关Turn的
fail-closed authority：

```text
findings_loading: boolean
findings_error: boolean
has_same_run_advisory_finding: boolean
selected_turn_material_count: non-negative integer
```

只有latest Turn属于current Case且带Runtime Run ID时，Console才把Findings loading/error传入；没有可关联Turn时这条读取
不会阻塞First-Run。`refresh`复用既有Case/lifecycle/read-epoch fence重读Findings。上述输入都不能作为Evidence、Claim、
任务完成或provider调用证明。

## 4. 新状态与优先级

既有Case mismatch、loading/read failure、degraded/invalid authority、`outcome_unknown`、operator decision、active Run、
material processing、blocker与Evidence/attachment漂移优先级不变。在这些fail-closed状态之后：

1. `selected_turn_material_count > 0 && has_same_run_advisory_finding`
   → `continue_with_materials / focus_composer`；
2. `selected_turn_material_count > 0`
   → existing `start_with_materials / focus_composer`；
3. current Case存在`staged` attachment但selection为空
   → `select_case_material / open_details(materials)`；Drawer直接聚焦并滚动到Case材料选择区；
4. `has_same_run_advisory_finding`
   → `verify_pending_findings / add_materials`；
5. 之后才进入既有no-Evidence、first Evidence、delivery与Mission continuation分支。

blocker的selection-aware补料属于后续独立切片；本轮不能因普通same-Run advisory覆盖真实blocker、decision、unknown或
authority recovery。blocker判断也必须早于新增presentation input的bounded validation，非法count不能覆盖真实blocker。

## 5. 交互与文案

- `verify_pending_findings`：普通语言说明“仍有待确认判断”，并给出材料类别与关联维度；唯一CTA打开existing multiple
  file picker。
- `continue_with_materials`：明确材料只“加入本次消息”，没有自动发送、自动导入或重新核验；唯一CTA只聚焦Composer。
- `select_case_material`：明确Case已有材料但尚未加入本次消息，CTA打开existing调查详情供手工选择。
- historical-staged状态由next-step独占材料入口，Composer不再同时显示竞争性的“添加材料”；fresh/no-Turn时仍保留
  三步新手起步面板。
- `start_with_materials`同步修正为message-scoped语义，不再说成仅“放入案件”即ready。
- 全部文案进入typed `zh-CN/en-US` catalog；不显示Finding/Claim/Run/ToolCall ID或raw suggestion。

## 6. 安全与非目标

- 不新增API、DB、Runtime Tool、第43个Tool、provider调用、审批Gate、自动retry或Notebook重构。
- 不自动发送Chat、不执行Command、不上传provider、不自动打开详情/Artifact。
- 不把staged attachment写成Evidence，不把selection写成调查已继续，不把advisory升级为confirmed。
- 不改变Full-Access Prototype、Case fencing、Evidence Gate、Audit、secret boundary、single-writer、10-step或production
  `REJECT`。
- 不把synthetic Browser结果扩大为真实客户、physical cross-host、code signing、public binary或release acceptance。

## 7. 验收

1. pure projector覆盖same-Run advisory/no advisory、selected/no selection、unselected historical staged以及上述所有更高
   优先级状态不被覆盖。
2. source/UI-state证明advisory boolean来自`deriveBeginnerEvidenceResult()`，selection来自current `turnMaterials`，CTA
   只复用file picker/focus/details且没有`submit()`。
3. Browser复制fixture后覆盖zh-CN/en-US、1280×720/390×844：无staged材料、历史staged、有历史Turn的selected、
   fresh/no-Turn historical-staged四种状态各为完整2×2矩阵；CTA分别为`添加材料`、`选择已有材料`和`回到输入框`，
   selected材料filename可见，无横向溢出、console=`0/0`，Drawer与Composer焦点可达。
4. 上传阶段只允许existing attachment staging mutation：Audit/Attachment各+1；Run/ToolCall/Evidence/Command不变，
   access log无`POST /api/agent/chat`，不点击Send/Enter。
5. frontend UI-state、case-fencing、TypeScript/Vite build、500000-byte bundle Gate、backend staged attachment direct
   regression、compileall、docs governance与`git diff --check`通过。

## 8. 实现与验收结果

Console在构造next-step model前复用`deriveBeginnerEvidenceResult()`，只把latest Turn exact same-Run合法advisory是否
存在投影为boolean；current-turn selection只传bounded count。projector新增`verify_pending_findings`、
`continue_with_materials`与`select_case_material`。安全/authority/blocker优先级不变；selected material只表示message
ref ready，不解除任何advisory或blocker。历史staged attachment不再触发`start_with_materials`，而是用typed
`materials` target打开既有Drawer并把焦点/滚动直接带到Case材料区；选择后纯前端切换为显式继续状态。
提交前只读审计进一步关闭了四个缺口：相关Turn的Findings loading/error现在fail closed且refresh会重读Findings；
blocker早于非法presentation input；historical-staged不再同时暴露Composer upload；fresh/no-Turn staged仍保留三步起步面。

current-tree Gate：frontend UI-state=`176 passed`、case-fencing=`6 passed`；TypeScript/Vite build与bundle Gate通过，
Console=`494198 bytes`、Timeline=`18810 bytes`、largest vendor=`498237 bytes`。backend staged attachment + turn material
direct regression=`16 passed / 1 warning`，Runtime config=`10 passed`，exact 42-tool wire schema=`1 passed`；compileall、
docs governance与`git diff --check`通过。

Browser使用最终chunk `app-investigation-console-B5hZmaYG.js`（`494198 bytes`，SHA256=
`979A5AB33D4BF969D8E477BCA9F9791FB225BB8F7662FB893ACF502530866A72`）与复制的provider-free fixture。无staged、
historical-staged、fresh/no-Turn staged、selected四种状态各完成zh-CN/en-US × 1280×720/390×844，matrix=`16/16`、
focus=`4/4`、6个tab console=`0/0`，全部无横向溢出。初始唯一`添加材料 / Add material`；历史材料唯一
`选择已有材料 / Choose existing material`且no-Turn三步面仍在；选择后唯一继续CTA=`回到输入框 / Return to input`，
filename可见，Drawer与Composer焦点通过。

两个隔离fixture各通过existing `POST /api/agent/attachments` staged同一tracked synthetic
`15_linux_auth.log`；结果fixture DB从`6/1/3/1/0/0`变为`7/1/3/1/0/1`，no-Turn fixture从
`2/0/0/0/0/0`变为`3/0/0/0/0/1`。两次都仅使Audit/Attachment各+1，Run/ToolCall/Evidence/Command不变；
source/staged size=`434`且SHA256均为`CF21A3378E8398187537E80EC30DA4AC9452BBBFEB10BC2E3E426F058A88AF61`。
所有access log中只有这两次attachment POST，`POST /api/agent/chat=0`、Command POST=`0`；选择不写DB。ignored
evidence=`build/browser-qa/beginner-result-continuation-current-final-20260824T124430/browser-qa.json`，SHA256=
`B8F281F47A54C9D4CE5710F5F85B23E4209D29928188FB7D6F820A8C7F86F419`，verifier=`17/17 pass`；原fixture未修改，
viewport、tabs、QA PID与8013–8015 listeners已清理。

本切片未点击Send/Enter，未调用MiniMax/provider或Claude Code，未执行Command、创建Evidence/Run/Claim或push；只证明
source/local synthetic UX，不扩大为真实客户、physical cross-host、code signing、public binary或release acceptance。
