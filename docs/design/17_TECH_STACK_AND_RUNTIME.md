# 17_TECH_STACK_AND_RUNTIME.md：技术栈与运行形态

## 1. 产品交付形态

TraceUSB P0 采用本地 Web 应用架构，但交付上表现为 Windows 软件。

用户体验目标：

1. 用户双击 `TraceUSB.exe`。
2. 启动器自动检查环境和权限。
3. 启动器启动本地后端服务。
4. 启动器自动打开浏览器访问本地 Web UI。
5. 用户在浏览器 UI 中完成案件、证据、命令、AI 分析和报告工作。

P0 接受浏览器 UI。后续产品化阶段可使用 Tauri 包装为独立桌面窗口。

## 2. 推荐技术栈

### Backend

* Python
* FastAPI
* Uvicorn
* SQLModel 或 SQLAlchemy + Pydantic
* SQLite

### Frontend

* React
* Vite
* TypeScript
* Ant Design
* React Flow
* ECharts
* xterm.js 或自定义 Console Panel

### AI

* MiniMax Anthropic-compatible API
* API Key：`MiniMax_API_KEY`
* Base URL：`https://api.minimaxi.com/anthropic`
* 默认模型：`MiniMax-M3`
* P0 自研轻量 Orchestrator
* 后续可接 LangGraph

MiniMax API Key 读取顺序：

1. 系统环境变量 `MiniMax_API_KEY`
2. `config/local.env`
3. UI 配置提示

UI 只能显示“已配置 / 未配置”，不能显示 API Key 明文。

### Packaging

* P0 开发期：脚本启动
* P0 交付期：PyInstaller 生成 `TraceUSB.exe`
* 后续：Tauri 桌面壳

P0 便携打包详见 [21_PORTABLE_PACKAGING.md](21_PORTABLE_PACKAGING.md)。

当前 release 阶段判断和外部 handoff 缺口以 `docs/dev/CURRENT_STATE.md` 与 `docs/dev/ROADMAP.md` 为准。P1 full release-candidate 已有本机 tests / smoke / relocation / simulated media evidence，但真实 SSD / 跨主机验证必须由操作员在真实介质和目标 Windows 主机上执行后才能声明完成。

运行时目录要求：

* 正式移动硬盘包必须包含 Python runtime。
* 推荐路径为 `runtime/python/python.exe`。
* 开发 smoke 可使用 `runtime/python/Scripts/python.exe`。
* 启动器必须优先根据自身位置确认 `TRACEUSB_HOME`，不能根据开发机盘符推断。
* 发布包不得包含真实 `MiniMax_API_KEY`，只允许包含 `config/local.env.example`。

## 3. 进程结构

P0 运行时建议包含：

1. Launcher 进程：`TraceUSB.exe`
2. Backend 进程：FastAPI / Uvicorn
3. Browser UI：系统默认浏览器
4. Command Worker：由后端管理的 PowerShell / cmd 子进程

## 4. 管理员权限策略

P0 默认提示用户以管理员权限运行。

如果当前不是管理员权限：

* 系统继续运行。
* UI 显示“当前为普通权限”。
* 命令执行和 Windows Quick Triage 页面提示部分能力可能受限。
* UI 提供“以管理员权限重启”的操作入口或文字指引。

## 5. AI Direct Command Agent Loop

P0 支持连续多步 AI Direct Command。

默认限制：

* 最大步数：10 步。
* 每一步命令都必须落盘。
* 每一步 stdout / stderr 都必须完整保存。
* 每一步都生成或关联 evidence_id。
* 达到最大步数后停止并生成阶段性总结。

## 6. 工作区策略

当前案件根目录：

* `TRACEUSB_HOME/cases/`

P0 当前固定案件根目录为 `TRACEUSB_HOME/cases`。Settings 可选择并持久化当前 `active_case_id`，但不在运行时切换 `TRACEUSB_HOME`，也不挂载 `TRACEUSB_HOME` 外部的 cases_root。后续产品化阶段若重新引入外部工作区选择，需要单独设计路径迁移、证据链恢复和安全边界。

运行时 UI 上下文保存到 `TRACEUSB_HOME/config/runtime_settings.json`，P0 仅保存 `active_case_id` 和最近案件 ID，不保存密钥、token、命令输出策略或任意可执行配置。

## 6.1 盘符与路径策略

TraceUSB 运行在移动硬盘上，不能假设盘符固定。移动硬盘在不同主机上可能是 `D:`、`E:`、`F:` 或其他盘符。

启动器必须在启动时根据 `TraceUSB.exe` 所在目录确认当前绝对根目录：

* `TRACEUSB_HOME`：当前移动硬盘中的 TraceUSB 根目录，例如 `E:\TraceUSB`
* `TRACEUSB_CASE_DIR`：当前案件目录，例如 `E:\TraceUSB\cases\CASE-20260624`

命令执行记录必须同时保存绝对路径和相对路径：

* 绝对路径用于当前运行时 UI 打开文件、审计展示和报告引用。
* 相对路径用于移动硬盘盘符变化后的案件恢复。

示例：

* `stdout_abs_path = E:\TraceUSB\cases\CASE-20260624\evidence\commands\CMD-0001.stdout.txt`
* `stdout_rel_path = cases\CASE-20260624\evidence\commands\CMD-0001.stdout.txt`

当移动硬盘盘符变化时，系统用新的 `TRACEUSB_HOME` 加上 `stdout_rel_path` 重新计算当前绝对路径。

## 7. 命令输出策略

命令输出可能很大，因此采用“完整落盘 + UI 摘要展示”。

必须完整落盘：

* command text
* stdout
* stderr
* exit code
* started_at
* finished_at
* working_directory
* `traceusb_home_abs`
* `case_dir_abs`
* stdout / stderr / evidence 的绝对路径
* stdout / stderr / evidence 的相对路径
* environment summary
* output SHA256

UI 默认展示：

* stdout 前后片段
* stderr 前后片段
* 原始输出文件路径
* evidence_id

## 8. 本模块验收标准

1. `TraceUSB.exe` 可以启动后端服务。
2. 启动器可以自动打开浏览器 UI。
3. UI 可以显示管理员权限状态。
4. UI 可以显示 MiniMax 配置状态。
5. UI 可以显示当前 `TRACEUSB_HOME/cases` 并选择 Active Case。
6. AI Direct Command 支持最多 10 步连续执行。
7. 命令 stdout / stderr 原文完整落盘，UI 展示摘要和文件入口。
8. 命令记录同时保存运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。

---
