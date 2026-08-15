# Runtime conversational confirmation v1 implementation plan

1. 新增`AgentConfirmationRecord`与schema migration v4；补fresh schema、v3→v4、signature与idempotency tests。
2. 新增`runtime_confirmations.py`：request/status/list/resolve、Evidence/source ToolOutcome/Audit authority、secret、first-wins与mirror repair。
3. Registry接入`confirmation_request`、`confirmation_status_read`，manifest 15→17且10-step不变。
4. Agent MCP bridge在successful completed request及completed replay后revoke session；FAILED不revoke，unknown沿用既有revoke。
5. Agent API接入case-local list/get/resolve，提供typed conflict/unknown response且不泄露secret。
6. AI Console增加pending banner/card、approve/reject、source refs与固定continuation draft；operator显式继续新Run。
7. 扩展protocol/config/build、service/authority/concurrency/replay/API/UI tests。
8. 更新08/22/25、CURRENT_STATE、ROADMAP与TASK_PROGRESS。
9. 跑focused/full/UI/build/docs/compile/diff/secret、pinned/live/packaged、embedded portable Gates并独立提交。

边界：不启用upstream approval server request；不做same-Run WAITING_INPUT resume；不自动执行requested action；不把decision升级为Evidence/Claim/Graph/Task/confirmed fact；不做expiry/cancel/re-resolve。
