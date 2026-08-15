# 21_PORTABLE_PACKAGING.md：P0 便携运行时与打包方案

## 1. 目标

本模块用于把已完成的 P0 原型整理为移动硬盘可运行目录。

P0 交付形态仍是：

* 本地 Web UI
* `TraceUSB.exe` 启动器
* FastAPI 后端
* 浏览器访问 `http://127.0.0.1:8765/`
* `TRACEUSB_HOME` 根据启动器所在目录动态解析，不假设盘符固定

本模块不引入命令白名单、危险命令拦截、审批阻断或默认脱敏。

## 2. 便携目录结构

`scripts/build_portable.ps1` 默认生成：

```text
dist/TraceUSB-portable/
  TraceUSB.exe
  backend/
    app/
    pyproject.toml
  frontend/
    dist/
  launcher/
  scripts/
  packaging/
  runtime/
    python/
    agent/
      codex-source.lock.json
      config/
        traceusb-runtime.toml
      <pinned-commit>/
        traceusb-agent-runtime.exe
        component.json
        licenses/
          LICENSE
          NOTICE
  samples/
  templates/
    mapping/
      builtin/
  config/
    local.env.example
  cases/
  exports/
  audit/
  logs/
  tools/
  playbooks/
  rules/
  models/
  quarantine/
  manifests/
    package_manifest.sha256
  docs/design/
  README_PORTABLE.md
```

其中：

* `TraceUSB.exe` 由 PyInstaller 打包启动器生成。
* `backend/app` 保存 FastAPI 后端源码。
* `frontend/dist` 保存 Vite 静态构建产物。
* `runtime/python` 保存 Python 运行时与依赖。
* `runtime/agent/<pinned-commit>` 保存从 pinned Apache-2.0 `openai/codex` 源码构建的 versioned Agent Runtime sidecar；它不进入 PyInstaller onefile。
* `runtime/agent/codex-source.lock.json`、`runtime/agent/config/traceusb-runtime.toml` 和 `component.json` 共同固定源码 commit、运行配置、binary/config/source patch/driver/license/NOTICE provenance。
* `samples` 保存内置 multi-hop trace 样例。
* `templates/mapping/builtin` 保存 Built-in Generic Mapping Templates；这些模板是 sample-backed generic mapping rule，不代表真实 vendor support。
* `cases` 保存案件工作区和命令输出。
* `config/local.env.example` 是便携 API Key 配置示例，不包含真实密钥。
* `config/runtime_settings.json` 是运行时生成文件，用于保存当前 Active Case 和最近案件 ID。发布包不预置该文件；首次保存 Active Case 时由后端创建。该文件不得包含 MiniMax API Key、token、密码或 `.env` 内容。

## 3. Python 运行时策略

P0 必须支持 Python 环境放在移动硬盘内。

启动器查找顺序：

1. 环境变量 `TRACEUSB_PYTHON`
2. `runtime/python/python.exe`
3. `runtime/python/Scripts/python.exe`
4. `python/python.exe`
5. `.venv/Scripts/python.exe`
6. 开发期非 frozen 模式使用当前解释器

推荐交付：

* 正式移动硬盘包使用 embedded Python 或其他真正便携 Python，放入 `runtime/python/`。
* 开发 smoke 可以使用 `scripts/build_portable.ps1 -CreateVenvRuntime` 创建 venv runtime。

注意：

* venv runtime 适合本机验证，不保证跨机器即插即用。
* 真正跨 Windows 10 / Windows 11 主机运行时，应使用 embedded/portable Python，并预装 `packaging/requirements-runtime.txt` 中的依赖。
* release-hardening 验证必须使用 `runtime/python/python.exe`，并要求 `runtime/python/TRACEUSB_RUNTIME_INFO.json` 中 `runtime_kind=embedded`。

P0 release-hardening packages should use prepared embedded Python:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath <python-embed-amd64.zip> -OutputDir build\embedded-python-runtime\python
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime
```

`scripts/prepare_embedded_runtime.ps1` 只接收已经下载好的 Windows embeddable Python zip，不把 Python runtime 二进制提交进源码仓库。若提供 `-Wheelhouse`，依赖安装可从离线 wheelhouse 完成；否则在构建机上用 pip 安装到 embedded runtime 的 `Lib/site-packages`。

P1 Browser File Upload Import v1 引入 `python-multipart` runtime dependency，用于 FastAPI 解析浏览器单文件 multipart upload。正式 embedded runtime 和 release package 必须从 `packaging/requirements-runtime.txt` 安装该依赖，不能只依赖开发机 Python 已安装。

## 4. 打包脚本

默认打包命令：

```powershell
scripts/build_portable.ps1 -Clean
```

该命令会生成 `TraceUSB.exe`。在 clean build 且没有 `-RuntimePythonSource`、也没有可复用 `runtime/python/Scripts/python.exe` 时，脚本会创建一个本机 venv runtime 用于开发 smoke。
这个 venv runtime 可以验证启动链路，但不是最终跨机器 USB runtime。

如果本机没有 PyInstaller：

```powershell
python -m pip install -r packaging/requirements-build.txt
scripts/build_portable.ps1 -Clean
```

开发期本机 smoke runtime：

```powershell
scripts/build_portable.ps1 -Clean -CreateVenvRuntime
```

使用已准备好的便携 Python：

```powershell
scripts/build_portable.ps1 -Clean -RuntimePythonSource E:\prepared-python-runtime
```

正式 embedded runtime release-hardening 包：

```powershell
scripts/build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
```

Codex CLI-derived Agent Runtime Spike 的 sidecar 包：

```powershell
scripts/build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime `
  -AgentRuntimeSource build\agent-runtime\b24aa20107f365a1d0f06de9e0b28df5c516c7dd `
  -RequireAgentRuntime
```

`-RequireAgentRuntime` 会在复制前执行完整 component provenance validator，并在复制后重新验证静态 sidecar、pinned commit、binary/config/source patch/driver/license/NOTICE SHA256 和 forbidden-state scan。任何缺失、哈希不一致或 source lock 不一致都必须 fail closed。

`-RequireEmbeddedRuntime` 会拒绝 fallback venv runtime，并检查：

* `runtime/python/python.exe`
* `runtime/python/TRACEUSB_RUNTIME_INFO.json`
* `TRACEUSB_RUNTIME_INFO.json` 中的 `runtime_kind=embedded`

只生成目录、不打 exe、不复制 Python runtime：

```powershell
scripts/build_portable.ps1 -Clean -SkipPyInstaller -SkipPythonRuntime
```

该模式只用于快速检查目录复制，不是完整可启动发布包。

## 5. Smoke 测试

便携目录 smoke：

```powershell
python scripts/smoke_portable.py --home dist\TraceUSB-portable
```

smoke 会在启动后端前默认执行 package manifest verification：

```powershell
python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
```

该检查读取 `manifests/package_manifest.sha256`，确认所有列出的文件存在且 SHA256 匹配；默认允许运行时生成的 `cases/`、`logs/`、`audit/`、`exports/` 与 `config/runtime_settings.json`。调试时可用 `--skip-manifest-verify` 跳过，但 release-hardening 不应跳过。

smoke 会输出 runtime classification：

```text
runtime_python=<absolute path or current_python>
runtime_kind=embedded|portable_python|venv|external|current_python
runtime_python_under_home=True|False
runtime_is_embedded=True|False
manifest_verified=True|False
```

开发 venv smoke 应显示 `runtime_kind=venv`、`runtime_is_embedded=False`。这只能证明本机打包链路和 P0 功能链路可运行，不能证明跨机器 plug-and-play。正式 release-hardening smoke 必须加：

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime
```

包含 Codex-derived Agent Runtime sidecar 时还必须增加：

```powershell
python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --require-agent-runtime
```

该参数在启动 backend 前验证 sidecar 文件集、component provenance、source commit 和 license bundle；它不替代后续真正启动 `TraceUSB.exe` 与 sidecar 的 `scripts\smoke_agent_runtime.ps1`。

如果当前包仍是开发 venv runtime，该命令必须在启动后端前失败并输出 `require_embedded_runtime_failed=True`。

该测试会：

