# 62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md：Runtime Registry Hive Analyze Tool v1

## 1. 决策

TraceUSB 增加 canonical `registry_hive` Evidence source type 与 exact 第 41 个
Runtime Tool：

```text
registry_hive_analyze
```

该 Tool 对一个显式 current-Case Windows Registry primary hive 执行离线、
read-only、bounded key/value 分析。模型只能提交 Evidence ID 与 1–8 个 exact logical
key path；服务端返回 Hive header/recovery metadata、requested key 的 found/missing、
direct subkey/value projection、key timestamp、Registry-string-derived IOC candidate
与 Coverage。

v1 使用固定 `python-registry` source Tool Pack。它不加载 Hive 到当前 Backend
process，而是在 Windows Job Object 约束的 `python -I -S` 子进程中解析。Tool 不挂载
Hive、不写 Registry、不应用 transaction log、不返回 raw binary、host path或完整
internal hive path，也不创建 Evidence、Artifact、Audit、Graph、Task、Claim、Report
或 confirmed fact。

key/value/IOC candidate、missing key、0 hit、parser success、Run key存在或不存在都
不是恶意性、主机感染、持久化归因或 incident attribution。

## 2. 为什么先做 Registry，而不是 YARA-X

offline Registry hive 直接补齐 Windows 感染与 persistence 调查闭环中的离线证据
缺口，而且无需先引入外部 detection ruleset。固定 parser closure 是约 104 KiB 的
Apache-2.0 pure-Python source。

YARA-X v1.19.0 engine 本身可用，但没有内置调查规则。若现在加入，仍需先冻结：

* ruleset provenance / license；
* rules Evidence、include与module边界；
* engine timeout之外的总 matching-rule / output上限；
* match/no-match 的 no-verdict 语义；
* binary和rules双资产的portable/public-readiness。

因此 YARA-X 延后，不用无规则或来源不清的规则制造“有扫描按钮但没有可信调查
能力”的表面功能。

## 3. 输入契约

模型只允许提交：

```json
{
  "evidence_id": "EV-...",
  "key_paths": [
    "@ROOT",
    "Software\\Microsoft\\Windows\\CurrentVersion\\Run"
  ]
}
```

约束：

1. `evidence_id` 是 current-Case Evidence ID，1–256 characters；
2. `key_paths` 是 1–8 个唯一 logical path；
3. root 只能用 exact sentinel `@ROOT`；
4. 非root path为 1–512 characters、最多32段、每段1–128 characters；
5. 使用反斜杠分隔，不允许leading/trailing/repeated separator、`/`、NUL、control
   character、`.`或`..` segment；
6. 输入必须是 Unicode NFC；case-insensitive duplicate拒绝，不由服务端静默去重；
7. 模型不能提交 filesystem path、Hive type、Python executable、script、Tool Pack
   directory、transaction log、recursive flag、value filter、timeout、memory、output
   或任意 parser parameter。

key path只是精确观察范围，不是恶意性规则。

## 4. `registry_hive` Import

`registry_hive` 使用 binary-safe import：

* 不经过 UTF-8 text loader；
* 不通过 Paste Text 创建；
* preview只读取bounded header；
* 返回`format=registry_hive|binary`、size、leading magic、REGF header validity、
  sequence/checksum/recovery metadata；
* 不在Import阶段遍历key/value、提取IOC或形成事实。

损坏或非Hive文件仍可作为原始 Evidence 保全，但 analyzer 必须 controlled failed，
不能降级为completed empty。

Import与Analyzer size上限固定为：

```text
1 byte .. 512 MiB
```

由于上游 parser 会把整个Hive读入内存，size上限不能替代子进程memory Gate。

## 5. Locked python-registry Tool Pack

### 5.1 上游锁定

```text
repository: https://github.com/williballenthin/python-registry
commit: e649a288b8c62e341eee4a6b95a1337a41c1c163
license: Apache-2.0
pack directory:
  TRACEUSB_HOME/tools/python-registry-e649a288/
lock:
  TRACEUSB_HOME/packaging/toolpacks/python-registry-e649a288.lock.json
```

