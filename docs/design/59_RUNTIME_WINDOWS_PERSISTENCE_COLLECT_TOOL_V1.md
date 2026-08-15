# 59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md：Runtime Windows Persistence Structured Collection v1

## 1. 决策

TraceUSB增加一个server-owned、fixed read-only、current-host Runtime Tool：

```text
windows_persistence_collect
```

它在当前Windows 10 / Windows 11主机上依次采集：

1. Scheduled Tasks；
2. Startup Commands；
3. Run / RunOnce Registry values；
4. WMI permanent event subscriptions。

模型只允许提交严格空对象。模型不能提交command、script、path、host、credential、
namespace、Registry key、filter、limit、timeout或输出位置。每个collector通过existing
Command Executor执行versioned PowerShell 5.1 compatible command，保留Command、
raw stdout/stderr、Command Evidence、Audit和durable Runtime ToolCall；成功输出再
规范化为canonical structured Evidence。

本文最初作为候选第38个Runtime Tool的implementation Gate；2026-07-29完成
implementation、focused/full、source/package/portable、双语UI与Windows 11本机
实际采集后，canonical boundary已经从exact 37升级为exact 38。Windows 10 Guest对
本Tool的实际采集仍是显式follow-up Gate；在该证据完成前，不得声明新Tool已经通过
Windows 10实采或physical cross-host。

## 2. 产品价值与公开研究依据

`windows_host_collect` v1只有process、TCP connection和service。它不能直接生成
`persistence_analyze`需要的scheduled task、startup、Run key或WMI Evidence。

[58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md](58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md)
确认：

* Velociraptor把Startup Items、Task Scheduler和Permanent WMI Events做成独立
  versioned Artifact，再由Persistence Pack组合；
* KAPE的Targets/Modules也证明“采集目标”和“解析模块”应分离；
* 这些模式可以由Windows内置PowerShell/CIM/Registry实现，不需要在core嵌入
  AGPL/GPL/proprietary runtime或第三方binary。

新Tool不替换：

* arbitrary Full-Access `windows_command_execute`；
* `windows_host_collect` process/TCP/service snapshot；
* existing Windows Quick Triage；
* offline `persistence_analyze`；
* future offline Registry hive / Autoruns / signature Tool Pack。

## 3. Tool Manifest

```text
name: windows_persistence_collect
version: 1.0.0
category: command
input: {}
side_effects:
  writes_case_db: true
  writes_files: true
  writes_audit: true
  calls_llm: false
  executes_command: true
```

Tool只读取当前主机状态，不创建、修改或删除Task、Registry value、Startup item、WMI
subscription、文件、进程、服务、网络或安全控制。它只在current Case写入调查用
Command/Evidence/Audit，因此不是纯read Tool。

## 4. Scope与固定Coverage

输入必须是exact empty object：

```json
{}
```

固定scope：

```text
target = current local Windows host
collectors = scheduled_tasks, startup_commands, run_keys, wmi_persistence
remote_execution = false
credential_use = false
host_state_change = false
```

v1不允许模型选择部分collector。每个collector独立执行并记录terminal status；一个
collector失败时其余继续，结果为`partial`，不能把部分成功写成完整Persistence
Coverage。

固定Coverage限制：

* Scheduled Tasks读取Task Scheduler当前registered view，不读取任务history、完整raw
  XML或磁盘上未注册/损坏的Task file；
* Startup Commands使用`Win32_StartupCommand`当前可见集合，不声称覆盖全部COM、
  shell extension、driver、AppInit、LSA、Winlogon或Office add-in autorun surface；
* Run keys只读取固定HKLM、current HKCU和当前进程可访问的loaded HKEY_USERS hive中
  的Run、RunOnce与`Policies\Explorer\Run`；不加载离线NTUSER/SOFTWARE hive，不合并
  Registry transaction logs；
* WMI只读取`root\subscription`中的`__EventFilter`、`__EventConsumer`和
  `__FilterToConsumerBinding` current repository view；不扫描所有WMI namespace，
  不证明repository完整或未被篡改；
* 空section只表示snapshot时该固定query返回0行。

## 5. Server-owned PowerShell Profile

四个collector统一使用：

```text
powershell -NoProfile -ExecutionPolicy Bypass -Command <server-owned payload>
```

共同约束：