1. 根据 `--home` 设置 TraceUSB 根目录。
2. 自动识别 `runtime/python`。
3. 调用 launcher 启动 FastAPI 后端，但不打开浏览器。
4. 检查 `/api/health`。
5. 检查 `/` 返回前端 HTML。
6. 检查 `/api/settings`。
7. 加载内置 `multi-hop-trace-001` 样例。
8. 执行 NAT Trace preview，确认可以定位 `192.168.50.23` 且不 commit。
9. 通过 `/api/imports/evidence` 导入一份便携包内 CSV，确认 Evidence、SHA256、raw preview 和 IOC summary 正常。
10. 通过 `/api/imports/upload` 上传单个浏览器文件，确认 Evidence ID、SHA256、raw preview、IOC summary、`source_rel_path` 位于 `cases/<case_id>/imports/uploads/`、`stored_rel_path` 位于 `cases/<case_id>/evidence/raw/`，并写入 `evidence.imported` audit。
11. 通过 `/api/imports/upload-bundle` 上传一个确定性小 ZIP，确认多个 entry 被逐条导入 Evidence，nested ZIP 被 skipped，Bundle Manifest 位于 `cases/<case_id>/imports/bundles/`，并写入 `import.bundle.completed` audit，且不写 Graph / Task。
12. 导入 `15_boundary_firewall_vendor_alt.csv` 为 `generic_log`，调用 `GET /api/imports/mapping/schema` 和 `GET /api/imports/mapping/builtin-templates`，使用 Built-in Generic Mapping Template 生成 preview request，确认模板标记 `kind=builtin_generic`、`verified_vendor=false`、`sample_basis` 存在，且模板预填只触发 preview、不自动写 derived artifact；随后执行 mapping preview/apply，确认 normalized CSV 位于 `cases/<case_id>/derived/normalized/`、profile JSON 位于 `cases/<case_id>/config/mappings/`；随后保存 case-local Mapping Template、list/get 该模板，确认模板不包含 `source_evidence_id` 且写入 `mapping.template.saved` audit；再运行 NAT Trace 确认 mapped Evidence ID 参与 `evidence_refs` 且定位 `192.168.50.23`。
12a. 导入一份 transform-friendly CSV 为 raw Evidence，使用 Rich Field Mapping Wizard deterministic transforms 执行 mapping preview/apply，覆盖 `regex_extract`、`split_part`、`merge`、`value_map`，确认 `transform_preview`、`transform_warnings`、profile transforms、audit transforms、normalized source lineage 和 no Graph / Task / Command side effect。
13. 再次执行 NAT Trace preview，确认通用导入不会污染 `firewall_log` / `router_nat` / `dhcp_inventory` 契约。
14. 使用 `TRACEUSB_FAKE_MINIMAX_RESPONSES` 执行一次离线可控 AI Recommendations，确认返回 `generated`、backend confirmed facts、filtered evidence_refs 和 recommendations artifact path。
15. 再执行一次离线可控 AI Direct Command Agent Loop，确认返回 status、steps、evidence_ids 和 progress_note。
16. 执行一次 Windows Quick Triage Playbook，确认返回 steps、manifest Evidence、evidence_ids、progress_note 和 completed_task_ids。
17. 读取 Case Status，确认 Dashboard / Task Board / AI Progress 的聚合数据与 `progress_note_markdown` 返回正常。
18. 确认 Evidence、Task、waiting_customer、Graph 和 Progress Note 返回正常。
19. 执行 Persistence Analysis 和 Triage Correlation commit，确认写入的 Graph edge 都带 Evidence ID，并可通过 Traceability API 回溯。
20. 导入 `14_windows_security_events.json` 为 `windows_event_log` Evidence，调用 `POST /api/cases/{case_id}/events/parse` 生成 derived event artifact。
21. 在 Windows 上用 `wevtutil epl Application` 生成临时 native `.evtx`，导入为 `windows_event_log` Evidence，调用 `POST /api/cases/{case_id}/events/parse-evtx` 生成 converted JSON artifact 和 parsed event artifact；非 Windows smoke 打印 `evtx_fixture_status=skipped_non_windows`，不作为硬失败。
22. 读取 Investigation Timeline，确认 Evidence、Command、Audit record-level 事件按时间排序，包含关键 commit audit，并返回 `kind=windows_event`、`time_source=event_level`、`event_entry_has_evidence_id=True`，且 Windows EVTX smoke 返回 `evtx_timeline_has_event_level_entry=True`。
23. 调用 `POST /api/cases/{case_id}/reports/final-draft`，确认最终报告草稿 Markdown artifact 位于 `cases/<case_id>/reports/final-drafts/`，并写入 `report.final_draft.saved` audit。
24. 调用 `POST /api/cases/{case_id}/reports/final-draft/docx`，确认 DOCX artifact 位于 `cases/<case_id>/reports/final-drafts/`，包含 required OOXML entries、Evidence ID reference，并写入 `report.final_draft_docx.saved` audit。
25. 调用 `POST /api/cases/{case_id}/reports/final-draft/pdf`，确认 PDF artifact 位于 `cases/<case_id>/reports/final-drafts/`，包含 `%PDF-` header、Evidence ID reference，并写入 `report.final_draft_pdf.saved` audit。
26. 调用 `POST /api/cases/{case_id}/exports/audit-log`，确认 Audit Log JSON / Markdown artifact 位于 `cases/<case_id>/exports/audit/`，导出 JSON 不包含本次 `audit.export.saved` 自己。
27. 执行一条 `cmd echo` Command。
28. 确认命令 evidence、stdout、stderr 的绝对路径和相对路径返回正常。
29. 确认 Case Read API 可以从便携包内的 `case.db` 读取 Graph、Evidence、Task、Command 与 Audit。
30. 调用 `PUT /api/settings/active-case` 保存 smoke case，确认 `runtime_settings.json` 位于当前 `TRACEUSB_HOME/config/`，且 `cases_root_abs` 仍等于当前 `TRACEUSB_HOME/cases`。
31. 导入 synthetic Linux process / network / cron / systemd Evidence，复用 auth_log Evidence，调用 `POST /api/cases/{case_id}/linux-triage-analysis` preview / commit，确认 derived artifact、audit、`linux_event` Timeline、Evidence ID 和 no-side-effect 边界。
32. 调用 `GET /api/imports/scenarios/multi-hop-trace-003` 和 `POST /api/imports/scenarios/multi-hop-trace-003/verify`，确认 complex synthetic lab 的 NAT ambiguity、Web/Auth hypothesis、Linux triage hypothesis、Timeline observations、cleanup 和 no active-case pollution 均通过。

AI Recommendations smoke 必须排在 AI Direct Command Agent Loop 之前，因为 `backend/app/services/minimax_client.py` 中的 fake response index 是同一进程共享状态。fake MiniMax responses 的顺序必须先提供 Recommendations JSON，再提供 Agent Loop 的 `run_command` 和 `stop` JSON，避免 Direct Command Loop 消耗错误响应。

P1 Browser File Upload Import v1 portable smoke 必须输出并 gate 以下 key：

```text
upload_import_status=200
upload_evidence_id_present=True
upload_sha256_len=64
upload_stored_rel_under_cases=True
upload_source_rel_under_imports=True
upload_ioc_summary_present=True
upload_raw_preview_present=True
upload_audit_present=True
```

P1 ZIP Bundle Import v1 portable smoke 必须输出并 gate 以下 key：

```text
bundle_import_status=200
bundle_imported_count>=2
bundle_skipped_count>=1
bundle_manifest_exists=True
bundle_manifest_rel_under_imports=True
bundle_evidence_ids_present=True
bundle_evidence_under_case=True
bundle_audit_present=True
bundle_no_graph_task_side_effect=True
```

P1 Linux Quick Triage Analysis v1 portable smoke 必须输出并 gate 以下 key：

```text
linux_process_import_status=200
linux_network_import_status=200
linux_cron_import_status=200
linux_systemd_import_status=200
linux_triage_preview_status=200
linux_triage_commit_status=200
linux_suspicious_process_flagged=True
linux_suspicious_network_flagged=True
linux_persistence_flagged=True
linux_auth_failure_burst_flagged=True
linux_triage_artifact_exists=True
linux_triage_audit_present=True
linux_event_in_timeline=True
linux_event_has_evidence_id=True
linux_triage_no_confirmed_fact=True
linux_suspicious_is_hypothesis=True
linux_triage_no_graph_task_command_side_effect=True
```

