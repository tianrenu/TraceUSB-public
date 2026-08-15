# Release Distribution Artifact v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a verifiable P0 release zip artifact with SHA256, release manifest, extract-and-relocate smoke evidence, and release checkpoint integration.

**Architecture:** Add a PowerShell release wrapper that stages `dist/TraceUSB-portable`, removes runtime Python cache, verifies the staged manifest, creates a zip plus checksum/manifest, extracts it into a fresh work directory, and reuses `smoke_relocation.ps1` for extract-and-smoke validation. Extend `release_checkpoint.py` with a `distribution_artifact` check that consumes package evidence.

**Tech Stack:** Windows PowerShell 5.1, Python 3.11 pytest, existing `scripts/verify_package_manifest.py`, existing `scripts/smoke_relocation.ps1`, existing `scripts/release_checkpoint.py`.

---

## File Structure

Create:

- `scripts/package_release.ps1`
  - Owns staging, Python cache cleanup, archive creation, SHA256 sidecar, release manifests, extract-and-smoke, and stable key/value evidence.

Modify:

- `backend/tests/test_launcher.py`
  - Text-level guardrail tests for `package_release.ps1`.
- `backend/tests/test_release_checkpoint.py`
  - Unit tests for `distribution_artifact` classification.
- `scripts/release_checkpoint.py`
  - Adds distribution CLI args, evidence copying, check logic, and reproduction command.
- `docs/design/21_PORTABLE_PACKAGING.md`
  - Documents release package command and artifact layout.
- `docs/design/22_P0_STATUS_MATRIX.md`
  - Records latest distribution artifact evidence.

Generated during verification:

- `logs/release-package-20260629.txt`
- `dist/releases/TraceUSB-P0-20260629T041500Z/` as an example generated release directory
- `logs/release_checkpoints/20260629T041500Z/checkpoint.json` as an example generated checkpoint
- `logs/release_checkpoints/20260629T041500Z/checkpoint.md` as an example generated checkpoint

This repository is not a Git repository; skip commit steps and preserve evidence in logs/docs.

---

### Task 1: Add Failing Tests for Release Package Script Contract

**Files:**

- Modify: `backend/tests/test_launcher.py`
- Future create target: `scripts/package_release.ps1`

- [ ] **Step 1: Append release package script tests**

Add these tests near the existing packaging script tests in `backend/tests/test_launcher.py`:

```python
def test_package_release_script_documents_archive_manifest_and_extract_smoke():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "$SourceHome" in script
    assert "$OutputRoot" in script
    assert "$WorkRoot" in script
    assert "$ReleaseName" in script
    assert "$CheckpointPath" in script
    assert "Compress-Archive" in script
    assert "release_manifest.json" in script
    assert "release_manifest.md" in script
    assert ".zip.sha256" in script
    assert "smoke_relocation.ps1" in script
    assert "release_package_status=pass" in script
    assert "release_extract_smoke_status=pass" in script
    assert "release_archive_excludes_dist_releases" in script


def test_package_release_script_cleans_python_cache_in_staging():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "Remove-GeneratedPythonCache" in script
    assert "__pycache__" in script
    assert "*.pyc" in script
    assert "*.pyo" in script
    assert "staging" in script


def test_package_release_script_uses_staging_without_mutating_source():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert 'Join-Path $stagingRoot "TraceUSB-portable"' in script
    assert "Copy-Item" in script
    assert "Remove-GeneratedPythonCache -PackageHome $stagingHome" in script
    assert "Remove-GeneratedPythonCache -PackageHome $sourceFull" not in script
```

