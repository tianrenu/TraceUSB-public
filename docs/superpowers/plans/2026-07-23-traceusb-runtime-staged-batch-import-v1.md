# Runtime staged attachment batch Import v1 implementation plan

1. Refactor `RuntimeAttachmentService`：保留 single contract，抽取 shared one-item core、preflight 和 batch aggregate。
2. 新增 `EvidenceImportStagedBatchInput`、`evidence_import_staged_batch` 与 exact 15-tool manifest；保持 10-step budget。
3. 补 batch happy/reuse/preflight/partial/unknown/concurrency/Audit/replay/secret tests。
4. 更新 protocol/config/build/probe contracts；新增 pinned deterministic 与 live MiniMax batch probe。
5. 更新 08/22/25、CURRENT_STATE、ROADMAP 与 TASK_PROGRESS。
6. 跑 focused/full/UI/build/docs/compile/diff/secret Gates。
7. 跑 pinned/live/packaged probes，重建 embedded portable 并 smoke；完成独立提交。

边界：不做强原子 rollback、auto retry unknown、source-type inference、UI multi-file picker、Graph/Task/Claim 自动写入。
