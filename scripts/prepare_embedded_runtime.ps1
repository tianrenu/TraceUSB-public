param(
    [Parameter(Mandatory = $true)]
    [string]$EmbeddedZipPath,

    [string]$OutputDir = "build\embedded-python-runtime\python",

    [string]$RequirementsPath = "packaging\requirements-runtime.txt",

    [string]$Wheelhouse = "",

    [string]$PythonExe = "python",

    [switch]$Clean
)

$ErrorActionPreference = "Stop"

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
}

function Remove-DirectorySafely {
    param([string]$Target)
    if (Test-Path -LiteralPath $Target) {
        Remove-Item -LiteralPath $Target -Recurse -Force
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

function Get-EmbeddedPythonTarget {
    param([string]$PthFileName)

    if ($PthFileName -notmatch "^python(?<major>\d)(?<minor>\d+)\._pth$") {
        throw "Could not infer embedded Python target from _pth file: $PthFileName"
    }

    $major = $Matches["major"]
    $minor = $Matches["minor"]
    return [ordered]@{
        major = $major
        minor = $minor
        version = "$major.$minor"
        abi = "cp$major$minor"
    }
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$zipFull = Resolve-FullPath $EmbeddedZipPath
$outputFull = Resolve-FullPath (Join-Path $repoRoot $OutputDir)
$requirementsFull = Resolve-FullPath (Join-Path $repoRoot $RequirementsPath)

if (-not (Test-Path -LiteralPath $zipFull -PathType Leaf)) {
    throw "Embedded Python zip not found: $zipFull"
}
if (-not (Test-Path -LiteralPath $requirementsFull -PathType Leaf)) {
    throw "Runtime requirements file not found: $requirementsFull"
}

if ($Clean) {
    Remove-DirectorySafely -Target $outputFull
}
New-Item -ItemType Directory -Force -Path $outputFull | Out-Null
Expand-Archive -LiteralPath $zipFull -DestinationPath $outputFull -Force

$pthFiles = @(Get-ChildItem -LiteralPath $outputFull -Filter "python*._pth" -File)
if ($pthFiles.Count -ne 1) {
    throw "Expected exactly one python*._pth file in embedded runtime, found $($pthFiles.Count)."
}

$pthPath = $pthFiles[0].FullName
$target = Get-EmbeddedPythonTarget -PthFileName $pthFiles[0].Name
$pthLines = @(Get-Content -LiteralPath $pthPath -Encoding UTF8)
$normalizedLines = @()
$hasLibSitePackages = $false
$hasImportSite = $false
foreach ($line in $pthLines) {
    $trimmed = $line.Trim()
    if ($trimmed -eq "#import site") {
        $normalizedLines += "import site"
        $hasImportSite = $true
    }
    else {
        $normalizedLines += $line
        if ($trimmed -eq "Lib/site-packages") {
            $hasLibSitePackages = $true
        }
        if ($trimmed -eq "import site") {
            $hasImportSite = $true
        }
    }
}
if (-not $hasLibSitePackages) {
    $normalizedLines += "Lib/site-packages"
}
if (-not $hasImportSite) {
    $normalizedLines += "import site"
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($pthPath, $normalizedLines, $utf8NoBom)

$sitePackages = Join-Path $outputFull "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $sitePackages | Out-Null

$pipArgs = @(
    "-m", "pip", "install",
    "--upgrade",
    "--only-binary=:all:",
    "--platform", "win_amd64",
    "--implementation", "cp",
    "--python-version", $target.version,
    "--abi", $target.abi,
    "--target", $sitePackages,
    "-r", $requirementsFull
)
if ($Wheelhouse) {
    $wheelhouseFull = Resolve-FullPath $Wheelhouse
    if (-not (Test-Path -LiteralPath $wheelhouseFull -PathType Container)) {
        throw "Wheelhouse directory not found: $wheelhouseFull"
    }
    $pipArgs += @("--no-index", "--find-links", $wheelhouseFull)
}

Invoke-CheckedCommand -FilePath $PythonExe -ArgumentList $pipArgs -WorkingDirectory $repoRoot

$embeddedPython = Join-Path $outputFull "python.exe"
if (-not (Test-Path -LiteralPath $embeddedPython -PathType Leaf)) {
    throw "Embedded runtime python.exe not found after extraction: $embeddedPython"
}

Invoke-CheckedCommand -FilePath $embeddedPython -ArgumentList @(
    "-c",
    "import fastapi, uvicorn, sqlmodel, pydantic, dotenv, httpx, pandas; print('traceusb embedded runtime imports ok')"
) -WorkingDirectory $repoRoot

$runtimeInfo = [ordered]@{
    runtime_kind = "embedded"
    python_executable = "python.exe"
    prepared_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    requirements_file = $RequirementsPath.Replace("\", "/")
    dependency_install_mode = $(if ($Wheelhouse) { "wheelhouse" } else { "pip" })
    target_platform = "win_amd64"
    notes = "No secrets. No API keys."
}
$runtimeInfoPath = Join-Path $outputFull "TRACEUSB_RUNTIME_INFO.json"
$runtimeInfoJson = $runtimeInfo | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($runtimeInfoPath, $runtimeInfoJson, $utf8NoBom)

Write-Host "Embedded runtime prepared at: $outputFull"
Write-Host "runtime_info=$runtimeInfoPath"
