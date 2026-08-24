# TASK_PROGRESS

状态：idle
周期：beginner-evidence-result-comprehension-v1
更新时间：2026-08-24（Asia/Shanghai）
base：cdc97e0
分支：codex/beginner-guided-investigation-v1

## 当前目标

- 建立包含至少1条repository-owned synthetic Evidence的provider-free completed Turn，真实验证完全不懂溯源的
  操作员能否一眼回答“用了哪条材料、材料支持什么、哪些还不能确认、下一步是什么”。
- 同时覆盖advisory与Evidence-backed confirmed presentation，检查默认面是否仍要求理解Evidence ID、Tool、Artifact、
  Coverage或内部status，且不得从narrative反推事实。
- 只复用正式Case/Evidence/Run/ToolCall/Audit service与projector；不直接改DB，不新增API、第43个Tool、provider调用、
  自动发送、自动Command或审批Gate。

## 恢复点 / 下一步

- 切片base=`cdc97e0`、分支=`codex/beginner-guided-investigation-v1`；Vite=`127.0.0.1:5173`，main Backend=
  `8000`，Active Case=`CASE-20260824-BEGINNER-HARDEN`。
- 已在ignored `build/browser-qa/beginner-evidence-result-v5/TraceUSB`通过正式Case/Evidence/Runtime
  Store/Projector/MCP Bridge构造provider-free terminal Run：Case=`CASE-20260801-FINDINGS`、Run=
  `AGRUN-b38af00337434f8bb68a2cd4202bb2c3`、Evidence=`EV-20260801-0001`；Findings=
  `confirmed 1 + advisory 1`，Turn仍为`advisory=true/confirmed_fact=false`、Command=false。fixture摘要见同目录
  `fixture.json`；`calls_llm=true`只是Runtime response contract字段，不作为provider调用证据。
- 两个先行ignored fixture因自定义semantic Claim进入`outcome_unknown`而停止，未自动retry原Run；最终fixture改为直接
  复用`test_case_findings.py::_prepare_claims`的已验证正式链后单独terminalize，没有修改DB或手写Artifact。
- isolated fixture与Browser审计已完成；QA Backend已停止，main Backend PID=`8208`恢复到
  `build/browser-qa/beginner-hardening-current/traceusb-home`，Active Case=`CASE-20260824-BEGINNER-HARDEN`。

## Browser基线缺陷（已关闭）

- isolated Backend PID=`37044`。Browser前后DB计数均为Audit/Run/ToolCall/Evidence/Command/Attachment=
  `6/1/3/1/0/0`；未发送Chat、未调用provider、未执行Command或创建新Evidence。
- 默认latest Turn只显示全局`advisory` narrative、`引用1条可核验材料`和活动计数；同一Run已有的
  `1 confirmed + 1 advisory` item-level Findings完全不进入默认面。zh-CN/en-US、1280x720/390x844均无法直接看到
  confirmed Claim文本、hypothesis文本、Evidence filename或两者对应关系。
- 新手要复核confirmed item需依次打开`调查详情`、在长Drawer中滚动、展开`Evidence-backed Findings`；要知道
  `EV-20260801-0001`是什么文件还需点击Evidence并再次点击`打开 Artifact`。此时才看到
  `EV-20260801-0001-bulletin.txt`，同时暴露path/SHA256/range等技术字段。默认路径不能直接回答“哪条材料支持哪条
  已核验判断”。
- 桌面/移动端无横向溢出，assistant top约zh desktop=`381px`、zh mobile=`465px`、en mobile=`546px`；fresh Browser
  console=`0 error / 0 warning`。布局本身不是本轮主缺陷。
- 冻结方向：只把current-Case Findings中`authority.run_id == turn.runtime_context.run_id`的item-level authority带入latest Turn；
  confirmed与advisory永久分栏，Turn narrative仍保持advisory。Evidence人话标签只复用既有current-Case
  `GET /api/cases/{case_id}/evidence`的`original_filename`，缺失/错误时fail closed回退为普通“材料”而不是伪造名称。
  不改backend Findings/Claim/Turn flag，不新增API/Tool/DB/审批或自动动作。

## 最终结果

- 新增pure same-Case/same-Run Findings projector与latest Turn“本轮核验结果”；confirmed/advisory永久分栏，Turn
  narrative仍advisory。Evidence filename复用existing read API；Evidence读取失败、item Case错配或ref未解析时confirmed
  fail closed，missing/path-like/duplicate filename回退普通材料；默认面不展示
  Evidence/Claim/Run/ToolCall ID、path或SHA256。
- focused/full gates：frontend UI-state=`176 passed`、case-fencing=`6 passed`；backend direct=`44 passed / 1 warning`；
  TypeScript/Vite build与bundle通过，Console=`490278 bytes`、Timeline=`20126 bytes`、largest=`498237 bytes`；
  compileall、docs governance与diff check通过。
- Browser final覆盖zh-CN/en-US、1280×720/390×844：1 confirmed、1 advisory与`bulletin.txt`默认可见，filename
  一次点击打开Artifact Viewer，无overflow，fresh console=`0/0`。前后DB counts=`6/1/3/1/0/0`不变；evidence=
  `build/browser-qa/beginner-evidence-backed-result-final-20260824T033717Z/browser-qa.json`。
- 未调用MiniMax/provider/Claude Code，未发送Chat、执行Command、上传、push或触发remote CI。本切片只证明
  source/local synthetic UX；physical cross-host、真实客户、code signing、public binary与release acceptance不变。

## 后续入口

- 从本切片本地提交后的HEAD继续真实Browser小白路径，优先审计“已看懂结果后，下一步是否具体且能直接补充材料并
  继续”的闭环；保持no-auto-send、no-auto-Command、exact 42与Evidence/Case/Audit/secret边界。
