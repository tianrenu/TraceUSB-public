# 88_MINIMAX_SINGLE_TOOL_TURN_COMPATIBILITY_V1：MiniMax 单 ToolCall 兼容性 v1

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标

TraceUSB 当前 live MiniMax-M3 Findings-first Gate 在首轮规划阶段出现 provider
transport failure，尚未进入 Evidence → Claim → Review/Report/Dossier 语义评估。本切片
只核实 MiniMax Anthropic-compatible `/v1/messages` 是否能在同一 provider turn 内可靠地
保持单个 `tool_use`，不把模型失败误写成产品语义质量结论。

## 2. 决策边界

| 项目 | 当前决策 |
| --- | --- |
| 生产默认 | `SerialReadBatchPolicy.REJECT`，不改变 |
| Runtime Registry | exact 42，不新增 Tool |
| 允许的第一步 | synthetic-only provider capability probe、脱敏结果 |
| 可能的后续 | 仅在 L0 证明 provider-native 参数可用后，设计 Gateway translator/golden contract |
| 停止条件 | 参数未知/被拒、单次 canary 仍返回多个 `tool_use`、出现 secret/path/raw 泄漏、`outcome_unknown` 或副作用 |
| 禁止行为 | retry、fallback、拆分/丢弃 ToolCall、启用 batch、伪造 terminal/quality pass |

不把 Anthropic 通用文档的 `disable_parallel_tool_use` 自动当作 MiniMax 支持；必须以当前
MiniMax 官方文档与实际 endpoint 的受控结果为准。该 slice 是 backend/transport 工作，不需
Claude Code UX 审查。

## 3. 分阶段 Gate

1. **L0 capability discovery**：发送不含客户数据的 synthetic request，记录 HTTP 状态、
   bounded SSE event 类型、tool-use 数量、工具名白名单、stop reason 和错误分类；不保存
   provider 原文、输入、API Key 或完整异常。若 provider 拒绝参数或结果不可判定，停止。
2. **L1 translator/golden contract（条件性）**：只在 L0 明确支持后，增加 provider-native
   参数的显式受控映射；generic/default 仍 reject，缺少 server-owned opt-in 不得发送。
3. **L2 direct Gateway canary（条件性）**：synthetic read-only tool，验证每 turn ≤1 ToolCall、
   Gateway protocol、ToolCall exactly-once、Run/Audit/Evidence 绑定。
4. **L3 packaged Runtime Gate（条件性）**：fresh package、portable smoke、terminal Run、
   Artifact/Audit、cleanup 和 strict manifest。
5. **L4 Findings-first semantic Gate（条件性）**：至少一个既有场景通过 Evidence-backed
   Finding/Claim/Review/Report/Dossier evaluator；transport 与 semantic 分开记录。

## 4. 证据和不变量

所有阶段必须保持 Case binding、Evidence ID Gate、single-writer、Audit、replay/recovery、
secret boundary 和现有 Full-Access Prototype 语义；不把一次 canary 结果扩展为长期 pass-rate、
真实客户、Windows 10 外部主机、SSD/physical cross-host、签名或 GitHub 发布结论。

## 5. 当前状态（2026-08-09）

L0、L1、L2 和一次 packaged-sidecar L3 candidate 已完成，但 L4 Findings-first 语义 Gate
仍未通过，生产默认继续 fail-closed：

* L0 probe：`build/live-validation/20260809-single-tool-turn-probe.json`，
  SHA256=`3E02204C92CB4573978D6241241508E3A82FA3C4511DF9C75B91B202982CE70A`；HTTP `200`、
  SSE metadata 合法、观察到恰好一个受控 `tool_use`、`stop_reason=tool_use`、无未知工具、
  无 secret/raw provider content。
* L1 translator/golden：新增 server-owned
  `MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1`。仅显式传入该 enum 时，
  Responses → Anthropic translator 才发送
  `tool_choice.disable_parallel_tool_use=true`；默认 `REJECT` 的 golden payload 不变，
  request/env/model 字符串不能启用该策略。Gateway focused=`40 passed`，composition focused
  共=`50 passed`。
* L2 direct Gateway canary：`build/live-validation/20260809-single-tool-turn-gateway.json`，
  SHA256=`3F605EF360AD1C362683A48D3911DBA6E97933BBE1A83650E077E3EABA77000E`；
  `status=live_transport_pass`，一次 ToolCall、`end_turn=false`、continuation 完成且不重复
  ToolCall，raw provider content 与 API key 均未持久化。continuation 文本是否命中 synthetic
  marker 只作为观测字段，不作为 transport pass 条件。
* L3 packaged candidate：从当前源码构建
  `dist/TraceUSB-single-tool-turn-candidate-v1`，Agent Runtime component verifier=`pass`，
  portable smoke=`exit 0`（venv runtime，`runtime_kind=venv`，不是 embedded cross-host 证据），
  smoke 前/后 strict manifest=`5923/0/0/0`；fresh packaged Runtime canary
  `build/live-validation/20260809-single-tool-turn-runtime-packaged-v2.json`，
  SHA256=`B40B5272841A9587E50B5EDC48B2058C05D0DBBEF6C21ED1B54FB076282467FD`，
  `status=live_runtime_pass`，terminal Run/Artifact/Audit、恰好一次 `case_status_read`、
  cleanup 和 Registry exact 42 均通过。
* L4 probe-only Findings-first candidate 仍为 `completed_quality_fail`：
  `build/live-validation/20260809-single-tool-turn-quality.json`，两场景均
  `planning_failed`、无 durable ToolCall/Findings/Claim/Review/Report/Dossier；该结果是
  当前自然语言规划路径的语义/规划缺口，不把它写成 transport failure，也不把它写成质量通过。

因此当前只完成 provider-native 单 ToolCall transport candidate 的 source/local/packaged
synthetic 验证；生产 `AgentRuntimeExecution`、`CodexMiniMaxGateway` 和
`SerialReadBatchPolicy` 默认仍为 `REJECT`。不启用 batch、不加 retry/fallback、不拆分或丢弃
ToolCall；下一恢复点是独立 reliability + Findings-first semantic slice，只有同时满足
terminal/replay/recovery、Evidence→Claim→Review/Report/Dossier 和 fresh packaged Gate，才可
评估是否放宽正式策略。

Findings-first planning contract 与 deterministic replay Oracle 的后续切片见
`docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md`；该切片的单次 live candidate 仍在
Runtime composition 阶段阻断，不能把 Oracle 或 packaged synthetic 结果提升为 live semantic pass。
