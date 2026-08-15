# Release Handoff UX / First-Run Validation v1 设计

## 1. 背景

TraceUSB 已完成 P0 release-candidate 轨道，并在 P1 中补齐了 Case Archive Export / Restore、Case Archive List / Download Management 等便携连续性能力。当前 release-hardening 的缺口不是缺少验证脚本，而是这些验证结果对操作员不可见：真实移动硬盘首次运行时，用户只能在 `docs/operator/TRACEUSB_RELEASE_HANDOFF.md` 和脚本日志中查看 runtime、manifest、路径和配置状态，Web UI 里没有一个只读 readiness 视图。

本切片把已有的 runtime / manifest / settings / handoff 证据聚合到 UI，帮助操作员快速判断当前包是否处于可运行状态。它只做诊断展示和 first-run checklist，不做发布系统。

## 2. Claude 外部审查摘要

Claude 建议下一个 P1 切片选择 **Release Handoff UX / First-Run Validation v1**。理由是：

1. Operator handoff、media verification、relocation smoke、embedded runtime classifier 已经存在，但操作员首次运行时看不到这些状态。
2. 该切片可以在单机、离线、确定性条件下验证，不需要真实多主机、证书或远程服务。
3. 相比 Portable Hygiene Dashboard，它更面向真实交付体验；相比 Investigation Workflow Polish，它范围更聚焦。

Codex 综合判断：接受该建议。本切片会复用已有 manifest verifier、runtime classification、Settings 信息和 handoff guide，不引入 updater、signing、telemetry 或自动修复。

## 3. 目标

实现一个只读的 First-Run Readiness 能力：

1. 后端提供 `GET /api/system/readiness`，聚合当前运行目录的 readiness 状态。
2. Readiness 报告覆盖 backend health、runtime kind、package manifest、`TRACEUSB_HOME`、`cases` 路径、MiniMax 配置状态、管理员权限和 config hygiene。
3. UI 在 Settings 页面展示 `First-Run Readiness` 面板，用中文 UI + English security terms 呈现 status、warnings、路径和 checklist。
4. Portable smoke 覆盖 readiness endpoint、runtime / manifest / path / MiniMax bool-only / no key leak / no side effect。
5. 更新 `docs/design/22_P0_STATUS_MATRIX.md` 和 `docs/dev/CURRENT_STATE.md`。

## 4. 非目标

本切片不做：

* updater、自动更新、版本拉取或远程发布。
* code signing、release signing、证书、SmartScreen 信誉处理。
* remote telemetry、联网健康上报或外部账号集成。
* release package 生成、发布物管理、ZIP 构建或 media verification 替代。
* 自动修复 config、自动删除文件、自动清理 residue。
* external `cases_root`。
* 默认脱敏、命令限制、审批 gate 或危险命令阻断。
* 显示、返回、记录或保存任何 API Key、token、密码或 `.env` 内容。

## 5. 后端设计

### 5.1 Service

新增 `backend/app/services/readiness.py`：

```python
def build_readiness_report(runtime: RuntimePaths) -> dict[str, Any]:
    ...
```

返回结构：

