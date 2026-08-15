# 97_AGENT_RUN_FAILURE_GUIDANCE_V1：Runtime 失败引导与对话恢复 UX v1

状态：`done-local-source-packaged-synthetic`（2026-08-10）

## 1. 目标

把 Runtime 的受控失败边界投影为一个生产只读、双语可消费的
`traceusb.agent_run_failure_guidance.v1`，让操作员在 AI Investigation Console 中能够区分：

* Run 在哪个受控边界停止；
* 已经持久化了多少个 ToolCall，哪些已完成、哪些为 `outcome_unknown`；
* 本轮是否形成新的可验证结果；
* 下一步是复核执行边界、复核未知结果，还是由操作员显式发起新的调查 Turn。

该投影不是新的 authority，不写数据库、Audit 或文件，不创建 Tool/Task/Run，也不执行自动重试。
UI 不把失败 Run 直接叙述为“没有结果”：若已有 durable ToolCall/Evidence 前缀，只说明本轮
未完成正常调查流程并停在受控失败边界，既有结果保持不变，失败投影本身不新增或撤销 verified conclusion。

## 2. 信任边界与契约

唯一输入是 current-Case durable `InvestigationRunAggregate`。投影字段只来自 server-owned
allowlist 和 ToolCall 状态：

```text
schema_version
code                    # 未知值统一为 unknown_runtime_failure
category                # closed category
phase                   # closed phase；无法证明时为 unknown
diagnostic_reason       # closed reason
durable_tool_call_count
completed_tool_call_count
outcome_unknown_tool_call_count
failed_tool_call_count
operator_next_action    # closed action
automatic_retry=false
advisory=true
confirmed_fact=false
raw_error_detail_exposed=false
raw_error_detail_included=false
```

不会返回 `error_detail`、异常类型、stderr、provider payload、路径或 secret。`raw_error_detail_exposed=false`
与 `raw_error_detail_included=false` 只表示这两个 raw detail 字段不出现在 guidance projection
中；projection 不读取 durable store，因此不宣称 raw detail 从未持久化。`result_status`
与 failure guidance 正交：`outcome_unknown` 仍表示结果不确定，不能被“失败来源”覆盖。
当 durable ToolCall 前缀已经存在时，任何原本标记为 `*_before_durable_tool` 的固定 reason
会收敛为 `runtime_failure_after_durable_tool`，避免把已持久化的 ToolCall 误报为尚未发生。

## 3. 生产消费

* `AgentRunApplicationService.get_run()` 与 `list_runs()` 使用同一 pure projector；读取保持
  read-only 和 Case fencing。
* `map_runtime_agent_chat_response()` 将 guidance 作为 additive field 放进 terminal
  `AgentChatResponse`，不改变既有 blocker、Evidence、Claim、Dossier 或 Artifact authority。
* live quality probe 只做兼容性外形适配，诊断分类直接消费 production projector，避免 probe 与
  UI 产生第二套解释。
* Console 默认显示人话恢复引导；code、category、phase、计数位于可展开 details。terminal Run
  不再显示无效的“重新查询”按钮；只有非 terminal Run 可以轮询重读。
* 现有 Case Dossier 不因失败 Run 降级或被覆盖；失败投影本身不新增或撤销 verified conclusion，
  既有 durable ToolCall/Evidence 前缀与 Case authority 保留。

## 4. 非目标

* 不新增第 43 个 Runtime Tool、DB schema、RunStatus、authority、retry/fallback 或审批 Gate；
* 不自动发送消息、自动创建新 Run、自动 replay 或自动执行命令；
* 不在本周期重开 MiniMax-M3 live semantic Gate；该 Gate 需在本切片 fresh package / Browser
  QA 通过后另开周期，每场景最多一次，并保持生产 `REJECT`；
* 不修改 Findings、Review、Report、Dossier producer；
* 不把 synthetic/source/package evidence 外推为真实客户、Windows 10 外部主机、SSD handoff、
  OS process-kill、签名或 public binary 完成。

## 5. 验证与边界

源码验证：后端 core projector/API/Chat regression=`50 passed`（`test_runtime_failure_guidance.py` 8 +
`test_agent_chat_response.py` 30 + `test_agent_runs_application.py` 12），expanded
failure-guidance/probe/taxonomy set=`77 passed`（另含 probe 24 + taxonomy 3）；扩展 Runtime/Agent
regression=`240 passed / 1 warning`；前端 UI-state=`163 passed`、
case-fencing=`4 passed`；Vite/TypeScript build、bundle check（最大 chunk=`498237 bytes`）、
compileall、docs governance 与 `git diff --check` 均通过。

Fresh package=`dist/TraceUSB-runtime-failure-guidance-conversation-v13`：Agent Runtime component
verifier=`pass`、portable smoke=`exit 0`（embedded runtime，`runtime_kind=embedded`；仍不是
cross-host 证据）、smoke 后 strict manifest=`5113/0/0/0`；Browser QA 证据为
`build/release-hardening/runtime-failure-guidance-v1/browser-qa.json`，覆盖 synthetic failure
Runs、zh-CN/en-US、390×844 与 1280×720 抽屉无横向溢出、controlled diagnostic 展开、console
error/warn=`0/0`；Browser QA 还记录了最新 frontend asset 与 projection raw detail 不暴露/不包含的
边界。该字段不证明 durable store 中 raw detail 从未持久化。

本切片不调用 MiniMax、不自动 retry/replay、不新增 Tool/DB/schema/authority/retry/fallback，
Registry exact 42、生产 `REJECT` 与 `serial_read_batch_v1` disabled 保持。证据等级仅为
local/source/packaged synthetic；live MiniMax semantic Gate、真实客户、Windows 10 外部主机、
真实 SSD/physical cross-host、OS process-kill、code signing、public binary/GitHub visibility
仍需独立 Gate，不能由本地证据推断完成。
