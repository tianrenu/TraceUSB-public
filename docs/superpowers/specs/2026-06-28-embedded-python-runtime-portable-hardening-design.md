# Embedded Python Runtime Portable Hardening Design

## 1. Decision Summary

After Evidence Search Workbench, the next slice should be **Embedded Python Runtime / Portable Packaging Hardening**.

Rationale:

* TraceUSB's first product promise is portable USB / mobile SSD operation.
* Current P0 analysis loop is strong: Scenario Import, NAT Trace, AI Recommendations, AI Direct Command, Quick Triage, Persistence Analysis, Triage Correlation, Traceability, Timeline, Final Report Draft, Audit Export, Case Read APIs, and Evidence Search are verified.
* The remaining highest-risk gap is deployment: current portable smoke can use `runtime/python/Scripts/python.exe`, which is a local venv runtime suitable for development smoke, but not proof that TraceUSB can run on a Windows 10 / 11 host without Python installed.
* Strengthening packaging now protects every already-built analysis feature. More analysis features should follow after this runtime foundation is verified.

Claude external review recommended the same priority: **C > B > A > D > E**, where C is Embedded Python Runtime / Portable Packaging Hardening, B is EVTX event-level parsing, and A is Word / PDF report export.

## 2. Goals

This slice makes the portable package closer to true plug-and-play:

1. Prepare a Windows embedded / portable Python runtime under `runtime/python/`.
2. Make the runtime preparation workflow deterministic and repo-controlled.
3. Verify that smoke can run using package-local `runtime/python/python.exe`, not the developer machine Python or a local venv runtime.
4. Verify `package_manifest.sha256` before runtime smoke mutates package state.
5. Preserve current `TRACEUSB_HOME` drive-letter independence and command execution behavior.
6. Document a realistic offline target-host workflow: no target-host internet, no target-host admin install, no PATH / registry changes.

## 3. Non-Goals

This slice explicitly does not:

* Add command whitelist, dangerous command blocker, approval gate, or default redaction.
* Add MSI / installer / service installation.
* Add code signing or release signing.
* Commit embedded Python binary artifacts into the source tree.
* Require target-host internet access.
* Require target-host administrator privileges.
* Implement EVTX parsing, Word / PDF export, multi-vendor field mapping, external `cases_root`, or productization safety controls.
* Guarantee every third-party package will work on every Windows build; P0 targets Windows 10 / Windows 11 x64.

## 4. Current Implementation Baseline

Existing behavior:

* `scripts/build_portable.ps1` accepts `-RuntimePythonSource` and copies it to `dist/TraceUSB-portable/runtime/python`.
* If no runtime source is provided, the script may create a venv runtime under `runtime/python`.
* `launcher/traceusb_launcher.py` searches:
  1. `TRACEUSB_PYTHON`
  2. `runtime/python/python.exe`
  3. `runtime/python/Scripts/python.exe`
  4. `python/python.exe`
  5. `.venv/Scripts/python.exe`
* `scripts/smoke_portable.py` detects a runtime and sets `TRACEUSB_PYTHON`.
* `scripts/build_portable.ps1` writes `manifests/package_manifest.sha256`.

Current gap:

* There is no repo-controlled workflow to prepare `runtime/python/python.exe` from a Windows embeddable runtime.
* Smoke prints `runtime_python=...`, but does not classify whether it is embedded, venv, external, or current interpreter.
* Smoke does not fail when it accidentally uses a venv runtime for a release-hardening run.
* There is no manifest verifier used by smoke.

## 5. Proposed Design

### 5.1 Runtime Preparation

Add a Windows-first script:

* `scripts/prepare_embedded_runtime.ps1`

Inputs:

* `-EmbeddedZipPath`: path to an already downloaded official Windows embeddable Python zip.
* `-OutputDir`: prepared runtime output directory, default `build/embedded-python-runtime/python`.
* `-RequirementsPath`: default `packaging/requirements-runtime.txt`.
* `-Wheelhouse`: optional offline wheel directory.
* `-PythonExe`: build-host Python, default `python`.
* `-Clean`: remove existing output before preparing.

Behavior:

