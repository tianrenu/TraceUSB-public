# 56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md：Runtime Windows Host Structured Collection v1

## 1. 决策

TraceUSB增加一个server-owned、fixed read-only、current-host Runtime Tool：

```text
windows_host_collect
```

它在当前Windows 10 / Windows 11主机上依次采集：

1. process；
2. TCP network connection；
3. service。

Tool不接受模型编写的command、script、path、host、credential、filter、field、row limit、
timeout或输出位置。模型只提交严格空对象。每个采集器通过现有Command Executor执行
versioned PowerShell，并保留Command、raw stdout/stderr、Command Evidence、Audit和
durable Runtime ToolCall；服务端再把成功输出规范化为canonical structured Evidence。

本文是第36个Runtime Tool的implementation Gate。设计冻结本身不修改Registry；
只有实现、focused/full、source/package/portable和Windows 10/11 Gate闭合后，才能把
canonical boundary从exact 35改为exact 36。

## 2. 产品价值与现有能力关系

既有`windows_command_execute`和Windows Quick Triage已经能在授权主机执行命令并保存
raw output，但AI仍需依赖自由Command文本、Command ID命名约定或人工判断来找到
process/network/service结果。`triage_correlation_analyze`与
`persistence_analyze`优先消费canonical Evidence，不能把“存在一条Command output”
等同于稳定structured collection。

新Tool不替换：

* 任意Full-Access `windows_command_execute`；
* 现有10-step Windows Quick Triage；
* `triage_correlation_analyze`；
* `persistence_analyze`。

它只把最常用的process/network/service现场采集收敛为一个AI可直接调用、字段和
Coverage固定、可被后续analyzer消费的产品路径。

## 3. Tool Manifest

