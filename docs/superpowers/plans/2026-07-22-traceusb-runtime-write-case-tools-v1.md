# Runtime write_case Tools v1 Implementation Plan

## Task 1: Durable Runtime Task service

**Status:** done

实现 server-bound current ToolCall 验证、deterministic Task/Audit identity、`BEGIN IMMEDIATE` mutation、Audit mirror 与 Evidence Gate resume。

## Task 2: Registry 与 Runtime closed boundary

**Status:** done

新增三个 strict inputs/handlers/manifests，更新 10-domain-tool wire/session/composition/config/probe boundary。

## Task 3: Contract 与 recovery tests

**Status:** done

覆盖状态机、Evidence integrity、并发、deterministic conflict/replay、mirror/completion cut points、10-step 与 secret safety。

## Task 4: Runtime/live/portable verification

**Status:** done

执行 fake/pinned Runtime 全链、受控 live MiniMax、focused/full/frontend/docs/static/secret 与 portable rebuild/smoke。

## Task 5: Governance 与提交

**Status:** done

更新 Current State/Roadmap/进度，审查 diff 并独立提交；真实 SSD/cross-host 与 M6 保持外部 Gate。
