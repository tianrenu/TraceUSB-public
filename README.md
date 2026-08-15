# TraceUSB

> Portable AI Incident-Response Copilot for authorized Windows field investigations.

TraceUSB 是一个面向安全服务公司现场应急人员的便携式 AI 调查系统。它把自然语言目标、Agent ToolCalls、Evidence、Task、Command、Audit、Claim、Graph 和报告组织成可恢复、可追溯的调查闭环。

当前版本是 **Initial Full-Access Prototype / research preview**，不是无人值守的商业安全产品。请只在你拥有明确授权的主机、日志和网络环境中使用。

## 为什么做 TraceUSB

真实现场调查的瓶颈通常不是“缺一条扫描命令”，而是：

- 网络、终端、客户回复和临时证据分散；
- 历史日志缺失后，调查必须保留 unresolved 结论而不是猜测；
- AI 建议、命令结果和最终报告之间缺少 durable Evidence chain；
- 操作员需要进入真实环境、执行动作和确认事实，但不应该继续充当 Chat 与文件分析工具之间的“上下文总线”。

TraceUSB 的产品范式是：

> **AI 主控、Evidence-constrained、Human-as-Field-Interface。**

AI 负责规划、调用确定性 Tool、组织 Evidence、推进 Task 和生成报告草稿；操作员继续承担授权、物理访问、设备操作、事实确认和最终交付。

## 产品界面

以下界面来自仓库内置 `multi-hop-trace-001` synthetic fixture。截图不包含真实客户
材料、API Key、个人绝对路径或非文档用途的公网地址；生成期间未调用云端 LLM、未
执行 Command 或高风险动作。

![TraceUSB 中文 AI 调查主控](docs/assets/portfolio/console-zh-1425x891.jpg)

| Investigation Notebook | NAT Trace Preview |
|---|---|
| ![TraceUSB 中文 Investigation Notebook](docs/assets/portfolio/notebook-zh-1425x891.jpg) | ![TraceUSB English NAT Trace Preview](docs/assets/portfolio/nat-trace-en-1425x891.jpg) |

完整的 Evidence Search、Traceability、截图 provenance 与真实性边界见
[`TraceUSB 产品界面与调查闭环`](docs/portfolio/TRACEUSB_PRODUCT_WALKTHROUGH.md)。

## 架构

```mermaid
flowchart LR
    U["Operator / Field Interface"] --> C["AI Investigation Console"]
    C --> R["Codex CLI-derived Runtime<br/>10-step Agent Loop"]
    R --> T["TraceUSB Tool Registry"]
    T --> K["Investigation Kernel<br/>single writer"]
    K --> E["Evidence / Artifact"]
    K --> Q["Task / Blocker"]
    K --> M["Command / Audit"]
    K --> G["Claim / Graph"]
    E --> V["Evidence Gate"]
    M --> V
    V --> G
    G --> P["Review / Final Report Draft"]
    Q --> U
```

关键不变量：

1. Runtime 负责 Thread / Turn / model loop；TraceUSB 是 durable investigation state 和主机副作用的 single writer。
2. confirmed fact 必须经过 Evidence Gate；自由 narrative、AI rationale 和 hypothesis 只能是 advisory。
3. Command 的 stdout / stderr 原文落盘，并记录 Evidence ID、SHA256、绝对路径和相对 `TRACEUSB_HOME` 的 portable path。
4. ToolCall、Audit 和 durable outcome 支持 replay / recovery；`outcome_unknown` 不自动重复副作用。
5. MiniMax Key 只从 `MiniMax_API_KEY` 或本地便携配置读取，不能进入 UI、日志、报告或仓库。

详细设计见 [`docs/design/00_MAIN.md`](docs/design/00_MAIN.md) 和 [`docs/design/25_AGENT_ARCHITECTURE.md`](docs/design/25_AGENT_ARCHITECTURE.md)。

## 无网络现场的离线调查接力

目标主机无网络或 MiniMax 暂不可用时，TraceUSB 不会退化成只能报错的聊天框：

- Case、Evidence 导入、本地确定性分析、Command/Audit 记录和已有结果查看仍可工作；
- Console / Investigation Notebook 可导出固定 7-member 的
  **Offline Investigation Handoff**；