P1 Complex Synthetic Lab Pack v1 portable smoke 必须输出并 gate 以下 key：

```text
trace003_scenario_detail_status=200
trace003_expected_complex_blocker=True
trace003_verify_status=passed
trace003_required_source_types_present=True
trace003_nat_ambiguity_blocker=True
trace003_nat_no_confirmed_downstream_edge=True
trace003_web_hypothesis_not_confirmed=True
trace003_linux_hypothesis_not_confirmed=True
trace003_web_event_in_timeline=True
trace003_linux_event_in_timeline=True
trace003_no_confirmed_compromise=True
trace003_cleanup_completed=True
trace003_no_active_case_pollution=True
```

P1 Rich Field Mapping Wizard v1 portable smoke 必须输出并 gate 以下 key：

```text
mapping_wizard_transform_preview_status=200
mapping_wizard_regex_extract_works=True
mapping_wizard_split_part_works=True
mapping_wizard_merge_works=True
mapping_wizard_value_map_works=True
mapping_wizard_transform_preview_present=True
mapping_wizard_transform_warnings_present=True
mapping_wizard_apply_status=200
mapping_wizard_transforms_in_profile=True
mapping_wizard_transforms_in_audit=True
mapping_wizard_normalized_source_lineage=True
mapping_wizard_not_vendor_certified=True
mapping_wizard_no_graph_task_command_side_effect=True
```

smoke 默认会删除自身创建的 `CASE-20260625-PORTABLE-SMOKE` 案件目录，避免污染最终包。
如果需要保留测试案件用于调试，可加 `--keep-case`。

## 5.1 Release Evidence Checkpoint

P0 feature-complete-candidate 之后，发布前应生成项目级 Release Evidence Checkpoint，用于把 backend tests、frontend tests/build、portable smoke、manifest、runtime classification 和 hygiene 检查收敛成一份机器可读 JSON 与人可读 Markdown。

Checkpoint artifact 保存到：

```text
logs/release_checkpoints/<UTC-timestamp>/
  checkpoint.json
  checkpoint.md
  evidence/
```

该目录是项目级发布证据，不是案件证据，禁止写入 `cases/`。

推荐流程：

```powershell
New-Item -ItemType Directory -Force logs\release_checkpoints\latest-inputs

Push-Location backend
python -m pytest -q *> ..\logs\release_checkpoints\latest-inputs\backend-pytest.txt
$backendExit=$LASTEXITCODE
Pop-Location

Push-Location frontend
npm run test:ui-state *> ..\logs\release_checkpoints\latest-inputs\frontend-ui.txt
$frontendUiExit=$LASTEXITCODE
npm run build *> ..\logs\release_checkpoints\latest-inputs\frontend-build.txt
$frontendBuildExit=$LASTEXITCODE
Pop-Location

scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable.txt
$buildPortableExit=$LASTEXITCODE

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-<date>-RCHK-SMOKE *> logs\release_checkpoints\latest-inputs\portable-smoke.txt
$smokeExit=$LASTEXITCODE

scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-<date>-RELOCATION-SMOKE *> logs\relocation-smoke-<date>.txt
$relocationSmokeExit=$LASTEXITCODE

python scripts\release_checkpoint.py `
  --home dist\TraceUSB-portable `
  --backend-pytest-output logs\release_checkpoints\latest-inputs\backend-pytest.txt `
  --backend-pytest-exit-code $backendExit `
  --frontend-ui-output logs\release_checkpoints\latest-inputs\frontend-ui.txt `
  --frontend-ui-exit-code $frontendUiExit `
  --frontend-build-output logs\release_checkpoints\latest-inputs\frontend-build.txt `
  --frontend-build-exit-code $frontendBuildExit `
  --build-portable-output logs\release_checkpoints\latest-inputs\build-portable.txt `
  --build-portable-exit-code $buildPortableExit `
  --smoke-output logs\release_checkpoints\latest-inputs\portable-smoke.txt `
  --smoke-exit-code $smokeExit `
  --relocation-smoke-output logs\relocation-smoke-<date>.txt `
  --relocation-smoke-exit-code $relocationSmokeExit `
  --smoke-case-id CASE-<date>-RCHK-SMOKE
```

规则：

* `pass` 只来自真实命令输出、manifest 结果或轻量 hygiene 检查。
* 缺少输入日志时，对应项必须为 `unknown`，不得默认通过。
* `build_portable.ps1` 的 native command 包装层以 exit code 为失败判据；stderr warning/info 会保留在 build log 中，但 exit code 为 `0` 时不作为失败。
* official Windows embeddable Python zip 可以下载到 `build/downloads/` 作为构建输入，但不得提交 zip 或展开后的 runtime 二进制到源码仓库。
* development venv runtime 可以证明本机便携链路，但不能证明跨主机 plug-and-play。
* 当 `runtime_kind=venv` 时，checkpoint 结论应为 `feature_complete_candidate`，且 `embedded_runtime` 必须为 `blocked`。
* 只有提供外部 `python-*-embed-amd64.zip` 并完成 `--require-embedded-runtime` smoke 后，才能把 embedded runtime 相关项标为通过。

## 5.2 Relocation Smoke

Release-hardening 必须验证便携包复制到不同绝对路径或模拟盘符后仍可运行：

```powershell
scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-<date>-RELOCATION-SMOKE `
  *> logs\relocation-smoke-<date>.txt
```

该 smoke 会复制 `dist/TraceUSB-portable` 到临时目录，优先用 `subst` 暴露为临时盘符，随后运行 `smoke_portable.py --require-embedded-runtime --keep-case`。wrapper 会验证 `TRACEUSB_HOME`、`cases_root`、embedded runtime classification、manifest verification、Command artifact 绝对/相对路径、source-home residue，并默认清理临时 case、临时盘符和 relocated copy。

单主机 relocation smoke 不能替代真实跨主机 SSD 验证，但它是当前自动化 release gate，用于证明盘符变化和路径恢复不变量。

## 5.3 Release Distribution Artifact

P0 release-hardening 在 embedded runtime、portable smoke 和 relocation smoke 通过后，应生成可交接的 zip 发布物：

```powershell
scripts\package_release.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CheckpointPath logs\release_checkpoints\20260629T040614Z\checkpoint.json `
  *> logs\release-package-20260629.txt
```

该命令从 `dist/TraceUSB-portable` 创建 clean staging copy，删除 staging 中的 `__pycache__`、`*.pyc`、`*.pyo`，先验证 `manifests/package_manifest.sha256`，再生成：

```text
dist/releases/<release_name>/
  <release_name>.zip
  <release_name>.zip.sha256
  release_manifest.json
  release_manifest.md
  release-extract-smoke.txt
```

生成 zip 后，脚本会解压到 fresh workdir，并对解压后的 `TraceUSB-portable` 再运行 `scripts\smoke_relocation.ps1`。发布包验证不引入 code signing、installer、updater、命令限制、审批阻断或默认脱敏。

最新已验证 D: 维护机 release-candidate：

```text
release_name=TraceUSB-P0-20260726-REALSSD-CANDIDATE
release_archive_path=dist\releases\TraceUSB-P0-20260726-REALSSD-CANDIDATE\TraceUSB-P0-20260726-REALSSD-CANDIDATE.zip
release_archive_sha256=d5ea168f71539c5f022f20bf07c1bd45be11ce3a87c6d2ca2f04fe7df07a768d
release_archive_size_bytes=158233566
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
distribution_artifact=pass
checkpoint_json=logs\release_checkpoints\real-ssd-20260726-current\real-ssd-final\20260726T064855Z\checkpoint.json
checkpoint_conclusion=release_candidate
media_verification=logs\release_checkpoints\real-ssd-20260726-current\inputs\real-ssd-media-verification-final-provenance.txt
media_verify_status=pass
media_final_provenance_status=pass
release_final_provenance_json=dist\releases\TraceUSB-P0-20260726-REALSSD-CANDIDATE\release_final_provenance.json
release_final_provenance_status=written
release_manifest_checkpoint_conclusion=incomplete_evidence
final_checkpoint_supersedes_manifest_checkpoint=True
archive_sha256_matches_manifest=True
real_ssd_target=F:\TraceUSB-P0-20260726-REALSSD-CANDIDATE
real_ssd_same_host_verification=pass
cross_host_verification=pending
```

