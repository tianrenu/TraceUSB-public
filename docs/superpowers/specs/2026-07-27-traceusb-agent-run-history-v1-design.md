# TraceUSB Agent Run History v1 implementation spec

## Goal

让 AI Investigation Console 从 current-Case durable Runtime authority恢复最近 Agent
turns和未结束 Run，避免刷新页面后调查上下文丢失。

## Implementation boundary

1. `SQLiteRuntimeProjectionStore.list_runtime_runs_read_only()`：
   * `limit=1..50`；
   * 只读 current-Case DB；
   * 只返回 `planner_mode=codex_runtime`；
   * `created_at DESC, run_id DESC`；
   * 同时返回 total。
2. `AgentRunApplicationService.list_runs()`：
   * 投影 timestamps、terminal状态和bounded result；
   * terminal result复用strict mapper；
   * invalid terminal authority显式降级，不构造替代 narrative。
3. `GET /api/agent/runs`：
   * query `case_id`和`limit`；
   * 不改变现有 `POST /api/agent/runs` 与 `GET /api/agent/runs/{run_id}`。
4. Frontend：
   * 新增history types/client；
   * Case加载时恢复历史和active Run；
   * 显示loading/error/degraded状态；
   * 继续用最近3个turn作为conversation context。
5. Portable smoke：
   * 在既有Agent Run完成后读取history并记录contract keys。

## Tests first

* Store/application：case isolation、legacy exclusion、order、limit、read-only mtime、
  active/terminal projection、tampered artifact degraded。
* API：query contract、validation、unknown Case。
* UI-state：history client、history recovery、active recovery、degraded warning、
  bounded context。
* Smoke：status、schema、Run present、terminal result、no key leak、no side effect。

## Explicit non-goals

不新增Tool、表、migration、LLM调用、history mutation、跨Case检索、自动事实确认、
public发布或physical cross-host声明。