- Bundle 同时提供开放 JSON、双语 README 和完整 same-version Case Archive；
- 另一套 TraceUSB 可在 Settings 中恢复完整 Case，其他 AI 或人工分析员可以先只读
  开放快照并给出建议；
- 离开原目标机后，AI 不能声称已经执行新的主机动作；新增采集结果仍须作为 Evidence
  导回 Case。

Handoff 导出完全在本地完成，不调用 LLM、不执行新 Command；SHA256 用于完整性复核，
不等于签名或发布者身份。详细契约见
[`53_OFFLINE_INVESTIGATION_HANDOFF_V1.md`](docs/design/53_OFFLINE_INVESTIGATION_HANDOFF_V1.md)。

## Synthetic Golden Scenario

[`human-ai-field-ir-001`](samples/scenarios/human-ai-field-ir-001/README.md) 使用 12 类 synthetic Evidence 和 exact 10 Runtime ToolCalls 复现一个共享公网出口调查：

```text
Incident bulletin
  -> shared egress / historical NAT evidence gap
  -> three candidate host branches
  -> scoped triage no-hit
  -> test-window NAT control match
  -> independent security finding
  -> query refinement
  -> durable owner takeover
  -> unresolved attribution
  -> Evidence-backed Review / brief Report
```

期望终态：

```text
incident_attribution = unresolved_due_evidence_gap
confirmed_source_host = none
```

这个场景证明系统不会因为“某台主机发现恶意软件”或“短窗口 0 hit”就伪造历史事件归因。它只使用 synthetic identifiers，不是客户调查；其中冻结的短窗口JSON也不是后来独立实现的`pcap_analyze`输出。

## 当前真实性矩阵

<!-- traceusb:runtime_tool_boundary exact=42 -->

