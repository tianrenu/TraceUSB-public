param(
    [Parameter(Mandatory = $true)]
    [string]$SourceDirectory,

    [Parameter(Mandatory = $true)]
    [string]$TraceUsbHome,

    [string]$PythonExecutable = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ExpectedSchema = "traceusb.tshark_toolpack_lock.v1"
$ExpectedComponent = "wireshark-tshark"
$ExpectedVersion = "4.6.7"
$ExpectedPlatform = "windows-x64"
$ExpectedPackDirectory = "wireshark-tshark-4.6.7"
$ExpectedSignerThumbprint = "28D232A9F192D40BA16E5BF94EDFDF2FF21B64EA"
$ExpectedFileCount = 44
$ExpectedTotalBytes = [int64]115217362

function Resolve-CanonicalExistingDirectory {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PathValue,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    $item = Get-Item -LiteralPath $PathValue -Force -ErrorAction Stop
    if (-not $item.PSIsContainer) {
        throw "$Label must be an existing directory."
    }
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "$Label must not be a symlink, junction, or reparse point."
    }
    return $item.FullName
}

function Assert-NoReparseAncestors {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,
        [Parameter(Mandatory = $true)]
        [string]$Target,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    $rootFull = [IO.Path]::GetFullPath($Root)
    $targetFull = [IO.Path]::GetFullPath($Target)
    $prefix = $rootFull.TrimEnd('\') + '\'
    if ($targetFull -ne $rootFull -and -not $targetFull.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label must stay below TRACEUSB_HOME."
    }
    $current = $rootFull
    if (Test-Path -LiteralPath $current) {
        $rootItem = Get-Item -LiteralPath $current -Force
        if (($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "$Label must not use a reparse TRACEUSB_HOME."
        }
    }
    if ($targetFull -eq $rootFull) {
        return
    }
    $relative = $targetFull.Substring($prefix.Length)
    foreach ($part in $relative.Split('\')) {
        if (-not $part) {
            continue
        }
        $current = Join-Path $current $part
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "$Label must not use a symlink, junction, or reparse point."
            }
        }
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

function Import-BuiltInPowerShellModule {
    param([Parameter(Mandatory = $true)][string]$ModuleName)

    $manifestPath = [System.IO.Path]::Combine(
        $PSHOME,
        "Modules",
        $ModuleName,
        "$ModuleName.psd1"
    )
    if (-not [System.IO.File]::Exists($manifestPath)) {
        throw "Required built-in PowerShell module is unavailable: $ModuleName"
    }
    Import-Module -Name $manifestPath -ErrorAction Stop
}

function Assert-LockedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,
        [Parameter(Mandatory = $true)]
        [object]$Entry,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    $relative = [string]$Entry.path
    if (
        [string]::IsNullOrWhiteSpace($relative) -or
        $relative.Contains('\') -or
        $relative.Contains('/') -or
        $relative.Contains(':') -or
        $relative -in @('.', '..')
    ) {
        throw "$Label lock contains an unsafe file path."
    }
    if ($relative.ToLowerInvariant().EndsWith('.lua') -or $relative.ToLowerInvariant().Contains('plugin') -or $relative.ToLowerInvariant().Contains('extcap')) {
        throw "$Label lock contains a forbidden executable extension surface."
    }
    $path = Join-Path $Root $relative
    Assert-NoReparseAncestors -Root $Root -Target $path -Label $Label
    $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
    if ($item.PSIsContainer -or (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        throw "$Label file must be a canonical regular file."
    }
    if ([int64]$item.Length -ne [int64]$Entry.size) {
        throw "$Label file size does not match the pinned lock."
    }
    if ((Get-FileSha256 -PathValue $item.FullName) -ne ([string]$Entry.sha256).ToLowerInvariant()) {
        throw "$Label file hash does not match the pinned lock."
    }
    return $item.FullName
}

function Assert-ExactPreparedPack {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,
        [Parameter(Mandatory = $true)]
        [object[]]$Files
    )

    $expected = @{}
    foreach ($entry in $Files) {
        $expected[[string]$entry.path] = $true
        [void](Assert-LockedFile -Root $Root -Entry $entry -Label "Prepared Tool Pack")
    }
    $actual = @(Get-ChildItem -LiteralPath $Root -Force)
    if ($actual.Count -ne $Files.Count) {
        throw "Prepared Tool Pack contains a missing or unexpected entry."
    }
    foreach ($item in $actual) {
        if ($item.PSIsContainer -or -not $expected.ContainsKey($item.Name)) {
            throw "Prepared Tool Pack contains a missing or unexpected entry."
        }
    }
}

Import-BuiltInPowerShellModule -ModuleName "Microsoft.PowerShell.Security"

$homeFull = Resolve-CanonicalExistingDirectory -PathValue $TraceUsbHome -Label "TRACEUSB_HOME"
$sourceFull = Resolve-CanonicalExistingDirectory -PathValue $SourceDirectory -Label "Wireshark source directory"
$lockPath = Join-Path $homeFull "packaging\toolpacks\wireshark-tshark-4.6.7.lock.json"
Assert-NoReparseAncestors -Root $homeFull -Target $lockPath -Label "TShark Tool Pack lock"
$lockItem = Get-Item -LiteralPath $lockPath -Force -ErrorAction Stop
if ($lockItem.PSIsContainer -or (($lockItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) -or $lockItem.Length -gt 524288) {
    throw "TShark Tool Pack lock is invalid."
}
$lock = Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8 | ConvertFrom-Json
if (
    [string]$lock.schema_version -ne $ExpectedSchema -or
    [string]$lock.component -ne $ExpectedComponent -or
    [string]$lock.engine_version -ne $ExpectedVersion -or
    [string]$lock.platform -ne $ExpectedPlatform -or
    [string]$lock.pack_directory -ne $ExpectedPackDirectory -or
    [int]$lock.file_count -ne $ExpectedFileCount -or
    [int64]$lock.total_bytes -ne $ExpectedTotalBytes
) {
    throw "TShark Tool Pack lock metadata is invalid."
}
$files = @($lock.files)
if ($files.Count -ne $ExpectedFileCount) {
    throw "TShark Tool Pack lock file count is invalid."
}
$casefoldPaths = @{}
$lockedTotal = [int64]0
foreach ($entry in $files) {
    $relative = [string]$entry.path
    $folded = $relative.ToLowerInvariant()
    if ($casefoldPaths.ContainsKey($folded)) {
        throw "TShark Tool Pack lock paths collide case-insensitively."
    }
    $casefoldPaths[$folded] = $true
    $lockedTotal += [int64]$entry.size
    [void](Assert-LockedFile -Root $sourceFull -Entry $entry -Label "Wireshark source")
}
if ($lockedTotal -ne $ExpectedTotalBytes) {
    throw "TShark Tool Pack lock aggregate size is invalid."
}

$sourceTshark = Join-Path $sourceFull "tshark.exe"
$signature = Get-AuthenticodeSignature -LiteralPath $sourceTshark
if (
    [string]$signature.Status -ne "Valid" -or
    $null -eq $signature.SignerCertificate -or
    [string]$signature.SignerCertificate.Thumbprint -ne $ExpectedSignerThumbprint -or
    -not ([string]$signature.SignerCertificate.Subject).Contains("CN=Wireshark Foundation")
) {
    throw "TShark Authenticode signer validation failed."
}

$toolsRoot = Join-Path $homeFull "tools"
if (-not (Test-Path -LiteralPath $toolsRoot)) {
    New-Item -ItemType Directory -Path $toolsRoot | Out-Null
}
$toolsRoot = Resolve-CanonicalExistingDirectory -PathValue $toolsRoot -Label "TRACEUSB_HOME tools directory"
Assert-NoReparseAncestors -Root $homeFull -Target $toolsRoot -Label "TRACEUSB_HOME tools directory"
$destination = Join-Path $toolsRoot $ExpectedPackDirectory
if (Test-Path -LiteralPath $destination) {
    throw "TShark Tool Pack destination already exists; preparation never overwrites it."
}
$staging = Join-Path $toolsRoot (".{0}.staging-{1}" -f $ExpectedPackDirectory, [Guid]::NewGuid().ToString("N"))

$createdStaging = $false
try {
    New-Item -ItemType Directory -Path $staging | Out-Null
    $createdStaging = $true
    foreach ($entry in $files) {
        $sourceFile = Join-Path $sourceFull ([string]$entry.path)
        $targetFile = Join-Path $staging ([string]$entry.path)
        Copy-Item -LiteralPath $sourceFile -Destination $targetFile
    }
    Assert-ExactPreparedPack -Root $staging -Files $files

    $closureProbe = Join-Path $homeFull "scripts\probe_tshark_toolpack_closure.py"
    Assert-NoReparseAncestors -Root $homeFull -Target $closureProbe -Label "TShark closure probe"
    $closureProbeItem = Get-Item -LiteralPath $closureProbe -Force -ErrorAction Stop
    if (
        $closureProbeItem.PSIsContainer -or
        (($closureProbeItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
    ) {
        throw "TShark closure probe must be a canonical regular file."
    }
    if ([string]::IsNullOrWhiteSpace($PythonExecutable)) {
        $embeddedPython = Join-Path $homeFull "runtime\python\python.exe"
        if (Test-Path -LiteralPath $embeddedPython) {
            $PythonExecutable = $embeddedPython
        }
        else {
            $pythonCommand = Get-Command python -CommandType Application -ErrorAction Stop
            $PythonExecutable = $pythonCommand.Source
        }
    }
    $pythonItem = Get-Item -LiteralPath $PythonExecutable -Force -ErrorAction Stop
    if (
        $pythonItem.PSIsContainer -or
        (($pythonItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
    ) {
        throw "Python executable must be a canonical regular file."
    }
    & $pythonItem.FullName $closureProbeItem.FullName `
        --pack-root $staging `
        --lock $lockPath
    if ($LASTEXITCODE -ne 0) {
        throw "TShark PE import or locked-field closure probe failed."
    }

    $oldConfig = $env:WIRESHARK_CONFIG_DIR
    $oldPlugin = $env:WIRESHARK_PLUGIN_DIR
    $oldExtcap = $env:WIRESHARK_EXTCAP_DIR
    $probeConfig = Join-Path $staging ".version-config"
    $probePlugin = Join-Path $staging ".version-plugins"
    $probeExtcap = Join-Path $staging ".version-extcap"
    New-Item -ItemType Directory -Path $probeConfig, $probePlugin, $probeExtcap | Out-Null
    try {
        $env:WIRESHARK_CONFIG_DIR = $probeConfig
        $env:WIRESHARK_PLUGIN_DIR = $probePlugin
        $env:WIRESHARK_EXTCAP_DIR = $probeExtcap
        $versionLine = (& (Join-Path $staging "tshark.exe") -v 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -ne 0 -or [string]$versionLine -ne [string]$lock.engine_version_first_line) {
            throw "Prepared TShark version identity does not match the pinned lock."
        }
    }
    finally {
        $env:WIRESHARK_CONFIG_DIR = $oldConfig
        $env:WIRESHARK_PLUGIN_DIR = $oldPlugin
        $env:WIRESHARK_EXTCAP_DIR = $oldExtcap
        Remove-Item -LiteralPath $probeConfig, $probePlugin, $probeExtcap -Recurse -Force -ErrorAction SilentlyContinue
    }
    Assert-ExactPreparedPack -Root $staging -Files $files
    Move-Item -LiteralPath $staging -Destination $destination
    $createdStaging = $false
    Assert-ExactPreparedPack -Root $destination -Files $files
}
finally {
    if ($createdStaging -and (Test-Path -LiteralPath $staging)) {
        $stagingFull = [IO.Path]::GetFullPath($staging)
        $toolsFull = [IO.Path]::GetFullPath($toolsRoot).TrimEnd('\') + '\'
        if ($stagingFull.StartsWith($toolsFull, [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $stagingFull -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Output "tshark_toolpack_prepared=True"
Write-Output "tshark_toolpack_version=$ExpectedVersion"
Write-Output "tshark_toolpack_file_count=$ExpectedFileCount"
Write-Output "tshark_toolpack_total_bytes=$ExpectedTotalBytes"
Write-Output "tshark_toolpack_manifest_sha256=$([string]$lock.files_manifest_sha256)"
