# 54_TOOL_CAPABILITY_MATRIX_V1.md：Tool Capability Matrix v1

## 1. 目的

本文盘点 TraceUSB 在 2026-07-30 的真实 Tool 能力、Evidence authority、已验证范围和
缺口，用于决定后续 Tool / Tool Pack 的实现顺序。

本文只记录：

1. 当前代码、测试、portable/package probe 已经证明的能力；
2. 仍缺失或只部分覆盖的格式 / 调查动作；
3. 新能力应落在 core built-in、optional Tool Pack 还是 deferred heavy pack；
4. 已交付的 TShark-backed 深度 PCAP、Windows Host、Safe Archive、Windows
   Persistence、Windows Authenticode、Image OCR、Offline Registry Hive和YARA-X
   bounded sample scan能力，以及剩余缺口应进入core还是optional/heavy Pack。

本文不把“AI 可以解释文本”视为二进制解析能力，也不把任意 Windows Command 等同于
已经存在 canonical structured collector。

## 2. 当前 Authority 基线

所有后续 Tool 必须复用以下 authority：

* current-Case binding；
* canonical Evidence ID、portable relative path、size、SHA256 和 reparse/tamper Gate；
* server-owned executable、参数、资源上限和输出 schema；
* durable Run / Step / ToolCall / ToolOutcome 与 completed replay；
* Command、Evidence、Artifact、Task、Claim、Graph 和 Audit 的 single-writer 边界；
* `advisory / hypothesis / confirmed` 语义分离；
* Windows 10 / Windows 11、可移动 `TRACEUSB_HOME` 和双语 UI；
* Initial Full-Access Prototype 不增加逐 Evidence 审批，但不取消资源、路径、secret、
  Evidence 和 Audit 边界。

当前canonical Runtime Registry为exact 42 tools，单Turn领域step budget仍为10。
第35个`pcap_protocol_analyze`已经完成local/source/packaged synthetic、Windows 10
virtual-host无Npcap和最终source-only portable Gate；最终portable不携带TShark Pack
binary。第36个`windows_host_collect`已经完成Windows 11本机、Windows 10
virtual-host、source/package/portable Gate，将固定只读process、TCP connection和
   service采集收敛为canonical Evidence。Windows Event与Native EVTX现均为v5 output：保持v2 closed
   4624/4625 fields、fixed converter、v3 closed status semantics与v4 bounded failure-burst；v5只在Runtime-revalidated exact
   target computer/source IP/user context内关联严格早于success且300秒内的至少3条failure。service candidate不构成Runtime
   authority，candidate不形成session、password guessing success、credential compromise、account takeover、恶意性或归因
   verdict。第37个`safe_archive_inventory`已升级为v2，bounded读取ZIP/ZIP64
central directory、fixed local header与filename并检查member layout一致性，但不读取payload。第38个`windows_persistence_collect`已完成Windows 11本机、
source/package/portable Gate，将Scheduled Tasks、Startup Commands、Run/RunOnce与WMI
permanent subscriptions收敛为canonical Evidence；Windows 10 Guest对第38个Tool的
实际采集仍待验证。第39个`windows_authenticode_analyze`使用Windows内置
WinVerifyTrust执行cache-only primary embedded-signature验证，Windows 11
source/package/portable与双语Browser Gate已通过；Windows 10 Guest实际运行、
catalog/revocation和真实客户样本仍未验证。真实客户PCAP/主机、不同物理主机、
public binary和code signing仍未验证。
第40个`image_ocr_analyze`使用Windows内置`Windows.Media.Ocr`分析current-Case
PNG/JPEG `image_file`；Windows 11 source/package synthetic PNG/JPEG、中文/英文、
region、IPv4/domain candidate、Evidence完整性、replay、no-fact、clean embedded
portable回归和双语Browser Gate已通过。Windows 10 Guest与真实客户截图未验证。
第41个`registry_hive_analyze`使用固定Apache-2.0
`python-registry@e649a288b8c62e341eee4a6b95a1337a41c1c163` source Tool Pack，
只读分析current-Case primary `registry_hive` Evidence的1–8个exact key path。
Windows 11 source/package OS-owned `NTUSER.DAT` actual-engine、Evidence/Pack/helper
integrity、resource/replay/no-fact和双语多状态Browser Gate已通过；Windows 10 Guest、
真实客户Hive与`.LOG1/.LOG2` recovery未验证或未实现。
第42个`yara_x_scan`只消费distinct current-Case `file_sample`与`yara_ruleset`
Evidence，使用固定YARA-X v1.19.0 Engine Pack和严格
`traceusb.yara_ruleset_pack.v1`。Windows 11 source/package actual-engine
hit/no-hit、双Evidence/Pack/helper integrity、Job/resource、replay、invalid/compiler/
missing-Pack、no-raw/no-path/no-fact及双语Console/Import/Readiness Gate已通过；最终
source-only portable不携带`yr.exe`或第三方ruleset。Windows 10 Guest、真实客户样本/
Ruleset、规则质量与license compatibility、physical cross-host和public binary未验证。

