param(
    [string]$SourceHome = "dist\TraceUSB-portable",
    [string]$OutputRoot = "dist\releases",
    [string]$WorkRoot = "build\rs",
    [string]$ReleaseName = "",
    [string]$CheckpointPath = "logs\release_checkpoints\20260629T040614Z\checkpoint.json",
    [string]$CaseId = "",
    [switch]$SkipExtractSmoke,
    [switch]$RequireAgentRuntime,
    [switch]$SkipAgentRuntimeSmoke,
    [switch]$KeepWorkDir
)

$ErrorActionPreference = "Stop"

# Stable success evidence markers include:
# release_package_status=pass
# release_extract_smoke_status=pass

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

function Test-PathIsSameOrUnder {
    param(
        [string]$Candidate,
        [string]$Parent
    )
    $candidateFull = (Resolve-FullPath $Candidate).TrimEnd("\")
    $parentFull = (Resolve-FullPath $Parent).TrimEnd("\")
    return (
        $candidateFull.Equals($parentFull, [System.StringComparison]::OrdinalIgnoreCase) -or
        ($candidateFull + "\").StartsWith($parentFull + "\", [System.StringComparison]::OrdinalIgnoreCase)
    )
}

function Assert-PathsDisjoint {
    param(
        [string]$First,
        [string]$Second,
        [string]$Label
    )
    if (
        (Test-PathIsSameOrUnder -Candidate $First -Parent $Second) -or
        (Test-PathIsSameOrUnder -Candidate $Second -Parent $First)
    ) {
        throw "$Label paths must be disjoint. first=$First second=$Second"
    }
}

function Assert-NoReparseAncestors {
    param(
        [string]$PathValue,
        [string]$Label
    )

    $cursor = Resolve-FullPath $PathValue
    while ($cursor) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "$Label contains a reparse-point ancestor: $cursor"
            }
        }
        $parent = Split-Path -Parent $cursor
        if (-not $parent -or $parent.Equals($cursor, [System.StringComparison]::OrdinalIgnoreCase)) {
            break
        }
        $cursor = $parent
    }
}