该结果绑定当时的 exact 25-tool Runtime、fresh backend/frontend/build/portable/relocation、
真实 extracted launcher/Runtime、distribution、final provenance、D:维护机基线和
F:真实USB SSD上的逐文件SHA256、fresh extraction、embedded runtime/backend、
manifest、health、`TRACEUSB_HOME`/`cases_root`自定位与cleanup。F:修复后保持
`Healthy / OK / NOT Dirty`。这只证明同一台Windows开发机上的真实SSD Gate，不是
第二台Windows主机的cross-host evidence；当前unsigned ZIP也不得作为首次GitHub
source-only发布物。

最新能力实现和后续 P1 增量证据以 [22_P0_STATUS_MATRIX.md](22_P0_STATUS_MATRIX.md) 为准。没有新的 release checkpoint、release package 和 media verification 前，不得把后续增量切片写成新的已验证 full release。

当前 `release_manifest.json` 中的 `checkpoint_path` 仍记录 package 生成前的预 checkpoint；最终 release-candidate 结论以本节列出的 final checkpoint 和 `release_final_provenance.json/md` sidecar 为准。该 sidecar 在 final checkpoint 写完后生成，记录 release manifest SHA256、package-time checkpoint、final checkpoint、archive SHA256 和 `archive_sha256_matches_manifest`，不修改 release zip 或其 SHA256。

## 5.4 Operator Handoff / Media Verification

发布包生成后，操作员交接流程见：

```text
docs/operator/TRACEUSB_RELEASE_HANDOFF.md
```

该指南覆盖复制到真实 SSD、SHA256 校验、解压、首次启动、`Windows SmartScreen`、只读介质、端口占用、`MiniMax_API_KEY` 配置和验证边界。P0 的 SHA256 校验用于发现复制损坏或文件不一致，不是 code signing，也不声明防恶意篡改。

真实 SSD / 跨主机现场执行清单见 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`。该清单用于保存 `verify_release_on_media.ps1` 输出、目标主机信息和 handoff evidence；它本身不代表真实外部验证已经完成。

可在任意介质路径上运行轻量 first-run 验证：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_release_on_media.ps1 `
  -ReleaseDir dist\releases\TraceUSB-P0-20260703T055510Z `
  -Extract `
  -ExtractRoot build\media-verification `
  -OutputPath logs\media-verification-p1-full-provenance-20260703T063500Z.txt
```

该验证会：

1. 读取 `release_manifest.json`。
2. 校验 release zip SHA256 和 `.zip.sha256` sidecar。
3. 如存在 `release_final_provenance.json/md`，校验 schema、release name、manifest SHA256、archive SHA256、final checkpoint conclusion 和 supersedes 语义；旧 release 或 final checkpoint 前的 package-time media verification 缺少该 sidecar 时输出 `media_final_provenance_status=unknown`，不作为失败。
4. 解压到 fresh workdir。
5. 使用解压包内的 `runtime/python/python.exe` 验证 `manifests/package_manifest.sha256`。
6. 从解压路径启动 FastAPI backend。
7. 检查 `/api/health` 和 `/api/settings`。
8. 确认 `traceusb_home_abs` 与 `cases_root_abs` 指向当前介质路径。
9. 停止 backend 并清理验证目录。

最新模拟介质验证证据：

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
media_runtime_is_embedded=True
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

该结果证明当前 release artifact 可从一个 fresh extraction path 启动并解析自身 `TRACEUSB_HOME`，并且 final checkpoint 后生成的 `release_final_provenance.json/md` sidecar 与 release zip / manifest 一致。后续 release 若按“package -> media verification -> final checkpoint”顺序生成 sidecar，应在 final checkpoint 后再运行一次 `verify_release_on_media.ps1`，让 `media_final_provenance_status=pass` 成为交接证据。真实 SSD / 跨主机验证仍需操作员在目标介质和目标主机上按 handoff guide 手动执行并保存输出。

## 5.5 Codex CLI-derived Agent Runtime Sidecar / Task 7

Task 7 把 pinned Codex-derived runtime 作为 versioned sidecar 纳入 embedded portable 与 release pipeline，但不把它塞入 `TraceUSB.exe` onefile。静态交付文件集固定为：

```text
runtime/agent/
  codex-source.lock.json
  config/traceusb-runtime.toml
  b24aa20107f365a1d0f06de9e0b28df5c516c7dd/
    traceusb-agent-runtime.exe
    component.json
    licenses/LICENSE
    licenses/NOTICE
```

可信构建锁定值：

```text
source_commit=b24aa20107f365a1d0f06de9e0b28df5c516c7dd
runtime_binary_sha256=e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576
runtime_config_sha256=4d2756d09404b5ae29fb7a1b0331acef34721de1d3d41f3290e27f7613541e69
source_patch_sha256=74d6a7781de2de34c6cbd29b11d7228a3a2c11666568ff8b729c8c724ebde701
driver_patch_sha256=9817713e5208295544d35ad2c74663f0d6d9dafdf50b03da045cba292cc06496
driver_binary_sha256=1ceecedd70c6e1d655b756476fde558189809aab279523f3d8b79a4767ec93f2
license_sha256=aa5e89edcbbd01fc3fb188a527d8bdc0da5812305cab220c84348c14ea427288
notice_sha256=3c505dc54be731583470ef3584e5cb96d60df7add3e7e36294cf4dea8316a5cb
```

Packaging 不信任 source tree 自报的单个 component hash。`build_portable.ps1` 在复制前验证 binary/config/source patch/driver/license/NOTICE 的完整 provenance；`package_release.ps1` 从静态 allowlist 重建 staging，再对 staged component 和 package manifest 复验。`cases`、`logs`、`audit`、`exports` 等 mutable root 只创建 `.keep`，不复制已有案件、日志或运行状态；`auth.json`、`local.env`、`runtime_settings.json`、credential/token/session/cache、Codex home/state、空 forbidden directory 和 reparse point 必须 fail closed。`ReleaseName` 只能是安全单层目录名，并拒绝 Windows 尾随点别名与 DOS reserved device basename；Source/Output/Work/Checkpoint 路径必须满足受控包含关系且不能形成 source-output、source-work、source-checkpoint 或 checkpoint-output/work overlap；输出根、work root、checkpoint 和复制树的 reparse ancestor/entry 都会被拒绝。Clean build 删除旧 output 时也先拒绝/安全处理 junction，不能沿 reparse target 递归删除外部目录。