## 3. Capability Matrix

| Evidence / 动作 | 当前 Tool / pipeline | 已验证能力 | 真实缺口 | 交付层级 | 优先级 |
|---|---|---|---|---|---|
| PCAP / PCAPNG | `pcap_analyze`、`pcap_protocol_analyze`、`packet_capture` import | stable stdlib header分析；locked TShark DNS/TLS/HTTP/flow/ARP/ICMP、分页、Coverage、replay、资源边界、source/package/portable和Windows 10无Npcap Gate已通过 | 无文件提取；真实客户PCAP、physical cross-host和public Pack binary未验证 | TShark core pack + existing stdlib parser fallback | delivered |
| Windows EVTX | `windows_evtx_parse`、`windows_event_analyze` | Windows native fixed `Get-WinEvent` conversion、JSON/CSV analysis、Event ID/provider/channel/category、portable derived artifacts；v2 closed 4624/4625 fields与fixed converter、v3 closed status semantic、v4 bounded failure-burst保持；v5由Runtime在exact computer/source IP/user context内独立重算strict failure-before-success 300秒/minimum 3 candidate，且no Message/FailureReason/XML/auth material | 无跨平台 raw EVTX parser；不支持任意XML/query、全部NTSTATUS或LogonId/session reconstruction；不做credential verdict、cross-Evidence duplicate dedup或多日志身份解析；真实客户Security EVTX未验证 | core built-in；后续可选 cross-platform parser | delivered v5 / P1 expand |
| PE / file sample | `file_sample_analyze`、`windows_authenticode_analyze`、`yara_x_scan` | binary-safe import、SHA256、PE metadata、sections、entropy、overlay、certificate table、printable IOC candidates与strict RVA-mapped bounded import/export linkage；Windows cache-only primary embedded-signature WinVerifyTrust；fixed YARA-X v1.19.0对显式audited Ruleset Pack执行bounded hit/no-hit并返回match anchors；Evidence前后完整性与replay | 无catalog signature、revocation/network retrieval、timestamp/nested signature投影、delay-import/resource/debug/exception深析、packer detection、解包、sandbox；不内置第三方ruleset；Windows 10 Guest与真实客户样本/ruleset未验证 | core metadata/Authenticode + optional YARA-X Engine/Ruleset Pack + sandbox pack | delivered v2 / P1 expand |
| YARA ruleset | `yara_ruleset` import、`build_yara_ruleset_pack.py`、`yara_x_scan` | strict ZIP/ZIP64 closure、manifest/license/rule hashes、operator provenance declaration、no include、closed module allowlist、UTF-8/no-BOM/no-NUL、Evidence integrity、bounded compiler/scan output | 不证明ruleset来源真实性、规则质量或license compatibility；不自动下载/捆绑第三方规则；无inline model-generated rule、recursive directory scan或legacy YARA compatibility承诺 | core pack contract/readiness + operator-provided optional Ruleset Pack | delivered v1 / governance expand |
| Windows live host | `windows_host_collect`、`windows_persistence_collect`、`windows_command_execute`、Quick Triage、fixed EVTX path | fixed process/TCP/service和Scheduled Task/Startup/Run key/WMI canonical Evidence、exact Command/Evidence/Audit、partial/replay/unknown、任意授权 Command、Job Object、5A optional gate；Host v1完成Windows 10/11 Gate，Persistence完成Windows 11/source/package/portable Gate | file/module/driver/COM/Winlogon/Office与进程到文件签名关联仍未统一为canonical collector；Persistence新Tool的Windows 10 Guest实采与跨主机远程执行未完成 | core structured collectors | delivered v2 / P1 expand |
| NAT / firewall / DHCP | `nat_trace_analyze`、mapping/import pipeline | bounded NAT correlation、explicit Evidence scope、Coverage、blocker semantics | vendor 格式库有限；没有 vendor-certified template claim | core generic analyzers + optional vendor adapters | P1 |
| Web / auth log | `web_log_analyze` | bounded text/JSON/CSV-style analysis、finding/correlation/event anchor | vendor-specific formats、WAF/cloud proprietary schema coverage 有限 | core generic analyzer + adapters | P1 |
| DNS log | `dns_log_analyze` | bounded CSV/JSONL、domain/IPv4 hint、NXDOMAIN、frequency、Coverage；PCAP DNS已由locked TShark Tool补齐 | vendor plain text、DoH/DoT、reputation 不在 v1 | core | delivered |
| Linux offline triage | `linux_triage_analyze` | process/network/cron/systemd/auth 的离线 structured Evidence 分析 | 无 SSH/live collector、内存/磁盘级分析 | core offline；remote collector deferred | P2 |
| Windows persistence | `windows_persistence_collect`、`persistence_analyze`、`registry_hive_analyze` | fixed Scheduled Tasks、Startup Commands、Run/RunOnce与WMI permanent subscription采集；四条Command/Evidence/Audit链、canonical Evidence/manifest、partial/replay/unknown、WMI deterministic analysis；offline primary Hive exact key/value、binary hash与IOC candidate；双语Console/Import和no-fact边界 | Windows 10 Guest新Tool实采；offline Hive transaction-log recovery、完整 Autoruns parity、签名/文件关联 | core structured collector + locked Registry source Pack | delivered v2 / P1 expand |
| 图片 / 截图 / OCR | `image_ocr_analyze`、`image_file` import、screenshot import、Handoff | PNG/JPEG binary-safe import；Windows Media OCR bounded文本、line/word region、recognizer language、Coverage、OCR-derived IOC candidate、Evidence前后完整性与replay；Windows 11 source/package synthetic与双语Browser Gate已通过 | 无table/layout reconstruction、handwriting guarantee、image enhancement、Tesseract/PaddleOCR；Windows 10 Guest与真实客户截图未验证 | Windows built-in core v1 + optional high-accuracy OCR pack | delivered v1 / P1 expand |
| 一般压缩包 / 样本包 | `safe_archive_inventory`、Evidence Bundle、Case Archive、Handoff安全ZIP reader | `archive_file` binary-safe import；ZIP/ZIP64 bounded central-directory、local-header与member-layout一致性；unsafe path、collision、encryption、unsupported/link/nested、declared expansion和local-header mismatch/overlap blocker | 不读取/提取member content，不验证payload CRC、data descriptor或extra-field content；不支持RAR/7z/CAB/ISO、密码破解、递归、YARA或沙箱；真实客户Archive未验证 | core safe archive inspector | delivered v2 / P1 expand |
| Offline Registry hive | `registry_hive_analyze`、`registry_hive` import | fixed `python-registry` source Pack；primary Hive binary-safe import；1–8 exact key path；REGF/header/recovery metadata；bounded key/value、binary length/SHA256、Registry-string IOC candidate；Evidence/Pack/helper完整性、Job/resource/replay、source/package/Browser Gate | 不应用`.LOG1/.LOG2`；无recursive full-hive walk、deleted-cell carving、mounted/remote Registry、SAM/LSA/DPAPI secret extraction；Windows 10 Guest与真实客户Hive未验证 | locked source Tool Pack + core contract/readiness | delivered v1 / P1 expand |
| 磁盘镜像 | 无 | 无 | E01/raw/VHD(X)、partition/filesystem、timeline、carving | heavy Disk Forensics Pack | deferred |
| 内存镜像 | 无 | 无 | profile/symbol、process/network/module/malfind 等 | Volatility Tool Pack | deferred |
| Zeek / Suricata 派生日志 | 无正式 Tool | 现有日志 analyzer 可导入部分派生文本 | engine provisioning、rule/version、resource、artifact schema 未冻结 | optional Network Detection Pack | deferred |

