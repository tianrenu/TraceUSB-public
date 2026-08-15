# 63_RUNTIME_YARA_X_SCAN_TOOL_V1.md：Runtime YARA-X Scan Tool v1

## 1. 决策

TraceUSB 增加 canonical `yara_ruleset` Evidence source type 与 exact 第 42 个
Runtime Tool：

```text
yara_x_scan
```

该 Tool 对一个显式 current-Case `file_sample` Evidence，使用另一个显式
current-Case `yara_ruleset` Evidence执行离线、read-only、bounded YARA-X规则扫描。
模型只能提交两个 Evidence ID：

```json
{
  "sample_evidence_id": "EV-...",
  "ruleset_evidence_id": "EV-..."
}
```

模型不能提交或生成 executable path、rules path、inline rule、include path、module、
external variable、module data、namespace、tag filter、CLI参数、timeout、thread、
memory/output limit或任意文件路径。

Tool返回ruleset provenance declaration、engine provenance、matching rule、namespace、
bounded meta/tags、string identifier/offset/length anchor和Coverage。它不执行样本、不
访问网络、不返回raw sample/raw rule/matched bytes/host path，不写Case领域状态，也不
创建Evidence、Artifact、Audit、Graph、Task、Claim、Report或confirmed fact。

YARA rule match/no-match、compiler success和0 hit均只是规则与当前样本字节在固定
Coverage内的observation，不是malware verdict、主机感染、incident attribution、
source-host attribution或安全性证明。

## 2. 为什么不是“直接给 YARA-X 一个规则目录”

YARA-X v1.19.0本身是成熟的static pattern engine，但engine不附带调查规则。把任意
`.yar`路径或网上规则目录直接交给Runtime会破坏以下边界：

1. 规则来源、版本、license和hash不可审计；
2. `include`可让编译器读取ruleset之外的host file；
3. 模型可利用arbitrary CLI、external variable、module data或namespace改变语义；
4. 未冻结总match/output时，恶意或低质量规则可制造unbounded result；
5. “扫描按钮存在”会被误读为“有可信检测能力”。

因此v1只接受一个deterministic `traceusb.yara_ruleset_pack.v1` ZIP Evidence。Ruleset
Pack包含规则源码、license文件和machine-readable manifest；Runtime从verified
Evidence handle读取、验证并写入owned scratch，再以server-owned fixed CLI扫描。

TraceUSB v1不捆绑第三方检测ruleset。操作员可使用
`scripts/build_yara_ruleset_pack.py`将已获授权、已确认来源/license的规则构建为
Ruleset Pack。manifest中的provenance/license仍是operator declaration，不是TraceUSB
法律意见、上游签名或真实性证明。

## 3. 固定engine provenance

v1固定：

```text
project: VirusTotal/yara-x
tag: v1.19.0
source_commit: fe40349ea12c5ccb89aae9f304b979c4fb410f66
license: BSD-3-Clause
asset: yara-x-v1.19.0-x86_64-pc-windows-msvc.zip
asset_size: 8562663
asset_sha256: a68d3fcc9cb846a92a1233a6581ee21e777cd5c404d00eebf0628b25900c4f0d
yr.exe_size: 24884736
yr.exe_sha256: d6a7b3e120b422c057bc958edcd09f0454ab1d607c613e7c164f9d478eabbf9f
LICENSE_size: 1509
LICENSE_sha256: fdf05444c9178e662fa28810d94a1fa6ec32d7be798241c98094213317265880
```

官方GitHub Release API提供asset SHA256 digest；Windows CLI archive exact closure只有
`yr.exe`。prepared local Tool Pack另外加入exact source-commit `LICENSE.YARA-X.txt`。

已确认的发布边界：

* official `yr.exe`没有Authenticode signature；
* PE import table只依赖Windows system DLL，不存在外部plugin/DLL payload；
* root license为BSD-3-Clause；
* official asset不附带完整transitive dependency notices；
* 因此local operator-prepared Pack可用于当前prototype，但
  `public_binary_ready=false`、`code_signing_verified=false`、
  `transitive_dependency_license_review_complete=false`；
