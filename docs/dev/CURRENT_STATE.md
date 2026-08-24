# TraceUSB 当前开发状态

<!-- traceusb:runtime_tool_boundary exact=42 -->
<!-- traceusb:latest_completed_slice id=beginner-blocker-material-ready-v1 -->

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

### Beginner Blocker Material Ready v1

exact current-Case Mission blocker继续只接受：

```text
type=task_blocker
severity=waiting_customer
task_id is non-empty
current Mission read epoch is valid
```

在该authority成立后：

- `turnMaterials.length == 0`：保持`补充此项材料 / 暂时拿不到`；
- `turnMaterials.length > 0`：原地显示`材料已加入本次消息，但尚未核验`，只保留`回到输入框`；
- 点击只关闭Drawer，并在关闭动画完成后聚焦Composer、发布“尚未发送/未解除”的live notice；
- 移除全部current-turn材料后立即恢复collect双路径；
- generic blocked、waiting_authorization、unknown、cross-Case、Mission loading/error/refresh/stale继续fail closed。

该状态只表示process-local、message-scoped selection；不表示材料与缺口相关、已经发送、已经核验、形成Evidence或解除
blocker。实现不新增API、DB、Runtime Tool、审批Gate，不调用Chat/provider/Command，不修改Mission/Task。

验证证据：

- frontend UI-state=`177 passed`，Case fencing=`6 passed`；
- TypeScript/Vite build和bundle Gate通过：Console=`498939 bytes`、Details=`3262 bytes`、largest vendor=
  `498237 bytes`，limit=`500000 bytes`；
- backend staged attachment + Mission + exact-42 + docs direct gate=`39 passed / 1 warning`；
- Browser：collect/selected/remove恢复、zh-CN/en-US × desktop/390×844、动态resize、焦点和live notice通过，
  horizontal overflow=`0`，browser console error/warning=`0/0`；
- 最终`回到输入框`动作前后Audit/Task/Attachment/Run/ToolCall/Evidence/Command=
  `9/2/3/0/0/0/0`不变，动作POST=`0`，Mission仍blocked且Task仍waiting_customer；
- fixture setup只有两次existing`POST /api/agent/attachments`，未点击Send/Enter。

Browser证据：

```text
build/browser-qa/beginner-blocker-material-ready-20260824T154128/browser-qa.json
SHA256=DFBCA57A4FA76DB5ECA11AEE8B679EF466FE5995201080524199872E82726773
```

本切片只证明source/local synthetic UX；未调用MiniMax/provider、Claude Code或Command，未push、运行remote CI或merge。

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
branch=codex/beginner-guided-investigation-v1
slice_base=44ed139
latest_local_validation=source/local synthetic
push=false
remote_ci_for_this_slice=false
merge=false
```

接手时先执行：

```powershell
git status --short --branch
git log -3 --oneline --decorate
Get-Content docs/dev/TASK_PROGRESS.md
```

未知改动不得`reset/clean`。

## 7. 下一恢复点

1. 当前切片提交后，优先做一次beginner端到端pre-freeze acceptance审计，而不是继续堆叠新功能；覆盖First-Run →
   添加材料 → 显式发送 → Evidence-backed结果 → blocker补料 → 报告/交付，但不得用synthetic结果冒充真实客户成功。
2. 若没有新的P0/P1缺陷或现场闭环证据，保持exact 42 frozen，不创建第43个Tool。
3. physical cross-host、真实客户、code signing/public binary继续等待对应外部资源和单独授权。

## 8. 停止与声明规则

- 普通工程失败由Codex自行定位、修复、回归和提交；不因常规测试失败停工要求用户审查。
- 只有真实硬件/第二台主机/证书/客户授权、重大不可逆产品决策或重复真实阻塞才请求用户介入。
- 报告必须明确区分：已验证、synthetic/local、未覆盖、外部pending和post-v1。
