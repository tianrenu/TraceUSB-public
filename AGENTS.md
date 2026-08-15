# AGENTS.md

本仓库用于开发 TraceUSB：便携式 AI 应急溯源与活体取证 Agent。

## 必读文档

开始任何实现、重构、测试或需求拆分前，必须先读取：

* `docs/design/00_MAIN.md`
* 与当前任务直接相关的 `docs/design/NN_*.md` 子文档
* `docs/design/15_CODEX_DEVELOPMENT_RULES.md`
* `docs/design/16_CONFIRMED_DECISIONS.md`
* `docs/design/17_TECH_STACK_AND_RUNTIME.md`
* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md`
* `docs/dev/CURRENT_STATE.md`
* `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`
* `docs/dev/ROADMAP.md`

## 当前产品边界

* TraceUSB 当前处于 Initial Full-Access Prototype / P1 增量推进与 release-hardening 阶段。
* 2026-07-03 深度复盘后的阶段判断：TraceUSB 已是 P1 feature-rich release-candidate，但真实 SSD / 跨主机 handoff evidence 仍缺，不能把本机 simulated media verification 写成真实外部验证完成。
* 真实 SSD / 跨主机 handoff verification 的现场执行清单见 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`；该文档只是操作员 checklist，不代表真实外部验证已经完成。
* AI 必须支持生成并执行 Windows 命令，不以 Playbook 白名单作为初始限制。
* 初始原型不做默认脱敏，UI 和报告可以展示原始证据、原始日志和命令输出。
* 云端 LLM 使用 MiniMax，API Key 从环境变量 `MiniMax_API_KEY` 读取，不得写入代码或文档。
* 如果系统变量缺失，可使用 `config/local.env` 作为便携兜底；任何情况下都不得在 UI、日志或报告中显示 API Key。
* UI 必须完整支持 `zh-CN` 与 `en-US`，默认 `zh-CN`；中文界面可保留 English security terms。
* P0/P1 优先兼容 Windows 10 / Windows 11。
* P0/P1 使用本地 Web UI + `TraceUSB.exe` 启动器自动打开浏览器。
* P0/P1 默认提示管理员权限运行，普通权限不阻断但必须提示能力受限。
* AI Direct Command 支持最多 10 步连续 Agent Loop。
* 当前案件根目录固定为当前 `TRACEUSB_HOME/cases`；Settings 只选择并持久化当前 `TRACEUSB_HOME/cases` 下的 Active Case。
* P0/P1 不实现 external `cases_root`、运行时外部工作区挂载或 `TRACEUSB_HOME` 切换；这些能力属于后续产品化议题。
* 启动器必须根据 `TraceUSB.exe` 当前所在目录确认 `TRACEUSB_HOME`，不能假设盘符固定。
* 命令执行结果必须保存到移动硬盘案件目录，并同时记录绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 所有关键结论必须能追溯到 evidence_id，AI 推断不能直接写成最终事实。
* P0 baseline 已进入可验证 release-candidate 轨道；后续开发必须维护 P0 不变量，优先推进 P1 增量能力和 release-hardening。
* 已实现能力和验收证据以 `docs/design/22_P0_STATUS_MATRIX.md` 为准；当前位置和下一步恢复以 `docs/dev/CURRENT_STATE.md` 与 `docs/dev/ROADMAP.md` 为准。
* 2026-07-04 用户确认产品范式转向：后续默认入口应是 `AI Investigation Console`，由 AI 通过对话规划并调用现有工具推进调查；现有页面保留为 inspector / viewer / settings。
* 2026-07-18 Codex CLI-derived Runtime Spike 已作出 GO，下一阶段默认排序：独立 production migration design/plan、正式 Agent API/Tool/Claim consumption 迁移、live MiniMax 与真实 process-kill Gate、Documentation / Governance hardening。真实 SSD / 跨主机验证仍需要用户提供介质和目标主机。
* 2026-08-15 TraceUSB 已进入 Internal First-Version Functional Complete / Pre-Freeze Stabilization；Runtime Registry exact 42 是 internal v1 frozen boundary。第43个 Tool、新 Windows Event schema 或新 analyzer 只由新的现场闭环缺口和独立设计重新触发，不能继续作为开放式 backlog。
* 2026-07-24 用户确认 GitHub 开源 / 求职作品集方向：第一版闭环到 Evidence-backed conclusion、报告与处置建议，首批重点用户为安全服务公司现场应急人员。
* TraceUSB 仓库采用 Apache License 2.0；根目录 `LICENSE` / `NOTICE` 是开源治理基线，不代表第三方依赖、素材或 binary 许可证审计已经完成。
* 首次 GitHub 发布只公开源码，不附带 unsigned `TraceUSB.exe`、portable ZIP 或其他 Windows binary。公开 Windows binary 必须通过独立 binary-readiness / code-signing / provenance Gate。
* 当前 private repository 在完成 current tree / full Git history、客户数据、第三方许可证和发布声明 public-readiness 审计，且获得用户最终批准前，不得改为 public。
* 2026-07-28 用户批准首次source-only发布采用独立clean public history；现有private development history作为permanent private archive，不rewrite、不直接转public。local builder不得配置remote、push或visibility；final public identity、human Ledger和最终外部发布仍需用户确认。
* 商业版 / 公开稳定版采用高风险动作策略 5A：读取、Evidence 检索和普通采集可自动执行；改变主机状态的动作必须确认；凭据使用、横向移动、主机隔离、进程终止及破坏性或可用性影响动作必须逐项确认。5A 是 productization target，不改变当前 Initial Full-Access Prototype Runtime 行为，也不表示现有 conversational confirmation 已成为完整商业审批 Gate。

