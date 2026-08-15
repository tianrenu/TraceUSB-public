# P1 Delta Release Checkpoint Design

## 1. 背景

TraceUSB P0 已有 release-candidate checkpoint。P0 之后，P1 已连续完成四个 import / mapping 增量切片：

1. Built-in Generic Mapping Templates v1
2. Browser File Upload Import v1
3. ZIP Bundle Import v1
4. Header Auto Detection / Mapping Preview Assist v1

这些切片已有测试、portable build、portable smoke 和状态矩阵记录，但尚未形成单一的 P1 delta checkpoint。用户计划在北京时间 04:00 前关机，因此当前目标是生成干净、可交接、诚实的 P1 delta evidence artifact。

## 2. 目标

1. 生成项目级 P1 delta checkpoint artifact，不写入任何 case 目录。
2. 聚合 P1 四个切片的能力边界、验证命令、验证结果和关键 smoke keys。
3. 结论使用 `p1_delta_verified`，不声明新的 full product release。
4. 记录 remaining gaps，区分已完成 P1 增量和 future work。
5. 更新 `docs/design/22_P0_STATUS_MATRIX.md`，让后续会话可以从该 checkpoint 接续。

## 3. 非目标

本切片不做：

* 新产品功能。
* 新 release distribution zip。
* code signing。
* relocation / media verification 重跑。
* 修改 P0 release checkpoint 结论。
* 修改 Initial Full-Access Prototype 边界。

## 4. Artifact 设计

输出目录：

`logs/release_checkpoints/<UTC>-p1-delta/`

文件：

* `checkpoint.json`
* `checkpoint.md`

JSON 字段：

* `schema_version = traceusb.p1_delta_checkpoint.v1`
* `generated_at_utc`
* `project_root_abs`
* `portable_home_abs`
* `conclusion = p1_delta_verified`
* `basis = P0 release-candidate remains baseline; this checkpoint covers P1 delta slices only`
* `p1_slices`
* `verification`
* `portable_smoke_keys`
* `hygiene`
* `remaining_gaps`
* `artifact_hashes`
* `reproduction_commands`

Markdown 结构：

* Summary
* P1 Delta Slices
* Verification Evidence
* Portable Smoke Keys
* Hygiene
* Remaining Gaps
* Reproduction Commands

## 5. 验收标准

1. `checkpoint.json` 可被 Python `json.load` 解析。
2. `checkpoint.json.conclusion == p1_delta_verified`。
3. `checkpoint.json` 包含四个 P1 slices。
4. `checkpoint.json` 包含 Header Assist smoke keys。
5. `checkpoint.md` 明确说明不是新 full release。
6. Artifact 位于 `logs/release_checkpoints/` 下，不在 `cases/` 下。
7. 最终 hygiene 仍满足：
   * `dist/TraceUSB-portable/cases/CASE-20260630-SUGGEST-SMOKE` 不存在。
   * `dist/TraceUSB-portable/config` 仅包含 `local.env.example`。
   * `8765` 无 `LISTENING`。

## 6. Strategic Review Summary

Claude external review recommended P1 Delta Release Checkpoint as the next step after Header Assist because the user intends to shut down before 04:00 and another feature would risk an unfinished state. Codex agrees. This checkpoint is a stop-point artifact, not a new product release.
