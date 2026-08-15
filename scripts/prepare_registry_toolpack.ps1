param(
    [Parameter(Mandatory = $true)]
    [string]$SourceRepository,

    [Parameter(Mandatory = $true)]
    [string]$TraceUsbHome
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ExpectedSchema = "traceusb.registry_toolpack_lock.v1"
$ExpectedComponent = "python-registry"
$ExpectedVersion = "e649a288"
$ExpectedCommit = "e649a288b8c62e341eee4a6b95a1337a41c1c163"
$ExpectedPackDirectory = "python-registry-e649a288"
$ExpectedFileCount = 5
$ExpectedTotalBytes = [int64]106122
$ExpectedFiles = @(
    "LICENSE.TXT",
    "Registry/Registry.py",
    "Registry/RegistryParse.py",
    "Registry/SettingsParse.py",
    "Registry/__init__.py"
)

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
    if (
        $targetFull -ne $rootFull -and
        -not $targetFull.StartsWith(
            $prefix,
            [StringComparison]::OrdinalIgnoreCase
        )
    ) {
        throw "$Label must stay below its canonical root."
    }
    $current = $rootFull
    $rootItem = Get-Item -LiteralPath $current -Force -ErrorAction Stop
    if (($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "$Label must not use a reparse root."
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

function Assert-LockedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,
        [Parameter(Mandatory = $true)]
        [object]$Entry,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    $relative = ([string]$Entry.path).Replace('/', '\')
    $path = Join-Path $Root $relative
    Assert-NoReparseAncestors -Root $Root -Target $path -Label $Label
    $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
    if (
        $item.PSIsContainer -or
        (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
    ) {
        throw "$Label entry must be a canonical regular file."
    }
    if ([int64]$item.Length -ne [int64]$Entry.size) {
        throw "$Label entry size does not match the pinned lock."
    }
    if (
        (Get-FileSha256 -PathValue $item.FullName) -ne
        ([string]$Entry.sha256).ToLowerInvariant()
    ) {
        throw "$Label entry hash does not match the pinned lock."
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
        $relative = ([string]$entry.path).Replace('\', '/')
        $expected[$relative.ToLowerInvariant()] = $true
        [void](Assert-LockedFile -Root $Root -Entry $entry -Label "Prepared Registry Tool Pack")
    }
    $actualFiles = @(
        Get-ChildItem -LiteralPath $Root -Recurse -Force -File
    )
    if ($actualFiles.Count -ne $Files.Count) {
        throw "Prepared Registry Tool Pack contains a missing or unexpected file."
    }
    foreach ($item in $actualFiles) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Prepared Registry Tool Pack contains a reparse entry."
        }
        $relative = $item.FullName.Substring(
            ([IO.Path]::GetFullPath($Root).TrimEnd('\') + '\').Length
        ).Replace('\', '/')
        if (-not $expected.ContainsKey($relative.ToLowerInvariant())) {
            throw "Prepared Registry Tool Pack contains an unexpected file."
        }
    }
    $actualDirectories = @(
        Get-ChildItem -LiteralPath $Root -Recurse -Force -Directory
    )
    foreach ($directory in $actualDirectories) {
        if (($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Prepared Registry Tool Pack contains a reparse directory."
        }
        $relative = $directory.FullName.Substring(
            ([IO.Path]::GetFullPath($Root).TrimEnd('\') + '\').Length
        ).Replace('\', '/')
        if ($relative -ne "Registry") {
            throw "Prepared Registry Tool Pack contains an unexpected directory."
        }
    }
}

$homeFull = Resolve-CanonicalExistingDirectory `
    -PathValue $TraceUsbHome `
    -Label "TRACEUSB_HOME"
$sourceFull = Resolve-CanonicalExistingDirectory `
    -PathValue $SourceRepository `
    -Label "python-registry source repository"

$git = @(
    Get-Command git -CommandType Application -ErrorAction Stop
)[0]
$sourceHead = (
    & $git.Source -C $sourceFull rev-parse --verify HEAD 2>$null
).Trim().ToLowerInvariant()
if ($LASTEXITCODE -ne 0 -or $sourceHead -ne $ExpectedCommit) {
    throw "python-registry source Git HEAD does not match the pinned commit."
}

$lockPath = Join-Path $homeFull `
    "packaging\toolpacks\python-registry-e649a288.lock.json"
Assert-NoReparseAncestors `
    -Root $homeFull `
    -Target $lockPath `
    -Label "Registry Tool Pack lock"
$lockItem = Get-Item -LiteralPath $lockPath -Force -ErrorAction Stop
if (
    $lockItem.PSIsContainer -or
    (($lockItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) -or
    $lockItem.Length -gt 131072
) {
    throw "Registry Tool Pack lock is invalid."
}
$lock = Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8 |
    ConvertFrom-Json
if (
    [string]$lock.schema_version -ne $ExpectedSchema -or
    [string]$lock.component -ne $ExpectedComponent -or
    [string]$lock.pack_version -ne $ExpectedVersion -or
    [string]$lock.pack_directory -ne $ExpectedPackDirectory -or
    [string]$lock.source_kind -ne "git_repository" -or
    [string]$lock.upstream.commit -ne $ExpectedCommit -or
    [string]$lock.upstream.license -ne "Apache-2.0" -or
    [string]$lock.upstream.license_file -ne "LICENSE.TXT" -or
    [int]$lock.file_count -ne $ExpectedFileCount -or
    [int64]$lock.total_bytes -ne $ExpectedTotalBytes -or
    [bool]$lock.closure_policy.pure_python -ne $true -or
    [bool]$lock.closure_policy.site_packages_allowed -ne $false -or
    [bool]$lock.closure_policy.network_allowed -ne $false -or
    [bool]$lock.closure_policy.transaction_log_recovery_included -ne $false -or
    [bool]$lock.closure_policy.registry_log_file_included -ne $false
) {
    throw "Registry Tool Pack lock metadata is invalid."
}
$files = @($lock.files)
if ($files.Count -ne $ExpectedFileCount) {
    throw "Registry Tool Pack lock file count is invalid."
}
$casefoldPaths = @{}
$lockedTotal = [int64]0
$actualLockedPaths = @()
foreach ($entry in $files) {
    $relative = [string]$entry.path
    if (
        [string]::IsNullOrWhiteSpace($relative) -or
        $relative.Contains('\') -or
        $relative.Contains(':') -or
        $relative.StartsWith('/') -or
        $relative.Contains('../') -or
        $relative.Contains('/./')
    ) {
        throw "Registry Tool Pack lock contains an unsafe file path."
    }
    $folded = $relative.ToLowerInvariant()
    if ($casefoldPaths.ContainsKey($folded)) {
        throw "Registry Tool Pack lock paths collide case-insensitively."
    }
    $casefoldPaths[$folded] = $true
    $actualLockedPaths += $relative
    $lockedTotal += [int64]$entry.size
    [void](Assert-LockedFile `
        -Root $sourceFull `
        -Entry $entry `
        -Label "python-registry source")
}
if (
    $lockedTotal -ne $ExpectedTotalBytes -or
    ($actualLockedPaths -join "`n") -ne ($ExpectedFiles -join "`n")
) {
    throw "Registry Tool Pack exact source closure is invalid."
}

$manifestText = ""
foreach ($entry in $files) {
    $manifestText += "{0}|{1}|{2}`n" -f `
        [string]$entry.path,
        [int64]$entry.size,
        ([string]$entry.sha256).ToLowerInvariant()
}
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $manifestBytes = [Text.UTF8Encoding]::new($false).GetBytes($manifestText)
    $manifestDigest = (
        [BitConverter]::ToString($sha.ComputeHash($manifestBytes))
    ).Replace("-", "").ToLowerInvariant()
}
finally {
    $sha.Dispose()
}
if ($manifestDigest -ne ([string]$lock.files_manifest_sha256).ToLowerInvariant()) {
    throw "Registry Tool Pack lock manifest digest is invalid."
}

$toolsRoot = Join-Path $homeFull "tools"
if (-not (Test-Path -LiteralPath $toolsRoot)) {
    New-Item -ItemType Directory -Path $toolsRoot | Out-Null
}
$toolsRoot = Resolve-CanonicalExistingDirectory `
    -PathValue $toolsRoot `
    -Label "TRACEUSB_HOME tools directory"
Assert-NoReparseAncestors `
    -Root $homeFull `
    -Target $toolsRoot `
    -Label "TRACEUSB_HOME tools directory"
$destination = Join-Path $toolsRoot $ExpectedPackDirectory
if (Test-Path -LiteralPath $destination) {
    throw "Registry Tool Pack destination already exists; preparation never overwrites it."
}
$staging = Join-Path $toolsRoot (
    ".{0}.staging-{1}" -f
    $ExpectedPackDirectory,
    [Guid]::NewGuid().ToString("N")
)

$createdStaging = $false
try {
    New-Item -ItemType Directory -Path $staging | Out-Null
    $createdStaging = $true
    foreach ($entry in $files) {
        $relative = ([string]$entry.path).Replace('/', '\')
        $sourceFile = Join-Path $sourceFull $relative
        $targetFile = Join-Path $staging $relative
        $targetParent = Split-Path -Parent $targetFile
        if (-not (Test-Path -LiteralPath $targetParent)) {
            New-Item -ItemType Directory -Path $targetParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $sourceFile -Destination $targetFile
    }
    Assert-ExactPreparedPack -Root $staging -Files $files
    Move-Item -LiteralPath $staging -Destination $destination
    $createdStaging = $false
    Assert-ExactPreparedPack -Root $destination -Files $files
}
finally {
    if ($createdStaging -and (Test-Path -LiteralPath $staging)) {
        $stagingFull = [IO.Path]::GetFullPath($staging)
        $toolsPrefix = [IO.Path]::GetFullPath($toolsRoot).TrimEnd('\') + '\'
        if (
            $stagingFull.StartsWith(
                $toolsPrefix,
                [StringComparison]::OrdinalIgnoreCase
            ) -and
            (Split-Path -Parent $stagingFull) -eq
            [IO.Path]::GetFullPath($toolsRoot) -and
            (Split-Path -Leaf $stagingFull).StartsWith(
                ".$ExpectedPackDirectory.staging-",
                [StringComparison]::Ordinal
            )
        ) {
            Remove-Item `
                -LiteralPath $stagingFull `
                -Recurse `
                -Force `
                -ErrorAction SilentlyContinue
        }
    }
}

Write-Output "registry_toolpack_prepared=True"
Write-Output "registry_toolpack_commit=$ExpectedCommit"
Write-Output "registry_toolpack_file_count=$ExpectedFileCount"
Write-Output "registry_toolpack_total_bytes=$ExpectedTotalBytes"
Write-Output "registry_toolpack_manifest_sha256=$manifestDigest"
