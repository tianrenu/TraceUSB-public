# 02_SYSTEM_ARCHITECTURE.md：系统总体架构

## 1. 总体架构

TraceUSB 由以下核心层组成：

1. 启动层 Launcher
2. 案件工作区 Case Workspace
3. 证据仓库 Evidence Store
4. Playbook 与命令执行引擎 Playbook & Command Execution Engine
5. 采集器 Collectors
6. 日志导入与解析层 Log Import & Parser
7. 案件图谱 Graph Engine
8. 任务调度器 Task Scheduler
9. AI 调度器 AI Orchestrator
10. RAG 检索层 Retrieval Layer
11. 报告生成器 Report Generator
12. 审计与原始证据层 Audit & Raw Evidence Layer
13. 用户界面 UI

## 1.1 技术栈基线

P0 采用本地 Web 应用架构，对外呈现为 Windows 软件体验：

* Launcher：`TraceUSB.exe`，负责检查环境、启动后端、打开本地 UI。
* Backend：Python + FastAPI。
* Frontend：React + Vite + TypeScript。
* UI 组件：Ant Design。
* Graph UI：React Flow。
* Chart / Timeline：ECharts。
* Command Console：xterm.js 或自定义 Console Panel。
* Database：SQLite。
* AI Orchestrator：P0 自研轻量 orchestrator，后续可迁移 LangGraph。
* LLM：MiniMax Anthropic-compatible API，环境变量 `MiniMax_API_KEY`。
* Packaging：P0 先脚本启动，随后用 PyInstaller 生成 `TraceUSB.exe`，后续可用 Tauri 做桌面壳。

## 2. 推荐运行形态

TraceUSB 推荐运行在移动 SSD 中，而不是普通小容量 U 盘。

原因：

* 日志和证据文件体积可能很大
* 需要高频写入
* 需要加密存储
* 需要更好的稳定性
* 需要保存多个案件工作区

但产品仍应兼容普通 U 盘运行，只是需要提醒容量和性能风险。

P0 默认并固定使用当前 `TRACEUSB_HOME/cases/` 作为案件工作区。Settings 只允许从当前 `TRACEUSB_HOME/cases/` 下的已有案件中选择并持久化 Active Case，不在 P0 运行时切换外部 cases_root。后续产品化阶段若重新引入外部工作区选择，需要单独设计路径迁移、证据链恢复和安全边界。

## 3. 运行模式

系统应支持四种运行模式：

启动形态：

1. 用户双击 `TraceUSB.exe`。
2. 启动器检查是否以管理员权限运行。
3. 若未以管理员权限运行，UI 明确提示能力可能受限，并提供重启建议。
4. 启动器启动本地 FastAPI 后端。
5. 启动器自动打开浏览器访问本地 Web UI。

### 模式一：本机快速排查

插入目标 Windows 10 / Windows 11 主机后，运行本机快速取证和 AI Direct Command。

目标：

* 找网络连接
* 找可疑进程
* 找启动项
* 找服务
* 找登录痕迹
* 找关键日志
* 允许 AI 直接生成并执行 Windows 命令

### 模式二：日志导入分析

客户从防火墙、WAF、路由器、VPN、堡垒机、服务器导出日志后，直接导入 TraceUSB。

目标：

* 解析日志
* 识别字段
* 关联 IOC
* 提取实体
* 更新案件图谱

### 模式三：图状调查调度

系统根据已有证据判断哪些线索可继续推进，哪些线索需要挂起，哪些线索需要客户补充资料。

目标：

* 多线索并行推进
* 阻塞节点休眠
* 信息补充后恢复
* 重复线索合并
* 高价值任务优先

### 模式四：报告与证据导出

在阶段性或最终处置时，生成报告草稿和证据清单。

目标：

* 输出事件经过
* 输出证据链
* 输出攻击路径候选
* 输出待验证项
* 输出整改建议

## 4. 总体数据流

数据流如下：

1. 用户新建案件
2. 用户导入通报文件、客户资料、拓扑图、资产表或日志
3. 系统生成证据编号和哈希
4. 解析器提取实体和事件
5. 案件图谱更新节点和关系
6. AI 调度器读取案件图谱和证据摘要
7. AI 判断证据充分性
8. AI 生成下一步行动建议
9. AI 执行 Playbook、AI Direct Command 或用户补充资料
10. 新证据再次进入案件图谱
11. 循环推进
12. 输出报告

## 5. 本模块验收标准

1. 系统可以在移动介质目录中完整运行。
2. 系统可以新建、打开、恢复案件。
3. 系统可以在不同主机之间移动后恢复上次案件状态。
4. 系统断电或异常退出后，不应损坏已采集证据。
5. 系统可以展示当前案件中所有线索、任务、证据和假设。
6. 系统可以生成下一步建议，并能在 Initial Full-Access Prototype 阶段直接执行 Windows 命令。
7. `TraceUSB.exe` 可以启动本地后端并自动打开浏览器 UI。
8. 系统默认提醒管理员权限运行，并在普通权限下提示能力差异。

---
