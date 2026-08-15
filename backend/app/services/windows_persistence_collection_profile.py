from __future__ import annotations

from dataclasses import dataclass


WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA = (
    "traceusb.windows_persistence_collector_output.v1"
)
WINDOWS_PERSISTENCE_COLLECTION_SCHEMA = (
    "traceusb.windows_persistence_collection.v1"
)
WINDOWS_PERSISTENCE_COLLECTION_TOOL_NAME = "windows_persistence_collect"


@dataclass(frozen=True, slots=True)
class WindowsPersistenceCollectorProfile:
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


SCHEDULED_TASK_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""$Limit = 10000
$Items = @(Get-ScheduledTask -ErrorAction Stop |
  Sort-Object TaskPath, TaskName |
  Select-Object -First ($Limit + 1))
$HasMore = $Items.Count -gt $Limit
if ($HasMore) { $Items = @($Items | Select-Object -First $Limit) }
$Rows = @($Items | ForEach-Object {
  $ActionTexts = @($_.Actions | ForEach-Object {
    $Execute = Limit-Text $_.Execute 4096
    $Arguments = Limit-Text $_.Arguments 4096
    $ClassId = Limit-Text $_.ClassId 512
    if ($Execute) {
      if ($Arguments) { return ('"' + $Execute + '" ' + $Arguments) }
      return ('"' + $Execute + '"')
    }
    if ($ClassId) { return ('ComHandler:' + $ClassId) }
    return (Limit-Text $_.CimClass.CimClassName 512)
  })
  [ordered]@{
    TaskName = Limit-Text $_.TaskName 1024
    TaskPath = Limit-Text $_.TaskPath 2048
    Action = Limit-Text ($ActionTexts -join ' | ') 8192
    RunAsUser = Limit-Text $_.Principal.UserId 1024
    Author = Limit-Text $_.Author 1024
    State = Limit-Text $_.State 64
    RunLevel = Limit-Text $_.Principal.RunLevel 64
    LogonType = Limit-Text $_.Principal.LogonType 64
    ActionCount = [int64]@($_.Actions).Count
    TriggerCount = [int64]@($_.Triggers).Count
  }
})
[ordered]@{
  schema_version = 'traceusb.windows_persistence_collector_output.v1'
  collector = 'scheduled_tasks'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 7 -Compress
"""
)


STARTUP_COMMAND_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""$Limit = 5000
$Items = @(Get-CimInstance Win32_StartupCommand -ErrorAction Stop |
  Sort-Object Location, Name, User |
  Select-Object -First ($Limit + 1))
$HasMore = $Items.Count -gt $Limit
if ($HasMore) { $Items = @($Items | Select-Object -First $Limit) }
$Rows = @($Items | ForEach-Object {
  [ordered]@{
    Name = Limit-Text $_.Name 1024
    Command = Limit-Text $_.Command 8192
    Location = Limit-Text $_.Location 4096
    User = Limit-Text $_.User 1024
    UserSID = Limit-Text $_.UserSID 512
  }
})
[ordered]@{
  schema_version = 'traceusb.windows_persistence_collector_output.v1'
  collector = 'startup_commands'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


RUN_KEY_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""function Value-ToText {
  param([object]$Value)
  if ($null -eq $Value) { return '' }
  if ($Value -is [byte[]]) {
    return [Convert]::ToBase64String([byte[]]$Value)
  }
  if ($Value -is [Array]) {
    return (@($Value | ForEach-Object { [string]$_ }) -join "`0")
  }
  return [string]$Value
}
$Limit = 10000
$Specs = New-Object 'System.Collections.Generic.List[object]'
$MachineKeys = @(
  'Software\Microsoft\Windows\CurrentVersion\Run',
  'Software\Microsoft\Windows\CurrentVersion\RunOnce',
  'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run',
  'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce',
  'Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run'
)
foreach ($Relative in $MachineKeys) {
  $Specs.Add([pscustomobject]@{
    ProviderPath = 'Registry::HKEY_LOCAL_MACHINE\' + $Relative
    DisplayPath = 'HKEY_LOCAL_MACHINE\' + $Relative
    UserSID = ''
  })
}
$UserKeys = @(
  'Software\Microsoft\Windows\CurrentVersion\Run',
  'Software\Microsoft\Windows\CurrentVersion\RunOnce',
  'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run',
  'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce',
  'Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run'
)
$CurrentSID = ''
try {
  $CurrentSID = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
} catch {
  $CurrentSID = ''
}
foreach ($Relative in $UserKeys) {
  $Specs.Add([pscustomobject]@{
    ProviderPath = 'Registry::HKEY_CURRENT_USER\' + $Relative
    DisplayPath = 'HKEY_CURRENT_USER\' + $Relative
    UserSID = $CurrentSID
  })
}
$LoadedUserNames = @(
  [Microsoft.Win32.Registry]::Users.GetSubKeyNames() |
  Where-Object {
    $_ -notlike '*_Classes' -and
    $_ -ne $CurrentSID
  } |
  Sort-Object
)
foreach ($UserName in $LoadedUserNames) {
  foreach ($Relative in $UserKeys) {
    $Specs.Add([pscustomobject]@{
      ProviderPath = 'Registry::HKEY_USERS\' + $UserName + '\' + $Relative
      DisplayPath = 'HKEY_USERS\' + $UserName + '\' + $Relative
      UserSID = [string]$UserName
    })
  }
}
$Rows = New-Object 'System.Collections.Generic.List[object]'
:SpecLoop foreach ($Spec in $Specs) {
  try {
    if (-not (Test-Path -LiteralPath $Spec.ProviderPath)) { continue }
    $Key = Get-Item -LiteralPath $Spec.ProviderPath -ErrorAction Stop
  } catch [System.UnauthorizedAccessException] {
    continue
  } catch [System.Security.SecurityException] {
    continue
  }
  foreach ($ValueName in @($Key.GetValueNames() | Sort-Object)) {
    $Value = $Key.GetValue(
      $ValueName,
      $null,
      [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames
    )
    $ValueType = $Key.GetValueKind($ValueName).ToString()
    $Rows.Add([pscustomobject]@{
      KeyPath = Limit-Text $Spec.DisplayPath 4096
      Name = Limit-Text $ValueName 1024
      ValueType = Limit-Text $ValueType 64
      Data = Limit-Text (Value-ToText $Value) 8192
      UserSID = Limit-Text $Spec.UserSID 512
    })
    if ($Rows.Count -gt $Limit) { break SpecLoop }
  }
}
$HasMore = $Rows.Count -gt $Limit
$Rows = @($Rows | Select-Object -First $Limit)
[ordered]@{
  schema_version = 'traceusb.windows_persistence_collector_output.v1'
  collector = 'run_keys'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


WMI_PERSISTENCE_COLLECTION_COMMAND = (
    _COMMON_HEADER
    + r"""function Get-CimText {
  param([object]$Item, [string]$Name, [int]$MaximumLength)
  if ($null -eq $Item) { return '' }
  $Property = $Item.CimInstanceProperties[$Name]
  if ($null -eq $Property) { return '' }
  return (Limit-Text $Property.Value $MaximumLength)
}
$Limit = 5000
$Namespace = 'root/subscription'
$Filters = @(Get-CimInstance -Namespace $Namespace -ClassName __EventFilter -ErrorAction Stop |
  Sort-Object Name)
$Consumers = @(Get-CimInstance -Namespace $Namespace -Query 'SELECT * FROM __EventConsumer' -ErrorAction Stop |
  Sort-Object @{Expression={$_.CimClass.CimClassName}}, Name)
$Bindings = @(Get-CimInstance -Namespace $Namespace -ClassName __FilterToConsumerBinding -ErrorAction Stop |
  Sort-Object Filter, Consumer)
$Rows = New-Object 'System.Collections.Generic.List[object]'
:WmiRows foreach ($Filter in $Filters) {
  $Rows.Add([pscustomobject]@{
    Kind = 'filter'
    Namespace = $Namespace
    Name = Get-CimText $Filter 'Name' 1024
    ConsumerType = ''
    Query = Get-CimText $Filter 'Query' 8192
    QueryLanguage = Get-CimText $Filter 'QueryLanguage' 128
    EventNamespace = Get-CimText $Filter 'EventNamespace' 1024
    CommandLineTemplate = ''
    ExecutablePath = ''
    ScriptingEngine = ''
    ScriptText = ''
    FilterRef = ''
    ConsumerRef = ''
  })
  if ($Rows.Count -gt $Limit) { break WmiRows }
}
if ($Rows.Count -le $Limit) {
  foreach ($Consumer in $Consumers) {
    $Rows.Add([pscustomobject]@{
      Kind = 'consumer'
      Namespace = $Namespace
      Name = Get-CimText $Consumer 'Name' 1024
      ConsumerType = Limit-Text $Consumer.CimClass.CimClassName 512
      Query = ''
      QueryLanguage = ''
      EventNamespace = ''
      CommandLineTemplate = Get-CimText $Consumer 'CommandLineTemplate' 8192
      ExecutablePath = Get-CimText $Consumer 'ExecutablePath' 4096
      ScriptingEngine = Get-CimText $Consumer 'ScriptingEngine' 128
      ScriptText = Get-CimText $Consumer 'ScriptText' 8192
      FilterRef = ''
      ConsumerRef = ''
    })
    if ($Rows.Count -gt $Limit) { break }
  }
}
if ($Rows.Count -le $Limit) {
  foreach ($Binding in $Bindings) {
    $Rows.Add([pscustomobject]@{
      Kind = 'binding'
      Namespace = $Namespace
      Name = ''
      ConsumerType = ''
      Query = ''
      QueryLanguage = ''
      EventNamespace = ''
      CommandLineTemplate = ''
      ExecutablePath = ''
      ScriptingEngine = ''
      ScriptText = ''
      FilterRef = Get-CimText $Binding 'Filter' 4096
      ConsumerRef = Get-CimText $Binding 'Consumer' 4096
    })
    if ($Rows.Count -gt $Limit) { break }
  }
}
$HasMore = $Rows.Count -gt $Limit
$Rows = @($Rows | Select-Object -First $Limit)
[ordered]@{
  schema_version = 'traceusb.windows_persistence_collector_output.v1'
  collector = 'wmi_persistence'
  host_name = Limit-Text ([Environment]::MachineName) 255
  observed_at = [DateTime]::UtcNow.ToString('o')
  row_limit = $Limit
  row_count = $Rows.Count
  has_more = $HasMore
  rows = $Rows
} | ConvertTo-Json -Depth 6 -Compress
"""
)


WINDOWS_PERSISTENCE_COLLECTOR_PROFILES: tuple[
    WindowsPersistenceCollectorProfile, ...
] = (
    WindowsPersistenceCollectorProfile(
        collector="scheduled_tasks",
        collection_id="windows_persistence.scheduled_tasks.v1",
        source_type="windows_scheduled_tasks",
        filename="scheduled_tasks.csv",
        row_limit=10_000,
        timeout_seconds=120,
        command_text=SCHEDULED_TASK_COLLECTION_COMMAND,
    ),
    WindowsPersistenceCollectorProfile(
        collector="startup_commands",
        collection_id="windows_persistence.startup_commands.v1",
        source_type="windows_startup_commands",
        filename="startup_commands.json",
        row_limit=5_000,
        timeout_seconds=120,
        command_text=STARTUP_COMMAND_COLLECTION_COMMAND,
    ),
    WindowsPersistenceCollectorProfile(
        collector="run_keys",
        collection_id="windows_persistence.run_keys.v1",
        source_type="windows_run_keys",
        filename="run_keys.json",
        row_limit=10_000,
        timeout_seconds=120,
        command_text=RUN_KEY_COLLECTION_COMMAND,
    ),
    WindowsPersistenceCollectorProfile(
        collector="wmi_persistence",
        collection_id="windows_persistence.wmi_persistence.v1",
        source_type="windows_wmi_persistence",
        filename="wmi_persistence.json",
        row_limit=5_000,
        timeout_seconds=120,
        command_text=WMI_PERSISTENCE_COLLECTION_COMMAND,
    ),
)

WINDOWS_PERSISTENCE_COLLECTOR_BY_NAME = {
    profile.collector: profile
    for profile in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
}


__all__ = [
    "RUN_KEY_COLLECTION_COMMAND",
    "SCHEDULED_TASK_COLLECTION_COMMAND",
    "STARTUP_COMMAND_COLLECTION_COMMAND",
    "WINDOWS_PERSISTENCE_COLLECTION_SCHEMA",
    "WINDOWS_PERSISTENCE_COLLECTION_TOOL_NAME",
    "WINDOWS_PERSISTENCE_COLLECTOR_BY_NAME",
    "WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA",
    "WINDOWS_PERSISTENCE_COLLECTOR_PROFILES",
    "WMI_PERSISTENCE_COLLECTION_COMMAND",
    "WindowsPersistenceCollectorProfile",
]
