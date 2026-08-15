# Runtime failure event projector hardening v1

状态：`implemented-local-source-packaged-synthetic`

## 1. 目的

`RuntimeEventProjector` 接收的 `ProcessExited.stderr_tail` 与
`TurnCompleted(error)` 都来自不受信任的 Runtime 边界。即使它们已经有长度限制或 secret
redaction，也不能把 provider payload、路径、stderr 或异常原文写进 durable Run/UI。
本切片把这两条事件路径与既有 `ProtocolError` 路径统一到 server-owned fixed detail。

## 2. 保持的不变量

* 保留现有 `runtime_process_exited` 与 `runtime_turn_interrupted` error code、RunStatus、
  owner fencing、`outcome_unknown` 和事件顺序；只替换 detail 文本。
* 复用 `runtime_failure_taxonomy.safe_runtime_failure_detail()`，不新增 Tool、DB schema、
  RunStatus、authority、retry/fallback 或审批 Gate。
* `ProcessExited`、interrupted `TurnCompleted` 和 fatal `ProtocolError` 均只写固定安全
  描述；unknown ProtocolError code 继续使用 generic detail。
* 真实 MiniMax、真实客户、外部 Windows 10、SSD/physical cross-host、OS process-kill、
  code signing 与 public binary 不属于本切片证据。

## 3. 验证

focused projector regression 与 deterministic probe 覆盖三类 failure event 的 raw
path/provider/stderr/secret marker；Run 必须保持 interrupted、无 terminal Artifact，且
process/Case cleanup、Registry exact 42、生产 `REJECT` 不变。source 与 fresh package probe
必须具有相同 payload；portable smoke 只证明 local/package synthetic，不升级为 live provider
或外部主机质量结论。
