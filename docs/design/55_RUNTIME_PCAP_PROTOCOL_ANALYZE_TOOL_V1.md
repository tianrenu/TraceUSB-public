# 55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md：Runtime PCAP Protocol Analyze Tool v1

## 1. 决策

在保留现有 stdlib-only `pcap_analyze v1` 的前提下，TraceUSB 增加独立的 read-only
Runtime Tool：

```text
pcap_protocol_analyze
```

它使用固定版本、固定文件清单的 Windows portable TShark Tool Pack，对一个
current-Case `packet_capture` Evidence 做 bounded protocol dissection，并向 MiniMax
返回 DNS、TLS、HTTP、ARP、ICMP、TCP/UDP flow、protocol count、IOC hint match 和
Coverage 的结构化投影。

本文是 implementation Gate。只有本文、Tool Pack contract、重大依赖 post-hoc review
和 focused feasibility 全部冻结后，canonical Runtime Registry 才能从 exact 34 增加到
exact 35。设计文档落地本身不改变 Registry。

## 2. 与现有 `pcap_analyze` 的关系

`pcap_analyze` 继续提供：

* stdlib-only、无第三方 runtime；
* classic PCAP / PCAPNG container validation；
* L2/L3/L4 header、IP/CIDR/port/protocol filter；
* 最多 250,000 packet 的 deterministic header Coverage；
* unsupported/truncated/fragment limitation 和 0-hit truthfulness。

`pcap_protocol_analyze` 只补充：

* payload-aware protocol dissection；
* TCP reassembly 上下文内可见的 DNS/TLS/HTTP fields；
* bounded flow/protocol/ARP/ICMP summary；
* page-by-page continuation。

新 Tool 不替换、回退或修改 `traceusb.pcap_analysis.v1`。Tool Pack 缺失时不得静默调用
任意 `PATH` 中的 TShark，也不得把 header analyzer 的 0-hit 伪装成 protocol analysis。

## 3. Tool Manifest

```text
name: pcap_protocol_analyze
version: 1.0.0
category: read
side_effects:
  writes_case_db: false
  writes_files: false
  writes_audit: false
  calls_llm: false
  executes_command: true
```

说明：

* TShark 是 server-owned parser subprocess，不是 model-authored Windows Command；
  但它确实启动 external executable，因此 `executes_command=true` 必须如实记录；
* Runtime 仍持久化 Run / Step / ToolCall / ToolOutcome；
* handler 不创建领域 Evidence、Artifact、Audit、Graph、Task、Command、Claim 或 Report；
* `writes_files=false` 只表示不写 durable Case/Artifact 文件；每次调用创建并最终清理的
  server-owned empty temp/config directory属于 ephemeral runtime scratch，不是调查产物；
* completed replay 返回 exact original ToolOutcome，不再次执行 TShark；
* 第一次执行被 timeout/cancel/kill 后不得伪装为 completed。

## 4. Input

```text
PcapProtocolAnalyzeInput
  evidence_id: 1..256 chars
  packet_start: integer = 1
  ip_hints: 0..16 unique canonical IPv4/IPv6
  domain_hints: 0..16 unique canonical ASCII/IDNA domains
  port_hints: 0..16 unique integers, 0..65535
```

固定约束：

1. 只接受一个 current-Case canonical `packet_capture` Evidence。
2. 模型不能提交 `case_id`、path、executable、Tool Pack directory、CLI argument、
   TShark field、display/read filter、preference、profile、timeout、memory、byte limit、
   page size、Artifact 或 Audit identity。
3. `packet_start` 只允许：

```text
1 + n * 20,000
```

且范围为 `1..240001`。Tool 返回 server-owned `next_packet_start`；模型不应自行猜页码。
4. `ip_hints` 必须与 `ipaddress.ip_address()` 的 canonical string 完全一致；
   IPv4-mapped IPv6 不与 IPv4 hint 跨版本等价。
