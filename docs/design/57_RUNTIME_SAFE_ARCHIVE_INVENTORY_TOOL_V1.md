# 57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md：Runtime Safe Archive Inventory Tool v1

## 1. 决策

TraceUSB 增加 canonical `archive_file` Evidence source type 与候选 exact 第 37 个
Runtime Tool：

```text
safe_archive_inventory
```

它面向现场常见的日志包、样本包、杀软导出包和客户打包材料，仅对 ZIP central
directory 做 deterministic、binary-safe、bounded inventory。该 Tool 不提取、不执行、
不递归打开 member，不把文件名、扩展名、加密标记、nested candidate、解析成功或
0 member 自动升级为恶意性、感染或 incident attribution。

设计、负向测试、source probe、Console 与 package Gate 全部闭合前，canonical
Registry 继续保持 exact 36；只有本切片完成后才登记 exact 37。

## 2. 输入与 Evidence authority

输入只接受：

```json
{
  "evidence_id": "EV-..."
}
```

服务端绑定 Case、Runtime、Run、ToolCall、文件路径和执行环境。执行前必须验证：

1. Evidence 属于 current Case；
2. `source_type=archive_file`；
3. canonical stored path 位于当前 `TRACEUSB_HOME/cases`；
4. opened file 是 private regular file，不经过 symlink、junction 或 reparse alias；
5. recorded size 与 SHA256 和当前 opened bytes 一致；
6. 输入和持久化 payload 不包含 TraceUSB system secret。

模型不得提交 path、filename、password、encoding、member selector、extract target、
parser option、command、script、网络地址或外部服务参数。

## 3. Import contract

`archive_file` import 不经过 UTF-8 text loader。Import preview 只返回：

* `format=zip|binary`；
* `binary=true`；
* byte size；
* 是否观察到可识别 ZIP end-of-central-directory；
* 说明尚未执行 inventory、尚未提取 member、尚未判断恶意性。

Import 阶段不读取 member content，不从 binary 自动填充 `ioc_summary`，不创建
Graph、Claim、Task 或派生 Evidence。非 ZIP bytes 仍可按 `archive_file` 保全，但
`safe_archive_inventory` 必须以 controlled failure 明确拒绝。

## 4. Parser 与资源边界

v1 只支持 ZIP / ZIP64 single-disk container，并使用 Python standard library。
读取顺序：

1. 从已通过 handle-level Evidence integrity Gate 的同一 opened file 读取 bounded
   EOCD / ZIP64 locator metadata；
2. 在创建 `ZipFile` 前检查 central-directory byte size 与 declared member count；
3. 使用 `ZipFile.infolist()` 只读取 central directory；
4. 不调用 `open(member)`、`read(member)`、`extract()`、`extractall()` 或 `testzip()`。

Hard parser bounds：

```text
archive file bytes                 <= 1 GiB
central directory bytes            <= 16 MiB
member count                       <= 10,000
one encoded member name            <= 4,096 bytes
all encoded member names           <= 2 MiB
model-visible members              <= 100
model-visible collision groups     <= 50
```

以下 declared expansion threshold 不触发解压，也不需要读取 member content；命中时
inventory 仍可完成，但 `extraction_policy.blocked=true`：

```text
one member uncompressed bytes      > 2 GiB
total uncompressed bytes           > 8 GiB
one member compression ratio       > 200
```

member count、central directory、name bytes 或 archive file hard bound 超限时返回
controlled failure，不写文件或领域状态。malformed、truncated、classic/ZIP64
multi-disk 和无法安全解码的 central directory 同样 fail closed。

## 5. Path、collision 与 member 安全语义

每个 bounded member projection 至少包含：

* central-directory index；
* bounded `normalized_path`；
* `file|directory|link`；
* compressed / uncompressed size；
* compression method code 与受控名称；
* CRC32 metadata；
* encrypted flag；
* nested-archive candidate；
* path issue codes；
* exact duplicate、case-fold collision、Unicode NFC collision flags。

Path analysis必须识别：

* leading `/`、UNC `//`、Windows drive path；
* backslash separator；
* `.`、`..`、empty segment；
* NUL 和其他 control character；
* directory / symlink-like metadata。

