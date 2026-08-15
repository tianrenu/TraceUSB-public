# 51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md：Runtime Static File Sample Analyze Tool v1

## 1. 决策

TraceUSB 增加 canonical `file_sample` Evidence source type 与 exact 第33个 Runtime
Tool：

```text
file_sample_analyze
```

它补齐安全服务现场常见的“拿到一个可疑文件后，先在本地确定性提取身份和结构信息”
能力。该 Tool 是离线、read-only、Evidence-scoped 的静态分析器，不执行样本，不把
任意 heuristic 或 IOC candidate 自动升级为恶意性、感染或 incident attribution。

## 2. 输入与 authority

输入只接受：

```json
{
  "evidence_id": "EV-..."
}
```

服务端绑定 Case、Runtime、Run、ToolCall、文件路径和执行环境。执行前必须验证：

1. Evidence 属于 current Case；
2. `source_type=file_sample`；
3. canonical stored path 位于当前 `TRACEUSB_HOME/cases`；
4. recorded size 与 SHA256 和当前文件一致；
5. 文件大小不超过 256 MiB；
6. 输入和持久化 payload 不包含 TraceUSB system secret。

模型不得提交 path、filename、hash、parser option、命令、脚本或外部服务参数。

## 3. Import contract

`file_sample` import 不经过 UTF-8 text loader。Import preview 只返回：

* `format=pe|binary`；
* `binary=true`；
* byte size；
* bounded leading magic hex；
* 说明该文件尚未执行、尚未完成恶意性判断。

Import 阶段不扫描 printable strings，不从 binary 自动填充 `ioc_summary`，也不创建
Graph/Claim/Task。原始 Evidence 文件和 SHA256 继续由既有 Evidence import/audit
链保存。

## 4. Deterministic analysis

Analyzer 使用 Python standard library，以 bounded chunk 读取文件并返回：

* recorded/verified byte size；
* SHA256、SHA1、MD5；MD5/SHA1 只用于行业兼容标识，不表示安全性；
* whole-file Shannon entropy；
* file magic 与 `pe|binary` classification；
* 若为可解析 PE：
  * PE32/PE32+；
  * machine、COFF timestamp、characteristics；
  * entry point RVA、image base、image size、subsystem；
  * bounded section name/RVA/raw size/characteristics/entropy；
  * executable+writable section observation；
  * overlay byte count；
  * certificate table presence/size；
* 从文件前最多 16 MiB 的 bounded ASCII/UTF-16LE printable strings 中提取有限
  IPv4/domain/URL candidate。

不得返回完整 strings、文件 payload、绝对路径、用户名、签名证书正文或可执行代码。

## 5. PE 与 heuristic 语义

以下内容只能作为结构 observation：

* high whole-file/section entropy；
* writable+executable section；
* overlay；
* certificate table absent/present；
* malformed/truncated PE；
* embedded IOC candidate。

`certificate_table_present=true` 不等于签名有效，也不等于发布者可信；
`certificate_table_present=false` 不等于恶意。Entropy、RWX、overlay、IOC candidate
均可能存在于合法软件，不能直接形成 `confirmed malware`。

需要形成结论时，模型必须通过 `claim_propose`，并保持 Finding Semantics：

* 文件 hash/PE metadata observation可在完整 Evidence scope内形成 bounded
  `independent_security_finding`；
* 恶意性需要独立的检测/情报/行为 Evidence；
* 与通报事件的归因还需要时间、进程、连接或其他明确 linkage。

## 6. Output 与 Coverage

ToolOutcome `details` 必须包含：

```text
content_type = file_sample_analysis
advisory_only = true
confirmed_fact = false
malware_confirmed = false
incident_attribution = false
sample_executed = false
external_lookup_performed = false
consumed_evidence_ids = [exact evidence_id]
coverage
hashes
file_format
pe
ioc_candidates
heuristic_observations
limitations
```

Coverage 必须说明：

* file bytes hashed；
* printable-string scan byte limit 与实际 scanned bytes；
* PE parser是否完整；
* truncation/unsupported/malformed限制；
* `candidate_iocs_are_not_reputation=true`。

所有列表必须有固定上限并确定性排序。

## 7. Side effects / replay

```text
writes_case_db = false
writes_files = false
writes_audit = false
calls_llm = false
executes_command = false
```

Durable ToolCall 由既有 Runtime Store 保存；completed replay只复用 ToolOutcome，不重新
读取文件。Tool本身不写Evidence、Artifact、Graph、Task、Claim、Command或Audit。

## 8. Packaging Gate

Clean portable smoke必须动态生成无害 synthetic PE fixture，作为 `file_sample`
Evidence导入并调用 packaged `file_sample_analyze`，验证：

* exact 33-tool Registry；
* hash与PE metadata稳定；
* one bounded candidate IOC；
* no raw strings/payload/path；
* no domain side effects；
* no secret/auth/pyc/Case residue；
* strict package manifest保持0 missing/mismatch/unexpected。

Fixture只在测试/Smoke运行时生成，不进入Git，不使用真实恶意样本。

## 9. 非目标

v1不：

* 执行、加载、反射加载或沙箱运行样本；
* 解压归档或递归分析容器；
* 做Authenticode链验证或声称发布者可信；
* 调用YARA、杀毒引擎、VirusTotal、MiniMax或任何外部情报；
* 反汇编、反编译、模拟或提取payload；
* 自动创建恶意性/感染/incident attribution Claim；
* 证明真实客户样本、physical cross-host、RBAC、code signing或binary release。
