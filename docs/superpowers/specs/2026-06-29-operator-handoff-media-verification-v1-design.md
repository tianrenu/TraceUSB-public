# Operator Handoff / Media Verification v1 Design

## 1. Purpose

TraceUSB P0 already has embedded runtime, relocation smoke, release checkpoint, and a distributable zip artifact. The remaining release-stage gap is operator handoff: a real responder needs a concise way to copy the release to a removable SSD, verify integrity, extract it, perform first-run validation from that media path, and preserve evidence of that validation.

This slice adds a handoff guide and a media verification script. It is release/operations hardening, not a new investigation feature.

## 2. External Review Summary

`strategic-claude-review` was run for next-slice selection after Release Distribution Artifact v1.

Claude recommended Option A: Operator Handoff / Real SSD First-Run Verification v1. Codex agrees because the project has already verified machine-level release gates, but not the human handoff path. This slice reduces real delivery risk without starting a new P1 feature line.

Review artifacts:

* `logs/claude_reviews/20260629-next-slice-after-release-distribution-request.md`
* `logs/claude_reviews/20260629-next-slice-after-release-distribution-review.md`

## 3. Goals

1. Provide an operator-facing handoff guide for release zip copy, SHA256 verification, extraction, first run, and troubleshooting.
2. Add a PowerShell script that verifies a release directory or extracted package from any media path without assuming a drive letter.
3. Verify the archive SHA256 against `release_manifest.json` and `.zip.sha256`.
4. Support optional extraction of the release zip into a fresh target directory.
5. Verify the extracted package contains `TraceUSB.exe`, embedded Python, `config/local.env.example`, and `manifests/package_manifest.sha256`.
6. Run package manifest verification using the package's own embedded Python.
7. Run a lightweight first-run backend check from the extracted package path:
   * start FastAPI with package embedded Python;
   * call `/api/health`;
   * call `/api/settings`;
   * confirm `traceusb_home_abs` and `cases_root_abs` match the extracted media path.
8. Write stable key/value evidence to stdout and optional output log.
9. Update packaging docs and P0 status matrix with the new handoff/media verification evidence.

## 4. Non-goals

* Do not add installer, MSI, updater, auto-copy workflow, or Tauri shell.
* Do not add code signing or release signing.
* Do not claim malicious tamper protection. SHA256 in P0 detects accidental corruption; code signing remains future.
* Do not claim true physical SSD validation when the verification is run on a local simulated media path.
* Do not add command restrictions, dangerous-command blocking, approval gates, or default redaction.
* Do not run the full portable smoke by default; this slice is a lightweight first-run validation.

## 5. Proposed Artifacts

### 5.1 `scripts/verify_release_on_media.ps1`

Parameters:

```powershell
param(
    [string]$ReleaseDir = "",
    [string]$ReleaseManifestPath = "",
    [string]$ArchivePath = "",
    [string]$ExtractRoot = "",
    [string]$PackageHome = "",
    [string]$OutputPath = "",
    [int]$TimeoutSeconds = 60,
    [switch]$Extract,
    [switch]$SkipBackendLaunch,
    [switch]$KeepExtracted
)
```

Behavior:

1. Resolve paths relative to the current directory unless absolute.
2. Locate `release_manifest.json` from `-ReleaseManifestPath` or `-ReleaseDir`.
3. Locate release zip from `-ArchivePath`, `release_manifest.release_name`, or `release_manifest.archive_path` if it exists on this machine.
4. Verify archive SHA256 matches `release_manifest.archive_sha256`.
5. Verify `.zip.sha256` exists and matches the same SHA256 when present.
6. If `-Extract` is passed, extract the zip to `-ExtractRoot/<release_name>/`.
7. If `-PackageHome` is passed, verify that existing extracted package instead of extracting.
8. Verify package structure and runtime:
   * `TraceUSB.exe`;
   * `runtime/python/python.exe`;
   * `runtime/python/TRACEUSB_RUNTIME_INFO.json` with `runtime_kind=embedded`;
   * `config/local.env.example`;
   * `manifests/package_manifest.sha256`.
