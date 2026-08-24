# TASK_PROGRESS

状态：idle
周期：beginner-recovery-and-trust-language-v1
更新时间：2026-08-24（Asia/Shanghai）
base：02258579e2d59864eb90c79759168f7ef49e0af8
分支：codex/beginner-guided-investigation-v1

## 已完成

- 默认首屏将`prototype_full_access`、`Evidence Gate`、`DURABLE CONVERSATION`、`Run History`与
  `advisory / not confirmed`替换为不弱化风险的双语普通语言；raw policy与完整技术工作台渐进披露。
- History/First-Run Settings、Readiness、Bootstrap及Mission读取失败使用closed diagnostic；History CTA只重新读取
  current-Case有效Turns，保持Case/lifecycle/latest-read fence，不调用Chat/provider/Command/mutation。
- blocker CTA使用strict target，直接展示并聚焦首项原因；blocker/authority保持技术详情collapsed，decision/delivery
  进入既有实际处理面板；阻塞/authority/decision状态不再同时显示首次三步卡。
- Browser额外发现并修复：关键Action Policy标签被`nowrap`截断；Backend中断时First-Run误称“没有案件”且仍允许
  创建/演示/恢复。未知Case authority现在不证明absence，所有Case入口fail closed，只保留只读重试。

## 验证证据

- frontend UI-state=`174 passed`；case-fencing=`6 passed`。
- TypeScript/Vite build、500000-byte bundle Gate通过；Console=`485634 bytes`、largest vendor=`498237 bytes`、
  Timeline=`14847 bytes`。
- backend Case bootstrap/Mission/staged attachment/Agent Run=`43 passed / 1 warning`。
- Browser：zh-CN/en-US、1280×720/390×844、正常/Backend unavailable/recovery/synthetic blocker均无横向溢出；
  fresh正常/中断/恢复console=`0/0`，中断只显示`read_failed_http_500`且Case操作disabled，恢复保留
  `CASE-20260824-BEGINNER-HARDEN`与exact draft；blocker CTA前后Audit=`3→3`、Run/Evidence/Command=`0→0`，
  target focus与technical collapsed通过。
- compileall、docs governance、`git diff --check`通过。

## 边界 / 下一步

- 未调用MiniMax/provider、Claude Code，未执行Command、上传、领域mutation或push；不扩大为真实客户、physical
  cross-host、code signing、public binary或release acceptance。
- 下一周期继续真实Browser小白路径：优先验证一条provider-free简单调查闭环，审计重复材料CTA及首次有效Turn后的
  “得到什么、还缺什么、下一句问什么”是否足够清楚；保持exact 42、Evidence Gate、Audit、Case fencing与
  no-auto-action。
