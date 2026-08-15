# Release Distribution Artifact v1 Design

## 1. Purpose

TraceUSB P0 is a release candidate with embedded runtime, full portable smoke, and relocation smoke verified. The remaining release-hardening gap is distribution: the project has a runnable `dist/TraceUSB-portable/` directory, but it does not yet produce a deterministic handoff artifact that can be copied, checksummed, extracted, and smoked from a fresh location.

This slice creates the first P0 distributable artifact:

```text
dist/releases/<release_name>/
  TraceUSB-P0-<timestamp>.zip
  TraceUSB-P0-<timestamp>.zip.sha256
  release_manifest.json
  release_manifest.md
  release-extract-smoke.txt
```

It is a release-hardening validation slice, not a new product runtime feature.

## 2. External Review Summary

`strategic-claude-review` was run with project context, current checkpoint evidence, and candidate options. Claude supported Codex's Option B:

* build a zip artifact;
* write SHA256 and a compact release manifest JSON;
* extract the zip into a fresh directory;
* run existing relocation smoke against the extracted package;
* do not add code signing, installer, updater, or multi-version bundle infrastructure for P0.

Codex agrees. This is the smallest slice that proves the actual distributable can be unpacked and run, while avoiding productized release-process overbuild.

Review artifacts:

* `logs/claude_reviews/20260629-release-distribution-artifact-v1-request.md`
* `logs/claude_reviews/20260629-release-distribution-artifact-v1-review-safe.md`

## 3. Current Evidence

Latest authoritative release evidence:

* `logs/release_checkpoints/20260629T040614Z/checkpoint.json`
* `checkpoint_conclusion=release_candidate`
* `embedded_runtime_status=pass`
* `relocation_smoke=pass`
* Backend full tests: `398 passed, 1 warning`
* Frontend UI-state tests: `47 passed`
* Embedded portable smoke: pass
* Relocation smoke: pass with `relocation_mode=subst`

Known practical issue:

* Running portable smoke can leave Python `__pycache__/*.pyc` files under `dist/TraceUSB-portable/`.
* `scripts/verify_package_manifest.py` correctly reports these as unexpected.
* Release packaging must not zip those runtime transients.

## 4. Goals

1. Add a deterministic release packaging workflow for `dist/TraceUSB-portable`.
2. Build from a clean staging copy, not directly from a potentially smoke-mutated source directory.
3. Remove generated Python cache from staging before manifest verification.
4. Verify staging package manifest before archiving.
5. Produce zip, SHA256, JSON manifest, and Markdown manifest.
6. Extract the zip into a fresh release-smoke directory.
7. Run `scripts/smoke_relocation.ps1` against the extracted `TraceUSB-portable` directory.
8. Print stable key/value evidence for release checkpoint ingestion.
9. Extend release checkpoint with a `distribution_artifact` check.
10. Update packaging/status docs with the new release artifact workflow and latest result.

## 5. Non-goals

* Do not add command restrictions, dangerous-command blocking, approval gates, or default redaction.
* Do not create an installer, updater, auto-update channel, MSI, NSIS installer, or Tauri desktop bundle.
* Do not do code signing or release signing.
* Do not create a multi-version release management system.
* Do not include real `MiniMax_API_KEY`, `config/local.env`, `.env` files, tokens, passwords, or credential-bearing logs.
* Do not mutate `dist/TraceUSB-portable` while packaging, except reading it as source.
* Do not claim cross-host validation; this remains single-host extract-and-relocate smoke.

## 6. Proposed Artifacts

### 6.1 `scripts/package_release.ps1`

Windows PowerShell release wrapper.

Parameters:

```powershell
param(
    [string]$SourceHome = "dist\TraceUSB-portable",
    [string]$OutputRoot = "dist\releases",
    [string]$WorkRoot = "build\release-smoke",
    [string]$ReleaseName = "",
    [string]$CheckpointPath = "logs\release_checkpoints\20260629T040614Z\checkpoint.json",
    [string]$CaseId = "",
    [switch]$SkipExtractSmoke,
    [switch]$KeepWorkDir
)
```

Default `ReleaseName`:

```text
TraceUSB-P0-<UTC-yyyyMMddTHHmmssZ>
```

Responsibilities:

1. Resolve all paths relative to repo root unless absolute.
2. Refuse missing source package.
3. Create clean staging directory under `WorkRoot/<release_name>/staging/TraceUSB-portable`.
4. Copy source package into staging.
5. Remove generated Python cache from staging:
   * `__pycache__/`
   * `*.pyc`
   * `*.pyo`