- [ ] **Step 2: Run failing script contract tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_package_release_script_documents_archive_manifest_and_extract_smoke tests/test_launcher.py::test_package_release_script_cleans_python_cache_in_staging tests/test_launcher.py::test_package_release_script_uses_staging_without_mutating_source -q
$scriptTestsExit=$LASTEXITCODE
Pop-Location
exit $scriptTestsExit
```

Expected result:

```text
FAILED with FileNotFoundError for scripts/package_release.ps1
```

---

### Task 2: Add Failing Tests for Release Checkpoint Distribution Evidence

**Files:**

- Modify: `backend/tests/test_release_checkpoint.py`
- Modify later: `scripts/release_checkpoint.py`

- [ ] **Step 1: Append distribution checkpoint tests**

Add these tests after the relocation checkpoint tests in `backend/tests/test_release_checkpoint.py`:

```python
def test_distribution_artifact_output_passes_when_required_keys_are_present(tmp_path):
    archive = tmp_path / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = release_checkpoint.sha256_file(archive)
    manifest = tmp_path / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
                "runtime_kind": "embedded",
                "runtime_is_embedded": True,
                "extract_smoke": {"enabled": True, "status": "pass"},
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "release-package.txt"
    output.write_text(
        "\n".join(
            [
                "release_package_status=pass",
                "release_archive_exists=True",
                f"release_archive_path={archive}",
                f"release_archive_sha256={archive_sha256}",
                "release_sha256_file_exists=True",
                "release_manifest_json_exists=True",
                "release_manifest_markdown_exists=True",
                "release_staging_manifest_verified=True",
                "release_archive_contains_traceusb_exe=True",
                "release_archive_contains_embedded_python=True",
                "release_archive_excludes_dist_releases=True",
                "release_extract_smoke_status=pass",
                "release_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_distribution_output(output, 0, manifest)

    assert result["id"] == "distribution_artifact"
    assert result["status"] == "pass"
    assert result["evidence"]["manifest"]["schema_version"] == "traceusb.release_manifest.v1"


def test_distribution_artifact_output_unknown_when_missing():
    result = release_checkpoint.check_distribution_output(None, None, None)

    assert result["id"] == "distribution_artifact"
    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_distribution_artifact_output_fails_on_nonzero_exit(tmp_path):
    output = tmp_path / "release-package.txt"
    output.write_text("release_package_status=fail\n", encoding="utf-8")

    result = release_checkpoint.check_distribution_output(output, 1, None)

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_distribution_artifact_output_unknown_when_required_marker_missing(tmp_path):
    output = tmp_path / "release-package.txt"
    output.write_text(
        "release_package_status=pass\n"
        "release_archive_exists=True\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_distribution_output(output, 0, None)

    assert result["status"] == "unknown"
    assert "missing distribution markers" in result["summary"]
    assert "release_extract_smoke_status=pass" in result["evidence"]["missing_markers"]


def test_build_checks_include_distribution_artifact_when_output_provided(tmp_path):
    archive = tmp_path / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = release_checkpoint.sha256_file(archive)
    manifest = tmp_path / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
                "runtime_kind": "embedded",
                "runtime_is_embedded": True,
                "extract_smoke": {"enabled": True, "status": "pass"},
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "release-package.txt"
    output.write_text(
        "\n".join(
            [
                "release_package_status=pass",
                "release_archive_exists=True",
                f"release_archive_path={archive}",
                f"release_archive_sha256={archive_sha256}",
                "release_sha256_file_exists=True",
                "release_manifest_json_exists=True",
                "release_manifest_markdown_exists=True",
                "release_staging_manifest_verified=True",
                "release_archive_contains_traceusb_exe=True",
                "release_archive_contains_embedded_python=True",
                "release_archive_excludes_dist_releases=True",
                "release_extract_smoke_status=pass",
                "release_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--distribution-output",
            str(output),
            "--distribution-exit-code",
            "0",
            "--distribution-manifest",
            str(manifest),
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    distribution = next(item for item in checks if item["id"] == "distribution_artifact")

    assert distribution["status"] == "pass"
```

- [ ] **Step 2: Run failing checkpoint tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py::test_distribution_artifact_output_passes_when_required_keys_are_present tests/test_release_checkpoint.py::test_distribution_artifact_output_unknown_when_missing tests/test_release_checkpoint.py::test_distribution_artifact_output_fails_on_nonzero_exit tests/test_release_checkpoint.py::test_distribution_artifact_output_unknown_when_required_marker_missing tests/test_release_checkpoint.py::test_build_checks_include_distribution_artifact_when_output_provided -q
$checkpointTestsExit=$LASTEXITCODE
Pop-Location
exit $checkpointTestsExit
```

Expected result:

```text
FAILED with AttributeError for check_distribution_output
```

---

### Task 3: Implement Release Checkpoint Distribution Check

**Files:**

- Modify: `scripts/release_checkpoint.py`
- Test: `backend/tests/test_release_checkpoint.py`

- [ ] **Step 1: Add distribution required markers**

Add near `RELOCATION_REQUIRED_MARKERS`:

```python
DISTRIBUTION_REQUIRED_MARKERS = [
    "release_package_status=pass",
    "release_archive_exists=True",
    "release_sha256_file_exists=True",
    "release_manifest_json_exists=True",
    "release_manifest_markdown_exists=True",
    "release_staging_manifest_verified=True",
    "release_archive_contains_traceusb_exe=True",
    "release_archive_contains_embedded_python=True",
    "release_archive_excludes_dist_releases=True",
    "release_extract_smoke_status=pass",
    "release_cleanup_completed=True",
]
```

- [ ] **Step 2: Add manifest reader**

Add near `read_text_file`:

```python
def read_json_file(path: Path) -> dict[str, Any]:
    return json.loads(read_text_file(path))
```

- [ ] **Step 3: Add distribution checker**

Add near `check_relocation_output`:

```python
def check_distribution_output(
    output_path: Path | None,
    exit_code: int | None,
    manifest_path: Path | None,
) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution package output or exit code was not provided.",
        )

    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            f"Distribution package output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    output = read_text_file(path)
    parsed = parse_key_value_output(output)
    evidence: dict[str, Any] = {
        "exit_code": exit_code,
        "output_path": str(path),
        "keys": {key: parsed.get(key, "") for key in sorted(parsed) if key.startswith("release_")},
    }
    if exit_code != 0:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            f"Distribution package command failed with exit code {exit_code}.",
            evidence=evidence,
        )

    missing = [marker for marker in DISTRIBUTION_REQUIRED_MARKERS if marker not in output]
    if missing:
        evidence["missing_markers"] = missing
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution package output is missing distribution markers.",
            evidence=evidence,
        )

    if manifest_path is None or not Path(manifest_path).is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution manifest was not provided or does not exist.",
            evidence=evidence,
        )

    try:
        manifest = read_json_file(Path(manifest_path))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        evidence["manifest_error"] = str(exc)
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest could not be parsed.",
            evidence=evidence,
        )

    evidence["manifest_path"] = str(Path(manifest_path))
    evidence["manifest"] = {
        "schema_version": manifest.get("schema_version", ""),
        "release_name": manifest.get("release_name", ""),
        "archive_sha256": manifest.get("archive_sha256", ""),
        "runtime_kind": manifest.get("runtime_kind", ""),
        "runtime_is_embedded": manifest.get("runtime_is_embedded", ""),
        "extract_smoke_status": manifest.get("extract_smoke", {}).get("status", ""),
    }

    archive_path = Path(str(manifest.get("archive_path", "")))
    expected_sha256 = str(manifest.get("archive_sha256", ""))
    if not archive_path.is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest archive_path does not exist.",
            evidence=evidence,
        )
    actual_sha256 = sha256_file(archive_path)
    evidence["archive_actual_sha256"] = actual_sha256
    if actual_sha256.lower() != expected_sha256.lower():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution archive SHA256 does not match manifest.",
            evidence=evidence,
        )
    if manifest.get("schema_version") != "traceusb.release_manifest.v1":
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest schema version is not traceusb.release_manifest.v1.",
            evidence=evidence,
        )
    if manifest.get("runtime_kind") != "embedded" or manifest.get("runtime_is_embedded") is not True:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest does not prove embedded runtime.",
            evidence=evidence,
        )
    if manifest.get("extract_smoke", {}).get("status") != "pass":
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest does not prove extract smoke passed.",
            evidence=evidence,
        )

    return make_check(
        "distribution_artifact",
        "Distribution artifact",
        "pass",
        "Distribution package output, manifest, archive checksum, and extract smoke indicate success.",
        evidence=evidence,
    )
```

- [ ] **Step 4: Add parser args**

In `build_parser()`, add:

```python
parser.add_argument("--distribution-output", default=None)
parser.add_argument("--distribution-exit-code", type=int, default=None)
parser.add_argument("--distribution-manifest", default=None)
```

- [ ] **Step 5: Copy distribution evidence**

In `evidence_sources(args)`, append:

```python
("distribution_package", optional_path(args.distribution_output)),
("distribution_manifest", optional_path(args.distribution_manifest)),
```

- [ ] **Step 6: Include distribution check**

In `build_checks(args, home)`, append after the `check_relocation_output` call:

```python
check_distribution_output(
    optional_path(args.distribution_output),
    optional_exit_code(args.distribution_exit_code),
    optional_path(args.distribution_manifest),
),
```

- [ ] **Step 7: Update reproduction commands**

In `reproduction_commands()`, add:

```python
"scripts\\package_release.ps1 -SourceHome dist\\TraceUSB-portable -CheckpointPath logs\\release_checkpoints\\20260629T040614Z\\checkpoint.json *> logs\\release-package-20260629.txt",
```

Extend the release checkpoint command string with:

```text
--distribution-output logs\release-package-20260629.txt --distribution-exit-code 0 --distribution-manifest dist\releases\TraceUSB-P0-20260629T041500Z\release_manifest.json
```

- [ ] **Step 8: Run checkpoint tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
$checkpointExit=$LASTEXITCODE
Pop-Location
exit $checkpointExit
```

Expected result:

```text
all tests passed
```

---

### Task 4: Implement `scripts/package_release.ps1`

**Files:**

- Create: `scripts/package_release.ps1`
- Test: `backend/tests/test_launcher.py`

- [ ] **Step 1: Create the script**

Create `scripts/package_release.ps1` with:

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

$ErrorActionPreference = "Stop"

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
}

function Resolve-RepoPath {
    param([string]$RepoRoot, [string]$PathValue)
    if ([System.IO.Path]::IsPathRooted($PathValue)) {
        return Resolve-FullPath $PathValue
    }
    return Resolve-FullPath (Join-Path $RepoRoot $PathValue)
}

function Assert-PathUnder {
    param([string]$Child, [string]$Parent, [string]$Label)
    $childFull = Resolve-FullPath $Child
    $parentFull = (Resolve-FullPath $Parent).TrimEnd("\") + "\"
    $childForCompare = $childFull.TrimEnd("\") + "\"
    if (-not $childForCompare.StartsWith($parentFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label path is outside the expected parent. child=$childFull parent=$parentFull"
    }
    return $childFull
}

function Remove-DirectorySafely {
    param([string]$Target, [string]$AllowedParent, [string]$Label)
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

function Remove-FileSafely {
    param([string]$Target, [string]$AllowedParent, [string]$Label)
    if (-not (Test-Path -LiteralPath $Target -PathType Leaf)) {
        return
    }
    $resolvedTarget = Assert-PathUnder -Child $Target -Parent $AllowedParent -Label $Label
    Remove-Item -LiteralPath $resolvedTarget -Force
}

function Remove-GeneratedPythonCache {
    param([string]$PackageHome)
    foreach ($pattern in @("*.pyc", "*.pyo")) {
        Get-ChildItem -LiteralPath $PackageHome -File -Recurse -Force -Filter $pattern -ErrorAction SilentlyContinue |
            ForEach-Object {
                Remove-FileSafely -Target $_.FullName -AllowedParent $PackageHome -Label "generated Python cache file"
            }
    }
    Get-ChildItem -LiteralPath $PackageHome -Directory -Recurse -Force -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending |
        ForEach-Object {
            Remove-DirectorySafely -Target $_.FullName -AllowedParent $PackageHome -Label "generated Python cache directory"
        }
}

function Invoke-NativeCapture {
    param([string]$FilePath, [string[]]$ArgumentList, [string]$WorkingDirectory)
    Push-Location $WorkingDirectory
    try {
        $previousErrorActionPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            $global:LASTEXITCODE = $null
            $lines = & $FilePath @ArgumentList 2>&1 | ForEach-Object {
                if ($_ -is [System.Management.Automation.ErrorRecord]) {
                    $_.ToString()
                }
                else {
                    $_
                }
            }
            $exitCode = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
        if ($null -eq $exitCode) {
            $exitCode = 0
        }
        return @{ Lines = @($lines); ExitCode = $exitCode }
    }
    finally {
        Pop-Location
    }
}

function Get-FileSha256 {
    param([string]$PathValue)
    return (Get-FileHash -LiteralPath $PathValue -Algorithm SHA256).Hash.ToLowerInvariant()
}

function ConvertFrom-KeyValueLines {
    param([object[]]$Lines)
    $result = @{}
    foreach ($lineObject in $Lines) {
        $line = [string]$lineObject
        if ($line -match "^(?<key>[A-Za-z0-9_]+)=(?<value>.*)$") {
            $result[$Matches["key"]] = $Matches["value"]
        }
    }
    return $result
}

function Assert-FileExists {
    param([string]$PathValue, [string]$Label)
    if (-not (Test-Path -LiteralPath $PathValue -PathType Leaf)) {
        throw "$Label file is missing: $PathValue"
    }
}

function Test-ZipContains {
    param([string]$ZipPath, [string]$EntryName)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        return [bool]($archive.Entries | Where-Object { $_.FullName -eq $EntryName } | Select-Object -First 1)
    }
    finally {
        $archive.Dispose()
    }
}

function Test-ZipContainsPrefix {
    param([string]$ZipPath, [string]$Prefix)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        return [bool]($archive.Entries | Where-Object { $_.FullName.StartsWith($Prefix, [System.StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1)
    }
    finally {
        $archive.Dispose()
    }
}

function Get-ZipFileCount {
    param([string]$ZipPath)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        return @($archive.Entries | Where-Object { $_.Name }).Count
    }
    finally {
        $archive.Dispose()
    }
}

function Write-JsonNoBom {
    param([string]$PathValue, [object]$Value)
    $json = $Value | ConvertTo-Json -Depth 8
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($PathValue, $json + [Environment]::NewLine, $utf8NoBom)
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$sourceFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $SourceHome
$outputRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $OutputRoot
$workRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $WorkRoot
$checkpointFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $CheckpointPath
$createdAtUtc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
if (-not $ReleaseName) {
    $ReleaseName = "TraceUSB-P0-$((Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))"
}
if (-not $CaseId) {
    $CaseId = "CASE-$((Get-Date).ToUniversalTime().ToString('yyyyMMdd'))-RELEASE-SMOKE"
}

if (-not (Test-Path -LiteralPath $sourceFull -PathType Container)) {
    throw "Source portable home not found: $sourceFull"
}
Assert-FileExists -PathValue (Join-Path $sourceFull "TraceUSB.exe") -Label "TraceUSB launcher"
Assert-FileExists -PathValue (Join-Path $sourceFull "runtime\python\python.exe") -Label "Embedded Python"
Assert-FileExists -PathValue (Join-Path $sourceFull "manifests\package_manifest.sha256") -Label "Package manifest"
Assert-FileExists -PathValue $checkpointFull -Label "Release checkpoint"

$releaseDir = Join-Path $outputRootFull $ReleaseName
$workDir = Join-Path $workRootFull $ReleaseName
$stagingRoot = Join-Path $workDir "staging"
$stagingHome = Join-Path $stagingRoot "TraceUSB-portable"
$archivePath = Join-Path $releaseDir "$ReleaseName.zip"
$shaPath = "$archivePath.sha256"
$manifestJsonPath = Join-Path $releaseDir "release_manifest.json"
$manifestMarkdownPath = Join-Path $releaseDir "release_manifest.md"
$extractRoot = Join-Path $workDir "extracted"
$extractedHome = Join-Path $extractRoot "TraceUSB-portable"
$extractSmokePath = Join-Path $releaseDir "release-extract-smoke.txt"

New-Item -ItemType Directory -Force -Path $outputRootFull | Out-Null
New-Item -ItemType Directory -Force -Path $workRootFull | Out-Null
Remove-DirectorySafely -Target $releaseDir -AllowedParent $outputRootFull -Label "release output"
Remove-DirectorySafely -Target $workDir -AllowedParent $workRootFull -Label "release work"
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
New-Item -ItemType Directory -Force -Path $stagingHome | Out-Null

Get-ChildItem -LiteralPath $sourceFull -Force | Copy-Item -Destination $stagingHome -Recurse -Force
Remove-GeneratedPythonCache -PackageHome $stagingHome

if (Test-Path -LiteralPath (Join-Path $stagingHome "config\local.env")) {
    throw "Refusing to package config\local.env."
}

$manifestResult = Invoke-NativeCapture -FilePath "python" -ArgumentList @("scripts\verify_package_manifest.py", "--home", $stagingHome) -WorkingDirectory $repoRoot
$manifestText = $manifestResult.Lines -join [Environment]::NewLine
$manifestKeys = ConvertFrom-KeyValueLines -Lines $manifestResult.Lines
if ($manifestResult.ExitCode -ne 0 -or [string]$manifestKeys["manifest_verified"] -ne "True") {
    throw "Staging package manifest verification failed.`n$manifestText"
}

$zipSource = Join-Path $stagingHome "*"
Compress-Archive -LiteralPath $stagingHome -DestinationPath $archivePath -Force
$archiveSha256 = Get-FileSha256 -PathValue $archivePath
Set-Content -LiteralPath $shaPath -Value "$archiveSha256  $ReleaseName.zip" -Encoding ASCII

$containsTraceUsbExe = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/TraceUSB.exe"
$containsEmbeddedPython = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/python/python.exe"
$containsDistReleases = Test-ZipContainsPrefix -ZipPath $archivePath -Prefix "TraceUSB-portable/dist/releases/"
if (-not $containsTraceUsbExe) {
    throw "Archive does not contain TraceUSB.exe."
}
if (-not $containsEmbeddedPython) {
    throw "Archive does not contain embedded runtime/python/python.exe."
}
if ($containsDistReleases) {
    throw "Archive unexpectedly contains dist/releases."
}

New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null
Expand-Archive -LiteralPath $archivePath -DestinationPath $extractRoot -Force
$actualExtractedHome = Join-Path $extractRoot "TraceUSB-portable"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "TraceUSB.exe") -Label "Extracted TraceUSB launcher"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "runtime\python\python.exe") -Label "Extracted embedded Python"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "manifests\package_manifest.sha256") -Label "Extracted package manifest"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "config\local.env.example") -Label "Extracted local.env.example"

$extractSmokeStatus = "skipped"
if (-not $SkipExtractSmoke) {
    $relocationWork = Join-Path $workDir "relocation"
    $smokeResult = Invoke-NativeCapture -FilePath "powershell" -ArgumentList @(
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "scripts\smoke_relocation.ps1",
        "-SourceHome",
        $actualExtractedHome,
        "-WorkRoot",
        $relocationWork,
        "-CaseId",
        $CaseId,
        "-OutputPath",
        $extractSmokePath
    ) -WorkingDirectory $repoRoot
    if ($smokeResult.ExitCode -ne 0) {
        $extractSmokeStatus = "fail"
        throw "Extract relocation smoke failed with exit code $($smokeResult.ExitCode)."
    }
    $extractSmokeStatus = "pass"
}

$checkpointPayload = Get-Content -LiteralPath $checkpointFull -Raw -Encoding UTF8 | ConvertFrom-Json
$checkpointSha256 = Get-FileSha256 -PathValue $checkpointFull
$releaseManifest = [ordered]@{
    schema_version = "traceusb.release_manifest.v1"
    release_name = $ReleaseName
    created_at_utc = $createdAtUtc
    source_home_abs = $sourceFull
    archive_path = $archivePath
    archive_sha256 = $archiveSha256
    archive_size_bytes = (Get-Item -LiteralPath $archivePath).Length
    staging_manifest_verified = $true
    source_manifest_file_count = [int]$manifestKeys["manifest_file_count"]
    archive_file_count = Get-ZipFileCount -ZipPath $archivePath
    checkpoint_path = $CheckpointPath
    checkpoint_conclusion = [string]$checkpointPayload.conclusion
    checkpoint_sha256 = $checkpointSha256
    runtime_kind = "embedded"
    runtime_is_embedded = $true
    extract_smoke = [ordered]@{
        enabled = -not [bool]$SkipExtractSmoke
        status = $extractSmokeStatus
        output_path = $extractSmokePath
    }
}
Write-JsonNoBom -PathValue $manifestJsonPath -Value $releaseManifest

$manifestMd = @(
    "# TraceUSB P0 Release Manifest",
    "",
    "- Release: `$ReleaseName`",
    "- Created UTC: `$createdAtUtc`",
    "- Archive: `$archivePath`",
    "- Archive SHA256: `$archiveSha256`",
    "- Checkpoint: `$CheckpointPath`",
    "- Checkpoint conclusion: `$($checkpointPayload.conclusion)`",
    "- Runtime: `embedded`",
    "- Extract smoke: `$extractSmokeStatus`"
)
Set-Content -LiteralPath $manifestMarkdownPath -Value $manifestMd -Encoding UTF8

if (-not $KeepWorkDir) {
    Remove-DirectorySafely -Target $workDir -AllowedParent $workRootFull -Label "release work"
}
$cleanupCompleted = -not (Test-Path -LiteralPath $workDir)

Write-Output "release_package_status=pass"
Write-Output "release_name=$ReleaseName"
Write-Output "release_dir=$releaseDir"
Write-Output "release_archive_path=$archivePath"
Write-Output "release_archive_exists=$((Test-Path -LiteralPath $archivePath -PathType Leaf))"
Write-Output "release_archive_sha256=$archiveSha256"
Write-Output "release_sha256_file_exists=$((Test-Path -LiteralPath $shaPath -PathType Leaf))"
Write-Output "release_manifest_json_exists=$((Test-Path -LiteralPath $manifestJsonPath -PathType Leaf))"
Write-Output "release_manifest_markdown_exists=$((Test-Path -LiteralPath $manifestMarkdownPath -PathType Leaf))"
Write-Output "release_manifest_json_path=$manifestJsonPath"
Write-Output "release_staging_manifest_verified=True"
Write-Output "release_archive_contains_traceusb_exe=$containsTraceUsbExe"
Write-Output "release_archive_contains_embedded_python=$containsEmbeddedPython"
Write-Output "release_archive_excludes_dist_releases=$(-not $containsDistReleases)"
Write-Output "release_extract_smoke_status=$extractSmokeStatus"
Write-Output "release_extract_smoke_output=$extractSmokePath"
Write-Output "release_cleanup_completed=$cleanupCompleted"
```

- [ ] **Step 2: Run script contract tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_package_release_script_documents_archive_manifest_and_extract_smoke tests/test_launcher.py::test_package_release_script_cleans_python_cache_in_staging tests/test_launcher.py::test_package_release_script_uses_staging_without_mutating_source -q
$launcherExit=$LASTEXITCODE
Pop-Location
exit $launcherExit
```

Expected result:

```text
3 passed
```

---

### Task 5: Run Focused Regression Tests

**Files:**

- Test only.

- [ ] **Step 1: Run launcher and checkpoint focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_release_checkpoint.py -q
$focusedExit=$LASTEXITCODE
Pop-Location
exit $focusedExit
```

Expected result:

```text
all tests passed
```

---

### Task 6: Run Real Release Package Smoke

**Files:**

- Generate: `logs/release-package-20260629.txt`
- Generate: `dist/releases/TraceUSB-P0-*/`

- [ ] **Step 1: Run package release**

Run:

```powershell
scripts\package_release.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CheckpointPath logs\release_checkpoints\20260629T040614Z\checkpoint.json `
  *> logs\release-package-20260629.txt
$packageExit=$LASTEXITCODE
Get-Content logs\release-package-20260629.txt -Tail 40
exit $packageExit
```

Expected output includes:

```text
release_package_status=pass
release_archive_exists=True
release_sha256_file_exists=True
release_manifest_json_exists=True
release_manifest_markdown_exists=True
release_staging_manifest_verified=True
release_archive_contains_traceusb_exe=True
release_archive_contains_embedded_python=True
release_archive_excludes_dist_releases=True
release_extract_smoke_status=pass
release_cleanup_completed=True
```

- [ ] **Step 2: Identify manifest path**

Run:

```powershell
$releaseManifest = (Select-String -Path logs\release-package-20260629.txt -Pattern '^release_manifest_json_path=' | Select-Object -Last 1).Line.Split('=',2)[1]
Write-Output $releaseManifest
Test-Path $releaseManifest
```

Expected:

```text
D:\Projects\TraceUSB\dist\releases\TraceUSB-P0-20260629T041500Z\release_manifest.json
True
```

- [ ] **Step 3: Verify no temporary work remains**

Run:

```powershell
Test-Path build\release-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

```text
False
```

No `LISTENING` output.

---

### Task 7: Generate Release Checkpoint with Distribution Evidence

**Files:**

- Generate: `logs/release_checkpoints/20260629T041500Z/checkpoint.json` as an example generated checkpoint
- Generate: `logs/release_checkpoints/20260629T041500Z/checkpoint.md` as an example generated checkpoint

- [ ] **Step 1: Generate checkpoint**

Run:

```powershell
$releaseManifest = (Select-String -Path logs\release-package-20260629.txt -Pattern '^release_manifest_json_path=' | Select-Object -Last 1).Line.Split('=',2)[1]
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
  --distribution-manifest $releaseManifest `
  --smoke-case-id CASE-20260629-EMBEDDED-SMOKE
```

Expected output:

```text
checkpoint_conclusion=release_candidate
embedded_runtime_status=pass
```

Generated checkpoint Markdown includes:

```text
| `distribution_artifact` | `pass` |
```

---

### Task 8: Update Docs

**Files:**

- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update packaging docs**

In `docs/design/21_PORTABLE_PACKAGING.md`, add a section after Relocation Smoke:

```markdown
## 5.3 Release Distribution Artifact

P0 release-hardening should create a distributable zip after embedded runtime, portable smoke, and relocation smoke pass:

```powershell
scripts\package_release.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CheckpointPath logs\release_checkpoints\20260629T040614Z\checkpoint.json `
  *> logs\release-package-20260629.txt
```

The release command stages the portable package, removes generated Python cache from staging, verifies `package_manifest.sha256`, creates a zip, writes SHA256 and release manifests, extracts the zip into a fresh work directory, and runs relocation smoke against the extracted package. It does not add code signing, installer, updater, command restrictions, approval gates, or default redaction.
```

- [ ] **Step 2: Update status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`:

* update snapshot timestamp;
* update latest checkpoint path;
* add `distribution_artifact=pass` to release evidence block;
* add release package evidence bullet;
* add capability row:

```markdown
| Release Distribution Artifact | `scripts/package_release.ps1`, `dist/releases/TraceUSB-P0-20260629T041500Z/`, `scripts/release_checkpoint.py` | `backend/tests/test_launcher.py`, `backend/tests/test_release_checkpoint.py`, generated release package evidence | `release_package_status=pass`, `release_extract_smoke_status=pass`, `distribution_artifact=pass` | verified |
```

- [ ] **Step 3: Verify no obsolete wording remains**

Run:

```powershell
rg -n "distribution.*pending|release package.*unverified|distribution_artifact=blocked" docs\design docs\superpowers\specs scripts backend
```

Expected:

```text
no matches
```

---

### Task 9: Final Verification

**Files:**

- Test only.

- [ ] **Step 1: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_release_checkpoint.py -q
$focusedExit=$LASTEXITCODE
Pop-Location
exit $focusedExit
```

Expected:

```text
all tests passed
```

- [ ] **Step 2: Run full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
$backendExit=$LASTEXITCODE
Pop-Location
exit $backendExit
```

Expected:

```text
all tests passed
```

- [ ] **Step 3: Run secret scan**

Run:

```powershell
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs\release_checkpoints logs\release-package-20260629.txt docs\design scripts backend frontend config packaging launcher dist\releases --glob "!frontend/node_modules/**" --glob "!build/**"
```

Expected:

Only test fake values may appear, such as `backend/tests/test_minimax_client.py`. No real API key appears in release package metadata, docs, logs, or checkpoint evidence.

- [ ] **Step 4: Check process and workdir cleanup**

Run:

```powershell
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
Test-Path build\release-smoke
```

Expected:

```text
False
```

No `LISTENING` output.

---

## Completion Report Template

Final response should include:

```text
Release package: pass
Distribution checkpoint: logs\release_checkpoints\20260629T041500Z\checkpoint.json, distribution_artifact=pass
Archive: dist\releases\TraceUSB-P0-20260629T041500Z\TraceUSB-P0-20260629T041500Z.zip
SHA256: 64-character archive SHA256 from release_package output
Extract-and-relocate smoke: pass
Focused tests: passed
Full backend tests: passed
Secret scan: no real key hits
Docs updated: 21_PORTABLE_PACKAGING.md, 22_P0_STATUS_MATRIX.md
```

Do not mark the overall long-running TraceUSB goal complete; this slice advances it but does not finish the entire product objective.