1. Extract the embedded zip into `OutputDir`.
2. Find exactly one `python*._pth`.
3. Enable `import site` in that `._pth`.
4. Ensure `Lib/site-packages` exists and is referenced.
5. Install runtime dependencies into `OutputDir/Lib/site-packages`.
6. Prefer offline wheels when `-Wheelhouse` is supplied.
7. Otherwise use build-host pip to install packages into the target directory.
8. Run import smoke using `OutputDir/python.exe`:
   * `import fastapi`
   * `import uvicorn`
   * `import sqlmodel`
   * `import pydantic`
   * `import dotenv`
   * `import httpx`
   * `import pandas`
9. Write `TRACEUSB_RUNTIME_INFO.json` under `OutputDir`.

`TRACEUSB_RUNTIME_INFO.json` fields:

```json
{
  "runtime_kind": "embedded",
  "python_executable": "python.exe",
  "prepared_at_utc": "ISO-8601",
  "requirements_file": "packaging/requirements-runtime.txt",
  "dependency_install_mode": "wheelhouse|pip",
  "target_platform": "win_amd64",
  "notes": "No secrets. No API keys."
}
```

The script must not write secrets and must not read `.env` files.

### 5.2 Runtime Classification

Add reusable runtime classification logic to `scripts/smoke_portable.py` or a small helper module:

Runtime kinds:

* `embedded`: `runtime/python/python.exe` exists and `TRACEUSB_RUNTIME_INFO.json` says `runtime_kind=embedded`.
* `portable_python`: `runtime/python/python.exe` exists without runtime info.
* `venv`: `runtime/python/Scripts/python.exe`.
* `external`: `--python` points outside `TRACEUSB_HOME`.
* `current_python`: no runtime found and smoke uses the current interpreter.

Smoke should print:

```text
runtime_python=<absolute path or current_python>
runtime_kind=embedded|portable_python|venv|external|current_python
runtime_python_under_home=True|False
runtime_is_embedded=True|False
```

### 5.3 Manifest Verification

Add:

* `scripts/verify_package_manifest.py`

Behavior:

1. Read `manifests/package_manifest.sha256`.
2. Verify every listed file exists and has the expected SHA256.
3. Ignore the manifest file itself.
4. Fail on missing or hash-mismatched listed files.
5. By default, allow extra runtime-generated files only when they are under:
   * `cases/`
   * `logs/`
   * `audit/`
   * `exports/`
   * `config/runtime_settings.json`
6. Support `--strict-extra-files` for release verification, where unexpected extras fail.
7. Print a machine-readable summary:

```text
manifest_verified=True
manifest_file_count=<n>
manifest_missing_count=0
manifest_mismatch_count=0
manifest_unexpected_count=<n>
```

Smoke should call the verifier before launching the backend and before it mutates case/config state.

### 5.4 Build Script Hardening

Modify `scripts/build_portable.ps1`:

* Keep `-RuntimePythonSource`.
* Add `-RequireEmbeddedRuntime`.
* When `-RequireEmbeddedRuntime` is set:
  * Require `runtime/python/python.exe` after copy.
  * Require `runtime/python/TRACEUSB_RUNTIME_INFO.json`.
  * Require `runtime_kind=embedded`.
  * Refuse fallback venv creation.
* Keep current venv runtime path for local development smoke.
* Update generated `README_PORTABLE.md` to distinguish:
  * development venv smoke package
  * embedded runtime release-hardening package

### 5.5 Portable Smoke Hardening

Modify `scripts/smoke_portable.py`:

* Add `--require-embedded-runtime`.
* Add `--verify-manifest`, default `true`.
* Add `--skip-manifest-verify` for focused debugging.
* Run package manifest verification before backend launch.
* Print new runtime and manifest keys.
* If `--require-embedded-runtime` is set and `runtime_is_embedded` is false, return non-zero before starting the backend.

Existing smoke assertions must continue to run:

* health
* frontend root
* settings and Active Case
* scenario import
* Evidence Search
* NAT Trace
* Evidence import
* AI Recommendations with fake MiniMax
* AI Direct Command Loop with fake MiniMax
* Windows Quick Triage
* Persistence Analysis
* Triage Correlation
* Traceability
* Timeline
* Final Report Draft
* Audit Export
* Command execution
* Case Read APIs

