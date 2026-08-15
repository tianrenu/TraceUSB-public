# Safe Archive Local Header Consistency v2

## 1. 决策

现有 exact 第 37 个 Runtime Tool `safe_archive_inventory@1.0.0` 保持只有
`evidence_id` 的输入，不新增 Tool、Evidence source type、DB schema、writer 或外部依赖。
输出升级为：

```text
traceusb.safe_archive_inventory.v2
```

v2 在既有 ZIP / ZIP64 central-directory-only inventory 基础上，增加 bounded、
read-only local-file-header 与 member layout consistency 检查。它仍不打开、解压、
解密、校验 CRC、扫描或执行 member content；local-header 一致也不能被解释为 member
安全、Archive 可信或恶意性缺失。

该切片 provider-free，由 Sol 独立实现。它不改变产品范式、Runtime authority、
Evidence Gate 或 UX 信息架构，因此不调用 Luna 或 Claude Code。

## 2. 现场价值

v1 只信任 central directory metadata，并显式声明 `local_headers_not_validated`。
攻击者或损坏介质可以让 central directory 与实际 local header 在 name、flags、
compression method、CRC/size 或 offset/layout 上不一致。即使 TraceUSB 从不提取，
如果不揭示这些差异，操作员和 AI 仍可能把 central directory 清单误读为对实际
member layout 的完整描述。

v2 关闭该结构性盲区，但不扩大为内容验证或 extraction engine。

## 3. 输入、Evidence 与副作用

输入、current-Case membership、canonical path、regular-file/reparse Gate、size/SHA256
前后复核和 durable completed replay全部保持不变。

```text
writes_case_db = false
writes_files = false
writes_audit = false
calls_llm = false
executes_command = false
```

Tool 不返回 host path、raw local-header bytes、raw member bytes、archive/member comment、
extra-field content、密码、未界定字符串、恶意性或 incident attribution verdict。

## 4. Bounded local-header scan

固定上限：

```text
local fixed header bytes per member = 30
local encoded name bytes per member <= 4,096
all local encoded name bytes <= 2 MiB
members scanned <= existing 10,000
maximum local header/name bytes read
  = 30 * 10,000 + 2 MiB
  = 2,397,152 bytes
```

每个 member 只读取 fixed local header 与声明的 local filename。local extra field只读取
长度并通过 seek 跳过；compressed payload、data descriptor、central/local extra-field
content、digital signature与CRC payload均不读取。

任何单名或总名上限超出、seek/read I/O failure或无法维持完整 Coverage时 controlled
fail closed；不得把未完成 scan 写成一致或 0 issue。

## 5. 一致性与 layout 检查

对全部 central-directory entries执行：

1. local header offset位于实际 central directory之前且固定头完整；
2. signature为`PK\x03\x04`；
3. local/central flag bits与compression method一致；
4. local encoded filename与central decoded name按其声明encoding重新编码后的bytes一致；
5. 非data-descriptor且非ZIP64 sentinel字段时，CRC32、compressed size与uncompressed
   size一致；
6. 使用central authoritative compressed size计算的data range不越过实际central
   directory起点；
7. local header offset唯一，member extents不互相重叠。

允许self-extracting/prefixed ZIP，但必须计算并返回bounded `prefix_bytes`；actual central
directory layout不可能、stored offset超出或ZIP64 locator/record不一致仍为
`archive_invalid_zip`。

每个返回member增加：

```text
local_header.status = consistent | inconsistent
local_header.issues[]
local_header.uses_data_descriptor
local_header.header_offset
local_header.data_offset
local_header.compressed_data_end_offset
```

issue code为server-owned closed vocabulary，包括：

```text
local_header_offset_invalid
local_header_truncated
local_header_signature_invalid
local_flag_bits_mismatch
local_compression_method_mismatch
local_filename_mismatch
local_crc32_mismatch
local_compressed_size_mismatch
local_uncompressed_size_mismatch
compressed_data_range_invalid
duplicate_local_header_offset
member_extent_overlap
```

结构不一致不伪装成parser crash：central directory仍可完整列出时Tool可completed，但
`extraction_policy.blocked=true`且reason含`local_header_inconsistency`。资源、I/O或
Coverage失败则controlled failed。

## 6. Coverage 与 limitations

v2增加：

```text
archive.prefix_bytes
archive.local_header_consistent_member_count
archive.local_header_inconsistent_member_count
archive.member_extent_overlap_count
archive.data_descriptor_member_count

coverage.local_headers_scanned
coverage.local_headers_complete
coverage.local_headers_consistent
coverage.local_header_name_bytes_read
coverage.local_header_bytes_read
coverage.local_extra_bytes_skipped
coverage.local_header_read_limit_bytes
```

v1的`local_headers_not_validated`必须移除。以下边界按实际观察加入limitations：

```text
local_extra_fields_not_parsed
data_descriptors_not_validated
member_content_not_read
member_crc_not_verified
archive_signature_not_verified
nested_candidates_extension_only
```

`local_headers_consistent=true`只表示本次bounded header/layout Coverage内未观察到上述
差异，不证明payload、CRC、解压结果、数字签名、嵌套Archive或恶意性。

## 7. Runtime、Console 与 replay

Investigation Tool projection继续bounded secret-safe，schema跟随v2。Agent Chat Console
projection升级为`traceusb.safe_archive_inventory_console_result.v2`，只增加aggregate
local-header状态和每个visible member的bounded issue tags；不显示raw bytes或extra fields。
现有卡片文案由“仅 central-directory metadata”改为“仅 archive structure metadata”，
并明确local-header一致不等于内容安全。

completed durable replay只复用原ToolOutcome，不重新打开Archive。failed、blocked或
`outcome_unknown`不得重跑或误报completed。

## 8. 验收

1. normal ZIP、empty ZIP、prefixed ZIP和ZIP64保持bounded completed；
2. flags/method/name/CRC/size mismatch可重复投影closed issue并阻断extraction；
3. invalid/truncated signature、offset越界、duplicate offset、extent overlap与data range
   crossing central directory均fail closed为inconsistency或controlled failure；
4. data descriptor和local extra field只形成明确limitation，不读取其内容；
5. local name与总读取上限有negative tests；
6. Tool/Agent MCP completed replay、Evidence tamper、secret/no-raw/no-verdict保持；
7. Console projection与zh-CN/en-US文案、UI-state、TypeScript/Vite build通过；
8. portable synthetic fixture验证v2、local-header一致、Coverage与no-content/no-verdict；
9. focused、直接相关回归、必要的backend full、compileall、docs governance、diff check、
   fresh package component/manifest/portable smoke/hygiene通过。

## 9. 非目标

v2不：

* 读取或解压compressed member payload；
* 验证CRC、data descriptor、local/central extra field或ZIP digital signature；
* 破解密码、递归打开nested archive、自动导入member为Evidence；
* 支持RAR/7z/CAB/ISO、YARA/AV/沙箱或云端reputation；
* 创建Evidence、Artifact、Audit、Graph、Task、Claim、Report或confirmed fact；
* 证明真实客户Archive、physical cross-host、code signing、public binary或GitHub发布。