* 首次GitHub source-only发布不得携带`yr.exe`或prepared YARA-X Pack。

## 4. Engine Tool Pack

repository只提交：

```text
packaging/toolpacks/yara-x-v1.19.0.lock.json
scripts/prepare_yara_x_toolpack.ps1
```

prepared runtime path固定：

```text
tools/yara-x-v1.19.0/
  yr.exe
  LICENSE.YARA-X.txt
```

resolver必须验证：

* Windows x64；
* lock exact schema、release/tag/source commit/asset URL/size/SHA256；
* exact 2-file closure、每文件size/SHA256和aggregate manifest；
* root、ancestor与file不得是symlink/reparse/alias；
* `yr.exe`必须为single-link regular file；
* before/after scan Pack root、manifest、lock与每文件hash不变；
* readiness API不返回absolute Pack path。

Preparation支持：

1. official HTTPS download；
2. explicit offline archive与explicit offline license input；
3. no-overwrite，除非explicit `-Force`；
4. download/extract到owned temporary sibling，hash通过后atomic placement；
5. ZIP exact one-entry、unsafe/collision/reparse/extra entry fail closed；
6. source-only repository与最终clean portable不保留prepared Pack。

## 5. Ruleset Pack v1

### 5.1 ZIP closure

`yara_ruleset`必须是single-disk ZIP/ZIP64，允许`stored`或`deflate`，不得加密、不得
data descriptor ambiguity、不得有directory/link/reparse member、不得有duplicate、
casefold或Unicode NFC collision。

成员closure：

```text
manifest.json
licenses/RULESET_LICENSE.txt
rules/<1..32 files ending .yar or .yara>
```

limits：

* ZIP Evidence最大16 MiB；
* declared uncompressed最大10 MiB；
* `manifest.json`最大256 KiB；
* license最大1 MiB，必须为strict UTF-8；
* 单rule source最大1 MiB；
* 全部rule source最大8 MiB；
* rules file count 1–32；
* member path最大256 characters，每segment最大128；
* file name/path必须NFC，禁止absolute、drive、UNC、`.`、`..`、backslash、NUL、
  trailing dot/space和Windows reserved device name。

Runtime不使用`extractall`。它从verified ZIP handle逐成员bounded read，验证CRC、size、
SHA256和manifest，然后只把规则bytes写到owned scratch生成的server path。

### 5.2 Manifest

root exact schema：

```json
{
  "schema_version": "traceusb.yara_ruleset_pack.v1",
  "ruleset": {
    "name": "Example Rules",
    "version": "2026.07",
    "namespace": "traceusb_rules"
  },
  "source": {
    "kind": "git_repository",
    "uri": "https://example.invalid/rules",
    "revision": "commit-or-release",
    "provenance_status": "operator_declared_not_cryptographically_verified"
  },
  "license": {
    "expression": "Apache-2.0",
    "file": "licenses/RULESET_LICENSE.txt",
    "review_status": "operator_declared_not_legally_verified",
    "redistribution_in_traceusb": false
  },
  "compile_policy": {
    "includes_allowed": false,
    "external_variables_allowed": false,
    "module_data_allowed": false,
    "imported_modules": ["pe"],
    "allowed_modules_profile": "traceusb.yara_x_static_modules.v1"
  },
  "rules": [
    {
      "path": "rules/example.yar",
      "size": 1234,
      "sha256": "..."
    }
  ],
  "payload_files_manifest_algorithm": "sha256-lf-path-size-sha256-v1",
  "payload_files_manifest_sha256": "...",
  "total_rule_bytes": 1234
}
```

所有object/list采用exact keys；JSON拒绝duplicate keys、NaN/Infinity和非UTF-8。

字段边界：

