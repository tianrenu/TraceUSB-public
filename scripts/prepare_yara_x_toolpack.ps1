param(
    [Parameter(Mandatory = $true)]
    [string]$TraceUsbHome,

    [string]$ArchivePath = "",

    [string]$LicensePath = "",

    [switch]$Force
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ExpectedSchema = "traceusb.yara_x_toolpack_lock.v1"
$ExpectedComponent = "yara-x"
$ExpectedVersion = "1.19.0"
$ExpectedTag = "v1.19.0"
$ExpectedCommit = "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
$ExpectedPlatform = "windows-x64"
$ExpectedPackDirectory = "yara-x-v1.19.0"
$ExpectedAssetName = "yara-x-v1.19.0-x86_64-pc-windows-msvc.zip"
$ExpectedAssetUrl = "https://github.com/VirusTotal/yara-x/releases/download/v1.19.0/yara-x-v1.19.0-x86_64-pc-windows-msvc.zip"
$ExpectedAssetSize = [int64]8562663
$ExpectedAssetSha256 = "a68d3fcc9cb846a92a1233a6581ee21e777cd5c404d00eebf0628b25900c4f0d"
$ExpectedExecutableSize = [int64]24884736
$ExpectedExecutableSha256 = "d6a7b3e120b422c057bc958edcd09f0454ab1d607c613e7c164f9d478eabbf9f"
$ExpectedLicenseUrl = "https://raw.githubusercontent.com/VirusTotal/yara-x/fe40349ea12c5ccb89aae9f304b979c4fb410f66/LICENSE"
$ExpectedLicenseSize = [int64]1509
$ExpectedLicenseSha256 = "fdf05444c9178e662fa28810d94a1fa6ec32d7be798241c98094213317265880"
$ExpectedFileCount = 2
$ExpectedTotalBytes = [int64]24886245
$ExpectedManifestSha256 = "10baa412a5e8ef5fee441fe1cb216ef7815401f74e4a5be76a91c280b94793ff"

function Resolve-CanonicalExistingDirectory {
    param(
        [Parameter(Mandatory = $true)][string]$PathValue,
        [Parameter(Mandatory = $true)][string]$Label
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

function Resolve-CanonicalExistingFile {
    param(
        [Parameter(Mandatory = $true)][string]$PathValue,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $item = Get-Item -LiteralPath $PathValue -Force -ErrorAction Stop
    if (
        $item.PSIsContainer -or
        (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
    ) {
        throw "$Label must be a canonical regular file."
    }
    return $item.FullName
}

function Assert-NoReparseAncestors {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$Target,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $rootFull = [IO.Path]::GetFullPath($Root)
    $targetFull = [IO.Path]::GetFullPath($Target)
    $prefix = $rootFull.TrimEnd('\') + '\'
    if (
        $targetFull -ne $rootFull -and
        -not $targetFull.StartsWith(
            $prefix,
            [StringComparison]::OrdinalIgnoreCase
        )
    ) {
        throw "$Label must stay below TRACEUSB_HOME."
    }
    $current = $rootFull
    foreach ($part in $targetFull.Substring(
        [Math]::Min($targetFull.Length, $prefix.Length)
    ).Split('\')) {
        if (-not [string]::IsNullOrEmpty($part)) {
            $current = Join-Path $current $part
        }
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (
                ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0
            ) {
                throw "$Label must not use a reparse path."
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

function Assert-ExactFile {
    param(
        [Parameter(Mandatory = $true)][string]$PathValue,
        [Parameter(Mandatory = $true)][int64]$Size,
        [Parameter(Mandatory = $true)][string]$Sha256,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $resolved = Resolve-CanonicalExistingFile -PathValue $PathValue -Label $Label
    $item = Get-Item -LiteralPath $resolved -Force
    if ([int64]$item.Length -ne $Size) {
        throw "$Label size does not match the pinned value."
    }
    if ((Get-FileSha256 -PathValue $resolved) -ne $Sha256) {
        throw "$Label SHA256 does not match the pinned value."
    }
    return $resolved
}

function Assert-PreparedPack {
    param([Parameter(Mandatory = $true)][string]$Root)
    $rootFull = Resolve-CanonicalExistingDirectory -PathValue $Root -Label "Prepared YARA-X Tool Pack"
    $actual = @(Get-ChildItem -LiteralPath $rootFull -Force)
    if ($actual.Count -ne $ExpectedFileCount) {
        throw "Prepared YARA-X Tool Pack does not have exact two-file closure."
    }
    $expectedNames = @("LICENSE.YARA-X.txt", "yr.exe")
    foreach ($item in $actual) {
        if (
            $item.PSIsContainer -or
            (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) -or
            $item.Name -notin $expectedNames
        ) {
            throw "Prepared YARA-X Tool Pack contains an unexpected entry."
        }
    }
    [void](Assert-ExactFile `
        -PathValue (Join-Path $rootFull "yr.exe") `
        -Size $ExpectedExecutableSize `
        -Sha256 $ExpectedExecutableSha256 `
        -Label "Prepared yr.exe")
    [void](Assert-ExactFile `
        -PathValue (Join-Path $rootFull "LICENSE.YARA-X.txt") `
        -Size $ExpectedLicenseSize `
        -Sha256 $ExpectedLicenseSha256 `
        -Label "Prepared YARA-X license")
}

Import-BuiltInPowerShellModule -ModuleName "Microsoft.PowerShell.Security"

$homeFull = Resolve-CanonicalExistingDirectory -PathValue $TraceUsbHome -Label "TRACEUSB_HOME"
$lockPath = Join-Path $homeFull "packaging\toolpacks\yara-x-v1.19.0.lock.json"
Assert-NoReparseAncestors -Root $homeFull -Target $lockPath -Label "YARA-X Tool Pack lock"
$lockFile = Resolve-CanonicalExistingFile -PathValue $lockPath -Label "YARA-X Tool Pack lock"
if ((Get-Item -LiteralPath $lockFile).Length -gt 131072) {
    throw "YARA-X Tool Pack lock exceeds the bounded size."
}
$lock = Get-Content -LiteralPath $lockFile -Raw -Encoding UTF8 | ConvertFrom-Json
if (
    [string]$lock.schema_version -ne $ExpectedSchema -or
    [string]$lock.component -ne $ExpectedComponent -or
    [string]$lock.engine_version -ne $ExpectedVersion -or
    [string]$lock.engine_tag -ne $ExpectedTag -or
    [string]$lock.source_commit -ne $ExpectedCommit -or
    [string]$lock.platform -ne $ExpectedPlatform -or
    [string]$lock.pack_directory -ne $ExpectedPackDirectory -or
    [int]$lock.file_count -ne $ExpectedFileCount -or
    [int64]$lock.total_bytes -ne $ExpectedTotalBytes -or
    [string]$lock.files_manifest_sha256 -ne $ExpectedManifestSha256 -or
    [string]$lock.upstream.asset_name -ne $ExpectedAssetName -or
    [string]$lock.upstream.asset_url -ne $ExpectedAssetUrl -or
    [int64]$lock.upstream.asset_size -ne $ExpectedAssetSize -or
    [string]$lock.upstream.asset_sha256 -ne $ExpectedAssetSha256 -or
    [string]$lock.binary.sha256 -ne $ExpectedExecutableSha256 -or
    [string]$lock.binary.authenticode_status -ne "NotSigned" -or
    [string]$lock.license.spdx_expression -ne "BSD-3-Clause" -or
    [bool]$lock.release_policy.public_binary_ready -ne $false -or
    [bool]$lock.release_policy.code_signing_verified -ne $false -or
    [bool]$lock.release_policy.transitive_dependency_license_review_complete -ne $false
) {
    throw "YARA-X Tool Pack lock metadata is invalid."
}

if (
    [string]::IsNullOrWhiteSpace($ArchivePath) -xor
    [string]::IsNullOrWhiteSpace($LicensePath)
) {
    throw "ArchivePath and LicensePath must be provided together for offline preparation."
}

$toolsRoot = Join-Path $homeFull "tools"
if (-not (Test-Path -LiteralPath $toolsRoot)) {
    New-Item -ItemType Directory -Path $toolsRoot | Out-Null
}
$toolsRoot = Resolve-CanonicalExistingDirectory -PathValue $toolsRoot -Label "TRACEUSB_HOME tools directory"
Assert-NoReparseAncestors -Root $homeFull -Target $toolsRoot -Label "TRACEUSB_HOME tools directory"
$destination = Join-Path $toolsRoot $ExpectedPackDirectory
$staging = Join-Path $toolsRoot (".{0}.staging-{1}" -f $ExpectedPackDirectory, [Guid]::NewGuid().ToString("N"))
$downloadRoot = Join-Path $toolsRoot (".{0}.download-{1}" -f $ExpectedPackDirectory, [Guid]::NewGuid().ToString("N"))
$createdStaging = $false
$createdDownload = $false

try {
    if ([string]::IsNullOrWhiteSpace($ArchivePath)) {
        New-Item -ItemType Directory -Path $downloadRoot | Out-Null
        $createdDownload = $true
        $ArchivePath = Join-Path $downloadRoot $ExpectedAssetName
        $LicensePath = Join-Path $downloadRoot "LICENSE"
        Invoke-WebRequest `
            -Uri $ExpectedAssetUrl `
            -OutFile $ArchivePath `
            -UseBasicParsing
        Invoke-WebRequest `
            -Uri $ExpectedLicenseUrl `
            -OutFile $LicensePath `
            -UseBasicParsing
    }

    $archiveFull = Assert-ExactFile `
        -PathValue $ArchivePath `
        -Size $ExpectedAssetSize `
        -Sha256 $ExpectedAssetSha256 `
        -Label "Official YARA-X release archive"
    $licenseFull = Assert-ExactFile `
        -PathValue $LicensePath `
        -Size $ExpectedLicenseSize `
        -Sha256 $ExpectedLicenseSha256 `
        -Label "Official YARA-X source license"

    New-Item -ItemType Directory -Path $staging | Out-Null
    $createdStaging = $true
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archiveStream = [IO.File]::Open(
        $archiveFull,
        [IO.FileMode]::Open,
        [IO.FileAccess]::Read,
        [IO.FileShare]::Read
    )
    try {
        $zip = [IO.Compression.ZipArchive]::new(
            $archiveStream,
            [IO.Compression.ZipArchiveMode]::Read,
            $false
        )
        try {
            $entries = @($zip.Entries)
            if (
                $entries.Count -ne 1 -or
                [string]$entries[0].FullName -ne "yr.exe" -or
                [int64]$entries[0].Length -ne $ExpectedExecutableSize
            ) {
                throw "Official YARA-X archive does not have exact yr.exe closure."
            }
            $entryStream = $entries[0].Open()
            $targetStream = [IO.File]::Open(
                (Join-Path $staging "yr.exe"),
                [IO.FileMode]::CreateNew,
                [IO.FileAccess]::Write,
                [IO.FileShare]::None
            )
            try {
                $entryStream.CopyTo($targetStream)
                $targetStream.Flush()
            }
            finally {
                $targetStream.Dispose()
                $entryStream.Dispose()
            }
        }
        finally {
            $zip.Dispose()
        }
    }
    finally {
        $archiveStream.Dispose()
    }
    Copy-Item `
        -LiteralPath $licenseFull `
        -Destination (Join-Path $staging "LICENSE.YARA-X.txt")
    Assert-PreparedPack -Root $staging

    $signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $staging "yr.exe")
    if ([string]$signature.Status -ne "NotSigned") {
        throw "Prepared yr.exe Authenticode status drifted from NotSigned."
    }
    $versionOutput = (& (Join-Path $staging "yr.exe") --version 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or [string]$versionOutput -ne "yara-x-cli 1.19.0") {
        throw "Prepared yr.exe version identity is invalid."
    }
    Assert-PreparedPack -Root $staging

    if (Test-Path -LiteralPath $destination) {
        if (-not $Force) {
            throw "YARA-X Tool Pack destination exists; use -Force to replace it."
        }
        $destinationFull = [IO.Path]::GetFullPath($destination)
        $expectedDestination = [IO.Path]::GetFullPath(
            (Join-Path $toolsRoot $ExpectedPackDirectory)
        )
        if (-not $destinationFull.Equals(
            $expectedDestination,
            [StringComparison]::OrdinalIgnoreCase
        )) {
            throw "YARA-X Tool Pack replacement target is unsafe."
        }
        Assert-NoReparseAncestors `
            -Root $homeFull `
            -Target $destinationFull `
            -Label "YARA-X Tool Pack destination"
        Remove-Item -LiteralPath $destinationFull -Recurse -Force
    }
    Move-Item -LiteralPath $staging -Destination $destination
    $createdStaging = $false
    Assert-PreparedPack -Root $destination
}
finally {
    if ($createdStaging -and (Test-Path -LiteralPath $staging)) {
        $stagingFull = [IO.Path]::GetFullPath($staging)
        $toolsPrefix = [IO.Path]::GetFullPath($toolsRoot).TrimEnd('\') + '\'
        if ($stagingFull.StartsWith(
            $toolsPrefix,
            [StringComparison]::OrdinalIgnoreCase
        )) {
            Remove-Item -LiteralPath $stagingFull -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    if ($createdDownload -and (Test-Path -LiteralPath $downloadRoot)) {
        $downloadFull = [IO.Path]::GetFullPath($downloadRoot)
        $toolsPrefix = [IO.Path]::GetFullPath($toolsRoot).TrimEnd('\') + '\'
        if ($downloadFull.StartsWith(
            $toolsPrefix,
            [StringComparison]::OrdinalIgnoreCase
        )) {
            Remove-Item -LiteralPath $downloadFull -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Output "yara_x_toolpack_prepared=True"
Write-Output "yara_x_engine_version=$ExpectedVersion"
Write-Output "yara_x_source_commit=$ExpectedCommit"
Write-Output "yara_x_toolpack_file_count=$ExpectedFileCount"
Write-Output "yara_x_toolpack_total_bytes=$ExpectedTotalBytes"
Write-Output "yara_x_toolpack_manifest_sha256=$ExpectedManifestSha256"
Write-Output "binary_authenticode_signed=False"
Write-Output "public_binary_ready=False"
Write-Output "transitive_dependency_license_review_complete=False"
