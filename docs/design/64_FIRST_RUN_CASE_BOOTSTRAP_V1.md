# First-Run Case Bootstrap & Authorization Scope v1

## 1. 目的

本切片落实已确认的首次启动主路径：

```text
环境检查
→ 继续案件 / 创建案件 / 演示案件
→ 确认授权范围
→ 输入调查目标并添加 Evidence
→ 进入 AI Investigation Console
```

它解决 fresh `TRACEUSB_HOME` 只能载入合成场景或恢复归档、不能直接创建真实案件，
以及既有案件进入 AI Console 前没有明确授权范围与调查目标检查点的问题。

本切片是 operator-facing Case bootstrap，不新增 Runtime Tool，不改变 exact 42-tool
Registry，不调用 MiniMax，不执行 Command，也不把授权声明或调查目标升级为 Evidence、
Claim、Graph、Task 或 confirmed fact。

## 2. 不变量

1. Case 仍固定在当前 `TRACEUSB_HOME/cases/<case_id>`；不实现 external
   `cases_root`、外部工作区挂载或运行时 `TRACEUSB_HOME` 切换。
2. 内部 `create_case_workspace()` 的既有幂等语义保持不变，供 fixture、scenario、
   restore 和内部工作流复用。
3. 面向操作员的 `POST /api/cases` 改为严格 create-only：现有目录、数据库或可读
   Case 一律 `409`，不静默覆盖、改名或更新。
4. 当前部署的 Action Policy 由服务端读取并快照到 bootstrap Audit。UI 不允许模型或
   浏览器伪造 policy profile，也不在本切片实现三档权限切换。
5. `prototype_full_access` 仍是开发期默认；授权确认不会增加新的 Command 白名单、
   审批 Gate、默认脱敏或云端发送限制。
6. 授权声明、目标范围和调查目标是 workflow / operator declaration，不是案件事实。
7. 所有创建与 bootstrap 写动作必须留下 durable Audit；读取 bootstrap 不得写
   Case DB、目录或 audit。
8. API、UI、日志和错误不得显示 `MiniMax_API_KEY` 或其他系统 secret。

## 3. 严格 Case 创建

### 3.1 API

```text
POST /api/cases
```

请求保持兼容：

```json
{
  "case_id": "CASE-20260729-001",
  "name": "异常外联调查",
  "customer_name": "客户名称"
}
```

约束：

* `case_id` 去除首尾空白后必须符合既有 `CASE-YYYYMMDD[-suffix]` 规则，总长不超过
  96 字符；
* `name` 为 1–160 个字符；
* `customer_name` 可为空，最多 160 个字符；
* 文本统一为 Unicode NFC；单行字段拒绝换行、C0/C1 control、format control、
  surrogate 和 NUL；
* Case root 通过 exclusive create 占位；任何既有 filesystem entry 返回 `409`；
* 创建失败时只清理本次调用独占创建且仍位于 canonical
  `TRACEUSB_HOME/cases/<case_id>` 的新目录；
* 成功响应继续返回 `case_dir_abs` 与 `case_dir_rel`，并包含
  `created=true`；HTTP 保持 `200` 以兼容既有调用方；
* 内部 `create_case_workspace()` 不改变，只有 operator HTTP path 使用严格 wrapper。

### 3.2 错误

* 非法输入：`400`；
* Case / 路径已存在：`409`；
* 创建或失败清理无法确定最终状态：sanitized `500`，不得回显原始异常或 secret。

## 4. Case Bootstrap Authority

### 4.1 读取

```text
GET /api/cases/{case_id}/bootstrap
```

不存在有效 bootstrap Audit 时返回：

```json
{
  "schema_version": "traceusb.case_bootstrap.v1",
  "case_id": "CASE-...",
  "status": "pending",
  "completed": false,
  "bootstrap": null,
  "side_effects": {
    "writes_case_db": false,
    "writes_audit_log": false,
    "calls_llm": false,
    "executes_command": false,
    "creates_evidence": false,
    "creates_confirmed_fact": false
  }
}
```

读取必须使用 existing Case read authority；missing / incomplete Case 返回 `404`，
非法 Case ID 返回 `400`。读取不修复、不初始化、不迁移、不写 audit。

### 4.2 完成或更新

```text
POST /api/cases/{case_id}/bootstrap
```

请求：

```json
{
  "operator_label": "现场应急人员",
  "authorization_basis": "客户授权工单 IR-2026-001",
  "authorized_target_scope": "192.168.10.0/24；WIN-IR-01",
  "investigation_objective": "确认异常外联源主机并形成证据约束结论",
  "authorization_confirmed": true
}
```

服务端要求：

* 四个文本字段去除首尾空白、Unicode NFC；
* `operator_label` 1–120 字符，单行；
* `authorization_basis` 1–1000 字符；
* `authorized_target_scope` 1–4000 字符；
* `investigation_objective` 1–4000 字符；
* 多行字段只允许 LF / TAB 作为控制字符，拒绝其他 control / format /
  surrogate；
* `authorization_confirmed` 必须严格为 `true`；
* 服务端写入 `action_policy_profile`、UTC 时间、canonical payload digest、
  `bootstrap_id` 和 `case.bootstrap.completed` Audit；
* DB Audit 是 durable authority，`audit.log` 是可修复 mirror；
* 相同 canonical payload 的 exact retry 返回原 bootstrap，`replayed=true`，
  不重复写 Audit；
* 不同 payload 表示新的 operator declaration，追加新 Audit；GET 返回最新记录；
* Audit mirror 失败时返回 typed sanitized `500`，明确
  `bootstrap_committed=true` 与 `retry_requires_exact_payload=true`；相同 payload
  重试只修复 mirror。