* `ruleset.name/version`为NFC、无控制字符、分别最多128/64；
* namespace固定exact `traceusb_rules`；
* source kind只允许`git_repository|release_archive|vendor_provided|local_curated`；
* `source.uri`为空或HTTPS URL；禁止userinfo、query、fragment、localhost、host path；
* revision最多128，无控制字符；
* provenance/license review status为上方exact literal，不得伪装verified；
* license expression为1–128字符的bounded declaration，不能为
  `unknown|none|unlicensed`，但TraceUSB不做法律兼容性判断；
* license file path固定；
* `redistribution_in_traceusb`必须false；
* rule entries按path排序，path casefold唯一，size/hash与ZIP member exact；
* imported modules必须排序、唯一，并且属于
  `crx,dex,dotnet,elf,hash,lnk,macho,math,pe,string,time,zip`；
* `include`、external variable和module data必须false。

### 5.3 Rules source validation

每份source必须：

* strict UTF-8、无BOM、无NUL；
* 至少包含一个非空token；
* 通过deterministic YARA lexical preflight；
* 不包含outside-comment/string的`include` directive；
* import module集合必须与manifest exact一致并属于closed static allowlist；
* 不包含TraceUSB active protected secret value；
* 编译与扫描都不使用external variable/module data。

lexer只负责安全directive边界，不替代YARA-X compiler。它必须正确处理line/block
comment、quoted string和escape；对无法确定的slash/regex/unterminated state fail
closed。误拒绝可以由操作员修正规则或拆分Pack，不能用“尽量编译”绕过。

## 6. Evidence Gate与双资产完整性

Tool执行顺序：

1. canonicalize两个Evidence ID，拒绝相同、blank、whitespace与secret；
2. current-Case Evidence Gate同时验证membership、record/path/hash；
3. source type必须分别为`file_sample`和`yara_ruleset`；
4. 以verified handles打开sample与Ruleset Pack，deny delete/write；
5. sample size/hash必须与EvidenceRecord一致且不超过256 MiB；
6. Ruleset Pack before size/hash与manifest/member/CRC/hash通过；
7. engine Tool Pack before完整性通过；
8. 创建owned scratch，写empty config与verified rule files；
9. 执行fixed engine；
10. helper/config/rule files、engine Pack、sample handle与Ruleset Pack handle全部after
    integrity复核；
11. 只在全部通过后解析并投影completed结果；
12. finally清除scratch。

任一资产在execution window变化时fail closed，不接受partial match。

## 7. Fixed invocation与process boundary

fixed invocation等价于：

```text
yr.exe
  -C <owned-empty-config.toml>
  scan
  --output-format ndjson
  --print-meta
  --print-namespace
  --print-tags
  --print-strings=0
  --max-matches-per-pattern 8
  --threads 1
  --timeout 45
  --no-mmap
  --disable-console-logs
  traceusb_rules:<owned-rule-1>
  ...
  <verified-sample-path>
```

固定性质：

* 单sample、非recursive、无scan-list；
* 不使用`--define`、`--module-data`、`--include-dir`、`--tag`、`--negate`、
  `--fast-scan`、`--relaxed-re-syntax`或compiled rules；
* explicit empty config + sanitized child environment；
* child environment不含MiniMax/OpenAI/Anthropic/MCP secret；
* Windows Job Object kill-on-close；
* wall timeout 60秒，CLI internal timeout 45秒；
* soft memory 1536 MiB，hard memory 2048 MiB；
* stdout 8 MiB，stderr 256 KiB，单stdout line 8 MiB；
* output/memory/timeout/cancel终止entire process tree。

## 8. Strict engine output

只接受exact一行strict UTF-8 NDJSON：

```json
{
  "path": "<expected sample path>",
  "rules": [
    {
      "identifier": "Rule_Name",
      "namespace": "traceusb_rules",
      "meta": [["description", "example"]],
      "tags": ["tag"],
      "strings": [
        {
          "identifier": "$a",
          "offset": 123,
          "match": " ... 42 more bytes"
        }
      ]
    }
  ]
}
```

parser要求：

