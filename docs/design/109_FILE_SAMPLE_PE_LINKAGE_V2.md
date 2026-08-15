# 109_FILE_SAMPLE_PE_LINKAGE_V2.md：File Sample PE Linkage v2

## 1. 决策

在不新增 Runtime Tool、输入参数、DB schema、writer、审批 Gate 或外部依赖的前提下，
将现有 exact 第33个 `file_sample_analyze` 从
`traceusb.file_sample_analysis.v1` 升级为
`traceusb.file_sample_analysis.v2`。

v2 在既有 hash、PE header、section、entropy、overlay、certificate-table 与 IOC candidate
基础上，增加 bounded PE import / export linkage。该能力仍是 offline、read-only、
Evidence-scoped 的确定性静态结构观察，不执行样本，不验证符号语义，不做 reputation、
恶意性、感染或 incident attribution 判断。

## 2. 不变量

1. Tool name 与版本继续为 `file_sample_analyze@1.0.0`，输入仍 exact 只有
   `evidence_id`；模型不能提交 path、parser option、DLL/symbol query 或命令。
2. current-Case membership、`source_type=file_sample`、canonical path、recorded size、
   SHA256、256 MiB 上限和 Evidence Gate 保持。
3. Analyzer 只使用 Python standard library；不加载 PE、不调用 OS loader、`dumpbin`、
   `pefile`、YARA、AV、MiniMax 或外部服务。
4. Tool handler继续无领域副作用；completed durable replay只复用已持久化 ToolOutcome，
   不重新读取文件。
5. Runtime Registry继续 exact 42；production Runtime/Gateway/serial-read policy继续
   `REJECT`。

## 3. 严格 RVA 映射

RVA 到 file offset 只能通过以下两种映射成功：

1. RVA 位于声明的 `SizeOfHeaders` 内，且请求范围同时位于当前文件与已读取的 bounded
   bytes 内；
2. RVA 唯一落入一个 section 的 `VirtualAddress .. VirtualAddress +
   max(VirtualSize, SizeOfRawData)`，且目标范围完全位于该 section 的 file-backed
   `SizeOfRawData`、有效 raw range、当前文件和已读取 bytes 内。

重叠 section 导致多义映射、virtual tail、zero/overflow-like range、out-of-file、
out-of-scan 或跨 section 读取全部 fail closed，只产生 bounded limitation，不猜测 offset，
也不扫描文件寻找看似合理的字符串或表。

Data Directory只在 `NumberOfRvaAndSizes` 和实际 Optional Header bounds同时允许时读取。
Export使用directory index 0，Import使用index 1，Certificate继续使用index 4；缺失目录是
合法 absent，不等于解析失败。

## 4. Import projection 与上限

`pe.imports` 返回：directory presence/RVA/size、parser/termination状态、descriptor与symbol
Coverage，以及按descriptor顺序排列的 libraries。每个 library最多包含：

* bounded printable ASCII DLL name；
* `original_first_thunk` / `first_thunk` 与实际使用的 `ilt|iat`；
* name import的symbol name与hint；
* ordinal import的ordinal；
* symbol table是否遇到zero terminator。

固定上限：

* 最多64个 import descriptor/library；
* 每个 library最多64个symbol；
* 全部 library合计最多512个symbol；
* DLL/module name最多260 bytes；symbol与forwarder最多512 bytes。

超限、缺少terminator、invalid DLL/name/thunk RVA、truncated descriptor/thunk/hint-name
分别写入确定性 `pe_import_*` limitation。不得返回raw thunk value或原始bytes。

## 5. Export projection 与上限

`pe.exports` 返回：directory presence/RVA/size、parser状态、bounded module name、ordinal
base、declared function/name counts、实际扫描数与最多96个entries。每个entry包含ordinal、
optional name、function RVA，以及当function RVA严格位于export directory range时解析出的
bounded forwarder string。

固定上限：

* 最多扫描512个export name pointer/ordinal pair；
* 最多扫描4096个function slot；
* 最多返回96个export entry。

invalid table/name/ordinal/function/forwarder RVA、ordinal index越界、超限和truncation写入
确定性 `pe_export_*` limitation。named export优先保留；其后按ordinal补充ordinal-only export；
最终按ordinal、name确定性排序。0-entry只能解释为成功解析的bounded directory内未返回
可用entry，不能证明文件没有动态行为或隐式解析能力。

