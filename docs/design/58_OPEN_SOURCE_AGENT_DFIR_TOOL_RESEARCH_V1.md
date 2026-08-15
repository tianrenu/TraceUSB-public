# 58_OPEN_SOURCE_AGENT_DFIR_TOOL_RESEARCH_V1.md：公开 Agent / DFIR Tool 定向研究

## 1. 目的与方法

本文回答一个具体工程问题：TraceUSB 下一批 Tool 应借鉴哪些成熟模式，哪些能力应
自研为 core built-in，哪些第三方工具只能进入 optional / heavy Tool Pack。

研究日期：`2026-07-29 +08:00`。

本轮只做公开源码与根许可证的定向核查：

1. 使用项目 GitHub 仓库的 immutable commit 作为观察锚点；
2. 核对根 README、根许可证及与当前能力直接相关的架构/Artifact定义；
3. 不下载release binary，不执行第三方工具，不复制代码、规则或品牌素材；
4. 根许可证核对只是工程预筛选，不替代发布前逐文件、依赖、模型、规则集和binary
   的完整许可证/来源审计，也不是法律意见。

## 2. Agent 架构参考

### 2.1 OpenAI Codex CLI

TraceUSB 已经固定并验证：

```text
repository = https://github.com/openai/codex
commit = b24aa20107f365a1d0f06de9e0b28df5c516c7dd
license = Apache-2.0
```

