# Codex 开发要求与执行约束

Codex 开发时请遵守以下原则：

1. P0 baseline 已进入可验证 release-candidate 轨道；后续开发优先维护 P0 不变量，并推进 P1 增量能力和 release-hardening。
2. 案件、证据、任务、图谱、审计这些底座不能被后续功能破坏。
3. AI 模块要支持 MiniMax 分析、建议、总结和 AI Direct Command。
4. 系统动作可以来自 Playbook，也可以来自 AI 直接生成的 Windows 命令。
5. Initial Full-Access Prototype 阶段不要提前做命令白名单、脱敏或高危动作限制。
6. 所有证据必须有 ID、哈希、来源、时间和审计记录。
7. 所有结论必须能追溯证据。
8. 阻塞、挂起、恢复是核心能力，不是附加功能。
9. 不要把产品做成普通聊天机器人。
10. 当前优先兼容 Windows 10 / Windows 11；UI 完整支持 `zh-CN` 与 `en-US`，默认 `zh-CN`，中文界面可保留 English security terms。

当前 MVP / P0 baseline 应持续证明：

TraceUSB 可以在真实应急溯源的复杂图状场景中，把“通报信息、日志、主机采集、客户补充资料、阻塞任务、AI 建议、证据链报告”串成一个可恢复、可审计、可继续推进的调查系统。

进入新切片前，应先读取 `docs/design/22_P0_STATUS_MATRIX.md`、`docs/dev/CURRENT_STATE.md` 和 `docs/dev/ROADMAP.md`，确认该切片不会重复已完成能力、不会越过 deferred 边界，也不会把未验证能力写成已通过。

2026-07-03 深度复盘后的默认路线：

1. 先维护 Documentation / Governance hardening，确保阶段、证据和 deferred 目标不会在上下文压缩后走偏。
2. 可单机推进的下一产品切片优先为 Investigation Workflow Guidance v1，且必须是 deterministic read-only 聚合与下一步建议。
3. 真实 SSD / 跨主机 handoff evidence 需要用户提供介质和目标 Windows 主机；在缺少该证据前，不得写成已完成。
4. 继续新增 analysis 能力前，必须确认它能用 synthetic lab 或本地 Evidence deterministic 验证，并且不会弱化 P0/P1 不变量。

长任务必须使用 `docs/dev/TASK_PROGRESS.md` 保存精简恢复记录。每完成一个小模块都要更新完成项、证据、恢复点和下一步；文件按 UTF-8 计超过 10 KB（10240 bytes）时，删除最早约一半的完整历史条目，保留当前状态、未解决阻塞项和最新记录。

## 独立接管与产品体验责任

2026-07-28 用户再次确认：TraceUSB 由 Codex 持续独立接手开发。普通切片完成、
常规测试失败、可自行修复的工程问题和阶段性进度不得作为停工并要求用户介入的
理由；Codex 自行完成设计、实现、自审、负向测试、回归、文档、恢复点和本地提交。

只有以下情况才允许停下向用户请求决策或外部动作：

1. 会实质改变产品定位、信任边界、许可证、公开发布或造成高额/不可逆成本的重大
   决策；
2. 必须由用户提供真实硬件、第二台物理主机、证书、客户授权、真实外部账号或其他
   无法在本机合成替代的资源；
3. 同一真实阻塞已完成充分定位与多次独立修复尝试，仍无法继续获得有意义进展。

用户不承担代码审查职责。Codex 不得以“用户之后会检查”为质量保障，也不得承诺
无法证明的绝对零缺陷；必须以分层 tests、negative cases、full regression、
portable/package smoke、secret/path/integrity Gate、运行态检查与可恢复本地提交
主动证明当前声明。

产品体验与功能正确性同等重要。每个面向用户的切片都应审查默认中文与完整英文、
视觉和交互一致性、AI Investigation Console 主路径、首次使用、空/加载/错误/成功
状态、反馈可理解性、键盘与基本可访问性、不同窗口尺寸以及失败后的可恢复性。不能
只以 backend test green 或 API 可调用宣称产品完成。

2026-07-18 Codex CLI-derived Runtime Spike 的权威结果为 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`，结论是 GO to a separate production migration design/plan。该 GO 不表示正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 process-kill 或产品 release 已完成；后续实现必须先写独立迁移设计与计划。