5. `domain_hints` 去除一个 trailing dot 后必须是 canonical lower-case ASCII/IDNA，
   总长不超过 253，每个 label 1–63；不接受 URL、port 或 wildcard。
6. hints 只做投影后的 exact match / count，不改变 TShark Coverage，不转化为
   reputation、恶意性、感染或 attribution。

## 5. Evidence Gate

执行 TShark 前必须：

1. 由服务端绑定 current Case；
2. 通过 existing `EvidenceGate`；
3. 验证 source type exact `packet_capture`；
4. 从 Evidence metadata 重新解析 canonical portable path；
5. 拒绝 absolute/drive-relative/root-relative/UNC escape 和 reparse alias；
6. 重新计算 size / SHA256，与 Evidence authority 完全一致；
7. 打开前后再次核对 identity，避免 verify/open race；
8. 把唯一 Evidence ID放入 ToolOutcome `evidence_refs`。

模型和 TShark stdout/stderr 都不能覆盖 Evidence identity。

## 6. TShark Tool Pack

### 6.1 固定版本

```text
engine: Wireshark TShark
version: 4.6.7
platform: windows-x64
runtime directory:
  TRACEUSB_HOME/tools/wireshark-tshark-4.6.7/
```

官方 normal installer：

```text
filename: Wireshark-4.6.7-x64.exe
bytes: 97612640
sha256: e67cfc2b4462cce93aecb67972d5079e85b8fe575fb18858f9260b6ec7b37258
Authenticode: Valid
Subject: Wireshark Foundation
Thumbprint: 28D232A9F192D40BA16E5BF94EDFDF2FF21B64EA
```

首版使用从该官方安装目录复制的 44-file minimal core closure：

```text
file_count: 44
total_bytes: 115217362
zip_probe_bytes: 32282574
```

它已经实测解析 DNS、HTTP 和 TLS SNI。802-file / 137,418,663-byte protocol-data
closure 不作为 v1 硬依赖；Diameter/RADIUS/SNMP 等扩展后续按独立 Pack 评估。

44-file closure 不得只由“删文件直到 fixture 能跑”得到。冻结依据必须同时包含：

1. `tshark.exe`、`libwireshark.dll` 及 local PE/DLL 的 normal + delay import传递闭包；
2. 未落入 Pack 的 import只能解析到固定 Windows system DLL；
3. `-n` 禁止 name resolution，因此 `manuf`、`services`、`hosts`、`enterprises` 等
   resolution data不属于 v1运行必需项；
4. 仅保留44-file Pack、隔离 config/plugin/extcap/PATH 时运行全部 locked protocol
   fixture，并证明每个 locked field的 expected population；
5. research阶段执行一次 file-open/handle trace，确认目标fixture未读取 Pack、Evidence
   和 owned runtime scratch之外的 Wireshark data/profile/plugin/keylog文件。

### 6.2 Lock 与 verifier

Git tracked source 只保存：

* `packaging/toolpacks/wireshark-tshark-4.6.7.lock.json`；
* exact relative file list、每文件 size/SHA256、aggregate bytes 和 manifest SHA256；
* upstream URL、installer hash、签名 identity、version、license 和 provenance；
* GPL license text reference和对应 upstream source/corresponding-source 获取入口；
* preparation / verification scripts；
* 本设计和第三方边界说明。

Git 不保存 TShark executable 或 DLL。

每次 readiness 和首次实际执行前，verifier 必须：

1. canonical resolve 到当前 `TRACEUSB_HOME/tools/...`；
2. 拒绝 directory/file reparse point、symlink、junction 和路径 escape；
3. 比较 exact file set，missing/mismatch/unexpected 任一非零即失败；
4. 校验每个文件 size/SHA256 和 aggregate manifest digest；
5. 校验 `tshark.exe` 自身 hash 后才允许执行；
6. 不使用 registry、系统安装目录或任意 `PATH` fallback；
7. cache 只能以 directory identity、mtime/size snapshot 和 manifest digest 为键；
   Evidence 执行前仍须 fail closed 复核关键 identity。