| 能力或声明 | 当前状态 |
|---|---|
| Evidence / Task / Command / Audit / Claim 调查底座 | 已实现并有本机自动化测试 |
| Codex CLI-derived Runtime + TraceUSB Tool Registry | 已实现；exact 42 tools / 10-step |
| Evidence-backed IOC candidate promotion | **已实现**：仅把Evidence `ioc_summary`中的exact candidate提升为Graph `ClueNode(status=candidate)`；不查询reputation、不创建confirmed fact |
| AI 主控 Customer Request Pack | **已实现**：blocking Task / structured Field Action可生成Markdown/JSON advisory artifacts；不创建Evidence或confirmed fact |
| Deep PCAP protocol analysis | **已实现并完成本机/packaged/Windows 10 VM验证**：locked TShark 4.6.7 Tool Pack投影DNS/TLS/HTTP/flow/ARP/ICMP与bounded Coverage；source-only仓库和最终portable不携带Pack binary |
| Windows Host Structured Collection | **已实现并完成Windows 11本机/packaged/Windows 10 VM验证**：固定只读process/TCP connection/service采集生成canonical Evidence，并保留exact Command/Evidence/Audit链；snapshot不证明主机安全、感染或事件归因 |
| Windows Persistence Structured Collection | **已实现并完成Windows 11本机/packaged验证**：固定只读Scheduled Tasks、Startup Commands、Run/RunOnce与WMI permanent subscriptions采集生成canonical Evidence，并保留四条Command/Evidence/Audit链；partial、空结果或subscription存在不证明主机安全、感染或事件归因；Windows 10 Guest新Tool实采仍待验证 |
| Human-AI Field Golden Scenario | synthetic、本机和 packaged portable 已验证 |
| Portable build / relocation / simulated-media verification | 本机受控环境已验证 |
| 真实移动 SSD + Windows 10 VMware Guest handoff | **已验证**：F: SSD 同主机与 virtual-host / cross-OS-instance Gate 通过 |
| 不同物理 Windows 主机 cross-host | **产品外部自测**：不属于当前产品完成条件；产品完成后由用户自行在其他 Windows 主机验收，当前本机/VM/portable 证据不宣称该外部自测已完成 |
| PCAP deterministic parser / Runtime analyzer | **已实现**：classic PCAP / PCAPNG header-only、Evidence-scoped、bounded Coverage；不等于真实客户PCAP验证 |
| Web/Auth Runtime analyzer | **已实现并通过本机/portable Gate**：显式Evidence scope、bounded Coverage、heuristic finding/correlation、no raw events、read-only |
| Linux Quick Triage Runtime analyzer | **已实现并通过本机/portable Gate**：显式Linux/Auth Evidence scope、shared bounded Coverage、no raw observations、read-only；不含SSH/live collector |
| Windows Event Runtime analyzer | **v5 已实现**：显式JSON/CSV Event Evidence scope、provider/channel-aware category与closed structured authentication；保留v4 bounded failure-burst，并只在exact target computer/source IP/user context内对严格早于success且300秒内的至少3条failure生成bounded failure-then-success candidate；Runtime忽略service candidate并独立重算。candidate不是session、password guessing success、credential compromise、account takeover、恶意性或归因结论，read-only |
| Native EVTX Runtime parse | **v5 已实现**：single current-Case EVTX authority、fixed vetted converter v2、two derived artifacts/two Audits、durable replay；仅对正确Security context的4624/4625以禁用resolver的fixed XML projection读取closed EventData names，并独立重算v4 failure-burst与v5 failure-then-success candidate；Runtime不返回Message/raw XML/authentication material，parse/observation/semantic/candidate都不是攻击或incident attribution证明 |
| Static File Sample Runtime analyzer | **v2 已实现并通过本机/embedded portable Gate**：`file_sample` binary-safe import、SHA256/SHA1/MD5、bounded PE/entropy/IOC candidate metadata及strict RVA-mapped import/export linkage、read-only；不执行样本、不等于恶意性或事件归因 |
| YARA-X Runtime ruleset scan | **已实现并通过Windows 11 source/embedded portable actual-engine Gate**：第42个`yara_x_scan`只消费显式current-Case `file_sample`与`yara_ruleset` Evidence，使用固定YARA-X v1.19.0和operator-provided audited Ruleset Pack投影bounded match anchors；不返回样本字节、规则源码、matched bytes或host path，match/no-match都不是恶意性、感染或事件归因结论；首次source-only发布和最终clean portable不携带`yr.exe`或第三方ruleset，Windows 10 Guest与真实客户样本/ruleset仍未验证 |
| Windows Authenticode Runtime analyzer | **已实现并通过Windows 11本机source/embedded portable Gate与双语Browser QA**：只消费current-Case `file_sample` Evidence，使用Windows内置WinVerifyTrust执行cache-only embedded-signature验证，投影主签名者证书metadata；不执行样本、不检查catalog/revocation/reputation，`valid`不等于安全，`not_signed`不等于恶意；Windows 10 Guest新Tool实测仍待验证 |
| Image OCR Runtime analyzer | **已实现并通过Windows 11本机source/embedded portable Gate与双语Browser QA**：`image_file` binary-safe import与Windows Media OCR投影bounded文本、line/word region、Coverage及OCR-derived IOC candidate；不返回原图或host path，不联网，不把OCR文字、0 hit或candidate升级为原图事实、恶意性或事件归因；Windows 10 Guest实际OCR、真实客户截图、手写与table/layout reconstruction仍未验证或不受支持 |
| Offline Registry Hive Runtime analyzer | **已实现并通过Windows 11本机source/embedded portable Gate与双语Browser QA**：`registry_hive` binary-safe import与固定Apache-2.0 `python-registry` source Tool Pack只读分析1–8个exact key path，投影REGF/recovery metadata、bounded key/value、binary length/SHA256与Registry-string-derived IOC candidate；不应用LOG1/LOG2、不返回raw Hive/host path，不把Run key、missing key、candidate或parser success升级为恶意性、感染、持久化或事件归因；Windows 10 Guest、真实客户Hive与transaction-log recovery仍未验证或未实现 |
| Safe Archive Inventory | **v2 已实现并通过本机/embedded portable synthetic Gate**：`archive_file` binary-safe import与ZIP/ZIP64 bounded central-directory、local-header及member-layout一致性检查；识别unsafe path、collision、encryption、unsupported method、link、nested candidate和local-header mismatch/overlap，不读取或提取member content，不验证payload CRC，也不构成恶意性或安全结论 |
| DNS Log Runtime analyzer | **已实现并通过本机/embedded portable Gate**：`dns_log` CSV/JSONL、Coverage、aggregate、domain/IPv4 exact hint与NXDOMAIN；不做外部情报、恶意性或事件归因 |
| 商业高风险策略 5A | **已实现为 opt-in synthetic/package verified 能力**：中央 Gate、exact one-use approval、UI、Runtime/Direct API、replay/recovery、真实 synthetic process-kill 与 embedded portable Gate通过；默认仍为Full-Access Prototype，不代表真实客户主机验证 |
| 默认脱敏、命令限制、external `cases_root` | **未实现 / deferred** |
| Code signing、SmartScreen publisher、公开 Windows binary | **未完成；首次公开仅 source-only** |
| Repository public visibility | **未批准；仍需 Open Source Readiness Gate 和用户最终确认** |

