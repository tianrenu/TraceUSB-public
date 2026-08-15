# 18_P0_DATABASE_SCHEMA.md：P0 SQLite 数据库字段设计

## 1. 目标

TraceUSB P0 使用 SQLite 保存案件、证据、AI Direct Command、任务、案件图谱和审计事件。数据库默认位于案件工作区，例如 `cases/CASE-20260624-001/case.db`。

本阶段是 Initial Full-Access Prototype，不在数据库层加入命令白名单、默认脱敏或审批阻断。数据库的核心职责是让调查过程可恢复、可审计，并保证关键结论能通过 `evidence_id` 回溯到原始证据或命令输出。

## 2. 表清单

### cases

案件主表。

| 字段 | 说明 |
| --- | --- |
| case_id | 主键，案件 ID |
| name | 案件名称 |
| customer_name | 客户名称，默认空字符串 |
| status | 案件状态，默认 `active` |
| case_dir_abs | 当前运行时案件目录绝对路径 |
| case_dir_rel | 相对 `TRACEUSB_HOME` 的案件目录路径 |
| created_at | UTC 创建时间 |
| updated_at | UTC 更新时间 |

### evidence

证据表。每条证据必须能定位原始保存文件、哈希和来源。

| 字段 | 说明 |
| --- | --- |
| evidence_id | 主键，证据 ID |
| case_id | 案件 ID，建立索引 |
| source_type | 来源类型，例如 `bulletin`、`firewall_log`、`command_output` |
| original_filename | 导入前或生成前文件名 |
| stored_abs_path | 当前运行时证据文件绝对路径 |
| stored_rel_path | 相对 `TRACEUSB_HOME` 的证据文件路径 |
| sha256 | 原始证据 SHA256 |
| size | 文件大小，单位 byte |
| parser_status | 解析状态，默认 `pending` |
| related_task_id | 可选关联任务 ID |
| related_command_id | 可选关联命令 ID |
| created_at | UTC 创建时间 |
| notes | 备注，默认空字符串 |

### commands

AI Direct Command 与 Playbook 命令执行记录表。命令 stdout / stderr 原文必须完整落盘，本表同时保存绝对路径和相对 `TRACEUSB_HOME` 的路径。

| 字段 | 说明 |
| --- | --- |
| command_id | 主键，命令 ID |
| case_id | 案件 ID，建立索引 |
| task_id | 可选关联任务 ID |
| generated_by | 命令来源，默认 `ai_direct_command` |
| prompt_context_id | 可选 AI prompt/context ID |
| command_text | 实际执行命令原文 |
| shell_type | shell 类型，默认 `powershell` |
| cwd_abs | 当前运行时工作目录绝对路径 |
| cwd_rel | 相对 `TRACEUSB_HOME` 的工作目录路径 |
| traceusb_home_abs | 当前运行时 `TRACEUSB_HOME` 绝对路径 |
| case_dir_abs | 当前运行时案件目录绝对路径 |
| stdout_abs_path | stdout 原文文件绝对路径 |
| stderr_abs_path | stderr 原文文件绝对路径 |
| stdout_rel_path | stdout 原文文件相对路径 |
| stderr_rel_path | stderr 原文文件相对路径 |
| evidence_abs_path | 命令关联证据文件绝对路径 |
| evidence_rel_path | 命令关联证据文件相对路径 |
| output_sha256 | stdout / stderr / evidence 输出摘要或组合输出 SHA256 |
| exit_code | 可选退出码 |
| started_at | 可选 UTC 开始时间 |
| finished_at | 可选 UTC 结束时间 |
| evidence_id | 可选关联证据 ID |

### tasks

图状任务调度表。

| 字段 | 说明 |
| --- | --- |
| task_id | 主键，任务 ID |
| case_id | 案件 ID，建立索引 |
| title | 任务标题 |
| status | 任务状态，默认 `ready` |
| priority | 优先级，默认 50 |
| blocker_reason | 阻塞原因，默认空字符串 |
| related_evidence_id | 可选关联证据 ID |
| source | Task 来源，默认 `manual` |
| source_ref | 来源引用，例如 AI Recommendation artifact 相对路径，默认空字符串 |
| created_at | UTC 创建时间 |
| updated_at | UTC 更新时间 |

### graph_nodes

案件图谱节点表。

| 字段 | 说明 |
| --- | --- |
| node_id | 主键，节点 ID |
| case_id | 案件 ID，建立索引 |
| node_type | 节点类型，例如 `ClueNode`、`AssetNode`、`EvidenceNode`、`TaskNode`、`HypothesisNode`、`QuestionNode` |
| label | 节点显示名称 |
| status | 节点状态，默认 `active` |
| properties_json | 节点扩展属性 JSON，默认 `{}` |

### graph_edges

案件图谱关系表。

| 字段 | 说明 |
| --- | --- |
| edge_id | 主键，关系 ID |
| case_id | 案件 ID，建立索引 |
| source_node_id | 起点节点 ID |
| target_node_id | 终点节点 ID |
| edge_type | 关系类型，例如 `evidence_supports_hypothesis`、`task_collects_evidence` |
| evidence_id | 可选支撑证据 ID |

### audit_events

审计事件表。P0 可以把动作细节存入 `details_json`，例如 command_id、stdout/stderr 路径、exit_code、evidence_id、输入输出摘要等。

| 字段 | 说明 |
| --- | --- |
| audit_id | 主键，审计事件 ID |
| case_id | 可选案件 ID，建立索引 |
| action_type | 动作类型，例如 `evidence.imported`、`command.finished`、`task.blocked` |
| target | 动作目标，默认空字符串 |
| details_json | 动作详情 JSON，默认 `{}` |
| created_at | UTC 创建时间 |

## 3. 证据链约束

1. 证据、命令输出、报告引用和关键图谱关系应优先保存 `evidence_id`。
2. AI 生成的假设不能直接写成最终事实；确认类结论必须能通过 `evidence_id` 回溯到 `evidence` 记录。
3. 命令输出必须保存 stdout / stderr 原文路径，且同时保存运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径，用于移动硬盘盘符变化后的案件恢复。

## 4. P0 实现说明

1. SQLite engine helper 显式设置 `check_same_thread=False`，以适配 FastAPI / Uvicorn 请求处理和后台任务可能跨线程使用连接的运行方式。
2. 模型层把 `properties_json` 和 `details_json` 暂时作为字符串保存。P0 不在 SQLModel 字段上强加 JSON 校验，后续由服务层或 API 层在写入前负责 JSON 有效性校验。
3. Task 表增加 `source` 和 `source_ref` 字段。`source` 默认 `manual`，P0 可取 `manual`、`ai_recommendation`、`graph_node`、`nat_trace`。旧 SQLite case.db 通过最小 idempotent `ALTER TABLE` 兼容 helper 添加缺失列，不在本阶段引入通用迁移框架。
