# TraceUSB Release Handoff Guide

本文档给操作员使用，用于把 TraceUSB P0 release zip 复制到真实 SSD / 移动硬盘后完成完整性校验、解压、首次运行验证和故障排查。

当前 TraceUSB 是 Initial Full-Access Prototype：不默认脱敏、不做命令白名单、不做审批阻断。请只在授权的应急响应与活体取证场景中使用。

面向真实 SSD / 跨主机现场执行的逐项清单见 [REAL_SSD_HANDOFF_CHECKLIST.md](REAL_SSD_HANDOFF_CHECKLIST.md)。该清单用于指导操作员保存 `verify_release_on_media.ps1` 输出和 handoff evidence，不代表真实验证已经完成。

## 1. Release 内容

一份标准 release 目录包含：

```text
TraceUSB-P0-<timestamp>.zip
TraceUSB-P0-<timestamp>.zip.sha256
release_manifest.json
release_manifest.md
release_final_provenance.json
release_final_provenance.md
release-extract-smoke.txt
```

`release_manifest.json` 记录 release name、archive SHA256、embedded runtime 状态和 extract smoke 结果。`release_final_provenance.json/md` 是 final checkpoint 后生成的 sidecar，用于说明 package-time checkpoint 与最终 release-candidate checkpoint 的关系，并确认 `archive_sha256_matches_manifest=True`。`*.zip.sha256` 用于快速核对 zip 是否在复制过程中损坏。

## 2. 复制到真实 SSD

1. 将整个 release 目录复制到真实 SSD，例如：

```text
<SSD>:\TraceUSB-Releases\TraceUSB-P0-<timestamp>\
```

2. 不假设盘符。SSD 在不同 Windows 10 / Windows 11 主机上可能是 `D:`、`E:`、`F:` 或其他盘符。
3. 不要只复制 zip。请同时复制 `release_manifest.json`、`release_final_provenance.json/md` 和 `*.zip.sha256`。

## 3. SHA256 校验

在项目仓库或维护机上运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 `
  -ReleaseDir <SSD>:\TraceUSB-Releases\TraceUSB-P0-<timestamp> `
  -Extract `
  -ExtractRoot <SSD>:\TraceUSB-FirstRun `
  -OutputPath logs\media-verification-<date>.txt
```

成功时应看到：

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_final_provenance_status=pass
media_final_provenance_final_conclusion=release_candidate
media_final_provenance_archive_sha256_matches=True
media_final_provenance_supersedes_manifest_checkpoint=True
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
```

说明：SHA256 能发现复制损坏或文件不一致，但不是 code signing，不能证明发布物未被恶意替换。防篡改和 Windows SmartScreen 信誉需要后续 code signing / release signing。

## 4. 解压与首次运行

`verify_release_on_media.ps1 -Extract` 会把 zip 解压到 `-ExtractRoot` 下，并从解压后的 `TraceUSB-portable` 启动 FastAPI first-run check。

手工运行时：

1. 解压 zip，确认得到 `TraceUSB-portable/`。
2. 进入 `TraceUSB-portable/`。
3. 双击 `TraceUSB.exe`。
4. 浏览器应打开本地 Web UI：`http://127.0.0.1:8765/`。
5. Settings 页面应显示当前 SSD 上的 `TRACEUSB_HOME` 和 `cases` 路径。
6. Settings 页面应显示 `First-Run Readiness` 面板，用于检查 runtime、Package Manifest、config hygiene、MiniMax configured bool-only、Admin status 和路径。

MiniMax 使用系统环境变量 `MiniMax_API_KEY`，或便携 fallback `config/local.env`。发布包只包含 `config/local.env.example`，不会包含真实 API Key。

也可以用本地 API 做只读检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/system/readiness
```

该 API 只返回配置状态和检查结果，不显示 `MiniMax_API_KEY` 明文，不写入案件、Audit、Graph、Task、Command 或 Evidence。

## 5. 成功检查清单

操作员应确认：

* `media_verify_status=pass`
* `media_archive_sha256_matches_manifest=True`
* 如果 release 目录包含 `release_final_provenance.json`，`media_final_provenance_status=pass`
* `media_package_manifest_verified=True`
* `media_runtime_kind=embedded`
* `media_health_status=200`
* `media_settings_home_matches=True`
* 浏览器能打开 `http://127.0.0.1:8765/`
* `TraceUSB.exe` 所在目录就是当前运行时 `TRACEUSB_HOME`
* 如果 release 目录包含 `release_final_provenance.json`，确认其中 `final_checkpoint_conclusion=release_candidate` 且 `archive_sha256_matches_manifest=True`
* Settings 的 `First-Run Readiness` 面板显示 runtime、Package Manifest、路径和 config hygiene 检查结果
* `/api/system/readiness` 返回 200，且只显示 MiniMax 已配置 / 未配置状态，不显示 API Key 明文
* `config` 目录只有 `local.env.example`，除非操作员手工添加了 `local.env`

## 6. 常见问题

### Windows SmartScreen

P0 release 暂未做 code signing。Windows SmartScreen 可能提示未知发布者。这是当前预期行为，不代表包内验证失败。后续产品化阶段应做 code signing。

### 杀毒软件隔离

TraceUSB 会启动本地 FastAPI、执行 PowerShell / cmd 命令并保存活体取证输出，杀毒软件可能拦截。请在授权环境中按客户安全策略处理。

### 端口被占用

如果 `127.0.0.1:8765` 已被其他进程占用，first-run verification 会失败。先关闭占用进程，再重新运行验证。

### 只读介质

TraceUSB 需要在 `cases/`、`logs/`、`audit/`、`config/runtime_settings.json` 等位置写入运行数据。只读介质会导致启动或案件操作失败。

### 普通权限运行

普通权限不阻断启动，但部分 Windows Quick Triage 和 AI Direct Command 能力可能受限。需要高权限活体取证时，请以管理员权限运行 `TraceUSB.exe`。

### MiniMax_API_KEY 未配置

未配置 `MiniMax_API_KEY` 时，本地 deterministic 功能仍可使用，但 MiniMax AI Recommendations / AI Direct Command Loop 不能调用云端 LLM。UI 只会显示已配置 / 未配置，不显示 API Key 明文。

## 7. 验证边界

本指南区分三类证据：

* 自动 release evidence：embedded runtime、relocation smoke、distribution artifact。
* media first-run evidence：`verify_release_on_media.ps1` 在某个介质路径上的校验和启动结果。
* 真实 SSD / 跨主机 evidence：操作员在目标 Windows 主机上按本指南手动执行并保存输出。

如果只在本机临时目录或 `subst` 模拟路径运行过验证，只能说明 simulated media verification 通过，不能声称真实 SSD 跨主机验证已经完成。