* `$ErrorActionPreference='Stop'`；
* stdout为UTF-8 single strict JSON envelope；
* 固定`Select-Object -First (limit + 1)` sentinel与string length bounds；
* 不读取TraceUSB/system secret，不访问网络，不写目标主机文件；
* 不使用model-authored参数、`Invoke-Expression`、dynamic script file或profile；
* 每个command必须匹配tracked Action Policy digest；
* output root只允许：
  `schema_version|collector|host_name|observed_at|row_limit|row_count|has_more|rows`。

固定profile：

| Collector | Windows source | Max rows | Timeout |
|---|---|---:|---:|
| `scheduled_tasks` | `Get-ScheduledTask` | 10,000 | 120s |
| `startup_commands` | `Get-CimInstance Win32_StartupCommand` | 5,000 | 120s |
| `run_keys` | fixed HKLM + current HKCU + accessible loaded HKEY_USERS Registry reads | 10,000 | 120s |
| `wmi_persistence` | `Get-CimInstance -Namespace root/subscription` | 5,000 | 120s |

### 5.1 Scheduled Task row

```text
TaskName
TaskPath
Action
RunAsUser
Author
State
RunLevel
LogonType
ActionCount
TriggerCount
```

`Action`只是bounded textual projection of registered actions；不会执行或resolve
referenced command。

### 5.2 Startup Command row

```text
Name
Command
Location
User
UserSID
```

### 5.3 Run key row

```text
KeyPath
Name
ValueType
Data
UserSID
```

binary value只允许bounded Base64 representation；environment variables不展开；
missing key是正常0-row condition。不可访问的loaded user hive被跳过，ToolOutcome固定
揭示`run_keys_loaded_hives_best_effort`；其他unexpected query error使collector失败。

固定key family：

```text
HKLM\Software\Microsoft\Windows\CurrentVersion\Run
HKLM\Software\Microsoft\Windows\CurrentVersion\RunOnce
HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run
HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce
HKLM\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run
HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run
HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\RunOnce
HKEY_CURRENT_USER\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run
HKEY_CURRENT_USER\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce
HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run
HKEY_USERS\<loaded-hive>\Software\Microsoft\Windows\CurrentVersion\Run
HKEY_USERS\<loaded-hive>\Software\Microsoft\Windows\CurrentVersion\RunOnce
HKEY_USERS\<loaded-hive>\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run
HKEY_USERS\<loaded-hive>\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce
HKEY_USERS\<loaded-hive>\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run
```

### 5.4 WMI row

统一row schema：

```text
Kind = filter | consumer | binding
Namespace
Name
ConsumerType
Query
QueryLanguage
EventNamespace
CommandLineTemplate
ExecutablePath
ScriptingEngine
ScriptText
FilterRef
ConsumerRef
```

字段只读取WMI metadata并做string bound；Tool不执行consumer、不编译script、不访问
referenced executable。

## 6. Command / 5A Authority

每个collector复用existing `execute_command()`：

* `generated_by=windows_persistence_collection`；
* deterministic Command ID由durable ToolCall ID与collector name派生；
* `prompt_context_id`绑定source ToolCall；
* cancellation/timeout继续使用Windows Job Object并kill本调用进程树；
* raw stdout/stderr、Command Evidence JSON、SHA256、portable path和Audit完整保留；
* Command child environment继续排除TraceUSB system secret。

Action Policy登记：

```text
windows_persistence.scheduled_tasks.v1
windows_persistence.startup_commands.v1
windows_persistence.run_keys.v1
windows_persistence.wmi_persistence.v1
```

四个fixed query在`commercial_5a`属于`AUTO_COLLECT`。任意模型PowerShell仍走
`windows_command_execute`原有risk classification，不能借本Tool绕过5A。

## 7. Canonical Structured Evidence

一个new ToolCall生成一个collection ID和最多五条derived Evidence：

| Section | source_type | Canonical format |
|---|---|---|
| scheduled_tasks | `windows_scheduled_tasks` | UTF-8 CSV |
| startup_commands | `windows_startup_commands` | UTF-8 JSON array |
| run_keys | `windows_run_keys` | UTF-8 JSON array |
| wmi_persistence | `windows_wmi_persistence` | UTF-8 JSON array |
| manifest | `windows_persistence_collection_manifest` | UTF-8 JSON |

路径：

