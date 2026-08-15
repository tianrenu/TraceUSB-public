# Runtime Backend Health 与回滚

本文用于 `codex_runtime` 成为默认 Agent backend 后的现场健康检查和部署级回滚。它不提供 request-level backend switch，也不允许 Runtime 失败后自动调用 legacy；已经执行的 Command 或写操作可能因此重复。

## 1. 切换或回滚前检查

先停止提交新 Agent turn，再在实际 `TRACEUSB_HOME` 执行：

```powershell
python scripts/check_runtime_health.py `
  --traceusb-home <TRACEUSB_HOME> `
  --require-no-active
```

只有 `switch_safe=true`、`active_run_count=0`、`owned_run_count=0` 时才能切换 backend。脚本使用 SQLite `mode=ro + PRAGMA query_only`，不执行 schema migration，不写 Case、文件或 Audit。

## 2. 需要立即回滚的 P0 信号

以下任一项出现即停止新 Turn，保留现场 evidence，并回滚：

* 同一 Tool/Command 被重复执行；completed ToolCall replay 失效。
* Case、Evidence、Artifact 或 portable path 串案。
* terminal Artifact SHA256、Evidence Gate 或 confirmed Claim authority 失效。
* `MiniMax_API_KEY`、MCP capability 或其他受保护值进入 UI、日志、Artifact 或模型可见结果。
* backend/runtime/Command tree 无法清理，或 owner recovery 后仍长期占用 active slot。

单次 provider 429/503、timeout 或 network error 应形成 secret-safe interrupted/failed Run，不能自动 fallback；它本身不等于 Runtime 架构缺陷。若同一非外部 `error_code` 在连续授权试点中重复出现，先暂停新 Turn并评估是否回滚，不按固定日历窗口自动删除 legacy。

## 3. 回滚步骤

1. 执行健康检查，确认没有 active/owned Runtime Run；若有，等待 terminal 或按既有 recovery 流程形成 durable interrupted 状态。
2. 在启动 `TraceUSB.exe` 的部署环境中设置：

   ```powershell
   $env:TRACEUSB_AGENT_BACKEND = "legacy_deterministic"
   ```

3. 重启 TraceUSB。Launcher 只透传该封闭配置；application facade 仍校验枚举并 strict no-fallback。
4. 用无副作用的只读目标验证 `POST /api/agent/chat` 返回 legacy 同步 HTTP 200，且不包含 `runtime_context`。
5. 保存 health 输出、触发信号、受影响 Run/Evidence/Audit ID 和回滚验证结果。

回滚只改变后续 Turn 路由。既有 Runtime terminal Artifact、Evidence、Audit、verified Claim 和 Graph/Report projection 保持不可变，不删除、不改写，也不伪造成 legacy 产物。

## 4. 恢复 Runtime

修复后先跑 focused/full regression、Runtime 202→poll→terminal、exactly-once、Artifact SHA256、health no-active 与 portable Gates。全部通过后移除显式 legacy override并重启；不得在 active Run 存在时切换。

## 5. 外部边界

真实 SSD/cross-host、field-validation window 与自然 provider 429/503 继续单独采证。自然 429/503 不通过请求洪泛制造；M6 legacy cleanup 仍按真实试点次数与 P0 defect 决定。
