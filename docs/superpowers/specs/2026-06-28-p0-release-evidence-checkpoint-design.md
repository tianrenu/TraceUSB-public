# P0 Release Evidence Checkpoint Design

## 1. 背景

TraceUSB 当前已进入 P0 feature-complete-candidate：核心能力矩阵大部分为 `verified`，但发布信心证据分散在 pytest、frontend test/build、portable smoke、manifest verifier、文档快照和人工卫生检查中。

下一步不应继续扩展业务功能，也不应在没有 embedded Python zip 的情况下声称 plug-and-play 已完成。当前最有价值的切片是把已有验证收敛成一个项目级 Release Evidence Checkpoint artifact，用同样的 evidence-gated 原则证明项目自身的发布状态。

## 2. 目标

新增一个 deterministic checkpoint 工具，生成机器可读 JSON 和人可读 Markdown：

- 聚合 backend/frontend/smoke/manifest/runtime/hygiene 的验证证据。
- 明确区分 `pass`、`fail`、`blocked`、`unknown`。
- 把 embedded runtime 未验证诚实标为 `blocked`，并写明解阻条件。
- 输出位置为项目级 `logs/release_checkpoints/<timestamp>/`，不得写入 `cases/`。
- 更新 P0 状态矩阵，引用最新 checkpoint 和复现命令。

## 3. 非目标

- 不重写 pytest、portable smoke、manifest verifier 或 frontend build 的验证逻辑。
- 不做 CI 集成。
- 不做 code signing / release signing。
- 不下载或提交 embedded Python runtime。
- 不声称 development venv runtime 已证明跨主机 plug-and-play。
- 不加入命令限制、审批阻断、默认脱敏或密钥展示。

## 4. 输入与证据源

Checkpoint v1 接收以下可选输入：

- `--home dist/TraceUSB-portable`：便携包根目录。
- `--backend-pytest-output <file>` 和 `--backend-pytest-exit-code <int>`。
- `--frontend-ui-output <file>` 和 `--frontend-ui-exit-code <int>`。
- `--frontend-build-output <file>` 和 `--frontend-build-exit-code <int>`。
- `--smoke-output <file>` 和 `--smoke-exit-code <int>`。
- `--smoke-case-id <case_id>`：用于 hygiene 检查 smoke case 是否已清理。
- `--output-root logs/release_checkpoints`。

如果某类命令输出未提供，对应检查为 `unknown`，不得默认算通过。

脚本自身直接执行轻量读取型检查：

- 调用 `scripts/verify_package_manifest.py` 的 `verify_manifest()`。
- 复用 `scripts/smoke_portable.py` 的 runtime detection/classification helpers。
- 检查 portable `config/` 是否只包含 `local.env.example`。
- 检查指定 smoke case 目录是否不存在。
- 检查 `127.0.0.1:8765` 当前无监听。

## 5. 输出格式

### JSON

`checkpoint.json` 包含：

- `schema_version = "traceusb.release_checkpoint.v1"`
- `generated_at_utc`
- `project_root_abs`
- `portable_home_abs`
- `conclusion`
- `checks[]`
- `known_gaps[]`
- `evidence_files[]`
- `artifact_hashes`

每个 `checks[]` item 包含：

- `id`
- `title`
- `status`
- `summary`
- `evidence`
- `blocker_reason`
- `unblock_condition`

### Markdown

`checkpoint.md` 包含：

- Release conclusion。
- Check table。
- Runtime section。
- Known gaps。
- Evidence files with SHA256。
- Exact reproduction commands。

## 6. 状态规则

- 命令输出文件存在且 exit code 为 `0`，并能解析到期望摘要或 smoke keys：`pass`。
- 命令 exit code 非 `0`：`fail`。
- 证据源未提供：`unknown`。
- 当前因外部资源无法完成但已有明确解阻条件：`blocked`。
- `runtime_kind=venv` 时，development portable smoke 可以为 `pass`，但 embedded plug-and-play 必须为 `blocked`。

整体 `conclusion`：

- 任一 `fail`：`failed`
- 无 `fail` 但存在关键 `unknown`：`incomplete_evidence`
- 无 `fail` / 关键 `unknown`，但 embedded runtime 为 `blocked`：`feature_complete_candidate`
- embedded runtime 也通过并无关键 blocked：`release_candidate`

## 7. Known Gaps v1

默认记录：

- Embedded Python runtime smoke：`blocked`，原因是缺少外部 `*embed-amd64.zip`；解阻条件是提供 zip 后运行 `prepare_embedded_runtime.ps1`、`build_portable.ps1 -RequireEmbeddedRuntime` 和 `smoke_portable.py --require-embedded-runtime`。
- Code signing / release signing：`future`。
- Built-in vendor template library / header auto-detect：`future`。
- Advanced report branding / layout polish：`future`。
- Linux Quick Triage：`future`。
- External `cases_root` migration：`future`。

## 8. 测试策略

Backend unit tests cover:

- `key=value` smoke output parsing.
- pytest/frontend output aggregation and exit-code handling.
- unknown input never becomes pass.
- venv runtime causes embedded runtime check to become blocked.
- JSON/Markdown artifacts are written outside `cases/`.
- evidence files are copied and hashed.
- conclusion selection preserves fail > unknown > blocked > release candidate ordering.

Manual/final verification covers:

- Generate real checkpoint from current command outputs.
- Confirm `checkpoint.json` and `checkpoint.md` exist.
- Confirm status matrix references the generated checkpoint.
- Confirm embedded runtime remains blocked unless a real embedded runtime is present.

## 9. Claude Review Summary

Claude recommended Option A: P0 Release Evidence Checkpoint. The critical advice is to aggregate existing evidence instead of rebuilding verification logic, keep artifacts at project level, and never mark blocked or unverified work as pass. Codex agrees because current P0 functionality is already broadly verified, while the largest remaining plug-and-play gap is blocked by missing external embedded Python zip.
