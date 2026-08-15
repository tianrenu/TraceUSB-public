# 09_AI_ORCHESTRATOR.md：AI 调度器、RAG、上下文管理与多 Agent 分工

## 1. AI 的核心职责

AI 调度器不是“聊天机器人”，而是案件图谱上的决策辅助器。

职责包括：

1. 阅读案件背景。
2. 阅读证据摘要。
3. 阅读图谱节点。
4. 判断证据是否充分。
5. 提出待验证假设。
6. 发现缺失信息。
7. 推荐下一步任务。
8. 生成客户询问清单。
9. 生成阶段性分析。
10. 生成报告草稿。
11. 生成并执行 Windows 命令。
12. 解释命令执行结果并写入证据链。

## 2. AI 输出格式

AI 的所有分析必须分为四类：

### 已证实事实

必须有证据 ID 支撑。

例如：

“EV-20260624-0007 显示 10.1.2.23 在 2026-06-24 02:14:31 与通报 IP 45.x.x.x 建立连接。”

### 高可信推断

有多条证据支持，但仍需人工确认。

例如：

“10.1.2.23 可能是本次通报事件的真实源主机，因为防火墙日志、主机网络连接和杀毒检测结果均指向同一时间窗口。”

### 待验证假设

当前证据不足，不能定性。

例如：

“该主机可能存在持久化木马，但需要进一步采集启动项和计划任务确认。”

### 待补充资料

需要客户或现场人员提供。

例如：

“需要客户提供 10.1.2.1 路由器下挂主机清单和通报时间段 NAT 日志。”

## 3. RAG 检索范围

AI 可检索以下内容：

* 通报文件
* 客户访谈记录
* 拓扑图文字描述
* 资产清单
* 日志解析摘要
* 历史任务结果
* 证据清单
* 图谱节点
* 已生成报告草稿
* Playbook 描述
* 内置调查问题模板
* 历史命令执行记录
* 命令 stdout / stderr 摘要

### 3.1 P1 Local RAG / Evidence Pack v1

P1 Evidence Pack v1 是当前案件内的 deterministic lexical retrieval 层，用于给人和 AI 提供 bounded context。

检索范围：

* 当前 Case 的 Evidence metadata、IOC summary 和 bounded raw content。
* Command summary 和 stdout / stderr artifact 摘要。
* AI Direct Command context packet。
* 当前 Case 内允许的 deterministic artifact，例如 Progress Note、Final Draft、Request Pack、AI Recommendations、Blocker Recovery link 和 derived JSON。

边界：

* 不引入 embeddings、vector DB 或新运行时依赖。
* 检索 endpoint 本身不调用 MiniMax，不执行命令，不写 case.db、不写文件、不写 Audit。
* 每条结果必须保持 `advisory=true`、`confirmed_fact=false`，只作为上下文线索，不自动生成 confirmed fact。
* 结果必须有明确边界：`limit` 和 `snippet_chars` 受上限约束。
* 只读取当前 `cases/<case_id>/` 下 allowlist artifact；跳过 `.env`、`config/local.env`、secret、token、password、api key 等 credential-looking 路径或内容。
* Initial Full-Access Prototype 仍不默认脱敏普通证据内容；credential hygiene 只用于避免 API key / token 泄露到 RAG context。

## 4. MiniMax 云端 LLM 接入

P0 使用 MiniMax 云端 LLM。

配置要求：

* API Key 环境变量：`MiniMax_API_KEY`
* Anthropic-compatible base URL：`https://api.minimaxi.com/anthropic`
* 默认模型：`MiniMax-M3`
* 参考文档：https://platform.minimaxi.com/docs/api-reference/text-anthropic-api

实现时可以使用 Anthropic-compatible SDK 或直接 HTTP 调用。代码中不得硬编码 API Key。

API Key 读取顺序：

1. 优先读取系统环境变量 `MiniMax_API_KEY`。
2. 如果系统环境变量不存在，再读取 `config/local.env`。
3. 如果仍不存在，UI 提示用户配置 `MiniMax_API_KEY`。

P0 假设用户已经在系统环境变量中配置 `MiniMax_API_KEY`。应用只检测变量是否存在，不在 UI、日志、报告或错误信息中显示密钥值。

### 4.1 P0 Case-aware Recommendations 当前实现

P0 已实现 Case-aware Recommendations 只读建议链路：

* 后端通过 `build_case_status(runtime, case_id)` 构造当前案件上下文，对 MiniMax 发起单次 advisory 调用。
* 结果持久化到案件工作区 `cases/<case_id>/ai/recommendations/`，同时返回 JSON / Markdown 的绝对路径和相对 `TRACEUSB_HOME` 路径。
* `confirmed_facts` 只由后端从 case.db deterministic 生成；即使 LLM 返回该字段也会被丢弃。
* LLM 返回的 `evidence_refs` 必须过滤为当前案件已存在 Evidence ID，非法引用进入 `warnings`。
* P0 不自动写 Graph / Task，不把 AI 推断升级为最终事实。
* P1 起可选启用 `use_evidence_pack`，把 compact Evidence Pack 注入 Recommendations prompt；默认关闭，且 Evidence Pack 仍为 advisory / not confirmed。

## 5. 多 Agent 分工

MVP 可以先实现为一个 AI Orchestrator，但设计上按以下角色划分。