Launcher backend 子进程使用显式 host environment allowlist。它保留 Windows/Python/代理/证书运行所需变量、backend 所需 `MiniMax_API_KEY`，以及封闭 backend selection `TRACEUSB_AGENT_BACKEND`；后者仍由 application facade 校验为 `legacy_deterministic | codex_runtime`，未知值 fail closed 且不得 fallback。Launcher 丢弃宿主 `CODEX_HOME`、OpenAI/Anthropic key、MCP capability 与其他未列入变量，并强制 `CODEX_EXEC_SERVER_URL=none`。`TRACEUSB_FAKE_MINIMAX_RESPONSES`和`TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT`都不从正式宿主环境继承，只能由test harness通过显式`test_only_environment`注入。真实`TraceUSB.exe` smoke若需要后者，只接受`--traceusb-test-codex-provider-script`，且脚本必须是`TRACEUSB_HOME/logs/architecture_spikes`直属、64 KiB内、schema exact的JSON文件。该test-only provider只替代upstream provider stream，仍运行真实pinned Runtime、Responses translation、Gateway、HTTP MCP和durable writers；它不改变正式默认MiniMax路径。Windows launcher 使用 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` 管理 backend 及其后代进程树；即使 browser-open 抛出异常，launcher 也必须关闭 Job handle、终止 backend tree 并等待清理完成。

`-RequireAgentRuntime` 不允许配合 `-SkipExtractSmoke` 或
`-SkipAgentRuntimeSmoke`。Release 必须先在 fresh extraction path 跑完整
relocation smoke，再真正启动解压包中的 `TraceUSB.exe` 与 sidecar。Agent runtime
probe root 使用 release workdir 下的短路径 `ar`，避免 terminal Artifact atomic temp
name 在 Windows 10 传统 `MAX_PATH` 边界失败；probe evidence 不进入 release 目录或
ZIP。

Windows release reverification 的 `-WorkRoot` 必须使用受控短路径（默认仓库内
`build\rs`）。`package_release.ps1` 不再把完整 `ReleaseName` 重复放进内部 work
path，而是使用 `ReleaseName` SHA256 前 12 位派生 `w-<12 hex>`，并使用 `s/e/x/ar`
短内部目录；expanded `TraceUSB-portable` 会移动为短 launcher home `x` 后再运行真实
launcher/Runtime Gate。`-RequireAgentRuntime` 还会对过长 work path 提前 fail
closed。Agent Runtime 的 per-Run state root 默认仍为 Case 内的
`ai/runtime/<run_id>/codex-home`；TraceUSB 预测 `sessions/<date>/rollout-*.jsonl` 后，
若普通 Win32 路径预算不足，则确定性切换到同一 Case 内的紧凑
`r/<run_id>/c`，不使用外部临时工作区或第二套 authority。`codex-home/sessions/<date>/
rollout-*.jsonl` 仍会追加内部层级；相关 `[WinError 3]` 应作为构建路径 Gate 失败处理，
不能误判为 Runtime lifecycle 回归，也不能通过关闭真实 packaged launcher smoke 绕过。

Release-level bridge probe 的 Tool golden 不得复制一份会随产品演进漂移的旧
Pydantic schema。当前 probe 显式固定 exact 32 domain tools，名称来自 canonical
`TRACEUSB_DOMAIN_MCP_TOOL_ORDER`；wire schema 从当前
`InvestigationToolRegistry.manifest()` 生成，并按 pinned Codex Runtime 支持的 JSON
Schema 子集确定性 normalization。每个 model request 仍必须验证 exact namespace、
exact Tool names、forbidden schema keys absent，且 output schema 不进入 Responses
wire。Tool 数量变更必须同时更新显式 count Gate，不能静默接受任意 Registry 扩张。

Customer-authorized MiniMax Evidence Egress的fresh portable Gate额外运行
`scripts/probe_cloud_evidence_egress_portable.py`。该offline synthetic probe使用
packaged embedded Python与packaged backend，验证Schema V6、actual MCP
ToolOutcome opaque、first provider payload exact raw once、durable sent、history
replay no raw + marker和Audit no raw。probe后再次执行strict manifest；当前结果为
`4953 / 0 missing / 0 mismatch / 0 unexpected`。该结果不是live provider、
真实客户Evidence或不同物理主机验证。

Runtime Final Report Export的fresh portable Gate额外运行
`scripts/probe_final_report_export_portable.py`。该offline synthetic probe使用
packaged embedded Python与packaged backend，验证当前exact 32边界仍包含
`final_report_export`、DOCX/PDF structured
ToolOutcome、magic、SHA256、portable path、report Audit authority和0
Graph/Task/Command/Evidence side effects。probe-owned Case必须在结束后清理。

Runtime Evidence Timeline Read的fresh portable Gate运行
`scripts/probe_timeline_read_portable.py`。该offline synthetic probe验证exact 32、
Evidence Gate tamper fail-closed、desc/limit、inclusive window、per-event Evidence
refs、0-event Coverage、secret/absolute/raw projection边界和0领域side effect；
probe-owned Case与临时tamper bytes必须在结束前恢复/清理。

Runtime Evidence Traceability Read的fresh portable Gate运行
`scripts/probe_traceability_read_portable.py`。该offline synthetic probe验证
exact 32、Evidence Gate tamper fail-closed、per-relation bounded linkage、
secret/absolute/raw/Command/Audit/Graph-properties projection边界和0领域side
effect；probe-owned Case与临时tamper bytes必须在结束前恢复/清理。

Runtime Native EVTX Parse的fresh portable Gate运行
`scripts/probe_windows_evtx_runtime_portable.py`。该Windows-only offline local
probe使用`wevtutil epl`生成probe-owned EVTX，再经
`RuntimeEventProjector + AgentMcpToolBridge`执行durable
`windows_evtx_parse`，不能用operator HTTP `parse-evtx` smoke替代。Probe必须验证
exact 32、真实vetted fixed converter只执行一次、两个Artifact/hash、两个Audit
authority、event-level Timeline、completed exact replay、tamper fail-closed、
secret/absolute/raw projection边界、无Evidence/Graph/Task/Command写入与owned
Case cleanup。该结果只代表本机或packaged local Windows synthetic验证，不代表
真实客户EVTX、physical cross-host、法律可采性或第三方工具认证。

Runtime Customer Request Pack Generate的fresh portable Gate运行
`scripts/probe_customer_request_pack_runtime_portable.py`。该offline synthetic
probe必须用packaged embedded Python与packaged backend，经
`RuntimeEventProjector + AgentMcpToolBridge`先创建一个structured blocking
Field Action Task，再执行`customer_request_pack_generate`。Probe验证exact 32、
Markdown/JSON portable ArtifactRefs与SHA256、single Request Pack Audit、
completed replay不重复文件/Audit、no Evidence/Claim/Graph/Task/Command
side effect、system secret boundary与owned Case cleanup。该结果不证明客户实际
收到/回复资料、不代表physical cross-host或真实客户现场验证。

Runtime IOC Candidate Promotion的fresh portable Gate运行
`scripts/probe_ioc_candidate_promotion_runtime_portable.py`。该offline synthetic
probe必须通过`RuntimeEventProjector + AgentMcpToolBridge`验证exact 32 namespace、
tampered Evidence fail-closed、Graph `ClueNode(status=candidate)`与promotion Audit
authority、completed replay、same-candidate多Evidence merge、no-confirmed-fact、
system-secret pre-persistence rejection与owned Case cleanup。Probe不查询IOC
reputation，不证明恶意性、感染、incident attribution、真实客户Evidence或
physical cross-host。

Runtime IOC-to-Conclusion Golden Scenario的fresh portable Gate运行
`scripts/check_agent_ioc_conclusion_runtime.py`。该probe以真实pinned stdio Runtime
和HTTP MCP执行7步`staged list -> batch import -> promote -> correlate -> Claim ->
Review -> Report`，再调用production相同Graph reconciliation。packaged
`smoke_agent_runtime.ps1`同时用显式test-only provider验证真实`TraceUSB.exe`默认
Runtime HTTP Command exactly-once；`smoke_portable.py`验证默认Agent Chat只调用
`case_evidence_bundle_generate`。两条test-only路径都不得调用live MiniMax，
不得进入正式host environment或package manifest。

2026-07-28 clean embedded portable结果：Golden Scenario=`8 model requests /
7 durable completed steps`，Agent Runtime smoke全部required marker通过，portable
full smoke通过；strict manifest=`4988 / 0 missing / 0 mismatch / 0 unexpected`。
test provider smoke另验证无live MiniMax key也能驱动source async HTTP Command
exactly-once。该结果仍是本机packaged synthetic evidence，不是live provider、
不同物理主机或真实客户Evidence验证。

截至 2026-07-17，Task 7 的 artifact-specific 证据统一保存在 ZIP 外部：真实 launcher 对比 smoke 为 `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt`；release 证据为 `dist/releases/TraceUSB-Task7-AgentRuntime-20260717/` 下的 `.zip.sha256`、`release_manifest.json`、`release-extract-smoke.txt` 和 `agent-runtime-smoke.txt`；最终回归计数与边界记录在 `docs/dev/CODEX_RUNTIME_SPIKE_WORKLOG.md`。

本文会随 portable 一起进入 ZIP，因此不得硬编码“当前 ZIP 自身”的 SHA256、archive size、portable tree size、cold start 或 working-set 数值，否则更新本文会再次改变被描述的 artifact，形成不可收敛的自引用。每个 release 的外部 `.zip.sha256` 与 `release_manifest.json` 才是该 artifact 的权威 hash/size 记录；本节只冻结可重复验证的 packaging contract。

最新外部证据已让 package、fresh extraction relocation、真实 packaged launcher/sidecar、required markers、strict manifest、component verifier、静态六文件 sidecar、mutable/forbidden/reparse hygiene、release top-level hygiene 和 cleanup 全部通过。该 artifact 的 `checkpoint_conclusion=incomplete_evidence`，因此它是 Architecture Spike Task 7 packaging evidence，不是新的产品 `release_candidate`、不是 Task 8 Go 结论，也不替代真实 SSD / 跨主机验证。

Task 7 的 focused/backend regression、frontend production build、PyInstaller clean build、Python compileall、PowerShell parser、docs governance、diff check 与 secret scan 均已通过；精确计数以 ZIP 外 worklog 为准。这个完成状态只关闭 Task 7 的 sidecar packaging / launcher Gate。

Task 7 仍不表示正式 `/api/agent/chat`、legacy Report/Graph 或完整调查闭环已经迁移；live MiniMax network round trip、Task 5 所述真实 pinned-runtime/Windows Command process-kill matrix、真实 SSD/cross-host 仍未验证。

## 5.6 Offline Investigation Handoff portable Gate

Clean portable tree必须包含：

```text
backend/app/api/investigation_handoffs.py
backend/app/services/investigation_handoff.py
scripts/probe_investigation_handoff_portable.py
scripts/smoke_portable.py
docs/design/53_OFFLINE_INVESTIGATION_HANDOFF_V1.md
```

Dedicated offline synthetic Gate：

```powershell
dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_investigation_handoff_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-HANDOFF-PROBE
```

Probe必须从packaged backend创建probe-owned Case、Raw Evidence、截图、Command和
Report，验证固定7-member、每个component size/SHA256、开放快照无host absolute
metadata/system secret、完整嵌套Case Archive、History/download、same-Home 409、
secondary Home restore、Evidence/Command bytes、路径重写、双Audit authority、无LLM/
Command执行和current canonical Tool boundary。结束后必须安全删除owned Case、Handoff、
Handoff生成的Case Archive、secondary Home与`_rt` staging。

Portable full smoke同时必须通过真实HTTP API验证：

```text
investigation_handoff_export_status=200
investigation_handoff_history_status=200
investigation_handoff_download_status=200
investigation_handoff_same_home_conflict_status=409
investigation_handoff_secondary_restore_status=200
investigation_handoff_fixed_seven_members=True
investigation_handoff_component_hashes_valid=True
investigation_handoff_restored_evidence_bytes_exact=True
investigation_handoff_restored_command_output_exact=True
investigation_handoff_restored_paths_rewritten=True
investigation_handoff_restored_audit_authority_valid=True
```

Full smoke先在既有secondary Home执行Handoff restore并读取验证，随后删除该probe恢复
Case，再在同一Home继续执行既有Case Archive restore，防止两个restore Gate互相遮蔽。
最终strict manifest必须为0 missing/mismatch/unexpected；`cases/`、`config/`、`_rt`、
8765/8766 listener与Python bytecode继续满足既有卫生边界。该Gate是本机packaged
synthetic evidence，不得写成真实SSD或不同物理Windows主机cross-host完成。

## 5.7 Windows Persistence Structured Collection portable Gate

Clean portable tree必须包含：

```text
backend/app/services/windows_collection_authority.py
backend/app/services/windows_persistence_collection.py
backend/app/services/windows_persistence_collection_profile.py
scripts/probe_windows_persistence_collection_runtime_portable.py
docs/design/59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md
```

Dedicated Gate必须使用embedded Python在当前Windows主机真实执行四个server-owned
collector：

```powershell
dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_windows_persistence_collection_runtime_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-PERSISTENCE-COLLECT-PROBE
```

Probe必须验证current exact 42 Tool boundary、Scheduled Tasks / Startup Commands /
Run/RunOnce / WMI permanent subscriptions四条Command/Command Evidence/Audit链、最多
五条canonical derived Evidence、manifest/Coverage、`persistence_analyze` WMI消费、
partial/failed、completed replay、tamper、cancel/`outcome_unknown`、no raw/no secret/
no fact投影与owned Case cleanup。既有packaged Runtime probes、Agent Runtime smoke和
portable full smoke必须同步复验，防止Registry数量迁移破坏旧Tool。

最终portable仍只允许`cases/.keep`与`config/local.env.example`作为对应目录成员；
不得残留真实主机Persistence snapshot、`runtime_settings.json`、`.pyc`、`auth.json`、
`local.env`或TShark binary。该Gate只证明当前本机和packaged Windows路径；在Windows 10
Guest实际执行新Tool前，不得写成Windows 10 Persistence collection已验证，更不得扩展
为physical cross-host、真实客户主机、法律可采性、code signing或public binary完成。

## 5.8 Windows Authenticode Analyze portable Gate

Clean portable tree必须包含：

```text
backend/app/services/windows_authenticode_analysis.py
backend/app/services/windows_authenticode_profile.py
scripts/probe_windows_authenticode_runtime_portable.py
docs/design/60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md
```

Dedicated Gate必须使用embedded Python调用正式Runtime Tool，并只使用本地fixture：

```powershell
dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_windows_authenticode_runtime_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-AUTHENTICODE-PROBE
```

Probe必须验证current exact 42 Tool boundary、signed embedded Python的
`valid/0x00000000`、harmless unsigned synthetic PE的`not_signed/0x800b0100`、
byte-mutated signed PE的`hash_mismatch/0x80096010`、固定script digest、Job Object、
cache-only/no-revocation/no-catalog Coverage、completed replay不重跑WinTrust、tamper和
wrong-source fail closed、no raw/no path/no secret/no fact以及scratch/owned Case cleanup。
既有packaged Runtime probes、Agent Runtime smoke和portable full smoke必须同步复验。

该Gate不执行fixture，不调用网络或reputation，也不证明文件安全、发布者身份获得客户
确认、恶意性、主机感染或incident attribution。Windows 10 Guest对新Tool的实际运行、
真实客户样本、physical cross-host、catalog signature、revocation、code signing和
public Windows binary继续显式pending。

## 5.9 Image OCR Analyze portable Gate

Clean portable tree必须包含：

```text
backend/app/services/image_ocr_analysis.py
backend/app/services/image_ocr_profile.py
scripts/probe_image_ocr_runtime_portable.py
docs/design/61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md
```

Dedicated Gate必须使用embedded Python调用正式Runtime Tool，并在运行时通过Windows
`System.Drawing`动态生成本地PNG/JPEG fixture，不把固定图片、OCR结果或fixture提交
到源码或残留在portable：

```powershell
dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_image_ocr_runtime_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-IMAGE-OCR-PROBE
```

Probe必须验证current exact 42 Tool boundary、PNG/JPEG、中文/英文、IPv4/domain
OCR-derived candidate、bounded word rectangle、固定Windows Media OCR脚本digest、
Evidence前后完整性、completed replay不重新调用engine、tamper/wrong-source fail
closed、no raw image/no host path/no secret/no fact、scratch与owned Case cleanup。
既有packaged Runtime probes、Agent Runtime smoke和portable full smoke必须同步复验。

该Gate不把OCR文字、region、candidate、0 hit或completed状态写成原图事实、恶意性、
主机感染或incident attribution。Windows 10 Guest实际OCR、真实客户截图、handwriting、
table/layout reconstruction、physical cross-host、code signing和public Windows binary
继续显式pending。

2026-07-30本切片最终验证：clean embedded build、dedicated packaged OCR probe
16项、13个既有packaged Runtime probes、Investigation Handoff probe、Agent Runtime
smoke与portable full smoke全部通过；strict manifest为`5026 / 0 missing /
0 mismatch / 0 unexpected`。最终portable mutable roots仅保留`.keep`，config仅保留
`local.env.example`，不存在`.pyc/.pyo`、`_rt`、runtime settings、auth/local secret、
TShark binary或残留8765/8766 listener。zh-CN/en-US在`1280×720`与`1440×900`的
completed状态，以及zero-text、blocked、failed和truncated-long状态Browser QA通过；
页面与OCR panel无横向溢出、console warning/error为0。

## 5.10 Registry Hive Analyze portable Gate

Clean source-only portable tree必须包含：

```text
backend/app/services/bounded_process.py
backend/app/services/registry_hive_analysis.py
backend/app/services/registry_hive_profile.py
backend/app/services/registry_toolpack.py
packaging/toolpacks/python-registry-e649a288.lock.json
scripts/prepare_registry_toolpack.ps1
scripts/probe_registry_hive_runtime_portable.py
docs/design/62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md
```

首次GitHub source-only发布和最终clean portable都不得预置
`tools/python-registry-e649a288/`。用户或构建机必须从exact upstream commit的干净
checkout显式准备5-file Apache-2.0 source closure；脚本复核Git HEAD、per-file
size/SHA256、exact file set、no-reparse与same-parent staging/rename：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  dist\TraceUSB-portable\scripts\prepare_registry_toolpack.ps1 `
  -SourceRepository <clean-python-registry-checkout> `
  -TraceUsbHome dist\TraceUSB-portable

dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_registry_hive_runtime_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-REGISTRY-HIVE-PROBE `
  --os-hive C:\Users\Default\NTUSER.DAT
