# Beginner End-to-End Pre-Freeze Acceptance v1

## 1. 目的

TraceUSB内部第一版的各个beginner切片已经分别通过focused与Browser验证，但“完全不懂溯源的操作员”是否能在同一
Case中连续完成首次授权、补充材料、显式发送、理解Evidence-backed结果、处理blocker并看到Review/Report交付状态，
仍缺一条current-tree端到端证据。

本切片是pre-freeze acceptance，不新增产品能力。若路径暴露P0/P1缺陷，只允许做有界修复；若无缺陷，则只固化验收
证据和发布恢复点。

## 2. Acceptance路径

在全新isolated synthetic `TRACEUSB_HOME`中执行：

1. 空首页进入First-Run；
2. 通过现有UI创建并选择Case；
3. 填写操作员、授权依据、目标范围和调查目标，明确勾选授权；
4. 进入AI Investigation Console，确认目标只预填、不自动发送；
5. 从Composer上传repository-owned synthetic `.log`，确认只形成staged Attachment与Audit，并加入本次消息；
6. 操作员显式点击`发送给 AI`；
7. exact test-only provider驱动真实Runtime依次执行Evidence import、Evidence-gated Claim、waiting_customer Task、
   Investigation Review和brief Final Report Draft，最后返回bounded terminal text；
8. 默认面同时可理解地显示本轮材料receipt、Evidence-backed限定判断、仍待确认项、blocker和交付状态；
9. 在blocker近端再次补充第二份synthetic材料，确认卡片切换为“已加入但尚未核验 / 回到输入框”，不自动发送或resume；
10. zh-CN/en-US与desktop/390×844均可达、无横向溢出，技术authority仍可展开复核。

## 3. Test-only provider契约

只允许使用existing `traceusb.test_codex_provider_script.v1`：

```text
evidence_import_staged
claim_propose
task_create(initial_status=waiting_customer)
investigation_review_generate
final_report_draft_generate(variant=brief)
terminal text
```

要求：

- provider script在首次材料staging后按实际Attachment ID生成，并在同一isolated home的backend重启时显式注入；
- source file是repository-owned synthetic marker，不含客户、凭据、真实网络标识或secret；
- expected Evidence ID必须由empty Case的生产sequence规则确定并在结果后复核，不能伪造写入；
- Claim只描述synthetic marker的bounded observation，带明确Coverage与限制，不形成incident attribution、credential
  compromise、账号接管、恶意性或主机安全结论；
- test provider仍必须通过真实pinned Runtime、Responses translation、Gateway、HTTP MCP、Evidence Gate、Audit和durable
  writers；它不替代这些组件，只替代外部provider stream；
- `MiniMax_API_KEY`从QA进程移除，不调用外部网络或live provider。

## 4. Authority与安全断言

- First-Run授权声明是workflow authority，不是Evidence或incident fact；
- upload完成只表示Attachment staged，显式Turn中的Runtime import成功后才能形成Evidence；
- confirmed Claim必须引用同Run prior completed ToolCall和current-Case Evidence，并由Evidence Gate接受；
- Report/Review只能消费durable verified Claim；AI terminal narrative仍为advisory；
- waiting_customer Task必须在Mission中保持，第二次补料不自动resume；
- Browser current-turn selection不能成为Case/Task/Claim authority；
- 全程不执行Windows Command，不创建Confirmation/Approval，不使用凭据，不写`TRACEUSB_HOME`外路径。

## 5. 允许的mutation

Browser用户动作允许：

- Case创建与Active Case设置；
- Case bootstrap授权/目标保存；
- 两次existing Attachment staging与Audit；
- 一次显式Agent Run及其Runtime ToolCall、Evidence、Claim、Task、Review/Report Artifact和对应Audit。

第二次blocker补料后的`回到输入框`动作必须POST=`0`且所有领域计数不变。禁止Chat自动重试、第二次send、Command、
Task resume/transition、Blocker Recovery link、Customer Request Pack或外部provider调用。

## 6. 验收矩阵

### Browser

- First-Run四个必填字段、授权checkbox、Case identity和objective handoff；
- upload前后Run=`0`且没有Chat POST；
- explicit Send只有一次，terminal Run可从durable history恢复；
- confirmed/advisory/result/blocker/report使用普通语言，默认面不要求理解opaque IDs；
- blocker补料selected状态单CTA、focus/live notice、no-auto-send/no-resume；
- zh-CN/en-US × desktop/390×844无横向溢出，browser console error/warning=`0/0`。

### Durable

- Attachment SHA256、Evidence SHA256与synthetic source一致；
- exact一条accepted confirmed Claim并保留Coverage/limitations；
- exact一个waiting_customer Task与Mission blocker；
- Review和brief Final Report Draft artifact存在、路径/hash/Audit可复核；
- no Command、Confirmation、Approval、额外模型驱动Graph Tool、无Evidence Graph mutation或外部secret；
- 允许accepted confirmed Claim触发existing deterministic verified-Claim Graph projection；该投影必须只包含current-Case
  Claim/Evidence authority，且不能被描述为显式`graph_hypothesis_commit`调用；
- restart后Case/Run/Turn/Claim/Task/Report仍可读。

### Regression / release

- frontend UI-state、Case fencing、TypeScript/Vite build与500000-byte bundle Gate；
- backend First-Run/attachment/Runtime/Claim/Task/Review/Report focused与direct regression；
- exact 42、docs governance、compileall、diff check；
- push后远端CI必须到terminal success才可继续合并；本地green不能冒充remote pass。

## 7. 非目标

- 不验证live MiniMax语义质量、真实客户或真实Security EVTX；
- 不验证真实SSD/different physical host、code signing、public binary或商业release；
- 不新增Tool/analyzer/schema，不启用serial read batch，不改变Full-Access Prototype或商业5A默认值；
- 不把synthetic accepted Claim写成真实漏洞、真实入侵、真实账号失陷或release acceptance。