`prepare_tshark_toolpack.ps1` 只接受显式 `-SourceDirectory` 和 `-TraceUsbHome`：

* source 必须是已安装/已解压的官方 4.6.7 x64 目录；
* 复制前先验证 exact locked source files；
* destination 不存在才创建，不覆盖既有 Pack；
* staging 复制、完整验证后原子 rename；
* 失败清理自己的 staging，不修改系统 Wireshark，不写 PATH/registry；
* 不自动运行 normal installer 或 PortableApps installer。

## 7. License / 发布边界

Wireshark/TShark 及其 pack 文件按 GPLv2 / GPLv2-or-later 提供。TraceUSB 采用以下边界：

1. TraceUSB 只通过独立 OS process 启动 `tshark.exe`，解析 stdout；
2. TraceUSB 自身不 import、link 或直接加载 `libwireshark.dll` 等 DLL；
3. TShark 内部加载其自带 DLL 不改变 TraceUSB 与 TShark 的 process boundary；
4. 首次 GitHub 发布保持 source-only，不提交或发布 Tool Pack binary；
5. 本地开发/构建机可从用户明确提供的官方目录组装 Pack；
6. 未来若 TraceUSB 直接分发 Pack，必须另过 GPL corresponding-source / license text /
   notice / provenance / binary-readiness / code-signing Gate；
7. 本文不是法律意见，不宣称 Apache-2.0 automatically relicenses GPL files。

## 8. 固定进程调用

服务端构造 argv list，不经 shell：

```text
tshark.exe
  -2
  -n
  -r <server-bound canonical Evidence path>
  -c <server-calculated absolute packet endpoint>
  -Y "frame.number >= <validated packet_start>"
  -o tcp.desegment_tcp_streams:TRUE
  -o tcp.reassemble_out_of_order:FALSE
  -o http.desegment_body:TRUE
  -o http.dechunk_body:TRUE
  -o tls.desegment_ssl_records:TRUE
  -o tls.desegment_ssl_application_data:TRUE
  -T ek
  <exact locked -e fields>
```

不传 `-i`、`-w`、`-R`、`-z`、`-X`、`-C`、`-A`、`-K`、arbitrary `-o` 或任何
model-authored filter/field。

### 8.1 隔离环境

每次调用创建 server-owned empty temporary directories，并显式设置：

```text
WIRESHARK_CONFIG_DIR
WIRESHARK_PLUGIN_DIR
WIRESHARK_EXTCAP_DIR
TEMP
TMP
PATH=<Tool Pack directory only>
```

child environment 使用 allowlist，只保留 Windows 启动所需的 `SystemRoot` / `WINDIR`
等最小变量；必须移除：

* `MiniMax_API_KEY`；
* `TRACEUSB_MCP_*`；
* `SSLKEYLOGFILE`；
* inherited `WIRESHARK_*`；
* Codex/OpenAI/Anthropic/auth/session/proxy-specific secrets；
* `HOME`、`APPDATA`、`LOCALAPPDATA` 等用户 profile入口。

Pack exact file set不包含个人/global plugin、Lua script或 extcap executable。临时目录
必须在 controlled runtime temp root 下且无 reparse；调用结束后只清理 owned directory。
verifier必须硬拒绝任何 `.lua`、plugin/extcap executable、unexpected preference、GeoIP /
MaxMind配置或其他 unexpected file；不能依赖“通常不会被加载”的假设。

### 8.2 Process supervision

使用新建的 specialized bounded runner；不得把现有 `command_process.py` 的 unbounded
temporary-file capture或 `agent_runtime_process.py` 的 JSONL byte bound误写成 TShark
资源限制：

* Windows `CREATE_NEW_PROCESS_GROUP`；
* kill-on-close Job Object；
* Job Object同时设置 `JOB_OBJECT_LIMIT_PROCESS_MEMORY` 与
  `JOB_OBJECT_LIMIT_JOB_MEMORY`，hard commit ceiling均为 1 GiB；
