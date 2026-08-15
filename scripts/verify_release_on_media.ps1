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

$ErrorActionPreference = "Stop"

# Stable success evidence markers include:
# media_verify_status=pass
# media_archive_sha256_matches_manifest=True
# media_final_provenance_status=pass|unknown
# media_package_manifest_verified=True
# media_settings_home_matches=True
# media_cleanup_completed=True

$script:OutputLines = New-Object System.Collections.Generic.List[string]
$script:BackendProcess = $null
$script:ExtractedWorkDir = ""
$script:CleanupAllowedParent = ""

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

    if (-not $PathValue) {
        return ""
    }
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
        throw "$Label refuses to delete the allowed parent itself: $resolvedTarget"
    }

    Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
}

function Save-OutputLog {
    param([string]$PathValue)

    if (-not $PathValue) {
        return
    }

    $outputFull = Resolve-RepoPath -RepoRoot (Get-Location).Path -PathValue $PathValue
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outputFull) | Out-Null
    Set-Content -LiteralPath $outputFull -Value $script:OutputLines -Encoding UTF8
}

function Read-JsonFile {
    param([string]$PathValue)

    return Get-Content -LiteralPath $PathValue -Raw -Encoding UTF8 | ConvertFrom-Json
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

function Test-ReleaseFinalProvenance {
    param(
        [string]$ReleaseDirectory,
        [string]$ManifestPath,
        [object]$ReleaseManifest,
        [string]$ArchiveSha256
    )

    $provenancePath = Join-Path $ReleaseDirectory "release_final_provenance.json"
    $provenanceMarkdownPath = Join-Path $ReleaseDirectory "release_final_provenance.md"
    if (-not (Test-Path -LiteralPath $provenancePath -PathType Leaf)) {
        return [ordered]@{
            Present = $false
            Status = "unknown"
            SchemaValid = "skipped"
            ReleaseNameMatches = "skipped"
            ManifestSha256Matches = "skipped"
            ArchiveSha256Matches = "skipped"
            FinalConclusion = "skipped"
            SupersedesManifestCheckpoint = "skipped"
            MarkdownPresent = "skipped"
        }
    }

    try {
        $provenance = Read-JsonFile -PathValue $provenancePath
    }
    catch {
        throw "release_final_provenance.json could not be parsed: $($_.Exception.Message)"
    }

    $expectedArchiveSha256 = $ArchiveSha256.ToLowerInvariant()
    $manifestSha256 = Get-FileSha256 -PathValue $ManifestPath
    $schemaValid = [string]$provenance.schema_version -eq "traceusb.release_provenance.v1"
    $releaseNameMatches = [string]$provenance.release_name -eq [string]$ReleaseManifest.release_name
    $manifestSha256Matches = ([string]$provenance.release_manifest_sha256).ToLowerInvariant() -eq $manifestSha256
    $archiveSha256Matches = (
        ([string]$provenance.archive_sha256).ToLowerInvariant() -eq $expectedArchiveSha256 `
            -and ([string]$provenance.archive_actual_sha256).ToLowerInvariant() -eq $expectedArchiveSha256 `
            -and $provenance.archive_sha256_matches_manifest -eq $true
    )
    $finalConclusion = [string]$provenance.final_checkpoint_conclusion
    $finalConclusionMatches = $finalConclusion -eq "release_candidate"
    $supersedesManifestCheckpoint = $provenance.final_checkpoint_supersedes_manifest_checkpoint -eq $true
    $markdownPresent = Test-Path -LiteralPath $provenanceMarkdownPath -PathType Leaf

    $failures = New-Object System.Collections.Generic.List[string]
    if (-not $schemaValid) { $failures.Add("schema_valid") | Out-Null }
    if (-not $releaseNameMatches) { $failures.Add("release_name_matches") | Out-Null }
    if (-not $manifestSha256Matches) { $failures.Add("manifest_sha256_matches") | Out-Null }
    if (-not $archiveSha256Matches) { $failures.Add("archive_sha256_matches") | Out-Null }
    if (-not $finalConclusionMatches) { $failures.Add("final_checkpoint_conclusion") | Out-Null }
    if (-not $supersedesManifestCheckpoint) { $failures.Add("supersedes_manifest_checkpoint") | Out-Null }
    if (-not $markdownPresent) { $failures.Add("markdown_present") | Out-Null }
    if ($failures.Count -gt 0) {
        throw "release_final_provenance.json validation failed: $($failures -join ',')"
    }

    return [ordered]@{
        Present = $true
        Status = "pass"
        SchemaValid = $schemaValid
        ReleaseNameMatches = $releaseNameMatches
        ManifestSha256Matches = $manifestSha256Matches
        ArchiveSha256Matches = $archiveSha256Matches
        FinalConclusion = $finalConclusion
        SupersedesManifestCheckpoint = $supersedesManifestCheckpoint
        MarkdownPresent = $markdownPresent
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

function Assert-DirectoryExists {
    param(
        [string]$PathValue,
        [string]$Label
    )

    if (-not (Test-Path -LiteralPath $PathValue -PathType Container)) {
        throw "$Label directory is missing: $PathValue"
    }
}

function Resolve-ReleaseManifestPath {
    param(
        [string]$Root,
        [string]$ReleaseDirectory,
        [string]$ManifestPath
    )

    if ($ManifestPath) {
        $resolved = Resolve-RepoPath -RepoRoot $Root -PathValue $ManifestPath
        Assert-FileExists -PathValue $resolved -Label "release_manifest.json"
        return $resolved
    }

    $releaseFull = if ($ReleaseDirectory) {
        Resolve-RepoPath -RepoRoot $Root -PathValue $ReleaseDirectory
    }
    else {
        Resolve-FullPath (Get-Location).Path
    }
    Assert-DirectoryExists -PathValue $releaseFull -Label "ReleaseDir"
    $candidate = Join-Path $releaseFull "release_manifest.json"
    Assert-FileExists -PathValue $candidate -Label "release_manifest.json"
    return $candidate
}

function Resolve-ReleaseArchivePath {
    param(
        [string]$Root,
        [string]$ReleaseDirectory,
        [string]$ArchivePathValue,
        [object]$ReleaseManifest
    )

    if ($ArchivePathValue) {
        $resolved = Resolve-RepoPath -RepoRoot $Root -PathValue $ArchivePathValue
        Assert-FileExists -PathValue $resolved -Label "Release archive"
        return $resolved
    }

    $releaseFull = if ($ReleaseDirectory) {
        Resolve-RepoPath -RepoRoot $Root -PathValue $ReleaseDirectory
    }
    else {
        Resolve-FullPath (Get-Location).Path
    }
    $releaseName = [string]$ReleaseManifest.release_name
    if ($releaseName) {
        $mediaLocalArchive = Join-Path $releaseFull "$releaseName.zip"
        if (Test-Path -LiteralPath $mediaLocalArchive -PathType Leaf) {
            return Resolve-FullPath $mediaLocalArchive
        }
    }

    $manifestArchivePath = [string]$ReleaseManifest.archive_path
    if ($manifestArchivePath -and (Test-Path -LiteralPath $manifestArchivePath -PathType Leaf)) {
        return Resolve-FullPath $manifestArchivePath
    }

    $zipFiles = @(Get-ChildItem -LiteralPath $releaseFull -File -Filter "*.zip" -ErrorAction SilentlyContinue)
    if ($zipFiles.Count -eq 1) {
        return Resolve-FullPath $zipFiles[0].FullName
    }

    throw "Could not resolve release archive path from release_manifest.json or ReleaseDir."
}

function Test-PortAvailable {
    param(
        [string]$HostValue,
        [int]$PortValue
    )

    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect($HostValue, $PortValue, $null, $null)
        $connected = $async.AsyncWaitHandle.WaitOne(500)
        if ($connected) {
            $client.EndConnect($async)
            return $false
        }
        return $true
    }
    catch {
        return $true
    }
    finally {
        $client.Close()
    }
}

function Wait-ForHealth {
    param(
        [string]$Url,
        [int]$TimeoutSecondsValue
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSecondsValue)
    $lastError = ""
    while ((Get-Date) -lt $deadline) {
        if ($script:BackendProcess -and $script:BackendProcess.HasExited) {
            throw "Backend exited before health became ready. exit_code=$($script:BackendProcess.ExitCode)"
        }
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ([int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 300) {
                return [int]$response.StatusCode
            }
        }
        catch {
            $lastError = $_.Exception.Message
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting for $Url. last_error=$lastError"
}

function Stop-BackendProcess {
    if ($null -eq $script:BackendProcess) {
        return $true
    }
    try {
        if (-not $script:BackendProcess.HasExited) {
            $script:BackendProcess.CloseMainWindow() | Out-Null
            Start-Sleep -Milliseconds 500
        }
        if (-not $script:BackendProcess.HasExited) {
            $script:BackendProcess.Kill()
        }
        $script:BackendProcess.WaitForExit(5000) | Out-Null
        return $script:BackendProcess.HasExited
    }
    catch {
        return $false
    }
}

try {
    $root = Resolve-FullPath (Get-Location).Path
    $manifestPath = Resolve-ReleaseManifestPath `
        -Root $root `
        -ReleaseDirectory $ReleaseDir `
        -ManifestPath $ReleaseManifestPath
    $releaseDirFull = Split-Path -Parent $manifestPath
    $releaseManifest = Read-JsonFile -PathValue $manifestPath
    $releaseName = [string]$releaseManifest.release_name
    if (-not $releaseName) {
        throw "release_manifest.json is missing release_name."
    }
    if ([string]$releaseManifest.schema_version -ne "traceusb.release_manifest.v1") {
        throw "release_manifest.json schema_version is not traceusb.release_manifest.v1."
    }

    $archiveFull = Resolve-ReleaseArchivePath `
        -Root $root `
        -ReleaseDirectory $releaseDirFull `
        -ArchivePathValue $ArchivePath `
        -ReleaseManifest $releaseManifest
    $archiveSha256 = Get-FileSha256 -PathValue $archiveFull
    $expectedArchiveSha256 = ([string]$releaseManifest.archive_sha256).ToLowerInvariant()
    if (-not $expectedArchiveSha256 -or $archiveSha256 -ne $expectedArchiveSha256) {
        throw "Release archive SHA256 does not match release_manifest.json."
    }

    $shaSidecarPath = "$archiveFull.sha256"
    Assert-FileExists -PathValue $shaSidecarPath -Label ".zip.sha256"
    $sidecarText = Get-Content -LiteralPath $shaSidecarPath -Raw -Encoding ASCII
    $sidecarSha256 = (($sidecarText -split "\s+")[0]).ToLowerInvariant()
    if ($sidecarSha256 -ne $archiveSha256) {
        throw ".zip.sha256 does not match release archive SHA256."
    }

    $finalProvenance = Test-ReleaseFinalProvenance `
        -ReleaseDirectory $releaseDirFull `
        -ManifestPath $manifestPath `
        -ReleaseManifest $releaseManifest `
        -ArchiveSha256 $archiveSha256

    $extractPerformed = $false
    $packageHomeFull = ""
    if ($PackageHome) {
        $packageHomeFull = Resolve-RepoPath -RepoRoot $root -PathValue $PackageHome
    }
    elseif ($Extract) {
        $extractRootFull = if ($ExtractRoot) {
            Resolve-RepoPath -RepoRoot $root -PathValue $ExtractRoot
        }
        else {
            Resolve-RepoPath -RepoRoot $root -PathValue (Join-Path "build" "media-verification")
        }
        New-Item -ItemType Directory -Force -Path $extractRootFull | Out-Null
        $script:CleanupAllowedParent = $extractRootFull
        $script:ExtractedWorkDir = Join-Path $extractRootFull $releaseName
        Remove-DirectorySafely -Target $script:ExtractedWorkDir -AllowedParent $extractRootFull -Label "media verification extraction"
        New-Item -ItemType Directory -Force -Path $script:ExtractedWorkDir | Out-Null
        Expand-Archive -LiteralPath $archiveFull -DestinationPath $script:ExtractedWorkDir -Force
        $packageHomeFull = Join-Path $script:ExtractedWorkDir "TraceUSB-portable"
        $extractPerformed = $true
    }
    else {
        $candidate = Join-Path $releaseDirFull "TraceUSB-portable"
        if (Test-Path -LiteralPath $candidate -PathType Container) {
            $packageHomeFull = Resolve-FullPath $candidate
        }
        else {
            throw "Provide -Extract or -PackageHome. No extracted TraceUSB-portable directory was found beside the release manifest."
        }
    }

    Assert-DirectoryExists -PathValue $packageHomeFull -Label "TraceUSB-portable"
    $traceUsbExe = Join-Path $packageHomeFull "TraceUSB.exe"
    $runtimePython = Join-Path $packageHomeFull "runtime\python\python.exe"
    $runtimeInfoPath = Join-Path $packageHomeFull "runtime\python\TRACEUSB_RUNTIME_INFO.json"
    $localEnvExample = Join-Path $packageHomeFull "config\local.env.example"
    $packageManifest = Join-Path $packageHomeFull "manifests\package_manifest.sha256"
    $manifestVerifier = Join-Path $packageHomeFull "scripts\verify_package_manifest.py"
    $backendDir = Join-Path $packageHomeFull "backend"

    Assert-FileExists -PathValue $traceUsbExe -Label "TraceUSB.exe"
    Assert-FileExists -PathValue $runtimePython -Label "Embedded Python"
    Assert-FileExists -PathValue $runtimeInfoPath -Label "TRACEUSB_RUNTIME_INFO.json"
    Assert-FileExists -PathValue $localEnvExample -Label "local.env.example"
    Assert-FileExists -PathValue $packageManifest -Label "package_manifest.sha256"
    Assert-FileExists -PathValue $manifestVerifier -Label "verify_package_manifest.py"
    Assert-DirectoryExists -PathValue $backendDir -Label "backend"

    $runtimeInfo = Read-JsonFile -PathValue $runtimeInfoPath
    $runtimeKind = [string]$runtimeInfo.runtime_kind
    $runtimeIsEmbedded = $runtimeKind -eq "embedded"
    if (-not $runtimeIsEmbedded) {
        throw "runtime/python/TRACEUSB_RUNTIME_INFO.json does not classify runtime as embedded."
    }

    $manifestResult = Invoke-NativeCapture `
        -FilePath $runtimePython `
        -ArgumentList @($manifestVerifier, "--home", $packageHomeFull) `
        -WorkingDirectory $packageHomeFull
    $manifestKeys = ConvertFrom-KeyValueLines -Lines $manifestResult.Lines
    if ($manifestResult.ExitCode -ne 0 -or [string]$manifestKeys["manifest_verified"] -ne "True") {
        throw "Package manifest verification failed with exit code $($manifestResult.ExitCode)."
    }

    $healthStatus = "skipped"
    $settingsHomeMatches = "skipped"
    $settingsCasesRootMatches = "skipped"
    $backendStopped = "skipped"
    if (-not $SkipBackendLaunch) {
        if (-not (Test-PortAvailable -HostValue "127.0.0.1" -PortValue 8765)) {
            throw "Port 127.0.0.1:8765 is already in use."
        }

        $previousTraceUsbHome = $env:TRACEUSB_HOME
        $previousTraceUsbPython = $env:TRACEUSB_PYTHON
        $previousNoBrowser = $env:TRACEUSB_NO_BROWSER
        try {
            $env:TRACEUSB_HOME = $packageHomeFull
            $env:TRACEUSB_PYTHON = $runtimePython
            $env:TRACEUSB_NO_BROWSER = "1"
            $script:BackendProcess = Start-Process `
                -FilePath $runtimePython `
                -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765") `
                -WorkingDirectory $backendDir `
                -WindowStyle Hidden `
                -PassThru

            $healthStatus = Wait-ForHealth -Url "http://127.0.0.1:8765/api/health" -TimeoutSecondsValue $TimeoutSeconds
            $settingsResponse = Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/settings" -UseBasicParsing -TimeoutSec 10
            $settings = $settingsResponse.Content | ConvertFrom-Json
            $settingsHomeMatches = (Resolve-FullPath ([string]$settings.traceusb_home_abs)).TrimEnd("\").Equals(
                (Resolve-FullPath $packageHomeFull).TrimEnd("\"),
                [System.StringComparison]::OrdinalIgnoreCase
            )
            $expectedCasesRoot = Join-Path $packageHomeFull "cases"
            $settingsCasesRootMatches = (Resolve-FullPath ([string]$settings.cases_root_abs)).TrimEnd("\").Equals(
                (Resolve-FullPath $expectedCasesRoot).TrimEnd("\"),
                [System.StringComparison]::OrdinalIgnoreCase
            )
            if (-not $settingsHomeMatches -or -not $settingsCasesRootMatches) {
                throw "/api/settings did not match extracted media path."
            }
        }
        finally {
            $backendStopped = Stop-BackendProcess
            $env:TRACEUSB_HOME = $previousTraceUsbHome
            $env:TRACEUSB_PYTHON = $previousTraceUsbPython
            $env:TRACEUSB_NO_BROWSER = $previousNoBrowser
        }
    }

    if ($extractPerformed -and -not $KeepExtracted) {
        Remove-DirectorySafely -Target $script:ExtractedWorkDir -AllowedParent $script:CleanupAllowedParent -Label "media verification extraction"
    }
    $cleanupCompleted = if ($extractPerformed -and -not $KeepExtracted) {
        -not (Test-Path -LiteralPath $script:ExtractedWorkDir)
    }
    else {
        $true
    }

    Write-EvidenceLine "media_verify_status=pass"
    Write-EvidenceLine "media_release_name=$releaseName"
    Write-EvidenceLine "media_release_dir=$releaseDirFull"
    Write-EvidenceLine "media_manifest_path=$manifestPath"
    Write-EvidenceLine "media_archive_path=$archiveFull"
    Write-EvidenceLine "media_archive_sha256=$archiveSha256"
    Write-EvidenceLine "media_archive_sha256_matches_manifest=True"
    Write-EvidenceLine "media_sha256_sidecar_matches=True"
    Write-EvidenceLine "media_final_provenance_present=$($finalProvenance.Present)"
    Write-EvidenceLine "media_final_provenance_status=$($finalProvenance.Status)"
    Write-EvidenceLine "media_final_provenance_schema_valid=$($finalProvenance.SchemaValid)"
    Write-EvidenceLine "media_final_provenance_release_name_matches=$($finalProvenance.ReleaseNameMatches)"
    Write-EvidenceLine "media_final_provenance_manifest_sha256_matches=$($finalProvenance.ManifestSha256Matches)"
    Write-EvidenceLine "media_final_provenance_archive_sha256_matches=$($finalProvenance.ArchiveSha256Matches)"
    Write-EvidenceLine "media_final_provenance_final_conclusion=$($finalProvenance.FinalConclusion)"
    Write-EvidenceLine "media_final_provenance_supersedes_manifest_checkpoint=$($finalProvenance.SupersedesManifestCheckpoint)"
    Write-EvidenceLine "media_final_provenance_markdown_present=$($finalProvenance.MarkdownPresent)"
    Write-EvidenceLine "media_extract_performed=$extractPerformed"
    Write-EvidenceLine "media_package_home=$packageHomeFull"
    Write-EvidenceLine "media_traceusb_exe_exists=True"
    Write-EvidenceLine "media_embedded_python_exists=True"
    Write-EvidenceLine "media_runtime_kind=$runtimeKind"
    Write-EvidenceLine "media_runtime_is_embedded=$runtimeIsEmbedded"
    Write-EvidenceLine "media_local_env_example_exists=True"
    Write-EvidenceLine "media_package_manifest_verified=True"
    Write-EvidenceLine "media_health_status=$healthStatus"
    Write-EvidenceLine "media_settings_home_matches=$settingsHomeMatches"
    Write-EvidenceLine "media_settings_cases_root_matches=$settingsCasesRootMatches"
    Write-EvidenceLine "media_backend_stopped=$backendStopped"
    Write-EvidenceLine "media_cleanup_completed=$cleanupCompleted"
    Save-OutputLog -PathValue $OutputPath
    exit 0
}
catch {
    $backendStoppedOnFailure = Stop-BackendProcess
    if ($script:ExtractedWorkDir -and $script:CleanupAllowedParent -and -not $KeepExtracted) {
        try {
            Remove-DirectorySafely -Target $script:ExtractedWorkDir -AllowedParent $script:CleanupAllowedParent -Label "media verification extraction"
        }
        catch {
        }
    }
    Write-EvidenceLine "media_verify_status=fail"
    Write-EvidenceLine "media_backend_stopped=$backendStoppedOnFailure"
    Write-EvidenceLine "media_error=$($_.Exception.Message)"
    Save-OutputLog -PathValue $OutputPath
    exit 1
}