6. Verify staging manifest with `python scripts\verify_package_manifest.py --home <staging_home>`.
7. Verify secret/package hygiene:
   * `config/local.env` absent;
   * only allowed config seed is `config/local.env.example`;
   * `dist/releases/` and release artifacts are not inside staging;
   * release archive does not include itself or previous releases.
8. Zip the staging `TraceUSB-portable` directory into `<OutputRoot>/<release_name>/<release_name>.zip`.
9. Write SHA256 sidecar:
   * `<release_name>.zip.sha256`
10. Write release manifest JSON and Markdown:
   * `release_manifest.json`
   * `release_manifest.md`
11. Extract the zip to `WorkRoot/<release_name>/extracted/`.
12. Verify the extracted root contains `TraceUSB-portable/TraceUSB.exe`, `runtime/python/python.exe`, `manifests/package_manifest.sha256`, and `config/local.env.example`.
13. Unless `-SkipExtractSmoke` is set, run:

```powershell
scripts\smoke_relocation.ps1 `
  -SourceHome <extracted>\TraceUSB-portable `
  -WorkRoot <WorkRoot>\<release_name>\relocation `
  -CaseId <CaseId> `
  -OutputPath <release_dir>\release-extract-smoke.txt
```

14. Print stable key/value evidence.
15. Clean staging/extracted/relocation work directories unless `-KeepWorkDir` is set.

### 6.2 Release manifest JSON

Minimum schema:

```json
{
  "schema_version": "traceusb.release_manifest.v1",
  "release_name": "TraceUSB-P0-20260629T041500Z",
  "created_at_utc": "2026-06-29T04:15:00Z",
  "source_home_abs": "D:\\Projects\\TraceUSB\\dist\\TraceUSB-portable",
  "archive_path": "D:\\Projects\\TraceUSB\\dist\\releases\\TraceUSB-P0-...\\TraceUSB-P0-....zip",
  "archive_sha256": "<64 hex>",
  "archive_size_bytes": 123,
  "staging_manifest_verified": true,
  "source_manifest_file_count": 4763,
  "archive_file_count": 4764,
  "checkpoint_path": "logs\\release_checkpoints\\20260629T040614Z\\checkpoint.json",
  "checkpoint_conclusion": "release_candidate",
  "checkpoint_sha256": "<64 hex>",
  "runtime_kind": "embedded",
  "runtime_is_embedded": true,
  "extract_smoke": {
    "enabled": true,
    "status": "pass",
    "output_path": "D:\\Projects\\TraceUSB\\dist\\releases\\...\\release-extract-smoke.txt"
  }
}
```

The manifest must not contain secret values or environment variable contents.

### 6.3 Release evidence keys

`scripts/package_release.ps1` should print at least:

```text
release_package_status=pass|fail
release_name=<name>
release_dir=<absolute path>
release_archive_path=<absolute path>
release_archive_exists=True
release_archive_sha256=<64 hex>
release_sha256_file_exists=True
release_manifest_json_exists=True
release_manifest_markdown_exists=True
release_staging_manifest_verified=True
release_archive_contains_traceusb_exe=True
release_archive_contains_embedded_python=True
release_archive_excludes_dist_releases=True
release_extract_smoke_status=pass|skipped|fail
release_extract_smoke_output=<absolute path>
release_cleanup_completed=True|False
```

When extract smoke runs, the `release-extract-smoke.txt` file should include relocation keys from `smoke_relocation.ps1`, especially:

```text
relocation_smoke_status=pass
relocation_runtime_kind=embedded
relocation_manifest_verified=True
relocation_source_path_residue_found=False
```

### 6.4 Release checkpoint integration

Extend `scripts/release_checkpoint.py`:

```text
--distribution-output <file>
--distribution-exit-code <code>
--distribution-manifest <file>
```

Add a `distribution_artifact` check:

* `pass` when exit code is `0`, required package keys are present, JSON manifest exists, archive SHA256 is valid, and extract smoke status is `pass`;
* `fail` when command exit code is non-zero or required keys explicitly fail;
* `unknown` when no distribution evidence is provided.

For historical checkpoints without distribution evidence, `distribution_artifact=unknown` is acceptable. New release-hardening checkpoints should pass distribution evidence.

## 7. Data Flow