```json
{
  "schema_version": "traceusb.readiness.v1",
  "generated_at": "2026-07-03T01:20:00+00:00",
  "overall_status": "ready|warning|error",
  "traceusb_home_abs": "E:/TraceUSB",
  "traceusb_home_rel": ".",
  "cases_root_abs": "E:/TraceUSB/cases",
  "cases_root_rel": "cases",
  "backend": {
    "status": "pass",
    "service": "TraceUSB",
    "health_endpoint": "/api/health"
  },
  "runtime": {
    "status": "pass|warning|error",
    "python_abs_path": "E:/TraceUSB/runtime/python/python.exe",
    "python_rel_path": "runtime/python/python.exe",
    "runtime_kind": "embedded|portable_python|venv|external|current_python",
    "python_under_home": true,
    "is_embedded": true,
    "runtime_info_rel_path": "runtime/python/TRACEUSB_RUNTIME_INFO.json",
    "runtime_info_valid": true,
    "warnings": []
  },
  "manifest": {
    "status": "pass|warning|error",
    "verified": true,
    "file_count": 1234,
    "missing_count": 0,
    "mismatch_count": 0,
    "unexpected_count": 0,
    "error": ""
  },
  "config": {
    "status": "pass|warning|error",
    "config_dir_abs": "E:/TraceUSB/config",
    "config_dir_rel": "config",
    "file_names": ["local.env.example"],
    "local_env_example_present": true,
    "local_env_present": false,
    "runtime_settings_present": false,
    "warnings": []
  },
  "minimax": {
    "configured": true,
    "model": "MiniMax-M3",
    "base_url": "https://api.minimaxi.com/anthropic"
  },
  "admin": {
    "is_admin": false,
    "status": "warning"
  },
  "checklist": [
    {
      "id": "manifest_verified",
      "label": "Package Manifest verified",
      "status": "pass",
      "description": "manifests/package_manifest.sha256 校验通过。"
    }
  ],
  "side_effects": {
    "writes_files": false,
    "writes_audit": false,
    "writes_case_db": false,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false,
    "creates_confirmed_fact": false
  }
}
```

### 5.2 Runtime classification

Runtime classification 以当前后端进程的 `sys.executable` 为主，结合 `TRACEUSB_HOME` 判断：

* `runtime/python/python.exe` 且同目录 `TRACEUSB_RUNTIME_INFO.json` 中 `runtime_kind=embedded`：`embedded`
* `runtime/python/python.exe` 但没有 embedded marker：`portable_python`
* `runtime/python/Scripts/python.exe`：`venv`
* Python 在 `TRACEUSB_HOME` 外：`external`
* 无法定位时：`current_python`

该结果必须诚实报告，不能把 `venv` 或 `external` 误标为 embedded。

### 5.3 Manifest verification

Readiness 复用 `scripts/verify_package_manifest.py` 的语义。实现可通过共享逻辑或受控 dynamic import 调用 `verify_manifest(runtime.traceusb_home)`。

规则：

* manifest 缺失：返回 `manifest.status=warning`，不让 readiness endpoint 500。
* manifest mismatch / missing file / unexpected file：返回 `manifest.status=error`。
* 允许运行时生成的 `cases/`、`logs/`、`audit/`、`exports/`、`config/runtime_settings.json`，与现有 verifier 保持一致。

### 5.4 Config hygiene

Readiness 只返回 config 文件名和布尔状态，不读取或返回内容。

规则：

* `local.env.example` 存在：正常。
* `local.env` 存在：允许，标记为 portable fallback configured source 之一，但不读取内容到响应。
* 除 `local.env.example`、`local.env`、`runtime_settings.json` 外的 config 文件：`warning`。
* 响应中不得出现 `MiniMax_API_KEY` 字符串、真实 key 值、`.env` 内容或任意 token 内容。

### 5.5 API

新增 `backend/app/api/readiness.py`：

* `GET /api/system/readiness`

该 endpoint：

* 只读。
* 不写 audit。
* 不调用 MiniMax。
* 不执行命令。
* 不触发 manifest 修复或清理。
* 发生单项检查异常时，以该项 `status=warning|error` 返回，不让整个 endpoint 变成 500，除非 runtime path 本身无法解析。

## 6. 前端设计

在 `frontend/src/api/client.ts` 新增：

* `SystemReadinessResponse`
* `SystemReadinessCheck`
* `getSystemReadiness()`

在 `frontend/src/pages/Settings.tsx` 中新增 `First-Run Readiness` 面板，放在 Settings 顶部或 `MiniMax` / `TRACEUSB_HOME` 附近。

展示内容：

* Overall status：`ready` / `warning` / `error`
* Runtime：`embedded` / `venv` / `external`
* Package Manifest：verified、file_count、missing/mismatch/unexpected count
* TRACEUSB_HOME 和 Cases 目录，支持 copy
* MiniMax：只显示 `已配置 / 未配置`、model、base_url，不显示 key
* Admin status：管理员权限 / 普通权限
* Config hygiene：显示 config 文件名列表和 warning
* First-run checklist：
  * Package Manifest verified
  * Runtime is embedded for release
  * TRACEUSB_HOME resolved from current media path
  * cases root is under TRACEUSB_HOME
  * config has no unexpected files
  * MiniMax key status checked without exposing secret
  * Admin status reviewed

