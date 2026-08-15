# 01_PRODUCT_BOUNDARY.md：产品边界与安全原则

## 1. 当前阶段原则

TraceUSB 当前处于 Initial Full-Access Prototype 阶段。

本阶段目标不是先做受限工具，而是先做出权限充分、能力完整、可观察、可迭代的应急溯源原型。产品应允许 AI 在授权测试或授权现场环境中调用本机能力、执行 Windows 命令、读取原始证据，并把执行结果纳入案件证据链。

后续产品化阶段再根据真实场景做减法，包括命令白名单、审批流、脱敏、云端数据策略和高危动作限制。

## 2. 授权前提

所有案件仍然应记录基本授权背景：

* case_id
* 操作人
* 目标主机或日志源
* 客户或测试环境说明
* 执行时间
* 执行记录
* 输出文件
* SHA256 校验
* evidence_id

初始原型不因授权字段缺失而阻止功能验证，但 UI 应尽量引导用户填写这些信息，方便后续审计和报告生成。

## 3. AI 执行边界

Initial Full-Access Prototype 阶段，AI 可以：

1. 读取案件图谱。
2. 读取已采集证据和原始日志。
3. 检索历史资料、拓扑、访谈记录、日志摘要。
4. 判断当前证据是否充分。
5. 生成下一步行动建议。
6. 推荐或执行 Playbook。
7. 生成并执行 Windows 系统命令。
8. 读取命令 stdout、stderr、exit code 和输出文件。
9. 将命令执行结果写入 EvidenceNode。
10. 使用 MiniMax 云端 LLM 进行分析和总结。

本阶段不实现命令白名单、不限制命令类型、不默认脱敏命令输出。

## 4. 动作模式

### 模式 A：Playbook 执行

Playbook 仍用于沉淀常见调查动作，例如 Windows Quick Triage、IOC Correlation、Boundary Log Import。

### 模式 B：AI Direct Command

AI Direct Command 是初始原型的核心能力。

它允许 AI 直接生成并执行 Windows 命令，用于快速探索、验证、采集和分析。

执行记录至少包含：

* command_id
* case_id
* generated_by
* command_text
* shell_type
* working_directory
* started_at
* finished_at
* exit_code
* stdout_path
* stderr_path
* evidence_id

### 模式 C：Manual Command

用户也可以手工输入命令执行。手工命令同样进入审计和证据链。

## 5. 数据与敏感信息策略

初始原型阶段：

1. 证据默认不脱敏。
2. UI 默认展示原始字段和原始命令输出。
3. 报告草稿默认引用原始证据内容。
4. 云端 LLM 可接收案件上下文和证据摘要。
5. 后续产品化阶段再加入脱敏开关、敏感字段标记和云端发送策略。

## 6. 本模块验收标准

1. AI 可以在 Windows 10 / Windows 11 主机上生成并执行命令。
2. 命令执行结果可以保存为 EvidenceNode。
3. 命令 stdout、stderr、exit code、执行耗时和输出路径可追踪。
4. 用户可以查看原始证据和未脱敏日志。
5. MiniMax API Key 从环境变量 `MiniMax_API_KEY` 读取。
6. UI 使用中文为主，保留 IOC、Playbook、Evidence、RAG、Task、Graph 等英文安全术语。
7. 系统仍能生成阶段性报告，并尽量把关键结论关联到 evidence_id。

---