```text
dist/TraceUSB-portable
  -> copy to build/release-smoke/<release>/staging/TraceUSB-portable
  -> remove Python cache/transients from staging
  -> verify package manifest on staging
  -> zip staging/TraceUSB-portable to dist/releases/<release>/<release>.zip
  -> write SHA256 + release_manifest.json + release_manifest.md
  -> extract zip to build/release-smoke/<release>/extracted/TraceUSB-portable
  -> smoke_relocation.ps1 -SourceHome <extracted TraceUSB-portable>
  -> release-extract-smoke.txt
  -> release_checkpoint.py distribution_artifact check
  -> docs/design/22_P0_STATUS_MATRIX.md
```

## 8. Testing Strategy

Follow TDD.

Backend tests should cover behavior without requiring a full package:

* `test_package_release_script_documents_archive_manifest_and_extract_smoke`
* `test_package_release_script_cleans_python_cache_in_staging`
* `test_release_checkpoint_accepts_distribution_artifact_output`
* `test_release_checkpoint_marks_distribution_unknown_when_missing`
* `test_release_checkpoint_fails_failed_distribution_artifact`
* `test_build_checks_include_distribution_artifact_when_output_provided`

Manual/integration verification:

```powershell
scripts\package_release.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CheckpointPath logs\release_checkpoints\20260629T040614Z\checkpoint.json `
  *> logs\release-package-20260629.txt
```

Then:

```powershell
python scripts\release_checkpoint.py `
  --home dist\TraceUSB-portable `
  --backend-pytest-output logs\release_checkpoints\latest-inputs\backend-pytest.txt `
  --backend-pytest-exit-code 0 `
  --frontend-ui-output logs\release_checkpoints\latest-inputs\frontend-ui.txt `
  --frontend-ui-exit-code 0 `
  --frontend-build-output logs\release_checkpoints\latest-inputs\frontend-build.txt `
  --frontend-build-exit-code 0 `
  --build-portable-output logs\build-portable-embedded-20260629.txt `
  --build-portable-exit-code 0 `
  --smoke-output logs\portable-smoke-embedded-20260629.txt `
  --smoke-exit-code 0 `
  --relocation-smoke-output logs\relocation-smoke-20260629.txt `
  --relocation-smoke-exit-code 0 `
  --distribution-output logs\release-package-20260629.txt `
  --distribution-exit-code 0 `
  --distribution-manifest dist\releases\<release>\release_manifest.json `
  --smoke-case-id CASE-20260629-EMBEDDED-SMOKE
```

## 9. Acceptance Criteria

1. `scripts/package_release.ps1` exists.
2. It creates a release directory under `dist/releases/<release_name>/`.
3. It creates a zip artifact containing a top-level `TraceUSB-portable/` directory.
4. It writes a SHA256 sidecar and JSON/Markdown release manifests.
5. It builds from staging and does not mutate the source package.
6. Staging manifest verification passes before archiving.
7. Archive inspection confirms `TraceUSB.exe`, embedded `runtime/python/python.exe`, `manifests/package_manifest.sha256`, and `config/local.env.example` are present.
8. Archive inspection confirms `dist/releases/` is not recursively included.
9. Extract-and-smoke runs against the extracted package and passes relocation smoke.
10. `scripts/release_checkpoint.py` records `distribution_artifact=pass` when release package evidence is provided.
11. Docs/status matrix record the latest release package result.
12. Secret scan finds no real MiniMax key in release docs, scripts, logs, checkpoint evidence, or package metadata.

## 10. Risks

* `dist/TraceUSB-portable` may be dirty after previous smoke runs. Mitigation: package from staging and clean Python cache in staging.
* `Compress-Archive` can fail on long paths or large packages. Current package is about 168 MB, so this is acceptable for P0; failures must be explicit.
* Extract smoke is slow because it runs full relocation smoke again. This is intentional release evidence.
* Release archive could accidentally include previous `dist/releases` outputs if output root is placed inside source. Mitigation: staging copy only includes source package contents, and archive inspection rejects `dist/releases`.
* Single-host extraction and `subst` relocation are not true cross-host validation. Status wording must remain "extract-and-relocate smoke verified", not "cross-host verified".

## 11. Out of Scope Follow-up

After Release Distribution Artifact v1 passes, next candidates are:

* a lightweight operator handoff guide for copying the zip to a real SSD and first-run verification;
* optional release signing/code signing design;
* richer built-in vendor templates and mapping wizard;
* additional complex synthetic scenarios beyond trace-002.