## 开发方式

* 不要在初始原型阶段提前增加命令限制、脱敏限制或审批阻断。
* 所有采集、导入、命令执行、分析、报告动作必须记录审计日志。
* 新增模块时同步更新相关设计文档或在实现说明中标注偏离原因。
* 每个切片完成后更新 `docs/design/22_P0_STATUS_MATRIX.md`、`docs/dev/CURRENT_STATE.md` 或 `docs/dev/ROADMAP.md` 中对应状态，避免依赖聊天历史恢复项目进度。
* 大切片可以使用 Subagent-Driven Development，但同时活跃子智能体控制在 1-3 个；主智能体负责边界、集成、验证和提交。
* release-hardening 结论必须来自真实 tests / build / smoke / checkpoint / media verification 证据，不得把未验证能力或未验证 release 写成已通过。
* 任何后续文档或发布说明不得宣称已完成真实移动硬盘跨主机验证、code signing、防篡改签名、external `cases_root`、默认脱敏或命令限制，除非已有对应证据和用户确认。
* 在独立 5A 设计、威胁模型、状态机、UI、Audit、replay / recovery 和回归验证完成前，不得把已确认的商业高风险策略写成已实现能力。
* 首次 GitHub source-only 发布不得把 `dist/`、unsigned executable、portable ZIP 或其他 Windows binary 作为公开 release artifact；仓库 visibility 和任何外部发布动作仍需通过对应 Gate 并获得用户最终批准。
* 如果推进 Investigation Workflow Guidance 或 Operator Workflow Checklist，只能做 deterministic read-only 聚合、下一步建议或阶段状态展示；不得重构 Notebook、不得新增审批 gate、不得自动执行命令、不得调用 LLM、不得调用 readiness endpoint 伪造系统级检查、不得把 advisory 升级为 confirmed fact。
* 如果推进 AI Investigation Console 或 Agent Tool Registry，必须复用现有后端 service/API，不能做前端 UI macro；必须保留 Evidence ID gated、audit、secret boundary 和 Full-Access Prototype 不变量。
* 2026-08-01 Findings-first 方向已确认：优先把已有 verified Claim / Evidence / Report / Handoff 收敛为可复核的 Case Dossier；默认不新增第 43 个 Runtime Tool。只有当新能力同时满足“无法由现有 Tool 组合与 capability metadata 表达、填补现场闭环必需环节、具备 deterministic fixture/replay/portable smoke、保持 single-writer 与 Evidence Gate”时，才允许单独立项。

## 长任务进度维护

* 预计无法在一个短回合内完成的任务，开始时必须创建或更新 `docs/dev/TASK_PROGRESS.md`。
* 每完成一个小模块或小任务，立即简记完成项、验证证据、当前恢复点和下一步，不记录冗长过程日志。
* 后续接手者继续长任务前必须先读取该文件，并从“恢复点 / 下一步”继续。
* 每次写入后按 UTF-8 字节数检查；超过 10 KB（10240 bytes）时，保留当前任务、最新恢复点、未解决阻塞项和下一步，删除最早约一半的完整历史条目。
* 清理时不得从记录中间截断；任务完成后把状态标记为 `idle`，保留最终结果与后续入口。