* runner以 `GetProcessMemoryInfo.PrivateUsage` 监控主进程 private commit，达到
  960 MiB soft termination threshold时关闭 Job并标记 memory limit；
* cancellation/timeout 时 kill entire tree；
* wall-clock timeout：120 秒；
* stdout 总上限：64 MiB；
* stderr 总上限：256 KiB；
* 单 EK JSON line上限：1 MiB；
* stdout/stderr 并发 drain，禁止 pipe deadlock；
* raw stderr 不进入 ToolOutcome、日志、报告或模型上下文。

达到 timeout、memory、stdout、stderr 或 line bound 时必须终止进程并返回明确非完成状态；
不得把已经读到的局部 rows 写成 completed 0-hit。

`tshark_memory_limit_exceeded`只能在 soft threshold monitor触发、Job memory violation
可证明，或退出时的受控 peak commit证据达到阈值时使用；不能根据普通 non-zero exit
猜测是内存不足。其他 non-zero exit继续映射为 parser/engine failure。

## 9. Pagination 与 Coverage

固定：

```text
PAGE_SIZE = 20,000
MAX_PACKET_INDEX = 250,000
SENTINEL_PACKET_INDEX = 250,001
```

对每次调用：

```text
page_end = min(packet_start + PAGE_SIZE - 1, MAX_PACKET_INDEX)
read_endpoint = min(page_end + 1, SENTINEL_PACKET_INDEX)
```

TShark `-c` 使用 `read_endpoint`；server-owned `-Y` 只输出
`frame.number >= packet_start`。解析器最多消费 PAGE_SIZE 个正式 packet，并把第
PAGE_SIZE+1 个 packet仅作为 `has_more` sentinel。

冻结语义是：`-c`限制从文件读入/解析的 absolute packet count，`-Y`只过滤最终显示
输出；两者叠加后，page 2+仍可从capture开头建立conversation/reassembly state，同时
只把当前page和一个sentinel送入bounded EK parser。

返回：

```text
requested_packet_start
page_packet_start
page_packet_end
page_packet_count
page_size
has_more
next_packet_start
capture_eof_observed
scan_boundary_reached
coverage_complete_for_capture
```

语义：

* 有 sentinel 且 `page_end < MAX_PACKET_INDEX`：
  `has_more=true`，`next_packet_start=page_end+1`；
* 无 sentinel：
  `capture_eof_observed=true`，当前页到达 capture EOF；
* sentinel 是 frame 250001：
  `scan_boundary_reached=true`、`coverage_complete_for_capture=false`、
  `next_packet_start=null`；
* capture恰好250001 packets时，第250001帧既是真实末帧也是sentinel；v1会保守返回
  `scan_boundary_reached=true`而不是猜测已经到EOF。这是允许的 under-claim；
* `packet_start`超过实际capture末帧时，返回空page、`capture_eof_observed=true`和
  `page_start_beyond_last_packet=true`，不得脱离该语境显示成普通“0命中”；
* page 只证明其 packet/time Coverage，不证明 capture 外或历史上的 absence；
* reassembly 可能跨页或超出 read endpoint，必须返回
  `page_boundary_may_limit_reassembly=true`。

虽然 page 2+ 会由 TShark 从 capture 开头做 two-pass read，以保留 stream上下文，但
ToolOutcome 只投影当前 page；早期 packet 不得重复计入 page aggregates。

## 10. Locked EK fields

v1 exact fields：

