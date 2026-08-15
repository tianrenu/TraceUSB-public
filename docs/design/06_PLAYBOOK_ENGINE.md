# 06_PLAYBOOK_ENGINE.md：Playbook 与命令执行引擎

## 1. 引擎作用

TraceUSB 初始原型同时支持两种执行方式：

1. Playbook：沉淀常见调查动作，便于复用、展示和报告。
2. AI Direct Command：允许 AI 直接生成并执行 Windows 命令，快速完成探索、采集和验证。

当前阶段不把 Playbook 白名单作为硬限制。Playbook 是推荐路径，不是唯一执行路径。

## 2. Playbook 元信息

每个 Playbook 至少包含：

* playbook_id
* name
* description
* supported_os
* risk_level
* requires_admin
* action_type
* expected_outputs
* parser
* evidence_category
* timeout
* resource_limit

## 3. AI Direct Command 元信息

每次 AI 命令执行至少记录：

* command_id
* case_id
* task_id
* generated_by
* prompt_context_id
* command_text
* shell_type：PowerShell / cmd
* working_directory
* traceusb_home_abs
* case_dir_abs
* started_at
* finished_at
* exit_code
* stdout_abs_path
* stderr_abs_path
* stdout_rel_path
* stderr_rel_path
* evidence_abs_path
* evidence_rel_path
* output_sha256
* evidence_id

## 4. MVP Playbook 列表

### Windows Quick Triage

目标：快速判断 Windows 主机是否存在明显可疑行为。

采集内容：

* 主机名
* 操作系统版本
* 当前用户
* IP 配置
* 路由表
* DNS 配置
* 网络连接
* 监听端口
* 进程列表
* 服务列表
* 启动项
* 计划任务
* 最近登录事件
* 基础安全日志摘要

P0 Persistence Analyzer 复用 Windows Quick Triage 已采集的持久化 Evidence，不在当前切片新增 Playbook 命令路径。Analyzer 消费服务、启动项、Run / RunOnce 和计划任务输出，执行 deterministic parsing，并把 high-confidence 且有现有 Graph 线索上下文的命中写入 Persistence Graph。仅由可疑路径、RunOnce、用户目录可执行文件或伪装进程名触发的 heuristic suspicious finding 只能作为 Hypothesis 展示，不能写成 confirmed Graph fact。

### Windows Persistence Triage

目标：检查常见持久化位置。

采集内容：

* Run / RunOnce
* 启动目录
* 服务自启动项
* 计划任务
* WMI 持久化线索
* 驱动与可疑路径
* 非 Microsoft 签名程序

### Windows EVTX Timeline

目标：将 Windows 事件日志转换为可分析时间线。

采集内容：

* Security
* System
* Application
* PowerShell
* TaskScheduler
* RDP 相关日志

### Boundary Log Import

目标：导入防火墙、WAF、IDS、VPN、堡垒机日志。

采集内容：

* CSV
* JSON
* TXT
* Excel 转换后的 CSV
* ZIP 日志包

### IOC Correlation

目标：将通报 IOC 与所有已导入证据进行关联。

输入：

* IP
* 域名
* URL
* 文件 hash
* 用户名
* 主机名

输出：

* 命中证据
* 命中时间
* 关联资产
* 关联任务
* 下一步建议

## 5. 本模块验收标准

1. Playbook 可以被 UI 选择执行。
2. Playbook 可以被 AI 推荐执行。
3. AI 可以绕过 Playbook，直接生成并执行 Windows 命令。
4. 命令执行结果自动保存为 EvidenceNode。
5. 执行结果生成 SHA256。
6. 执行失败时必须记录失败原因、exit code、stdout、stderr。
7. Windows 10 / Windows 11 上可以执行 PowerShell 和 cmd 命令。
8. 用户可以在 UI 中查看完整未脱敏命令和输出。
9. 命令输出必须保存到移动硬盘当前案件目录，并记录运行时绝对路径和相对路径。

---