## 6. Coverage 与模型边界

v2新增：

```text
coverage.pe_linkage_scan_limit_bytes
coverage.pe_linkage_bytes_available
coverage.pe_imports_complete
coverage.pe_exports_complete
pe.imports
pe.exports
```

linkage只消费既有首16 MiB bounded scan buffer；目录或目标表超出该窗口时明确标记
`*_scan_limit` / out-of-scan limitation。`coverage.pe_parser_complete` 只有基础PE、section、
import与export相关的所有 `pe_*` / `section_*` limitation均为空时才为true。

ToolOutcome继续固定：

```text
advisory_only=true
confirmed_fact=false
malware_confirmed=false
incident_attribution=false
sample_executed=false
external_lookup_performed=false
raw_payload_not_returned=true
host_path_not_returned=true
```

Import/export name只是文件声明的结构观察；不证明目标 DLL/API 实际加载、调用成功、
可信或恶意。形成任何安全结论仍须 Evidence-backed Claim 与独立行为/检测/情报 Evidence。

## 7. 验收

1. 纯 parser synthetic fixtures覆盖PE32+ name/ordinal import、named/ordinal/forwarded export、
   absent directory、malformed/out-of-bounds、overlapping RVA、unterminated string/table、
   scan/count/return limit；不使用真实恶意样本。
2. scoped service验证schema v2、hash/IOC/既有PE字段不回归、linkage Coverage与no raw/path/
   verdict边界。
3. Investigation Registry与MCP exact replay验证v2 projection、Evidence-scoped、read-only、
   completed replay不重新解析。
4. portable smoke动态生成含bounded import/export linkage的无害PE fixture，验证hash、基础PE、
   import DLL/symbol、export name/ordinal/forwarder、v2 schema、no raw/path/verdict与read-only。
5. focused、directly-related regression、compileall、docs governance、`git diff --check`通过；
   再构建fresh package执行component、strict manifest、portable smoke与post-smoke hygiene。

## 8. 非目标

v2不解析delay import、bound import、resource、relocation、debug、exception、TLS callback、
CLR metadata、API set resolution、实际loader search path、依赖文件、函数行为、反汇编或
签名信任；不写Artifact/Claim/Graph/Task/Command/Audit，不新增第43个Tool，不启用provider，
也不扩大为真实客户、真实恶意样本、外部Windows、physical cross-host、code signing或
public binary验证。

## 9. 实现与验证结果（2026-08-15）

`file_sample_analyze@1.0.0` 输入与Registry位置不变，service/output schema已升级为
`traceusb.file_sample_analysis.v2`。实现使用stdlib strict RVA mapper，支持PE32/PE32+ import
name/ordinal和export name/ordinal/forwarder；所有library/symbol/name/function/string与scan窗口均有
固定上限，base PE不可用时import/export Coverage不会伪报complete。

pure fixtures覆盖valid/absent/malformed/ambiguous/virtual-tail/out-of-scan/unterminated/missing/count-limit、
PE32/PE32+与512-case deterministic mutation；额外3000-case mutation probe通过。本机benign
`notepad.exe`/`kernel32.dll`只做非持久化bounded spot-check，超限明确返回limitation，不保存原始
symbol列表或样本。

final focused=`20 passed / 1 warning`，14-file directly related=`537 passed / 1 warning`，backend full=
`2681 passed / 3 skipped / 1 warning`；3个skip仍是source-only环境故意缺少TShark actual-pack/stress。
compileall、docs governance、`git diff --check`与untracked hygiene通过。

fresh embedded package=`dist/TraceUSB-file-sample-pe-linkage-v2`；Agent Runtime component=`pass`，
smoke前后strict manifest=`5139/0/0/0`，portable smoke=`exit 0`且
`runtime_file_sample_analyze_linkage_valid=true`，post-smoke Case/pycache/bytecode/runtime settings/
credential/transient/listener=`0/0/0/0/0/0/0`。本切片provider-free，Registry exact 42与production
`REJECT`保持；不扩大为真实恶意样本、客户、外部主机/SSD、签名或public binary验证。
