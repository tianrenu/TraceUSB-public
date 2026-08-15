# 13_MVP_SCOPE.md：MVP 范围与开发优先级

## 1. MVP 目标

MVP 目标是在 Windows 10 / Windows 11 上跑通一个真实的图状溯源闭环：

“通报 IOC 导入 → 边界日志命中 → 发现内网 IP → 判断资产不明 → 生成客户询问任务 → 导入补充资料 → 恢复任务 → 定位主机 → AI 执行 Windows 命令 / Windows Quick Triage → 生成 AI 阶段推进记录。”

## 2. P0 功能

必须优先完成：

1. 案件管理
2. 证据导入
3. 证据哈希
4. 审计日志
5. 通用 CSV / JSON 日志导入
6. IOC 提取
7. Windows Quick Triage
8. AI Direct Command
9. MiniMax 云端 LLM 接入
10. 案件图谱基础节点
11. 任务状态机
12. 阻塞与恢复机制
13. AI 下一步建议
14. AI 阶段推进记录生成
15. 本地 Web UI
16. `TraceUSB.exe` 启动器
17. 管理员权限状态提示
18. 面向内置 multi-hop trace 样例的最小 NAT Trace 回溯

## 2.1 P0 当前实现说明

通用 CSV / JSON 日志导入与 IOC 提取已按 P0 子集实现：

* 支持本机路径导入 CSV / JSON / TXT / LOG 文件。
* 支持手工粘贴文本并保存为案件 Evidence。
* 导入后生成 Evidence ID、SHA256、绝对路径、相对 `TRACEUSB_HOME` 路径和审计日志。
* IOC 提取覆盖 IPv4、域名、URL、MD5 / SHA1 / SHA256、邮箱。
* `firewall_log`、`router_nat`、`dhcp_inventory` 为 NAT Trace 受控 source_type，并校验必要 CSV 列。
* IOC 默认写入 Evidence notes 作为 candidate，不自动写 Graph / Task；人工确认后可升级为 Graph `ClueNode`。

P0 release-candidate 之后，以下能力已按 P1 增量切片实现并进入 `docs/design/22_P0_STATUS_MATRIX.md`：

* Browser File Upload Import v1
* ZIP Bundle Import v1
* Native EVTX Parser v1 与 Event-Level Timeline Parser v1
* Header Auto Detection / Mapping Preview Assist v1
* Rich Field Mapping Wizard deterministic transforms

这些实现仍不等同于完整产品化能力。true vendor-certified template library、AI column guessing、batch mapping、cross-case profile management、general scriptable ETL、Linux live collector / SSH remote triage 和 publication-grade report branding 仍属于后续增强。

AI 下一步建议已按 P0 子集实现：

* `POST /api/ai/recommendations` 基于当前案件状态发起单次 MiniMax advisory 调用。
* 已证实事实由后端 deterministic 重建，LLM 只生成 judgments、hypotheses、missing info、recommended tasks / commands 和 evidence_refs。
* 返回结果落盘为 JSON / Markdown，并记录相对 `TRACEUSB_HOME` 的 artifact path。
* P0 边界为只读 advisory，不自动写 Graph / Task，不引入审批、脱敏或命令限制。

## 3. P1 功能

第二阶段完成或继续增强：

1. EVTX 时间线解析
2. Web 日志专项分析
3. 多厂商字段映射与更完整的 NAT 回溯向导
4. 客户访谈模板
5. 图谱可视化
6. Linux Quick Triage
7. 本地 RAG
8. Word / PDF 报告

P1 实际完成状态以 [22_P0_STATUS_MATRIX.md](22_P0_STATUS_MATRIX.md) 的 `P1 增量能力矩阵` 为准；本节只保留阶段目标，不作为验收证据源。

## 4. P2 功能

后续增强：

1. 本地大模型推理
2. 多 Agent 分工
3. 厂商日志适配器
4. 威胁情报查询
5. Timesketch 兼容导出
6. 企业级规则更新
7. 多案件知识库

## 5. 暂不实现

MVP 不做：

* Linux 采集器完整实现
* 默认脱敏
* 命令白名单限制
* 强审批流
* 完整图数据库后端
* 大规模 SIEM 替代能力

## 6. 本模块验收标准

1. P0 功能可以形成完整演示链路。
2. 用户可以在 Windows 10 / Windows 11 上完成基本导入、采集、AI 命令执行、分析、报告。
3. AI 建议可以基于案件数据生成，而不是凭空猜测。
4. 阻塞任务可以挂起并恢复。
5. 报告可以体现证据链。
6. MiniMax API Key 可通过 `MiniMax_API_KEY` 环境变量读取。
7. 启动器可以打开本地 Web UI。
8. AI Direct Command 支持最多 10 步连续 Agent Loop。
9. 最小 NAT Trace 可以基于 firewall_log、router_nat、dhcp_inventory Evidence 定位下游主机，并保留 Evidence ID 链。

---
