# 03_STORAGE_AND_CASE_WORKSPACE.md：U盘目录结构、案件工作区与证据仓库

## 1. 介质目录结构

TraceUSB 根目录建议如下：

* launcher/
* app/
* tools/
* playbooks/
* rules/
* models/
* cases/
* exports/
* quarantine/
* audit/
* config/
* manifests/

## 2. 各目录职责

### launcher/

保存启动器。
负责启动 UI、检查环境、校验工具完整性、选择案件。

### app/

保存主程序。
包括后端服务、前端界面、本地 API、任务调度、AI 调度、日志解析等。

### tools/

保存第三方或内置工具。
例如系统信息采集工具、EVTX 解析工具、哈希工具、日志转换工具。

要求：

* 每个工具必须有版本记录
* 每个工具必须有 hash manifest
* 启动时必须校验工具是否被篡改

### playbooks/

保存 Playbook 动作模板。
Initial Full-Access Prototype 阶段，Playbook 是推荐路径，不是 AI 命令执行的硬限制。

### rules/

保存检测规则、字段映射规则、IOC 规则、调查问题模板。

### models/

保存可选本地模型或 embedding 模型。
如果 MVP 不实现本地大模型，也要保留目录结构。

### cases/

保存所有案件工作区。

### exports/

保存导出的报告、证据包、阶段性汇报。

### quarantine/

保存可疑样本隔离区。
默认 AI 不自动读取该目录内容，防止误处理恶意文件。

### audit/

保存全局审计日志。

### config/

保存系统配置、模型配置、隐私策略、授权策略。

### manifests/

保存工具区完整性校验清单。

## 3. 单个案件目录结构

每个案件目录建议如下：

* case.json
* case.db
* evidence/
* raw/
* parsed/
* timeline/
* graph/
* tasks/
* ai_notes/
* reports/
* exports/
* questions/
* imports/
* manifests/
* audit.log

## 4. 证据命名规则

每个证据必须有唯一 Evidence ID。

格式建议：

EV-案件日期-序号

例如：

EV-20260624-0001

每个任务必须有唯一 Task ID。

格式建议：

TASK-案件日期-序号

每个资产必须有唯一 Asset ID。

格式建议：

ASSET-类型-序号

## 5. 证据元数据字段

每份证据必须记录：

* evidence_id
* case_id
* source_type
* source_host
* source_device
* source_path
* source_abs_path
* collected_by
* collected_at
* imported_at
* original_filename
* stored_abs_path
* stored_rel_path
* sha256
* size
* parser_status
* related_task_id
* related_asset_id
* sensitivity_level
* notes

## 5.1 路径记录规则

TraceUSB 在移动硬盘中运行，盘符可能随主机变化。

系统必须在启动时识别当前 `TRACEUSB_HOME`，并在证据、命令输出、报告和审计日志中同时记录：

* 当前运行时绝对路径：例如 `E:\TraceUSB\cases\CASE-20260624\evidence\raw\EV-0001.log`
* 相对 `TRACEUSB_HOME` 的路径：例如 `cases\CASE-20260624\evidence\raw\EV-0001.log`

绝对路径用于当前运行时 UI 打开文件和审计展示；相对路径用于下次盘符变化后的案件恢复。

AI Direct Command 输出统一保存到当前案件目录下：

