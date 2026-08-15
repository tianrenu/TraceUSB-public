# Build Portable Native Stderr Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `scripts/build_portable.ps1 -Clean` reproducible under release-checkpoint output capture by treating native command exit code, not stderr text, as the failure signal.

**Architecture:** Keep the existing build script structure. Harden only `Invoke-CheckedCommand` by temporarily relaxing `$ErrorActionPreference` around native command invocation, restoring it immediately, and preserving `$LASTEXITCODE` checks.

**Tech Stack:** PowerShell, pytest harness tests, existing portable build and smoke scripts.

---

## Files

- Modify: `backend/tests/test_launcher.py`
  - Add harness tests for `Invoke-CheckedCommand`.
- Modify: `scripts/build_portable.ps1`
  - Harden native command invocation.
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
  - Clarify release checkpoint can capture `build_portable.ps1 -Clean` output.
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
  - Update checkpoint snapshot after rebuild.
- Generate: `logs/release_checkpoints/<timestamp>/checkpoint.json`
- Generate: `logs/release_checkpoints/<timestamp>/checkpoint.md`

## Task 1: Failing Harness Tests

- [ ] Add a pytest helper that extracts `Invoke-CheckedCommand` from `scripts/build_portable.ps1` into a temporary `.ps1` harness.
- [ ] Test `stderr + exit 0` is accepted.
- [ ] Test `stderr + exit 7` still fails with `exit code 7`.
- [ ] Run `python -m pytest tests/test_launcher.py -q` and verify RED on the `stderr + exit 0` case.

## Task 2: Harden Invoke-CheckedCommand

- [ ] In `Invoke-CheckedCommand`, save current `$ErrorActionPreference`.
- [ ] Set `$ErrorActionPreference = "Continue"` only for the native command call.
- [ ] Reset `$global:LASTEXITCODE = $null` immediately before invocation.
- [ ] Capture `$LASTEXITCODE` after invocation.
- [ ] Restore `$ErrorActionPreference` in `finally`.
- [ ] Throw when no exit code is produced by a failed invocation.
- [ ] Throw when exit code is nonzero.
- [ ] Run `python -m pytest tests/test_launcher.py -q` and verify GREEN.

## Task 3: Real Build Reproduction

- [ ] Run `scripts\build_portable.ps1 -Clean *> logs\release_checkpoints\latest-inputs\build-portable.txt`.
- [ ] Verify exit code `0`.
- [ ] Verify build log still contains stderr warning/info text.
- [ ] Run portable smoke with a fresh case ID.
- [ ] Regenerate release checkpoint with the latest test/build/smoke evidence.

## Task 4: Docs And Final Verification

- [ ] Update `docs/design/21_PORTABLE_PACKAGING.md` and `docs/design/22_P0_STATUS_MATRIX.md`.
- [ ] Run targeted tests: `tests/test_launcher.py`, `tests/test_release_checkpoint.py`, package/smoke helper tests.
- [ ] Run `python -m py_compile scripts\release_checkpoint.py scripts\smoke_portable.py scripts\verify_package_manifest.py`.
- [ ] Run hygiene and secret-boundary checks.

## Non-Git Workspace Note

This workspace is not a Git repository. Replace commit steps with final changed-file summary and fresh verification evidence.