响应中的 `side_effects` 必须明确：只写 Case DB / audit mirror；不调用 LLM、不执行
Command、不创建 Evidence / Claim / Graph / Task / confirmed fact。

## 5. Frontend 工作流

### 5.1 CaseContext

`CaseContext` 在 Settings 恢复 Active Case 后读取该 Case 的 bootstrap authority。
App 只有在以下条件同时满足时才挂载完整 case-bound workspace：

* Active Case 可用；
* bootstrap `status=completed`；
* bootstrap Case ID 与 Active Case 一致。

读取失败显示可重试错误，不用浏览器状态伪造 completed。

### 5.2 First-Run Experience

First-Run 页面提供：

1. **Environment Check**：只读展示 Runtime、Package Manifest、管理员权限、
   MiniMax configured bool-only 和服务端 Action Policy；warning 不阻断离线能力。
2. **Continue Case**：选择 `available_cases`，通过既有
   `PUT /api/settings/active-case` 持久化。
3. **Create Case**：调用严格 `POST /api/cases`，成功后立即调用
   `PUT /api/settings/active-case`；409 不自动改名。
4. **Demo Case**：跳转既有 repository-owned Scenario Import。
5. **Restore**：跳转既有 Settings Case Archive / Investigation Handoff restore。
6. **Authorization & Objective**：提交 bootstrap request；明确当前 policy profile、
   target scope 和 operator declaration 的非 Evidence 语义。
7. **Evidence Intake**：Active Case 已建立但 bootstrap 尚未完成时允许挂载既有
   `LogImport`，不复制第二套导入器。
8. **Enter Console**：成功完成 bootstrap 后，把调查目标一次性预填到 Console
   composer；不自动发送、不自动调用 MiniMax。

### 5.3 双语与视觉

* 所有新增文案同时进入 typed `zh-CN` / `en-US` catalog，默认中文；
* 使用现有深色安全工作台外壳、高对比内容面与克制状态色；
* 覆盖 loading、readiness warning/error、empty cases、create conflict、
  bootstrap validation、success 和 retry；
* 中文 `1280×720`、英文 `1440×900` 进行真实浏览器检查，页面不得横向溢出，
  Browser console 不得出现 warning / error。

### 5.4 调查目标恢复

* `investigation_objective` 继续以 Case bootstrap durable authority 为真源；前端内存中的
  `pendingInvestigationObjective` 只负责首次提交后的即时交接。
* AI Console 在 Case 刷新/重开后等待 Run History 完成：仅当没有 active Run 或可用
  terminal Run、composer 仍为空且用户没有开始输入时，才把 bootstrap objective 预填到 composer。
* 已有 active Run、可用 terminal Run、用户输入或已消费过的同一 Case objective 都不得被覆盖；预填永远不
  自动发送、不调用 MiniMax、不创建 Run/Task/Evidence/Claim。
* Case 切换必须清除前一 Case 的预填标记，bootstrap authority 不匹配或读取失败时保持
  fail closed。

## 6. 验证 Gate

1. Backend：
   * strict create success、Unicode、length/control rejection；
   * existing readable/incomplete/file/alias target `409` 或 safe rejection；
   * failed create cleanup；
   * bootstrap pending/read-only；
   * completed/replay/update/current-policy snapshot；
   * missing/cross-Case/control/false confirmation；
   * audit mirror failure exact repair；
   * secret non-disclosure。
2. Frontend：
   * typed API；
   * CaseContext bootstrap race / Case switch fail-closed；
   * continue/create/demo/restore；
   * authorization/objective/Evidence/Console path；
   * bootstrap objective recovery respects Run History and does not overwrite user input；
   * no CJK literal outside catalog。
3. Release：
   * UI-state、production build、500,000-byte bundle Gate；
   * backend full regression；
   * source/package portable smoke覆盖create-only与bootstrap markers；
   * docs governance、manifest、secret/hygiene；
   * 双语真实 Browser QA。

## 7. 非目标

* 三档权限切换的完整状态机或 release 默认值；
* RBAC、认证操作者、电子签名、客户身份验证；
* external `cases_root`、案件加密保险库；
* 自动上传 Evidence、自动发送 bootstrap objective；
* 新 Runtime Tool、LLM planner 改造或高风险 Command Gate 改造；
* 宣称真实客户授权、Windows 10、physical cross-host、code signing 或 public
  binary 已验证。


## 8. 实现与验证证据

2026-08-01 本切片已完成 source/package/portable synthetic Gate：

* Backend focused `test_case_bootstrap.py` + runtime settings：`23 passed / 1 existing warning`；backend full：`2175 passed / 3 skipped / 1 existing warning`。
* Frontend UI-state：`141 passed`；TypeScript/Vite production build与500,000-byte bundle Gate通过。
* clean embedded portable smoke通过；strict package manifest=`5046 files / 0 missing / 0 mismatch / 0 unexpected`；复验后无QA Case、runtime settings、`.pyc`/`__pycache__`、forbidden artifact或8765/8766 listener。
* 双语 Browser QA覆盖`zh-CN`/`en-US`、`1280×720`/`1440×900`、Create、duplicate `409`、bootstrap、Evidence入口、Console objective prefill与已完成案件刷新恢复；无横向溢出，Browser console warning/error=`0/0`。
* Browser QA发现并修复了bootstrap完成后重复同值`setCaseId`清空bootstrap状态导致AI Console永久Skeleton的缺陷；`CaseContext`现通过`caseIdRef`保持同值幂等并隔离stale bootstrap/settings请求。AI Console还会在History无active/terminal Run且composer为空时从durable bootstrap恢复objective，遇到History错误或用户输入则fail closed。

上述结果只证明本机 source/package/portable synthetic 行为；不代表真实客户授权、真实证据、physical cross-host、code signing、public Windows binary或live MiniMax验证。
