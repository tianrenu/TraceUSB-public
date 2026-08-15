# Relocation Smoke v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an automated relocation smoke workflow that proves an embedded TraceUSB portable package still works after being copied to a different absolute path or simulated drive letter.

**Architecture:** Add a focused PowerShell wrapper around existing `scripts/smoke_portable.py --require-embedded-runtime`. The wrapper relocates `dist/TraceUSB-portable`, optionally exposes it through `subst`, runs the existing full P0 smoke with `--keep-case`, performs relocation-specific path/residue assertions, cleans up, and prints stable key/value evidence. Extend `scripts/release_checkpoint.py` to ingest that evidence as a first-class `relocation_smoke` check.

**Tech Stack:** Windows PowerShell, Python 3.11 test runner, existing FastAPI portable smoke, pytest, existing release checkpoint JSON/Markdown generator.

---

## File Structure

Create:

- `scripts/smoke_relocation.ps1`
  - PowerShell relocation wrapper.
  - Owns copy/subst/fallback/cleanup behavior and relocation-specific assertions.
  - Does not modify product runtime code.

Modify:

- `backend/tests/test_launcher.py`
  - Text-level guardrail tests for the PowerShell relocation wrapper.
  - Keeps the script contract visible in backend regression tests, matching existing build/launcher script tests.

- `backend/tests/test_release_checkpoint.py`
  - Unit tests for relocation checkpoint parsing and status classification.

- `scripts/release_checkpoint.py`
  - Adds CLI args for relocation smoke evidence.
  - Adds `relocation_smoke` check.
  - Copies relocation evidence into checkpoint evidence directory.
  - Updates reproduction commands.

- `docs/design/21_PORTABLE_PACKAGING.md`
  - Documents relocation smoke usage in release-hardening flow.

- `docs/design/22_P0_STATUS_MATRIX.md`
  - Records latest relocation smoke result after verification.

Generated during verification:

- `logs/relocation-smoke-<date>.txt`
- `logs/release_checkpoints/<UTC>/checkpoint.json`
- `logs/release_checkpoints/<UTC>/checkpoint.md`

This repository is currently not a Git repository. Replace commit steps with explicit evidence generation and status matrix updates.

---

### Task 1: Add Failing Tests for Relocation Script Contract

**Files:**

- Modify: `backend/tests/test_launcher.py`
- Future create target: `scripts/smoke_relocation.ps1`

- [ ] **Step 1: Add script contract tests**

Append these tests near the existing packaging script tests in `backend/tests/test_launcher.py`:

```python
def test_smoke_relocation_script_documents_subst_and_fallback():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "$SourceHome" in script
    assert "$WorkRoot" in script
    assert "$PreferredDriveLetter" in script
    assert "$KeepRelocatedCopy" in script
    assert "subst" in script
    assert "relocation_mode=subst" in script
    assert "relocation_mode=directory" in script
    assert "--require-embedded-runtime" in script
    assert "--keep-case" in script
    assert "smoke_portable.py" in script


def test_smoke_relocation_script_checks_source_path_residue():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "relocation_source_path_residue_found" in script
    assert "Find-SourcePathResidue" in script
    assert "relocation_command_abs_paths_under_relocated_home" in script
    assert "relocation_command_rel_paths_under_cases" in script
    assert "relocation_cleanup_completed" in script
```

