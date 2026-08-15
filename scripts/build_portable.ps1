param(
    [string]$OutputDir = "dist\TraceUSB-portable",
    [switch]$Clean,
    [switch]$SkipFrontendBuild,
    [switch]$SkipPyInstaller,
    [string]$RuntimePythonSource = "",
    [switch]$CreateVenvRuntime,
    [switch]$SkipPythonRuntime,
    [switch]$RequireEmbeddedRuntime,
    [string]$AgentRuntimeSource = "",
    [switch]$RequireAgentRuntime,
    [string]$PythonExe = ""
)

$ErrorActionPreference = "Stop"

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

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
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

function Resolve-NpmCommand {
    $npmCommand = Get-Command "npm.cmd" -ErrorAction SilentlyContinue
    if ($npmCommand) {
        return $npmCommand.Source
    }

    $genericCommand = Get-Command "npm" -ErrorAction Stop
    return $genericCommand.Source
}

function Copy-CleanDirectory {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$OutputRoot
    )

    if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
        throw "Source directory not found: $Source"
    }
    Assert-NoReparseAncestors -PathValue $Source -Label "copy source"

    Remove-DirectorySafely -Target $Destination -AllowedParent $OutputRoot -Label "copy destination"
    $destinationParent = Split-Path -Parent $Destination
    New-Item -ItemType Directory -Force -Path $destinationParent | Out-Null
    Copy-Item -LiteralPath $Source -Destination $Destination -Recurse -Force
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

function Copy-AgentRuntimeSidecar {
    param(
        [string]$SourceRoot,
        [string]$RepoRoot,
        [string]$OutputRoot
    )

    $sourceLockPath = Join-Path $RepoRoot "runtime\agent\codex-source.lock.json"
    $configPath = Join-Path $RepoRoot "runtime\agent\config\traceusb-runtime.toml"
    Assert-FileExists -PathValue $sourceLockPath -Label "Agent runtime source lock"
    Assert-FileExists -PathValue $configPath -Label "Agent runtime config"
    try {
        $sourceLock = Get-Content -LiteralPath $sourceLockPath -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    catch {
        throw "Agent runtime source lock is not valid JSON: $sourceLockPath"
    }
    $commit = [string]$sourceLock.commit
    if ($commit -notmatch '^[0-9a-f]{40}$') {
        throw "Agent runtime source lock commit must be a full lowercase SHA."
    }

    $sourceFull = Resolve-FullPath $SourceRoot
    Assert-NoReparseAncestors -PathValue $sourceFull -Label "agent runtime source"
    if ((Split-Path -Leaf $sourceFull) -ne $commit) {
        throw "Agent runtime source directory must be named with the pinned commit: $commit"
    }
    foreach ($relativePath in @(
        "traceusb-agent-runtime.exe",
        "component.json",
        "licenses\LICENSE",
        "licenses\NOTICE"
    )) {
        Assert-FileExists -PathValue (Join-Path $sourceFull $relativePath) -Label "Agent runtime $relativePath"
    }

    $agentRoot = Join-Path $OutputRoot "runtime\agent"
    $componentRoot = Join-Path $agentRoot $commit
    Remove-DirectorySafely -Target $agentRoot -AllowedParent $OutputRoot -Label "agent runtime destination"
    New-Item -ItemType Directory -Force -Path (Join-Path $agentRoot "config"), (Join-Path $componentRoot "licenses") | Out-Null
    Copy-Item -LiteralPath $sourceLockPath -Destination (Join-Path $agentRoot "codex-source.lock.json") -Force
    Copy-Item -LiteralPath $configPath -Destination (Join-Path $agentRoot "config\traceusb-runtime.toml") -Force
    Copy-Item -LiteralPath (Join-Path $sourceFull "traceusb-agent-runtime.exe") -Destination (Join-Path $componentRoot "traceusb-agent-runtime.exe") -Force
    Copy-Item -LiteralPath (Join-Path $sourceFull "component.json") -Destination (Join-Path $componentRoot "component.json") -Force
    Copy-Item -LiteralPath (Join-Path $sourceFull "licenses\LICENSE") -Destination (Join-Path $componentRoot "licenses\LICENSE") -Force
    Copy-Item -LiteralPath (Join-Path $sourceFull "licenses\NOTICE") -Destination (Join-Path $componentRoot "licenses\NOTICE") -Force
}

function Remove-GeneratedPythonCaches {
    param([string]$Root)

    Get-ChildItem -LiteralPath $Root -Directory -Recurse -Force -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $Root -File -Recurse -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in @(".pyc", ".pyo") } |
        Remove-Item -Force
}

