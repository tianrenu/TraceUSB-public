# Runtime Investigation Tools v1 Implementation Plan

## Task 1: Read Tool details 与 contract

**Status:** completed

1. 先补 `InvestigationToolRegistry` 的 bounded Evidence/Notebook details tests。
2. 实现显式投影、0-result、advisory 与 secret scrub。
3. 验证 registry/MCP structured outcome。

## Task 2: Runtime 7-tool closed boundary

**Status:** completed

更新 wire identity、session allowlist、composition grant、config、build/probe exact manifest；补 unknown/near-name fail-closed 与 10-step read loop tests。

## Task 3: Write-artifact durable Gate

**Status:** completed

开放 Review/Report；验证 portable SHA256/Audit refs、completed replay 不重复、partial side effect settlement=`outcome_unknown` 且不自动重放。

## Task 4: Runtime full-chain verification

**Status:** completed

执行 deterministic fake/pinned Runtime 四工具链、live MiniMax 受控 probe、focused/full regression、frontend generic card adjacency、docs/static/secret Gates。

## Task 5: Portable 与收口

**Status:** completed

更新 portable smoke/runtime bridge exact contract、设计/状态/路线图、`TASK_PROGRESS.md`；审查并提交。真实 SSD/cross-host 仍为外部 Gate。
