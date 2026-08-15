# 60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md：Runtime Windows Authenticode Analyze Tool v1

## 1. 决策

TraceUSB 增加 exact 第 39 个 Runtime Tool：

```text
windows_authenticode_analyze
```

该 Tool 对一个显式 current-Case `file_sample` Evidence 执行 Windows 原生、
cache-only 的 embedded Authenticode 验证，并返回 bounded trust status 与主签名者
证书 metadata。它补足 `file_sample_analyze` 只能报告 PE certificate table、
不能判断签名是否匹配当前文件 bytes 的缺口。

v1 不执行样本、不调用云端 reputation、不把签名结果升级为 malware、host infection
或 incident attribution。`valid` 只表示当前 Windows 主机在本次离线验证条件下接受
该 embedded signature；不表示软件安全或发布者获得客户组织批准。`not_signed`
也不表示文件恶意。

## 2. 为什么独立 Tool

不把该能力静默塞入 `file_sample_analyze`：

1. existing analyzer 是 cross-platform、stdlib-only、纯文件读取；
2. Authenticode 依赖当前 Windows trust store、时间与缓存，结果不是跨主机恒定值；
3. native verifier 需要受控 PowerShell 5.1 子进程和 Job Object；
4. 独立 Tool 可显式保留 engine、host trust context、network/revocation边界和 replay。

不采用 Sysinternals Sigcheck 或其他第三方 binary。v1 使用 Windows 10 / Windows 11
内置 `WinVerifyTrust` 与 .NET certificate API，避免新增下载、许可证和目标机预安装
条件。

## 3. 输入与 Evidence authority

模型只允许提交：

```json
{
  "evidence_id": "EV-..."
}
```

服务端必须验证：

1. Evidence 属于 current Case；
2. `source_type=file_sample`；
3. canonical stored path 位于 current `TRACEUSB_HOME/cases`；
4. opened handle 是 private regular file，不是 symlink / junction / reparse alias；
5. recorded size 与 SHA256 和完整文件一致；
6. size 在 existing `file_sample` 的 `1..256 MiB` 范围；
7. verifier结束后同一handle的size/SHA256仍一致，且path不能在执行期间被删除替换。

模型不得提交 path、filename、PowerShell、script、WinTrust flags、certificate、
trust store、timeout、network option或任意 verifier 参数。

## 4. Server-owned native engine

### 4.1 固定脚本

仓库随包携带一个固定 PowerShell 5.1 脚本。Backend 维护其 exact SHA256；运行前必须
复核 script path、regular-file identity与digest，不能使用 `PATH` 中的同名脚本。

固定 invocation：

```text
%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe
-NoLogo
-NoProfile
-NonInteractive
-ExecutionPolicy Bypass
-File <server-owned-script>
-TargetPath <server-resolved-current-Case-file>
```

`TargetPath` 是 Evidence Gate 解析出的 canonical path，通过独立 argv 传递，不拼入
PowerShell source。MiniMax不能控制该参数。

### 4.2 Offline WinVerifyTrust

脚本通过固定 C# P/Invoke 调用：

```text
WinVerifyTrust
WINTRUST_ACTION_GENERIC_VERIFY_V2
WTD_CHOICE_FILE
WTD_UI_NONE
WTD_REVOKE_NONE
WTD_REVOCATION_CHECK_NONE
WTD_CACHE_ONLY_URL_RETRIEVAL
```

Microsoft 文档明确要求设置 `WTD_CACHE_ONLY_URL_RETRIEVAL`，才能确保代码签名验证不
尝试网络检索：

* https://learn.microsoft.com/windows/win32/api/wintrust/ns-wintrust-wintrust_data
* https://learn.microsoft.com/windows/win32/api/wintrust/nf-wintrust-winverifytrust

每个 `WTD_STATEACTION_VERIFY` 必须在 finally 路径执行
`WTD_STATEACTION_CLOSE`。v1 不使用 `Get-AuthenticodeSignature` 作为trust authority，
因为其调用方不能显式冻结URL retrieval flags。