## 4. 分层交付决定

### 4.1 Core built-in

第一版常用能力应在目标机无预装第三方工具时可用：

1. 现有 stdlib-only `pcap_analyze`；
2. TShark-backed DNS/TLS/HTTP/flow 协议分析；
3. native EVTX conversion + structured event analysis；
4. 基础 PE/file sample 静态元数据与Windows embedded Authenticode离线验证；
5. Windows process/service/network/persistence structured collectors；
6. safe archive inventory；
7. Windows内置基础OCR；高精度Tesseract/PaddleOCR保留为optional Pack；
8. fixed `python-registry` primary Hive exact-key分析；transaction-log recovery保留为后续扩展；
9. YARA-X scan的typed Tool、Ruleset Pack schema、readiness和no-verdict语义；Engine和
   ruleset作为独立optional Pack显式准备，不进入首次source-only payload。

“Core built-in”指 TraceUSB 的产品路径、schema、readiness 和 offline pack contract
开箱可发现。首次 GitHub source-only 发布不携带第三方 Windows binary；用户或构建机
仍须通过受控 preparation 流程组装对应 binary pack。

### 4.2 Optional preloaded Tool Packs

适合预装到移动 SSD、断网可用，但不应让主体 Runtime 永久背负体积和复杂度：

* Volatility；
* Zeek / Suricata；
* fixed YARA-X v1.19.0 Engine Pack与单独审计的Ruleset Pack；更重的sample tooling；
* cross-platform EVTX parser与Registry transaction-log / alternative parser扩展；
* Disk image filesystem / timeline / carving。

