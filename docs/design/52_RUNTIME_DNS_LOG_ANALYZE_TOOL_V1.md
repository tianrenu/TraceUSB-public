# Runtime DNS Log Analyze Tool v1

## 1. 决策

TraceUSB 增加 canonical `dns_log` Evidence source type 与 exact 第34个 Runtime
Tool：

```text
dns_log_analyze
```

该切片补齐历史DNS查询/应答Evidence的本地确定性研判。Tool是read-only、
Evidence-scoped的离线分析器，不调用MiniMax、外部DNS、WHOIS、威胁情报或任何
reputation service，不把域名、IP、NXDOMAIN、查询频率或hint match自动升级为
恶意性、感染、C2或incident attribution。

## 2. 输入与authority

```json
{
  "evidence_ids": ["EV-..."],
  "query_hints": [
    {
      "hint_id": "ioc-domain-1",
      "kind": "domain",
      "value": "update.example.test"
    }
  ]
}
```

约束：

* `evidence_ids`：1–8个唯一current-Case Evidence ID；
* source type必须exact为`dns_log`；
* `query_hints`：0–16个唯一`hint_id`；
* `kind`只允许`domain|ipv4`；
* domain必须canonical lowercase ASCII、去除末尾dot、长度不超过253；
* IPv4必须canonical dotted-decimal；
* domain hint只做exact query-name/answer-name匹配，不做隐式suffix、regex或模糊匹配；
* IPv4 hint只匹配client/server/answer IPv4；
* 调用方不能提交path、parser、script、Command、Claim或任意SQL。

执行前必须复核：

1. Evidence属于current Case；
2. source type为`dns_log`；
3. canonical stored path仍位于当前`TRACEUSB_HOME/cases`；
4. recorded size与SHA256仍匹配；
5. 每个Evidence最多读取2 MiB、5000行。

任一Evidence missing、cross-Case、wrong-source、tampered或不可读时，整个Tool
fail closed，不返回其他Evidence的部分分析作为成功。

## 3. v1支持格式

v1只支持bounded UTF-8：

* CSV with header；
* JSON Lines，每行一个JSON object。

canonical fields：

```text
timestamp
client_ip
server_ip
query_name
query_type
response_code
answers
```

允许以下deterministic header/key aliases：

* `time|timestamp|datetime|event_time`
* `client_ip|src_ip|source_ip`
* `server_ip|resolver_ip|dst_ip|destination_ip`
* `query_name|query|qname|domain|hostname`
* `query_type|qtype|record_type|type`
* `response_code|rcode|status`
* `answers|answer|response|resolved_ip`

`answers`可为JSON list或由`,`、`;`、空白分隔的bounded string。每条记录最多返回
8个canonical IPv4/domain answer candidates。未知字段和原始行不进入ToolOutcome。

plain text vendor log、PCAP payload DNS dissector、DoH/DoT解密、Windows native DNS
ETW/EVTX转换、zone transfer与递归查询不属于v1。

## 4. Output与Coverage

ToolOutcome `details`：

```text
content_type = dns_log_analysis
advisory_only = true
confirmed_fact = false
malware_confirmed = false
incident_attribution = false
external_lookup_performed = false
consumed_evidence_ids
coverage[]
summary
hint_results[]
observations[]
limitations[]
```

`coverage[]`必须包含：

* evidence_id、detected format；
* byte size、bytes read、byte truncation；
* lines read、line truncation；
* parsed/skipped record counts；
* first/last successfully parsed timestamp；
* timestamp parse failures；
* complete/incomplete与limitations。

`summary`只返回bounded aggregate：

* parsed query count；
* unique client/query counts；
* response-code和query-type counts；
* top query names最多10项；
* NXDOMAIN count；
* malformed/skipped count。

`hint_results[]`按输入顺序返回每个hint的bounded match count、matching
Evidence IDs与最多32个observation refs。0 match必须带：

```text
no_match_is_not_historical_absence = true
```

`observations[]`最多64项，只包含：

* stable observation_id；
* evidence_id、line_number；
* normalized timestamp；
* client/server IPv4；
* canonical query name/type/response code；
* bounded canonical answers；
* matched hint IDs。

不得返回raw line、任意未知字段、完整文件、absolute path、用户名、payload、
resolver credentials或system secret。

## 5. 证据语义

下列内容均不是confirmed malware或incident attribution：

* 域名/IP存在于DNS日志；
* NXDOMAIN或高查询频率；
* query/answer与用户提供hint exact匹配；
* 0 match；
* top query ranking；
* incomplete/truncated Coverage。

需要形成结论时，模型必须使用`claim_propose`并引用具体Evidence ID。对0 match或
negative observation，Finding Coverage必须显式包含时间范围、数据源、目标、方法、
采集位置与限制。DNS解析记录不能单独证明发起解析的process、终端已感染、通信成功
或该查询属于当前事件。

## 6. Runtime与副作用

```text
writes_case_db = false
writes_files = false
writes_audit = false
calls_llm = false
executes_command = false
```

Runtime durable ToolCall仍由既有Store持久化。completed replay返回同一结果，不重复
读取成新的领域动作；Tool不创建Evidence、Graph、Task、Claim、Command、Audit或
derived artifact。单Turn领域step budget仍为10。

## 7. 测试Gate

必须覆盖：

1. CSV与JSONL解析；
2. domain/IPv4 canonical hint exact match；
3. bounded aggregate与no-raw output；
4. 0-hit truthfulness；
5. byte/line truncation Coverage；
6. missing/wrong-source/cross-Case/tamper rejection；
7. duplicate/invalid hint rejection；
8. durable exact replay；
9. secret pre-persistence rejection；
10. Registry、MCP、config、protocol、docs marker exact 34一致；
11. side effects全false；
12. UI source type仅用于file/path/upload/staged import，Paste允许text DNS log；
13. clean embedded portable synthetic DNS fixture与strict manifest。

## 8. Packaging Gate

Portable smoke动态生成只包含RFC 5737地址与`.test`域名的synthetic DNS CSV，作为
`dns_log` Evidence导入并调用packaged `dns_log_analyze`，验证：

* exact 34-tool Registry；
* parsed count、domain/IP hint与NXDOMAIN aggregate；
* Coverage完整；
* no raw line/path/secret；
* no confirmed fact/malware/attribution；
* read-only；
* smoke Case cleanup；
* strict manifest 0 missing/mismatch/unexpected。

Fixture只在tests/smoke运行时生成，不进入Git，不包含真实客户域名、IP或日志。
