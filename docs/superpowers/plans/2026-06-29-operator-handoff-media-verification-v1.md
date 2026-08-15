# Operator Handoff / Media Verification v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a lightweight operator handoff guide and media verification script that prove a TraceUSB release zip can be copied, verified, extracted, and first-run from an arbitrary media path.

**Architecture:** Create a PowerShell release-media verifier that reads `release_manifest.json`, validates the release zip and sidecar SHA256, optionally extracts the package, verifies package manifest with embedded Python, starts FastAPI from the extracted package path, checks `/api/health` and `/api/settings`, and emits stable key/value evidence. Add an operator guide that explains real SSD handoff steps and honest verification boundaries.

**Tech Stack:** Windows PowerShell 5.1, existing embedded Python runtime, existing FastAPI backend, existing `scripts/verify_package_manifest.py`, pytest text-contract tests.

---

## File Structure

Create:

- `scripts/verify_release_on_media.ps1`
  - Verifies release archive, optional extraction, package manifest, embedded runtime, health/settings first-run, output log, and cleanup.
- `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`
  - Operator-facing guide for copying release zip to removable SSD, SHA256 verification, extraction, first-run validation, troubleshooting, and verification boundaries.

Modify:

- `backend/tests/test_launcher.py`
  - Adds text-level script and guide contract tests.
- `docs/design/21_PORTABLE_PACKAGING.md`
  - Documents media verification command and evidence keys.
- `docs/design/22_P0_STATUS_MATRIX.md`
  - Records latest media verification evidence.

Generated during verification:

- `logs/media-verification-20260629.txt`

---

### Task 1: Add Failing Tests for Media Verification Script Contract

**Files:**

- Modify: `backend/tests/test_launcher.py`
- Future create target: `scripts/verify_release_on_media.ps1`

- [ ] **Step 1: Add script contract tests**

Append tests asserting that `scripts/verify_release_on_media.ps1` contains:

```python
def test_verify_release_on_media_script_contract():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "$ReleaseDir" in script
    assert "$ReleaseManifestPath" in script
    assert "$ArchivePath" in script
    assert "$ExtractRoot" in script
    assert "$PackageHome" in script
    assert "$OutputPath" in script
    assert "[switch]$Extract" in script
    assert "[switch]$SkipBackendLaunch" in script
    assert "release_manifest.json" in script
    assert ".zip.sha256" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "verify_package_manifest.py" in script
    assert "/api/health" in script
    assert "/api/settings" in script
    assert "media_verify_status=pass" in script
    assert "media_archive_sha256_matches_manifest=True" in script
    assert "media_package_manifest_verified=True" in script
    assert "media_settings_home_matches=True" in script
    assert "media_cleanup_completed" in script
```

- [ ] **Step 2: Add no fixed-drive and native capture tests**

Append:

```python
def test_verify_release_on_media_script_avoids_fixed_drive_assumptions():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "Resolve-RepoPath" in script
    assert "Resolve-FullPath" in script
    assert "Assert-PathUnder" in script
    assert "D:\\\\" not in script
    assert "E:\\\\" not in script
    assert "TraceUSB-P0-20260629T104235Z" not in script


def test_verify_release_on_media_script_uses_native_capture_without_native_command_error():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "Invoke-NativeCapture" in script
    assert '$ErrorActionPreference = "Continue"' in script
    assert "NativeCommandError" not in script
```

- [ ] **Step 3: Run tests and confirm RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_verify_release_on_media_script_contract tests/test_launcher.py::test_verify_release_on_media_script_avoids_fixed_drive_assumptions tests/test_launcher.py::test_verify_release_on_media_script_uses_native_capture_without_native_command_error -q
$exit=$LASTEXITCODE
Pop-Location
exit $exit
```

Expected: fail with `FileNotFoundError` for `scripts/verify_release_on_media.ps1`.

---

### Task 2: Add Failing Tests for Operator Handoff Guide

**Files:**

- Modify: `backend/tests/test_launcher.py`
- Future create target: `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`

- [ ] **Step 1: Add guide contract test**

Append:

```python
def test_operator_release_handoff_guide_documents_media_verification_boundaries():
    guide = (ROOT / "docs" / "operator" / "TRACEUSB_RELEASE_HANDOFF.md").read_text(encoding="utf-8")

    assert "verify_release_on_media.ps1" in guide
    assert "SHA256" in guide
    assert "release_manifest.json" in guide
    assert "TraceUSB.exe" in guide
    assert "Windows SmartScreen" in guide
    assert "127.0.0.1:8765" in guide
    assert "不假设盘符" in guide
    assert "不是 code signing" in guide
    assert "真实 SSD" in guide
    assert "MiniMax_API_KEY" in guide
    assert "local.env.example" in guide