- [ ] **Step 2: Run the failing tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_smoke_relocation_script_documents_subst_and_fallback tests/test_launcher.py::test_smoke_relocation_script_checks_source_path_residue -q
Pop-Location
```

Expected result:

```text
FAILED ... FileNotFoundError ... smoke_relocation.ps1
```

- [ ] **Step 3: Do not implement yet**

Stop after seeing the tests fail for the expected missing script reason. Continue to Task 2 before implementing the script so checkpoint behavior is also test-driven.

---

### Task 2: Add Failing Tests for Release Checkpoint Relocation Evidence

**Files:**

- Modify: `backend/tests/test_release_checkpoint.py`
- Modify later: `scripts/release_checkpoint.py`

- [ ] **Step 1: Add relocation checkpoint tests**

Append these tests in `backend/tests/test_release_checkpoint.py` after existing smoke/checkpoint tests:

```python
def test_relocation_smoke_output_passes_when_required_keys_are_present(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text(
        "\n".join(
            [
                "relocation_smoke_status=pass",
                "relocation_mode=subst",
                "relocation_runtime_kind=embedded",
                "relocation_runtime_is_embedded=True",
                "relocation_manifest_verified=True",
                "relocation_settings_home_matches=True",
                "relocation_settings_cases_root_matches=True",
                "relocation_command_abs_paths_exist=True",
                "relocation_command_abs_paths_under_relocated_home=True",
                "relocation_command_rel_paths_under_cases=True",
                "relocation_source_path_residue_found=False",
                "relocation_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_relocation_output(output, 0)

    assert result["id"] == "relocation_smoke"
    assert result["status"] == "pass"
    assert result["evidence"]["keys"]["relocation_mode"] == "subst"


def test_relocation_smoke_output_unknown_when_missing():
    result = release_checkpoint.check_relocation_output(None, None)

    assert result["id"] == "relocation_smoke"
    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_relocation_smoke_output_fails_on_nonzero_exit(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text("relocation_smoke_status=fail\n", encoding="utf-8")

    result = release_checkpoint.check_relocation_output(output, 1)

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_relocation_smoke_output_unknown_when_required_key_missing(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text(
        "relocation_smoke_status=pass\n"
        "relocation_runtime_kind=embedded\n"
        "relocation_runtime_is_embedded=True\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_relocation_output(output, 0)

    assert result["status"] == "unknown"
    assert "missing relocation markers" in result["summary"]
    assert "relocation_manifest_verified=True" in result["evidence"]["missing_markers"]


def test_build_checks_include_relocation_smoke_when_output_provided(tmp_path):
    relocation_output = tmp_path / "relocation-smoke.txt"
    relocation_output.write_text(
        "\n".join(
            [
                "relocation_smoke_status=pass",
                "relocation_mode=directory",
                "relocation_runtime_kind=embedded",
                "relocation_runtime_is_embedded=True",
                "relocation_manifest_verified=True",
                "relocation_settings_home_matches=True",
                "relocation_settings_cases_root_matches=True",
                "relocation_command_abs_paths_exist=True",
                "relocation_command_abs_paths_under_relocated_home=True",
                "relocation_command_rel_paths_under_cases=True",
                "relocation_source_path_residue_found=False",
                "relocation_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--relocation-smoke-output",
            str(relocation_output),
            "--relocation-smoke-exit-code",
            "0",
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    relocation = next(item for item in checks if item["id"] == "relocation_smoke")

    assert relocation["status"] == "pass"
```

- [ ] **Step 2: Run the failing tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py::test_relocation_smoke_output_passes_when_required_keys_are_present tests/test_release_checkpoint.py::test_relocation_smoke_output_unknown_when_missing tests/test_release_checkpoint.py::test_relocation_smoke_output_fails_on_nonzero_exit tests/test_release_checkpoint.py::test_relocation_smoke_output_unknown_when_required_key_missing tests/test_release_checkpoint.py::test_build_checks_include_relocation_smoke_when_output_provided -q
Pop-Location
```

Expected result:

```text
FAILED ... AttributeError: module 'release_checkpoint' has no attribute 'check_relocation_output'
```

---

### Task 3: Implement Release Checkpoint Relocation Check

**Files:**

- Modify: `scripts/release_checkpoint.py`
- Test: `backend/tests/test_release_checkpoint.py`

- [ ] **Step 1: Add relocation required markers**

In `scripts/release_checkpoint.py`, add a constant near existing smoke marker definitions:

```python
RELOCATION_REQUIRED_MARKERS = [
    "relocation_smoke_status=pass",
    "relocation_runtime_kind=embedded",
    "relocation_runtime_is_embedded=True",
    "relocation_manifest_verified=True",
    "relocation_settings_home_matches=True",
    "relocation_settings_cases_root_matches=True",
    "relocation_command_abs_paths_exist=True",
    "relocation_command_abs_paths_under_relocated_home=True",
    "relocation_command_rel_paths_under_cases=True",
    "relocation_source_path_residue_found=False",
    "relocation_cleanup_completed=True",
]
```

- [ ] **Step 2: Add relocation output checker**

Add this function near `check_smoke_output`:

```python
def check_relocation_output(output_path: Path | None, exit_code: int | None) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "unknown",
            "Relocation smoke output or exit code was not provided.",
        )

    output = read_text_best_effort(Path(output_path))
    parsed = parse_key_value_output(output)
    evidence = {
        "exit_code": exit_code,
        "output_path": str(Path(output_path)),
        "keys": {key: parsed.get(key, "") for key in sorted(parsed) if key.startswith("relocation_")},
    }
    if exit_code != 0:
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "fail",
            f"Relocation smoke command failed with exit code {exit_code}.",
            evidence=evidence,
        )

    missing = [marker for marker in RELOCATION_REQUIRED_MARKERS if marker not in output]
    if missing:
        evidence["missing_markers"] = missing
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "unknown",
            "Relocation smoke output is missing relocation markers.",
            evidence=evidence,
        )

    return make_check(
        "relocation_smoke",
        "Relocation smoke",
        "pass",
        "Relocation smoke output and exit code indicate success.",
        evidence=evidence,
    )
```

- [ ] **Step 3: Add parser args**

In `build_parser()`, add:

```python
parser.add_argument("--relocation-smoke-output", default=None)
parser.add_argument("--relocation-smoke-exit-code", type=int, default=None)
```

- [ ] **Step 4: Copy relocation evidence**

In `evidence_sources(args)`, append:

```python
("relocation_smoke", optional_path(args.relocation_smoke_output)),
```

- [ ] **Step 5: Include relocation check in build checks**

In `build_checks(args, home)`, append after `check_smoke_output(...)` or after runtime checks:

```python
checks.append(
    check_relocation_output(
        optional_path(args.relocation_smoke_output),
        optional_exit_code(args.relocation_smoke_exit_code),
    )
)
```

If this makes old checkpoints `unknown` when relocation evidence is absent, keep it. The release conclusion should become `incomplete_evidence` only when using the updated release-hardening command without relocation evidence. Existing historical checkpoint files are not rewritten.

- [ ] **Step 6: Update reproduction commands**

Add relocation smoke to `reproduction_commands()`:

```python
"scripts\\smoke_relocation.ps1 -SourceHome dist\\TraceUSB-portable -CaseId CASE-<date>-RELOCATION-SMOKE *> logs\\relocation-smoke-<date>.txt",
```

And extend the release checkpoint command string with:

```text
--relocation-smoke-output <file> --relocation-smoke-exit-code <code>
```

- [ ] **Step 7: Run checkpoint tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected result:

```text
... passed
```

---

### Task 4: Implement Relocation Smoke PowerShell Wrapper

**Files:**

- Create: `scripts/smoke_relocation.ps1`
- Test: `backend/tests/test_launcher.py`

- [ ] **Step 1: Create script skeleton**

Create `scripts/smoke_relocation.ps1` with this structure:

```powershell
param(
    [string]$SourceHome = "dist\TraceUSB-portable",
    [string]$WorkRoot = "build\relocation-smoke",
    [string]$CaseId = "",
    [string]$PreferredDriveLetter = "R:",
    [string]$OutputPath = "",
    [switch]$KeepRelocatedCopy
)

$ErrorActionPreference = "Stop"

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
}
```

- [ ] **Step 2: Add safe path and delete helpers**

Add:

```powershell
function Assert-PathUnder {
    param(
        [string]$Child,
        [string]$Parent,
        [string]$Label
    )

    $childFull = Resolve-FullPath $Child
    $parentFull = (Resolve-FullPath $Parent).TrimEnd("\") + "\"
    $childForCompare = $childFull.TrimEnd("\") + "\"

    if (-not $childForCompare.StartsWith($parentFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label path is outside the expected parent. child=$childFull parent=$parentFull"
    }

    return $childFull
}

function Remove-DirectorySafely {
    param(
        [string]$Target,
        [string]$AllowedParent,
        [string]$Label
    )

    if (-not (Test-Path -LiteralPath $Target)) {
        return
    }

    $resolvedTarget = Assert-PathUnder -Child $Target -Parent $AllowedParent -Label $Label
    $resolvedAllowed = (Resolve-FullPath $AllowedParent).TrimEnd("\")

    if ($resolvedTarget.TrimEnd("\").Equals($resolvedAllowed, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label target refuses to delete the allowed parent itself: $resolvedTarget"
    }

    Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
}
```

- [ ] **Step 3: Add native command wrapper**

Use the same exit-code-first native command pattern as `scripts/build_portable.ps1`:

```powershell
function Invoke-CheckedCommand {
    param(
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory
    )

    Push-Location $WorkingDirectory
    try {
        $previousErrorActionPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            $global:LASTEXITCODE = $null
            & $FilePath @ArgumentList 2>&1 | ForEach-Object {
                if ($_ -is [System.Management.Automation.ErrorRecord]) {
                    Write-Output $_.ToString()
                }
                else {
                    Write-Output $_
                }
            }
            $exitCode = $LASTEXITCODE
            $invokeSucceeded = $?
        }
        finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }

        if ($null -eq $exitCode) {
            if (-not $invokeSucceeded) {
                throw "Command failed before producing an exit code: $FilePath $($ArgumentList -join ' ')"
            }
            $exitCode = 0
        }

        if ($exitCode -ne 0) {
            throw "Command failed with exit code ${exitCode}: $FilePath $($ArgumentList -join ' ')"
        }
    }
    finally {
        Pop-Location
    }
}
```

- [ ] **Step 4: Add key/value parser**

Add:

```powershell
function ConvertFrom-KeyValueLines {
    param([string[]]$Lines)

    $result = @{}
    foreach ($line in $Lines) {
        if ($line -match "^(?<key>[A-Za-z0-9_]+)=(?<value>.*)$") {
            $result[$Matches["key"]] = $Matches["value"]
        }
    }
    return $result
}

function Assert-KeyEquals {
    param(
        [hashtable]$Values,
        [string]$Key,
        [string]$Expected
    )

    $actual = [string]$Values[$Key]
    if ($actual -ne $Expected) {
        throw "Expected $Key=$Expected, got '$actual'."
    }
}
```

- [ ] **Step 5: Add drive selection helpers**

Add:

```powershell
function Normalize-DriveLetter {
    param([string]$DriveLetter)
    $letter = $DriveLetter.Trim().TrimEnd("\")
    if ($letter.Length -eq 1) {
        $letter = "$letter:"
    }
    return $letter.ToUpperInvariant()
}

function Test-DriveAvailable {
    param([string]$DriveLetter)
    $driveRoot = (Normalize-DriveLetter $DriveLetter) + "\"
    return -not (Test-Path -LiteralPath $driveRoot)
}

function Get-AvailableDriveLetter {
    param([string]$PreferredDriveLetter)

    $preferred = Normalize-DriveLetter $PreferredDriveLetter
    if (Test-DriveAvailable $preferred) {
        return $preferred
    }

    foreach ($letter in @("R:", "S:", "T:", "U:", "V:", "W:", "X:", "Y:", "Z:")) {
        if (Test-DriveAvailable $letter) {
            return $letter
        }
    }

    return ""
}
```

- [ ] **Step 6: Add source residue scanner**

Add:

```powershell
function Find-SourcePathResidue {
    param(
        [string]$CaseDir,
        [string]$SourceHome
    )

    if (-not (Test-Path -LiteralPath $CaseDir -PathType Container)) {
        return $false
    }

    $sourceNeedle = (Resolve-FullPath $SourceHome)
    $textExtensions = @(".txt", ".json", ".md", ".csv", ".log")
    $files = Get-ChildItem -LiteralPath $CaseDir -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $textExtensions -contains $_.Extension.ToLowerInvariant() }

    foreach ($file in $files) {
        try {
            $content = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8 -ErrorAction Stop
        }
        catch {
            continue
        }
        if ($content -like "*$sourceNeedle*") {
            return $true
        }
    }

    return $false
}
```

- [ ] **Step 7: Add relocation path assertions**

Add:

```powershell
function Test-RelPathUnderCase {
    param(
        [string]$RelPath,
        [string]$CaseId
    )
    $normalized = $RelPath.Replace("\", "/")
    return $normalized.StartsWith("cases/$CaseId/", [System.StringComparison]::OrdinalIgnoreCase)
}

function Test-AbsPathUnder {
    param(
        [string]$AbsPath,
        [string]$Root
    )
    if (-not $AbsPath) {
        return $false
    }
    $pathFull = Resolve-FullPath $AbsPath
    $rootFull = (Resolve-FullPath $Root).TrimEnd("\") + "\"
    return (($pathFull.TrimEnd("\") + "\").StartsWith($rootFull, [System.StringComparison]::OrdinalIgnoreCase))
}
```

- [ ] **Step 8: Implement main flow**

Add main script body:

```powershell
$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$sourceFull = Resolve-FullPath (Join-Path $repoRoot $SourceHome)
$workRootFull = Resolve-FullPath (Join-Path $repoRoot $WorkRoot)
$relocatedFull = Join-Path $workRootFull "TraceUSB-portable-relocated"
if (-not $CaseId) {
    $CaseId = "CASE-$((Get-Date).ToUniversalTime().ToString('yyyyMMdd'))-RELOCATION-SMOKE"
}

if (-not (Test-Path -LiteralPath $sourceFull -PathType Container)) {
    throw "Source portable home not found: $sourceFull"
}

New-Item -ItemType Directory -Force -Path $workRootFull | Out-Null
Remove-DirectorySafely -Target $relocatedFull -AllowedParent $workRootFull -Label "relocated copy"
Copy-Item -LiteralPath $sourceFull -Destination $relocatedFull -Recurse -Force

$substDrive = Get-AvailableDriveLetter -PreferredDriveLetter $PreferredDriveLetter
$substCreated = $false
$relocatedHome = Resolve-FullPath $relocatedFull
$relocationMode = "directory"
$smokeLines = @()
$cleanupCompleted = $false

try {
    if ($substDrive) {
        & subst $substDrive $relocatedFull
        if ($LASTEXITCODE -eq 0) {
            $substCreated = $true
            $relocationMode = "subst"
            $relocatedHome = "$substDrive\"
        }
    }

    $smokeArgs = @(
        "scripts\smoke_portable.py",
        "--home", $relocatedHome,
        "--require-embedded-runtime",
        "--keep-case",
        "--case-id", $CaseId
    )
    $smokeLines = & python @smokeArgs 2>&1
    $smokeExitCode = $LASTEXITCODE
    $smokeText = ($smokeLines | Out-String)
    if ($OutputPath) {
        $outputFull = Resolve-FullPath (Join-Path $repoRoot $OutputPath)
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outputFull) | Out-Null
        Set-Content -LiteralPath $outputFull -Value $smokeText -Encoding UTF8
    }
    if ($smokeExitCode -ne 0) {
        throw "Relocated portable smoke failed with exit code $smokeExitCode."
    }

    $values = ConvertFrom-KeyValueLines -Lines $smokeLines
    Assert-KeyEquals -Values $values -Key "runtime_kind" -Expected "embedded"
    Assert-KeyEquals -Values $values -Key "runtime_is_embedded" -Expected "True"
    Assert-KeyEquals -Values $values -Key "manifest_verified" -Expected "True"
    Assert-KeyEquals -Values $values -Key "settings_home_matches" -Expected "True"
    Assert-KeyEquals -Values $values -Key "settings_cases_root_matches" -Expected "True"
    Assert-KeyEquals -Values $values -Key "command_abs_paths_exist" -Expected "True"

    $commandRelPaths = @(
        [string]$values["command_stdout_rel_path"],
        [string]$values["command_stderr_rel_path"],
        [string]$values["command_evidence_rel_path"]
    )
    foreach ($relPath in $commandRelPaths) {
        if (-not (Test-RelPathUnderCase -RelPath $relPath -CaseId $CaseId)) {
            throw "Command rel path is not under relocated case: $relPath"
        }
    }

    $commandAbsUnderRelocated = $true
    foreach ($relPath in $commandRelPaths) {
        $absFromRel = Resolve-FullPath (Join-Path $relocatedHome $relPath)
        if (-not (Test-AbsPathUnder -AbsPath $absFromRel -Root $relocatedHome)) {
            $commandAbsUnderRelocated = $false
        }
        if (-not (Test-Path -LiteralPath $absFromRel -PathType Leaf)) {
            throw "Expected command artifact from rel path to exist: $absFromRel"
        }
    }

    $caseDir = Join-Path $relocatedHome "cases\$CaseId"
    $sourceResidueFound = Find-SourcePathResidue -CaseDir $caseDir -SourceHome $sourceFull
    if ($sourceResidueFound) {
        throw "Source home residue found in relocated smoke case artifacts."
    }

    if (-not $KeepRelocatedCopy) {
        Remove-DirectorySafely -Target $caseDir -AllowedParent (Join-Path $relocatedHome "cases") -Label "relocated smoke case"
    }

    Write-Output "relocation_smoke_status=pass"
    Write-Output "relocation_mode=$relocationMode"
    Write-Output "relocation_source_home=$sourceFull"
    Write-Output "relocation_home=$relocatedHome"
    Write-Output "relocation_case_id=$CaseId"
    Write-Output "relocation_runtime_kind=$($values["runtime_kind"])"
    Write-Output "relocation_runtime_is_embedded=$($values["runtime_is_embedded"])"
    Write-Output "relocation_manifest_verified=$($values["manifest_verified"])"
    Write-Output "relocation_settings_home_matches=$($values["settings_home_matches"])"
    Write-Output "relocation_settings_cases_root_matches=$($values["settings_cases_root_matches"])"
    Write-Output "relocation_command_abs_paths_exist=$($values["command_abs_paths_exist"])"
    Write-Output "relocation_command_abs_paths_under_relocated_home=$commandAbsUnderRelocated"
    Write-Output "relocation_command_rel_paths_under_cases=True"
    Write-Output "relocation_source_path_residue_found=False"
}
finally {
    if ($substCreated) {
        & subst $substDrive /D | Out-Null
    }
    if (-not $KeepRelocatedCopy -and (Test-Path -LiteralPath $relocatedFull)) {
        Remove-DirectorySafely -Target $relocatedFull -AllowedParent $workRootFull -Label "relocated copy"
    }
    $cleanupCompleted = -not (Test-Path -LiteralPath $relocatedFull)
    Write-Output "relocation_cleanup_completed=$cleanupCompleted"
}
```

Adjust quoting while implementing if PowerShell parser requires subexpressions around hashtable values. Keep the printed key names exactly as specified.

- [ ] **Step 9: Run script contract tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_smoke_relocation_script_documents_subst_and_fallback tests/test_launcher.py::test_smoke_relocation_script_checks_source_path_residue -q
Pop-Location
```

Expected result:

```text
2 passed
```

---

### Task 5: Run Targeted Regression Tests

**Files:**

- Test only.

- [ ] **Step 1: Run launcher/package script tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected result:

```text
... passed
```

- [ ] **Step 2: Run release checkpoint tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected result:

```text
... passed
```

---

### Task 6: Run Real Relocation Smoke

**Files:**

- Generate: `logs/relocation-smoke-20260629.txt`
- Uses: `dist/TraceUSB-portable`

- [ ] **Step 1: Confirm source package is embedded**

Run:

```powershell
python -c "from pathlib import Path; import importlib.util; spec=importlib.util.spec_from_file_location('smoke_portable','scripts/smoke_portable.py'); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); home=Path('dist/TraceUSB-portable'); runtime=mod.detect_runtime_python(home); print(mod.classify_runtime(home,runtime))"
```

Expected output includes:

```text
'runtime_kind': 'embedded'
'runtime_is_embedded': True
```

- [ ] **Step 2: Run relocation smoke**

Run:

```powershell
scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-20260629-RELOCATION-SMOKE `
  *> logs\relocation-smoke-20260629.txt
```

Expected output in `logs\relocation-smoke-20260629.txt` includes:

```text
relocation_smoke_status=pass
relocation_runtime_kind=embedded
relocation_runtime_is_embedded=True
relocation_manifest_verified=True
relocation_settings_home_matches=True
relocation_settings_cases_root_matches=True
relocation_command_abs_paths_exist=True
relocation_command_abs_paths_under_relocated_home=True
relocation_command_rel_paths_under_cases=True
relocation_source_path_residue_found=False
relocation_cleanup_completed=True
```

- [ ] **Step 3: Check cleanup**

Run:

```powershell
Test-Path build\relocation-smoke\TraceUSB-portable-relocated
subst
```

Expected:

```text
False
```

And no lingering subst mapping for the relocation drive.

---

### Task 7: Generate New Release Checkpoint with Relocation Evidence

**Files:**

- Generate: `logs/release_checkpoints/<UTC>/checkpoint.json`
- Generate: `logs/release_checkpoints/<UTC>/checkpoint.md`

- [ ] **Step 1: Generate checkpoint with relocation args**

Run:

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
  --smoke-case-id CASE-20260629-EMBEDDED-SMOKE
```

Expected output:

```text
checkpoint_conclusion=release_candidate
embedded_runtime_status=pass
```

The generated checkpoint Markdown must include:

```text
| `relocation_smoke` | `pass` |
```

- [ ] **Step 2: Inspect checkpoint evidence**

Run:

```powershell
Get-Content logs\release_checkpoints\<new-run>\checkpoint.md -TotalCount 120
```

Expected:

```text
relocation_smoke
pass
Runtime is packaged under TRACEUSB_HOME as embedded.
```

---

### Task 8: Update Packaging and Status Documentation

**Files:**

- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update packaging docs**

In `docs/design/21_PORTABLE_PACKAGING.md`, add a subsection under smoke testing or release checkpoint:

```markdown
## 5.2 Relocation Smoke

Release-hardening should verify the portable package after copying it to a different absolute location or simulated drive letter:

```powershell
scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-<date>-RELOCATION-SMOKE `
  *> logs\relocation-smoke-<date>.txt
```

The relocation smoke wraps `smoke_portable.py --require-embedded-runtime --keep-case`, verifies `TRACEUSB_HOME`, `cases_root`, embedded runtime classification, manifest verification, Command artifact abs/rel paths, and source-home residue checks, then cleans up the relocated copy by default.

Single-host relocation smoke is not a substitute for real cross-host SSD validation, but it is the automated release gate for the disk-letter/path invariants.
```

Also extend the release checkpoint command example with:

```powershell
  --relocation-smoke-output logs\relocation-smoke-<date>.txt `
  --relocation-smoke-exit-code $relocationSmokeExit `
```

- [ ] **Step 2: Update status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`, update the current validation snapshot:

```markdown
* Relocation smoke：通过；`relocation_smoke_status=pass`，`relocation_mode=subst|directory`，`relocation_runtime_kind=embedded`，`relocation_source_path_residue_found=False`
```

Add `relocation_smoke=pass` to the release checkpoint evidence block.

Add or update a P0 capability row:

```markdown
| Portable relocation smoke | `scripts/smoke_relocation.ps1`, `scripts/smoke_portable.py --require-embedded-runtime --keep-case` | `backend/tests/test_launcher.py`, generated relocation smoke evidence | `relocation_smoke_status=pass`, `relocation_runtime_kind=embedded`, `relocation_source_path_residue_found=False` | verified |
```

- [ ] **Step 3: Verify no obsolete relocation wording remains**

Run:

```powershell
rg -n "relocation.*unverified|source path residue.*pending|relocation_smoke=blocked" docs\design docs\superpowers\specs scripts backend
```

Expected:

```text
no matches
```

---

### Task 9: Final Verification and Secret Boundary Check

**Files:**

- Test only.

- [ ] **Step 1: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_release_checkpoint.py -q
Pop-Location
```

Expected:

```text
all tests passed
```

- [ ] **Step 2: Run full backend regression if time allows**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected:

```text
all tests passed
```

- [ ] **Step 3: Run secret scan**

Run:

```powershell
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs\release_checkpoints docs\design scripts backend frontend config packaging launcher --glob "!frontend/node_modules/**" --glob "!dist/**" --glob "!build/**"
```

Expected:

Only test fake values may appear, such as `backend/tests/test_minimax_client.py`.

- [ ] **Step 4: Report concise evidence**

Final report should include:

```text
Relocation smoke: pass
Release checkpoint: <new checkpoint path>, relocation_smoke=pass
Focused tests: passed
Full backend tests: passed or explicitly not run
Secret scan: no real key hits
Docs updated: 21_PORTABLE_PACKAGING.md, 22_P0_STATUS_MATRIX.md
```

Do not mark the overall long-running project goal complete; this slice advances it but does not finish the entire TraceUSB product objective.