### 4.3 Signer metadata

主签名者证书只通过本地文件读取：

```text
X509Certificate.CreateFromSignedFile
X509Certificate2
```

只返回bounded：

* subject；
* issuer；
* SHA1 thumbprint；
* certificate SHA256；
* serial number；
* not-before / not-after；
* signature algorithm OID；
* public-key algorithm OID；
* 最多32个 Enhanced Key Usage OID / name。

不返回certificate raw DER、private key、完整chain、timestamp token、nested signature
或任意文件payload。

## 5. Process / resource boundary

1. 只解析`%SystemRoot%`下canonical `powershell.exe`；
2. minimal child environment排除MiniMax/API/MCP/system secrets；
3. `TEMP/TMP`固定到`TRACEUSB_HOME/_rt/authenticode/<opaque-id>`；
4. timeout固定30秒；
5. 使用existing kill-on-close Windows Job Object，cancel/timeout终止整个子进程树；
6. stdout/stderr各最多接受256 KiB；超限、invalid UTF-8、非零exit或schema漂移均失败；
7. scratch在finally清理；不把compiler cache、script output或host path写入Case。

该受控native engine在Tool manifest中登记：

```text
category = command
executes_command = true
writes_case_db = false
writes_files = false
writes_audit = false
```

`writes_files=false`指无durable Case/Artifact写入；临时scratch会创建并在同一调用
finally清理。Durable Runtime ToolCall / ToolOutcome是本次分析的审计和replay authority。

## 6. Strict engine output

PowerShell只输出一个UTF-8 JSON object。Parser必须拒绝：

* duplicate JSON key；
* 非object root；
* 缺失或额外字段；
* 非法schema/engine/status/HRESULT；
* 非boolean、非string或超长字段；
* malformed certificate / EKU array；
* certificate presence与metadata矛盾；
* raw path、script、payload或exception stack。

Canonical schema：

```text
traceusb.windows_authenticode_analysis.v1
```

normalized status：

```text
valid
not_signed
hash_mismatch
untrusted_root
expired
revoked
wrong_usage
explicit_distrust
subject_not_trusted
chain_error
unsupported
trust_error
```

未知 HRESULT 不能伪装成 `not_signed` 或 `valid`；必须保留bounded hex code并归入
`trust_error`。

## 7. Model-visible ToolOutcome

成功解析一个trust observation时返回`completed`，包括`not_signed`或invalid
signature；只有Evidence、engine、timeout、output或parser失败才返回`failed`。

`details`必须包含：

```text
content_type = windows_authenticode_analysis
schema_version
requested_evidence_ids
consumed_evidence_ids
trust
signer_certificate
coverage
limitations
advisory_only = true
confirmed_fact = false
malware_confirmed = false
host_infection_confirmed = false
incident_attribution = false
sample_executed = false
external_lookup_performed = false
network_retrieval_disabled = true
revocation_checked = false
catalog_signature_checked = false
primary_signature_only = true
raw_payload_not_returned = true
host_path_not_returned = true
```

不得向模型返回absolute path、PowerShell source/invocation、stdout/stderr、
localized raw exception、certificate DER或完整文件bytes。

## 8. Coverage / truthfulness

Coverage明确记录：

* source Evidence size/SHA256在执行前后均验证；
* current Windows host与PowerShell/engine version；
* current host trust store与current observation time；
* embedded signature checked；
* catalog signature not checked；
* URL retrieval disabled；
* revocation not checked；
* primary signer only；
* timestamp / nested signatures / chain members not projected。

因此：

* 一个catalog-signed但无embedded signature的Windows文件在v1可返回`not_signed`；
* 离线cache、trust store、root和系统时间不同，其他主机可能得到不同status；
* `valid`不证明文件benign；
* `hash_mismatch`不自动证明恶意篡改，仍可能是传输损坏或非恶意修改；
* `not_signed`不证明malware；
* certificate subject是样本携带的数据，不是客户确认的真实发布者身份。