```text
cases/<case>/evidence/persistence_collections/<collection_id>/
```

每条Evidence：

* deterministic Evidence ID；
* absolute和relative-to-`TRACEUSB_HOME` path；
* SHA256、size、source type与related Command；
* bounded provenance、section status、row count与Command/Evidence/Audit refs；
* collision/reparse/path drift fail closed；
* staging完整写入、hash与复读后原子rename；
* Evidence rows与collection Audit在一个DB transaction登记。

`persistence_analyze`扩展接受`windows_wmi_persistence`并增加strict
`parse_wmi_persistence_json()`。既有`windows_run_keys` parser需兼容legacy
`reg query` text和本Tool canonical JSON，但不得猜测truncated/malformed JSON。

WMI filter/consumer/binding只是persistence observation。只有显式indicator exact
match或existing deterministic path/name heuristic才产生advisory match/hypothesis；
Tool与analyzer都不把“存在WMI subscription”自动等同恶意。

## 8. Model-visible ToolOutcome

```text
schema_version = traceusb.windows_persistence_collection.v1
collection_id
host_name
observed_start
observed_end
collection_status = completed | partial | failed
sections[]:
  collector
  status
  row_count
  has_more
  evidence_id
  source_command_id
  source_command_evidence_id
  command_audit_id
  error_code
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
incident_attribution = false
host_compromise_confirmed = false
```

ToolOutcome不返回：

* raw task action、Run value、WMI query/script或Startup command；
* username/SID、完整path、Registry key或WMI reference；
* raw stdout/stderr、absolute path或secret；
* signature/hash/reputation/malware verdict；
* Graph/Claim/fact。

## 9. Partial、Failure与Truthfulness

| Condition | ToolCall status | collection_status | error_code |
|---|---|---|---|
| 4/4成功 | `completed` | `completed` | empty |
| 1–3成功且其余known terminal failure | `completed` | `partial` | empty |
| 0成功且4个Command均known terminal | `failed` | `failed` | `windows_persistence_collection_failed` |
| 非Windows | `blocked` | `failed` | `windows_persistence_platform_unsupported` |
| command nonzero | section failed | partial/failed | `collector_command_failed` |
| stdout JSON/schema invalid | section failed | partial/failed | `collector_output_invalid` |
| host identity不一致 | affected completed sections failed | failed | `collector_host_mismatch` |
| cancel/timeout after start | `outcome_unknown` | partial/failed | `tool_outcome_unknown` |
| file/DB/Audit post-write authority不确定 | `outcome_unknown` | unknown | `tool_outcome_unknown` |

权限不足是collector failure，不是0 rows。`has_more=true`表示固定limit之外仍有记录，
不是总量。partial、empty、0 match和parser success都不能证明不存在Persistence或主机
安全。

## 10. Durability、Replay与Recovery

1. 每个new ToolCall创建新snapshot；相同arguments不跨ToolCall去重。
2. matching completed replay返回原ToolOutcome，不重跑任何Command或写文件。
3. Runtime Run/Step/ToolCall必须为matching current-Case `RUNNING`、exact tool/version/
   category/input authority。
4. pre-existing file/Command/Evidence/Audit identity拒绝自动覆盖。
5. completed adoption复核manifest、每条derived Evidence、每条Command Evidence/
   Audit、hash、path、source ToolCall和collection Audit。
6. Command开始后未知、DB commit后未知或Audit mirror失败返回`outcome_unknown`，不得
   自动重试。
7. cleanup只允许本调用owned canonical staging directory。

## 11. Console与Evidence Import

AI Console增加完整`zh-CN`/`en-US` result card：

* host、collection status与observed window；
* 四section状态、row count、has-more；
* Evidence、Command和Audit refs；
* fixed scope与Coverage limitations；
* `advisory / not confirmed`；
* partial时提示使用新ToolCall重采缺失section或用Direct Command补采。

Evidence Import增加：

```text
windows_wmi_persistence
windows_persistence_collection_manifest
```

用户可导入其他授权主机导出的canonical WMI JSON，但import本身只保全Evidence；
`persistence_analyze`仍须显式Evidence ID。

## 12. Implementation / Test Gate

### 12.1 Profile / Parser RED→GREEN