* exact root/rule/string keys；
* path必须等于server-known sample path，但绝不返回模型；
* namespace必须exact `traceusb_rules`；
* rule identifier、tag、meta key、string identifier必须符合bounded YARA identifier/
  printable contract；
* meta只投影closed keys：
  `author,description,reference,severity,license,source,date,version`；
* meta最多8个key；duplicate meta以bounded list保留，scalar只允许str/int/bool；
* matching rule最多256；
* 每rule tag最多16、meta value最多8、string occurrence最多128；
* 全部string occurrence最多1024；
* `print-strings=0`时match必须为空或exact
  ` ... <N> more bytes`，只投影`match_length=N`；
* offset必须位于sample size边界，offset+length不得溢出；
* xor/plaintext等unexpected field一律fail closed；
* 超过match/string/meta/output上限返回controlled failure，不返回partial list。

## 9. Completed ToolOutcome

completed `details`至少包含：

```text
content_type = yara_x_scan
schema_version = traceusb.yara_x_scan.v1
requested_evidence_ids
consumed_evidence_ids
sample
ruleset
engine
matches
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
host_infection_confirmed = false
incident_attribution = false
sample_executed = false
network_used = false
external_lookup_performed = false
raw_sample_not_returned = true
raw_rules_not_returned = true
matched_bytes_not_returned = true
host_path_not_returned = true
rule_match_is_not_malware_verdict = true
no_match_is_not_safety_or_absence_proof = true
ruleset_provenance_is_operator_declaration = true
license_legality_not_verified = true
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
Durable Runtime ToolCall/ToolOutcome仍是审计与exact replay authority。

## 10. Coverage与truthfulness

Coverage至少包含：

```text
sample_bytes
sample_sha256
ruleset_pack_sha256
rule_source_file_count
rule_source_total_bytes
imported_modules
include_allowed = false
external_variables_used = false
module_data_used = false
namespace = traceusb_rules
max_matches_per_pattern = 8
matching_rule_limit = 256
string_occurrence_limit = 1024
match_bytes_returned = false
sample_scan_complete
result_truncated = false
```

completed empty match必须显示：

```text
matching_rule_count = 0
no_match_is_not_safety_or_absence_proof = true
```

若output、match或string上限触发，不返回completed/truncated；返回failed并丢弃partial。

## 11. Failure mapping

| 条件 | Tool status | error_code |
|---|---|---|
| Engine Pack/lock未准备 | `blocked` | `yara_x_tool_pack_unavailable` |
| Windows x64/Job不可用 | `blocked` | `yara_x_engine_unavailable` |
| Engine Pack mismatch/reparse/unsigned claim drift | `failed` | `yara_x_tool_pack_integrity_failed` |
| sample/ruleset Evidence Gate失败 | `failed` | bounded `yara_x_*_evidence_invalid` |
| Ruleset ZIP/manifest/license/rule/hash失败 | `failed` | `yara_ruleset_pack_invalid` |
| include/module/source lexical policy失败 | `failed` | `yara_ruleset_policy_rejected` |
| compiler或scan nonzero | `failed` | `yara_x_scan_failed` |
| stdout schema/path/count失败 | `failed` | `yara_x_output_invalid` |
| matching rule/string/meta上限 | `failed` | `yara_x_result_limit_exceeded` |
| wall/engine timeout | `timed_out` | `yara_x_timed_out` |
| Runtime cancel | `cancelled` | `yara_x_cancelled` |
| memory limit | `failed` | `yara_x_memory_limit_exceeded` |
| stdout/stderr/line limit | `failed` | `yara_x_output_limit_exceeded` |

error result只返回两个Evidence ID、controlled code、engine/ruleset opaque digest、captured
byte counts、partial discarded与no-fact flags；不得返回raw stderr、compiler diagnostic、
rule/sample bytes、member/host path或partial match。

completed exact replay返回原ToolOutcome，不重新运行engine。failed/blocked/cancelled/
timed-out不伪装completed empty；新调用可重新执行但不得改写旧Outcome。

## 12. Readiness与双语UI

Settings readiness新增：

```text
yara_x_scan:
  status = ready | missing | invalid | unsupported
  engine_version = 1.19.0
  source_commit
  pack_manifest_sha256
  binary_authenticode_signed = false
  public_binary_ready = false
  transitive_dependency_license_review_complete = false
  network_required = false
  preparation_script_rel_path