### 5.6 Drive-Letter / Path Simulation

Add a single-machine path relocation check:

* Copy `dist/TraceUSB-portable` to a second temporary directory such as `dist/TraceUSB-portable-relocated`.
* Run smoke against the relocated directory with `--require-embedded-runtime`.
* Confirm:
  * `settings_home_matches=True`
  * `settings_cases_root_matches=True`
  * `runtime_python_under_home=True`
  * command rel paths still start with `cases/<case_id>/...`

This does not replace real cross-machine testing, but it catches fixed-path assumptions.

## 6. Test Strategy

### Backend / Unit Tests

Add or extend tests for:

* launcher runtime candidate priority remains correct.
* smoke runtime classifier returns `embedded`, `venv`, `external`, and `current_python`.
* manifest verifier detects:
  * valid manifest
  * missing file
  * hash mismatch
  * allowed generated file
  * unexpected extra file in strict mode
* build script text contains:
  * `-RequireEmbeddedRuntime`
  * `TRACEUSB_RUNTIME_INFO.json`
  * updated README wording

### Script-Level Verification

Focused commands:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_smoke_portable_helpers.py -q
Pop-Location

python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
```

When an embedded runtime zip is available:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath <python-embed-amd64.zip> -OutputDir build\embedded-python-runtime\python
scripts\build_portable.ps1 -Clean -SkipFrontendBuild -SkipPyInstaller -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260628-embedded-runtime-smoke
```

### Full Regression

Before marking verified:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Portable hygiene:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-embedded-runtime-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Secret scan remains required.

## 7. Acceptance Criteria

The slice is verified only when:

1. `prepare_embedded_runtime.ps1` can prepare a package-local runtime from a Windows embeddable Python zip.
2. `runtime/python/python.exe` can import all runtime dependencies.
3. `build_portable.ps1 -RequireEmbeddedRuntime` refuses non-embedded runtime sources.
4. `verify_package_manifest.py` validates `package_manifest.sha256`.
5. `smoke_portable.py --require-embedded-runtime` prints:
   * `runtime_kind=embedded`
   * `runtime_python_under_home=True`
   * `runtime_is_embedded=True`
   * `manifest_verified=True`
6. Existing portable smoke keys remain green, including Evidence Search and AI Direct Command.
7. A relocated-copy smoke or equivalent path simulation proves no fixed drive-letter assumption.
8. `docs/design/21_PORTABLE_PACKAGING.md` and `docs/design/22_P0_STATUS_MATRIX.md` are updated with the new evidence keys.
9. No real API key, token, password, `.env` content, or private key is written to code, docs, logs, manifest, or generated package files.

## 8. Risks and Mitigations

### R1: Binary Wheel Compatibility

Runtime dependencies include packages such as `pydantic`, `pandas`, and `uvicorn[standard]` transitive dependencies. The preparation script must fail early if a dependency cannot be installed as a Windows x64 compatible wheel.

Mitigation:

* Use build-host pip with clear output.
* Prefer `--only-binary=:all:` where practical.
* Run import smoke through the prepared embedded `python.exe`.

### R2: Embeddable Python `._pth` Behavior

Windows embeddable Python disables normal `site` behavior by default.

Mitigation:

* The script must find and update `python*._pth`.
* The script must fail if `import site` is not enabled.
* The embedded runtime import smoke proves third-party packages are visible.

### R3: Package Size

Pandas and dependencies increase package size.

Mitigation:

* Accept this for P0 because USB / mobile SSD capacity is not the primary constraint.
* Keep the runtime out of source control.
* Document release-package size impact.

### R4: False Portable Confidence

A smoke run using local venv can look green while not proving plug-and-play.

Mitigation:

* Add `--require-embedded-runtime`.
* Add explicit runtime keys.
* Status matrix can only mark embedded runtime verified when those keys are present.

## 9. Follow-Up Slices

Recommended sequence after this slice:

1. EVTX event-level timeline parser v1, bounded to a few Windows event IDs and marked raw event-level.
2. DOCX report export v1 from deterministic Final Report Draft. Do DOCX before PDF because PDF rendering adds more portable runtime complexity.
3. Multi-vendor field mapping wizard after normalized event parsing foundations improve.