0.2.0以前版本曾使用GPLv3；本Tool只接受上述Apache-2.0 commit，不允许根据包名或
任意installed version推断许可证。

### 5.2 Exact execution closure

`RegistryParse.py`直接导入`Registry/SettingsParse.py`。因此v1 exact closure不是
初步研究中的3个Python文件，而是以下5个文件、总计106122 bytes：

```text
Registry/__init__.py
Registry/Registry.py
Registry/RegistryParse.py
Registry/SettingsParse.py
LICENSE.TXT
```

每个文件的size/SHA256、aggregate size、manifest digest、upstream commit与license
进入tracked lock。v1不包含`RegistryLog.py`，从文件集关闭transaction-log recovery
surface；不得宣称上游完全不支持transaction log。

### 5.3 Preparation与runtime verification

`prepare_registry_toolpack.ps1`只接受显式`-SourceRepository`和`-TraceUsbHome`：

1. 复核source Git HEAD为exact full commit；
2. 复核5个source file的size/SHA256；
3. source/destination不得包含reparse ancestor；
4. destination已存在时拒绝，不覆盖、不merge；
5. 在同一`tools`父目录创建opaque staging，复制exact files后再次校验；
6. atomic rename到固定pack directory；失败清理owned staging。

Readiness和每次执行前必须复核：

* lock是bounded strict JSON；
* canonical pack root在current `TRACEUSB_HOME/tools`；
* exact file set，无missing/mismatch/unexpected/casefold collision；
* regular file、无symlink/junction/reparse alias；
* per-file size/SHA256、aggregate size和manifest digest；
* `RegistryLog.py`及其他文件不得出现。

不使用`site-packages`、`PYTHONPATH`、pip-installed `Registry`或网络fallback。

首次GitHub发布仍为source-only：tracked tree只包含lock、preparation/verifier、
TraceUSB helper与许可证/NOTICE说明，不把本地prepared Pack或Windows binary作为
release artifact。未来若直接分发Pack source，必须在对应source/binary readiness中
保留Apache LICENSE、copyright、commit provenance和exact file manifest。

## 6. Server-owned helper与process boundary

Backend把固定Python helper和strict request JSON写入：

```text
TRACEUSB_HOME/_rt/registry-hive/<opaque-id>/
```

helper、request和Tool Pack在执行前后复核digest。固定 invocation不经shell：

```text
<current TraceUSB Python>
  -I
  -S
  <server-owned-helper.py>
  --pack-root <verified-pack-root>
  --hive <server-resolved-current-Case-Evidence>
  --request <server-owned-request.json>
```

helper只将verified Pack root显式插入`sys.path`；不读取cwd、user site、registry、
`PYTHONPATH`或网络。child environment是allowlist，移除MiniMax/API/MCP/system
secrets；`TEMP/TMP`固定到owned scratch。

fixed limits：

```text
timeout = 45 seconds
stdout = 4 MiB
stderr = 256 KiB
stdout line = 4 MiB
memory soft = 768 MiB private commit
memory hard = 896 MiB Job Object
```

使用通用bounded process runner与kill-on-close Windows Job Object；cancel、timeout、
memory、stdout/stderr/line overflow终止整个process tree并丢弃partial projection。
scratch在finally清理。

## 7. Evidence authority

执行前：

1. Evidence属于current Case；
2. `source_type=registry_hive`；
3. canonical stored path位于current `TRACEUSB_HOME/cases`；
4. opened handle是private regular file，无reparse alias；
5. recorded size/SHA256与同一handle完整bytes一致；
6. size在上限内，leading signature为`regf`；
7. Evidence删除在执行期间被拒绝。

执行后在同一parent handle再次复核size/SHA256。任何变化返回
`registry_hive_evidence_changed`，不接受helper输出。

child按canonical path读取同一文件；parent delete-deny与前后digest共同约束path
replacement和content change。v1不让模型或helper覆盖Evidence identity。