权威来源为`runtime/agent/codex-source.lock.json`与
`docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。本轮不重新选择Agent Runtime，也不从
公开主分支追逐新特性。

已采用的模式：

* Runtime负责Thread/Turn/model loop，TraceUSB保持Case/Evidence/Command/Audit/
  Claim single writer；
* stable stdio与typed Tool协议；
* host shell/filesystem/network能力不直接暴露给模型；
* completed replay、`outcome_unknown`与terminal Artifact authority；
* 模型narrative不能直接成为confirmed fact。

### 2.2 OpenClaw

观察锚点：

```text
repository = https://github.com/openclaw/openclaw
commit = d8935248e4af3d8faa1aebc7ba57825a2b51cb8e
root license = MIT
```

公开文档显示的可借鉴模式：

* Gateway对请求、事件和长期session提供单一控制面；
* run按session lane串行，transcript写入另有writer queue和session identity检查；
* side-effecting request使用idempotency key；
* agent lifecycle、assistant stream与tool stream分开；
* Tool、Skill、Plugin与hook有不同生命周期；
* sandbox、Tool policy与elevated escape hatch分层；
* 缺少预期sandbox image时fail fast，不静默回退；
* sandbox默认no-network、read-only root和非root user；
* approval与Tool exposure是不同Gate。

TraceUSB只借鉴上述模式，不引入OpenClaw Runtime或插件依赖。原因是OpenClaw面向通用
多渠道个人/团队Agent，host tool result与session transcript不是DFIR Evidence
authority；TraceUSB已经有更严格的Case、Evidence ID、hash、Coverage、Audit、
Claim和portable路径边界。

## 3. DFIR / Forensics 工具研究

| 项目与观察commit | 根许可证/重要附加边界 | 已确认能力模式 | TraceUSB决定 |
|---|---|---|---|
| [Velociraptor](https://github.com/Velocidex/velociraptor) `8a2ca727266fff380c2cd9c34e06fe78be954710` | AGPL-3.0 | VQL Artifact、Artifact Pack、OS precondition、自包含local collector；Persistence Pack把Startup Items、Permanent WMI Events等独立Artifact组合；Task Scheduler独立保留command/user/XML/signature信息 | 借鉴“versioned collector + compositional pack + precondition”，不嵌入AGPL Runtime/VQL。下一Tool采用固定collector组合，WMI/Tasks/Startup分别保留Coverage |
| [Hayabusa](https://github.com/Yamato-Security/hayabusa) `8aa010e042c5326d25b7199ed353b83fe6dad184` | AGPL-3.0；检测规则另有Detection Rule License | Rust standalone EVTX timeline与Sigma/correlation hunting | 作为未来EVTX Detection Pack参考；现有native EVTX parse/event analyzer不改为AGPL依赖，也不把Sigma match自动写成fact |
| [Chainsaw](https://github.com/WithSecureLabs/chainsaw) `b7e0fe328c83462de97f6d222d81784fbac7ead0` | GPL-3.0；外部Sigma rules需独立审计 | Rust standalone EVTX/MFT/Registry/ESE搜索、Sigma/custom rule、gap detection | 只作为optional detection/forensic pack候选；首次source-only与core built-in不携带binary或规则集 |
| [KapeFiles](https://github.com/EricZimmerman/KapeFiles) `6b5385ec6ad013e1614f5c93fce031317cff3db6` | 此Targets/Modules仓库为MIT；KAPE engine由外部站点分发并有独立usage terms | declarative Targets与Modules，把采集目标和解析模块分离 | 借鉴data-driven target/module思想；不能把KapeFiles的MIT误写成KAPE engine开源许可，不自动打包KAPE |
| [python-registry](https://github.com/williballenthin/python-registry) `e649a288b8c62e341eee4a6b95a1337a41c1c163` | Apache-2.0；README注明0.2.0之前为GPLv3 | pure Python、跨平台、read-only离线NT Registry hive解析 | offline Registry Tool Pack首选候选；必须固定现代release/source、hive type、transaction-log边界和malformed-hive资源限制 |
| [RegRipper 3.0](https://github.com/keydet89/RegRipper3.0) `ec96dd4a6a5c3ea70d8fece9b47a374f83582335` | MIT；Perl/plugin生态需逐项核查 | hive-specific plugins、profile/all-applicable执行 | 作为Registry plugin覆盖参考，不直接作为core；README明确不自动处理hive transaction logs，不能宣称完整Registry状态 |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) `d1f0bc6f9d5b78d344e9adc19adf8ebb7099d787` | Apache-2.0；traineddata和Windows binary provenance另审计 | CLI/lib OCR、UTF-8、100+语言、PNG/JPEG/TIFF、TSV/hOCR等带坐标输出 | 未来基础OCR Pack首选；固定`chi_sim+eng`模型、TSV坐标、image limits、offline/no-network与逐区域Evidence anchor |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) `2661c7c0ef5c613e8f93c6e93b2e052399f0f854` | Apache-2.0；Paddle/模型权重/下载来源需独立审计 | 中文与复杂文档精度、layout/table、JSON/Markdown结构化输出 | 作为高精度optional OCR Pack，不进入第一版core；依赖、模型体积、CPU/RAM、offline provisioning和首次模型下载必须独立Gate |
| [YARA](https://github.com/VirusTotal/yara) `605452e580850e828041ece46c74d6702055680a` | BSD-3-Clause；README标记maintenance mode | 成熟文件规则扫描 | 不新增legacy YARA依赖；已有规则资产仍可作为兼容性研究 |
| [YARA-X](https://github.com/VirusTotal/yara-x) `832603bbf484165d0629339462a2ad364522e564` | BSD-3-Clause；规则集另审计 | Rust实现，项目声明已mature/stable并用于大规模production scanning | 未来extended sample analysis优先候选；需要锁定engine、ruleset/hash、namespace、timeout/memory、match anchor和no-verdict语义 |
| [Volatility 3](https://github.com/VolatilityFoundation/volatility3) `fffd844b8ed7df500e74115a0ee6f818e6afa59f` | custom Volatility Software License 1.0；“Additions”明确涉及为其设计的result parser/wrapper | RAM image framework、plugin体系、Windows symbols/cache | 保持heavy Pack；在任何wrapper实现前做独立许可证评审，固定symbols、offline cache、plugin list和资源上限 |
| [Zeek](https://github.com/zeek/zeek) `59973fb3882faf9d71d65a20a2c128d49e6df8ea` | BSD-style root COPYING；部分文件可有独立声明 | PCAP→丰富协议日志/脚本分析 | optional Network Analysis Pack；不能替代当前locked TShark core pack，Windows体积、脚本、package与日志schema另Gate |
| [Suricata](https://github.com/OISF/suricata) `8455efd9ac9be052f5f5424805559611e8531b16` | GPL-2.0；规则集另审计 | IDS/IPS/NSM、offline PCAP与大规模capture processing | heavy Network Detection Pack；只输出detection observation，rule match不是incident fact；不进入当前portable core |

## 4. 研究结论

### 4.1 不再寻找“万能取证Agent wrapper”

本轮公开搜索中，很多“DFIR AI Agent”项目只是把LLM接到shell或若干CLI，没有稳定的
Evidence identity、Coverage、parser failure、durable replay、Case isolation和
no-fact语义。项目是否自称Agent不是选择依据。

TraceUSB继续采用：

```text
MiniMax planning
  -> typed TraceUSB Tool
  -> deterministic collector/parser/runner
  -> Evidence/Command/Artifact/Audit
  -> bounded ToolOutcome + Coverage
  -> Evidence-backed Claim
