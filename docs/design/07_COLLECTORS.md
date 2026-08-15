# 07_COLLECTORS.md：Windows、Linux、日志采集器设计

## 1. 采集器总原则

采集器在 Initial Full-Access Prototype 阶段负责授权环境内的全权限信息采集、命令执行结果采集和原始证据保存。
本阶段不提前限制采集范围，也不默认脱敏输出。

采集器必须做到：

* 输出原始结果
* 输出解析结果
* 输出采集日志
* 输出哈希
* 不隐藏执行痕迹
* 记录执行命令
* 保存 stdout / stderr / exit code

## 2. Windows 采集器

Windows 采集器是 P0 优先目标，需要兼容 Windows 10 / Windows 11，并支持：

* 主机信息采集
* 网络连接采集
* 进程信息采集
* 服务信息采集
* 启动项采集
* 计划任务采集
* 事件日志导出
* 文件签名与哈希采集
* 可疑路径检查
* AI Direct Command 执行结果采集
* PowerShell / cmd 执行记录采集

重点关注：

* 临时目录运行程序
* 用户目录异常可执行文件
* 伪装系统进程名
* 无签名程序
* 非标准路径服务
* 与通报 IP 通信的进程
* 可疑启动项
* 可疑计划任务

P0 Persistence Analyzer 支持直接消费 Windows Quick Triage 已落盘的持久化 Evidence，以及内置 scenario fixture 中的受控 source_type：

* `windows_services`
* `windows_startup_commands`
* `windows_run_keys`
* `windows_scheduled_tasks`

这些采集结果先作为原始 Evidence 保存并保留 hash / Evidence ID。Analyzer 只做解析、preview 和可选 commit，不新增命令执行路径。Confirmed persistence Graph 写入必须引用 Evidence ID，并且必须匹配当前 Graph 中已存在的 IOC `ClueNode` 或 evidence-backed `ProcessNode`；heuristic suspicious finding 只能进入 Hypotheses。

Codex-derived Runtime 另提供只读 typed Tool `persistence_analyze`。它只消费
1–8个显式current-Case canonical persistence Evidence，不扫描全Case、不读取
Graph或Quick Triage Command output。可选query hints仅接受canonical
IPv4/domain/process name/SHA256；exact observation与heuristic hypothesis均保持
`advisory=true`、`confirmed_fact=false`。Runtime path使用shared strict UTF-8-SIG
bounded reader，返回Coverage与有限Evidence record anchors，不返回raw record、
完整command、user、path/location或Evidence filesystem path，也不调用上述
commit路径。完整契约见`37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md`。

Windows Event JSON/CSV export导入为`windows_event_log` Evidence后，Codex-derived
Runtime可通过只读typed Tool `windows_event_analyze`做strict scoped analysis。
该Tool只消费1–8个显式current-Case Evidence，可按0–32个Event ID hints做exact
query observation，并仅在Event ID与provider/channel context同时匹配时生成有限
candidate category。它不解析locale-dependent Message/XML，不返回username、SID、
IP、path、command或RecordId，不读取derived Timeline artifact，也不转换native
`.evtx`、不执行PowerShell/`Get-WinEvent`。完整契约见
`38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md`。

## 3. Linux 采集器

Linux 采集器暂列为后续阶段，P0 先支持导入 Linux 日志和已有采集结果。后续 Linux 采集器需要支持：

* 主机信息采集
* 网络连接采集
* 进程信息采集
* systemd 服务采集
* crontab 采集
* 用户与登录记录采集
* SSH 配置与 authorized_keys 元数据采集
* auth.log / secure / syslog / messages 采集
* Web 服务日志路径发现

重点关注：

* 异常外连
* 异常监听端口
* 可疑进程路径
* Web 服务用户启动 shell 或异常命令
* 异常 cron
* 异常 SSH 登录
* 暴力破解痕迹
* 近期新增 Web 文件

P1 Linux Quick Triage Analysis v1 先实现离线分析层，不实现 Linux live collector。该能力只消费已经导入为 Evidence 的 Linux 采集结果或客户导出文本：

* `linux_processes`
* `linux_network`
* `linux_cron`
* `linux_systemd`
* `auth_log`

v1 支持解析 `ps aux`、`ss -tulpen` / `ss -tunap`、`netstat -tunap`、`crontab -l`、`systemctl list-unit-files` / unit snippets 和标准 SSH `auth.log` 行。Preview 不写入文件、Audit、Graph、Task、Command 或 EvidenceRecord；Commit 只写 `derived/linux-triage/` artifact 和 `linux_triage_analysis.committed` audit。所有 finding / hypothesis 都是 `advisory=true`、`confirmed_fact=false`，必须保留 Evidence ID。

Codex-derived Runtime 另提供只读 typed Tool `linux_triage_analyze`。它只消费
1–8 个显式 current-Case Linux/Auth Evidence；scope 包含 `auth_log` 时必须显式
提供 `assume_year`。Runtime path 与 Web scoped analyzer 共享 strict UTF-8-SIG、
2 MiB/5000-line bounded reader，返回 Coverage、bounded finding/hypothesis 和
Evidence line anchors，不返回 raw observation、完整 command、username 或
Evidence filesystem path，不调用上述 Commit 路径。完整契约见
`36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md`。

明确延后：

* SSH / remote shell / remote agent
* Linux 命令执行或采集器调度
* LLM 分析
* confirmed compromise 结论
* Graph / Task / Command / EvidenceRecord 写入

## 4. 日志采集器

日志采集器用于用户手动导入或从授权路径读取日志。

支持：

* 防火墙日志
* 路由器日志
* NAT 日志
* WAF 日志
* VPN 日志
* 堡垒机日志
* IDS / IPS 日志
* EDR 告警导出
* Web 访问日志
* 系统日志

## 5. 本模块验收标准

1. Windows 快速采集可以在 Windows 10 / Windows 11 测试主机上运行并生成结果。
2. AI Direct Command 可以在 Windows 10 / Windows 11 上执行并保存输出。
3. 所有采集输出均写入案件目录。
4. 所有采集结果均生成 EvidenceNode。
5. 采集器执行耗时、返回状态、输出路径必须记录。
6. 当权限不足时，系统应提示缺少权限；用户可选择以管理员方式重新运行 TraceUSB。
7. Linux 快速采集不作为 P0 阻断项。

---
