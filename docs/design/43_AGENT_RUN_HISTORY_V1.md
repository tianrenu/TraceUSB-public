# Agent Run History v1

## 1. 目的

TraceUSB 已将 Codex-derived Runtime 的 `InvestigationRun`、Step、ToolCall 和
terminal `AGTURN` artifact 持久化到 Case，但 AI Investigation Console 当前只在
React memory 中保存已完成 turn。页面刷新、浏览器重开或 Case 切换后，操作员无法从
Case authority 恢复既有调查对话，新一轮 `conversation_context` 也会退化为空。

本切片增加 **case-scoped durable Agent Run History**：

1. 后端以 SQLite read-only connection bounded 列出 current-Case Runtime Runs；
2. terminal Run 复用既有 strict read-only terminal result mapper；
3. AI Console 从 durable history 恢复最近 turns 和未结束 Run；
4. 新 Turn 继续使用最近三个已恢复 turn 作为 bounded conversation context。

这不是新的 Runtime Tool、Agent Loop 或 workflow state machine。

## 2. API contract

新增：

```http
GET /api/agent/runs?case_id=<case_id>&limit=20
```

`limit` 范围为 `1..50`。响应：

```json
{
  "schema_version": "traceusb.agent_run_history.v1",
  "case_id": "CASE-...",
  "limit": 20,
  "total": 3,
  "returned": 3,
  "truncated": false,
  "history_integrity_status": "pass",
  "invalid_count": 0,
  "invalid_run_ids": [],
  "runs": []
}
```

`runs[]` 只包含 current-Case、`planner_mode=codex_runtime` 的 Run，按
`created_at DESC, run_id DESC` 确定性排序。每项至少包含：

* `run_id`、`status`、`terminal`；
* `created_at`、`updated_at`、可选 `finished_at`；
* `runtime_context`；
* terminal authority 有效时的既有 `result`；
* `result_status=available|not_terminal|invalid`。

非 terminal Run 不返回伪造的 `result`。若 terminal artifact、hash、Run correlation
或 secret boundary 无法通过既有 mapper，响应保留 opaque Run identity/status，
设置 `result_status=invalid`，并把整体标记为 `degraded`；不得从 `goal`、browser
local state 或自由 narrative 重建 terminal result。

## 3. Authority 与只读边界

1. Store 只打开 current-Case `case.db` 的 read-only connection，不调用 migration。
2. list 只读取 `InvestigationRunRecord`；terminal result 继续由
   `map_runtime_agent_chat_response(..., strict_read_only=True)` 重载
   Run/Step/ToolCall/ToolOutcome、terminal artifact 和 SHA256。
3. history request 不创建或更新 Run、Audit、Evidence、Claim、Graph、Task、
   Command、artifact 或文件。
4. UI `localStorage` 只可作为正在轮询的 run_id hint；durable history 与 Store
   才是 Case history authority。
5. history中的 assistant narrative 仍为 `advisory=true`、
   `confirmed_fact=false`；恢复或传入下一轮 context 不会升级事实等级。

## 4. UI 恢复规则

Case 切换或页面加载时：

1. 请求 bounded history；
2. 将 `result_status=available` 的 terminal results 按后端顺序恢复到 Console；
3. 若存在非 terminal Run，恢复轮询；case-local `localStorage` run_id 仅在其仍与
   durable history一致或尚未进入bounded window时作为 hint；首次poll仍必须核对
   response `case_id`，跨Case hint立即拒绝并清理；
4. terminal invalid item不进入conversation context，并显示完整性降级提示；
5. history加载失败不自动创建新 Run，也不删除 durable state。

## 5. 非目标

* 不增加或修改 exact 29 Runtime Tool boundary；
* 不新增 DB schema或第二套 conversation store；
* 不把多个 Run 合并为一个 Runtime thread；
* 不实现跨 Case、跨主机或云端 conversation sync；
* 不实现删除、编辑或重写 history；
* 不把 history narrative写入 confirmed Claim；
* 不改变 `prototype_full_access` / `commercial_5a` 行为。

## 6. 验收

1. Store list严格 current-Case、Codex Runtime-only、bounded、deterministic、
   read-only。
2. application/API覆盖empty、limit/truncation、active、terminal、
   invalid terminal artifact和unknown Case。
3. AI Console调用history API、恢复terminal turns、恢复active Run，并把最近三个
   durable turns用于下一请求。
4. Backend focused tests、frontend UI-state、production build通过。
5. portable smoke至少验证history endpoint为200、当前smoke Run可见、terminal
   result可用、无 secret泄露且request无领域side effect。

## 7. 证据边界

通过本切片只能声明本机/packaged synthetic durable history恢复已验证。它不证明
真实客户调查、不同物理Windows主机、authenticated operator/RBAC、code signing、
public visibility或tamper-resistant runtime已完成。
