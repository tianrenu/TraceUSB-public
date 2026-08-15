[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$SourceDir,

    [Parameter(Mandatory = $true)]
    [string]$CargoPath,

    [string]$PythonPath = "",

    [string]$TargetTriple = "x86_64-pc-windows-msvc",

    [string]$SourceLockPath = "",

    [string]$CargoXwinSourceDir = "",

    [string]$LlvmBinDir = "",

    [string]$XwinVersion = "17",

    [string]$XwinSdkVersion = "10.0.26100",

    [string]$XwinCrtVersion = "14.44.17.14",

    [ValidateSet("clang", "clang-cl")]
    [string]$XwinCrossCompiler = "clang",

    [string]$XwinMsvcSysrootUrl = "https://github.com/trcrsired/windows-msvc-sysroot/releases/download/2026-01-16/windows-msvc-sysroot.tar.xz"
)

Set-StrictMode -Version Latest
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

function Resolve-ExistingPath {
    param(
        [Parameter(Mandatory = $true)][string]$PathValue,
        [Parameter(Mandatory = $true)][string]$Label,
        [switch]$Leaf
    )

    if (-not (Test-Path -LiteralPath $PathValue)) {
        throw "$Label not found: $PathValue"
    }
    $Resolved = (Resolve-Path -LiteralPath $PathValue).Path
    if ($Leaf -and -not (Test-Path -LiteralPath $Resolved -PathType Leaf)) {
        throw "$Label must be a file: $Resolved"
    }
    return $Resolved
}

function Get-CompatibleRelativePath {
    param(
        [Parameter(Mandatory = $true)][string]$BasePath,
        [Parameter(Mandatory = $true)][string]$TargetPath
    )

    $ResolvedBasePath = [System.IO.Path]::GetFullPath($BasePath).TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    ) + [System.IO.Path]::DirectorySeparatorChar
    $ResolvedTargetPath = [System.IO.Path]::GetFullPath($TargetPath)
    $BaseUri = New-Object System.Uri($ResolvedBasePath)
    $TargetUri = New-Object System.Uri($ResolvedTargetPath)
    return [System.Uri]::UnescapeDataString(
        $BaseUri.MakeRelativeUri($TargetUri).ToString()
    ).Replace('/', [System.IO.Path]::DirectorySeparatorChar)
}

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($ArgumentList -join ' ')"
        }
    }
    finally {
        Pop-Location
    }
}

function Initialize-XwinSdkJunctions {
    param(
        [Parameter(Mandatory = $true)][string]$CacheDir,
        [Parameter(Mandatory = $true)][string]$SdkVersion
    )

    if ($env:OS -ne "Windows_NT") {
        return
    }

    $CacheRoot = [System.IO.Path]::GetFullPath($CacheDir)
    $SdkRoot = Join-Path $CacheRoot "xwin\sdk"
    $IncludeRoot = Join-Path $SdkRoot "include"
    $LibRoot = Join-Path $SdkRoot "lib"
    New-Item -ItemType Directory -Force -Path $IncludeRoot, $LibRoot | Out-Null

    foreach ($ParentPath in @($IncludeRoot, $LibRoot)) {
        $ResolvedParent = (Resolve-Path -LiteralPath $ParentPath).Path
        if (-not $ResolvedParent.StartsWith(
            $CacheRoot,
            [System.StringComparison]::OrdinalIgnoreCase
        )) {
            throw "Refusing to create an xwin SDK junction outside the build cache: $ResolvedParent"
        }

        $JunctionPath = Join-Path $ResolvedParent $SdkVersion
        if (-not (Test-Path -LiteralPath $JunctionPath)) {
            # xwin 0.9 creates this version alias as a symlink even on a
            # case-insensitive Windows filesystem. A directory junction is
            # equivalent for clang-cl and does not require Developer Mode.
            New-Item -ItemType Junction -Path $JunctionPath -Target $ResolvedParent | Out-Null
        }
    }
}

