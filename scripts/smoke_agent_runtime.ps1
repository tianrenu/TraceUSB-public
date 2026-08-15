param(
    [Alias("Home")]
    [string]$PackageHome = "dist\TraceUSB-portable",
    [string]$OutputPath = "",
    [string]$ProbeRoot = "",
    [string]$BaselineHome = "",
    [double]$TimeoutSeconds = 120,
    [switch]$KeepProbe
)

$ErrorActionPreference = "Stop"
$script:ProcessObservationFailed = $false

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

function Assert-FileExists {
    param(
        [string]$PathValue,
        [string]$Label
    )
    if (-not (Test-Path -LiteralPath $PathValue -PathType Leaf)) {
        throw "$Label file is missing: $PathValue"
    }
}

function Wait-FilesAvailable {
    param(
        [string[]]$Paths,
        [double]$TimeoutSeconds = 15
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $stableObservations = 0
    while ((Get-Date) -lt $deadline) {
        $allPresent = -not (@($Paths | Where-Object {
            -not (Test-Path -LiteralPath $_ -PathType Leaf)
        }).Count)
        if ($allPresent) {
            $stableObservations += 1
            if ($stableObservations -ge 2) {
                return
            }
        }
        else {
            $stableObservations = 0
        }
        Start-Sleep -Milliseconds 100
    }
}

function Test-HealthReady {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 1
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 300
    }
    catch {
        return $false
    }
}

function Get-DescendantProcessIds {
    param([int]$RootProcessId)
    try {
        $processes = @(Get-CimInstance Win32_Process -ErrorAction Stop | Select-Object ProcessId, ParentProcessId)
    }
    catch {
        $script:ProcessObservationFailed = $true
        return @()
    }
    $result = New-Object System.Collections.Generic.List[int]
    $frontier = New-Object System.Collections.Generic.Queue[int]
    $frontier.Enqueue($RootProcessId)
    while ($frontier.Count -gt 0) {
        $parent = $frontier.Dequeue()
        foreach ($process in $processes) {
            if ([int]$process.ParentProcessId -eq $parent -and -not $result.Contains([int]$process.ProcessId)) {
                $childId = [int]$process.ProcessId
                $result.Add($childId)
                $frontier.Enqueue($childId)
            }
        }
    }
    return @($result)
}

function Get-ObservedWorkingSetBytes {
    param([int[]]$ProcessIds)
    [long]$total = 0
    foreach ($processId in @($ProcessIds | Select-Object -Unique)) {
        try {
            $process = Get-Process -Id $processId -ErrorAction Stop
            $total += [long]$process.WorkingSet64
        }
        catch {
        }
    }
    return $total
}

function Test-ProcessIdsStopped {
    param([int[]]$ProcessIds)
    foreach ($processId in @($ProcessIds | Select-Object -Unique)) {
        try {
            [System.Diagnostics.Process]::GetProcessById($processId) | Out-Null
            return $false
        }
        catch [System.ArgumentException] {
            continue
        }
        catch {
            $script:ProcessObservationFailed = $true
            return $false
        }
    }
    return $true
}

function Stop-ProcessIds {
    param([int[]]$ProcessIds)
    foreach ($processId in @($ProcessIds | Sort-Object -Descending -Unique)) {
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    }
}