## 8. Strict engine output

helper只输出一个UTF-8 JSON object：

```text
schema_version = traceusb.registry_hive_engine.v1
engine_name = python-registry
status = completed | parse_failed | resource_limit
error_code = null | registry_hive_parse_failed | registry_hive_resource_limit
```

Parser拒绝duplicate/unknown/missing key、非object root、invalid UTF-8、NaN/Infinity、
非法timestamp、超长string、count/truncation矛盾、raw path、exception/stack、
unbounded collection和schema drift。

completed header projection：

```text
hive_type
format_major
format_minor
primary_file
sequence1
sequence2
sequence_numbers_match
checksum_valid
recovery_required_header
recovery_required_data
base_hive_may_be_stale_or_inconsistent
transaction_logs_applied = false
modification_time_utc
```

不返回完整internal `hive_name`；hive type来自固定parser classification。

每个requested key返回：

```text
requested_path
found
last_write_time_utc
total_subkey_count
returned_subkey_count
subkeys_truncated
direct_subkeys
total_value_count
returned_value_count
values_truncated
values
```

bounds：

* 每key最多64个direct subkey name；
* 每key最多64个value；
* 最多256个returned value（跨全部requested key）；
* name/path最多512 characters；
* string/expand/link最多2048 characters；
* multi-string最多32项、每项512 characters；
* integer/bool保留typed scalar；
* binary/unknown/resource value只返回type、byte length与SHA256；
* 最多100个Registry-string-derived IOC candidate。

IOC candidate包含`kind`、`value`、`key_path`、`value_name`和nullable
`multi_string_index`。它只说明bounded Registry string projection中出现
IOC-like token；不调用reputation，也不自动调用`ioc_candidate_promote`。

## 9. Recovery / dirty Hive truthfulness

v1只消费一个primary Hive Evidence，不接受或自动发现`.LOG1/.LOG2`：

```text
transaction_logs_applied = false
```

当checksum或sequence表明recovery required时，仍可在parser能够安全读取的情况下返回
observation，但必须同时设置：

```text
base_hive_may_be_stale_or_inconsistent = true
```

UI、Tool summary与Coverage必须显示该警告。不得把dirty base Hive的missing key或value
当作历史不存在。后续transaction recovery必须单独设计scratch-copy、两个log的identity/
顺序、recovered bytes provenance与derived Evidence契约，不能静默改变v1。

## 10. Model-visible ToolOutcome

completed `details`至少包含：

```text
content_type = registry_hive_analysis
schema_version = traceusb.registry_hive_analysis.v1
requested_evidence_ids
consumed_evidence_ids
requested_key_paths
engine
hive
keys
ioc_candidates
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
host_infection_confirmed = false
persistence_confirmed = false
incident_attribution = false
external_lookup_performed = false
network_used = false
transaction_logs_applied = false
raw_hive_not_returned = true
raw_binary_values_not_returned = true
host_path_not_returned = true
internal_hive_path_not_returned = true
missing_key_is_not_absence_proof = true
registry_observation_is_not_malware_verdict = true
```

Tool manifest：

```text
category = command
executes_command = true
writes_case_db = false
writes_files = false
writes_audit = false
```

`writes_files=false`指无durable Case/Artifact写入；owned scratch在同一调用清理。
Durable Runtime ToolCall/ToolOutcome是审计和exact replay authority。

## 11. Failure mapping

| 条件 | Tool status | error_code |
|---|---|---|
| Pack/lock尚未准备 | `blocked` | `registry_tool_pack_unavailable` |
| Pack/lock mismatch、unexpected、reparse | `failed` | `registry_tool_pack_integrity_failed` |
| OS/Python/Job boundary不可用 | `blocked` | `registry_hive_engine_unavailable` |
| Evidence Gate/source/magic/size失败 | `failed` | bounded Registry Evidence code |
| helper启动/非零exit/invalid schema | `failed` | bounded helper/output code |
| malformed Hive | `failed` | `registry_hive_parse_failed` |
| timeout | `timed_out` | `registry_hive_timed_out` |
| Runtime cancel | `cancelled` | `registry_hive_cancelled` |
| soft/hard memory Gate | `failed` | `registry_hive_memory_limit_exceeded` |
| stdout/stderr/line Gate | `failed` | `registry_hive_output_limit_exceeded` |

