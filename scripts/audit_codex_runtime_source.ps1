[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$SourceDir,

    [string]$SourceLockPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($SourceLockPath)) {
    $SourceLockPath = Join-Path $RepoRoot "runtime\agent\codex-source.lock.json"
}

$ResolvedSourceDir = (Resolve-Path -LiteralPath $SourceDir).Path
$ResolvedSourceLockPath = (Resolve-Path -LiteralPath $SourceLockPath).Path
$SourceLock = Get-Content -LiteralPath $ResolvedSourceLockPath -Raw | ConvertFrom-Json

function Read-SourceText {
    param([Parameter(Mandatory = $true)][string]$RelativePath)

    $Path = Join-Path $ResolvedSourceDir $RelativePath
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return ""
    }
    return [System.IO.File]::ReadAllText($Path)
}

function Write-AuditMarker {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][bool]$Value
    )

    Write-Output ("{0}={1}" -f $Name, $Value)
}

$ActualCommit = ""
& git -C $ResolvedSourceDir rev-parse --verify HEAD 2>$null | ForEach-Object {
    $ActualCommit = $_.Trim()
}
$GitSucceeded = $LASTEXITCODE -eq 0

$LicenseText = Read-SourceText "LICENSE"
$WireApiText = Read-SourceText "codex-rs\model-provider-info\src\lib.rs"
$AppServerReadme = Read-SourceText "codex-rs\app-server\README.md"
$StdioTransportText = Read-SourceText "codex-rs\app-server-transport\src\transport\stdio.rs"
$FeaturesText = Read-SourceText "codex-rs\features\src\lib.rs"
$ConfigTestsText = Read-SourceText "codex-rs\core\src\config\config_tests.rs"
$RmcpClientText = Read-SourceText "codex-rs\rmcp-client\src\lib.rs"
$CoreMcpText = Read-SourceText "codex-rs\core\src\mcp.rs"
$RolloutText = Read-SourceText "codex-rs\core\src\rollout.rs"
$StateDbBridgeText = Read-SourceText "codex-rs\core\src\state_db_bridge.rs"
$StateThreadsText = Read-SourceText "codex-rs\state\src\runtime\threads.rs"

$LockContractValid = (
    $SourceLock.schema_version -eq "traceusb.codex_source_lock.v1" -and
    $SourceLock.repository -eq "https://github.com/openai/codex" -and
    $SourceLock.build_component -eq "traceusb-agent-runtime"
)
$CommitMatches = (
    $LockContractValid -and
    $GitSucceeded -and
    $SourceLock.commit -is [string] -and
    $SourceLock.commit -match '^[0-9a-f]{40}$' -and
    $ActualCommit -eq $SourceLock.commit
)
$LicenseApache2 = (
    $SourceLock.license -eq "Apache-2.0" -and
    $LicenseText -match 'Apache License' -and
    $LicenseText -match 'Version 2\.0'
)

$WireApiResponsesOnly = $false
if ($WireApiText -match '(?s)pub\s+enum\s+WireApi\s*\{(?<WireApiBody>.*?)\}') {
    $WireApiBody = $Matches.WireApiBody
    $WireApiResponsesOnly = (
        $WireApiBody -match '\bResponses\b' -and
        $WireApiBody -notmatch '\bChat\b' -and
        $WireApiText -match 'CHAT_WIRE_API_REMOVED_ERROR'
    )
}

$StdioJsonlDocumented = (
    $AppServerReadme -match '(?i)stdio' -and
    $AppServerReadme -match '(?i)newline-delimited JSON \(JSONL\)' -and
    $StdioTransportText -match 'start_stdio_connection'
)
$WebsocketExperimental = $AppServerReadme -match '(?is)websocket.{0,120}experimental.{0,80}unsupported'
$DynamicToolsExperimental = (
    $AppServerReadme -match '(?is)Dynamic tool calls\s*\(experimental\)' -and
    $AppServerReadme -match 'dynamicTools'
)
$McpClientPresent = (
    $RmcpClientText -match 'Mcp' -and
    $CoreMcpText -match 'Mcp'
)
$ShellToolDisablePresent = (
    $FeaturesText -match 'Feature::ShellTool' -and
    $FeaturesText -match 'key:\s*"shell_tool"' -and
    $ConfigTestsText -match 'shell_tool\s*=\s*false' -and
    $ConfigTestsText -match 'Feature::ShellTool'
)
$UnifiedExecFeaturePresent = (
    $FeaturesText -match 'Feature::UnifiedExec' -and
    $FeaturesText -match 'key:\s*"unified_exec"'
)
$ThreadRolloutPresent = $RolloutText -match 'RolloutRecorder'
$StateDbPresent = (
    $StateDbBridgeText -match '(?i)state_db' -and
    $StateThreadsText -match 'StateRuntime' -and
    $StateThreadsText -match '(?i)Sqlite'
)

$Markers = [ordered]@{
    codex_source_commit_matches = $CommitMatches
    codex_license_apache_2 = $LicenseApache2
    codex_wire_api_responses_only = $WireApiResponsesOnly
    codex_stdio_jsonl_documented = $StdioJsonlDocumented
    codex_websocket_experimental = $WebsocketExperimental
    codex_dynamic_tools_experimental = $DynamicToolsExperimental
    codex_mcp_client_present = $McpClientPresent
    codex_shell_tool_disable_present = $ShellToolDisablePresent
    codex_unified_exec_feature_present = $UnifiedExecFeaturePresent
    codex_thread_rollout_present = $ThreadRolloutPresent
    codex_state_db_present = $StateDbPresent
}

foreach ($Entry in $Markers.GetEnumerator()) {
    Write-AuditMarker -Name $Entry.Key -Value $Entry.Value
}

$AuditPassed = -not ($Markers.Values -contains $false)
if ($AuditPassed) {
    Write-Output "codex_source_audit_status=pass"
} else {
    Write-Output "codex_source_audit_status=fail"
}

if (-not $AuditPassed) {
    exit 1
}