每个 Pack 都必须独立固定：

* version、来源、download hash、签名和许可证；
* exact file manifest / SHA256；
* executable 与参数 allowlist；
* offline readiness；
* timeout、memory、output 和 temporary-file bounds；
* schema、Coverage、limitations、Audit/replay；
* source-only 与 public binary 的独立发布边界。

### 4.3 不接受的伪实现

以下做法不能登记为 Tool 能力：

* 让 MiniMax 猜测二进制内容；
* 把前端按钮宏包装成 Agent Tool；
* 让模型提交 executable path、任意 CLI args、Wireshark display filter 或 script；
* 发现系统 `PATH` 中有同名程序就静默使用；
* parser 失败、超时或输出截断后返回 completed 0-hit；
* 只保存自然语言结论而不保留 Evidence / Coverage / engine provenance；
* 把 IOC match、heuristic 或 protocol observation 自动写成 confirmed incident fact。

## 5. 已完成切片与下一候选选择

`pcap_protocol_analyze`已经按
[55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md](55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md)
交付。它没有修改`traceusb.pcap_analysis.v1`；Pack缺失时明确blocked，stdlib header
analyzer仍可单独工作。

`windows_host_collect`已经按
[56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md](56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md)
交付。它不替换任意`windows_command_execute`或Quick Triage；v1只固定采集process、
TCP connection和service，不包含远程执行、凭据、状态变更、全量Persistence、文件遍历、
Registry hive或内存镜像。

`safe_archive_inventory`已经按
[57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md](57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md)交付并形成
exact第37个Tool，又按
[110_SAFE_ARCHIVE_LOCAL_HEADER_CONSISTENCY_V2.md](110_SAFE_ARCHIVE_LOCAL_HEADER_CONSISTENCY_V2.md)
升级为bounded central-directory、local-header与layout consistency v2。它不提取/执行成员、不读取payload、
不验证payload CRC/data descriptor/extra-field content，不破解密码、递归解压、调用YARA/沙箱/云端reputation
或自动把成员导入新Evidence；上述边界继续保持。

公开研究已按
[58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md](58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md)
完成公开DFIR/forensics Agent与成熟CLI工具定向研究。研究重点为：

1. 它解决的是TraceUSB当前Matrix中的真实Evidence/调查缺口，而不是重复现有能力；
2. 能否以server-owned参数、bounded output、Coverage、Evidence ID和durable replay
   暴露，而不是让MiniMax提交任意CLI或脚本；
3. 是否能在Windows 10/11、移动SSD、断网与source-only发布边界内交付；
4. 第三方依赖是否能通过版本、来源、hash、license、size、resource和offline Gate；
5. 是否能用synthetic fixture或本机只读采集形成source/package/portable证据。

研究结论：