UI 语言保持中文 UI + English security terms，例如：

* `First-Run Readiness`
* `Package Manifest`
* `Runtime kind`
* `Config hygiene`
* `No key leak`
* `Checklist`

## 7. Smoke 验收

在 `scripts/smoke_portable.py` 的 settings / health 初始段落后增加 readiness 检查，输出并 gate：

```text
readiness_status=200
readiness_overall_status_present=True
readiness_runtime_kind_present=True
readiness_runtime_is_embedded=True
readiness_manifest_status_present=True
readiness_manifest_verified=True
readiness_traceusb_home_present=True
readiness_cases_root_present=True
readiness_minimax_configured_bool_only=True
readiness_port_health_present=True
readiness_no_key_leak=True
readiness_no_side_effect=True
```

其中：

* `readiness_runtime_is_embedded=True` 只在 `--require-embedded-runtime` smoke 中 gate。
* `readiness_no_key_leak=True` 必须检查响应文本不包含 `MiniMax_API_KEY` 和当前环境变量中的实际 key 值。
* `readiness_no_side_effect=True` 至少确认 `side_effects` 全为 false，且读取 readiness 不改变已采集的 settings / graph / tasks / commands 关键状态。

## 8. 测试计划

Backend tests：

1. `build_readiness_report()` 在 embedded runtime marker 存在时返回 `runtime_kind=embedded`。
2. manifest verified 时返回 `manifest.verified=True` 和 count。
3. manifest 缺失或 mismatch 时返回 warning/error，不抛 500。
4. MiniMax 只返回 configured bool，不泄露 `MiniMax_API_KEY`、实际 key 值或 `local.env` 内容。
5. config hygiene 对 unexpected config file 返回 warning，但不读取内容。
6. API `GET /api/system/readiness` 返回 200，且响应包含 side_effects 全 false。

Frontend UI-state tests：

1. client 暴露 `SystemReadinessResponse` 和 `getSystemReadiness()`。
2. Settings 渲染 `First-Run Readiness`、`Package Manifest`、`Runtime kind`、`Config hygiene`、`Checklist`。
3. Settings copy 中包含“只显示配置状态，不显示密钥明文”或等价提示。

Smoke helper tests：

1. `test_smoke_portable_exposes_readiness_keys()` 断言 `scripts/smoke_portable.py` 中包含所有 `readiness_*` keys。

## 9. 文档更新

完成后更新：

* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/dev/CURRENT_STATE.md`

新增 P1 行：

`Release Handoff UX / First-Run Validation v1`

状态说明必须明确：

* 只读 readiness / first-run checklist。
* 不替代 release package / media verification。
* 不做 updater / signing / telemetry / auto repair。
* 不显示 MiniMax API Key。

## 10. 风险

1. **Secret leak**：readiness 响应和 UI 只能展示 MiniMax configured bool；测试必须设置假 key 并断言响应不包含 key 名和值。
2. **Readiness 误报**：runtime / manifest 必须按真实状态返回 `pass|warning|error`，不能为了 UI 好看强行标 ready。
3. **范围膨胀**：本切片不做发布系统，只做只读诊断展示。
4. **重复 verifier 逻辑**：优先复用现有 `verify_package_manifest.py` 语义；若抽取共享逻辑，必须保持脚本输出兼容。
5. **UI 噪声**：Settings 已经较长，新面板必须紧凑，面向操作员扫描，不做营销式说明。

## 11. Spec 自我审查

* 占位符检查：未发现占位符或未完成章节。
* 范围：一个 backend service + 一个 API + Settings 面板 + smoke keys，可作为单切片闭环。
* 边界：明确不做 updater、signing、telemetry、auto repair、external `cases_root` 或 secret 展示。
* 可验证性：backend focused、frontend UI-state、frontend build、embedded portable smoke 均有明确验收 key。
