# 34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md：Runtime PCAP Analyze Tool v1

## 1. 目标

为 TraceUSB 增加第一个真实、确定性、Evidence-scoped 的 packet capture
分析能力，使 Agent 可以回答以下受 Coverage 约束的问题：

* 指定 IP 地址或 CIDR 是否出现在 capture 中；
* 指定 source / destination / any port 是否被观察到；
* 指定 protocol 与 endpoint 条件的组合是否命中；
* capture 实际覆盖了什么时间窗；
* 为什么短窗口 0-hit 不能证明历史通信从未发生。

本切片新增 raw Evidence source type `packet_capture` 和 read-only Runtime Tool
`pcap_analyze`，把正式 Runtime exact domain-tool boundary 从 20 增加到 21；
单 Turn 10-step budget 不变。

## 2. 产品与 Authority 边界

1. `pcap_analyze` 是 `ToolCategory.READ`，`SideEffects()` 全 false。
2. Runtime 绑定 current Case；模型不能提交 `case_id`、文件路径、commit、
   parser resource limits、Evidence metadata、Graph identity 或 Artifact identity。
3. 所有请求 Evidence 在打开前必须通过 current Case Evidence Gate，并且必须是
   canonical raw `packet_capture` Evidence。
4. Tool 只分析显式请求的 1–4 个 Evidence，不扫描全 Case。
5. 不写 Graph、Task、Audit、Evidence、Command、Claim、derived artifact 或报告，
   不调用 LLM，不执行命令。
6. Durable ToolCall 保存 exact input / outcome / replay authority；具体结论仍须通过
   `claim_propose`，并保留 capture Coverage 与 parser limitations。
7. v1 不新增 HTTP / UI commit workflow。AI Console 通过 staged attachment 的
   closed source-type allowlist 导入，再由 Runtime Tool 分析。

## 3. Container 支持

### 3.1 Classic PCAP

支持：

* little / big endian；
* microsecond / nanosecond timestamp；
* version、snaplen、record length 和 EOF/truncation validation。

### 3.2 PCAPNG

支持：

* Section Header Block，section-local endian；
* Interface Description Block；
* Enhanced Packet Block；
* Simple Packet Block。

每个 section 重置 interface table；支持多个 section、混合端序和多个 interface。
Interface options 只消费 bounded `if_tsresol` 与 `if_tsoffset`：

* decimal exponent 上限 18；
* binary exponent 上限 63；
* 超界 timestamp resolution 产生 limitation，不静默生成错误时间。

SPB 使用当前 section 的 interface 0、没有 timestamp。缺失 interface 0、坏
block trailer、非法 captured/original length、非 4-byte aligned block、
truncated block 或非法 interface ID 均 fail closed 或形成明确 partial Coverage，
不得猜测。

所有 block / record loop 必须单调前进。除 packet-record limit 外，另设 total
block limit；claimed length 在任何分配前先通过 remaining bytes 和 16 MiB
上限校验，避免 non-packet block flood、zero-progress loop 和巨量预分配。

## 4. Packet decoding

Link type：

* Ethernet，最多两个 VLAN tag；
* RAW IP；
* DLT IPv4 / IPv6；
* Linux cooked v1 / v2；
* NULL / LOOP。

Network / transport：

* IPv4 / IPv6；
* TCP / UDP / ICMP / ICMPv6；
* IPv6 extension traversal 最多 8 个 header / 2 KiB；
* 不做 IPv4 / IPv6 fragment reassembly；
* first fragment（offset=0）可在 header 完整时读取 port；
* non-first fragment 保留 endpoint/protocol，port 必须为 `null`；
* ESP、未知 link type、未知 network/transport 或 malformed header 只形成 bounded
  limitation / counter，不伪造字段。

不实现 payload extraction、stream reassembly、DNS/TLS/HTTP dissector、file
carving、capture repair 或 packet mutation。实现不得把 raw packet bytes 或 payload
写入 model-visible outcome。