function Get-ProcessIdsByExecutablePath {
    param([string]$ExecutablePath)
    $expected = (Resolve-FullPath $ExecutablePath).TrimEnd("\")
    $fileName = [System.IO.Path]::GetFileName($expected).Replace("'", "''")
    $result = New-Object System.Collections.Generic.List[int]
    try {
        $processes = @(Get-CimInstance Win32_Process -Filter "Name = '$fileName'" -ErrorAction Stop)
    }
    catch {
        $script:ProcessObservationFailed = $true
        return @()
    }
    foreach ($process in $processes) {
        if (-not $process.ExecutablePath) {
            $script:ProcessObservationFailed = $true
            continue
        }
        if ($process.ExecutablePath.TrimEnd("\").Equals($expected, [System.StringComparison]::OrdinalIgnoreCase)) {
            $result.Add([int]$process.ProcessId)
        }
    }
    return @($result)
}

function Get-DirectorySizeBytes {
    param([string]$Root)
    [long]$total = 0
    Get-ChildItem -LiteralPath $Root -File -Recurse -Force -ErrorAction Stop | ForEach-Object {
        $total += [long]$_.Length
    }
    return $total
}

function Measure-BaselineLauncher {
    param(
        [string]$BaselineRoot,
        [string]$EvidenceRoot,
        [double]$ReadyTimeoutSeconds
    )

    $baselineLauncher = Join-Path $BaselineRoot "TraceUSB.exe"
    $baselinePython = Join-Path $BaselineRoot "runtime\python\python.exe"
    Assert-FileExists -PathValue $baselineLauncher -Label "Baseline TraceUSB launcher"
    Assert-FileExists -PathValue $baselinePython -Label "Baseline embedded Python"
    $stdoutPath = Join-Path $EvidenceRoot "baseline-launcher.stdout.txt"
    $stderrPath = Join-Path $EvidenceRoot "baseline-launcher.stderr.txt"
    $previousBaselineNoBrowser = $env:TRACEUSB_NO_BROWSER
    $previousBaselinePython = $env:TRACEUSB_PYTHON
    $process = $null
    $observedIds = New-Object System.Collections.Generic.HashSet[int]
    [long]$peakWorkingSetBytes = 0
    [long]$coldStartMs = 0
    $cleanupPassed = $false
    try {
        if (Test-HealthReady) {
            throw "Port 8765 is already serving HTTP before baseline launcher measurement."
        }
        $env:TRACEUSB_NO_BROWSER = "1"
        $env:TRACEUSB_PYTHON = $baselinePython
        $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
        $process = Start-Process `
            -FilePath $baselineLauncher `
            -WorkingDirectory $BaselineRoot `
            -PassThru `
            -WindowStyle Hidden `
            -RedirectStandardOutput $stdoutPath `
            -RedirectStandardError $stderrPath
        $observedIds.Add([int]$process.Id) | Out-Null
        $deadline = (Get-Date).AddSeconds([Math]::Min($ReadyTimeoutSeconds, 60))
        while ((Get-Date) -lt $deadline) {
            if ($process.HasExited) {
                throw "Baseline TraceUSB.exe exited before /api/health became ready."
            }
            $processIds = @([int]$process.Id) + @(Get-DescendantProcessIds -RootProcessId $process.Id)
            foreach ($processId in $processIds) {
                $observedIds.Add([int]$processId) | Out-Null
            }
            $workingSet = Get-ObservedWorkingSetBytes -ProcessIds $processIds
            if ($workingSet -gt $peakWorkingSetBytes) {
                $peakWorkingSetBytes = $workingSet
            }
            if (Test-HealthReady) {
                break
            }
            Start-Sleep -Milliseconds 100
        }
        if (-not (Test-HealthReady)) {
            throw "Baseline TraceUSB.exe did not make /api/health ready before timeout."
        }
        $stopwatch.Stop()
        $coldStartMs = [long]$stopwatch.ElapsedMilliseconds
    }
    finally {
        if ($process) {
            $idsBeforeStop = @([int]$process.Id) + @(
                Get-DescendantProcessIds -RootProcessId $process.Id
            ) + @($observedIds) + @(
                Get-ProcessIdsByExecutablePath -ExecutablePath $baselineLauncher
            )
            Stop-ProcessIds -ProcessIds $idsBeforeStop
            $cleanupDeadline = (Get-Date).AddSeconds(15)
            while ((Get-Date) -lt $cleanupDeadline) {
                if ((Test-ProcessIdsStopped -ProcessIds $idsBeforeStop) -and -not (Test-HealthReady)) {
                    break
                }
                Start-Sleep -Milliseconds 100
            }
            $cleanupPassed = (
                (Test-ProcessIdsStopped -ProcessIds $idsBeforeStop) -and
                -not (Test-HealthReady)
            )
            try {
                $process.WaitForExit()
                $process.Refresh()
            }
            catch {
            }
        }
        else {
            $cleanupPassed = -not (Test-HealthReady)
        }
        Restore-EnvironmentValue -Name "TRACEUSB_NO_BROWSER" -Value $previousBaselineNoBrowser
        Restore-EnvironmentValue -Name "TRACEUSB_PYTHON" -Value $previousBaselinePython
    }
    if (-not $cleanupPassed) {
        throw "Baseline launcher process tree was not cleaned."
    }
    return [pscustomobject]@{
        ColdStartMs = $coldStartMs
        PeakWorkingSetBytes = $peakWorkingSetBytes
        StdoutPath = $stdoutPath
        StderrPath = $stderrPath
    }
}

function Restore-EnvironmentValue {
    param(
        [string]$Name,
        [AllowNull()][string]$Value
    )
    if ($null -eq $Value) {
        Remove-Item -LiteralPath "Env:$Name" -ErrorAction SilentlyContinue
    }
    else {
        Set-Item -LiteralPath "Env:$Name" -Value $Value
    }
}

function Test-TextFilesExcludeSecret {
    param(
        [string[]]$Paths,
        [string]$Secret
    )
    if ([string]::IsNullOrEmpty($Secret)) {
        return $true
    }
    foreach ($path in $Paths) {
        if ([string]::IsNullOrWhiteSpace($path)) {
            continue
        }
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            continue
        }
        try {
            if ([System.IO.File]::ReadAllText($path).Contains($Secret)) {
                return $false
            }
        }
        catch {
            return $false
        }
    }
    return $true
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$homeFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $PackageHome
if (-not (Test-Path -LiteralPath $homeFull -PathType Container)) {
    throw "TraceUSB portable home not found: $homeFull"
}
$timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
if (-not $ProbeRoot) {
    $ProbeRoot = Join-Path $repoRoot "build\agent-runtime-smoke\$timestamp"
}
$probeRootFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $ProbeRoot
if (-not $OutputPath) {
    $OutputPath = Join-Path $probeRootFull "smoke-agent-runtime.txt"
}
$outputFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $OutputPath
New-Item -ItemType Directory -Force -Path $probeRootFull, (Split-Path -Parent $outputFull) | Out-Null

$launcherPath = Join-Path $homeFull "TraceUSB.exe"
$pythonPath = Join-Path $homeFull "runtime\python\python.exe"
$verifierPath = Join-Path $homeFull "scripts\verify_agent_runtime_component.py"
$bridgeProbePath = Join-Path $homeFull "scripts\check_agent_mcp_runtime_bridge.py"
$iocConclusionProbePath = Join-Path $homeFull "scripts\check_agent_ioc_conclusion_runtime.py"
$asyncHttpProbePath = Join-Path $homeFull "scripts\probe_async_runtime_http.py"
$runtimeHealthPath = Join-Path $homeFull "scripts\check_runtime_health.py"
$configPath = Join-Path $homeFull "runtime\agent\config\traceusb-runtime.toml"
$lockPath = Join-Path $homeFull "runtime\agent\codex-source.lock.json"
$componentVerificationPath = Join-Path $probeRootFull "component-verification.json"
$runtimeProbeJsonPath = Join-Path $probeRootFull "runtime-probe.json"
$runtimeProbeStdoutPath = Join-Path $probeRootFull "runtime-probe.stdout.txt"
$runtimeProbeStderrPath = Join-Path $probeRootFull "runtime-probe.stderr.txt"
$iocConclusionProbeJsonPath = Join-Path $probeRootFull "ioc-conclusion-probe.json"
$iocConclusionProbeStdoutPath = Join-Path $probeRootFull "ioc-conclusion-probe.stdout.txt"
$iocConclusionProbeStderrPath = Join-Path $probeRootFull "ioc-conclusion-probe.stderr.txt"
$asyncHttpProbeJsonPath = Join-Path $probeRootFull "packaged-default-runtime-http.json"
$runtimeHealthJsonPath = Join-Path $probeRootFull "runtime-health.json"
$shortStateRoot = Join-Path $repoRoot "build\ar-smoke-state"
$runtimeProbeStatePath = Join-Path $shortStateRoot ("r-{0}-{1}" -f $timestamp, $PID)
$iocConclusionProbeStatePath = Join-Path $shortStateRoot ("i-{0}-{1}" -f $timestamp, $PID)
$launcherStdoutPath = Join-Path $probeRootFull "launcher.stdout.txt"
$launcherStderrPath = Join-Path $probeRootFull "launcher.stderr.txt"
$testProviderScriptDir = Join-Path $homeFull "logs\architecture_spikes"
$testProviderScriptPath = Join-Path $testProviderScriptDir "test-codex-provider-async-http.json"

$agent_runtime_sidecar_present = $false
$agent_runtime_component_manifest_valid = $false
$agent_runtime_source_commit_matches = $false
$agent_runtime_license_bundle_present = $false
$agent_runtime_stdio_health = $false
$agent_runtime_tool_manifest_bounded = $false
$agent_runtime_case_isolation = $false
$agent_runtime_command_evidence_complete = $false
$agent_runtime_completed_call_not_repeated = $false
$agent_runtime_ioc_conclusion_golden = $false
$agent_runtime_no_key_leak = $false
$agent_runtime_no_auth_json = $false
$agent_runtime_process_tree_cleaned = $false
$packaged_default_runtime_http = $false
$packaged_default_runtime_exactly_once = $false
$packaged_default_runtime_artifact_valid = $false
$packaged_default_runtime_switch_safe = $false
$launcher_process_tree_cleaned = $false
$runtime_process_tree_cleaned = $false
$launcher_cold_start_ms = 0
$launcher_peak_working_set_bytes = 0
$baseline_launcher_cold_start_ms = 0
$baseline_launcher_peak_working_set_bytes = 0
$launcher_cold_start_delta_ms = 0
$launcher_peak_working_set_delta_bytes = 0
$agent_runtime_probe_peak_working_set_bytes = 0
$baseline_agent_runtime_probe_peak_working_set_bytes = 0
$agent_runtime_probe_peak_working_set_delta_bytes = 0
$portable_package_size_bytes = 0
$baseline_package_size_bytes = 0
$package_size_delta_bytes = 0
$errorMessage = ""
$launcherProcess = $null
$probeProcess = $null
$launcherObservedIds = New-Object System.Collections.Generic.HashSet[int]
$probeObservedIds = New-Object System.Collections.Generic.HashSet[int]
$runtimeBefore = @()
$baselineLauncherStdoutPath = ""
$baselineLauncherStderrPath = ""
$previousNoBrowser = $env:TRACEUSB_NO_BROWSER
$previousPython = $env:TRACEUSB_PYTHON
$previousDontWriteBytecode = $env:PYTHONDONTWRITEBYTECODE
$previousAgentBackend = $env:TRACEUSB_AGENT_BACKEND
$currentMiniMaxKey = $env:MiniMax_API_KEY

try {
    $env:PYTHONDONTWRITEBYTECODE = "1"
    Wait-FilesAvailable -Paths @(
        $launcherPath,
        $pythonPath,
        $verifierPath,
        $bridgeProbePath,
        $iocConclusionProbePath,
        $asyncHttpProbePath,
        $runtimeHealthPath,
        $configPath,
        $lockPath
    )
    Assert-FileExists -PathValue $launcherPath -Label "TraceUSB launcher"
    Assert-FileExists -PathValue $pythonPath -Label "Embedded Python"
    Assert-FileExists -PathValue $verifierPath -Label "Agent runtime verifier"
    Assert-FileExists -PathValue $bridgeProbePath -Label "Agent runtime bridge probe"
    Assert-FileExists -PathValue $iocConclusionProbePath -Label "Agent IOC-to-Conclusion probe"
    Assert-FileExists -PathValue $asyncHttpProbePath -Label "Async Runtime HTTP probe"
    Assert-FileExists -PathValue $runtimeHealthPath -Label "Runtime health checker"
    Assert-FileExists -PathValue $configPath -Label "Agent runtime config"
    Assert-FileExists -PathValue $lockPath -Label "Agent runtime source lock"
    $sourceLock = Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $runtimePath = Join-Path $homeFull ("runtime\agent\{0}\traceusb-agent-runtime.exe" -f $sourceLock.commit)
    Wait-FilesAvailable -Paths @($runtimePath)
    Assert-FileExists -PathValue $runtimePath -Label "Agent runtime sidecar"

    $verifyArguments = @(
        $verifierPath,
        "--home", $homeFull,
        "--output-json", $componentVerificationPath,
        "--strict-package-scan",
        "--secret-env", "MiniMax_API_KEY",
        "--secret-env", "OPENAI_API_KEY",
        "--secret-env", "ANTHROPIC_API_KEY",
        "--secret-env", "TRACEUSB_MCP_CAPABILITY"
    )
    & $pythonPath @verifyArguments | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Agent runtime release component verification failed."
    }
    $componentVerification = Get-Content -LiteralPath $componentVerificationPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $agent_runtime_sidecar_present = $componentVerification.agent_runtime_sidecar_present -eq $true
    $agent_runtime_component_manifest_valid = $componentVerification.agent_runtime_component_manifest_valid -eq $true
    $agent_runtime_source_commit_matches = $componentVerification.agent_runtime_source_commit_matches -eq $true
    $agent_runtime_license_bundle_present = $componentVerification.agent_runtime_license_bundle_present -eq $true

    $portable_package_size_bytes = Get-DirectorySizeBytes -Root $homeFull
    if ($BaselineHome) {
        $baselineFull = Resolve-RepoPath -RepoRoot $repoRoot -PathValue $BaselineHome
        if (-not (Test-Path -LiteralPath $baselineFull -PathType Container)) {
            throw "Baseline portable home not found: $baselineFull"
        }
        $baseline_package_size_bytes = Get-DirectorySizeBytes -Root $baselineFull
        $package_size_delta_bytes = $portable_package_size_bytes - $baseline_package_size_bytes
        $baselineMeasurement = Measure-BaselineLauncher `
            -BaselineRoot $baselineFull `
            -EvidenceRoot $probeRootFull `
            -ReadyTimeoutSeconds $TimeoutSeconds
        $baseline_launcher_cold_start_ms = [long]$baselineMeasurement.ColdStartMs
        $baseline_launcher_peak_working_set_bytes = [long]$baselineMeasurement.PeakWorkingSetBytes
        $baselineLauncherStdoutPath = [string]$baselineMeasurement.StdoutPath
        $baselineLauncherStderrPath = [string]$baselineMeasurement.StderrPath
    }

    if (Test-HealthReady) {
        throw "Port 8765 is already serving HTTP before real launcher smoke."
    }
    New-Item -ItemType Directory -Force -Path $testProviderScriptDir | Out-Null
    $testProviderScript = [ordered]@{
        schema_version = "traceusb.test_codex_provider_script.v1"
        required_request_text = "TRACEUSB_ASYNC_HTTP_COMMAND_OK"
        steps = @(
            [ordered]@{
                kind = "tool"
                tool_name = "windows_command_execute"
                call_id = "call-test-async-http-command"
                arguments = [ordered]@{
                    shell_type = "powershell"
                    command_text = "Start-Sleep -Seconds 4; Write-Output 'TRACEUSB_ASYNC_HTTP_COMMAND_OK'"
                }
            },
            [ordered]@{
                kind = "text"
                text = "TRACEUSB_ASYNC_HTTP_TERMINAL_OK"
            }
        )
    }
    $testProviderScript |
        ConvertTo-Json -Depth 8 |
        Set-Content -LiteralPath $testProviderScriptPath -Encoding UTF8
    $env:TRACEUSB_NO_BROWSER = "1"
    $env:TRACEUSB_PYTHON = $pythonPath
    Remove-Item Env:\TRACEUSB_AGENT_BACKEND -ErrorAction SilentlyContinue
    $launcherStopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $launcherProcess = Start-Process `
        -FilePath $launcherPath `
        -ArgumentList @(
            "--traceusb-test-codex-provider-script",
            ('"{0}"' -f $testProviderScriptPath)
        ) `
        -WorkingDirectory $homeFull `
        -PassThru `
        -WindowStyle Hidden `
        -RedirectStandardOutput $launcherStdoutPath `
        -RedirectStandardError $launcherStderrPath
    $launcherObservedIds.Add([int]$launcherProcess.Id) | Out-Null
    $launcherDeadline = (Get-Date).AddSeconds([Math]::Min($TimeoutSeconds, 60))
    while ((Get-Date) -lt $launcherDeadline) {
        if ($launcherProcess.HasExited) {
            throw "TraceUSB.exe exited before /api/health became ready."
        }
        $launcherIds = @([int]$launcherProcess.Id) + @(Get-DescendantProcessIds -RootProcessId $launcherProcess.Id)
        foreach ($processId in $launcherIds) {
            $launcherObservedIds.Add([int]$processId) | Out-Null
        }
        $observedWorkingSet = Get-ObservedWorkingSetBytes -ProcessIds $launcherIds
        if ($observedWorkingSet -gt $launcher_peak_working_set_bytes) {
            $launcher_peak_working_set_bytes = $observedWorkingSet
        }
        if (Test-HealthReady) {
            break
        }
        Start-Sleep -Milliseconds 100
    }
    if (-not (Test-HealthReady)) {
        throw "TraceUSB.exe did not make /api/health ready before timeout."
    }
    $launcherStopwatch.Stop()
    $launcher_cold_start_ms = [long]$launcherStopwatch.ElapsedMilliseconds
    if ($BaselineHome) {
        $launcher_cold_start_delta_ms = $launcher_cold_start_ms - $baseline_launcher_cold_start_ms
        $launcher_peak_working_set_delta_bytes = $launcher_peak_working_set_bytes - $baseline_launcher_peak_working_set_bytes
    }

    & $pythonPath $asyncHttpProbePath `
        --traceusb-home $homeFull `
        --external-base-url "http://127.0.0.1:8765" `
        --timeout-seconds ([Math]::Min($TimeoutSeconds, 90)) `
        --output $asyncHttpProbeJsonPath | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Packaged default Runtime HTTP probe failed."
    }
    $asyncHttpProbe = Get-Content -LiteralPath $asyncHttpProbeJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $packaged_default_runtime_http = (
        $asyncHttpProbe.status -eq "pass" -and
        $asyncHttpProbe.backend_selection -eq "external_packaged_launcher" -and
        $asyncHttpProbe.post_status -eq 202 -and
        $asyncHttpProbe.terminal_status -eq "completed" -and
        @($asyncHttpProbe.observed_active_statuses).Count -gt 0
    )
    $packaged_default_runtime_exactly_once = $asyncHttpProbe.long_command_exactly_once -eq $true
    $packaged_default_runtime_artifact_valid = (
        [string]$asyncHttpProbe.terminal_artifact_sha256 -match "^[0-9a-f]{64}$"
    )
    & $pythonPath $runtimeHealthPath --traceusb-home $homeFull --require-no-active |
        Set-Content -LiteralPath $runtimeHealthJsonPath -Encoding UTF8
    if ($LASTEXITCODE -ne 0) {
        throw "Packaged Runtime health gate failed."
    }
    $runtimeHealth = Get-Content -LiteralPath $runtimeHealthJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $packaged_default_runtime_switch_safe = (
        $runtimeHealth.switch_safe -eq $true -and
        $runtimeHealth.active_run_count -eq 0 -and
        $runtimeHealth.owned_run_count -eq 0
    )

    $runtimeBefore = @(Get-ProcessIdsByExecutablePath -ExecutablePath $runtimePath)
    Remove-Item -LiteralPath $runtimeProbeJsonPath, $runtimeProbeStdoutPath, $runtimeProbeStderrPath -Force -ErrorAction SilentlyContinue
    foreach ($staleProbePath in @($runtimeProbeJsonPath, $runtimeProbeStdoutPath, $runtimeProbeStderrPath)) {
        if (Test-Path -LiteralPath $staleProbePath) {
            throw "Could not remove stale Agent Runtime probe output: $staleProbePath"
        }
    }
    $runtimeProbeStartedAtUtc = [DateTime]::UtcNow
    $runtimeProbeArguments = @(
        ('"{0}"' -f $bridgeProbePath),
        "--runtime-path", ('"{0}"' -f $runtimePath),
        "--config-template", ('"{0}"' -f $configPath),
        "--probe-root", ('"{0}"' -f $runtimeProbeStatePath),
        "--output-json", ('"{0}"' -f $runtimeProbeJsonPath),
        "--timeout-seconds", ([string][Math]::Min($TimeoutSeconds, 90))
    )
    $probeProcess = Start-Process `
        -FilePath $pythonPath `
        -ArgumentList $runtimeProbeArguments `
        -WorkingDirectory $homeFull `
        -PassThru `
        -WindowStyle Hidden `
        -RedirectStandardOutput $runtimeProbeStdoutPath `
        -RedirectStandardError $runtimeProbeStderrPath
    $probeObservedIds.Add([int]$probeProcess.Id) | Out-Null
    $probeDeadline = (Get-Date).AddSeconds($TimeoutSeconds + 30)
    while (-not $probeProcess.HasExited -and (Get-Date) -lt $probeDeadline) {
        $probeIds = @([int]$probeProcess.Id) + @(Get-DescendantProcessIds -RootProcessId $probeProcess.Id)
        foreach ($processId in $probeIds) {
            $probeObservedIds.Add([int]$processId) | Out-Null
        }
        $observedWorkingSet = Get-ObservedWorkingSetBytes -ProcessIds $probeIds
        if ($observedWorkingSet -gt $agent_runtime_probe_peak_working_set_bytes) {
            $agent_runtime_probe_peak_working_set_bytes = $observedWorkingSet
        }
        Start-Sleep -Milliseconds 100
        $probeProcess.Refresh()
    }
    if (-not $probeProcess.HasExited) {
        Stop-ProcessIds -ProcessIds @($probeObservedIds)
        throw "Packaged Agent Runtime bridge probe exceeded its outer timeout."
    }
    # Windows PowerShell can observe HasExited before the Start-Process wrapper
    # has populated ExitCode and flushed redirected stdout/stderr.  Wait on the
    # process handle once more before consuming either result.
    $probeProcess.WaitForExit()
    $probeProcess.Refresh()
    $probeExitCode = $probeProcess.ExitCode
    if ($null -eq $probeExitCode) {
        try {
            $probeExitCode = $probeProcess.GetType().GetProperty("ExitCode").GetValue($probeProcess, $null)
        }
        catch {
        }
    }
    if ($null -ne $probeExitCode -and $probeExitCode -ne 0) {
        throw "Packaged Agent Runtime bridge probe failed with exit code $probeExitCode."
    }
    if (-not (Test-Path -LiteralPath $runtimeProbeJsonPath -PathType Leaf)) {
        if ($null -eq $probeExitCode) {
            throw "Packaged Agent Runtime bridge probe exit code was unavailable and no fresh result JSON was produced."
        }
        throw "Packaged Agent Runtime bridge probe did not produce its result JSON."
    }
    if ((Get-Item -LiteralPath $runtimeProbeJsonPath).LastWriteTimeUtc -lt $runtimeProbeStartedAtUtc) {
        throw "Packaged Agent Runtime bridge probe result JSON is stale."
    }
    $runtimeProbe = Get-Content -LiteralPath $runtimeProbeJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $agent_runtime_stdio_health = (
        $runtimeProbe.status -eq "pass" -and
        $runtimeProbe.initialized -eq $true -and
        $runtimeProbe.thread_started -eq $true -and
        $runtimeProbe.turn_completed -eq $true -and
        $runtimeProbe.runtime_output_readers_drained -eq $true
    )
    $agent_runtime_tool_manifest_bounded = (
        $runtimeProbe.manifest_exact_each_request -eq $true -and
        $runtimeProbe.traceusb_wire_schema_exact_each_request -eq $true -and
        $runtimeProbe.forbidden_schema_keys_absent_each_request -eq $true -and
        $runtimeProbe.mcp_resource_calls_fail_closed -eq $true
    )
    $agent_runtime_case_isolation = (
        $runtimeProbe.durable_runtime_correlation_exact -eq $true -and
        $runtimeProbe.capability_absent_from_model_requests -eq $true -and
        $runtimeProbe.capability_absent_from_runtime_and_case_state -eq $true -and
        $runtimeProbe.command_evidence_checks.portable_paths_valid -eq $true -and
        $runtimeProbe.durable_owner_released -eq $true
    )
    $agent_runtime_command_evidence_complete = $runtimeProbe.command_evidence_complete -eq $true
    $agent_runtime_completed_call_not_repeated = (
        $runtimeProbe.command_handler_executed_once -eq $true -and
        $runtimeProbe.completed_call_exact_replay -eq $true
    )
    $agent_runtime_no_auth_json = (
        $componentVerification.package_auth_json_absent -eq $true -and
        $runtimeProbe.auth_json_absent -eq $true -and
        -not [bool](Get-ChildItem -LiteralPath $probeRootFull -File -Recurse -Force -Filter "auth.json" -ErrorAction SilentlyContinue | Select-Object -First 1)
    )

    Remove-Item -LiteralPath `
        $iocConclusionProbeJsonPath, `
        $iocConclusionProbeStdoutPath, `
        $iocConclusionProbeStderrPath `
        -Force -ErrorAction SilentlyContinue
    foreach ($staleProbePath in @(
        $iocConclusionProbeJsonPath,
        $iocConclusionProbeStdoutPath,
        $iocConclusionProbeStderrPath
    )) {
        if (Test-Path -LiteralPath $staleProbePath) {
            throw "Could not remove stale IOC-to-Conclusion probe output: $staleProbePath"
        }
    }
    $iocConclusionProbeStartedAtUtc = [DateTime]::UtcNow
    & $pythonPath $iocConclusionProbePath `
        --runtime-path $runtimePath `
        --config-template $configPath `
        --probe-root $iocConclusionProbeStatePath `
        --output-json $iocConclusionProbeJsonPath `
        --timeout-seconds ([Math]::Min($TimeoutSeconds, 90)) `
        1> $iocConclusionProbeStdoutPath `
        2> $iocConclusionProbeStderrPath
    if ($LASTEXITCODE -ne 0) {
        throw "Packaged IOC-to-Conclusion Golden Scenario probe failed."
    }
    if (-not (Test-Path -LiteralPath $iocConclusionProbeJsonPath -PathType Leaf)) {
        throw "Packaged IOC-to-Conclusion probe did not produce its result JSON."
    }
    if ((Get-Item -LiteralPath $iocConclusionProbeJsonPath).LastWriteTimeUtc -lt $iocConclusionProbeStartedAtUtc) {
        throw "Packaged IOC-to-Conclusion probe result JSON is stale."
    }
    $iocConclusionProbe = Get-Content `
        -LiteralPath $iocConclusionProbeJsonPath `
        -Raw `
        -Encoding UTF8 | ConvertFrom-Json
    $agent_runtime_ioc_conclusion_golden = (
        $iocConclusionProbe.status -eq "pass" -and
        $iocConclusionProbe.exact_domain_tool_count -eq 42 -and
        $iocConclusionProbe.durable_step_count -eq 7 -and
        $iocConclusionProbe.ioc_candidate_promotion_valid -eq $true -and
        $iocConclusionProbe.triage_correlation_valid -eq $true -and
        $iocConclusionProbe.claim_independent_finding_valid -eq $true -and
        $iocConclusionProbe.review_artifacts_valid -eq $true -and
        $iocConclusionProbe.report_artifact_valid -eq $true -and
        $iocConclusionProbe.graph_semantics.reconciled -eq $true -and
        $iocConclusionProbe.graph_semantics.candidate_node_preserved -eq $true -and
        $iocConclusionProbe.graph_semantics.confirmed_independent_finding_projected -eq $true -and
        $iocConclusionProbe.graph_semantics.no_incident_attribution -eq $true -and
        $iocConclusionProbe.graph_semantics.no_confirmed_source_host_edge -eq $true -and
        $iocConclusionProbe.capability_secret_absent -eq $true -and
        $iocConclusionProbe.minimax_key_absent -eq $true -and
        $iocConclusionProbe.auth_json_absent -eq $true
    )

    $runtimeAfter = @(Get-ProcessIdsByExecutablePath -ExecutablePath $runtimePath | Where-Object { $_ -notin $runtimeBefore })
    $runtime_process_tree_cleaned = (
        (Test-ProcessIdsStopped -ProcessIds @($probeObservedIds)) -and
        $runtimeAfter.Count -eq 0
    )
    $agent_runtime_probe_peak_working_set_delta_bytes = (
        $agent_runtime_probe_peak_working_set_bytes -
        $baseline_agent_runtime_probe_peak_working_set_bytes
    )
}
catch {
    $errorMessage = $_.Exception.Message
}
finally {
    if ($probeProcess -and -not $probeProcess.HasExited) {
        Stop-ProcessIds -ProcessIds @($probeObservedIds)
    }
    if ($launcherProcess) {
        $launcherIdsBeforeStop = @([int]$launcherProcess.Id) + @(Get-DescendantProcessIds -RootProcessId $launcherProcess.Id) + @($launcherObservedIds)
        # PyInstaller onefile uses a parent/child TraceUSB.exe bootloader pair.
        # Stop both launcher executables, then require the launcher's Job Object
        # to remove the backend descendants before declaring the tree clean.
        $launcherExecutableIds = @([int]$launcherProcess.Id) + @(
            Get-ProcessIdsByExecutablePath -ExecutablePath $launcherPath |
                Where-Object { $_ -in $launcherIdsBeforeStop }
        )
        Stop-ProcessIds -ProcessIds $launcherExecutableIds
        $cleanupDeadline = (Get-Date).AddSeconds(15)
        while ((Get-Date) -lt $cleanupDeadline) {
            if ((Test-ProcessIdsStopped -ProcessIds $launcherIdsBeforeStop) -and -not (Test-HealthReady)) {
                break
            }
            Start-Sleep -Milliseconds 100
        }
        $launcher_process_tree_cleaned = (
            (Test-ProcessIdsStopped -ProcessIds $launcherIdsBeforeStop) -and
            -not (Test-HealthReady)
        )
        if (-not $launcher_process_tree_cleaned) {
            Stop-ProcessIds -ProcessIds $launcherIdsBeforeStop
        }
        try {
            $launcherProcess.WaitForExit()
            $launcherProcess.Refresh()
        }
        catch {
        }
    }
    else {
        $launcher_process_tree_cleaned = -not (Test-HealthReady)
    }
    Restore-EnvironmentValue -Name "TRACEUSB_NO_BROWSER" -Value $previousNoBrowser
    Restore-EnvironmentValue -Name "TRACEUSB_PYTHON" -Value $previousPython
    Restore-EnvironmentValue -Name "PYTHONDONTWRITEBYTECODE" -Value $previousDontWriteBytecode
    Restore-EnvironmentValue -Name "TRACEUSB_AGENT_BACKEND" -Value $previousAgentBackend
    Remove-Item -LiteralPath $testProviderScriptPath -Force -ErrorAction SilentlyContinue
}

$text_secret_absent = [bool](Test-TextFilesExcludeSecret -Paths @(
    $launcherStdoutPath,
    $launcherStderrPath,
    $runtimeProbeStdoutPath,
    $runtimeProbeStderrPath,
    $runtimeProbeJsonPath,
    $iocConclusionProbeStdoutPath,
    $iocConclusionProbeStderrPath,
    $iocConclusionProbeJsonPath,
    $asyncHttpProbeJsonPath,
    $runtimeHealthJsonPath,
    $baselineLauncherStdoutPath,
    $baselineLauncherStderrPath
) -Secret $currentMiniMaxKey)
$agent_runtime_no_key_leak = (
    $componentVerification.package_secret_values_absent -eq $true -and
    $runtimeProbe.minimax_key_absent_from_model_requests -eq $true -and
    $runtimeProbe.minimax_key_absent_from_runtime_and_case_state -eq $true -and
    $runtimeProbe.minimax_key_absent_from_runtime_process_output -eq $true -and
    $text_secret_absent
)
$process_observation_complete = -not $script:ProcessObservationFailed
$agent_runtime_process_tree_cleaned = (
    $launcher_process_tree_cleaned -and
    $runtime_process_tree_cleaned -and
    $process_observation_complete
)
$requiredMarkers = @(
    $agent_runtime_sidecar_present,
    $agent_runtime_component_manifest_valid,
    $agent_runtime_source_commit_matches,
    $agent_runtime_license_bundle_present,
    $agent_runtime_stdio_health,
    $agent_runtime_tool_manifest_bounded,
    $agent_runtime_case_isolation,
    $agent_runtime_command_evidence_complete,
    $agent_runtime_completed_call_not_repeated,
    $agent_runtime_ioc_conclusion_golden,
    $agent_runtime_no_key_leak,
    $agent_runtime_no_auth_json,
    $packaged_default_runtime_http,
    $packaged_default_runtime_exactly_once,
    $packaged_default_runtime_artifact_valid,
    $packaged_default_runtime_switch_safe,
    $agent_runtime_process_tree_cleaned
)
$smokePassed = -not ($requiredMarkers -contains $false) -and [string]::IsNullOrEmpty($errorMessage)
$lines = @(
    "agent_runtime_smoke_status=$(if ($smokePassed) { 'pass' } else { 'fail' })",
    "agent_runtime_sidecar_present=$agent_runtime_sidecar_present",
    "agent_runtime_component_manifest_valid=$agent_runtime_component_manifest_valid",
    "agent_runtime_source_commit_matches=$agent_runtime_source_commit_matches",
    "agent_runtime_license_bundle_present=$agent_runtime_license_bundle_present",
    "agent_runtime_stdio_health=$agent_runtime_stdio_health",
    "agent_runtime_tool_manifest_bounded=$agent_runtime_tool_manifest_bounded",
    "agent_runtime_case_isolation=$agent_runtime_case_isolation",
    "agent_runtime_command_evidence_complete=$agent_runtime_command_evidence_complete",
    "agent_runtime_completed_call_not_repeated=$agent_runtime_completed_call_not_repeated",
    "agent_runtime_ioc_conclusion_golden=$agent_runtime_ioc_conclusion_golden",
    "agent_runtime_no_key_leak=$agent_runtime_no_key_leak",
    "agent_runtime_text_secret_absent=$text_secret_absent",
    "agent_runtime_no_auth_json=$agent_runtime_no_auth_json",
    "packaged_default_runtime_http=$packaged_default_runtime_http",
    "packaged_default_runtime_exactly_once=$packaged_default_runtime_exactly_once",
    "packaged_default_runtime_artifact_valid=$packaged_default_runtime_artifact_valid",
    "packaged_default_runtime_switch_safe=$packaged_default_runtime_switch_safe",
    "agent_runtime_process_tree_cleaned=$agent_runtime_process_tree_cleaned",
    "launcher_process_tree_cleaned=$launcher_process_tree_cleaned",
    "runtime_process_tree_cleaned=$runtime_process_tree_cleaned",
    "process_observation_complete=$process_observation_complete",
    "launcher_cold_start_ms=$launcher_cold_start_ms",
    "baseline_launcher_cold_start_ms=$baseline_launcher_cold_start_ms",
    "launcher_cold_start_delta_ms=$launcher_cold_start_delta_ms",
    "launcher_peak_working_set_bytes=$launcher_peak_working_set_bytes",
    "baseline_launcher_peak_working_set_bytes=$baseline_launcher_peak_working_set_bytes",
    "launcher_peak_working_set_delta_bytes=$launcher_peak_working_set_delta_bytes",
    "agent_runtime_probe_peak_working_set_bytes=$agent_runtime_probe_peak_working_set_bytes",
    "baseline_agent_runtime_probe_peak_working_set_bytes=$baseline_agent_runtime_probe_peak_working_set_bytes",
    "agent_runtime_probe_peak_working_set_delta_bytes=$agent_runtime_probe_peak_working_set_delta_bytes",
    "portable_package_size_bytes=$portable_package_size_bytes",
    "baseline_package_size_bytes=$baseline_package_size_bytes",
    "package_size_delta_bytes=$package_size_delta_bytes",
    "package_size_measurement=portable_directory_tree",
    "agent_runtime_probe_json=$runtimeProbeJsonPath",
    "agent_runtime_ioc_conclusion_probe_json=$iocConclusionProbeJsonPath",
    "agent_runtime_probe_state=$runtimeProbeStatePath",
    "agent_runtime_ioc_conclusion_probe_state=$iocConclusionProbeStatePath",
    "agent_runtime_smoke_error=$errorMessage"
)
$lines | Set-Content -LiteralPath $outputFull -Encoding UTF8
$lines | ForEach-Object { Write-Output $_ }

if (-not $KeepProbe -and $smokePassed) {
    Remove-Item -LiteralPath $runtimeProbeStatePath -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $iocConclusionProbeStatePath -Recurse -Force -ErrorAction SilentlyContinue
}

if ($smokePassed) {
    exit 0
}
exit 1
