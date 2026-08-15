# Build Portable Native Stderr Hardening Design

## 1. 背景

Release Evidence Checkpoint 建立后，发布复现路径依赖 `scripts/build_portable.ps1 -Clean`。实际运行时发现，Windows PowerShell 在 `$ErrorActionPreference = "Stop"` 下会把 native command 写入 stderr 的 Vite chunk-size warning 或 PyInstaller info 包装为 `NativeCommandError`，即使子进程 exit code 为 `0`。

这会让 release checkpoint 的复现命令出现假失败，削弱发布证据可信度。

## 2. 目标

修复 `scripts/build_portable.ps1` 中 `Invoke-CheckedCommand` 的 native command 调用语义：

- native command 的失败判据是 `$LASTEXITCODE != 0`。
- exit code 为 `0` 时，即使 stderr 有 warning/info，也不失败。
- stderr 内容仍随调用输出保留，可被 `*>` 捕获到日志中。
- exit code 非 `0` 时必须继续失败，不能吞掉真实失败。
- 修复后 `scripts\build_portable.ps1 -Clean *> logs\...\build-portable.txt` 应可作为 release checkpoint 复现命令使用。

## 3. 非目标

- 不重写打包流程。
- 不改变输出目录结构、runtime 选择、manifest 生成或 smoke 行为。
- 不全局放宽 `$ErrorActionPreference`。
- 不做 Release Readiness UI、traceability UX、embedded runtime 下载或 code signing。

## 4. 设计

`Invoke-CheckedCommand` 在执行 native command 时临时把 `$ErrorActionPreference` 设为 `Continue`，避免 stderr 被提升为 terminating error。调用后立即恢复原值，并检查 `$LASTEXITCODE`。

关键语义：

- `exit 0 + stderr`：成功。
- `exit nonzero + stderr/stdout`：抛出 `"Command failed with exit code N: ..."`。
- command 在设置 exit code 前就调用失败：抛出清晰错误。

## 5. 测试策略

新增 pytest 测试从 `build_portable.ps1` 提取 `Invoke-CheckedCommand`，放入临时 PowerShell harness 中执行：

1. 模拟 native command 写 stderr 但 `exit 0`，验证 harness exit code 为 `0`，输出包含 stderr 文本和成功 marker。
2. 模拟 native command 写 stderr 且 `exit 7`，验证 harness 仍成功完成测试逻辑，并确认 `Invoke-CheckedCommand` 抛出了包含 `exit code 7` 的错误。
3. 保留现有 launcher/build 文档契约测试。

最终验证：

- `backend/tests/test_launcher.py` 通过。
- `scripts\build_portable.ps1 -Clean *> logs\release_checkpoints\latest-inputs\build-portable.txt` exit code 为 `0`，日志中仍包含 Vite chunk-size warning 或 PyInstaller stderr/info。
- 重新运行 portable smoke。
- 重新生成 Release Evidence Checkpoint，结论不退化，`embedded_runtime` 仍为 `blocked`。

## 6. Claude Review Summary

Claude 建议立即做 Option A。原因是 release checkpoint 的核心价值是可复现证据，而当前 `build_portable.ps1 -Clean` 复现命令存在假失败。Codex 采纳该建议，并把最大红线设为：不能为了消除 stderr 假失败而吞掉真实非零 exit code。
