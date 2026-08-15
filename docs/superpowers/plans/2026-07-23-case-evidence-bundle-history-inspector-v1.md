# Case Evidence Bundle History Inspector v1 implementation plan

1. 为`evidence_bundle_history.py`先写list empty/two-order/limit、per-item degradation、Audit authority与download tamper RED tests。
2. 实现strict bundle ID、direct-child/case-local path、8 MiB manifest bound、unique Audit index、metadata status与0-side-effect list。
3. 实现download resolver：closed artifact enum、Audit path/hash authority、SHA256 preflight和400/404/409错误类型。
4. 在`api/exports.py`新增GET list/download endpoints与FileResponse。
5. 扩展`frontend/src/api/client.ts`类型和调用；Notebook Bundle panel自动list/refresh，export后刷新，manifest复用Artifact Viewer preview，ready download。
6. 扩展API/UI/smoke helper contract tests；保持Runtime exact 18 tools与10-step tests不变。
7. 扩展portable smoke：list、manifest JSON/MD、ZIP download/hash、bounded paths、no Audit/Graph/Task/Command/Evidence side effects。
8. 更新03/11/12/20/22、CURRENT_STATE、ROADMAP、TASK_PROGRESS。
9. 运行focused/full/UI/build/docs/compile/diff/secret、clean embedded portable/full smoke、strict manifest/hygiene与repo/portable source hash。
10. 独立提交。

边界：不新增Runtime Tool，不生成/删除/覆盖/修复bundle，不inline完整manifest，不复制Raw Evidence bytes，不做split/incremental、Audit reconciler、delivery approval、全系统handle-streaming重构，不扩大真实SSD/cross-host、M6或code signing声明。