collision在完整 central-directory Coverage内计算：

1. slash-normalized exact duplicate；
2. Unicode NFC 后不同原名归一到同一值；
3. NFC + `casefold()` 后不同名称归一到同一值。

`normalized_path`只是bounded display projection，不是可用于写文件的 extraction path。
本 Tool 永远不生成 extraction target，也不把“无 path issue”解释为 member content
安全。

## 6. Encryption、compression 与 nested candidate

central-directory encryption flag、unsupported compression method、link metadata 和
nested-archive filename suffix只作为 extraction / follow-up blocker或candidate：

* encrypted member 不破解密码、不尝试读取；
* unsupported method 不调用外部 binary；
* nested candidate只来自受控 suffix，不能证明member本身是有效archive；
* CRC32只返回central-directory声明值，不做content verification；
* local header、data descriptor、member payload和数字签名不在v1 Coverage内。

任何上述 observation 都不是恶意性、感染、可信发布者或事件归因结论。

## 7. ToolOutcome 与 Coverage

成功 `details` 使用：

```text
schema_version = traceusb.safe_archive_inventory.v1
content_type = safe_archive_inventory
consumed_evidence_ids = [exact evidence_id]
archive
members
collision_groups
coverage
extraction_policy
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
incident_attribution = false
member_content_read = false
members_extracted = false
external_lookup_performed = false
```

Coverage 必须说明：

* central directory 是否完整；
* total / returned / truncated member count；
* encoded name bytes；
* parser hard bounds与declared expansion thresholds；
* CRC / local header / content / password / nested archive 未验证；
* `zero_members_is_not_safety_verdict=true`；
* `nested_candidates_are_extension_only=true`。

ToolOutcome 不返回 member bytes、archive comment、member comment、extra field、host
absolute path、未界定长字符串或完整未裁剪列表。

## 8. Side effects 与 replay

```text
writes_case_db = false
writes_files = false
writes_audit = false
calls_llm = false
executes_command = false
```

Durable ToolCall 由既有 Runtime Store 保存；completed exact replay只复用
ToolOutcome，不重新打开Archive。Tool本身不写Evidence、Artifact、Graph、Task、
Claim、Command、Report或领域Audit。

## 9. Console 产品体验

AI Investigation Console 为该 Tool 提供双语 bounded result card，至少展示：

* inventory status与Evidence ID；
* member / encrypted / nested / unsafe-path / collision / unsupported-method counts；
* declared compressed / uncompressed size与最大ratio；
* extraction blocked / follow-up required状态；
* 前若干member的path、kind、size、method和风险标签；
* Coverage、truncation与“metadata不是恶意性结论”说明。

默认中文与完整`en-US`同时实现；长Unicode路径必须wrap，不允许Tool card制造页面横向
overflow。失败状态只显示受控error code与可执行建议，不泄露host path或raw parser
exception。

## 10. Packaging Gate

Clean portable probe必须动态生成无害 synthetic ZIP fixture，作为`archive_file`
Evidence导入并调用packaged `safe_archive_inventory`，验证：

* exact 37-tool Registry；
* safe member、nested candidate、encrypted/unsupported metadata、unsafe path与三类
  collision均按fixture稳定投影；
* hard limit、malformed、truncated和multi-disk controlled failure；
* no member extraction、no raw bytes/path/comment/extra field；
* no domain side effects、completed replay不重新读取；
* no secret/auth/pyc/Case residue；
* strict package manifest保持0 missing/mismatch/unexpected。

Fixture只在测试或probe运行时生成，不进入Git，不使用真实客户材料或真实恶意样本。

## 11. 非目标

v1不：

* 提取、执行、加载、反射加载或自动导入member为新Evidence；
* 破解密码、尝试口令或绕过加密；
* 递归打开nested archive；
* 支持RAR/7z/CAB/ISO或调用第三方binary；
* 读取member payload、验证CRC、扫描IOC、YARA、杀毒或云端reputation；
* 自动创建恶意性、感染、incident attribution、Graph或Claim；
* 证明真实客户Archive、physical cross-host、RBAC、code signing或public binary。