```

### 4.2 Core与Pack边界

Core应优先使用Windows内置能力和stdlib完成高频现场闭环；第三方binary只有在
source/version/hash/license/offline/resource/schema Gate独立闭合后才进入Tool Pack。

当前分层：

* core delivered：Windows persistence structured collection、Windows embedded
  Authenticode cache-only verification；
* core/轻Pack next candidates：Tesseract-backed OCR；
* optional：python-registry offline hive、YARA-X sample scan、Hayabusa/Chainsaw
  detection；
* heavy：Volatility、Zeek、Suricata、disk image tooling；
* not selected：把OpenClaw/Velociraptor/KAPE整体嵌入为TraceUSB Agent底座。

## 5. 下一Tool选择

选择：

```text
windows_persistence_collect
```

理由：

1. `windows_host_collect`只有process/TCP/service，Matrix明确缺scheduled task、
   startup、Run/RunOnce和WMI canonical collection；
2. existing `persistence_analyze`已经能消费前三类Evidence，只需增加WMI明确schema；
3. Windows 10/11内置PowerShell 5.1/CIM/Registry即可完成，不引入第三方binary、
   网络、许可证或目标机预安装条件；
4. 能在本机synthetic parser、真实只读host、Windows 10 virtual-host、source、
   packaged与portable Gate闭合；
5. 直接服务“疑似主机感染”现场路径，比先做OCR、离线hive或heavy memory/disk Pack
   更高频。

设计边界：

* strict empty input；
* fixed collectors：
  `scheduled_tasks|startup_commands|run_keys|wmi_persistence`；
* 每个collector独立Command/Evidence/Audit与partial Coverage；
* 不远程执行、不使用凭据、不修改Registry/Task/WMI/Startup；
* 不自动读取或hash被引用文件，不做signature/reputation/remediation；
* WMI filter/consumer/binding只形成structured observation；
* exact match、可疑路径或持久化存在本身都不是恶意性、感染或事件归因。

实现契约已由
[59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md](59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md)
冻结并完成source/package/portable实现，当时Runtime迁移为exact 38。Windows 11本机
实际采集、四条Command/Evidence/Audit链、partial/replay/recovery、WMI analyzer与
双语UI已验证；Windows 10 Guest对新Tool的实际采集仍为pending，不能由既有
`windows_host_collect`的Windows 10结果替代。

### 5.1 后续落地：Windows Authenticode Analyze

Matrix中的“PE certificate table存在但缺少signature trust validation”已由
[60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md](60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md)
收敛为exact第39个`windows_authenticode_analyze`。选择Windows内置WinVerifyTrust而
不是Sigcheck/YARA/沙箱，原因是：

1. 不新增第三方binary、许可证、下载或目标机预安装前提；
2. 模型只提交current-Case `file_sample` Evidence ID，不能控制path/script/flag；
3. cache-only、no-revocation、primary embedded signature的Coverage可显式审计；
4. signed、unsigned synthetic PE与mutated signed PE已在Windows 11
   source/package形成无害验证，并通过portable full smoke与双语Browser QA；
5. `valid`、`not_signed`和certificate subject均保持advisory，不升级为安全、
   恶意性、组织批准或事件归因。

该Tool不填补catalog signature、revocation、timestamp/nested signature、YARA、
packer/unpack或sandbox缺口；Windows 10 Guest与真实客户样本仍需外部验证。