```

- [ ] **Step 2: Run test and confirm RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_operator_release_handoff_guide_documents_media_verification_boundaries -q
$exit=$LASTEXITCODE
Pop-Location
exit $exit
```

Expected: fail with `FileNotFoundError` for the guide.

---

### Task 3: Implement `scripts/verify_release_on_media.ps1`

**Files:**

- Create: `scripts/verify_release_on_media.ps1`
- Test: `backend/tests/test_launcher.py`

- [ ] **Step 1: Create script**

Implement with these responsibilities:

- path resolution helpers;
- safe cleanup helpers;
- JSON no-secret reading;
- SHA256 calculation;
- native command capture;
- archive resolution from release manifest and media-local release dir;
- optional extraction;
- package structure checks;
- runtime info check;
- package manifest verification with embedded Python;
- backend first-run check via embedded Python and `Invoke-WebRequest`;
- stable key/value evidence output;
- optional output log.

- [ ] **Step 2: Run script contract tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_verify_release_on_media_script_contract tests/test_launcher.py::test_verify_release_on_media_script_avoids_fixed_drive_assumptions tests/test_launcher.py::test_verify_release_on_media_script_uses_native_capture_without_native_command_error -q
$exit=$LASTEXITCODE
Pop-Location
exit $exit
```

Expected: pass.

---

### Task 4: Implement Operator Guide

**Files:**

- Create: `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`
- Test: `backend/tests/test_launcher.py`

- [ ] **Step 1: Create guide**

Write the guide with sections:

- release contents;
- copy to real SSD;
- verify SHA256;
- extract;
- run `verify_release_on_media.ps1`;
- launch `TraceUSB.exe`;
- success checklist;
- troubleshooting;
- verification boundaries.

- [ ] **Step 2: Run guide contract test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_operator_release_handoff_guide_documents_media_verification_boundaries -q
$exit=$LASTEXITCODE
Pop-Location
exit $exit
```

Expected: pass.

---

### Task 5: Simulated Media Verification

**Files:**

- Generate: `logs/media-verification-20260629.txt`

- [ ] **Step 1: Run verification against current release dir**

Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 `
  -ReleaseDir dist\releases\TraceUSB-P0-20260629T104235Z `
  -Extract `
  -ExtractRoot build\media-verification `
  -OutputPath logs\media-verification-20260629.txt
$exit=$LASTEXITCODE
Get-Content logs\media-verification-20260629.txt -Tail 80
exit $exit
```

Expected keys:

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_runtime_is_embedded=True
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

---

### Task 6: Update Docs and Status Matrix

**Files:**

- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update packaging docs**

Add section `5.4 Operator Handoff / Media Verification` after release distribution artifact, with the command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 `
  -ReleaseDir dist\releases\TraceUSB-P0-20260629T104235Z `
  -Extract `
  -ExtractRoot build\media-verification `
  -OutputPath logs\media-verification-20260629.txt
```

- [ ] **Step 2: Update status matrix**

Add latest media verification evidence and a capability row:

```markdown
| Operator Handoff / Media Verification | `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`, `scripts/verify_release_on_media.ps1`, `logs/media-verification-20260629.txt` | `backend/tests/test_launcher.py`, simulated media verification evidence | `media_verify_status=pass`, `media_health_status=200`, `media_settings_home_matches=True` | verified |
```

---

### Task 7: Final Verification

**Files:**

- Test only.

- [ ] **Step 1: Run focused tests**

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_release_checkpoint.py -q
$exit=$LASTEXITCODE
Pop-Location
exit $exit
```

- [ ] **Step 2: Run secret scan**

```powershell
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs\media-verification-20260629.txt docs\operator docs\design scripts backend config packaging launcher dist\releases --glob "!frontend/node_modules/**" --glob "!build/**"
```

Expected: only fake test values, no real key.

- [ ] **Step 3: Check cleanup**

```powershell
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
Test-Path build\media-verification
```

Expected: no listening output, and `False` unless `-KeepExtracted` was used.

---

## Self-Review

Spec coverage: tasks cover script, operator guide, simulated verification, docs, status matrix, and final verification.

Placeholder scan: no TBD/TODO placeholders.

Scope check: one release/operations hardening slice; no installer, signing, updater, or new product feature line.
