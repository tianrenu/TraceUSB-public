# TraceUSB Real SSD Handoff Checklist

本文档用于操作员在真实移动 SSD 和目标 Windows 10 / Windows 11 主机上执行 release handoff verification。它是执行清单，不是已完成证明；只有操作员在目标介质和目标主机上运行并保存输出后，才能把结果记录为真实 SSD / 跨主机 evidence。

当前 TraceUSB 仍是 Initial Full-Access Prototype：不默认脱敏、不做命令白名单、不做审批 gate、不做危险命令阻断。请只在授权的应急响应与活体取证场景中使用。

## 1. 前置条件

准备以下内容：

* 已生成的 release 目录，例如 `dist\releases\TraceUSB-P0-<timestamp>\`。
* 一块真实移动 SSD 或移动硬盘，且不是只读介质。
* 一台目标 Windows 10 / Windows 11 主机。
* 授权范围说明，确认允许在目标主机运行本地 Web UI、FastAPI backend、PowerShell / cmd 和 AI Direct Command。
* `scripts\verify_release_on_media.ps1`，建议复制到 SSD 的 `TraceUSB-Verification\` 目录。
* 如需云端 AI 功能，目标主机系统环境变量或便携 `config/local.env` 中配置 `MiniMax_API_KEY`。不要把 API Key 写入截图、日志、报告或本 checklist 输出。
* 建议以管理员权限打开 PowerShell；普通权限不阻断，但 Windows triage 和命令执行能力可能受限。

## 2. 复制 release 到 SSD

在维护机或目标机上创建目录：

```text
<SSD>:\TraceUSB-Releases\TraceUSB-P0-<timestamp>\
<SSD>:\TraceUSB-Verification\
<SSD>:\TraceUSB-Handoff-Evidence\
```

复制整个 release 目录到 SSD，必须包含：

```text
TraceUSB-P0-<timestamp>.zip
TraceUSB-P0-<timestamp>.zip.sha256
release_manifest.json
release_manifest.md
release_final_provenance.json
release_final_provenance.md
release-extract-smoke.txt
```

不要只复制 zip。SSD 盘符可能是 `D:`、`E:`、`F:` 或其他盘符，所有命令都应使用当前主机上的绝对路径。

## 3. 运行介质验证

在目标 Windows 主机上打开 PowerShell，进入验证目录：

```powershell
Set-Location <SSD>:\TraceUSB-Verification
```

执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify_release_on_media.ps1 `
  -ReleaseDir <SSD>:\TraceUSB-Releases\TraceUSB-P0-<timestamp> `
  -Extract `
  -ExtractRoot <SSD>:\TraceUSB-FirstRun `
  -OutputPath <SSD>:\TraceUSB-Handoff-Evidence\media-verification-<hostname>-<date>.txt
```

`OutputPath` 必须保存到 SSD 上，作为 handoff evidence。建议同时把 PowerShell transcript 或终端输出保存到 `TraceUSB-Handoff-Evidence\`。

## 4. 成功 evidence keys

验证输出至少应包含：

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_final_provenance_status=pass
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

如果 release 目录没有 `release_final_provenance.json`，旧包可能输出 `media_final_provenance_status=unknown`。当前 P1 release-candidate 包应带 final provenance sidecar；缺失时不要把该包写成完整 release handoff pass。

## 5. 首次启动人工检查

介质验证通过后，手工启动一次：

1. 解压或保留验证脚本生成的 `TraceUSB-portable\`。
2. 双击 SSD 上的 `TraceUSB.exe`。
3. 浏览器应打开 `http://127.0.0.1:8765/`。
4. 打开 Settings。
5. 确认 `TRACEUSB_HOME` 指向 SSD 当前盘符下的 `TraceUSB-portable`。
6. 确认 `cases_root` 等于当前 `TRACEUSB_HOME/cases`。
7. 确认 Runtime 是 embedded Python。
8. 确认 Package Manifest verified。
9. 确认 MiniMax 只显示 configured / not configured，不显示 `MiniMax_API_KEY` 明文。
10. 确认 Admin status 符合现场预期；普通权限只作为能力受限提示，不阻断运行。

可选只读 API 检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/system/readiness
```

该 API 不写 case.db、不写 audit、不创建 Task、不执行命令、不调用 MiniMax。

## 6. 必须保存的 handoff evidence

把以下文件或信息保存到 SSD 的 `TraceUSB-Handoff-Evidence\`：

* `media-verification-<hostname>-<date>.txt`。
* PowerShell transcript 或完整终端输出。
* 当前目标主机名称、Windows 版本、SSD 盘符和执行时间。
* release 目录下的 `release_manifest.json`、`release_final_provenance.json` 和 `*.zip.sha256` 副本或路径记录。
* Settings / First-Run Readiness 截图或 `/api/system/readiness` 输出，注意不得包含 API Key 明文。
* 如果失败，保留失败输出中的 `media_verify_status=fail`、`media_error=...` 和相关路径；必要时使用 `-KeepExtracted` 保留解压目录用于排查。

## 7. 验证边界

必须明确区分：

* 本机 build / smoke / relocation smoke：证明开发机上的发布链路。
* simulated media verification：证明某个本机临时路径或模拟盘符上的首次运行。
* 真实 SSD / 跨主机 evidence：证明真实介质在目标 Windows 主机上完成 handoff verification。

simulated media verification 不能替代真实 SSD / 跨主机 evidence，不能声明已完成真实验证。

SHA256 不是 code signing。它只能发现复制损坏或文件不一致，不能证明发布物没有被恶意替换，也不能替代 Windows code signing / release signing。

本 checklist 不引入 external `cases_root`、默认脱敏、命令限制、审批 gate。TraceUSB P0/P1 仍固定使用当前 `TRACEUSB_HOME/cases`，Initial Full-Access Prototype 仍保留 AI Direct Command 的完整命令能力。
