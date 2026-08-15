param(
    [string]$SourceHome = "dist\TraceUSB-portable",
    [string]$WorkRoot = "build\rs",
    [string]$CaseId = "",
    [string]$PreferredDriveLetter = "R:",
    [string]$OutputPath = "",
    [switch]$KeepRelocatedCopy
)

$ErrorActionPreference = "Stop"

# Stable evidence modes for text-level contract tests:
# relocation_mode=subst
# relocation_mode=directory

$script:OutputLines = New-Object System.Collections.Generic.List[string]

function Write-EvidenceLine {
    param([string]$Line)

    $script:OutputLines.Add($Line) | Out-Null
    Write-Output $Line
}

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
}

function Resolve-RepoPath {
    param(
        [string]$RepoRoot,
        [string]$PathValue
    )

    if ([System.IO.Path]::IsPathRooted($PathValue)) {
        return Resolve-FullPath $PathValue
    }
    return Resolve-FullPath (Join-Path $RepoRoot $PathValue)
}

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

function Remove-FileSafely {
    param(
        [string]$Target,
        [string]$AllowedParent,
        [string]$Label
    )

    if (-not (Test-Path -LiteralPath $Target -PathType Leaf)) {
        return
    }

    $resolvedTarget = Assert-PathUnder -Child $Target -Parent $AllowedParent -Label $Label
    Remove-Item -LiteralPath $resolvedTarget -Force
}