## 5. Input

```text
PcapAnalyzeInput
  evidence_ids: 1..4 unique Evidence IDs
  filters: 1..16 unique PcapFilterInput
```

每个 filter：

```text
filter_id: [A-Za-z0-9_.-]{1,64}
ip_address?: canonical IPv4 / IPv6
ip_network?: canonical IPv4 / IPv6 CIDR
ip_direction: any | source | destination
src_port?: 0..65535
dst_port?: 0..65535
any_port?: 0..65535
protocol?: tcp | udp | icmp | icmpv6
```

约束：

1. `ip_address` 与 `ip_network` 互斥。
2. 没有 IP selector 时，`ip_direction` 必须保持默认 `any`。
3. `any_port` 与 `src_port` / `dst_port` 互斥，避免歧义。
4. 至少存在一个真实 selector。
5. packet endpoint 与 filter 都转换成 `ipaddress` object 后比较；IPv4-mapped
   IPv6 仍是 IPv6，不与 IPv4 selector 跨版本等价。
6. 同一 filter 内不同 selector category 使用 AND；多个 filters 相互独立。
7. 缺少 transport header 的 fragment / truncated packet 不匹配 port selector。

## 6. Resource bounds

固定实现常量，不允许模型修改：

* 每次最多 4 个 Evidence；
* 每个 Evidence 最多扫描 250,000 个 packet records；
* 每个 PCAPNG Evidence 最多扫描 300,000 个 blocks；
* 单 record / block claimed length 最大 16 MiB；
* IPv6 extension header 最多 8 个、2 KiB；
* model-visible observation 总数最多 32，每个 filter 最多 8；
* interface、option、limitation 和 counter 均有固定上限；
* streaming 处理，不建立与 flow cardinality 成比例的内存表。

到达 packet / block bound 时返回 completed-but-truncated Coverage。不得使用
wall-clock cutoff 影响 deterministic first execution；性能在本机上限 probe 中记录，
但不使用脆弱的 CI 时间阈值宣称正确性。

## 7. Output

`ToolOutcome.details.schema_version`：

```text
traceusb.pcap_analysis.v1
```

输出包括：

* requested / consumed Evidence IDs；
* canonical filters；
* per-Evidence container、timestamp precision、interface/link type、packet/block
  counts、captured bytes、start/end timestamp、scan complete/truncated 和 limitations；
* per-filter exact scanned match count、returned count、truncation、first/last
  timestamp 和 bounded observations；
* observation 的 Evidence ID、packet index、timestamp、src/dst IP、protocol、
  src/dst port、captured/original length、link type 和 fragment 标记；
* `advisory_only=true`；
* `confirmed_fact=false`；
* `coverage_limited_to_requested_evidence=true`；
* `payload_not_inspected=true`；
* `no_match_is_not_historical_absence=true`；
* `source_tool_call_id`。

不输出 raw bytes、payload、filesystem path、free-form exception、Graph identity、
DB identity 或 unbounded packet rows。

Observation 的 Evidence ref 证明原始 capture 来源；它不单独证明 query IOC
恶意性。Top-level refs 是 Coverage authority，不是完整事件归因。

## 8. Import

`packet_capture` 加入所有 closed source-type allowlists，使本机 path import、
browser upload、Runtime staged single/batch import 都可复用现有 Evidence pipeline。

Import 只执行 bounded binary preview：

* 读取 magic，标记 `pcap | pcapng | unknown_binary` candidate；
* 保存 `binary=true`、bytes 和引导使用 `pcap_analyze` 的 message；
* 不运行 text IOC extraction；
* 不在 import 阶段完整解析 capture；
* extension 不是 container authority，Runtime parser 必须验证 magic 和结构。

## 9. 0-hit 语义

0-hit 只表示：

> 在成功解析的、显式请求的 capture Coverage 内未观察到该 filter。