1. 不采用缺少Evidence ID、Coverage、durable replay和Case isolation的通用
   “DFIR Agent wrapper”；
2. OpenClaw只作为session lane、lifecycle、Tool/Skill/Plugin、sandbox和approval
   分层参考，不替换existing Codex-derived Runtime；
3. Velociraptor只借鉴versioned Artifact、OS precondition和compositional Pack模式，
   不把AGPL VQL Runtime嵌入core；
4. Hayabusa/Chainsaw、python-registry、Tesseract/PaddleOCR、YARA-X、Volatility、
   Zeek/Suricata按许可证、体积和运行边界分别进入optional/heavy Pack；其中
   python-registry与bounded YARA-X v1已完成，其他能力继续保持future；
5. KapeFiles的MIT只覆盖Targets/Modules仓库，不能误写为KAPE engine开源许可。

`windows_persistence_collect`已经按
[59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md](59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md)
交付并形成exact第38个Tool。它使用Windows内置PowerShell 5.1/CIM/Registry执行
server-owned、fixed read-only Scheduled Tasks、Startup Commands、Run/RunOnce和WMI
permanent event subscription采集；不引入第三方binary、网络或目标机预安装前提。
Windows 11本机、source/package/portable、exact Registry、replay/recovery、双语UI与
no-fact Gate已闭合；Windows 10 Guest对新Tool的实际采集仍是显式pending，不得由
PowerShell 5.1 parser tests或既有Host Tool的Windows 10结果替代。

`windows_authenticode_analyze`已经按
[60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md](60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md)
交付并形成exact第39个Tool。它只消费current-Case
`file_sample`，使用Windows内置PowerShell 5.1与WinVerifyTrust执行cache-only primary
embedded-signature验证；不执行样本、不使用第三方binary、不查询reputation。source
与packaged signed/unsigned/mutated native probe、backend full、existing packaged
regressions、Agent Runtime、portable full smoke、strict manifest和双语双视口
Browser QA均通过；Windows 10 Guest与真实客户样本继续pending。

`image_ocr_analyze`已经按
[61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md](61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md)
实现并形成exact第40个Tool。它只消费current-Case PNG/JPEG `image_file`，使用Windows
内置OCR返回bounded文本、region、Coverage和OCR-derived candidate，不联网、不返回
raw image或host path，也不写领域状态。Windows 11 source/package synthetic Gate、
backend full、13个既有packaged Runtime probes、Investigation Handoff、Agent Runtime、
portable full smoke、strict manifest和双语双视口Browser QA均通过；Browser QA发现并
修复`decode_failed`错误提示误导问题。Windows 10 Guest实际OCR与真实客户截图继续
pending。

`registry_hive_analyze`已经按
[62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md](62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md)
实现并形成exact第41个Tool。它只消费current-Case primary `registry_hive`与1–8个
exact logical key path，使用fixed Apache-2.0 `python-registry` source Pack，不挂载或
写Registry、不应用transaction logs、不返回raw Hive/raw binary/host path，也不写领域
状态。Windows 11 source/package actual-engine、Evidence/Pack/helper integrity、
resource/replay/no-fact、既有packaged regressions、Agent Runtime/IOC Golden、final
clean source-only portable full smoke、strict`5034/0/0/0`和双语双视口多状态Browser
QA已通过；Windows 10 Guest与真实客户Hive继续pending。

`yara_x_scan`已经按
[63_RUNTIME_YARA_X_SCAN_TOOL_V1.md](63_RUNTIME_YARA_X_SCAN_TOOL_V1.md)
实现并形成exact第42个Tool。它只消费distinct current-Case `file_sample`与
`yara_ruleset` Evidence，使用固定YARA-X v1.19.0、server-owned CLI和bounded
Job/resource/output profile；Ruleset Pack冻结manifest/license/hash、operator
provenance、include/module policy与总matching/string-anchor上限。source与clean
embedded package actual-engine hit/no-hit、durable replay、双Evidence/Pack/helper
integrity、tamper/wrong-source、invalid/compiler/missing-Pack、secret/raw/path/no-fact
和cleanup Gate已通过。首次source-only发布和最终clean portable不携带`yr.exe`或
第三方ruleset；match/no-match不是malware verdict。Windows 10 Guest、真实客户样本/
Ruleset、physical cross-host、code signing和public binary继续pending。