## 9. Replay / failure

该Tool无domain mutation：

* completed replay返回exact original ToolOutcome，不重新验证；
* cancel/timeout/output invalid返回controlled failed，不返回partial certificate/trust；
* process启动后backend崩溃仍按Runtime existing recovery语义处理；
* 新调用可重新观察当前host trust state，但不得改写旧ToolOutcome；
* parser/process错误不能降级为0 observation或`not_signed`。

## 10. UI

AI Investigation Console提供`zh-CN`/`en-US`专用result card：

1. status与HRESULT；
2. signer subject / issuer / certificate hashes；
3. observation time与current-host trust context；
4. 明确展示offline/no-revocation/no-catalog/primary-only；
5. `valid`、`not_signed`、`hash_mismatch`均使用非malware-verdict视觉语义；
6. 长DN/OID可换行，不造成`1280×720`或`1440×900`水平溢出。

Evidence Import继续复用`file_sample`入口，不新增source type。

## 11. Implementation / Test Gate

### 11.1 RED→GREEN

1. strict input与exact第39个Registry；
2. fixed script digest、WinTrust flags与PowerShell 5.1 AST；
3. strict JSON parser的duplicate/unknown/missing/type/length tests；
4. synthetic valid/not-signed/hash-mismatch/untrusted/unknown HRESULT projection；
5. certificate absent/present、Unicode DN、EKU bound；
6. current-Case/source type/path/hash/reparse/tamper Gate；
7. cancel/timeout/nonzero/oversized/invalid UTF-8/no partial result；
8. no raw/path/secret/no-fact ToolOutcome。

### 11.2 Native / package

1. Windows 11 source路径验证official embedded Python `python.exe`的embedded
   Authenticode；
2. unsigned harmless synthetic PE返回`not_signed`；
3. copied-and-byte-mutated signed fixture返回`hash_mismatch`，不执行；
4. clean embedded portable dedicated probe；
5. existing packaged Runtime regressions、Agent Runtime、portable full smoke与strict
   manifest；
6. 最终portable不残留fixture、certificate metadata、scratch、`.pyc`或Case。

Windows 10 Guest实际运行作为独立follow-up Gate；在真实输出出现前只声明
PowerShell 5.1 contract与Windows 11 source/package已验证。

### 11.3 完成状态（2026-07-30）

v1已完成Windows 11本机source/package/portable release-hardening：

```text
changed-surface focused = 463 passed / 1 existing warning
backend full = 1966 passed / 3 skipped / 1 existing warning
frontend UI-state = 136 passed
frontend production build = pass
source/package signed valid = 0x00000000
source/package unsigned not_signed = 0x800b0100
source/package mutated hash_mismatch = 0x80096010
existing packaged Runtime regressions = 12 / 12 pass
Agent Runtime / portable full smoke = pass
strict manifest = 5022 / 0 missing / 0 mismatch / 0 unexpected
Browser QA = zh-CN + en-US / 1280x720 + 1440x900
browser horizontal overflow = 0 / console warning-error = 0
```

最终portable仅保留`cases/.keep`与`config/local.env.example`，无QA Case、
`runtime_settings.json`、`_rt`、`.pyc`或secret文件，8765/8766无listener。上述结果
不证明Windows 10 Guest、真实客户样本、catalog/revocation/timestamp/nested
signature、不同物理主机、legal admissibility、RBAC、code signing或public Windows
binary已经验证。

## 12. 非目标

v1不做：

* catalog signature查找或catalog member hash验证；
* online CRL/OCSP/AIA、VirusTotal、云端reputation或组织publisher allowlist；
* revocation结论；
* timestamp token、nested/dual signature或完整chain导出；
* MSI/CAB catalog policy、driver kernel policy或SmartScreen reputation；
* sample执行、sandbox、YARA、unpacking、remediation；
* 自动创建Graph/Claim或confirmed fact；
* physical cross-host、真实客户样本、legal admissibility、RBAC、code signing或public
  Windows binary完成声明。
