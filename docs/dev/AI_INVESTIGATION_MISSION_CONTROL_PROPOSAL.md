# AI Investigation Mission Control：Codex 独立初步方案

更新时间：2026-08-01
状态：`codex_proposal_pending_claude_review`

## 1. 当前判断

TraceUSB 已有 Codex-derived Runtime、exact 42 个 Evidence-gated Tool、durable Run/Turn/
ToolCall、Evidence/Claim/Graph/Task/Audit、First-Run Case Bootstrap、AI Investigation
Console、Offline Handoff 和双语 UI。当前主要缺口不是“再堆一个页面或再接一个 CLI”，而是：

* bootstrap objective 只是 composer 初始文本，不是一个可持续观察的调查任务；
* 一次 Run 最多 10 个领域 step，达到边界后由用户手工决定下一轮；
* Notebook 已有 deterministic workflow guidance，但 Console 看不到完整的 phase、
  coverage、blocker、claim 和交付状态；
* 现有 Run History 能恢复 turn，却没有把整个 Case 的调查进度投影成一个“主控任务”；
* 用户需要在 Console、Notebook、Evidence、Report 之间切换才能理解“AI 现在做到哪、
  下一步是什么、为什么停”。

因此目标应是 **AI 主控调查 Mission**，而不是普通聊天机器人，也不是第二套 Agent Loop。

## 2. 推荐架构

```text
Case Bootstrap objective
        ↓
Mission Read Projection（确定性、Case-bound、只读）
        ↓
Console Mission Header / Timeline / Action Rail
        ↓
Operator 明确开始或继续一个 bounded Run
        ↓
现有 Codex-derived Runtime + exact 42 Tools
        ↓
Run / Evidence / Claim / Task / Audit authority
        ↓
Mission Projection 更新 phase、coverage、blocker、next action
```

第一阶段不替换 Runtime，不维护 legacy 与新 loop 两套默认路径，也不让模型直接写 Mission
状态。TraceUSB 后端是唯一写入者；模型只能通过现有 Tool 和 Run API 产生可审计结果。

### 2.1 Mission 的最小语义

Mission 是 Case-bound 的调查进度投影，不是 Evidence、Claim 或 confirmed fact。字段建议：

* `mission_id`：由服务端生成；
* `case_id`、`objective`、`bootstrap_ref`；
* `phase`：`intake | collection | correlation | conclusion | delivery`；
* `status`：`idle | running | waiting_input | blocked | completed | degraded`；
* `run_refs`、`recent_turn_refs`；
* `evidence_counts`、`claim_counts`、`task_counts`、`coverage`；
* `blockers`、`pending_confirmations`、`pending_approvals`；
* `next_actions`；
* `authority_warnings`、`updated_at`。

所有字段必须由现有 durable authority 聚合；不能由客户端或模型提交“已完成”“已感染”
等叙事作为状态。`next_actions` 是 advisory，不能自动变成 Task 或 Command。

### 2.2 第一阶段 API / 服务边界

优先复用现有 `GET /api/cases/{case_id}/notebook`、`GET /api/agent/runs`、Evidence/Task/
Claim/Approval 只读服务，新增一个内部投影函数或轻量 read endpoint，而不是立刻引入
新的持久化表：

* current Case 与 bootstrap authority 不匹配时 fail closed；
* invalid/tampered/degraded authority 只返回 warning，不构造替代事实；
* 读取不调用 MiniMax、不执行 Command、不写 DB、Audit、Artifact、Task 或 Claim；
* 同一 Case 的聚合顺序和状态必须 deterministic，便于 replay 与测试。

后续若需要跨 Run 的 durable Mission identity，再单独设计 schema、migration、replay 和
crash recovery；第一阶段不提前承担该不可逆成本。

### 2.3 Console 体验

Console 成为真正的 mission-first 工作面：