下一候选不在本切片中伪装为已交付。任何新的第三方binary、ruleset或heavy Pack继续
先过provenance/license/size/offline/resource Gate，并保持Evidence ID、Coverage、
durable replay和no-fact边界。

## 6. 公开研究到实现的映射

| 公开模式 | TraceUSB采用方式 | 明确不采用 |
|---|---|---|
| Codex CLI typed Agent loop | 继续使用pinned Apache-2.0 sidecar与TraceUSB single writer | 不追逐upstream主分支，不开放native host shell |
| OpenClaw session lane/lifecycle/sandbox | 借鉴serial lane、terminal lifecycle、fail-fast readiness与policy分层 | 不引入通用Gateway、channel或host-wide Tool authority |
| Velociraptor Artifact Pack | versioned fixed collectors、per-section precondition/Coverage、组合Tool | 不嵌入AGPL VQL Runtime或自动下载binary |
| KAPE Targets/Modules | 后续Tool Pack采用data-driven manifest | 不把KapeFiles许可扩展解释到KAPE engine |
| python-registry / RegRipper | 已采用fixed python-registry source Pack分析primary Hive，保留transaction-log gap | 不嵌入RegRipper，不在live collector中引入离线hive依赖 |
| Tesseract / PaddleOCR | 基础OCR与高精度OCR分层 | 不允许模型直接猜测图片内容 |
| YARA-X | 已采用fixed v1.19.0 Engine Pack、strict Ruleset Pack Evidence与bounded sample scan | 不内置第三方规则，不允许任意CLI/include/inline rule；rule match/no-match不自动成为malware verdict |
| Volatility / Zeek / Suricata | heavy optional Pack | 不进入当前core或首次source-only binary payload |

## 7. 验收

1. Matrix 每一行都能定位到现有实现/测试或明确标记“无”。
2. 不把 planned / optional / external capability 写成 implemented。
3. Core 与 heavy pack 的划分符合便携、离线、Windows 10/11 和 source-only 边界。
4. 已交付PCAP Tool保留Evidence Gate、Coverage、0-hit truthfulness、no-fact和replay。
5. Windows Host v1的fixed collectors、Command/Evidence/Audit authority、
   partial failure、5A分类与Windows 10/11 portable Gate已有真实证据。
6. 任何第三方 binary 集成前先完成provenance/license/size/offline/resource Gate。
7. Safe Archive Inventory登记Tool前必须冻结no-extraction、ZIP Slip/zip-bomb、
   duplicate/Unicode/nested/encryption、Coverage/resource/replay与no-fact边界。
8. 第38个Tool已完成独立spec、fixed PowerShell 5.1 parser、WMI schema、Command/
   Evidence/Audit、partial/unknown/replay、双语UI与source/package/portable Gate；
   Windows 10 Guest实际采集继续保持pending并在所有状态文档显式揭示。
9. 第39个Tool必须证明固定WinVerifyTrust profile、cache-only/no-revocation/no-catalog、
   signed/unsigned/mutated结果、Evidence前后完整性、replay、no-raw/no-path/no-fact、
   双语UI和source/package Gate；`valid`不得写成安全或发布者批准结论。
10. 第40个Tool必须证明PNG/JPEG和Windows Media OCR固定profile、Evidence前后完整性、
    line/word region与bounded text、OCR-derived candidate、replay、no-raw/no-path/
    no-fact、双语UI和source/package Gate；0 text或0 candidate不得写成原图absence。
11. 第41个Tool必须证明fixed python-registry source Pack、primary Hive Evidence与
    Pack/helper前后完整性、exact key/value/binary hash、dirty/no-LOG语义、Job/resource、
    replay、no-raw/no-path/no-fact、双语UI和source/package Gate；Run key、missing key、
    candidate或parser success不得写成恶意性、感染、persistence或归因结论。
12. 第42个Tool必须证明fixed YARA-X Engine Pack、strict Ruleset Pack、sample/ruleset
    双Evidence与Engine/helper前后完整性、server-owned CLI、Job/resource/output、
    hit/no-hit、replay、no-raw/no-path/no-fact、双语UI和source/package Gate；match、
    no-match、compiler success或0 hit不得写成恶意性、感染、安全性或归因结论。
