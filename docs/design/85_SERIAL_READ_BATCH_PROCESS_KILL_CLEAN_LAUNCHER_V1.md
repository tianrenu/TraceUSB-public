# Serial Read Batch Real Process Failure + MCP Listener Crash + Clean Launcher Gate v1

## 1. 目的与边界

本切片为 `serial_read_batch_v1` compatibility enablement 之前的 3B failure Gate，目标是把
deterministic Store/Projector recovery 证据推进到当前源码和 disposable clean launcher 的真实
OS process/lifecycle 边界。它不启用 `serial_read_batch_v1`，生产 Gateway 默认仍为
`SerialReadBatchPolicy.REJECT`。

这里的“真实 MCP failure”必须准确描述：TraceUSB 的 Gateway/MCP 是 Backend owning process
内的 loopback listener/task，不存在独立的 MCP service process。本切片只证明：

1. Runtime 独立 OS process 被 kill 后不伪造 terminal success；
2. Backend owning process 被 kill 后 Job Object 清理 Runtime、Gateway/MCP listener 和子进程，
   既有 lease recovery 保留已完成前缀并保守收束未知调用；
3. MCP/Gateway listener 被监督关闭时 Turn 及时 fail-closed；
4. 当前源码构建的 clean launcher 默认拒绝 serial two-read batch，并在 Backend kill/restart
   后恢复 durable Run；
5. 不新增独立 MCP proxy/service，不新增 Tool、DB/schema、authority、retry 或 continuation。

所有输入均为合成 provider、合成 Case 和 probe 自己创建的进程。不得把本机 Gate 写成真实
客户、Windows 10 外部主机、physical SSD/cross-host、签名或 public binary 证据。

## 2. Process ownership 与安全 seam

真实 kill 只允许终止当前 probe 创建并持有 handle 的进程。Kill 前必须同时满足：

* PID 来自当前 probe context/Popen handle，并与原子 ready file 的 Case/Run 一致；
* executable path 精确匹配 pinned `traceusb-agent-runtime.exe`、QA Python 或 QA
  `TraceUSB.exe`；
* parent chain 属于当前 fixture；
* process creation time 晚于 probe start，且 ready file 未过期；
* 不接受用户 PID，不使用按进程名全局 `taskkill`，不枚举后批量 kill。

ready file 至少包含 Case ID、Run ID、PID、父 PID、进程路径、创建时间、Gateway/MCP ports、
owner generation、lease expiry 和已完成 durable prefix。过期、重复、路径不匹配或 parent
chain 不匹配必须 fail-closed。

Fault 注入只能位于 probe/test dependency seam；不得通过生产 env、HTTP、UI、launcher 参数
暴露 compatibility、fault 或 short-lease 开关。Clean launcher 场景使用 production 默认
lease，source backend crash probe 可使用短 lease 作为明确的 synthetic-only 观察缩短手段。

## 3. Required matrix 与 Oracle

| 场景 | 关键 cut-point | 必须成立的结果 |
| --- | --- | --- |
| Runtime OS kill | Call1 completed；Call2 已进入 durable `RUNNING`/execution latch | Runtime 非零 unexpected exit；Call1 exact completed；Call2 收束为 `outcome_unknown`；Run interrupted；无 retry/duplicate 或 terminal Artifact；owner/listener/process cleanup |
| Backend OS kill | Call1 completed；Call2 durable RUNNING 且 handler 进入 latch | Backend 非零退出；Job Object 终止 Runtime；Gateway/MCP ports closed；lease expiry 后 Call1 completed、Call2 unknown；owner released；无 retry/Artifact；SQLite integrity pass |
| MCP listener crash | Active serial-policy Turn 后关闭 MCP listener | `runtime_mcp_listener_failed`；Run interrupted；无 completed Artifact；Runtime 与 Gateway 最终清理 |
| Gateway listener control | 同上，关闭 Gateway listener | `runtime_gateway_listener_failed`；同样 fail-closed 与 cleanup Oracle |
| Clean launcher default | Actual `TraceUSB.exe` + synthetic two-read provider，无 opt-in 参数 | production default exact `REJECT`；只保留允许的历史前缀；无 terminal Artifact |
| Clean launcher Backend kill/recovery | Actual launcher 下捕获 fixture PID tree，kill exact Backend handle，等待真实 production `lease_expires_at` 后重启 | Launcher/Backend/Runtime/Command child/listener/ports 清理；旧 Run=`interrupted`、owner empty、无 terminal Artifact；新 launcher health 正常 |

禁止以固定 `sleep` 作为主要 Oracle。所有进程和 listener 结论必须来自 ready file、handle
退出状态、端口探测、durable Store snapshot、Artifact/Audit 和 cleanup 结果。

## 4. 实现策略

