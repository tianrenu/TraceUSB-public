# P1 Delta Release Checkpoint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a project-level P1 delta checkpoint that aggregates verified P1 import/mapping slices without claiming a new full release.

**Architecture:** Generate static JSON/Markdown evidence artifacts under `logs/release_checkpoints/<UTC>-p1-delta/` from the already verified command results and portable smoke keys. Update the status matrix to point to the checkpoint and run parse/hygiene checks.

**Tech Stack:** Markdown/JSON artifacts, PowerShell/Python verification, existing TraceUSB docs.

---

### Task 1: Create P1 Delta Checkpoint Artifacts

**Files:**
- Create: `logs/release_checkpoints/<UTC>-p1-delta/checkpoint.json`
- Create: `logs/release_checkpoints/<UTC>-p1-delta/checkpoint.md`

- [ ] **Step 1: Create JSON artifact**

Include:

- `schema_version = traceusb.p1_delta_checkpoint.v1`
- `conclusion = p1_delta_verified`
- four P1 slices
- verification results:
  - backend focused `104 passed, 1 warning`
  - backend full `451 passed, 1 warning`
  - frontend UI-state `60 passed`
  - frontend build pass
  - embedded runtime prepare pass with existing dependency warning
  - portable build pass
  - portable smoke pass
  - hygiene pass
- Header Assist smoke keys.

- [ ] **Step 2: Create Markdown artifact**

Summarize the JSON in human-readable form and state clearly:

`This is a P1 delta checkpoint, not a new full release package.`

---

### Task 2: Verify Artifacts

**Files:** no edits unless verification fails.

- [ ] **Step 1: JSON parse and conclusion check**

Run:

```powershell
python -c "import json, pathlib; p=pathlib.Path(r'<checkpoint.json>'); d=json.loads(p.read_text(encoding='utf-8')); assert d['conclusion']=='p1_delta_verified'; assert len(d['p1_slices'])==4; print('p1_delta_checkpoint_json_ok=True')"
```

- [ ] **Step 2: Hygiene check**

Run:

```powershell
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-SUGGEST-SMOKE
Get-ChildItem dist\TraceUSB-portable\config
netstat -ano | Select-String ':8765.*LISTENING'
```

Expected:

- case path is `False`;
- config only contains `local.env.example`;
- no listening port output.

---

### Task 3: Update Status Matrix

**Files:**
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Add P1 Delta Checkpoint reference**

Add checkpoint path, conclusion, and core verification results to the P1 section. Do not alter the P0 release-candidate conclusion.

- [ ] **Step 2: Final grep**

Run:

```powershell
rg -n "p1_delta_verified|Header Auto Detection|mapping_suggest_status" docs/design/22_P0_STATUS_MATRIX.md logs/release_checkpoints
```

Expected: checkpoint and matrix both reference the P1 delta evidence.
