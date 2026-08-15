from __future__ import annotations

from dataclasses import dataclass


WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA = (
    "traceusb.windows_host_collector_output.v1"
)
WINDOWS_HOST_COLLECTION_SCHEMA = "traceusb.windows_host_collection.v1"
WINDOWS_HOST_COLLECTION_TOOL_NAME = "windows_host_collect"


@dataclass(frozen=True, slots=True)
class WindowsHostCollectorProfile:
    collector: str
    collection_id: str
    source_type: str
    filename: str
    row_limit: int
    timeout_seconds: int
    command_text: str


_COMMON_HEADER = r"""$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
function Limit-Text {
  param([object]$Value, [int]$MaximumLength)
  if ($null -eq $Value) { return $null }
  $Text = [string]$Value
  if ($Text.Length -le $MaximumLength) { return $Text }
  return $Text.Substring(0, $MaximumLength)
}
"""


PROCESS_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""$Limit = 5000
$Items = @(Get-CimInstance Win32_Process -ErrorAction Stop | Select-Object -First ($Limit + 1))
$HasMore = $Items.Count -gt $Limit
if ($HasMore) { $Items = @($Items | Select-Object -First $Limit) }
$Rows = @($Items | ForEach-Object {
  [ordered]@{
    ProcessId = [int64]$_.ProcessId
    ParentProcessId = [int64]$_.ParentProcessId
    Name = Limit-Text $_.Name 512
    ExecutablePath = Limit-Text $_.ExecutablePath 2048
    CommandLine = Limit-Text $_.CommandLine 4096
  }
})
[ordered]@{
  schema_version = 'traceusb.windows_host_collector_output.v1'
  collector = 'processes'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


TCP_CONNECTION_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""$Limit = 20000
$Items = @(Get-NetTCPConnection -ErrorAction Stop | Select-Object -First ($Limit + 1))
$HasMore = $Items.Count -gt $Limit
if ($HasMore) { $Items = @($Items | Select-Object -First $Limit) }
$Rows = @($Items | ForEach-Object {
  [ordered]@{
    LocalAddress = Limit-Text $_.LocalAddress 64
    LocalPort = [int64]$_.LocalPort
    RemoteAddress = Limit-Text $_.RemoteAddress 64
    RemotePort = [int64]$_.RemotePort
    State = Limit-Text $_.State 64
    OwningProcess = [int64]$_.OwningProcess
  }
})
[ordered]@{
  schema_version = 'traceusb.windows_host_collector_output.v1'
  collector = 'tcp_connections'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


SERVICE_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""$Limit = 10000
$Items = @(Get-CimInstance Win32_Service -ErrorAction Stop | Select-Object -First ($Limit + 1))
$HasMore = $Items.Count -gt $Limit
if ($HasMore) { $Items = @($Items | Select-Object -First $Limit) }
$Rows = @($Items | ForEach-Object {
  [ordered]@{
    Name = Limit-Text $_.Name 512
    DisplayName = Limit-Text $_.DisplayName 512
    State = Limit-Text $_.State 64
    StartMode = Limit-Text $_.StartMode 64
    PathName = Limit-Text $_.PathName 4096
    StartName = Limit-Text $_.StartName 512
  }
})
[ordered]@{
  schema_version = 'traceusb.windows_host_collector_output.v1'
  collector = 'services'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


WINDOWS_HOST_COLLECTOR_PROFILES: tuple[WindowsHostCollectorProfile, ...] = (
    WindowsHostCollectorProfile(
        collector="processes",
        collection_id="windows_host.processes.v1",
        source_type="windows_process",
        filename="processes.csv",
        row_limit=5_000,
        timeout_seconds=120,
        command_text=PROCESS_COLLECTION_COMMAND,
    ),
    WindowsHostCollectorProfile(
        collector="tcp_connections",
        collection_id="windows_host.tcp_connections.v1",
        source_type="windows_netstat",
        filename="tcp_connections.csv",
        row_limit=20_000,
        timeout_seconds=120,
        command_text=TCP_CONNECTION_COLLECTION_COMMAND,
    ),
    WindowsHostCollectorProfile(
        collector="services",
        collection_id="windows_host.services.v1",
        source_type="windows_services",
        filename="services.json",
        row_limit=10_000,
        timeout_seconds=120,
        command_text=SERVICE_COLLECTION_COMMAND,
    ),
)

WINDOWS_HOST_COLLECTOR_BY_NAME = {
    profile.collector: profile for profile in WINDOWS_HOST_COLLECTOR_PROFILES
}


__all__ = [
    "PROCESS_COLLECTION_COMMAND",
    "SERVICE_COLLECTION_COMMAND",
    "TCP_CONNECTION_COLLECTION_COMMAND",
    "WINDOWS_HOST_COLLECTION_SCHEMA",
    "WINDOWS_HOST_COLLECTION_TOOL_NAME",
    "WINDOWS_HOST_COLLECTOR_BY_NAME",
    "WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA",
    "WINDOWS_HOST_COLLECTOR_PROFILES",
    "WindowsHostCollectorProfile",
]