以下任一情况必须同时显式展示：

* packet / block bound truncation；
* capture 尾部截断；
* 缺少 timestamp；
* unsupported link/network/transport；
* fragment 使 port 不可用；
* malformed packet/header。

不得把 0-hit 写成“主机安全”“恶意程序不存在”“历史上从未通信”或“事件已经
排除”。特别测试必须把“目标只位于 scan bound 之后”与
`scan_complete=false`、nonempty limitation 和
`no_match_is_not_historical_absence=true`绑定。

## 10. 验收

1. Synthetic bytes 运行时生成；Git 不跟踪 `.pcap` / `.pcapng` fixture。
2. Classic 四种 endian/precision、PCAPNG mixed-endian sections、multi-interface、
   EPB/SPB、unknown block 和 timestamp exact conversion 有测试。
3. `if_tsresol` decimal/binary、`if_tsoffset` 和 extreme exponent limitation 有
   精确 ISO timestamp 断言。
4. block/record zero-progress、bad trailer、oversize、truncated、invalid interface、
   total block bound 和 packet bound fail closed / partial semantics 有测试。
5. Ethernet/VLAN、RAW、SLL/SLL2、NULL/LOOP、IPv4/IPv6、TCP/UDP/ICMP、
   first/non-first fragment 和 bounded extension chain 有测试。
6. exact IP/CIDR/direction/source/destination/any port/protocol 与 combined AND
   semantics 有测试；noncanonical filter、ambiguous port combination 被拒绝。
7. Observation 裁剪顺序 deterministic；满 32 项的 durable outcome 可序列化。
8. Import binary preview 不做 binary IOC extraction；staged import 支持
   `packet_capture`。
9. Evidence tamper、wrong source、cross-Case 和 protected secret input 在持久化前
   fail closed。
10. Tool read-only、bounded projection、raw payload/path/exception absence和durable
    exact replay通过。
11. exact 21-tool manifest/protocol/docs、packaged Registry smoke和strict
    manifest/hash Gate通过。
12. focused、backend full、frontend UI-state/build、docs governance、`py_compile`、
    `git diff --check`、clean portable build/smoke和Open Source regression通过。

## 11. Claude 事后审查与 Codex 判断

Claude Code 常规 session 首次无 stdout/stderr 失败，随后 `SafeMode` 审查成功。

接受：

1. 增加 total block bound、单调推进和 claimed-length pre-allocation Gate。
2. 增加 scan-bound 后目标的 0-hit truthfulness exact test。
3. 增加 PCAPNG timestamp exact conversion与exponent bound。
4. 禁止 `any_port` 与 source/destination port 混用。
5. packet / filter 统一使用 `ipaddress` object；IPv4-mapped IPv6语义显式固定。
6. 明确 staged import、21-tool docs chain、SPB interface/length、first/non-first
   fragment、deterministic observation裁剪与mixed-endian section测试。
7. 维持 read-only ToolCall authority，不新增 derived artifact。

修正后接受：

1. Claude建议用“非规范 IPv6 filter命中”检查对象比较；本契约已经要求 canonical
   input，因此改为“非规范 input 拒绝 + canonical IPv6 object match”，不放宽输入。
2. Claude建议 wall-clock cutoff；该做法会让首次结果随机器负载变化。最终使用
   deterministic packet/block bounds，并用非脆弱本机性能probe记录成本。

补充 Codex 修正：

1. 合法 empty / ARP-only capture 不应被写成 container failure。只要 container
   结构有效即可完成并准确报告 0 个 supported IP packet；invalid container才失败。

## 12. 非目标

* 真实客户 PCAP 验证；
* Wireshark 等价 dissector；
* payload / file extraction；
* automatic IOC reputation；
* Graph / Finding / Claim 自动提交；
* 默认脱敏、5A、命令限制、external `cases_root`；
* 真实 SSD / cross-host、code signing、visibility或public binary。
