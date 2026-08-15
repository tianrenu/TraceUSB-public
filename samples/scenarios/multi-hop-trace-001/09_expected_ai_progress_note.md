# AI 阶段推进记录样例

## 当前进展

已从通报文件中提取境外 IOC `203.0.113.23`，并在边界防火墙日志中发现客户公网出口 `203.0.113.10` 与该 IOC 存在 HTTPS 通信。

防火墙日志最初只能定位到内侧源地址 `10.10.0.1`。资产表显示该地址是路由器 `RTR-HQ-EDGE` 的接口，因此不能直接判定路由器本身是涉事主机。

客户补充 NAT 日志后，已将 `10.10.0.1:49812/49844/49901` 回溯到下游主机 `192.168.50.23`。DHCP 清单显示该主机为 `WIN-FIN-023`，用户为 `finance01`。

Windows 采集样例显示 `WIN-FIN-023` 上存在进程 `svhost.exe`，路径为 `C:\Users\finance01\AppData\Roaming\svhost\svhost.exe`，签名状态为 unsigned，并与 `203.0.113.23:443` 存在连接。

## 已证实事实

* `203.0.113.23` 是通报 IOC。
* `203.0.113.10` 是客户公网出口 IP。
* `10.10.0.1` 是路由器 `RTR-HQ-EDGE` 的接口。
* NAT 日志将该通信回溯到 `192.168.50.23`。
* `192.168.50.23` 对应主机 `WIN-FIN-023`。
* `WIN-FIN-023` 存在 unsigned 进程 `svhost.exe` 与 IOC 通信。

## 当前判断

`WIN-FIN-023` 是当前阶段最值得优先调查的涉事主机候选。`svhost.exe` 路径异常且未签名，具备较高可疑性，但仍需要进一步采集文件详情、启动项、计划任务和事件日志确认持久化与执行来源。

## 当前瓶颈

尚未采集：

* `svhost.exe` 文件元数据和 hash 校验结果。
* `WIN-FIN-023` 启动项。
* `WIN-FIN-023` 计划任务。
* PowerShell / Security / TaskScheduler 事件日志。

## 下一步建议

1. 对 `WIN-FIN-023` 执行 Windows Persistence Triage。
2. 采集 `C:\Users\finance01\AppData\Roaming\svhost\svhost.exe` 的文件属性、hash 和签名信息。
3. 导出 `WIN-FIN-023` 在 2026-06-24 01:30 至 03:00 的 Security、PowerShell、TaskScheduler 相关事件。
4. 根据新证据更新图谱和当前判断。