```text
frame.number
frame.time_epoch
frame.len
frame.cap_len
frame.protocols
eth.src
eth.dst
ip.src
ip.dst
ipv6.src
ipv6.dst
arp.src.proto_ipv4
arp.src.hw_mac
arp.dst.proto_ipv4
arp.dst.hw_mac
tcp.srcport
tcp.dstport
tcp.stream
tcp.len
tcp.flags.syn
tcp.flags.ack
tcp.analysis.retransmission
tcp.analysis.fast_retransmission
tcp.analysis.spurious_retransmission
tcp.analysis.lost_segment
tcp.analysis.out_of_order
udp.srcport
udp.dstport
udp.stream
udp.length
icmp.type
icmp.code
icmpv6.type
icmpv6.code
dns.id
dns.flags.response
dns.qry.name
dns.qry.type
dns.flags.rcode
dns.a
dns.aaaa
dns.cname
tls.record.version
tls.handshake.type
tls.handshake.extensions_server_name
tls.handshake.version
tls.handshake.ciphersuite
http.request.method
http.host
http.request.uri
http.request.version
http.response.code
http.response.phrase
http.content_type
```

Build/preparation Gate 必须运行 `tshark -G fields`，要求每个 field exact one match；
不允许 silently drop missing field 或根据新版本自动更名。

EK parser要求严格 alternation：

```text
{"index": ...}
{"timestamp": ..., "layers": ...}
```

未知 top-level shape、奇数行、invalid JSON、missing/noncanonical `frame_number`、packet
倒序/重复或 field type超出 locked scalar/list contract都 fail closed。

TShark 4.6.7 EK field key固定把 `.` 映射为 `_`，例如
`dns.qry.name -> layers.dns_qry_name`；每个 requested field即使只有一个值也表示为
array。实现必须使用由locked field表生成的 exact dot-to-underscore map，并对每个field
覆盖 absent / single / multi value golden cases；禁止运行时模糊匹配或自动扁平化未知
shape。

## 11. Projection

`ToolOutcome.details.schema_version`：

```text
traceusb.pcap_protocol_analysis.v1
```

top-level 至少包含：

```text
content_type
schema_version
requested_evidence_id
consumed_evidence_id
source_tool_call_id
engine
tool_pack
coverage
protocol_counts
flow_summary
arp_observations
icmp_summary
dns_observations
tls_observations
http_observations
hint_matches
limitations
truncated_counts
advisory_only=true
confirmed_fact=false
malware_confirmed=false
incident_attribution=false
payload_inspected=true
raw_packet_returned=false
raw_stream_returned=false
file_extraction_performed=false
name_resolution_disabled=true
```

### 11.1 Bounded aggregates

* protocol counts：最多 32 个 protocol，按 packet count desc、name asc；
* TCP/UDP flow：最多 32 个，按 packet count desc、bytes desc、canonical key；
* ARP observation：最多 32 个 unique sender/target tuple；
* ICMP/ICMPv6 type/code：最多 32 个 aggregate；
* DNS：最多 32 个 observation；
* TLS：最多 32 个 observation；
* HTTP：最多 32 个 observation；
* hint matches：最多 32 个 observation；
* limitations：最多 32 个 code；
* 每个数组同时返回 `total / returned / truncated`；
* domain/host/SNI最多 253 chars，HTTP URI最多 512 chars，reason/content type最多
  256 chars；超长值必须标记 field truncation；
* DNS answer list、TLS version/cipher list等每 packet最多 16 values；
* 不返回 raw packet bytes、payload、完整 stream、完整 EK row、filesystem path、
  raw stderr、free-form exception、profile或用户环境。

Flow key使用 protocol + stream ID + canonical endpoint pair。缺少 stream ID时使用
canonical endpoint pair并标记 `stream_id_available=false`；同一 page内统计 packet、
captured bytes、payload bytes、first/last timestamp和 TCP analysis flags。

### 11.2 Hint matching

* IP hint exact匹配 src/dst、ARP protocol address、DNS A/AAAA；
* domain hint exact匹配 canonical DNS query/CNAME、TLS SNI、HTTP Host；
* HTTP Host先安全剥离合法 port再 canonicalize；
* port hint exact匹配 TCP/UDP src/dst；
* 同一 packet可命中多个 hint，但 observation去重键固定；
* `0 hint match`只表示当前 completed page projection内未观察到 exact hint。

## 12. Status / Error contract