错误结果只返回Evidence ID、requested logical keys、controlled code、Pack/helper
provenance digest、captured byte counts、partial discarded标记和no-fact flags；不得返回
raw stderr、exception、host path、partial key/value或secret。

completed exact replay返回原ToolOutcome，不重跑parser。failed/blocked/cancelled/timed-out
不伪装为completed empty；新调用可重新执行，但不得改写旧Outcome。

## 12. Readiness与双语UI

Settings readiness新增：

```text
registry_hive_analysis:
  status = ready | missing | invalid | unsupported
  expected_commit
  pack_manifest_sha256
  transaction_log_recovery_included = false
  network_required = false
  preparation_script_rel_path
```

API不返回absolute Pack path。

Evidence Import新增`registry_hive` option，默认中文且完整支持`zh-CN`/`en-US`。AI
Investigation Console result card展示：

1. Hive type、header/checksum/sequence/recovery warning；
2. 每个requested key的found/missing、last-write、direct subkeys与values；
3. string/int/multi-string或binary length/SHA256 projection；
4. IOC candidates与key/value anchor；
5. transaction logs未应用、dirty base可能陈旧、不构成恶意性/感染/归因的固定提示；
6. blocked/malformed/timeout/memory/output分别给出正确恢复建议；
7. 长Unicode key/value/hash在1280×720和1440×900下换行，不造成水平溢出。

## 13. RED→GREEN与release Gate

### 13.1 Focused

1. `registry_hive` binary-safe import、preview与Paste拒绝；
2. strict key path/root sentinel/casefold duplicate/secret/path/script参数拒绝；
3. exact lock、Git prep、no-overwrite、missing/mismatch/unexpected/reparse；
4. generic bounded process runner的timeout/cancel/memory/output/tree termination；
5. TShark wrapper兼容回归；
6. strict helper output duplicate/unknown/missing/type/count/timestamp/truncation；
7. found/missing/root、string/int/multi-string/binary hash；
8. clean与dirty header、transaction logs未应用；
9. Evidence/Pack/helper execution前后tamper；
10. replay/no-path/no-raw/no-secret/no-fact。

### 13.2 Native / package

1. Windows 11 source使用本机`C:\Users\Default\NTUSER.DAT`或等价OS-owned Hive，只
   读取root与已存在的bounded key；不提交Hive；
2. source prepared Pack、`python -I -S`、Job/memory/output/cleanup验证；
3. clean embedded package内显式prepare同一Pack并运行dedicated probe；
4. existing packaged Runtime probes、Agent Runtime、portable full smoke、strict
   manifest和portable hygiene；
5. `zh-CN`/`en-US`、1280×720/1440×900 completed/missing/dirty/blocked/failed/
   truncated Browser QA；
6. 最终portable或source tree不残留OS Hive、客户Evidence、QA Case、scratch、
   `local.env`、auth/runtime state或listener。

Windows 10 Guest实际运行与真实客户Hive是独立follow-up Gate；未实跑前不得声明完成。

## 14. 非目标

v1不做：

* `.LOG1/.LOG2` transaction recovery；
* recursive full-hive walk、regex/glob、timeline over all keys或carving deleted cells；
* mounted Registry、remote Registry、live `reg save`、credential/SAM secret extraction；
* DPAPI/LSA/SAM hash、password、token或浏览器credential解析；
* raw binary/value payload返回；
* YARA、reputation、malware verdict、automatic IOC promotion或remediation；
* 自动创建Graph/Task/Claim/Report/confirmed fact；
* Windows 10 Guest、真实客户Hive、physical cross-host、legal admissibility、RBAC、
  code signing或public Windows binary完成声明。