function Remove-GeneratedPythonCache {
    param([string]$PackageHome)

    $cacheFilePatterns = @("*.pyc", "*.pyo")
    foreach ($pattern in $cacheFilePatterns) {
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

function Invoke-SmokePortable {
    param(
        [string[]]$ArgumentList,
        [string]$WorkingDirectory
    )

    Push-Location $WorkingDirectory
    try {
        $previousErrorActionPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            $global:LASTEXITCODE = $null
            $lines = & python @ArgumentList 2>&1 | ForEach-Object {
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

        return @{
            Lines = @($lines)
            ExitCode = $exitCode
        }
    }
    finally {
        Pop-Location
    }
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

function Normalize-DriveLetter {
    param([string]$DriveLetter)

    $letter = $DriveLetter.Trim().TrimEnd("\").TrimEnd(":")
    if ($letter.Length -ne 1) {
        return ""
    }
    return "$($letter.ToUpperInvariant()):"
}

function Test-DriveAvailable {
    param([string]$DriveLetter)

    $normalized = Normalize-DriveLetter $DriveLetter
    if (-not $normalized) {
        return $false
    }
    $driveRoot = "${normalized}\"
    return -not (Test-Path -LiteralPath $driveRoot)
}

function Get-AvailableDriveLetter {
    param([string]$PreferredDriveLetter)

    $preferred = Normalize-DriveLetter $PreferredDriveLetter
    if ($preferred -and (Test-DriveAvailable $preferred)) {
        return $preferred
    }

    foreach ($letter in @("R:", "S:", "T:", "U:", "V:", "W:", "X:", "Y:", "Z:")) {
        if (Test-DriveAvailable $letter) {
            return $letter
        }
    }

    return ""
}

function Test-SourceResidueScanCandidate {
    param(
        [System.IO.FileInfo]$File,
        [string]$CaseDir
    )

    $fileFull = Resolve-FullPath $File.FullName
    $caseFull = (Resolve-FullPath $CaseDir).TrimEnd("\") + "\"
    if (-not $fileFull.StartsWith($caseFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }

    $relative = $fileFull.Substring($caseFull.Length).Replace("\", "/")

    # Quick Triage captures live process command lines. During relocation smoke,
    # that expected artifact can include the test harness -SourceHome argument.
    if ($relative -match "^evidence/commands/QT-.+-05-processes\.stdout\.txt$") {
        return $false
    }

    return $true
}

function Find-SourcePathResidue {
    param(
        [string]$CaseDir,
        [string]$SourceHome
    )

    if (-not (Test-Path -LiteralPath $CaseDir -PathType Container)) {
        return $false
    }

    $sourceNeedle = Resolve-FullPath $SourceHome
    $needles = @($sourceNeedle, $sourceNeedle.Replace("\", "\\"))
    $textExtensions = @(".txt", ".json", ".md", ".csv", ".log")
    $files = Get-ChildItem -LiteralPath $CaseDir -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $textExtensions -contains $_.Extension.ToLowerInvariant() }

    foreach ($file in $files) {
        if (-not (Test-SourceResidueScanCandidate -File $file -CaseDir $CaseDir)) {
            continue
        }

        try {
            $content = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8 -ErrorAction Stop
        }
        catch {
            continue
        }
        if ($null -eq $content) {
            continue
        }

        foreach ($needle in $needles) {
            if ($content.IndexOf($needle, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
                return $true
            }
        }
    }

    return $false
}

function Test-RelPathUnderCase {
    param(
        [string]$RelPath,
        [string]$CaseId
    )

    if (-not $RelPath) {
        return $false
    }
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

function Save-OutputLog {
    param(
        [string]$RepoRoot,
        [string]$PathValue
    )

    if (-not $PathValue) {
        return
    }

    $outputFull = Resolve-RepoPath -RepoRoot $RepoRoot -PathValue $PathValue
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outputFull) | Out-Null
    Set-Content -LiteralPath $outputFull -Value $script:OutputLines -Encoding UTF8
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$sourceFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $SourceHome
$workRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $WorkRoot
$relocatedFull = Join-Path $workRootFull "TraceUSB-portable-relocated"
if (-not $CaseId) {
    $CaseId = "CASE-$((Get-Date).ToUniversalTime().ToString('yyyyMMdd'))-RELOCATION-SMOKE"
}

if (-not (Test-Path -LiteralPath $sourceFull -PathType Container)) {
    throw "Source portable home not found: $sourceFull"
}

New-Item -ItemType Directory -Force -Path $workRootFull | Out-Null
Remove-DirectorySafely -Target $relocatedFull -AllowedParent $workRootFull -Label "relocated copy"
New-Item -ItemType Directory -Force -Path $relocatedFull | Out-Null
Get-ChildItem -LiteralPath $sourceFull -Force | Copy-Item -Destination $relocatedFull -Recurse -Force
Remove-GeneratedPythonCache -PackageHome $relocatedFull

$substDrive = Get-AvailableDriveLetter -PreferredDriveLetter $PreferredDriveLetter
$substCreated = $false
$relocatedHome = Resolve-FullPath $relocatedFull
$relocationMode = "directory"
$cleanupCompleted = $false
$failed = $false

try {
    if ($substDrive) {
        try {
            $global:LASTEXITCODE = $null
            & subst $substDrive $relocatedFull 2>$null
            if ($LASTEXITCODE -eq 0) {
                $substCreated = $true
                $relocationMode = "subst"
                $relocatedHome = "${substDrive}\"
            }
        }
        catch {
            $substCreated = $false
            $relocationMode = "directory"
            $relocatedHome = Resolve-FullPath $relocatedFull
        }
    }

    $smokeArgs = @(
        "scripts\smoke_portable.py",
        "--home", $relocatedHome,
        "--require-embedded-runtime",
        "--keep-case",
        "--case-id", $CaseId
    )
    $smokeResult = Invoke-SmokePortable -ArgumentList $smokeArgs -WorkingDirectory $repoRoot
    $smokeLines = @($smokeResult.Lines)
    $smokeExitCode = [int]$smokeResult.ExitCode
    foreach ($line in $smokeLines) {
        Write-EvidenceLine ([string]$line)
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
    Assert-KeyEquals -Values $values -Key "command_abs_paths_under_cases" -Expected "True"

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

    Write-EvidenceLine "relocation_smoke_status=pass"
    Write-EvidenceLine "relocation_mode=$relocationMode"
    Write-EvidenceLine "relocation_source_home=$sourceFull"
    Write-EvidenceLine "relocation_home=$relocatedHome"
    Write-EvidenceLine "relocation_case_id=$CaseId"
    Write-EvidenceLine "relocation_runtime_kind=$($values["runtime_kind"])"
    Write-EvidenceLine "relocation_runtime_is_embedded=$($values["runtime_is_embedded"])"
    Write-EvidenceLine "relocation_manifest_verified=$($values["manifest_verified"])"
    Write-EvidenceLine "relocation_settings_home_matches=$($values["settings_home_matches"])"
    Write-EvidenceLine "relocation_settings_cases_root_matches=$($values["settings_cases_root_matches"])"
    Write-EvidenceLine "relocation_command_abs_paths_exist=$($values["command_abs_paths_exist"])"
    Write-EvidenceLine "relocation_command_abs_paths_under_relocated_home=$commandAbsUnderRelocated"
    Write-EvidenceLine "relocation_command_rel_paths_under_cases=True"
    Write-EvidenceLine "relocation_source_path_residue_found=False"
}
catch {
    $failed = $true
    Write-EvidenceLine "relocation_smoke_status=fail"
    Write-EvidenceLine "relocation_error=$($_.Exception.Message)"
    throw
}
finally {
    if ($substCreated) {
        & subst $substDrive /D | Out-Null
    }
    if (-not $KeepRelocatedCopy -and (Test-Path -LiteralPath $relocatedFull)) {
        Remove-DirectorySafely -Target $relocatedFull -AllowedParent $workRootFull -Label "relocated copy"
    }
    $cleanupCompleted = -not (Test-Path -LiteralPath $relocatedFull)
    Write-EvidenceLine "relocation_cleanup_completed=$cleanupCompleted"
    Save-OutputLog -RepoRoot $repoRoot -PathValue $OutputPath
}

if ($failed) {
    exit 1
}