9. Run `runtime/python/python.exe scripts/verify_package_manifest.py --home <package_home>`.
10. Unless `-SkipBackendLaunch` is passed, start backend from `<package_home>/backend` using embedded Python, wait for `GET /api/health`, call `GET /api/settings`, and stop the backend process.
11. Print stable evidence keys.
12. Remove extracted verification directory unless `-KeepExtracted` is passed.

Expected keys include:

```text
media_verify_status=pass
media_release_name=<release_name>
media_archive_sha256=<64 hex>
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_extract_performed=True|False
media_package_home=<absolute path>
media_traceusb_exe_exists=True
media_embedded_python_exists=True
media_runtime_kind=embedded
media_runtime_is_embedded=True
media_local_env_example_exists=True
media_package_manifest_verified=True
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True|False
```

Failure output should include:

```text
media_verify_status=fail
media_error=<clear error>
```

### 5.2 `docs/operator/TRACEUSB_RELEASE_HANDOFF.md`

Operator guide contents:

* Release artifact contents.
* Copy-to-SSD workflow.
* SHA256 verification workflow.
* Extraction workflow.
* First-run validation workflow using `scripts/verify_release_on_media.ps1`.
* Manual launch workflow with `TraceUSB.exe`.
* Expected signs of success.
* Troubleshooting:
  * unsigned executable / Windows SmartScreen;
  * antivirus quarantine;
  * read-only media;
  * occupied `127.0.0.1:8765`;
  * missing `MiniMax_API_KEY`;
  * normal vs administrator permissions;
  * drive letter changes.
* Verification boundary:
  * SHA256 detects accidental corruption but is not code signing;
  * simulated path/subst validation is not the same as physical cross-host SSD validation;
  * code signing remains future.

## 6. Testing Strategy

Follow TDD.

Contract tests in `backend/tests/test_launcher.py` should assert:

* `scripts/verify_release_on_media.ps1` exists and exposes expected parameters.
* It checks `release_manifest.json`, `.zip.sha256`, embedded runtime info, package manifest verification, health, settings, and cleanup evidence keys.
* It avoids hardcoded drive assumptions.
* It tolerates native stderr with zero exit using the same native command capture pattern as release scripts.
* `docs/operator/TRACEUSB_RELEASE_HANDOFF.md` exists and documents SHA256, SmartScreen, no fixed drive letter, no signing claim, and real SSD/manual boundary.

Manual/integration verification:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 `
  -ReleaseDir dist\releases\TraceUSB-P0-20260629T104235Z `
  -Extract `
  -ExtractRoot build\media-verification `
  -OutputPath logs\media-verification-20260629.txt
```

Expected:

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_cleanup_completed=True
```

## 7. Acceptance Criteria

1. Operator guide exists and is written in Chinese UI style with English security terms preserved.
2. Verification script works from arbitrary absolute paths and does not assume a fixed drive letter.
3. Verification script validates release archive SHA256 against manifest and sidecar.
4. Verification script extracts package when requested and verifies package structure.
5. Verification script uses embedded Python from the extracted package for manifest verification and backend first-run.
6. Verification script confirms `/api/health` and `/api/settings` from extracted path.
7. Verification script writes stable key/value evidence to stdout and optional output log.
8. Simulated media verification against the current release artifact passes.
9. Docs/status matrix record the new operator handoff/media verification evidence.
10. No real MiniMax API key is written to docs, logs, release metadata, or scripts.

## 8. Risks

* P0 SHA256 sidecar is not signing. The guide must not imply tamper-proof distribution.
* Physical SSD and cross-host validation cannot be fully automated in the repo. The guide must distinguish simulated media verification from true operator-run physical media verification.
* Unsigned `TraceUSB.exe` may trigger Windows SmartScreen. This is expected until future code signing.
* Backend first-run requires port `127.0.0.1:8765` to be free.
