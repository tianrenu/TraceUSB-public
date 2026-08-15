# Runtime Task Lifecycle Transition v1 Implementation Plan

## Task 1: Design freeze

**Status:** done

冻结 state/evidence/reason matrix、excluded current-Run authority、Audit/replay/unknown-outcome policy，并完成 Claude 事后审查。

## Task 2: Domain service and tests

**Status:** done

扩展 `RuntimeTaskService`，实现 `task_transition`、Evidence Gate、current-Run create authority、transactional Audit、concurrency/replay/failure tests。

## Task 3: Registry/runtime contracts

**Status:** done

增加 typed input、13-tool exact manifest、MCP/config/build/protocol contracts，保持 10-step budget。

## Task 4: Probe/UI/smoke

**Status:** done

扩展 pinned/live probe、generic Tool card/UI-state 和 portable smoke contract。

## Task 5: Full verification and governance

**Status:** done

运行 focused/full/frontend/pinned/live/portable/docs/compile/diff/secret Gates，更新 05/10/22/25、CURRENT_STATE/ROADMAP，并独立提交。