```

Dedicated Gate必须验证current exact 42 Tool boundary、OS-owned primary Hive binary-safe
Import、actual `python-registry` engine exactly once、root/found/missing/value/binary hash、
Registry-string IOC candidate、dirty/no-LOG truthfulness、`python -I -S`、Job Object、
timeout/memory/output、Evidence/Pack/helper前后完整性、completed replay、tamper/
wrong-source fail closed、no raw Hive/no raw binary/no host path/no secret/no fact，以及
scratch/owned Case cleanup。既有packaged Runtime probes、Agent Runtime、
IOC-to-Conclusion Golden、portable full smoke与strict manifest必须同步复验。

Pack missing是clean source-only portable的预期readiness状态，不得伪装为engine ready；
Pack prepared后必须显示fixed commit、5 files、106122 bytes、manifest digest、offline与
`transaction_log_recovery_included=false`。v1只读取primary Hive，不应用LOG1/LOG2。

Windows 11 source与embedded package已使用OS-owned `NTUSER.DAT`完成actual-engine Gate；
zh-CN/en-US在`1280×720`与`1440×900`的completed，以及missing、dirty、blocked、
failed和truncated-long Browser QA均无页面或Registry panel横向溢出，console
warning/error为0。最终clean source-only portable的Registry/TShark prepared Pack均缺席，
Registry readiness为sanitized `missing`且support files完整；portable full smoke、
exact41 Agent Runtime/IOC Golden和strict manifest=`5034 / 0 missing / 0 mismatch /
0 unexpected`通过。Windows 10 Guest、真实客户Hive、transaction-log recovery、
physical cross-host、code signing和public Windows binary继续显式pending。

## 5.11 YARA-X Scan portable Gate

Clean source-only portable tree必须包含：

```text
backend/app/services/yara_ruleset_pack.py
backend/app/services/yara_x_analysis.py
backend/app/services/yara_x_profile.py
backend/app/services/yara_x_toolpack.py
packaging/toolpacks/yara-x-v1.19.0.lock.json
scripts/build_yara_ruleset_pack.py
scripts/prepare_yara_x_toolpack.ps1
scripts/probe_yara_x_runtime_portable.py
docs/design/63_RUNTIME_YARA_X_SCAN_TOOL_V1.md
```

首次GitHub source-only发布和最终clean portable不得预置
`tools/yara-x-v1.19.0/`、`yr.exe`或第三方Ruleset Pack。用户或构建机必须用pinned
official Windows archive与exact source-commit LICENSE显式准备2-file Engine Pack；
脚本复核asset/license/binary size与SHA256、exact file closure、PE version、no-reparse、
NotSigned状态和same-parent staging/rename。offline preparation示例：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  dist\TraceUSB-portable\scripts\prepare_yara_x_toolpack.ps1 `
  -TraceUsbHome dist\TraceUSB-portable `
  -ArchivePath <yara-x-v1.19.0-x86_64-pc-windows-msvc.zip> `
  -LicensePath <exact-source-commit-LICENSE>