* `evidence\commands\`

每条命令输出至少包含：

* stdout 绝对路径
* stdout 相对路径
* stderr 绝对路径
* stderr 相对路径
* 关联 evidence 绝对路径
* 关联 evidence 相对路径

## 6. 案件恢复要求

系统每次退出或完成关键任务后，应生成案件状态快照。

快照包括：

* 当前图谱节点
* 当前任务状态
* 当前证据列表
* 当前阻塞节点
* 当前待询问问题
* 当前 AI 摘要
* 当前报告草稿版本

## 6.1 P1 实现补充：Case Evidence Bundle Export

P1 提供案件级证据包导出目录：

* `cases/<case_id>/exports/bundles/<bundle_id>/`

每个 bundle 至少包含：

* `manifest.json`
* `manifest.md`
* `case-evidence-bundle.zip`
* `artifacts/` 下复制的 report、audit export、derived analysis、AI context、request pack 和 blocker recovery artifacts。

Raw Evidence 与 Command stdout / stderr 默认不复制进 ZIP，只在 manifest 中以 `manifest_only` 记录 Evidence ID、source_type、相对路径、当前绝对路径、size 和 SHA256，避免大体积原始证据把交付包撑爆。

Bundle manifest 和 ZIP 路径必须同时返回当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。

## 6.2 Codex Runtime Case Evidence Bundle snapshot

正式 Codex-derived Runtime 通过 model-visible `case_evidence_bundle_generate` 复用同一 exporter。Tool 输入是 strict empty object；Case、Run、输出目录和资源边界均由服务端绑定，模型不能提供路径、bundle ID、include policy 或 Raw Evidence copy 开关。

每个新的 durable ToolCall 创建一个新的追加式 bundle snapshot；completed exact replay 返回原 bundle ID、ArtifactRefs 和 Audit ref，不创建第二个目录，也不覆盖或删除既有 snapshot。成功结果只暴露 manifest JSON、manifest Markdown、ZIP 三个 case-local ArtifactRefs；Raw Evidence bytes 仍不复制。

Runtime adapter 在任何 bundle directory、copy、manifest、ZIP 或 Audit 写入前执行 `48 MiB copied bytes / 1000 items / 8 MiB manifest text` 上限。确定性 resource/hygiene rejection 为无副作用 `FAILED`；写入后结果无法确认时为 `outcome_unknown`，不得自动重试。

## 6.3 Case Evidence Bundle History Inspector v1

系统以 `cases/<case_id>/exports/bundles/` 的 direct-child snapshot 目录作为历史发现边界。History list 只返回相对 `TRACEUSB_HOME` 的 portable paths、Audit authority metadata、counts、status 和 warnings；不返回 absolute host path、manifest items 或 Raw Evidence 内容。

每个 snapshot 的状态为 `ready / incomplete / invalid_manifest / unverified_audit / integrity_metadata_mismatch / invalid_path`。单个旧 snapshot 缺失或损坏时必须 per-item degradation，不能让整个历史列表失败。Manifest JSON 最大读取 `8 MiB`，未知目录只计入 `skipped_entry_count`。

正式下载只允许 `manifest_json / manifest_md / zip`。服务端必须绑定 current Case、bundle direct child 和固定 artifact filename，要求恰好一个 `export.bundle.saved` Audit authority，并在返回文件前重新计算当前 bytes 的 SHA256。路径遍历、cross-Case Audit path、symlink、junction 或 reparse alias 均 fail closed。

History list / download 完全只读，不创建、删除、覆盖、修复或重打包 snapshot，不写 Audit / Graph / Task / Evidence / Command / confirmed fact，也不新增 Runtime model-visible Tool；该 inspector 切片完成时 Runtime 保持 exact 18 tools，后续七个typed analyzer将边界增至exact 25，Customer-authorized MiniMax Evidence Egress增加`evidence_excerpt_share`形成exact 26，Runtime Final Report Export增加`final_report_export`形成exact 27，Runtime Evidence Timeline Read增加`timeline_read`形成exact 28，Runtime Evidence Traceability Read增加`traceability_read`形成exact 29，Runtime Native EVTX Parse增加`windows_evtx_parse`形成exact 30，Runtime Customer Request Pack Generate形成exact 31，Runtime IOC Candidate Promotion再形成当前正式exact 32 tools，10-step budget始终不变。

`timeline_read`不新增Timeline文件、表或物化索引。它复用existing
`build_case_timeline()`，只在1–20个通过current-Case integrity Gate的Evidence
scope内做source/time/order/limit投影；返回portable relative path而不返回absolute
path或Raw Evidence bytes。该read handler不写Case workspace、领域case.db记录或
Audit；Runtime仍按既有contract持久化durable ToolCall envelope。

## 7. 本模块验收标准

1. 新建案件后自动生成标准目录结构。
2. 导入任意文件后生成 evidence_id 和 SHA256。
3. 删除或移动原始导入文件后，系统仍能追踪证据记录。
4. 案件关闭后再次打开，任务状态、证据、图谱、AI 摘要必须恢复。
5. 工具区文件被修改后，启动器必须提示完整性校验失败。
6. 所有证据文件必须能从报告中的证据 ID 反查到原始路径和哈希。
7. 移动硬盘盘符变化后，系统仍能通过相对路径恢复证据文件位置。

---