function Initialize-PatchedCodexSource {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$SourceDir,
        [Parameter(Mandatory = $true)][string]$PatchPath,
        [Parameter(Mandatory = $true)][string]$BaseCommit
    )

    $ResolvedPatchPath = Resolve-ExistingPath `
        -PathValue $PatchPath `
        -Label "TraceUSB Codex runtime source patch" `
        -Leaf
    $ResolvedSourceDir = Resolve-ExistingPath `
        -PathValue $SourceDir `
        -Label "Pinned Codex source"
    if ($BaseCommit -notmatch '^[0-9a-f]{40}$') {
        throw "Codex source patch base commit must be a full lowercase 40-character SHA."
    }

    $SourceHead = ((& git -C $ResolvedSourceDir rev-parse --verify HEAD) |
        Select-Object -First 1).Trim()
    if ($LASTEXITCODE -ne 0 -or $SourceHead -ne $BaseCommit) {
        throw "Pinned Codex source HEAD does not match the source patch base commit."
    }

    # Keep the patched checkout short on Windows. The pinned source contains
    # snapshot filenames that exceed MAX_PATH when copied below the commit-
    # scoped Cargo target directory. A detached worktree also guarantees that
    # only files from the pinned commit enter the patched build source.
    $StageRoot = Join-Path $RepoRoot "build\upstream"
    New-Item -ItemType Directory -Force -Path $StageRoot | Out-Null
    $ResolvedStageRoot = [System.IO.Path]::GetFullPath($StageRoot).TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    ) + [System.IO.Path]::DirectorySeparatorChar
    $StagedSource = Join-Path $StageRoot (
        "codex-{0}-traceusb" -f $BaseCommit.Substring(0, 8)
    )
    $ResolvedStagedSource = [System.IO.Path]::GetFullPath($StagedSource)
    if (-not $ResolvedStagedSource.StartsWith(
        $ResolvedStageRoot,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Refusing to stage patched Codex source outside the source stage root: $ResolvedStagedSource"
    }
    if ($ResolvedStagedSource -eq $ResolvedSourceDir) {
        throw "Refusing to apply the TraceUSB patch to the pinned Codex checkout."
    }

    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @("-c", "core.longpaths=true", "worktree", "prune") `
        -WorkingDirectory $ResolvedSourceDir | Out-Null
    $RegisteredWorktrees = @(
        & git -C $ResolvedSourceDir -c core.quotePath=false worktree list --porcelain
    )
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect Codex source worktrees."
    }
    $StagedSourceRegistered = $false
    foreach ($Line in $RegisteredWorktrees) {
        if (-not $Line.StartsWith("worktree ")) {
            continue
        }
        $RegisteredPath = [System.IO.Path]::GetFullPath($Line.Substring(9))
        if ($RegisteredPath -eq $ResolvedStagedSource) {
            $StagedSourceRegistered = $true
            break
        }
    }
    if ($StagedSourceRegistered) {
        Invoke-CheckedCommand `
            -FilePath "git" `
            -ArgumentList @(
                "-c", "core.longpaths=true", "worktree", "remove", "--force",
                $ResolvedStagedSource
            ) `
            -WorkingDirectory $ResolvedSourceDir | Out-Null
    }
    elseif (Test-Path -LiteralPath $ResolvedStagedSource) {
        # The absolute path was checked against $ResolvedStageRoot above.
        Remove-Item -LiteralPath $ResolvedStagedSource -Recurse -Force
    }
    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @(
            "-c", "core.longpaths=true", "worktree", "add", "--force", "--detach",
            $ResolvedStagedSource, $BaseCommit
        ) `
        -WorkingDirectory $ResolvedSourceDir | Out-Null

    $StagedHead = ((& git -C $ResolvedStagedSource rev-parse --verify HEAD) |
        Select-Object -First 1).Trim()
    if ($LASTEXITCODE -ne 0 -or $StagedHead -ne $BaseCommit) {
        throw "Detached Codex source stage does not match the patch base commit."
    }
    & git -C $ResolvedStagedSource symbolic-ref --quiet HEAD 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        throw "TraceUSB Codex source stage must use a detached HEAD."
    }

    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @("apply", "--check", "--whitespace=error-all", $ResolvedPatchPath) `
        -WorkingDirectory $ResolvedStagedSource | Out-Null
    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @("apply", "--whitespace=error-all", $ResolvedPatchPath) `
        -WorkingDirectory $ResolvedStagedSource | Out-Null

    $ExpectedPatchedFiles = @(
        "codex-rs/core/src/mcp_tool_call.rs",
        "codex-rs/core/src/mcp_tool_call_tests.rs",
        "codex-rs/core/src/tools/parallel.rs"
    )
    $ActualPatchedFiles = @(
        & git -C $ResolvedStagedSource diff --name-only -- |
            Sort-Object
    )
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect the patched Codex source stage."
    }
    $PatchFileDifference = @(
        Compare-Object `
            -ReferenceObject ($ExpectedPatchedFiles | Sort-Object) `
            -DifferenceObject $ActualPatchedFiles
    )
    if ($PatchFileDifference.Count -ne 0) {
        throw "TraceUSB Codex source patch changed an unexpected file set: $($ActualPatchedFiles -join ', ')"
    }
    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @("diff", "--check") `
        -WorkingDirectory $ResolvedStagedSource | Out-Null

    $PatchedMcpSource = Join-Path $ResolvedStagedSource "codex-rs\core\src\mcp_tool_call.rs"
    if (-not (Select-String `
        -LiteralPath $PatchedMcpSource `
        -SimpleMatch 'traceusb/runtimeCallId' `
        -Quiet)) {
        throw "Patched Codex source does not contain the TraceUSB runtime call ID metadata key."
    }
    $PatchedParallelSource = Join-Path $ResolvedStagedSource "codex-rs\core\src\tools\parallel.rs"
    $RequiredTraceUsbDispatcherMarkers = @(
        "TraceUsbSerialDispatcher",
        "should_use_traceusb_serial_dispatcher",
        'TRACEUSB_MCP_NAMESPACE: &str = "mcp__traceusb"',
        "ToolCallSource::Direct",
        "supports_parallel_tool_calls"
    )
    foreach ($Marker in $RequiredTraceUsbDispatcherMarkers) {
        if (-not (Select-String `
            -LiteralPath $PatchedParallelSource `
            -SimpleMatch $Marker `
            -Quiet)) {
            throw "Patched Codex source is missing the TraceUSB serial dispatcher marker: $Marker"
        }
    }
    $PinnedSourceChanges = @(
        & git -C $ResolvedSourceDir status --porcelain --untracked-files=no
    )
    if ($LASTEXITCODE -ne 0 -or $PinnedSourceChanges.Count -ne 0) {
        throw "Pinned Codex source changed while preparing the detached patch stage."
    }

    return [pscustomobject]@{
        SourceDir = $ResolvedStagedSource
        BaseCommit = $BaseCommit
        PatchFile = (Get-CompatibleRelativePath `
            -BasePath $RepoRoot `
            -TargetPath $ResolvedPatchPath).Replace("\", "/")
        PatchSha256 = Get-FileSha256 -PathValue $ResolvedPatchPath
        PatchApplied = $true
        PatchApplyMode = "detached-worktree"
        PatchedFiles = $ExpectedPatchedFiles
    }
}

function Resolve-CargoXwinSource {
    param(
        [Parameter(Mandatory = $true)][string]$CargoExecutable,
        [string]$ExplicitSourceDir
    )

    if (-not [string]::IsNullOrWhiteSpace($ExplicitSourceDir)) {
        return Resolve-ExistingPath `
            -PathValue $ExplicitSourceDir `
            -Label "cargo-xwin 0.23.0 source"
    }

    $CargoHome = Split-Path -Parent (Split-Path -Parent $CargoExecutable)
    $RegistrySourceRoot = Join-Path $CargoHome "registry\src"
    if (-not (Test-Path -LiteralPath $RegistrySourceRoot -PathType Container)) {
        throw "Cargo registry source root not found; pass -CargoXwinSourceDir explicitly: $RegistrySourceRoot"
    }

    $Candidates = @(
        Get-ChildItem -LiteralPath $RegistrySourceRoot -Directory |
            ForEach-Object { Join-Path $_.FullName "cargo-xwin-0.23.0" } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Container }
    )
    if ($Candidates.Count -ne 1) {
        throw "Expected exactly one cargo-xwin-0.23.0 source directory, found $($Candidates.Count); pass -CargoXwinSourceDir explicitly."
    }
    return (Resolve-Path -LiteralPath $Candidates[0]).Path
}

function Initialize-PatchedCargoXwinDriver {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$BuildRoot,
        [Parameter(Mandatory = $true)][string]$CargoExecutable,
        [Parameter(Mandatory = $true)][string]$CargoXwinSource,
        [Parameter(Mandatory = $true)][string]$PatchPath
    )

    $ExpectedClangSourceSha256 = "93e998f8c728d3f67f67321ba446f197296d2e8e24b0971d9ff132482b6ae4a2"
    $ExpectedCargoLockSha256 = "d56d4314178e292c6804ab7a800bd0ffbc7cc9ee235928a25ea052b4019355a4"
    $CargoXwinRepository = "https://github.com/rust-cross/cargo-xwin"
    $CargoXwinLicense = "MIT"
    $OriginalClangSource = Resolve-ExistingPath `
        -PathValue (Join-Path $CargoXwinSource "src\compiler\clang.rs") `
        -Label "cargo-xwin clang backend" `
        -Leaf
    $OriginalCargoLock = Resolve-ExistingPath `
        -PathValue (Join-Path $CargoXwinSource "Cargo.lock") `
        -Label "cargo-xwin Cargo.lock" `
        -Leaf
    $OriginalLicense = Resolve-ExistingPath `
        -PathValue (Join-Path $CargoXwinSource "LICENSE") `
        -Label "cargo-xwin license" `
        -Leaf
    $ResolvedPatchPath = Resolve-ExistingPath `
        -PathValue $PatchPath `
        -Label "TraceUSB cargo-xwin compatibility patch" `
        -Leaf

    $SourceSha256 = Get-FileSha256 -PathValue $OriginalClangSource
    $LockSha256 = Get-FileSha256 -PathValue $OriginalCargoLock
    if ($SourceSha256 -ne $ExpectedClangSourceSha256) {
        throw "cargo-xwin clang backend SHA256 mismatch: $SourceSha256"
    }
    if ($LockSha256 -ne $ExpectedCargoLockSha256) {
        throw "cargo-xwin Cargo.lock SHA256 mismatch: $LockSha256"
    }

    $PatchSha256 = Get-FileSha256 -PathValue $ResolvedPatchPath
    $DriverRoot = Join-Path $BuildRoot "build-tools\cargo-xwin-0.23.0-traceusb"
    $StagedSource = Join-Path $DriverRoot "source"
    $DriverTargetDir = Join-Path $DriverRoot "target"
    $ResolvedBuildRoot = [System.IO.Path]::GetFullPath($BuildRoot).TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    ) + [System.IO.Path]::DirectorySeparatorChar
    $ResolvedStagedSource = [System.IO.Path]::GetFullPath($StagedSource)
    if (-not $ResolvedStagedSource.StartsWith(
        $ResolvedBuildRoot,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Refusing to stage patched cargo-xwin outside the build root: $ResolvedStagedSource"
    }
    if (Test-Path -LiteralPath $ResolvedStagedSource) {
        Remove-Item -LiteralPath $ResolvedStagedSource -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $DriverRoot, $DriverTargetDir | Out-Null
    Copy-Item -LiteralPath $CargoXwinSource -Destination $ResolvedStagedSource -Recurse

    $StagedSourceRelative = (Get-CompatibleRelativePath `
        -BasePath $RepoRoot `
        -TargetPath $ResolvedStagedSource).Replace("\", "/")
    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @(
            "apply", "--no-index", "--unidiff-zero", "--check",
            "--directory=$StagedSourceRelative", $ResolvedPatchPath
        ) `
        -WorkingDirectory $RepoRoot
    Invoke-CheckedCommand `
        -FilePath "git" `
        -ArgumentList @(
            "apply", "--no-index", "--unidiff-zero",
            "--directory=$StagedSourceRelative", $ResolvedPatchPath
        ) `
        -WorkingDirectory $RepoRoot

    $PatchedClangSource = Join-Path $ResolvedStagedSource "src\compiler\clang.rs"
    if (Select-String `
        -LiteralPath $PatchedClangSource `
        -SimpleMatch "__msvc_vcruntime_intrinsics" `
        -Quiet) {
        throw "Patched cargo-xwin still injects __msvc_vcruntime_intrinsics."
    }

    $PreviousCargoTargetDir = $env:CARGO_TARGET_DIR
    $PreviousCargoExecutable = $env:CARGO
    try {
        $env:CARGO_TARGET_DIR = $DriverTargetDir
        $env:CARGO = $CargoExecutable
        Invoke-CheckedCommand `
            -FilePath $CargoExecutable `
            -ArgumentList @(
                "build", "--locked", "--release",
                "--manifest-path", (Join-Path $ResolvedStagedSource "Cargo.toml"),
                "--bin", "cargo-xwin"
            ) `
            -WorkingDirectory $ResolvedStagedSource
    }
    finally {
        $env:CARGO_TARGET_DIR = $PreviousCargoTargetDir
        $env:CARGO = $PreviousCargoExecutable
    }

    $DriverBinary = Join-Path $DriverTargetDir "release\cargo-xwin.exe"
    if (-not (Test-Path -LiteralPath $DriverBinary -PathType Leaf)) {
        throw "Patched cargo-xwin build succeeded without the expected binary: $DriverBinary"
    }
    $DriverVersion = ((& $DriverBinary --version) | Select-Object -First 1).Trim()
    if ($DriverVersion -notmatch '0\.23\.0') {
        throw "Patched cargo-xwin 0.23.0 is required, got: $DriverVersion"
    }

    return [pscustomobject]@{
        Binary = (Resolve-Path -LiteralPath $DriverBinary).Path
        Version = $DriverVersion
        Repository = $CargoXwinRepository
        License = $CargoXwinLicense
        SourceSha256 = $SourceSha256
        LockSha256 = $LockSha256
        PatchFile = (Get-CompatibleRelativePath `
            -BasePath $RepoRoot `
            -TargetPath $ResolvedPatchPath).Replace("\", "/")
        PatchSha256 = $PatchSha256
        BinarySha256 = Get-FileSha256 -PathValue $DriverBinary
        LicenseSha256 = Get-FileSha256 -PathValue $OriginalLicense
    }
}

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($SourceLockPath)) {
    $SourceLockPath = Join-Path $RepoRoot "runtime\agent\codex-source.lock.json"
}

$ResolvedSourceDir = Resolve-ExistingPath -PathValue $SourceDir -Label "Pinned Codex source"
$ResolvedCargoPath = Resolve-ExistingPath -PathValue $CargoPath -Label "Cargo executable" -Leaf
$ResolvedPythonPath = ""
if (-not [string]::IsNullOrWhiteSpace($PythonPath)) {
    $ResolvedPythonPath = Resolve-ExistingPath -PathValue $PythonPath -Label "Build helper Python" -Leaf
}
$ResolvedSourceLockPath = Resolve-ExistingPath -PathValue $SourceLockPath -Label "Codex source lock" -Leaf
$ResolvedCargoXwinSourceDir = ""
$ResolvedLlvmBinDir = ""
$LlvmClangVersion = $null
$LlvmLldLinkVersion = $null
$SourceLock = Get-Content -LiteralPath $ResolvedSourceLockPath -Raw | ConvertFrom-Json

foreach ($FlagVariable in @("CFLAGS", "CXXFLAGS", "AWS_LC_SYS_CFLAGS")) {
    $FlagValue = [Environment]::GetEnvironmentVariable($FlagVariable)
    if (-not [string]::IsNullOrWhiteSpace($FlagValue)) {
        throw "$FlagVariable must be unset for a reproducible cross-build."
    }
}

if ($SourceLock.schema_version -ne "traceusb.codex_source_lock.v1") {
    throw "Unsupported Codex source-lock schema: $($SourceLock.schema_version)"
}
if ($SourceLock.commit -notmatch '^[0-9a-f]{40}$') {
    throw "Source lock commit must be a full lowercase 40-character SHA."
}

$SourceChanges = @(& git -C $ResolvedSourceDir status --porcelain --untracked-files=no)
if ($LASTEXITCODE -ne 0) {
    throw "Could not inspect pinned Codex source worktree state."
}
if ($SourceChanges.Count -ne 0) {
    throw "Pinned Codex source contains tracked modifications; refusing an unprovenanced build."
}
$CargoVersion = ((& $ResolvedCargoPath --version) | Select-Object -First 1).Trim()

$AuditScript = Join-Path $PSScriptRoot "audit_codex_runtime_source.ps1"
& powershell -NoProfile -ExecutionPolicy Bypass -File $AuditScript `
    -SourceDir $ResolvedSourceDir `
    -SourceLockPath $ResolvedSourceLockPath
if ($LASTEXITCODE -ne 0) {
    throw "Pinned Codex source audit failed."
}

$BuildRoot = Join-Path $RepoRoot ("build\agent-runtime\{0}" -f $SourceLock.commit)
$CargoTargetDir = Join-Path $BuildRoot "cargo-target"
$XwinCacheDir = Join-Path $BuildRoot "xwin-cache"
$RuntimePath = Join-Path $BuildRoot "traceusb-agent-runtime.exe"
$LicenseDir = Join-Path $BuildRoot "licenses"
$CargoXwinPatchPath = Join-Path $RepoRoot "runtime\agent\patches\cargo-xwin-0.23.0-clang-resource-intrinsics.patch"
$CodexSourcePatchPath = Join-Path $RepoRoot "runtime\agent\patches\codex-b24aa201-traceusb-runtime-call-id.patch"
New-Item -ItemType Directory -Force -Path $BuildRoot, $CargoTargetDir, $XwinCacheDir, $LicenseDir | Out-Null
$PatchedCodexSource = Initialize-PatchedCodexSource `
    -RepoRoot $RepoRoot `
    -SourceDir $ResolvedSourceDir `
    -PatchPath $CodexSourcePatchPath `
    -BaseCommit $SourceLock.commit
if ($TargetTriple -match '-pc-windows-msvc$') {
    if ([string]::IsNullOrWhiteSpace($LlvmBinDir)) {
        $LlvmBinDir = Join-Path $RepoRoot "build\toolchains\llvm\bin"
    }
    $ResolvedLlvmBinDir = Resolve-ExistingPath `
        -PathValue $LlvmBinDir `
        -Label "LLVM binary directory"
    $ClangPath = Resolve-ExistingPath `
        -PathValue (Join-Path $ResolvedLlvmBinDir "clang.exe") `
        -Label "LLVM clang executable" `
        -Leaf
    $LldLinkPath = Resolve-ExistingPath `
        -PathValue (Join-Path $ResolvedLlvmBinDir "lld-link.exe") `
        -Label "LLVM lld-link executable" `
        -Leaf
    $LlvmClangVersion = ((& $ClangPath --version) | Select-Object -First 1).Trim()
    $LlvmLldLinkVersion = ((& $LldLinkPath --version) | Select-Object -First 1).Trim()
}
if ($TargetTriple -match '-pc-windows-msvc$' -and $XwinCrossCompiler -eq "clang-cl") {
    Initialize-XwinSdkJunctions -CacheDir $XwinCacheDir -SdkVersion $XwinSdkVersion
}

$PreviousCargoTargetDir = $env:CARGO_TARGET_DIR
$PreviousCargoExecutable = $env:CARGO
$PreviousPython = $env:PYTHON
$PreviousXwinCacheDir = $env:XWIN_CACHE_DIR
$PreviousXwinArch = $env:XWIN_ARCH
$PreviousXwinVariant = $env:XWIN_VARIANT
$PreviousXwinVersion = $env:XWIN_VERSION
$PreviousXwinSdkVersion = $env:XWIN_SDK_VERSION
$PreviousXwinCrtVersion = $env:XWIN_CRT_VERSION
$PreviousXwinHttpRetries = $env:XWIN_HTTP_RETRIES
$PreviousXwinCrossCompiler = $env:XWIN_CROSS_COMPILER
$PreviousXwinMsvcSysrootUrl = $env:XWIN_MSVC_SYSROOT_DOWNLOAD_URL
$PreviousAwsLcPrebuiltNasm = $env:AWS_LC_SYS_PREBUILT_NASM
$PreviousPath = $env:PATH
$env:CARGO_TARGET_DIR = $CargoTargetDir
$env:CARGO = $ResolvedCargoPath
$env:XWIN_CACHE_DIR = $XwinCacheDir
if (-not [string]::IsNullOrWhiteSpace($ResolvedLlvmBinDir)) {
    $env:PATH = "$ResolvedLlvmBinDir;$env:PATH"
}
if (-not [string]::IsNullOrWhiteSpace($ResolvedPythonPath)) {
    $env:PYTHON = $ResolvedPythonPath
}
try {
    $BuildDriver = "cargo"
    $BuildDriverVersion = $CargoVersion
    $BuildDriverExecutable = $ResolvedCargoPath
    $PatchedCargoXwin = $null
    $CargoArgs = @("build")
    if ($TargetTriple -match '-pc-windows-msvc$') {
        $ResolvedCargoXwinSourceDir = Resolve-CargoXwinSource `
            -CargoExecutable $ResolvedCargoPath `
            -ExplicitSourceDir $CargoXwinSourceDir
        $PatchedCargoXwin = Initialize-PatchedCargoXwinDriver `
            -RepoRoot $RepoRoot `
            -BuildRoot $BuildRoot `
            -CargoExecutable $ResolvedCargoPath `
            -CargoXwinSource $ResolvedCargoXwinSourceDir `
            -PatchPath $CargoXwinPatchPath
        $BuildDriver = "cargo-xwin-0.23.0-traceusb"
        $BuildDriverVersion = $PatchedCargoXwin.Version
        $BuildDriverExecutable = $PatchedCargoXwin.Binary
        $env:XWIN_ARCH = "x86_64"
        $env:XWIN_VARIANT = "desktop"
        $env:XWIN_VERSION = $XwinVersion
        $env:XWIN_SDK_VERSION = $XwinSdkVersion
        $env:XWIN_CRT_VERSION = $XwinCrtVersion
        $env:XWIN_HTTP_RETRIES = "6"
        $env:XWIN_CROSS_COMPILER = $XwinCrossCompiler
        $env:XWIN_MSVC_SYSROOT_DOWNLOAD_URL = $XwinMsvcSysrootUrl
        if ($XwinCrossCompiler -eq "clang") {
            # Prebuilt NASM avoids a separate assembler dependency. The
            # patched driver fixes the target C/C++ include order uniformly;
            # there are intentionally no crate-specific CFLAGS workarounds.
            $env:AWS_LC_SYS_PREBUILT_NASM = "1"
        }
        $CargoArgs = @(
            "xwin", "build",
            "--cross-compiler", $XwinCrossCompiler,
            "--xwin-version", $XwinVersion,
            "--xwin-sdk-version", $XwinSdkVersion,
            "--xwin-crt-version", $XwinCrtVersion,
            "--xwin-http-retries", "6"
        )
    }
    $CargoArgs += @(
        "--locked",
        "--release",
        "--package", "codex-app-server",
        "--bin", "codex-app-server",
        "--target", $TargetTriple
    )
    Invoke-CheckedCommand `
        -FilePath $BuildDriverExecutable `
        -ArgumentList $CargoArgs `
        -WorkingDirectory (Join-Path $PatchedCodexSource.SourceDir "codex-rs")
}
finally {
    $env:CARGO_TARGET_DIR = $PreviousCargoTargetDir
    $env:CARGO = $PreviousCargoExecutable
    $env:PYTHON = $PreviousPython
    $env:XWIN_CACHE_DIR = $PreviousXwinCacheDir
    $env:XWIN_ARCH = $PreviousXwinArch
    $env:XWIN_VARIANT = $PreviousXwinVariant
    $env:XWIN_VERSION = $PreviousXwinVersion
    $env:XWIN_SDK_VERSION = $PreviousXwinSdkVersion
    $env:XWIN_CRT_VERSION = $PreviousXwinCrtVersion
    $env:XWIN_HTTP_RETRIES = $PreviousXwinHttpRetries
    $env:XWIN_CROSS_COMPILER = $PreviousXwinCrossCompiler
    $env:XWIN_MSVC_SYSROOT_DOWNLOAD_URL = $PreviousXwinMsvcSysrootUrl
    $env:AWS_LC_SYS_PREBUILT_NASM = $PreviousAwsLcPrebuiltNasm
    $env:PATH = $PreviousPath
}

$BuiltBinary = Join-Path $CargoTargetDir ("{0}\release\codex-app-server.exe" -f $TargetTriple)
if (-not (Test-Path -LiteralPath $BuiltBinary -PathType Leaf)) {
    throw "Cargo succeeded but the expected app-server binary was not found: $BuiltBinary"
}

Copy-Item -LiteralPath $BuiltBinary -Destination $RuntimePath -Force
Copy-Item -LiteralPath (Join-Path $ResolvedSourceDir "LICENSE") -Destination (Join-Path $LicenseDir "LICENSE") -Force
Copy-Item -LiteralPath (Join-Path $ResolvedSourceDir "NOTICE") -Destination (Join-Path $LicenseDir "NOTICE") -Force

$BinarySha256 = Get-FileSha256 -PathValue $RuntimePath
$Component = [ordered]@{
    schema_version = "traceusb.agent_runtime_component.v1"
    component_name = "traceusb-agent-runtime"
    upstream = [ordered]@{
        repository = $SourceLock.repository
        commit = $SourceLock.commit
        license = $SourceLock.license
    }
    build = [ordered]@{
        profile = "release"
        target = $TargetTriple
        driver = $BuildDriver
        cargo_version = $CargoVersion
        driver_version = $BuildDriverVersion
        xwin_version = $(if ($PatchedCargoXwin) { $XwinVersion } else { $null })
        xwin_sdk_version = $(if ($PatchedCargoXwin) { $XwinSdkVersion } else { $null })
        xwin_crt_version = $(if ($PatchedCargoXwin) { $XwinCrtVersion } else { $null })
        xwin_arch = $(if ($PatchedCargoXwin) { "x86_64" } else { $null })
        xwin_cross_compiler = $(if ($PatchedCargoXwin) { $XwinCrossCompiler } else { $null })
        llvm_clang_version = $LlvmClangVersion
        llvm_lld_link_version = $LlvmLldLinkVersion
        xwin_msvc_sysroot_url = $(if ($PatchedCargoXwin -and $XwinCrossCompiler -eq "clang") { $XwinMsvcSysrootUrl } else { $null })
        cross_compile_compatibility = $(if ($PatchedCargoXwin -and $XwinCrossCompiler -eq "clang") { "clang-resource-intrinsics-cargo-xwin-patch-v1" } else { $null })
        xwin_sdk_link_strategy = $(if ($PatchedCargoXwin -and $XwinCrossCompiler -eq "clang-cl" -and $env:OS -eq "Windows_NT") { "junction" } else { $null })
        driver_source_repository = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.Repository } else { $null })
        driver_source_version = $(if ($PatchedCargoXwin) { "0.23.0" } else { $null })
        driver_source_license = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.License } else { $null })
        driver_source_sha256 = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.SourceSha256 } else { $null })
        driver_lock_sha256 = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.LockSha256 } else { $null })
        driver_license_sha256 = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.LicenseSha256 } else { $null })
        driver_patch_file = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.PatchFile } else { $null })
        driver_patch_sha256 = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.PatchSha256 } else { $null })
        driver_binary_sha256 = $(if ($PatchedCargoXwin) { $PatchedCargoXwin.BinarySha256 } else { $null })
        source_base_commit = $PatchedCodexSource.BaseCommit
        source_patch_file = $PatchedCodexSource.PatchFile
        source_patch_sha256 = $PatchedCodexSource.PatchSha256
        source_patch_applied = $PatchedCodexSource.PatchApplied
        source_patch_apply_mode = $PatchedCodexSource.PatchApplyMode
        source_patch_files = $PatchedCodexSource.PatchedFiles
        built_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        source_modified = $true
    }
    binary = [ordered]@{
        file = "traceusb-agent-runtime.exe"
        sha256 = $BinarySha256
    }
    license_files = @("licenses/LICENSE", "licenses/NOTICE")
}

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$ComponentPath = Join-Path $BuildRoot "component.json"
[System.IO.File]::WriteAllText(
    $ComponentPath,
    ($Component | ConvertTo-Json -Depth 8),
    $Utf8NoBom
)

Write-Output "agent_runtime_build_status=pass"
Write-Output "agent_runtime_upstream_commit=$($SourceLock.commit)"
Write-Output "agent_runtime_target=$TargetTriple"
Write-Output "agent_runtime_binary=$RuntimePath"
Write-Output "agent_runtime_binary_sha256=$BinarySha256"
Write-Output "agent_runtime_component_manifest=$ComponentPath"