dist\TraceUSB-portable\runtime\python\python.exe -B `
  dist\TraceUSB-portable\scripts\probe_yara_x_runtime_portable.py `
  --home dist\TraceUSB-portable `
  --case-id CASE-<date>-YARA-X-PROBE `
  --prepare-archive <yara-x-v1.19.0-x86_64-pc-windows-msvc.zip> `
  --prepare-license <exact-source-commit-LICENSE>
```

Dedicated Gate必须先对clean package执行strict manifest verification，再显式prepare
Pack并验证current exact 42 Tool boundary、repository-owned Apache-2.0 synthetic
Ruleset Pack builder/import、actual-engine hit/no-hit、rule/meta/tag/string offset/length
anchor、fixed CLI、Job/timeout/memory/output、sample/ruleset/Engine/helper前后完整性、
completed replay不重跑engine、sample/ruleset tamper、wrong source、invalid Pack、
compiler failure、missing Pack blocked、no raw sample/rule/matched bytes/compiler stderr、
no host path/no secret/no fact，以及scratch/owned Case/prepared Pack cleanup。既有
packaged Runtime probes、Agent Runtime、IOC-to-Conclusion Golden、portable full
smoke与strict manifest必须同步复验。

Readiness在Pack缺失时必须返回sanitized `missing`和offline prepare guidance，不能把
source support files误写为engine ready；Pack prepared后只返回fixed version/commit、
manifest digest、file count/bytes、unsigned/public-binary/license-review/network与
analysis capability，不返回Pack绝对路径。YARA match/no-match、compiler success和
0 hit都不是malware verdict、主机感染、安全性或incident attribution。

Windows 10 Guest、真实客户样本/Ruleset、ruleset来源真实性/规则质量/license
compatibility、physical cross-host、code signing和public YARA-X binary继续显式
pending。

## 6. 盘符变化要求

移动硬盘可能从 `D:` 变为 `E:` 或其他盘符。

验收时必须确认：

* 启动器打印或记录的 `TRACEUSB_HOME` 是当前运行位置。
* Settings API 返回当前盘符下的 `traceusb_home_abs`。
* 命令输出和 Evidence 记录同时保存绝对路径与相对 `TRACEUSB_HOME` 的相对路径。
* 下次盘符变化时，可用相对路径重新计算当前绝对路径。

## 7. 安全与密钥边界

Initial Full-Access Prototype 阶段：

* 不限制 AI Direct Command。
* 不默认脱敏证据、命令输出或报告草稿。
* 不在打包阶段加入审批阻断。

但 API Key 仍然不能泄露：

* 发布包只复制 `config/local.env.example`。
* 不复制开发机上的 `config/local.env`。
* 不在 `README_PORTABLE.md`、manifest、日志或 UI 中显示 `MiniMax_API_KEY` 明文。
* `TRACEUSB_FAKE_MINIMAX_RESPONSES` 仅用于测试和 smoke，不写入发布配置示例，不作为真实运行默认行为。

PDF Final Report Export v1 使用 `reportlab>=5.0.0`，由 `packaging/requirements-runtime.txt` 安装到便携 Python runtime。便携 smoke 必须验证后端可以在 runtime 中生成 PDF artifact。

## 8. 本模块验收标准