1. 四个PowerShell payload exact digest与`AUTO_COLLECT`；
2. PowerShell 5.1 parser与Windows 10/11 command compatibility；
3. empty/single/max+sentinel、Unicode/null/long field；
4. strict root/row keys、wrong schema/collector/limit/count/type、duplicate JSON key；
5. Task action、Run value、WMI filter/consumer/binding canonical writer；
6. legacy Run text + canonical JSON dual parser；
7. WMI analyzer Evidence gate、indicator match、no raw/no auto-malicious hypothesis。

### 12.2 Authority / Failure

1. current Case/durable Runtime authority、cross-Case/path/reparse/collision；
2. exact four Command/Evidence/Audit chains；
3. partial failure保留成功Evidence；
4. zero-success failed；
5. timeout/cancel/process-tree cleanup与`outcome_unknown`；
6. staging/file/DB/Audit fault injection；
7. completed adoption/replay不重跑；
8. no raw/no secret/no fact projection。

### 12.3 Runtime / Product / Release

1. Registry/MCP/config/event projector/docs exact 38 alignment；
2. pinned Runtime single-Turn真实消费；
3. backend focused/full、UI-state、frontend build/bundle；
4. 中英文`1280×720`与`1440×900`Browser QA、无horizontal overflow与console error；
5. docs governance、compileall、PowerShell parser、secret/binary/diff Gate；
6. clean embedded build、packaged dedicated probe、existing packaged regressions、
   Agent Runtime、portable full smoke与strict manifest；
7. Windows 11本机只读实际采集与Windows 10 PowerShell 5.1兼容性合同；Windows 10
   virtual-host实际采集作为显式follow-up Gate；
8. Git只保留synthetic fixture，不提交真实主机Persistence snapshot、username/SID、
   绝对路径、secret或客户数据。

## 13. 明确不做

* remote PowerShell/WinRM、credential或横向移动；
* Registry/Task/WMI/Startup remediation；
* Autoruns/Sigcheck/KAPE/Velociraptor binary集成；
* offline Registry hive、transaction log merge或未加载用户hive；
* all-namespace WMI repository forensic parse；
* raw Scheduled Task XML、history或disk task-file reconciliation；
* referenced executable import/hash/Authenticode/YARA/reputation；
* driver、AppInit、LSA、Winlogon、COM hijack、Office add-in等完整Autoruns parity；
* 自动创建Graph/Claim或confirmed fact；
* physical cross-host、真实客户主机、code signing或public Windows binary声明。

## 14. 2026-07-29 Implementation Status

状态：`implemented / exact 38 / local and packaged verified`。

已完成：

* 四个server-owned fixed collector与PowerShell 5.1 strict JSON profile；
* canonical Scheduled Tasks CSV、Startup/Run/WMI JSON和collection manifest；
* exact四条Command/Command Evidence/Audit authority；
* current-Case Runtime authority、5A `AUTO_COLLECT`、partial/failed、
  `outcome_unknown`、completed adoption/replay、tamper/fault/cancel边界；
* `persistence_analyze`消费canonical WMI filter/consumer/binding observation；
* bounded Agent Chat projection、`zh-CN`/`en-US` Console result card与Evidence Import；
* dedicated source/package probe、existing packaged regressions、Agent Runtime、
  portable full smoke和strict manifest。

最终验证快照：

```text
changed-surface focused = 446 passed / 1 warning
action + investigation + docs = 95 passed
backend full = 1894 passed / 3 skipped / 1 warning
frontend UI-state = 135 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
dedicated source/package probes = pass
existing packaged Runtime probes = 11 / 11 pass
Agent Runtime smoke = pass
portable full smoke = pass
strict manifest = 5018 files / 0 missing / 0 mismatch / 0 unexpected
Browser QA = zh-CN + en-US / 1280x720 + 1440x900 / no overflow / 0 console warning-error
```

Windows 11本机和packaged路径已真实执行四个只读collector；Browser partial/failed状态
使用local synthetic harness，不包含真实主机Persistence内容。最终portable清理后只
保留`cases/.keep`和`config/local.env.example`，无`.pyc`、`auth.json`、
`local.env`或TShark binary。

仍未验证：

* Windows 10 Guest对`windows_persistence_collect`的实际采集；
* 不同物理Windows主机、真实客户主机和真实客户Persistence Evidence；
* authenticated operator/RBAC、法律可采性、code signing、tamper-resistant
  enforcement与public Windows binary。