### Intake Agent

负责理解通报文件、客户背景、事件概述。

### Evidence Agent

负责总结证据、提取关键实体、判断证据强弱。

### Graph Agent

负责更新图谱、合并重复线索、创建任务节点。

### Task Agent

负责判断下一步任务、任务优先级、阻塞恢复。

### Command Agent

负责生成 Windows 命令、读取执行结果、判断是否需要继续执行后续命令。

### Report Agent

负责生成阶段性汇报和最终报告草稿。

### Safety Agent

后续产品化阶段再启用。Initial Full-Access Prototype 阶段不以 Safety Agent 阻止命令执行。

## 6. 上下文管理原则

不要依赖单次对话上下文保存案件状态。

案件状态必须落盘：

* 图谱落盘
* 证据落盘
* 任务状态落盘
* AI 摘要落盘
* 阻塞原因落盘
* 问题清单落盘
* 命令历史落盘
* 命令输出摘要落盘
* AI Direct Command context packet 落盘

AI 每次分析时，应从案件数据库和 RAG 检索中恢复上下文。

### 6.1 AI Direct Command Context Packet

P1 起，`POST /api/ai/direct-command-loop` 在每次 Agent Loop 结束时额外保存 deterministic context packet：

* 保存位置：`cases/<case_id>/ai/context/AICTX-*.json`。
* 返回字段：`context_packet.context_id`、`abs_path`、`rel_path`、`sha256` 和 `audit.action_type=ai.context.saved`。
* Packet 记录 `objective`、`status`、`max_steps`、`steps`、`summary`、`progress_note` 和 `evidence_ids`。
* `reason` 会规范化为 `ai_reason`，`summary` / `next_steps` / `ai_reason` 必须标记为 advisory fields。
* Context packet 是 AI 恢复和人工 review 用 artifact，不创建 EvidenceRecord，不写 Graph / Task / confirmed fact。
* 读取接口只读，不调用 MiniMax，不执行命令，不引入命令限制、审批或默认脱敏。

### 6.2 Customer Request Pack Context Artifact

P1 Customer Request / Interview Pack v1 提供 deterministic 客户询问清单 artifact，用于 AI 和人工恢复 blocker 上下文。

该 artifact 来自当前 Case Status、Task 和 Graph read service，不调用 MiniMax，不重写客户措辞，不执行命令。JSON 保存 `schema_version=traceusb.customer_request_pack.v1`、summary counts、request items、side effects 和 warnings；Markdown 用于现场人员直接阅读或复制给客户。

Request Pack 中的问题只表示当前调查缺口，不能作为 confirmed fact。每个 item 必须保持 `advisory=true`、`confirmed_fact=false`，并通过 `source_ref` / `task_id` / Evidence ID 回溯到当前 blocker 或 Task。

### 6.3 Blocker Recovery Link Context Artifact

P1 Customer Reply Import / Blocker Recovery v1 保存 deterministic blocker recovery link artifact，用于 AI 和人工恢复上下文。该 artifact 记录 reply Evidence、目标 blocker Task、可选 Request Pack item 和 resume hint。

该 artifact 不调用 MiniMax，不执行命令，不写 Graph / Task / EvidenceRecord / Command / confirmed fact。`resume_hint` 是 advisory，Task 状态变化必须通过既有 Task transition endpoint 显式完成。

### 6.4 Evidence Pack Prompt Context

AI Recommendations 和 AI Direct Command Agent Loop 可通过 `use_evidence_pack=true` 显式注入 Evidence Pack context。

规则：

* 默认不注入 Evidence Pack，保持既有 prompt 行为。
* `evidence_pack_query` 为空时，Recommendations 使用 `focus`，Direct Command 使用 `objective` 作为查询。
* 注入内容使用 compact JSON，仅包含 source refs、Evidence IDs、matched terms、bounded snippet 和 side effects。
* Evidence Pack context 不写入 `confirmed_facts`，不自动创建 Graph / Task，不改变 AI Direct Command 的命令执行策略。
* 检索 side effects 必须持续为 `writes_case_db=false`、`writes_files=false`、`writes_audit=false`、`calls_llm=false`、`executes_commands=false`。

## 7. 本模块验收标准

1. AI 能基于导入的通报 IP 找出相关日志命中。
2. AI 能判断当前证据是否足够定位涉事主机。
3. AI 能在证据不足时生成客户询问清单。
4. AI 能推荐下一步 Playbook，也能直接生成并执行 Windows 命令。
5. AI 输出必须引用 evidence_id。
6. AI 不得把待验证假设写成最终事实。
7. AI 命令执行记录必须落盘。
8. 案件关闭后重新打开，AI 能基于落盘数据和命令历史继续分析。
9. MiniMax API Key 必须从 `MiniMax_API_KEY` 读取。
10. Agent Loop 必须保存可读 context packet，并通过 `GET /api/cases/{case_id}/ai/contexts` 和 `GET /api/cases/{case_id}/ai/contexts/{context_id}` 回读。
11. Evidence Pack retrieval 可以按 IOC 检索当前 Case context，结果 deterministic、bounded、advisory / not confirmed、无 Graph / Task / Evidence / Command / Audit 副作用，并可选择性注入 Recommendations 和 Direct Command prompt。

---
