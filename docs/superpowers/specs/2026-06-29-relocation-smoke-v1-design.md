# Relocation Smoke v1 Design

## 1. Purpose

TraceUSB P0 is currently a `release_candidate` with embedded Python runtime verified in-place under `dist/TraceUSB-portable`.

This slice verifies the core portability promise: a prepared portable package can be copied to a different absolute location, preferably exposed through a different drive letter, and still run as an embedded-runtime package while resolving `TRACEUSB_HOME`, `cases/`, Evidence paths, Command artifact paths, and relative-path recovery from the relocated root.

This is a release-hardening validation slice, not a new product capability.

## 2. Current Evidence

Latest authoritative release evidence:

* `logs/release_checkpoints/20260628T163524Z/checkpoint.json`
* `checkpoint_conclusion=release_candidate`
* `embedded_runtime_status=pass`
* Backend full tests: `387 passed, 1 warning`
* Frontend UI-state tests: `47 passed`
* Embedded portable build: pass
* Embedded portable smoke: pass with `--require-embedded-runtime`
* Package manifest and portable hygiene: pass

The remaining unverified release assumption is relocation: the package has not yet been smoked after copying to a second absolute path or simulated drive letter.

## 3. Goals

1. Add a deterministic relocation smoke workflow for `dist/TraceUSB-portable`.
2. Prefer Windows `subst` to expose the relocated copy through a temporary drive letter.
3. Fall back to a clearly different absolute temporary directory if `subst` cannot be used.
4. Run existing `scripts/smoke_portable.py --require-embedded-runtime` against the relocated home.
5. Verify the relocated smoke proves:
   * runtime classification remains `runtime_kind=embedded`;
   * `TRACEUSB_HOME` and `cases_root` point to the relocated home;
   * package manifest verification passes before runtime mutation;
   * command stdout/stderr/evidence absolute paths exist under the relocated `cases/`;
   * command stdout/stderr/evidence relative paths remain under `cases/<case_id>/...`;
   * active case runtime settings are created under relocated `config/`;
   * no generated output path for the relocated smoke case contains the source package root.
6. Record relocation smoke evidence in release checkpoint output.
7. Update packaging/status documentation with the relocation validation workflow and latest result.

## 4. Non-goals

* Do not create a distributable release archive. That is the next slice after relocation is verified.
* Do not add command restrictions, approval gates, dangerous-command blocking, or default redaction.
* Do not change runtime path semantics unless relocation smoke exposes a real bug.
* Do not attempt true cross-host validation in this automated slice. Single-host relocation is the strongest automated check available in the current environment.
* Do not put secrets, API keys, `.env` contents, or real credentials into smoke output, release evidence, docs, or package files.

## 5. Proposed Artifacts

### 5.1 `scripts/smoke_relocation.ps1`

A Windows PowerShell wrapper that:

1. Accepts:
   * `-SourceHome`, default `dist\TraceUSB-portable`
   * `-WorkRoot`, default `build\relocation-smoke`
   * `-CaseId`, default `CASE-<date>-RELOCATION-SMOKE`
   * `-PreferredDriveLetter`, default an unused high letter such as `R:`
   * `-OutputPath`, optional log file path
   * `-KeepRelocatedCopy`, optional debugging switch
2. Resolves absolute source home and work root.
3. Creates a clean relocated copy under `WorkRoot\TraceUSB-portable-relocated`.
4. Attempts `subst <drive> <relocated-copy>` if the preferred drive is free.
5. Uses the subst drive root as `relocated_home` when available; otherwise uses the relocated copy path directly.
6. Runs:

```powershell
python scripts\smoke_portable.py `
  --home <relocated_home> `
  --require-embedded-runtime `
  --keep-case `
  --case-id <CaseId>
```

7. Parses smoke key/value output.
8. Fails if required relocation assertions do not hold.
9. Scans the relocated smoke case artifacts for source-home residue before cleanup.
10. Removes the relocated smoke case, subst drive, and relocated copy unless `-KeepRelocatedCopy` is set.
11. Prints stable key/value evidence suitable for release checkpoint ingestion.

### 5.2 Relocation evidence keys

The relocation wrapper should print at least:

```text
relocation_smoke_status=pass|fail
relocation_mode=subst|directory
relocation_source_home=<absolute source path>
relocation_home=<absolute relocated path or subst drive root>
relocation_case_id=<case id>
relocation_runtime_kind=embedded
relocation_runtime_is_embedded=True
relocation_manifest_verified=True
relocation_settings_home_matches=True
relocation_settings_cases_root_matches=True
relocation_command_abs_paths_exist=True
relocation_command_abs_paths_under_relocated_home=True
relocation_command_rel_paths_under_cases=True
relocation_source_path_residue_found=False
relocation_cleanup_completed=True|False
```