| 条件 | Tool status | error_code |
|---|---|---|
| Tool Pack不存在/尚未准备 | `blocked` | `tool_pack_unavailable` |
| OS/architecture不支持 | `blocked` | `tool_pack_platform_unsupported` |
| Pack missing/mismatch/unexpected/reparse | `failed` | `tool_pack_integrity_failed` |
| Evidence Gate / source / tamper失败 | `failed` | `pcap_protocol_evidence_invalid` |
| TShark启动失败 | `failed` | `tshark_start_failed` |
| timeout | `timed_out` | `tshark_timeout` |
| Runtime cancellation | `cancelled` | `tshark_cancelled` |
| soft/hard commit memory上限 | `failed` | `tshark_memory_limit_exceeded` |
| stdout/stderr/line上限 | `failed` | `tshark_output_limit_exceeded` |
| invalid/truncated capture，exit 3/14等 | `failed` | `tshark_capture_parse_failed` |
| EK schema / field contract漂移 | `failed` | `tshark_output_invalid` |
| completed page，无 protocol observation | `completed` | empty |

错误结果只返回 controlled code、engine version、pack manifest digest、Evidence ID、
page request、captured stdout/stderr byte count、partial rows discarded 和
`confirmed_fact=false`。不得返回 raw stderr或绝对路径。

Tool Pack缺失是可恢复 blocker；UI/Agent建议到 Settings查看 readiness或运行明确的本地
preparation流程。integrity mismatch不得建议“忽略并继续”。

## 13. Readiness / UI

Settings readiness增加：

```text
component: tshark_protocol_analysis
status: ready | missing | invalid | unsupported
engine_version
expected_version
pack_manifest_sha256
file_count
total_bytes
reason_code
```

UI要求：

* `zh-CN` 默认、完整 `en-US`；
* 不显示系统绝对路径、raw hash mismatch file list或异常堆栈；
* 明确区分“Header PCAP analysis 可用”和“Deep protocol analysis Pack缺失”；
* 缺失时提供本地 preparation说明，不从客户目标机静默联网下载；
* AI Console Tool result显示 Coverage、has more、next page、limitations和
  `advisory / not confirmed`；
* 不能把 “0 DNS/TLS/HTTP observation”显示成“未发现恶意流量”。

## 14. Feasibility Evidence

2026-07-29 本机已完成以下 research evidence：

1. TShark 4.6.7 `-T fields`、`-T json`、`-T ek`成功解析 synthetic DNS、HTTP、
   TLS ClientHello SNI；
2. explicit `-e` + EK产生可流式读取的 NDJSON；
3. locked base fields经 `-G fields` exact one match；
4. truncated capture exit 14，random/invalid capture exit 3；
5. stderr可包含绝对路径，因此必须只映射 controlled error；
6. Windows 10 Pro 10.0.19045 VMware、无 Npcap service/DLL：
   version exit 0、parse exit 0、DNS query/answer、HTTP、TLS SNI全部成功；
7. 44-file pack在 Guest 为 115,217,362 bytes，offline read不需要 Npcap；
8. 50,001 packet / 6,175,112-byte fixture：
   EK约14,939,346 bytes，约2.45–3.04秒，peak working set约117,907,456 bytes；
   `-2`约2.42秒、peak约124,563,456 bytes；
9. `packet_start=20001`、server-owned `-Y frame.number >= 20001`、`-c 40001`
   实测输出 exact 20,001 documents，可实现 20,000正式packet + N+1 sentinel。
10. 250,000-packet / 25,500,024-byte、125,000个两包TCP incomplete-TLS flow stress
    fixture的末页实测：exit 0、约5.25秒、peak private commit `812855296 bytes`、
    peak working set `811159552 bytes`、当前页10,000 documents。该结果证明原定
    768 MiB上限会误杀合法bounded stress run，因此最终改为960 MiB soft /
    1 GiB hard commit boundary；120秒timeout保留。

研究目录位于 ignored
`build/tool-research/wireshark-4.6.7/`，不是 release artifact。Windows 10结果：

```text
build/tool-research/wireshark-4.6.7/win10-tshark-result.json
```