优先扩展既有 `probe_pinned_runtime_kill.py`、`probe_backend_process_crash.py`、
`probe_gateway_listener_crash.py` 与 `smoke_agent_runtime.ps1`，保持它们的默认模式和历史
required markers 不变。Serial profile、latch、ownership guard 和统一 evidence aggregator
只能是 test/probe-only 入口；合成 two-read provider 复用既有 packaged fixture，不能维护第二
份协议脚本。

Clean launcher 必须先生成全新的本地 clean package，再复制 disposable QA home。Baseline
package 在运行前后都要通过 strict manifest、component/source patch/toolchain provenance、
Runtime SHA256、Registry exact 42、secret/auth/cache absence 检查；运行期间产生的 Case、
logs 和 Runtime state 只能落在 QA home。不得生成或发布 public binary/ZIP。

## 5. Definition of Done

### L0 静态与安全 Gate

`compileall`、PowerShell parser、`git diff --check`、docs governance、Registry exact 42、
默认 `REJECT`、component provenance、PID ownership/refusal tests 全部通过；无生产 fault/
compatibility/lease switch。

### L1 focused Gate

新增 process-kill/ready/cleanup focused tests 与 Runtime Host/Turn/Recovery/Composition、serial
Gateway/reliability/durable recovery、launcher/smoke 邻接测试全部 exit 0。必须包含错误 PID、
path mismatch、parent mismatch、stale ready、首项 cleanup 失败继续处理、child exit nonzero 但旧
pass JSON 存在时 fail、non-Windows `windows_required` 等负例。

### L2 current-source failure Gate

Runtime OS kill、Backend OS kill + lease recovery、MCP listener crash、Gateway listener control
四项使用当前源码和 pinned Runtime 逐项通过；每项输出实际 exit code、PID identity、durable
prefix、ports、Artifact/Audit 和 cleanup。

### L3 fresh backend Gate

从当前工作树 fresh 执行 `pytest -q backend`，记录真实 passed/skipped/warning 与耗时；不得
沿用历史 full count。

### L4 clean-launcher Gate

完成 fresh local clean portable build、strict manifest/component Gate、现有 launcher smoke、
default-reject two-read、actual Backend kill/Job cleanup、production lease expiry/restart
recovery、baseline post-run strict manifest；Cases/processes/ports residual 必须为 0。

## 6. Kill criteria

出现 kill 错误、PID ownership 不可证明、Runtime/Backend 未真实非零退出、子进程或 listener
存活、completed prefix 丢失/回滚/重复、unknown 自动 retry/continuation、terminal Artifact
伪造、stale owner 越权、listener 只等待长 timeout、source/package Oracle 不一致、launcher
暴露 opt-in/fault/short-lease、clean package 被污染、Evidence 含 secret、需要新增 Tool/
schema/authority/retry/独立 MCP service，立即判定本切片失败并保持 `REJECT`。

## 7. Evidence 与后续边界

统一 evidence 目标为 `build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`。
Evidence 只允许记录 synthetic input、当前 Runtime/package provenance、process identity、
durable Oracle 和 cleanup；不记录 API Key、capability 或 raw provider secret。

即使本切片通过，也不表示 compatibility 已启用，不表示 live MiniMax、真实客户主机、Windows
10 外部主机、physical SSD/cross-host、OS hard reset、code signing、public binary 或 GitHub
visibility 完成。

## 8. Remediation closeout（2026-08-09）

首轮 3B probe 曾被只读验收降为 `PARTIAL`，原因是旧 Oracle 没有证明 serial two-read durable
cut-point、stable clean-launcher kill 前置条件、live process identity/handle fencing，且 required
计数与 artifact 漂移。本轮保持 probe-only 边界完成修复：

* 四个 failure probe 使用同一 synthetic two-read contract；Call1 durable completed 后，Call2
  在 durable RUNNING/latch 处发生故障，Oracle 强制 exact Call ID、completed prefix、Call2
  `outcome_unknown`、no duplicate/no Artifact。
* Windows guard 从 live OS 查询 executable path、parent PID、creation time；`open_owned_process()`
  在 terminate/wait 前后持有同一已校验 handle。ready file 只作为 claim，不能替代 live 查询。
* Clean launcher 在 kill 前必须看到稳定 Backend/Runtime/Command child 与 listener port 集合；
  Backend kill 后重新读取最新 durable `lease_expires_at`，避免使用 heartbeat 可能已更新的旧快照，
  等待 expiry condition 后再重启并验证 startup recovery。
* Aggregator 的 13 项 required key 集合固定且 fail-closed，输出 `required_count` 与
  `required_true_count`。

Fresh evidence：`build/agent-runtime/serial-read-batch-process-kill-clean-launcher-v1.json`，
SHA256=`DB1045C62C294855D6A2F8B55CE00BD87507E0E7326EF18749DCAC0B749D042B`，`status=pass`，
`required_count=13`、`required_true_count=13`；fresh clean package manifest=`5086/0/0/0`、
component verifier=`pass`。该证据只允许写作 local/source/packaged synthetic，生产
`serial_read_batch_v1` 继续 disabled、默认 `REJECT`。