完整、可复核的状态与测试证据见：

- [`docs/design/22_P0_STATUS_MATRIX.md`](docs/design/22_P0_STATUS_MATRIX.md)
- [`docs/dev/CURRENT_STATE.md`](docs/dev/CURRENT_STATE.md)
- [`docs/dev/ROADMAP.md`](docs/dev/ROADMAP.md)

## 本地开发

### 前置条件

- Windows 10 / 11
- Python 3.11+
- Node.js 20+
- Git

### Backend

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

$env:TRACEUSB_HOME = (Resolve-Path .).Path
Push-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
Pop-Location
```

### Frontend

在另一个 PowerShell 终端运行：

```powershell
Push-Location frontend
npm ci
npm run dev
Pop-Location
```

Vite 开发服务器会把 `/api` 代理到 `http://127.0.0.1:8000`。

### 核心验证

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
npm run check:bundle
Pop-Location

python scripts\check_docs_governance.py
python scripts\audit_open_source_readiness.py `
  --json-output build\open-source-readiness\report.json `
  --markdown-output build\open-source-readiness\report.md
```

普通 CI 允许 `manual_review_required` 返回 0，但 job summary 会明确显示 **NOT VISIBILITY-READY**。最终公开前必须使用：

```powershell
python scripts\audit_open_source_readiness.py --fail-on-manual-review
```

并人工核对 `git ls-remote origin`、第三方许可证、客户标识、commit metadata 和发布声明。

## Portable build

开发者可参考 [`packaging/README.md`](packaging/README.md) 构建本机 portable artifact。首次 GitHub 发布策略是 **source-only**；不要把 `dist/`、unsigned executable 或 portable ZIP 提交到仓库或作为首发 Release。

产品完成后的不同物理 Windows 主机 cross-host 操作清单见
[`docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`](docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md)。
当前已完成的真实 SSD 同主机和 Windows 10 VMware Guest 结果只支持
`virtual-host / cross-OS-instance verified`；该 checklist 不代表 physical cross-host
已经完成，也不构成当前开发阻塞；它是产品交付后的用户自测入口。

## 安全与数据边界

- 仅用于明确授权环境。
- 当前 Full-Access Prototype 可以生成和执行 Windows 命令，不适合不可信 prompt、互联网暴露、无人值守客户主机或默认商业部署。
- 产品策略允许操作员为 current Case 显式启用完全案件分析访问后，按调查需要发送相关完整材料而不逐文件批准；当前自动化 egress 已验证的仍是 bounded Evidence excerpt authorization，不能把它误写成通用全案件上传已经实现。
- 不要在 Issue、PR、Discussion 或 CI log 中提交 API Key、客户日志、真实 Evidence、账号、token 或 private key。

漏洞与敏感报告方式见 [`SECURITY.md`](SECURITY.md)。

## 贡献

请先阅读：

- [`CONTRIBUTING.md`](CONTRIBUTING.md)
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- [`AGENTS.md`](AGENTS.md)

所有新增测试材料必须是 synthetic / sanitized fixture，并明确 coverage 和 Evidence boundary。

## License

TraceUSB 采用 [Apache License 2.0](LICENSE)。

项目包含基于 OpenAI Codex 的派生 Runtime integration/patch，相关 upstream commit、patch、LICENSE/NOTICE 和 modification provenance 见：

- [`NOTICE`](NOTICE)
- [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
- [`runtime/agent/codex-source.lock.json`](runtime/agent/codex-source.lock.json)

第三方 dependency metadata inventory 不等于完整法律结论；仓库在人工许可证审计完成前仍不是 visibility-ready。
