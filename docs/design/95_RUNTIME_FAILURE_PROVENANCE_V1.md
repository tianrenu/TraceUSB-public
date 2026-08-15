# Runtime bounded failure provenance v1

状态：`implemented-local-source-packaged-synthetic`

## 1. 目的

TraceUSB 的 Codex CLI-derived Runtime 是不受信任的子进程和协议边界。它可能在
Thread/Turn 启动、请求、JSONL 读取、事件流或进程退出阶段失败。失败信息必须能够帮助
操作员判断“运行时在哪里停止”，但不能把 provider payload、stderr、路径、异常文本或
secret 写进 durable Run、Artifact、Audit 或 UI。

本切片补齐现有 `error_code` / `error_detail` 的 bounded provenance：保留 server-owned
allowlisted code；对 `ProtocolError` 和异常路径统一使用固定安全描述；未知 code 也只能
落到固定 generic 描述。

## 2. 不变量与范围

* 复用既有 `investigation_runs.error_code/error_detail`，不新增 DB schema、RunStatus、Tool、
  authority、retry/fallback 或审批 Gate。
* `RuntimeProcess` 仍负责产生 process/protocol code；`CodexRuntimeTurnDriver` 只在
  caller boundary 内保留 allowlisted code，不猜测 Thread/Turn 内部阶段。
* `RuntimeEventProjector` 不直接持久化 `ProtocolError.detail`；只写
  `runtime_failure_taxonomy.safe_runtime_failure_detail()` 的固定文本。
* `outcome_unknown`、interrupted、planning_failed 的既有语义保持不变；不得把故障改成
  completed/cancelled，不得 replay/retry。
* 真实 MiniMax、真实 Windows 10 外部主机、真实 SSD/cross-host、OS process-kill、签名和
  public binary 不属于本切片证据。

## 3. 设计

`backend/app/services/runtime_failure_taxonomy.py` 是 server-owned 纯数据模块，集中维护：

1. Runtime Process 可产生的安全 failure code allowlist；
2. 每个 code 的固定 durable 描述；
3. unknown code 的 generic fallback。

异常路径仍通过 Turn Driver 的 `_safe_runtime_failure()` 选择 code，但 detail 来自 fallback
描述；事件路径直接由 Projector 使用同一 taxonomy。这样即使 `ProtocolError.detail` 含有
`MiniMax_API_KEY`、本机路径或 stderr，也不会进入 durable state。

phase 继续由调用边界提供（`thread_start`、`turn_start`、`event_stream` 等），不从未知
provider/protocol 文本推断更细粒度阶段。

## 4. 验证与停止条件

最低验证要求：

* focused Turn/Projector regression 覆盖 process exit、stdin/JSONL/response code 与未知
  protocol code；
* 断言 Run 保留 bounded code、没有 terminal Artifact，且 detail 不含 raw path/provider/
  secret；
* 后续 deterministic probe 必须记录 `provider_called=false`、`raw_exception_persisted=false`、
  `raw_provider_content_persisted=false`、`secret_scan_passed=true`；
* Runtime Registry exact 42、production `REJECT`、Case/process/listener/admission cleanup
  不变。

若出现 raw detail 泄漏、故障被伪造成成功、unknown 被重试/覆盖、authority 越界或 cleanup
  泄漏，停止在本切片并优先修复 P0/P1。

## 5. 非目标与后续

本设计不解释一次 live MiniMax 的具体失败原因，也不自动重试 provider。若重新打开 live
quality Gate，必须使用新的 fresh packaged preflight，并将 live transport/semantic 结果与
本地 provenance evidence 分开记录。