1. 可以生成 `dist/TraceUSB-portable/`。
2. 发布目录包含后端、前端、launcher、samples、config 示例和运行目录。
3. PyInstaller 可生成 `TraceUSB.exe`。
4. `TraceUSB.exe` 或 launcher 可根据当前位置解析 `TRACEUSB_HOME`。
5. 后端可从便携目录启动并服务前端静态文件。
6. 内置样例可从便携目录导入并生成 Evidence、Task、Graph 和 Progress Note。
7. 包内不包含真实 MiniMax API Key。
8. 命令执行能力不被 packaging 阶段额外限制。
9. 便携 smoke 能执行一条 Command，并确认输出文件落在当前 `TRACEUSB_HOME/cases/` 下。
10. 便携 smoke 能导入真实 CSV Evidence，并确认 `ioc_summary` 与 raw preview 正常。
11. 便携 smoke 能通过 `/api/imports/upload` 上传单个文件并导入 raw Evidence，确认 `upload_import_status=200`、`upload_evidence_id_present=True`、`upload_sha256_len=64`、`upload_stored_rel_under_cases=True`、`upload_source_rel_under_imports=True`、`upload_ioc_summary_present=True`、`upload_raw_preview_present=True`、`upload_audit_present=True`。
12. 便携 smoke 能通过 `/api/imports/upload-bundle` 上传一个 ZIP Bundle，确认 `bundle_import_status=200`、`bundle_imported_count>=2`、`bundle_skipped_count>=1`、`bundle_manifest_exists=True`、`bundle_manifest_rel_under_imports=True`、`bundle_evidence_ids_present=True`、`bundle_evidence_under_case=True`、`bundle_audit_present=True`、`bundle_no_graph_task_side_effect=True`。
13. 便携 smoke 能在 Direct Command Loop 前生成 AI Recommendations，并确认 artifact path 位于 `cases/<case_id>/ai/recommendations/`。
14. 便携 smoke 能生成 deterministic Final Report Draft，并确认 artifact path 位于 `cases/<case_id>/reports/final-drafts/`。
15. 便携 smoke 能生成 DOCX Final Report artifact，并确认 `final_draft_docx_exists=True`、`final_draft_docx_has_required_ooxml=True`、`final_draft_docx_has_evidence_reference=True`。
16. 便携 smoke 能生成 PDF Final Report artifact，并确认 `final_draft_pdf_exists=True`、`final_draft_pdf_has_pdf_magic=True`、`final_draft_pdf_has_evidence_reference=True`。
17. 便携 smoke 能导出完整 Audit Log JSON / Markdown，并确认 artifact path 位于 `cases/<case_id>/exports/audit/`。
18. 便携 smoke 能导入 Windows Event Log JSON Evidence，生成 derived event artifact，并确认 Timeline 返回 event-level `windows_event` observation。
19. 便携 smoke 能执行 Vendor Field Mapping Profile v1、Built-in Generic Mapping Template v1、Case-Local Mapping Template v1 和 Rich Field Mapping Wizard v1，并确认 `mapping_schema_status=200`、`builtin_mapping_template_status=200`、`builtin_mapping_template_count>=3`、`builtin_mapping_template_has_firewall_generic=True`、`builtin_mapping_template_labeled_generic=True`、`builtin_mapping_template_verified_vendor_false=True`、`builtin_mapping_template_prefill_preview_status=200`、`mapping_preview_status=200`、`mapping_apply_status=200`、`mapping_template_save_status=200`、`mapping_template_list_has_saved=True`、`mapping_template_has_no_source_evidence=True`、`mapping_template_audit_present=True`、`mapping_normalized_has_source_lineage=True`、`nat_trace_on_mapped_log_matches_expected=True`、`mapping_wizard_transform_preview_status=200`、`mapping_wizard_regex_extract_works=True`、`mapping_wizard_split_part_works=True`、`mapping_wizard_merge_works=True`、`mapping_wizard_value_map_works=True`、`mapping_wizard_transforms_in_profile=True`、`mapping_wizard_transforms_in_audit=True`、`mapping_wizard_no_graph_task_command_side_effect=True`。
20. 便携 smoke 必须从 packaged `backend/` 加载 `InvestigationToolRegistry`，对 smoke Case 的 firewall/router NAT/DHCP Evidence 执行 `nat_trace_analyze`，并确认 `runtime_nat_trace_analyze_status=completed`、唯一 expected downstream host、projection 不含 `raw_rows` 且 SideEffects 全 false。该检查验证 packaged deterministic analyzer，不代表真实 SSD / cross-host。
21. 同一 packaged Registry 必须对显式 Windows netstat/process Evidence 执行 `triage_correlation_analyze`，确认查询 IOC 只作为hint、expected host/process connection存在、projection不含raw rows或Graph identity且SideEffects全false。该检查不把IOC恶意性、主机感染或完整事件归因写成confirmed fact。
22. 同一 packaged Registry 必须在smoke Case内运行时生成并导入synthetic
    classic PCAP `packet_capture` Evidence，再执行`pcap_analyze`。必须同时验证
    expected destination-IP/port hit与一个Coverage-limited no-hit，projection不含
    raw packet/payload、`no_match_is_not_historical_absence=true`且SideEffects
    全false。tracked tree不得包含`.pcap/.pcapng` fixture；该检查不代表真实客户
    capture或真实SSD/cross-host验证。
 23. 同一 packaged Registry 必须对smoke Case中显式synthetic `web_log|auth_log`
    Evidence执行`web_log_analyze`，显式提供`assume_year`，验证suspicious URI、
    auth failure burst、Web/Auth candidate correlation与Evidence line anchors。
    Projection不得包含raw event/line/URI/username/path，SideEffects必须全false；
    该结果不自动成为confirmed attack path。
24. 同一 packaged Registry 必须对smoke Case中显式synthetic
    `linux_processes|linux_network|linux_cron|linux_systemd|auth_log` Evidence执行
    `linux_triage_analyze`，显式提供`assume_year`，验证process、network、
    persistence、auth burst、hypothesis与Evidence line anchors。Projection不得
    包含raw observation/command/username/path，SideEffects必须全false；该结果
    不自动成为confirmed compromise，也不代表SSH/live collector。
25. 同一packaged Registry必须对smoke Case中显式synthetic
    `windows_services|windows_startup_commands|windows_run_keys|windows_scheduled_tasks`
    Evidence执行`persistence_analyze`，验证canonical IPv4/process hint exact
    observation、heuristic hypothesis、Evidence record anchors、no raw
    record/command/user/path、no Graph authority、no Command output consumption与
    SideEffects全false。该结果不证明persistence entry恶意或incident attribution。
26. 同一packaged Registry必须对smoke Case中显式synthetic Windows Event JSON
    Evidence执行`windows_event_analyze`，验证4625/4688 exact query、
    authentication failure/process creation candidate category、Evidence record
    anchors、no raw Message/RecordId/identity/IP/path/command、native EVTX不消费、
    derived artifact不作为authority与SideEffects全false。该结果不证明攻击、
    主机失陷或incident attribution，也不代表native EVTX已由Runtime转换。
27. Windows Case Archive restore对已通过manifest/zip-slip containment校验的深层member使用extended-length filesystem path执行extract、verify与cleanup；这只解决合法长路径I/O，不得把`\\?\`用于绕过relative-path、archive prefix或restore-root containment校验。Portable full smoke应至少用一个较长合法Case ID覆盖Runtime rollout member restore。
28. Windows packaged embedded Python必须运行
    `scripts/probe_windows_evtx_runtime_portable.py`，通过durable MCP
    `windows_evtx_parse`验证真实fixed converter、两个portable artifacts、两个
    existing Audits、Timeline projection、completed replay、Evidence Gate、
    no-raw/secret与cleanup。该probe不替代真实SSD/cross-host。
20. Windows 便携 smoke 能导入 native `.evtx` Evidence，调用 `parse-evtx` 生成 converted JSON 和 parsed event artifact，并确认 `evtx_conversion_status=converted`、`evtx_converted_artifact_exists=True`、`evtx_parse_artifact_exists=True`、`evtx_event_has_evidence_id=True`。
21. `-RequireAgentRuntime` 能验证 versioned sidecar、pinned source commit、component provenance、LICENSE/NOTICE 和静态 package hygiene，任一不一致 fail closed。
22. Release staging 只从静态 allowlist 重建，mutable roots 只有 `.keep`，不包含 Case、日志、session/cache、credential/token、`auth.json`、`local.env`、Codex state 或 reparse point。
23. `scripts/smoke_agent_runtime.ps1` 必须真正启动打包后的 `TraceUSB.exe` 与 sidecar；清除宿主 `TRACEUSB_AGENT_BACKEND` 后，还必须从 packaged launcher 的 HTTP API 验证默认 Runtime 202→polling→terminal、Command exactly-once、terminal Artifact SHA256 与只读 health `switch_safe=true`，并让全部 required marker、完整进程观测和进程树清理通过。
24. Agent runtime release evidence 必须记录包体积、launcher cold start 和 peak working set 的 baseline/current/delta；Task 8 才能基于该证据作 Go/No-Go，不得把 Task 7 package pass 直接写成生产迁移完成。