function Remove-DirectorySafely {
    param(
        [string]$Target,
        [string]$AllowedParent,
        [string]$Label
    )

    $resolvedTarget = Assert-PathUnder -Child $Target -Parent $AllowedParent -Label $Label
    $resolvedAllowed = (Resolve-FullPath $AllowedParent).TrimEnd("\")

    if ($resolvedTarget.TrimEnd("\").Equals($resolvedAllowed, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label target refuses to delete the allowed parent itself: $resolvedTarget"
    }

    Assert-NoReparseAncestors -PathValue $resolvedTarget -Label $Label
    if (-not (Test-Path -LiteralPath $resolvedTarget)) {
        return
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

        return @{
            Lines = @($lines)
            ExitCode = $exitCode
        }
    }
    finally {
        Pop-Location
    }
}

function Get-FileSha256 {
    param([Parameter(Mandatory = $true)][string]$PathValue)

    $stream = $null
    $sha256 = $null
    try {
        $stream = [System.IO.File]::OpenRead($PathValue)
        $sha256 = [System.Security.Cryptography.SHA256]::Create()
        $hashBytes = $sha256.ComputeHash($stream)
        return ([System.BitConverter]::ToString($hashBytes)).Replace("-", "").ToLowerInvariant()
    }
    finally {
        if ($null -ne $sha256) {
            $sha256.Dispose()
        }
        if ($null -ne $stream) {
            $stream.Dispose()
        }
    }
}

function Get-TextSha256 {
    param([string]$TextValue)

    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($TextValue)
        return ([System.BitConverter]::ToString($sha256.ComputeHash($bytes))).Replace("-", "").ToLowerInvariant()
    }
    finally {
        $sha256.Dispose()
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

function Assert-FileExists {
    param(
        [string]$PathValue,
        [string]$Label
    )

    if (-not (Test-Path -LiteralPath $PathValue -PathType Leaf)) {
        throw "$Label file is missing: $PathValue"
    }
}

function Open-ZipArchive {
    param([string]$ZipPath)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    return [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
}

function Normalize-ZipEntryName {
    param([string]$EntryName)
    return $EntryName.Replace("\", "/")
}

function Test-ZipContains {
    param(
        [string]$ZipPath,
        [string]$EntryName
    )

    $archive = Open-ZipArchive -ZipPath $ZipPath
    try {
        $expected = Normalize-ZipEntryName -EntryName $EntryName
        return [bool](
            $archive.Entries |
                Where-Object { (Normalize-ZipEntryName -EntryName $_.FullName) -eq $expected } |
                Select-Object -First 1
        )
    }
    finally {
        $archive.Dispose()
    }
}

function Test-ZipContainsPrefix {
    param(
        [string]$ZipPath,
        [string]$Prefix
    )

    $archive = Open-ZipArchive -ZipPath $ZipPath
    try {
        $expectedPrefix = Normalize-ZipEntryName -EntryName $Prefix
        return [bool](
            $archive.Entries |
                Where-Object {
                    (Normalize-ZipEntryName -EntryName $_.FullName).StartsWith(
                        $expectedPrefix,
                        [System.StringComparison]::OrdinalIgnoreCase
                    )
                } |
                Select-Object -First 1
        )
    }
    finally {
        $archive.Dispose()
    }
}

function Get-ZipFileCount {
    param([string]$ZipPath)

    $archive = Open-ZipArchive -ZipPath $ZipPath
    try {
        return @($archive.Entries | Where-Object { $_.Name }).Count
    }
    finally {
        $archive.Dispose()
    }
}

function Write-JsonNoBom {
    param(
        [string]$PathValue,
        [object]$Value
    )

    $json = $Value | ConvertTo-Json -Depth 8
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($PathValue, $json + [Environment]::NewLine, $utf8NoBom)
}

function Write-ReleaseMarkdown {
    param(
        [string]$PathValue,
        [string]$ReleaseNameValue,
        [string]$CreatedAtUtcValue,
        [string]$ArchivePathValue,
        [string]$ArchiveSha256Value,
        [string]$CheckpointPathValue,
        [string]$CheckpointConclusionValue,
        [string]$ExtractSmokeStatusValue
    )

    $lines = @(
        "# TraceUSB P0 Release Manifest",
        "",
        ("- Release: {0}" -f $ReleaseNameValue),
        ("- Created UTC: {0}" -f $CreatedAtUtcValue),
        ("- Archive: {0}" -f $ArchivePathValue),
        ("- Archive SHA256: {0}" -f $ArchiveSha256Value),
        ("- Checkpoint: {0}" -f $CheckpointPathValue),
        ("- Checkpoint conclusion: {0}" -f $CheckpointConclusionValue),
        "- Runtime: embedded",
        ("- Extract smoke: {0}" -f $ExtractSmokeStatusValue)
    )
    Set-Content -LiteralPath $PathValue -Value $lines -Encoding UTF8
}

function Get-RelativePathCompat {
    param(
        [string]$BasePath,
        [string]$TargetPath
    )
    $baseFull = (Resolve-FullPath $BasePath).TrimEnd("\") + "\"
    $targetFull = Resolve-FullPath $TargetPath
    $baseUri = New-Object System.Uri($baseFull)
    $targetUri = New-Object System.Uri($targetFull)
    return [System.Uri]::UnescapeDataString($baseUri.MakeRelativeUri($targetUri).ToString())
}

function New-PlaceholderDirectory {
    param([string]$PathValue)
    New-Item -ItemType Directory -Force -Path $PathValue | Out-Null
    Set-Content -LiteralPath (Join-Path $PathValue ".keep") -Value "TraceUSB portable runtime placeholder." -Encoding UTF8
}

function Write-PackageManifest {
    param([string]$PackageHome)
    $manifestDir = Join-Path $PackageHome "manifests"
    New-Item -ItemType Directory -Force -Path $manifestDir | Out-Null
    $manifestPath = Join-Path $manifestDir "package_manifest.sha256"
    $manifestFull = Resolve-FullPath $manifestPath
    $entries = Get-ChildItem -LiteralPath $PackageHome -File -Recurse -Force |
        Where-Object { (Resolve-FullPath $_.FullName) -ne $manifestFull } |
        Sort-Object FullName |
        ForEach-Object {
            $relativePath = (Get-RelativePathCompat -BasePath $PackageHome -TargetPath $_.FullName).Replace("\", "/")
            $hash = Get-FileSha256 -PathValue $_.FullName
            "$hash  $relativePath"
        }
    Set-Content -LiteralPath $manifestPath -Value $entries -Encoding UTF8
}

function Assert-NoReparsePoints {
    param(
        [string]$Root,
        [string]$Label
    )
    $items = @((Get-Item -LiteralPath $Root -Force)) + @(Get-ChildItem -LiteralPath $Root -Recurse -Force -ErrorAction Stop)
    $reparse = $items | Where-Object { ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 } | Select-Object -First 1
    if ($reparse) {
        throw "$Label contains a reparse point: $($reparse.FullName)"
    }
}

function Copy-ReleaseDirectory {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$StagingHome
    )
    if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
        throw "Static release source directory is missing: $Source"
    }
    Assert-NoReparseAncestors -PathValue $Source -Label "Static release source"
    Assert-NoReparsePoints -Root $Source -Label "Static release source"
    Assert-PathUnder -Child $Destination -Parent $StagingHome -Label "static release destination" | Out-Null
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    Copy-Item -LiteralPath $Source -Destination $Destination -Recurse -Force
}

function Copy-ReleaseFile {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$StagingHome
    )
    Assert-NoReparseAncestors -PathValue $Source -Label "Static release source"
    Assert-FileExists -PathValue $Source -Label "Static release source"
    if ((Get-Item -LiteralPath $Source -Force).Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        throw "Static release source is a reparse point: $Source"
    }
    Assert-PathUnder -Child $Destination -Parent $StagingHome -Label "static release destination" | Out-Null
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
}

function Copy-ReleaseStaticLayout {
    param(
        [string]$SourceHome,
        [string]$StagingHome,
        [switch]$IncludeAgentRuntime
    )
    foreach ($relativePath in @(
        "TraceUSB.exe",
        "AGENTS.md",
        "README_PORTABLE.md",
        "backend\pyproject.toml",
        "config\local.env.example"
    )) {
        Copy-ReleaseFile `
            -Source (Join-Path $SourceHome $relativePath) `
            -Destination (Join-Path $StagingHome $relativePath) `
            -StagingHome $StagingHome
    }
    foreach ($relativePath in @(
        "backend\app",
        "frontend\dist",
        "launcher",
        "scripts",
        "packaging",
        "samples",
        "templates",
        "docs\design",
        "runtime\python"
    )) {
        Copy-ReleaseDirectory `
            -Source (Join-Path $SourceHome $relativePath) `
            -Destination (Join-Path $StagingHome $relativePath) `
            -StagingHome $StagingHome
    }
    foreach ($directory in @("cases", "exports", "audit", "logs", "tools", "playbooks", "rules", "models", "quarantine", "manifests")) {
        New-PlaceholderDirectory -PathValue (Join-Path $StagingHome $directory)
    }
    if ($IncludeAgentRuntime) {
        $lockSource = Join-Path $SourceHome "runtime\agent\codex-source.lock.json"
        $configSource = Join-Path $SourceHome "runtime\agent\config\traceusb-runtime.toml"
        Assert-FileExists -PathValue $lockSource -Label "Agent runtime source lock"
        $sourceLock = Get-Content -LiteralPath $lockSource -Raw -Encoding UTF8 | ConvertFrom-Json
        $commit = [string]$sourceLock.commit
        if ($commit -notmatch '^[0-9a-f]{40}$') {
            throw "Agent runtime source lock commit must be a full lowercase SHA."
        }
        Copy-ReleaseFile -Source $lockSource -Destination (Join-Path $StagingHome "runtime\agent\codex-source.lock.json") -StagingHome $StagingHome
        Copy-ReleaseFile -Source $configSource -Destination (Join-Path $StagingHome "runtime\agent\config\traceusb-runtime.toml") -StagingHome $StagingHome
        foreach ($relativePath in @(
            "traceusb-agent-runtime.exe",
            "component.json",
            "licenses\LICENSE",
            "licenses\NOTICE"
        )) {
            Copy-ReleaseFile `
                -Source (Join-Path $SourceHome "runtime\agent\$commit\$relativePath") `
                -Destination (Join-Path $StagingHome "runtime\agent\$commit\$relativePath") `
                -StagingHome $StagingHome
        }
    }
}

function Assert-NoForbiddenReleaseFiles {
    param([string]$PackageHome)
    Assert-NoReparsePoints -Root $PackageHome -Label "Release staging"
    $forbiddenDirectoryNames = @(
        ".cache",
        ".codex",
        "cache",
        "caches",
        "codex-home",
        "credential",
        "credentials",
        "session",
        "sessions",
        "token",
        "tokens"
    )
    $forbiddenDirectory = Get-ChildItem -LiteralPath $PackageHome -Directory -Recurse -Force | Where-Object {
        $_.Name.ToLowerInvariant() -in $forbiddenDirectoryNames
    } | Select-Object -First 1
    if ($forbiddenDirectory) {
        throw "Release staging contains forbidden runtime or credential state: $($forbiddenDirectory.FullName)"
    }
    $forbidden = Get-ChildItem -LiteralPath $PackageHome -File -Recurse -Force | Where-Object {
        $name = $_.Name.ToLowerInvariant()
        $relative = (Get-RelativePathCompat -BasePath $PackageHome -TargetPath $_.FullName).Replace("\", "/").ToLowerInvariant()
        $segments = @($relative.Split("/"))
        $directorySegments = @($segments | Select-Object -SkipLast 1)
        $name -in @("auth.json", "local.env", "runtime_settings.json") -or
            $name -in @(
                "credential.json",
                "credentials.json",
                "token.json",
                "tokens.json",
                "session.json",
                "session.db",
                "session.sqlite",
                "session.sqlite3"
            ) -or
            ($directorySegments | Where-Object {
                $_ -in $forbiddenDirectoryNames
            } | Select-Object -First 1)
    } | Select-Object -First 1
    if ($forbidden) {
        throw "Release staging contains forbidden runtime or credential state: $($forbidden.FullName)"
    }
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
if ($RequireAgentRuntime -and ($SkipExtractSmoke -or $SkipAgentRuntimeSmoke)) {
    throw "RequireAgentRuntime requires both extracted-package relocation smoke and real Agent Runtime launcher smoke."
}
$sourceFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $SourceHome
$outputRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $OutputRoot
$workRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $WorkRoot
$checkpointFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $CheckpointPath
Assert-NoReparseAncestors -PathValue $sourceFull -Label "release source home"
Assert-NoReparseAncestors -PathValue $checkpointFull -Label "release checkpoint"
Assert-PathsDisjoint -First $sourceFull -Second $outputRootFull -Label "SourceHome/OutputRoot"
Assert-PathsDisjoint -First $sourceFull -Second $workRootFull -Label "SourceHome/WorkRoot"
Assert-PathsDisjoint -First $sourceFull -Second $checkpointFull -Label "SourceHome/CheckpointPath"
Assert-PathsDisjoint -First $outputRootFull -Second $workRootFull -Label "OutputRoot/WorkRoot"
$createdAtUtc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
if (-not $ReleaseName) {
    $ReleaseName = "TraceUSB-P0-$((Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))"
}
if (
    $ReleaseName -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$' -or
    $ReleaseName -in @('.', '..') -or
    $ReleaseName.EndsWith('.', [System.StringComparison]::Ordinal) -or
    $ReleaseName -match '^(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)' -or
    [System.IO.Path]::GetFileName($ReleaseName) -ne $ReleaseName
) {
    throw "ReleaseName must be a single safe directory leaf."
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
if (Test-Path -LiteralPath (Join-Path $sourceFull "config\local.env") -PathType Leaf) {
    throw "Refusing to package config\local.env."
}
if (Get-ChildItem -LiteralPath $sourceFull -File -Recurse -Force -Filter "auth.json" -ErrorAction SilentlyContinue | Select-Object -First 1) {
    throw "Refusing to package auth.json."
}

$releaseDir = Join-Path $outputRootFull $ReleaseName
$workLeaf = "w-$((Get-TextSha256 -TextValue $ReleaseName).Substring(0, 12))"
$workDir = Join-Path $workRootFull $workLeaf
$stagingRoot = Join-Path $workDir "s"
$stagingHome = Join-Path $stagingRoot "TraceUSB-portable"
$archivePath = Join-Path $releaseDir "$ReleaseName.zip"
$shaPath = Join-Path $releaseDir "$ReleaseName.zip.sha256"
$manifestJsonPath = Join-Path $releaseDir "release_manifest.json"
$manifestMarkdownPath = Join-Path $releaseDir "release_manifest.md"
$extractRoot = Join-Path $workDir "e"
$expandedExtractedHome = Join-Path $extractRoot "TraceUSB-portable"
# Keep the actual launcher home short. The Codex CLI-derived Runtime creates a
# Case/run-scoped session JSONL below TRACEUSB_HOME and pinned Windows builds
# still encounter legacy MAX_PATH behavior when the release name is repeated
# in the internal work path.
$actualExtractedHome = Join-Path $workDir "x"
$extractSmokePath = Join-Path $releaseDir "release-extract-smoke.txt"
$agentRuntimeSmokePath = Join-Path $releaseDir "agent-runtime-smoke.txt"
# Keep the probe root short: terminal Artifact atomic temp names must remain
# below the legacy Windows MAX_PATH boundary on Windows 10 targets.
$agentRuntimeEvidenceRoot = Join-Path $workDir "ar"

if (
    (Test-PathIsSameOrUnder -Candidate $checkpointFull -Parent $releaseDir) -or
    (Test-PathIsSameOrUnder -Candidate $checkpointFull -Parent $workDir)
) {
    throw "Release checkpoint must be outside the release output and work directories."
}

Assert-PathUnder -Child $releaseDir -Parent $outputRootFull -Label "release output" | Out-Null
Assert-PathUnder -Child $workDir -Parent $workRootFull -Label "release work" | Out-Null
Assert-NoReparseAncestors -PathValue $outputRootFull -Label "release output root"
Assert-NoReparseAncestors -PathValue $workRootFull -Label "release work root"
New-Item -ItemType Directory -Force -Path $outputRootFull | Out-Null
New-Item -ItemType Directory -Force -Path $workRootFull | Out-Null
if ($RequireAgentRuntime -and $workDir.Length -gt 72) {
    throw "Agent Runtime release work path is too long for the Windows session-path budget. Use a shorter -WorkRoot. work=$workDir"
}
Remove-DirectorySafely -Target $releaseDir -AllowedParent $outputRootFull -Label "release output"
Remove-DirectorySafely -Target $workDir -AllowedParent $workRootFull -Label "release work"
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
New-Item -ItemType Directory -Force -Path $stagingHome | Out-Null

$sourceManifestResult = Invoke-NativeCapture -FilePath "python" -ArgumentList @(
    "scripts\verify_package_manifest.py",
    "--home",
    $sourceFull
) -WorkingDirectory $repoRoot
$sourceManifestKeys = ConvertFrom-KeyValueLines -Lines $sourceManifestResult.Lines
if ($sourceManifestResult.ExitCode -ne 0 -or [string]$sourceManifestKeys["manifest_verified"] -ne "True") {
    throw "Source package manifest verification failed."
}

Copy-ReleaseStaticLayout -SourceHome $sourceFull -StagingHome $stagingHome -IncludeAgentRuntime:$RequireAgentRuntime
Remove-GeneratedPythonCache -PackageHome $stagingHome
Assert-NoForbiddenReleaseFiles -PackageHome $stagingHome
Write-PackageManifest -PackageHome $stagingHome

$manifestResult = Invoke-NativeCapture -FilePath "python" -ArgumentList @(
    "scripts\verify_package_manifest.py",
    "--home",
    $stagingHome,
    "--strict-extra-files"
) -WorkingDirectory $repoRoot
$manifestText = $manifestResult.Lines -join [Environment]::NewLine
$manifestKeys = ConvertFrom-KeyValueLines -Lines $manifestResult.Lines
if ($manifestResult.ExitCode -ne 0 -or [string]$manifestKeys["manifest_verified"] -ne "True") {
    throw "Staging package manifest verification failed.`n$manifestText"
}

$agentRuntimeComponent = $null
if ($RequireAgentRuntime) {
    $componentVerificationPath = Join-Path $workDir "agent-runtime-component.json"
    $componentResult = Invoke-NativeCapture -FilePath (Join-Path $stagingHome "runtime\python\python.exe") -ArgumentList @(
        "scripts\verify_agent_runtime_component.py",
        "--home", $stagingHome,
        "--output-json", $componentVerificationPath,
        "--strict-package-scan",
        "--secret-env", "MiniMax_API_KEY",
        "--secret-env", "OPENAI_API_KEY",
        "--secret-env", "ANTHROPIC_API_KEY",
        "--secret-env", "TRACEUSB_MCP_CAPABILITY"
    ) -WorkingDirectory $stagingHome
    if ($componentResult.ExitCode -ne 0) {
        throw "Staging Agent Runtime component verification failed."
    }
    $agentRuntimeComponent = Get-Content -LiteralPath $componentVerificationPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($agentRuntimeComponent.status -ne "pass") {
        throw "Staging Agent Runtime component verification did not pass."
    }
}

Compress-Archive -LiteralPath $stagingHome -DestinationPath $archivePath -Force
$archiveSha256 = Get-FileSha256 -PathValue $archivePath
Set-Content -LiteralPath $shaPath -Value "$archiveSha256  $ReleaseName.zip" -Encoding ASCII

$containsTraceUsbExe = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/TraceUSB.exe"
$containsEmbeddedPython = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/python/python.exe"
$containsDistReleases = Test-ZipContainsPrefix -ZipPath $archivePath -Prefix "TraceUSB-portable/dist/releases/"
$containsAgentRuntime = $false
$containsAgentRuntimeComponent = $false
$containsAgentRuntimeLicense = $false
if ($RequireAgentRuntime) {
    $agentCommit = [string]$agentRuntimeComponent.source_commit
    $containsAgentRuntime = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/agent/$agentCommit/traceusb-agent-runtime.exe"
    $containsAgentRuntimeComponent = Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/agent/$agentCommit/component.json"
    $containsAgentRuntimeLicense = (
        (Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/agent/$agentCommit/licenses/LICENSE") -and
        (Test-ZipContains -ZipPath $archivePath -EntryName "TraceUSB-portable/runtime/agent/$agentCommit/licenses/NOTICE")
    )
}
if (-not $containsTraceUsbExe) {
    throw "Archive does not contain TraceUSB.exe."
}
if (-not $containsEmbeddedPython) {
    throw "Archive does not contain embedded runtime/python/python.exe."
}
if ($containsDistReleases) {
    throw "Archive unexpectedly contains dist/releases."
}
if ($RequireAgentRuntime -and -not ($containsAgentRuntime -and $containsAgentRuntimeComponent -and $containsAgentRuntimeLicense)) {
    throw "Archive does not contain the complete versioned Agent Runtime sidecar."
}

New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null
Expand-Archive -LiteralPath $archivePath -DestinationPath $extractRoot -Force
Assert-FileExists -PathValue (Join-Path $expandedExtractedHome "TraceUSB.exe") -Label "Expanded TraceUSB launcher"
Move-Item -LiteralPath $expandedExtractedHome -Destination $actualExtractedHome
Remove-DirectorySafely -Target $extractRoot -AllowedParent $workDir -Label "empty release extract root"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "TraceUSB.exe") -Label "Extracted TraceUSB launcher"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "runtime\python\python.exe") -Label "Extracted embedded Python"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "manifests\package_manifest.sha256") -Label "Extracted package manifest"
Assert-FileExists -PathValue (Join-Path $actualExtractedHome "config\local.env.example") -Label "Extracted local.env.example"
if ($RequireAgentRuntime) {
    Assert-FileExists -PathValue (Join-Path $actualExtractedHome "runtime\agent\$agentCommit\traceusb-agent-runtime.exe") -Label "Extracted Agent Runtime sidecar"
    Assert-FileExists -PathValue (Join-Path $actualExtractedHome "runtime\agent\$agentCommit\component.json") -Label "Extracted Agent Runtime component"
}

$extractSmokeStatus = "skipped"
if (-not $SkipExtractSmoke) {
    $relocationWork = Join-Path $workRootFull "r"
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

$agentRuntimeSmokeStatus = "not_required"
if ($RequireAgentRuntime) {
    $agentRuntimeSmokeStatus = "skipped"
    if (-not $SkipExtractSmoke -and -not $SkipAgentRuntimeSmoke) {
        $agentRuntimeSmokeResult = Invoke-NativeCapture -FilePath "powershell" -ArgumentList @(
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            (Join-Path $actualExtractedHome "scripts\smoke_agent_runtime.ps1"),
            "-Home",
            $actualExtractedHome,
            "-ProbeRoot",
            $agentRuntimeEvidenceRoot,
            "-OutputPath",
            $agentRuntimeSmokePath,
            "-TimeoutSeconds",
            "120"
        ) -WorkingDirectory $actualExtractedHome
        if ($agentRuntimeSmokeResult.ExitCode -ne 0) {
            $agentRuntimeSmokeStatus = "fail"
            throw "Extracted Agent Runtime real launcher smoke failed with exit code $($agentRuntimeSmokeResult.ExitCode)."
        }
        $agentRuntimeSmokeKeys = ConvertFrom-KeyValueLines -Lines $agentRuntimeSmokeResult.Lines
        if ([string]$agentRuntimeSmokeKeys["agent_runtime_smoke_status"] -ne "pass") {
            $agentRuntimeSmokeStatus = "fail"
            throw "Extracted Agent Runtime real launcher smoke did not emit pass."
        }
        $agentRuntimeSmokeStatus = "pass"
    }
}

Assert-NoForbiddenReleaseFiles -PackageHome $releaseDir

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
    agent_runtime = [ordered]@{
        required = [bool]$RequireAgentRuntime
        source_commit = $(if ($agentRuntimeComponent) { [string]$agentRuntimeComponent.source_commit } else { $null })
        binary_sha256 = $(if ($agentRuntimeComponent) { [string]$agentRuntimeComponent.binary_sha256 } else { $null })
        component_manifest_sha256 = $(if ($agentRuntimeComponent) { Get-FileSha256 -PathValue ([string]$agentRuntimeComponent.component_manifest_path) } else { $null })
        component_manifest_valid = $(if ($agentRuntimeComponent) { [bool]$agentRuntimeComponent.agent_runtime_component_manifest_valid } else { $false })
        license_bundle_present = $(if ($agentRuntimeComponent) { [bool]$agentRuntimeComponent.agent_runtime_license_bundle_present } else { $false })
        real_launcher_smoke = $agentRuntimeSmokeStatus
        smoke_output_path = $agentRuntimeSmokePath
    }
    extract_smoke = [ordered]@{
        enabled = -not [bool]$SkipExtractSmoke
        status = $extractSmokeStatus
        output_path = $extractSmokePath
    }
}
Write-JsonNoBom -PathValue $manifestJsonPath -Value $releaseManifest
Write-ReleaseMarkdown `
    -PathValue $manifestMarkdownPath `
    -ReleaseNameValue $ReleaseName `
    -CreatedAtUtcValue $createdAtUtc `
    -ArchivePathValue $archivePath `
    -ArchiveSha256Value $archiveSha256 `
    -CheckpointPathValue $CheckpointPath `
    -CheckpointConclusionValue ([string]$checkpointPayload.conclusion) `
    -ExtractSmokeStatusValue $extractSmokeStatus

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
Write-Output "release_archive_contains_agent_runtime=$containsAgentRuntime"
Write-Output "release_archive_contains_agent_runtime_component=$containsAgentRuntimeComponent"
Write-Output "release_archive_contains_agent_runtime_license=$containsAgentRuntimeLicense"
Write-Output "release_extract_smoke_status=$extractSmokeStatus"
Write-Output "release_extract_smoke_output=$extractSmokePath"
Write-Output "release_agent_runtime_smoke_status=$agentRuntimeSmokeStatus"
Write-Output "release_agent_runtime_smoke_output=$agentRuntimeSmokePath"
Write-Output "release_cleanup_completed=$cleanupCompleted"