VM已恢复 `clean-win10-22h2-tools` snapshot并停止；该证据是 virtual-host /
cross-OS-instance，不是不同物理主机验证。

## 15. Implementation / Test Gate

### 15.1 Tool Pack

1. lock schema、manifest hash、44 exact files和aggregate bytes；
2. missing/mismatch/unexpected/reparse/duplicate/case-insensitive collision；
3. wrong version/source directory/destination exists/staging cleanup；
4. signer/hash provenance helper只用于 preparation，不替代 runtime hash verifier；
5. source tree和source-only package不含 `.exe` / `.dll` Tool Pack binary。

### 15.2 Runner

1. argv list exact、no shell、no model fields/filter/path；
2. environment allowlist、profile/plugin/extcap/SSLKEYLOGFILE隔离；
3. stdout/stderr concurrent drain；
4. timeout/cancel/memory/output/line limit kill tree；
5. 对25万包reassembly/flow stress末页验证时间与private commit；低阈值fault
   injection证明soft/hard memory limit会kill Job且partial rows discarded；
6. exit 0/3/14、partial output discard、raw stderr/path absence；
7. Windows Job Object实测 synthetic child cleanup；
8. no Npcap offline Windows 10 regression。

### 15.3 Parser / Projection

1. DNS query/response/A/AAAA/CNAME；
2. HTTP request/response、URI truncation；
3. TLS SNI/version/ciphersuite；
4. TCP/UDP flow、retransmission flag、ARP、ICMP；
5. IPv4/IPv6/domain/port hint exact match；
6. EK malformed/odd-line/type/cardinality/field-length negative cases；
7. array/top-N/truncated count deterministic；
8. page 1/middle/final/exact boundary/250001 sentinel；
9. 250000、250001、page-start-beyond-EOF、empty和ARP-only capture；
10. 跨页PDU只在reassembly完成页出现且不重复；
11. 0 observation、page/reassembly limitation和no-historical-absence。

### 15.4 Runtime / Release

1. wrong source/cross-Case/tamper/reparse/secret input pre-persistence fail closed；
2. blocked/failed/timed_out/cancelled/completed exact status；
3. completed replay不重跑 engine；
4. Registry/manifest/protocol/docs exact 35 alignment；
5. Settings readiness双语和Console result语义；
6. focused、backend full、UI-state、frontend build、docs governance、compileall、
   PowerShell parser、secret/binary scan、`git diff --check`；
7. clean source/package probe、embedded portable build、Agent Runtime smoke、
   portable full smoke、strict manifest；
8. Windows 10无Npcap packaged regression；
9. 所有测试 fixture运行时生成，Git不跟踪 PCAP/PCAPNG客户或二进制样本。

## 16. Post-hoc Review 与 Codex 最终判断

2026-07-29 在 Codex 先完成本方案后，按用户规则执行了一次且仅一次 Claude Code重大
依赖 post-hoc review。审查 verdict 为 `accept-with-required-fixes`，没有建议替换
TShark或改用802-file/full pack。

Codex核对本地代码和实测后作出以下判断：

### 接受

1. `executes_command`改为true；external parser process必须如实出现在SideEffects。
2. 原768 MiB working-set说法不受现有Job Object强制，且stress probe已实际达到
   `812855296-byte` private commit；改为specialized runner、960 MiB soft /
   1 GiB hard commit和Job tree kill。
3. stdout/stderr/line limit必须由新bounded concurrent drain实现，不能复用
   `command_process.py`的unbounded temp capture。
4. 44-file closure增加PE import、`-n` data rationale、locked-field population和
   file-open trace证据。
5. EK dot-to-underscore + array contract、250001保守边界、beyond-EOF语义、Lua/GeoIP
   hard reject、license/source provenance全部补入设计。
6. ARP/ICMP/TCP expert fields保留；它们对L2主机映射和异常外联场景有直接价值，且
   version/hash/field schema已固定。

### 修正后接受

