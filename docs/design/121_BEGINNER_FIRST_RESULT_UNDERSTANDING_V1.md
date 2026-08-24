# Beginner First Result Understanding v1

<!-- traceusb:beginner_first_result presentation_only=true no_auto_action=true -->

## 1. 触发证据

2026-08-24 使用 repository-owned、provider-free completed Turn fixture 进行真实 Browser 审计。该 fixture
只有一轮 synthetic `case_status_read`，没有 Evidence、Command 或 provider 调用；assistant 明确区分“目前知道的、
还不能确认的、建议下一步”，并包含一个 `customer_input_required` blocker。

审计确认五个新手阻断点：

1. `1280x720` 时 assistant result 顶部约在 `680px`，`390x844` 时约在 `954px`；Composer 始终排在历史结果
   之前，完成首轮后仍无法在首屏看到 AI 回答。
2. current next step 与 Composer / beginner surface 同时提供“添加材料”，争抢同一主路径。
3. latest Turn 默认面直接展示 `customer_input_required`、backend raw `next_suggestions`、`Evidence inspector`
   与 `Tool outcome` 等内部语言。
4. terminal Turn Artifact 被标记为“已有交付记录”，容易被误读为报告已经生成或交付。
5. `基于 0 条 Evidence`、`阻塞 1`、`阻塞项`没有直接回答新手“有没有可核验材料、还缺几项信息”。

## 2. 目标

- 没有 Turn 时保持 Composer-first；存在 durable Turn、active Run 或当前发送/轮询时切换为
  conversation-first，使最新结果先于 Composer 出现。
- latest Turn 默认面只从 typed fields 投影可信边界、Evidence 数量、blocker 数量和安全 follow-up；不从
  assistant narrative 推断事实，不直接呈现 raw backend suggestion。
- closed blocker code 使用普通语言映射；unknown code fail closed 为通用说明。raw code、raw suggestion 与完整
  Tool/Artifact/Run 细节继续保留在显式技术详情中。
- empty beginner path 只保留 Composer 中的材料入口；completed path 若 next-step strip 已提供材料入口，则
  Composer 不重复同一 CTA。
- suggestion click 只填入 Composer，不自动发送、不覆盖 Case authority、不创建 Run 或调用 provider。

## 3. Presentation authority

新增 pure `deriveBeginnerTurnPresentation()`，只消费：

- `confirmed_fact`；
- `evidence_refs.length`；
- `blockers[].blocker_id` 与 blocker 数量；
- terminal Artifact 是否存在。

它不得解析 assistant narrative、Tool result、backend raw suggestion 文本或任意 path。投影规则：

- `0 Evidence` 显示“尚未引用可核验材料”；大于 0 显示 exact count；
- blocker 显示“还缺 N 项信息”，`customer_input_required` 映射为“需要补充材料”；unknown 映射为
  “调查暂时无法继续”；
- follow-up 使用固定双语 catalog，按 blocker / Evidence / confirmed state 选择最多两个问题；
- terminal Artifact 只表示本轮 durable record，显示“本轮记录已保存”，不表示报告或交付完成。

## 4. 布局与 CTA

- Console root 使用 `data-conversation-first=true|false`；有 Turn / active Run / loading 时 workbench 排在
  Composer 前，pending operator decision 仍保持更高优先级。
- conversation-first 时隐藏 timeline 的重复说明文案；桌面保留标题与history integrity，移动端省略重复heading，
  让latest result进入首屏；Turn details入口始终保留。
- beginner empty surface 不再渲染第二个材料按钮，next-step `add_materials` CTA 在该状态也仅作说明；实际入口位于
  ChatGPT-like Composer。
- 非 beginner 状态若 next-step action 已是 `add_materials`，Composer 不再重复材料按钮；Send仍保留。

## 5. 安全与非目标

- 不新增或修改 API、DB schema、Mission/Turn/Run authority、Runtime Tool、第43个Tool、Evidence/Claim/Artifact
  语义或审批 Gate。
