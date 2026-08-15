# 19_WINDOWS_DIRECT_COMMAND_EXECUTOR.md：Windows AI Direct Command 执行器

## 1. 目标

本模块实现 TraceUSB P0 的 Windows AI Direct Command 执行器。

执行器负责在当前进程权限下执行 AI 生成的 Windows 命令，并把命令原文、stdout、stderr、exit code、路径、hash、evidence_id 和审计事件完整保存到当前案件工作区。

当前阶段是 Initial Full-Access Prototype：

* 不做命令白名单。
* 不做危险命令限制。
* 不做默认脱敏。
* 不做审批阻断。
* 只校验 `shell_type` 是否为当前支持的执行器类型。

## 2. 支持的 shell

P0 支持：

* `powershell`
* `cmd`

PowerShell 调用方式：

* `powershell -NoProfile -ExecutionPolicy Bypass -Command <command_text>`

cmd 调用方式：

* `cmd /c <command_text>`

命令是否成功由子进程 `exit_code` 表示。非零 exit code 不抛异常，仍必须保存 stdout、stderr 和命令记录。

## 3. cwd 规则

默认 `cwd` 为当前案件目录：

* `TRACEUSB_HOME/cases/<case_id>`

调用方可显式传入 `cwd`。

记录字段：

* `cwd_abs`：当前运行时工作目录绝对路径。
* `cwd_rel`：当 `cwd_abs` 位于 `TRACEUSB_HOME` 下时，保存相对 `TRACEUSB_HOME` 的 `/` 分隔路径。
* 当 `cwd_abs` 不在 `TRACEUSB_HOME` 下时，`cwd_rel` 为空字符串。

不存在或不是目录的 `cwd` 属于 setup path error，应抛异常，不执行命令。

## 4. 输出保存

每条命令的输出统一保存到：

* `cases/<case_id>/evidence/commands/`

文件命名：

* `<command_id>.stdout.txt`
* `<command_id>.stderr.txt`
* `<command_id>.evidence.json`

`command_id` 只允许安全文件名字符：

* 正则：`^[A-Za-z0-9_.-]+$`
* 不允许包含 `/` 或 `\`
* 不允许为 `.` 或 `..`

执行器必须对 stdout、stderr、evidence JSON 目标路径执行 `resolve()` 后的 containment check，确认目标路径仍位于 `evidence/commands/` 下。

写入前必须检查目标文件不存在。重复 `command_id` 不允许覆盖既有 stdout、stderr 或 evidence JSON，应抛 `FileExistsError`。

setup validation 顺序：

1. 校验 `shell_type`。
2. 校验 `command_id`。
3. 通过 `safe_case_dir()` 计算 case_dir。
4. 要求 case_dir 已存在且是目录。
5. resolve 并校验 `cwd` 已存在且是目录。
6. 以上全部通过后，才允许创建 `evidence/commands/`。

stdout / stderr 原文必须完整落盘，不做遮罩、摘要替代或敏感字段过滤。
实现上 stdout / stderr 必须按 bytes 捕获并用 `write_bytes()` 保存，不得通过 text mode、encoding decode 或 newline normalization 改写原始字节。

## 5. 路径字段

命令结果和 evidence JSON 必须同时记录当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径：

* `traceusb_home_abs`
* `case_dir_abs`
* `cwd_abs`
* `cwd_rel`
* `stdout_abs_path`
* `stdout_rel_path`
* `stderr_abs_path`
* `stderr_rel_path`
* `evidence_abs_path`
* `evidence_rel_path`

绝对路径用于当前运行时 UI 打开文件和审计展示；相对路径用于移动硬盘盘符变化后的案件恢复。

## 6. hash 与 evidence_id

每次命令执行必须生成或复用一个 `evidence_id`。

如果调用方未传入 `evidence_id`，执行器可从 case 日期和 command_id 派生，例如：

* `EV-20260624-CMD-CMD-0001`

`output_sha256` 是命令输出记录的可复验组合 hash。

定义：

```text
output_sha256 = sha256(stdout_bytes + stderr_bytes + canonical_evidence_json_without_output_sha256).hexdigest()
```

其中：

* `stdout_bytes` 为保存后的 stdout 文件 bytes。
* `stderr_bytes` 为保存后的 stderr 文件 bytes。
* `canonical_evidence_json_without_output_sha256` 为 evidence JSON 去除 `output_sha256` 字段后的 canonical JSON bytes。
* canonical JSON 规则：`json.dumps(payload_without_hash, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")`。

最终 `<command_id>.evidence.json` 仍必须包含 `output_sha256` 字段。

## 7. evidence JSON

`<command_id>.evidence.json` 至少保存：

* `command_id`
* `case_id`
* `task_id`
* `generated_by`
* `prompt_context_id`
* `command_text`
* `shell_type`
* `cwd_abs`
* `cwd_rel`
* `traceusb_home_abs`
* `case_dir_abs`
* `stdout_abs_path`
* `stderr_abs_path`
* `stdout_rel_path`
* `stderr_rel_path`
* `evidence_abs_path`
* `evidence_rel_path`
* `output_sha256`
* `exit_code`（正常完成为整数；取消或超时导致结果不确定时为 `null`）
* `started_at`
* `finished_at`
* `evidence_id`

## 8. 失败命令记录

命令返回非零 exit code 时，执行器不得把它当作 Python 异常抛出。

仍必须保存：

* stdout
* stderr
* exit_code
* started_at / finished_at
* evidence JSON
* output_sha256
* audit event

允许抛出的异常包括：

* 未接入 cooperative cancellation 的 legacy 调用发生 timeout
* unsupported shell
* case path / cwd setup error
* 目标输出文件已存在

## 8.1 Runtime cancellation / timeout

Codex Runtime Command 使用 Windows Job Object 监督完整进程树。operator cancel、Runtime close 或受监督 timeout 发生后：

* 终止 root 与 child processes；
* 保留已经捕获的 stdout / stderr 和 evidence JSON；
* `disposition` 写为 `cancelled` 或 `timed_out`；
* `exit_code` 写为 `null`，不得把 Job Object 关闭后偶然观测到的 `0` 当作成功；
* 写入 `command.interrupted` Audit；
* 上层 ToolCall 收束为 `outcome_unknown`，保留 Evidence / Artifact / Audit refs，且不得自动重放。

## 9. 审计事件

每次命令执行完成后追加案件审计日志事件：

* `command.finished`

审计 `details` 不做脱敏，至少包含：

* `command_id`
* `case_id`
* `command_text`
* `shell_type`
* `exit_code`
* `evidence_id`
* `stdout_rel_path`
* `stderr_rel_path`
* `evidence_rel_path`
* `output_sha256`

## 10. Agent Loop 边界

AI Direct Command 最多 10 步连续 Agent Loop 由上层 orchestrator 控制。

本执行器只负责单条命令的执行、落盘、hash、evidence_id 和审计记录，不在本层实现步数限制、命令策略、上下文裁剪或阶段性总结。