function New-PlaceholderDirectory {
    param([string]$PathValue)

    New-Item -ItemType Directory -Force -Path $PathValue | Out-Null
    $keepFile = Join-Path $PathValue ".keep"
    if (-not (Test-Path -LiteralPath $keepFile)) {
        Set-Content -LiteralPath $keepFile -Value "TraceUSB portable runtime placeholder." -Encoding UTF8
    }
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

function Write-PackageManifest {
    param([string]$OutputRoot)

    $manifestDir = Join-Path $OutputRoot "manifests"
    New-Item -ItemType Directory -Force -Path $manifestDir | Out-Null
    $manifestPath = Join-Path $manifestDir "package_manifest.sha256"
    $manifestFull = Resolve-FullPath $manifestPath

    $entries = Get-ChildItem -LiteralPath $OutputRoot -File -Recurse -Force |
        Where-Object { (Resolve-FullPath $_.FullName) -ne $manifestFull } |
        Sort-Object FullName |
        ForEach-Object {
            $relativePath = (Get-RelativePathCompat -BasePath $OutputRoot -TargetPath $_.FullName).Replace("\", "/")
            $hash = Get-FileSha256 -PathValue $_.FullName
            "$hash  $relativePath"
        }

    Set-Content -LiteralPath $manifestPath -Value $entries -Encoding UTF8
}

function Assert-EmbeddedRuntime {
    param([string]$RuntimeRoot)

    $pythonExe = Join-Path $RuntimeRoot "python.exe"
    $runtimeInfoPath = Join-Path $RuntimeRoot "TRACEUSB_RUNTIME_INFO.json"

    if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
        throw "RequireEmbeddedRuntime expected runtime/python/python.exe, but it was not found: $pythonExe"
    }
    if (-not (Test-Path -LiteralPath $runtimeInfoPath -PathType Leaf)) {
        throw "RequireEmbeddedRuntime expected TRACEUSB_RUNTIME_INFO.json, but it was not found: $runtimeInfoPath"
    }

    try {
        $runtimeInfo = Get-Content -LiteralPath $runtimeInfoPath -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    catch {
        throw "RequireEmbeddedRuntime could not parse TRACEUSB_RUNTIME_INFO.json: $runtimeInfoPath"
    }

    if ($runtimeInfo.runtime_kind -ne "embedded") {
        throw "RequireEmbeddedRuntime expected runtime_kind=embedded in TRACEUSB_RUNTIME_INFO.json."
    }
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$distRoot = Join-Path $repoRoot "dist"
$outputRoot = Resolve-FullPath (Join-Path $repoRoot $OutputDir)
$pythonCommand = if ($PythonExe) { $PythonExe } else { "python" }
$sourceLockPath = Join-Path $repoRoot "runtime\agent\codex-source.lock.json"
$defaultAgentRuntimeSource = ""
if (Test-Path -LiteralPath $sourceLockPath -PathType Leaf) {
    try {
        $sourceLock = Get-Content -LiteralPath $sourceLockPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ([string]$sourceLock.commit -match '^[0-9a-f]{40}$') {
            $defaultAgentRuntimeSource = Join-Path $repoRoot ("build\agent-runtime\{0}" -f $sourceLock.commit)
        }
    }
    catch {
        if ($RequireAgentRuntime) {
            throw "Agent runtime source lock is not valid JSON: $sourceLockPath"
        }
    }
}
if ($AgentRuntimeSource) {
    if (-not [System.IO.Path]::IsPathRooted($AgentRuntimeSource)) {
        $AgentRuntimeSource = Join-Path $repoRoot $AgentRuntimeSource
    }
    $AgentRuntimeSource = Resolve-FullPath $AgentRuntimeSource
}
elseif ($defaultAgentRuntimeSource -and (Test-Path -LiteralPath $defaultAgentRuntimeSource -PathType Container)) {
    $AgentRuntimeSource = Resolve-FullPath $defaultAgentRuntimeSource
}
if ($RequireAgentRuntime -and -not $AgentRuntimeSource) {
    throw "RequireAgentRuntime expected -AgentRuntimeSource or the pinned build/agent-runtime/<commit> component."
}

Assert-PathUnder -Child $outputRoot -Parent $distRoot -Label "OutputDir" | Out-Null
Assert-NoReparseAncestors -PathValue $outputRoot -Label "OutputDir"
New-Item -ItemType Directory -Force -Path $distRoot | Out-Null

if ($Clean) {
    Remove-DirectorySafely -Target $outputRoot -AllowedParent $distRoot -Label "OutputDir"
}

New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null

if (-not $SkipFrontendBuild) {
    Invoke-CheckedCommand -FilePath (Resolve-NpmCommand) -ArgumentList @("run", "build") -WorkingDirectory (Join-Path $repoRoot "frontend")
}

if (-not $SkipPyInstaller) {
    try {
        Invoke-CheckedCommand -FilePath $pythonCommand -ArgumentList @("-m", "PyInstaller", "--version") -WorkingDirectory $repoRoot
    }
    catch {
        throw "PyInstaller is not installed. Install build requirements with: $pythonCommand -m pip install -r packaging\requirements-build.txt"
    }

    $pyinstallerBuildRoot = Join-Path $repoRoot "build\pyinstaller"
    New-Item -ItemType Directory -Force -Path $pyinstallerBuildRoot | Out-Null
    Invoke-CheckedCommand -FilePath $pythonCommand -ArgumentList @(
        "-m", "PyInstaller",
        "--onefile",
        "--clean",
        "--name", "TraceUSB",
        "--paths", $repoRoot,
        "--distpath", $outputRoot,
        "--workpath", (Join-Path $pyinstallerBuildRoot "work"),
        "--specpath", (Join-Path $pyinstallerBuildRoot "spec"),
        "launcher\traceusb_launcher.py"
    ) -WorkingDirectory $repoRoot
}

Copy-CleanDirectory -Source (Join-Path $repoRoot "backend\app") -Destination (Join-Path $outputRoot "backend\app") -OutputRoot $outputRoot
Copy-Item -LiteralPath (Join-Path $repoRoot "backend\pyproject.toml") -Destination (Join-Path $outputRoot "backend\pyproject.toml") -Force

Copy-CleanDirectory -Source (Join-Path $repoRoot "frontend\dist") -Destination (Join-Path $outputRoot "frontend\dist") -OutputRoot $outputRoot
Copy-CleanDirectory -Source (Join-Path $repoRoot "samples") -Destination (Join-Path $outputRoot "samples") -OutputRoot $outputRoot
Copy-CleanDirectory -Source (Join-Path $repoRoot "templates") -Destination (Join-Path $outputRoot "templates") -OutputRoot $outputRoot
Copy-CleanDirectory -Source (Join-Path $repoRoot "launcher") -Destination (Join-Path $outputRoot "launcher") -OutputRoot $outputRoot
Copy-CleanDirectory -Source (Join-Path $repoRoot "scripts") -Destination (Join-Path $outputRoot "scripts") -OutputRoot $outputRoot
Copy-CleanDirectory -Source (Join-Path $repoRoot "packaging") -Destination (Join-Path $outputRoot "packaging") -OutputRoot $outputRoot

New-Item -ItemType Directory -Force -Path (Join-Path $outputRoot "config") | Out-Null
Copy-Item -LiteralPath (Join-Path $repoRoot "config\local.env.example") -Destination (Join-Path $outputRoot "config\local.env.example") -Force

Copy-CleanDirectory -Source (Join-Path $repoRoot "docs\design") -Destination (Join-Path $outputRoot "docs\design") -OutputRoot $outputRoot
Copy-Item -LiteralPath (Join-Path $repoRoot "AGENTS.md") -Destination (Join-Path $outputRoot "AGENTS.md") -Force

foreach ($dir in @("cases", "exports", "audit", "logs", "tools", "playbooks", "rules", "models", "quarantine", "manifests")) {
    New-PlaceholderDirectory -PathValue (Join-Path $outputRoot $dir)
}

if ($RequireEmbeddedRuntime -and $SkipPythonRuntime) {
    throw "RequireEmbeddedRuntime cannot be combined with -SkipPythonRuntime."
}
if ($RequireEmbeddedRuntime -and -not $RuntimePythonSource) {
    throw "RequireEmbeddedRuntime requires -RuntimePythonSource with a prepared embedded runtime directory."
}

if ($SkipPythonRuntime) {
    Write-Warning "Skipping runtime Python copy. This package needs TRACEUSB_PYTHON or a runtime/python folder before plug-and-play use."
}
elseif ($RuntimePythonSource) {
    $runtimeDestination = Join-Path $outputRoot "runtime\python"
    Copy-CleanDirectory -Source (Resolve-FullPath $RuntimePythonSource) -Destination $runtimeDestination -OutputRoot $outputRoot
    if ($RequireEmbeddedRuntime) {
        Assert-EmbeddedRuntime -RuntimeRoot $runtimeDestination
    }
}
else {
    $runtimeDestination = Join-Path $outputRoot "runtime\python"
    $runtimePython = Join-Path $runtimeDestination "Scripts\python.exe"
    if ($CreateVenvRuntime -or -not (Test-Path -LiteralPath $runtimePython -PathType Leaf)) {
        Remove-DirectorySafely -Target $runtimeDestination -AllowedParent $outputRoot -Label "runtime python"
        Invoke-CheckedCommand -FilePath $pythonCommand -ArgumentList @("-m", "venv", $runtimeDestination) -WorkingDirectory $repoRoot
        Invoke-CheckedCommand -FilePath $runtimePython -ArgumentList @("-m", "pip", "install", "--upgrade", "pip") -WorkingDirectory $repoRoot
        Invoke-CheckedCommand -FilePath $runtimePython -ArgumentList @("-m", "pip", "install", "-r", (Join-Path $repoRoot "packaging\requirements-runtime.txt")) -WorkingDirectory $repoRoot
        Write-Warning "Created a venv runtime for local smoke tests. For true cross-machine USB use, provide an embedded/portable Python directory via -RuntimePythonSource."
    }
}

if ($AgentRuntimeSource) {
    Invoke-CheckedCommand -FilePath $pythonCommand -ArgumentList @(
        "scripts\check_agent_runtime_capabilities.py",
        "--runtime-path", (Join-Path $AgentRuntimeSource "traceusb-agent-runtime.exe"),
        "--component-path", (Join-Path $AgentRuntimeSource "component.json"),
        "--component-only"
    ) -WorkingDirectory $repoRoot
    Copy-AgentRuntimeSidecar -SourceRoot $AgentRuntimeSource -RepoRoot $repoRoot -OutputRoot $outputRoot
    Invoke-CheckedCommand -FilePath $pythonCommand -ArgumentList @(
        "scripts\verify_agent_runtime_component.py",
        "--home", $outputRoot,
        "--strict-package-scan",
        "--secret-env", "MiniMax_API_KEY",
        "--secret-env", "OPENAI_API_KEY",
        "--secret-env", "ANTHROPIC_API_KEY",
        "--secret-env", "TRACEUSB_MCP_CAPABILITY"
    ) -WorkingDirectory $repoRoot
}
elseif ($RequireAgentRuntime) {
    throw "Required agent runtime sidecar was not staged."
}

Remove-GeneratedPythonCaches -Root $outputRoot

$readme = @'
# TraceUSB Portable P0

This directory is a portable TraceUSB P0 release layout.

## Start

1. Prefer running `TraceUSB.exe` from this directory.
2. If `TraceUSB.exe` is not present, run `python launcher/traceusb_launcher.py` from this directory for development smoke tests.
3. `TRACEUSB_HOME` is resolved from the launcher or executable location. Do not hardcode a drive letter.

## Runtime Python

P0 plug-and-play packages should include Python under:

- `runtime/python/python.exe` for embedded/portable Python, or
- `runtime/python/Scripts/python.exe` for local venv smoke packages.

There are two package modes:

- embedded runtime release-hardening package: built with `-RuntimePythonSource <prepared-embedded-runtime> -RequireEmbeddedRuntime`; smoke can enforce `--require-embedded-runtime`.
- development venv smoke package: built without `-RuntimePythonSource`; useful for local regression, but not proof of cross-machine plug-and-play.

A clean build without `-RuntimePythonSource` creates a local venv runtime for smoke verification. This is not the final cross-machine USB runtime. For a real customer USB/SSD package, provide a portable or embedded Python directory through `scripts/build_portable.ps1 -RuntimePythonSource <dir>`.

## Agent Runtime Sidecar

Codex-derived Agent Runtime builds remain a versioned sidecar under `runtime/agent/<pinned-commit>/`; they are never embedded in the PyInstaller onefile launcher. A Spike release build uses `-AgentRuntimeSource <build/agent-runtime/commit> -RequireAgentRuntime` and validates `component.json`, the pinned source commit, the binary SHA256, and the Apache license bundle before writing the package manifest.

## MiniMax API Key

TraceUSB reads `MiniMax_API_KEY` from the system environment first and `config/local.env` as a portable fallback.
Do not put API keys in source files, docs, logs, reports, or screenshots.

## Smoke Test

From the repository root:

```powershell
python scripts/smoke_portable.py --home dist\TraceUSB-portable
```

The smoke test starts the backend without opening a browser and validates the P0 portable loop:

- `/api/health`, `/`, `/api/settings`, and Active Case persistence.
- Built-in multi-hop scenario import, Built-in Generic Mapping Templates, Field Mapping Preview/Apply, NAT Trace, generic Evidence import, AI Recommendations, AI Direct Command, and Windows Quick Triage.
- Persistence Analysis, Triage Correlation, Traceability, and Investigation Timeline.
- Final Report Draft artifact under `cases/<case_id>/reports/final-drafts/`.
- Audit Log JSON / Markdown export under `cases/<case_id>/exports/audit/`.
- Offline Investigation Handoff export/history/download, same-Home conflict, and secondary-Home restore integrity.
- A `cmd` command with stdout / stderr / evidence path validation.

It removes its smoke case by default.
'@

Set-Content -LiteralPath (Join-Path $outputRoot "README_PORTABLE.md") -Value $readme -Encoding UTF8
Write-PackageManifest -OutputRoot $outputRoot

Write-Host "TraceUSB portable package prepared at: $outputRoot"
