# Security Policy

## Supported status

TraceUSB 当前是 **Initial Full-Access Prototype / research preview**，不是默认安全的商业版本，也没有公开 Windows binary。

安全修复优先覆盖当前开发分支。项目尚未承诺稳定版本支持周期或安全补丁 SLA。

## Authorized use only

TraceUSB 面向获得明确授权的 Windows 10 / 11 事件响应、证据分析和本地实验环境。

当前原型允许 AI 生成并执行 Windows 命令，且不做默认脱敏、命令白名单或完整商业审批 Gate。不要把它用于：

- 未经授权的第三方系统、账号、日志或网络；
- 不可信 prompt 或互联网公开服务；
- 无人值守客户主机；
- 需要默认数据最小化、商业隔离或强审批保证的生产环境。

商业高风险动作策略 5A 已确认但尚未实现；现有 conversational confirmation 不能被解释为完整商业安全控制。

## Report a vulnerability privately

优先使用本 GitHub repository 的 **Private vulnerability reporting / Security Advisory** 提交安全问题。

如果该入口尚未启用，请只创建一个不含技术细节和敏感数据的最小 Issue，请求 maintainer 建立私密沟通渠道。不要在公开 Issue、PR、Discussion、CI log 或截图中粘贴：

- API Key、token、password、private key 或 credential URL；
- 真实客户 Evidence、Case、日志、PCAP、主机名、用户名、IP 或机构名称；
- 可直接用于复现未修复漏洞的客户环境细节。

报告建议包含：

1. 受影响的 commit / component；
2. 前置条件和授权实验环境；
3. 最小 synthetic reproduction；
4. 影响范围；
5. 建议修复或缓解；
6. 是否已在其他地方公开。

在 maintainer 明确同意前，请不要公开未修复漏洞细节。

## Customer data and MiniMax

开源默认配置不假设客户已经授权云端处理。

真实客户数据只有在存在可追溯授权、有效 Case scope 和 deterministic pre-transmission check 时，才能向 MiniMax 发送当前调查所需片段。审计至少需要记录 provider、model、Case、Turn/Tool、Evidence/file refs、data category、byte bounds、hash、时间、authorization source 和 scope decision。

API Key、token、credential 和授权材料正文不得进入 prompt、UI、日志、报告或 Audit detail。

## Source and binary boundary

首次 GitHub 发布只公开源码。公开源码不表示以下能力已经完成：

- signed `TraceUSB.exe`；
- SmartScreen publisher reputation；
- reproducible Windows binary；
- 真实 SSD / cross-host verification；
- archive signing / tamper-proofing；
- commercial/default production readiness。

任何 Windows binary 必须通过独立 binary-readiness、code-signing、provenance、license 和 artifact hygiene Gate。

## Disclosure scope

Public-source readiness 的自动扫描不能证明不存在所有自定义格式 Secret、客户数据或许可证问题。repository visibility 仍需 current tree/full reachable history、GitHub remote refs、第三方许可证、素材和发布声明的人工复核，并由用户最终批准。