```text
name: windows_host_collect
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

Tool读取主机状态但不主动改变目标主机配置、进程、服务、网络、文件、Registry或安全
控制。它会在current Case内写入Command和Evidence/Audit调查记录，因此不是纯read
Tool。Runtime Run / Step / ToolCall / ToolOutcome仍由Runtime authority持久化。

## 4. Scope与输入

输入必须是exact empty object：

```json
{}
```

固定scope：

```text
target = current local Windows host
collectors = processes, tcp_connections, services
remote_execution = false
credential_use = false
host_state_change = false
```

v1不允许模型选择部分collector。理由是三类数据体积受限、互相补足，并且一次snapshot
可减少Agent step消耗和错误关联。若单个collector失败，其余collector继续；结果显式
标记`partial`，不得把部分成功写成完整主机取证。

## 5. Server-owned PowerShell Profile

三个collector command由tracked Python常量冻结，统一使用：

```text
powershell -NoProfile -ExecutionPolicy Bypass -Command <server-owned payload>
```

共同约束：

* `$ErrorActionPreference='Stop'`；
* stdout固定UTF-8；
* `Get-CimInstance` / `Get-NetTCPConnection`只读查询；
* 固定`Select-Object -First (limit + 1)` sentinel；
* 长字符串由server-owned PowerShell helper截断；
* 输出单一strict JSON envelope；
* 不读取环境secret，不访问网络，不写主机文件；
* 不使用model-authored参数、dynamic code、`Invoke-Expression`、script file或profile；
* 每个command都必须匹配tracked Action Policy digest。

固定上限：

| Collector | Command | Max returned rows |
|---|---|---:|
| processes | `Get-CimInstance Win32_Process` | 5,000 |
| tcp_connections | `Get-NetTCPConnection` | 20,000 |
| services | `Get-CimInstance Win32_Service` | 10,000 |

PowerShell envelope：

```text
schema_version = traceusb.windows_host_collector_output.v1
collector = processes | tcp_connections | services
host_name
observed_at
row_limit
row_count
has_more
rows[]
```

`has_more=true`只表示server-owned row limit外仍有至少一条记录，不提供总量猜测。

## 6. Command / 5A Authority

每个collector通过现有`execute_command()`执行：

* `generated_by=windows_host_collection`；
* deterministic command ID由durable Runtime ToolCall ID和collector name派生；
* `prompt_context_id`绑定source ToolCall；
* cancellation/timeout使用现有Windows Job Object并kill完整进程树；
* raw stdout、stderr、Command Evidence JSON、SHA256、portable paths和Audit完整保留；
* TraceUSB system secret继续由Command Executor隔离/清理。

三个payload在Action Policy登记为versioned vetted collection：

```text
windows_host.processes.v1
windows_host.tcp_connections.v1
windows_host.services.v1
```

它们在`commercial_5a`属于`AUTO_COLLECT`，不要求高风险Action Approval；原因是fixed
read-only host query。模型提交任意PowerShell仍走`windows_command_execute`原有分类，
不能借本Tool绕过5A。

## 7. Canonical Structured Evidence

每次新ToolCall生成一个server-owned collection ID和最多四条derived Evidence：

| Section | source_type | Format |
|---|---|---|
| processes | `windows_process` | canonical UTF-8 CSV |
| tcp_connections | `windows_netstat` | canonical UTF-8 CSV |
| services | `windows_services` | canonical UTF-8 JSON array |
| manifest | `windows_host_collection_manifest` | canonical UTF-8 JSON |

每条derived Evidence：

* 使用deterministic Evidence ID；
* 位于`cases/<case>/evidence/host_collections/<collection_id>/`；
* 保存absolute和`TRACEUSB_HOME`-relative path；
* 保存size、SHA256、source type；
* `related_command_id`指向对应Command；manifest不绑定单一Command；
* notes只保存bounded provenance、section status、row count和source Command /
  Command Evidence引用；
* 不覆盖既有文件或Evidence ID；
* 通过一个DB transaction登记；
* collection Audit记录全部Command/Evidence refs、section status和limitations。

process与network CSV字段必须兼容existing
`triage_correlation_analyze`；service JSON必须兼容existing
`persistence_analyze`。network行按PID关联本次process snapshot中的process name；
process collector失败时该字段为空并记录limitation，不能从其他时间点猜测。

manifest本身是provenance/Coverage Evidence，不是主机安全结论。后续Claim应优先引用
具体section Evidence。

## 8. Strict Parser与Coverage

服务端只接受exact envelope和已冻结collector字段：

* schema、collector、host、timestamp、row limit和strict row count一致；
* PID、PPID和ports为有界非负整数；
* process/service/name/path/command line等字符串有固定长度上限；
* IP address使用`ipaddress` canonicalization；Windows wildcard address保留canonical
  `0.0.0.0` / `::`；
* unknown root key、wrong type、NaN、duplicate/invalid collector或超限rows全部fail；
* JSON解析失败不创建derived section Evidence；
* raw stderr、PowerShell exception、absolute executable path不进入ToolOutcome；它们只
  留在受审计的raw Command Evidence中供操作员按权限检查。

ToolOutcome只返回bounded：

```text
schema_version = traceusb.windows_host_collection.v1
collection_id
host_name
collection_status = completed | partial | failed
sections[]:
  collector
  status
  row_count
  has_more
  evidence_id
  source_command_id
  source_command_evidence_id
  error_code
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
incident_attribution = false
host_compromise_confirmed = false
```

空process/network/service集合只表示snapshot时该查询返回0行；不是主机安全、历史absence
或采集完整性的证明。

## 9. Partial Failure与Tool Status

| Condition | ToolCall status | collection_status | error_code |
|---|---|---|---|
| 3/3 section成功 | `completed` | `completed` | empty |
| 1–2 section成功，其余known failure | `completed` | `partial` | empty |
| 0 section成功，但3个Command均有known terminal result | `failed` | `failed` | `windows_host_collection_failed` |
| 非Windows平台 | `blocked` | `failed` | `windows_host_platform_unsupported` |
| Command exit nonzero | section failed | partial/failed | `collector_command_failed` |
| stdout JSON/schema invalid | section failed | partial/failed | `collector_output_invalid` |
| cancel/timeout after Command start | `outcome_unknown` | `partial`或`failed` | `tool_outcome_unknown` |
| file/DB/Audit commit后状态无法证明 | `outcome_unknown` | unknown | `tool_outcome_unknown` |
| preflight path/collision/Case failure | `failed` | `failed` | controlled validation code |

partial result必须列出缺失section和limitation。Agent可以根据Evidence gap启动一个新的
ToolCall重新采集snapshot，但completed replay不得重跑任何Command。

## 10. Durability、Replay与Recovery

1. 每个new ToolCall创建新的snapshot；arguments相同不意味着跨ToolCall去重。
2. exact completed replay由Runtime返回原ToolOutcome，不再次执行Command或写文件。
3. Command执行完成后才解析；所有section解析完成后才写derived staging目录。
4. derived文件先在owned staging目录完整生成、hash和复读验证，再原子rename为final。
5. Evidence rows在一个DB transaction中登记；collision、cross-Case或path drift fail
   closed，不更新existing记录。
6. Audit失败或不可证明的post-write failure必须返回`outcome_unknown`，不得自动重放。
7. Runtime/backend被kill后，既有RUNNING side-effecting ToolCall按现有reconciliation
   进入`outcome_unknown`；新调用使用新identity，不覆盖旧snapshot。
8. cleanup只能删除本调用owned、canonical、仍位于Case staging root下的目录。

## 11. Console与产品体验

AI Console显示一个双语Windows Host Collection result panel：

* host、collection status和observed window；
* process/network/service的成功/失败、row count、has more；
* Evidence refs和Command refs；
* privilege/row limit/PID join等limitations；
* `advisory / not confirmed`；
* partial时明确建议重试缺失section或使用Direct Command补采。

不得显示raw process command line、service path、raw stderr、absolute path、system secret
或整段JSON。Evidence / Command inspector继续提供操作员按需展开路径。

## 12. Implementation / Test Gate

### 12.1 Profile / Parser

1. 三个payload exact digest和5A `AUTO_COLLECT`；
2. Windows PowerShell 5.1兼容；
3. empty/single/multiple/max+sentinel；
4. long text truncation、Unicode、null和strict type；
5. malformed JSON、wrong schema/collector/limit/count、unknown key；
6. IPv4/IPv6/wildcard、PID/PPID/port bounds；
7. process-name PID join deterministic；
8. canonical CSV/JSON可被existing analyzers消费。

### 12.2 Authority / Failure

1. current Case、portable path、descendant reparse和collision；
2. exact three Command/Evidence/Audit chains；
3. partial section failure仍保留成功Evidence；
4. zero-success failed；
5. timeout/cancel/process-tree cleanup与outcome unknown；
6. staging/file/DB/Audit fault injection；
7. completed replay不重跑collector；
8. no raw/no secret/no confirmed fact model projection。

### 12.3 Runtime / Release

1. Registry/MCP/config/event projector/docs exact 36 alignment；
2. pinned Runtime single-Turn真实消费；
3. backend focused/full、UI-state、frontend build/bundle；
4. docs governance、compileall、PowerShell parser、secret/binary/diff Gate；
5. clean source build、packaged dedicated probe、existing packaged regressions、Agent
   Runtime smoke、portable full smoke和strict manifest；
6. Windows 10 19045与Windows 11本机只读实际采集；
7. 测试不得上传真实主机输出、环境secret或客户数据，Git只保存synthetic fixture。

## 13. 非目标

* remote PowerShell、WinRM、WMI remote或credential use；
* process memory、module、handle、token、signature/hash全量采集；
* UDP remote flow、packet capture或live sniffing；
* process kill、service start/stop/config、firewall/EDR变更；
* autoruns、run keys、scheduled task、WMI persistence全量parity；
* Registry hive、disk image、memory image；
* file enumeration、sample upload或cloud reputation；
* 自动恶意性、感染、source-host或incident attribution结论；
* physical cross-host、真实客户主机、code signing或public Windows binary完成声明。

## 14. 实现状态（2026-07-29）

状态：`done local/source/packaged + Windows 10/11`。

已完成：

* Registry/MCP/Runtime config/protocol/Event projector为exact 36，单Turn领域step
  budget仍为10；
* fixed PowerShell profile、strict parser、Action Policy `AUTO_COLLECT`、current-Case
  Runtime authority、Command/Evidence/Audit、canonical derived Evidence、partial/
  failed/`outcome_unknown`、completed adoption/replay和tamper/path/secret/no-fact边界；
* Windows 11 source real collection、Windows 10 Pro 19045 PowerShell 5.1 VMware
  virtual-host、双语Console、clean packaged dedicated/existing probes、Agent Runtime、
  portable full smoke和strict manifest。

最终证据：

```text
focused aggregate = 348 passed / 1 warning
backend full = 1832 passed / 3 skipped / 1 warning
frontend UI-state = 132 passed
frontend build / bundle = pass / 8 chunks / max 479309 bytes
existing packaged regressions = 8 / 8 pass
strict manifest = 5009 / 0 missing / 0 mismatch / 0 unexpected
```

证据与真实边界以`docs/design/22_P0_STATUS_MATRIX.md`对应章节为准。不同物理主机、
真实客户主机、authenticated operator/RBAC、code signing、tamper-resistant
enforcement和public Windows binary仍未验证。