```

API不返回absolute Pack path。

Evidence Import新增`yara_ruleset` option，默认中文并完整支持`zh-CN`/`en-US`。Paste
Text不可用。Import preview展示ruleset name/version/source kind/revision/license
declaration、rule file/count/bytes/imported modules与“operator declaration / not legal
verification”。

AI Investigation Console result card展示：

1. sample Evidence与ruleset Evidence；
2. engine version/commit与ruleset name/version/license/provenance status；
3. match count和每个rule identifier/namespace/tags/bounded meta；
4. string identifier/offset/length，不显示matched bytes；
5. Coverage与fixed limits；
6. match/no-match不构成malware/safety/infection/attribution的固定提示；
7. blocked、invalid ruleset、compile failure、timeout、memory/output分别给出正确恢复建议；
8. 长identifier/reference/hash在1280×720和1440×900下换行，不水平溢出。

## 13. RED→GREEN与release Gate

### 13.1 Focused

1. Engine lock、official archive/license/exe exact hash、one-entry/no-overwrite/offline prep；
2. Ruleset ZIP exact closure、unsafe/collision/encryption/link/size/CRC/hash；
3. manifest duplicate/unknown/missing/type/order/digest/provenance/license；
4. source strict UTF-8/no-BOM/no-NUL/include rejection/module allowlist；
5. binary-safe `yara_ruleset` path/upload/staged import与Paste拒绝；
6. two-Evidence current-Case source/hash/tamper Gate；
7. fixed invocation、environment、Job/time/memory/output/tree termination；
8. exact NDJSON、match/no-match、meta/tag/string offset/length；
9. malicious path/raw bytes/unexpected field/count/output/secret rejection；
10. before/after sample/ruleset/engine/helper integrity与scratch cleanup；
11. completed replay不重复engine，unknown/error不伪装0-hit；
12. noCase/Evidence/Artifact/Audit/Graph/Task/Claim/Report writes。

### 13.2 Native / package

1. repository-owned Apache-2.0 synthetic ruleset命中与no-hit sample；
2. source prepared Engine Pack actual `yr.exe`、Job/resource/output/cleanup Gate；
3. clean embedded package显式prepare同一Engine Pack并运行dedicated probe；
4. existing packaged Runtime probes、Agent Runtime、IOC-to-Conclusion Golden、
   portable full smoke与strict manifest；
5. `zh-CN`/`en-US`、1280×720/1440×900 match/no-match/blocked/invalid/failed/
   truncated-long Browser QA；
6. 最终source-only portable不含`yr.exe`、prepared YARA/TShark/Registry Pack、
   synthetic Ruleset、QA Case、scratch、`local.env`、auth/runtime state或listener。

Windows 10 Guest、真实客户样本/Ruleset、physical cross-host、code signing和public
YARA-X binary是独立follow-up Gate；未实跑前不得声明完成。

## 14. 非目标

v1不做：

* 内置或自动下载第三方检测ruleset；
* 模型生成/修改inline YARA rule；
* runtime include、external variable、module data、custom module/plugin；
* directory/recursive/multi-sample scan；
* raw match bytes、rule source、sample bytes或compiler stderr返回；
* legacy YARA兼容承诺、YARA-L、Sigma、sandbox、unpack、reputation；
* 自动IOC promotion、Graph/Task/Claim/Report或remediation；
* rule quality、license compatibility、上游身份真实性或法律结论；
* Windows 10 Guest、真实客户样本/ruleset、physical cross-host、RBAC、
  code signing或public binary完成声明。
