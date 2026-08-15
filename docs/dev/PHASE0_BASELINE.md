# TraceUSB Phase 0 Integration Baseline

## 1. Baseline identity

- Canonical branch：`codex/phase0-integration-baseline`；证据：`git branch --show-current`（Task 5 基线提取）。
- Capability base：`feature/advanced-report-polish@a0ca96a`；证据：`.superpowers/sdd/task-1-report.md`。
- Comparator：`codex/advanced-report-polish@9e44b66`；证据：`.superpowers/sdd/task-2-report.md`。
- Approved architecture source commit：`41d1dff`；证据：`.superpowers/sdd/task-1-report.md`。
- Runtime-verified commit：`8fe8381693c4d7a505f9cf5a60464855367aafca`；证据：`logs/release_checkpoints/phase0-baseline-20260711/source-commit.txt`。

## 2. Report reconciliation verdict

- 保留 feature baseline 的 production implementation 与双语报告结构；证据：`.superpowers/sdd/task-2-report.md`。
- 保留 `traceusb.final_report.v2`、`variant=full|brief`、Evidence ID gating、side-effect metadata、Markdown/DOCX/PDF 行为以及全部 `report_polish_*` smoke keys；证据：`.superpowers/sdd/task-2-report.md` 与 `logs/release_checkpoints/phase0-baseline-20260711/inputs/portable-smoke.txt`。
- 携带 comparator 的端到端 PDF truncation regression test；证据：`.superpowers/sdd/task-2-report.md`。
- 不将 comparator 的四个 production commits 作为一个整体 merge 或 cherry-pick；证据：`.superpowers/sdd/task-2-report.md`。

## 3. Fresh verification

- Backend full tests：`626 passed, 1 warning in 118.65s (0:01:58)`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/backend-pytest.txt`。
- Frontend UI-state tests：`# tests 104`、`# pass 104`、`# fail 0`，命令要求提取的末行原值为 `# duration_ms 136.6135`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/frontend-ui.txt`。
- Frontend build：`✓ built in 4.37s`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/frontend-build.txt`。
- Final checkpoint：`logs/release_checkpoints/phase0-baseline-20260711/final/20260711T151932Z/checkpoint.json`，`conclusion=release_candidate`；证据：该 checkpoint JSON 与 `logs/release_checkpoints/phase0-baseline-20260711/inputs/final-checkpoint.txt`。
- Release archive：`D:\Projects\TraceUSB-phase0\dist\releases\TraceUSB-Phase0-20260711\TraceUSB-Phase0-20260711.zip`，SHA256=`CD9A8865F7F10ED60B7C2E8E824325556790AC9516B9AC4AAD20259A3B0F63B1`；证据：`dist/releases/TraceUSB-Phase0-20260711/release_manifest.json`。
- Embedded portable：`manifest_verified=True`、`agent_chat_status=200`、`report_polish_schema_version=traceusb.final_report.v2`，authoritative `check_smoke_output` gate 为 pass；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/portable-smoke.txt` 与 `.superpowers/sdd/task-4-report.md`。
- Relocation：`relocation_smoke_status=pass`、`relocation_source_path_residue_found=False`、`relocation_cleanup_completed=True`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/relocation-smoke.txt`。
- Extracted package：`release_package_status=pass`、`release_extract_smoke_status=pass`、`release_cleanup_completed=True`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/release-package.txt`。
- Local simulated-media：`media_verify_status=pass`、`media_archive_sha256_matches_manifest=True`、`media_health_status=200`、`media_cleanup_completed=True`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification.txt`。该结果仅证明本机模拟介质流程。
- Documentation governance：`docs_governance_status=pass`；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/docs-governance.txt`，SHA256=`7300af3684188f45419bf3050aaf140d7ff451fc2c8db33af2a849b8030b1d6e`。
- Release final provenance：`dist/releases/TraceUSB-Phase0-20260711/release_final_provenance.json`，SHA256=`ff555c72af648ba69e3682d2508de0abc01b08c3abd85b8fbc2c052ebe40d7b5`。该 sidecar 记录 package-time `release_manifest.json`（SHA256=`b7596425a3381197805843958f510d44779b75dfc42924cf1a51bfb792d01100`）引用的 pre-checkpoint `logs/release_checkpoints/phase0-baseline-20260711/pre/20260711T151544Z/checkpoint.json`（SHA256=`002e3673e0c098e2ac2003978ef0a09360473efaafadd613a07051e4f5087ee8`）结论为 `incomplete_evidence`；随后 final checkpoint（SHA256=`8f859a84de06d64b5aeea5b834745b43cbadaef5356e4e79db70fa370abc0a2b`）结论为 `release_candidate`，且 `final_checkpoint_supersedes_manifest_checkpoint=true`。Sidecar 不修改 release zip 或其 SHA256。
- Final-provenance simulated-media gate：`logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification-final-provenance.txt`，SHA256=`327975e5bf725343faaac058dc9b92fcd2105ccd5648efb8458ce4679b4afb36`；`media_final_provenance_status=pass`、`media_final_provenance_final_conclusion=release_candidate`、`media_final_provenance_archive_sha256_matches=True`。该结果仍不是 real SSD / cross-host proof。

## 4. Negative evidence

- 历史 comparator release-extract 曾在 `POST /api/cases/CASE-20260704-RELEASE-SMOKE/exports/bundle` 出现 HTTP 404，响应 detail 为 `[WinError 3] 系统找不到指定的路径。`；不可变副本：`logs/release_checkpoints/phase0-baseline-20260711/negative-evidence/historical-comparator/TraceUSB-P0-20260704T064456Z/release-extract-smoke.txt`，SHA256=`ab0241dde77e5b86be06b2a8ce1946000931cc5721e5eaa276053419426e5f58`，与原文件 `D:\Projects\TraceUSB\dist\releases\TraceUSB-P0-20260704T064456Z\release-extract-smoke.txt` 一致。该副本是 historical comparator negative evidence，不得由后续 passing evidence 删除或覆盖。
- Fresh Phase 0 extracted-package smoke 未复现 `WinError 3`、HTTP 404 或 bundle/export path failure；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/release-package.txt` 与 `.superpowers/sdd/task-4-report.md`。
- 首次检查要求 `smoke_status=pass`，但该 marker 不是仓库 portable smoke 输出契约；用户批准将其归类为 plan/process mismatch，authoritative gate `scripts.release_checkpoint.check_smoke_output(path, 0)` 为 pass。原始日志未被覆盖；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/portable-smoke.txt` 与 `.superpowers/sdd/task-4-report.md`。
- Phase 0 的失败输入日志不得删除或改写；后续通过的 rerun 只能作为 additional evidence；证据：`.superpowers/sdd/task-4-report.md` 中保留的首次停止点与恢复执行记录。

## 5. Remaining gaps

- Real SSD 与真实 Windows 10/11 cross-host handoff 尚未验证；证据：`docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md` 与 `logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification.txt` 的 local simulated-media 边界。
- Code signing 与 tamper-resistant signing 尚未实现；证据：`docs/dev/ROADMAP.md` 的 deferred release-signing 边界。
- Simulated-media verification 不是 real-media proof；证据：`logs/release_checkpoints/phase0-baseline-20260711/inputs/media-verification.txt` 与 `.superpowers/sdd/task-4-report.md`。
- Phase 1 Durable InvestigationRun、state machine、Planner Port、typed Tool Registry 与 Evidence Gate 尚未实现；证据：`docs/dev/ROADMAP.md` 的下一阶段候选说明。