- 不调用 MiniMax/provider、Claude Code，不自动发送 Chat，不执行 Command，不上传文件。
- 不把 synthetic fixture、assistant narrative、blocker 或 suggestion 写成真实客户事实或 confirmed conclusion。
- 不重构 Notebook，不改变 Full-Access Prototype、Case fencing、Audit、secret boundary、single-writer、exact 42、
  10-step 或 production `REJECT`。

## 6. 验收

- pure projector 表驱动覆盖 confirmed/advisory、zero/nonzero Evidence、blocker/no blocker、known/unknown blocker；
  raw suggestion 不进入 beginner default surface。
- source/UI-state 验证 dynamic layout、single material CTA、fixed follow-up只填 Composer，以及技术详情仍可达。
- Browser 覆盖 `zh-CN/en-US`、`1280x720/390x844`：latest assistant result进入首屏、无横向溢出、fresh
  console error/warning=`0/0`；follow-up click 后 Run total不变。
- Browser 操作前后 Audit/Run/ToolCall/Evidence/Command计数不因 presentation CTA 增加。
- frontend UI-state、case-fencing、TypeScript/Vite build、500000-byte bundle Gate、backend direct regression、
  compileall、docs governance与`git diff --check`通过。

## 7. 实现与验收结果

实现新增pure `deriveBeginnerTurnPresentation()`：只从`confirmed_fact`、Evidence refs、closed blocker fields与
Turn Artifact存在性生成默认面；`confirmed_fact=true`但0 Evidence时fail closed为“尚未确认”。latest Turn不再渲染
backend raw `next_suggestions`，而是显示最多两个fixed catalog追问；点击只填Composer。`customer_input_required`
从closed title/id映射为“需要补充材料”，unknown code使用通用说明，raw code与raw suggestion仍可在显式技术详情中
复核。Artifact标签改为“本轮记录已保存”，0 Evidence与blocker count均使用普通语言。

Console root按Turn/active Run/loading/pending decision动态切换conversation-first；有结果时workbench在Composer前，
Composer退出sticky避免覆盖结果，移动端省略重复timeline heading。空态由Composer保留唯一材料入口；非空态若
next-step strip已拥有`add_materials` action，Composer不重复同一按钮。pending operator decision仍排在结果和
Composer之前。

current-tree Gate：frontend UI-state=`175 passed`、case-fencing=`6 passed`；backend Case bootstrap/Mission/staged
attachment/Agent Run direct regression=`43 passed / 1 warning`。TypeScript/Vite build与bundle Gate通过，Console=
`488444 bytes`、largest vendor=`498237 bytes`、Timeline=`16189 bytes`、Beginner=`3823 bytes`。

Browser completed-Turn fixture覆盖zh-CN/en-US、1280x720/390x844：assistant top从基线约`680/954px`收敛为
zh=`447/570px`、en=`463/673px`，Composer位于结果之后且不再覆盖；每个状态只有1个材料CTA，无横向溢出，
`customer_input_required`、`Evidence inspector`、`Tool outcome`与`Delivery record available`均不进入默认面。
fixed follow-up只填Composer并保持焦点，Audit/Run/ToolCall/Evidence/Command=`3/1/1/0/0 → 3/1/1/0/0`，fresh
console=`0 error / 0 warning`。主`CASE-20260824-BEGINNER-HARDEN`空态的双语双视口材料CTA也均为1，next-step
重复按钮为0。ignored evidence=`build/browser-qa/beginner-first-result-understanding-final-20260824T023340Z/browser-qa.json`。

本切片未调用MiniMax/provider、Claude Code，未执行Command、上传文件或新增领域mutation；不扩大为真实客户、
physical cross-host、code signing、public binary、remote CI或release acceptance。主Backend已恢复到
`build/browser-qa/beginner-hardening-current/traceusb-home`。