1. 顶部显示案件、调查目标、当前 phase/status、Evidence boundary 和 last update；
2. 主列显示 Run/Turn/Tool/Evidence/Claim 的时间线，明确 `confirmed / evidence /
   advisory / blocker / approval / outcome_unknown`；
3. 侧栏显示 coverage、blocker、pending confirmation/approval 和唯一的“下一步”；
4. composer 仍允许用户自由输入，但不再是唯一上下文来源；
5. 空、加载、历史降级、错误、无证据和离线 handoff 都有清晰的双语状态；
6. 任何“继续调查”都必须是用户可见的 bounded action，不能因读取 Mission 自动执行命令。

视觉原则：深色 shell + 高对比证据正文；Confirmed、Evidence、Advisory、Blocker、
Approval、Failure、`outcome_unknown` 保持不同颜色、边框和文字，不用颜色单独表达安全结论。

## 3. 不采用的方案

* **前端自己编排多轮 Run**：刷新、断网或浏览器关闭后会丢失控制状态，且容易绕过服务端
  single-writer；不采用。
* **新增第二套通用 Agent Loop**：会造成 Runtime、legacy Coordinator、Tool Registry 和
  recovery 语义分叉；不采用。
* **一键无人值守无限调查**：会扩大 Full-Access Command、云端发送和资源消耗风险；只
  在未来 policy/approval/预算 Gate 完整后考虑 bounded auto-advance。
* **把 Mission 状态写成事实**：phase、coverage、0 hit、next action 和模型叙事都不能
  绕过 Evidence Gate；不采用。

## 4. 分阶段实施与 Gate

### M0：设计与 read projection

* 冻结 schema、phase/status 映射、authority precedence 和 degraded 语义；
* deterministic read service/API；
* Console header、coverage、blocker、next-action panel；
* 中英文 catalog、空/加载/错误/History degraded 状态。

### M1：人工 bounded advance

* 复用现有 `/api/agent/runs`，把“开始/继续”变成显式可观察动作；
* 每次最多 10 个领域 step；
* active、terminal、`outcome_unknown`、cancel/recovery 保持现有 contract；
* 不自动重试 Command，不新增高风险权限。

### M2：Mission recovery / handoff

* Case 刷新、浏览器重启、Offline Handoff 后恢复 Mission projection；
* projection 只从 durable authority 重建；
* old Case、tampered artifact、cross-Case refs 全部 fail closed。

### M3：受策略约束的自动推进（后续）

只有在 M0–M2 的审计、预算、取消、replay、5A 和 live provider Gate 完整后，才讨论
read-only 自动推进；任何 Command、凭据、横向移动、隔离、进程终止或破坏性动作仍走
既有 policy Gate。

## 5. 第一阶段验收

* 同一 Case 的 bootstrap objective、Run History、Notebook state 和 Mission summary
  一致；
* active/terminal/degraded/empty/blocked 五类状态都有确定性投影；
* no-side-effect：读取不调用 LLM、不执行 Command、不写领域状态；
* Evidence/Claim/Task/Audit 引用可追溯，advisory 不升级为 confirmed fact；
* zh-CN 默认、en-US 完整，`1366×768` 与 `1440×900` 无横向溢出；
* UI-state、backend focused/full、build/bundle、portable smoke、manifest、hygiene、
  Browser console warning/error 均有证据；
* 不改变 exact 42-tool Registry、10-step budget、private/source-only 发布边界。

## 6. Claude 需要重点审查

1. Mission 是否应该先保持纯 read projection，还是现在就引入 durable schema；
2. phase/status 聚合是否会把 negative observation、advisory 或 blocker 误显为事实；
3. Console mission-first 信息架构是否真的减少现场人员的认知负担；
4. “人工 bounded advance → 后续 bounded auto-advance”的迁移顺序和停止条件；
5. 当前 exact 42 Tool、Evidence Gate、5A、Offline Handoff 与该方案的冲突/遗漏；
6. 最小可交付 M0 是否足够有产品价值，及应该加入哪些反向测试。