The wrapper must not print API keys, `.env` contents, bearer tokens, passwords, or raw credential-bearing environment variables.

### 5.3 Release checkpoint integration

Extend `scripts/release_checkpoint.py` to accept optional relocation evidence:

```text
--relocation-smoke-output <file>
--relocation-smoke-exit-code <code>
```

Add a `relocation_smoke` check:

* `pass` when exit code is `0` and required keys prove relocation smoke passed.
* `fail` when exit code is non-zero.
* `unknown` when no relocation smoke evidence is provided.

For P0 release hardening, the latest status matrix should only claim relocation verified when this check is `pass`.

## 6. Relocation Assertions

The wrapper is responsible for relocation-specific assertions that existing `smoke_portable.py` does not know about:

1. `settings_traceusb_home` from smoke output equals relocated home.
2. `settings_cases_root` equals `<relocated_home>\cases`.
3. `runtime_python` is under relocated home.
4. `command_stdout_rel_path`, `command_stderr_rel_path`, and `command_evidence_rel_path` are relative paths under `cases/<case_id>/...`.
5. `command_abs_paths_exist=True`.
6. Every command absolute path printed by smoke is under relocated home, not under source home.
7. Run the internal `smoke_portable.py` call with `--keep-case`, then scan generated relocated smoke case text artifacts for the source home string. Any source-home residue in generated case artifacts is a failure.
8. Remove the relocated smoke case after residue scanning unless `-KeepRelocatedCopy` is set for debugging.

## 7. Data Flow

```text
dist/TraceUSB-portable
  -> copy to build/relocation-smoke/TraceUSB-portable-relocated
  -> optional subst drive, e.g. R:\
  -> smoke_portable.py --home R:\ --require-embedded-runtime --keep-case
  -> key/value output
  -> relocation wrapper assertions
  -> relocation smoke log
  -> release_checkpoint.py relocation_smoke check
  -> docs/design/22_P0_STATUS_MATRIX.md
```

## 8. Testing Strategy

Follow TDD for implementation.

Backend pytest should cover script and checkpoint behavior without requiring a full portable package:

* `test_smoke_relocation_script_documents_subst_and_fallback`
* `test_smoke_relocation_script_checks_source_path_residue`
* `test_release_checkpoint_accepts_relocation_smoke_output`
* `test_release_checkpoint_marks_relocation_unknown_when_missing`
* `test_release_checkpoint_fails_failed_relocation_smoke`

Manual or integration verification after implementation:

```powershell
scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-<date>-RELOCATION-SMOKE `
  *> logs\relocation-smoke-<date>.txt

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
  --relocation-smoke-output logs\relocation-smoke-<date>.txt `
  --relocation-smoke-exit-code 0 `
  --smoke-case-id CASE-20260629-EMBEDDED-SMOKE
```

## 9. Acceptance Criteria

1. `scripts/smoke_relocation.ps1` exists and can relocate an embedded portable package.
2. Relocation smoke uses `subst` when an unused drive letter is available, otherwise uses directory fallback and reports the fallback mode.
3. Relocation smoke runs `smoke_portable.py --require-embedded-runtime` against the relocated home.
4. Relocation smoke fails on non-embedded runtime, manifest failure, settings home mismatch, command absolute path outside relocated home, command relative path outside `cases/`, or source-home residue in generated case artifacts.
5. Relocation smoke cleans up temporary subst drive and relocated copy by default.
6. Release checkpoint includes a relocation smoke check when relocation evidence is provided.
7. `docs/design/21_PORTABLE_PACKAGING.md` documents the relocation smoke command.
8. `docs/design/22_P0_STATUS_MATRIX.md` records the latest relocation smoke result after verification.

## 10. Risks

* `subst` may be unavailable or the preferred drive letter may already be in use. The script must select an unused drive letter or fall back cleanly to directory mode.
* Existing `smoke_portable.py` removes the smoke case by default. The relocation wrapper must pass `--keep-case`, inspect generated case artifacts, then clean up itself.
* Some historical database fields intentionally store original absolute paths for audit. This slice should fail only when newly generated relocated artifacts point to the source package root; it should not rewrite the product's absolute-path audit model.
* Single-host relocation is not equivalent to real cross-host testing. The status matrix should call it "relocation smoke verified", not "cross-host verified".

## 11. Out of Scope Follow-up

After Relocation Smoke v1 passes, the next recommended slice is Release Distribution Artifact v1:

* create a distributable archive;
* generate release notes and package checksums;
* extract archive into a fresh location;
* run embedded relocation smoke against the extracted package.