1. 审查建议“memory limit导致allocation failure/Job kill”统一映射memory error。
   Codex补充：普通non-zero exit不能证明内存超限；只有soft monitor、可证明的Job
   violation或threshold peak evidence才使用`memory_limit_exceeded`。
2. 审查把250001 exact capture称为完整覆盖但保守under-claim。Codex保持该保守语义，
   不增加额外无界EOF探测；UI必须明确这是scan boundary而不是解析失败。

### 暂缓

1. 若implementation probe发现1 GiB/120s仍不足，可先只交付verifier/runner/readiness
   而不开放第35个Tool。当前25万包stress已在约5.25秒/813MB内完成，因此该fallback
   暂不触发。

### 不采纳

无需要推翻baseline的审查意见。GPL部分仍保持“非法律意见 + future binary独立Gate”
的保守表述，不把审查文本升级为法律结论。

## 17. 非目标

* live capture、Npcap安装或接口枚举；
* arbitrary Wireshark display/read filter；
* raw packet / raw stream返回模型；
* TLS key / SSLKEYLOGFILE / credential读取或解密；
* file carving / object export；
* IDS signature、reputation、malware verdict或自动 attribution；
* Zeek / Suricata parity；
* 修改旧 `pcap_analyze v1`；
* 真实客户 PCAP、physical cross-host、code signing或public binary完成声明；
* 默认脱敏、external `cases_root`、archive encryption或新的审批 Gate。

## 18. Completion Evidence（2026-07-29）

本设计对应的第35个Runtime Tool已经完成local/source/packaged synthetic与
Windows 10 virtual-host Gate。最终验证结果：

```text
canonical Runtime Registry = exact 35
single-Turn domain step budget = 10
backend full = 1803 passed / 3 skipped / 1 warning
frontend UI-state = 131 passed
frontend production build = pass
bundle = 8 chunks / max 479309 bytes < 500000
source-only portable full smoke = pass
prepared Pack = 44 files / 115217362 bytes
PE closure = 37 / 37 reachable
Windows system dependencies = 31
locked EK fields = 54
existing packaged Runtime probes = 8 / 8 pass
final strict manifest = 5005 / 0 missing / 0 mismatch / 0 unexpected
```

三个backend skip是显式opt-in的Pack/boundary/stress Gate，已在本切片单独执行并通过；
唯一warning是既有Starlette/httpx deprecation。actual-engine packaged probe证明：

* engine exactly once与completed replay不重跑；
* DNS、TLS SNI、HTTP、flow、ARP、ICMP和exact hints投影；
* 20,000-packet pagination、250,000/250,001保守边界和Coverage；
* timeout/cancel/memory/output/parser失败丢弃partial rows，不返回completed 0-hit；
* Pack missing为`blocked/tool_pack_unavailable`，tamper为fail closed；
* ToolOutcome无raw packet/stream、absolute path、raw stderr或confirmed fact；
* scratch、Case与进程树清理完成。

Windows 10 Pro `10.0.19045` VMware Guest在Npcap service和DLL均不存在时，TShark version、
PCAP parse、DNS query/answer、HTTP与TLS SNI均通过。VM随后恢复
`clean-win10-22h2-tools` snapshot并停止。该证据只允许声明
`virtual-host / cross-OS-instance verified`，不允许声明不同物理主机验证完成。

最终第二次clean build已经移除prepared Pack；`dist/TraceUSB-portable`不包含TShark
`.exe` / `.dll`、`auth.json`或`.pyc`，只保留`cases/.keep`和
`config/local.env.example`作为对应空目录占位。真实客户PCAP、physical cross-host、
public Pack binary、code signing和法律许可意见仍未验证。

主要日志：

```text
logs/portable-smoke-pcap-protocol-final-20260729.txt
logs/pcap-protocol-runtime-packaged-final-20260729.txt
logs/architecture_spikes/agent-runtime-pcap-final-20260729.txt
build/tool-research/wireshark-4.6.7/win10-tshark-result.json
```
