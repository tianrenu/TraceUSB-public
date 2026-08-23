# TASK_PROGRESS

状态：idle
周期：beginner-guided-investigation-v1
更新时间：2026-08-24（Asia/Shanghai）
base：5a92269ef772ea1a06c062c6ad0e13b001683662
分支：codex/beginner-guided-investigation-v1

## 最终结果

- Browser direct First-Run已证明并修复objective handoff race：pending objective不再被Case初始化空draft覆盖。
- Composer恢复顺序保持existing process-local Case draft优先；pending objective和无历史时durable bootstrap
  objective只预填，不自动发送或创建Run。
- 空对话新增lazy三步调查起步面板，普通语言覆盖告警/截图、疑似账号失陷和电脑异常/异常外联；材料按钮
  复用现有picker，不新增upload authority。
- prompt/objective CTA只填Composer；Browser验证点击后Run total仍为0。
- empty-state Composer使用normal flow，不再遮挡起步面板；History读取失败、未解决Run、cross-Case和材料
  authority异常均fail closed；无材料明确为可选，mixed usable+unknown/invalid显示attention。
- pending objective按Case绑定；移动端模板回填后聚焦并滚动到Composer，不自动发送。
- 未新增API、DB schema、Runtime Tool或第43个Tool；Evidence Gate、Case fencing、Audit、10-step、secret与
  production `REJECT`不变。

## 验证证据

- Frontend UI-state：`171 passed`；case-fencing：`4 passed`。
- TypeScript/Vite build与bundle Gate：`pass`；Console=`497372 bytes`、largest vendor=`498237 bytes`、Beginner
  lazy chunk=`3933 bytes`。
- Backend bootstrap/Mission/staged attachment/Run focused regression：`43 passed / 1 warning`；Python
  compileall、docs governance与`git diff --check`通过。
- Synthetic Browser QA：before direct Composer=`""`；after direct exact objective保留、refresh恢复、prompt只填不
  发送、Run total=0、zh-CN/en-US、1280×720/390×844、no horizontal overflow、empty Composer static、fresh
  console=`0 error / 0 warning`。ignored evidence：initial=`logs/browser_qa/beginner-first-use-20260824-010747/browser-qa.json`；final current-tree=`logs/browser_qa/beginner-hardening-final-20260824-022719/browser-qa.json`。
- 本轮未调用MiniMax/provider或Claude Code，未执行Command、未上传文件；Browser HMR迭代错误不作为final
  console证据，最终使用全新tab核验为`0/0`。

## 恢复点 / 下一步

- 权威设计：`docs/design/118_BEGINNER_GUIDED_INVESTIGATION_START_V1.md`；状态已同步到Status Matrix、
  CURRENT_STATE与ROADMAP。
- 下一轮继续真实Browser新手路径，优先实现默认可见的Mission current-phase/single-next-action strip；之后处理
  普通语言recovery CTA与`prototype_full_access`/Evidence/Claim/Artifact/Run术语渐进披露。
- 当前尚未push/remote CI/merge；不声明所有新手调查场景完成，也不扩大为真实客户、physical cross-host、
  code signing、public binary或release acceptance。
