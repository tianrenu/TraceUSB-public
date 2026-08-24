# TraceUSB 当前开发状态

<!-- traceusb:runtime_tool_boundary exact=42 -->
<!-- traceusb:latest_completed_slice id=beginner-end-to-end-prefreeze-acceptance-v1 -->

更新时间：`2026-08-24 +08:00`

本文档只保存上下文压缩或新会话接手所需的**当前快照**。历史过程由Git保留；逐项能力证据见
`docs/design/22_P0_STATUS_MATRIX.md`，未来排序见`docs/dev/ROADMAP.md`，正在执行的长任务断点见
`docs/dev/TASK_PROGRESS.md`。

## 1. 当前阶段

- 产品阶段：**P1 feature-rich release-candidate**。
- 治理阶段：**Internal First-Version Functional Complete / Pre-Freeze Stabilization**。
- 默认入口：`AI Investigation Console`；其他页面是inspector / viewer / settings。
- Runtime Registry：**exact 42**，internal v1 frozen；默认10-step Agent Loop。
- source-only GitHub发布、public identity、Human Ledger和remote source CI已有历史完成证据；这不等于public binary、
  code signing或完整release acceptance。

当前工程只继续pre-freeze缺陷修复、可靠性收敛、治理一致性和有明确现场闭环证据的必要UX改进；不开放式增加第43个
Tool、新Windows Event schema或新analyzer。

## 2. 最新完成切片

### Beginner End-to-End Pre-Freeze Acceptance v1

全新isolated synthetic `TRACEUSB_HOME`中的真实Browser已连续完成：First-Run创建Case、保存授权与调查目标、Composer加入
材料、显式Send、Evidence-backed限定Claim、waiting_customer blocker、Review/brief Report、blocker再次补料但不自动
Send/resume，以及backend重启后的durable恢复。

- pinned Runtime通过existing closed test provider真实执行exact 5 Tool；Run completed、history integrity pass；
- source/Attachment/Evidence SHA256一致；唯一accepted confirmed Claim只确认synthetic marker并保留no-attribution/
  no-compromise/no-host-safety limitation；唯一Task仍waiting_customer；
- accepted Claim只触发existing deterministic verified-Claim Graph projection（2 nodes / 1 Evidence edge），没有显式Graph
  Tool或无Evidence mutation；
- Review JSON/Markdown、brief Report与terminal Artifact路径/hash均通过；重启后Turn/Finding/blocker/Report恢复；
- 第二份Attachment保持staged；`回到输入框`前后全部领域计数不变，未自动Send或resume；
- zh-CN/en-US × desktop/390×844、overflow=`0`、console=`0/0`；frontend=`177 + 6 passed`、build/bundle=`pass`，
  backend focused/direct=`196 + 253 passed / 1 warning`，durable verifier=`22/22 pass`；exact 42、docs、compileall、
  diff check通过。

Browser证据：

```text
build/browser-qa/beginner-e2e-prefreeze-20260824T164339/browser-qa.json
SHA256=779B89D41BB982D46B17EB807EFC323DA21B9B8F70F6FD8CFE13D82F6E5FF530
```

本切片没有产品代码缺陷或新增功能。它只证明source/local synthetic pre-freeze路径；未调用live MiniMax、Claude Code或
Command。Public PR `#5`的source-ci run `32711830517`三job全绿（backend=`2736 passed / 10 skipped / 1 warning`）并已
merge为public main commit `b0fbebbc4f5bf94c24dcc8d84425cfa4284b877e`；这仍不构成真实客户、physical cross-host、
code signing、public binary或release acceptance。

## 3. 当前产品闭环

第一版内部闭环已经覆盖：

1. Case创建、授权目标、Active Case与固定`TRACEUSB_HOME/cases`；
2. 对话框直接粘贴、拖入、批量选择文件/图片/ZIP，并形成message-scoped材料引用；
3. Evidence导入、SHA256、portable path、Audit与Artifact读取；
4. Task、Mission、blocker、阻塞后补料/暂缺与可恢复调查；
5. exact 42个Runtime Tool覆盖Case、Evidence、Task、Claim、Graph、Report、Timeline、Traceability、Windows Command、
   PCAP、EVTX、DNS、PE、Archive、OCR、Registry、YARA-X和Windows主机采集；
6. Evidence-backed Claim、Findings、Review、Case Dossier与处置建议；
7. Markdown/DOCX/PDF报告、Evidence Bundle、Case Archive与Offline Investigation Handoff；
8. zh-CN/en-US、beginner first-run、唯一下一步、首个结果解释及blocker continuation。

Internal functional completion不等于全部外部Gate完成。

## 4. 不可破坏的不变量

- confirmed fact必须通过Evidence ID Gate；advisory、candidate、zero-hit、parser状态和AI narrative不能升级为事实。
- TraceUSB保持Case/Run/ToolCall/Evidence/Audit/Claim single-writer；浏览器和模型不提供持久化authority。
- 命令stdout/stderr完整落盘，同时保留绝对路径和相对`TRACEUSB_HOME`路径。
- `MiniMax_API_KEY`只从环境变量或`config/local.env`读取，不进入UI、日志、报告、artifact或Git。
- Initial Full-Access Prototype默认仍为`prototype_full_access`；不得把商业5A目标误写成当前默认行为。
- `SerialReadBatchPolicy.REJECT=known_safe_default`；同一provider message的第二个read ToolCall继续fail closed。
- synthetic/fixture/local package证据不能替代真实客户、真实介质或不同物理主机证据。

## 5. 尚未完成 / 外部Gate

- **真实 SSD / 跨主机 handoff仍需**用户提供真实介质和另一台物理Windows主机；VM或同主机验证不能声明完成。
- 真实客户Evidence / Security EVTX、真实现场语义质量与客户接受未完成。
- code signing、public binary、Release/tag和binary provenance未完成；首次公开方向仍是source-only。
- external `cases_root`、默认脱敏、RBAC、case encryption和产品化命令限制仍属post-v1产品化。
- 不得把本地green写成remote CI、merge、不同物理主机验证或release acceptance。

## 6. Git与证据边界

```text
repository=D:\Projects\TraceUSB-public
branch=main
slice_base=2d11b8d
latest_local_validation=source/local synthetic
feature_head=dc38cd9
pull_request=5 merged
pull_request_source_ci=32711830517 success
merge_commit=b0fbebbc4f5bf94c24dcc8d84425cfa4284b877e
current_main_source_ci=verify live in GitHub Actions; do not infer from this snapshot
```

接手时先执行：

```powershell
git status --short --branch
git log -3 --oneline --decorate
Get-Content docs/dev/TASK_PROGRESS.md
```

未知改动不得`reset/clean`。

## 7. 下一恢复点

1. 接手先核对current public main HEAD与对应source-ci terminal状态；若未terminal success，继续等待或修复，不能用PR
   run或本地green替代current main Gate。
2. 若没有新的P0/P1缺陷或现场闭环证据，保持exact 42 frozen，不创建第43个Tool或开放式增加能力。
3. physical cross-host、真实客户、code signing/public binary继续等待对应外部资源和单独授权。

## 8. 停止与声明规则

- 普通工程失败由Codex自行定位、修复、回归和提交；不因常规测试失败停工要求用户审查。
- 只有真实硬件/第二台主机/证书/客户授权、重大不可逆产品决策或重复真实阻塞才请求用户介入。
- 报告必须明确区分：已验证、synthetic/local、未覆盖、外部pending和post-v1。
