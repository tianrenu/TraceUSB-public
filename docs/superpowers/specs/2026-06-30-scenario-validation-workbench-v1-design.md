# Scenario Validation Workbench v1 Design

## 1. 背景

TraceUSB P0 已完成 release-candidate，P1 已完成导入与字段映射链路的增量 checkpoint。用户提出过一个核心产品疑虑：真实溯源环境经常包含多个路由器、多子网、多主机、防火墙和 NAT 链路，而当前开发/演示环境只有一台笔记本。

仓库已经有解决该问题的底座：

* `scripts/gen_scenario.py`：从 `topology.json` deterministic 生成 synthetic Evidence scenario。
* `samples/scenarios/multi-hop-trace-002/`：复杂网络歧义场景，包含 `topology.json` 和 `golden_assertions.json`。
* `scripts/verify_scenario.py`：CLI verifier，加载 scenario、执行 NAT Trace preview/commit，并验证 golden assertions。
* `frontend/src/pages/ScenarioImport.tsx`：可以列出和加载内置 Scenario。

当前缺口是：trace-002 的验证语义仍埋在 CLI 里，UI 只能“导入样例”，不能清楚展示 `ambiguous_downstream_hosts` blocker 是正确结果，也不能让操作员/开发者从产品界面运行 golden verification。

本切片把 trace-002 的 complex synthetic scenario validation 做成一等 P1 能力。

## 2. Claude 外部审查摘要

Claude Code 外部审查建议选择 `Scenario Validation Workbench v1` 作为 P1 delta checkpoint 后的下一切片，优先级高于继续做 import polish。

关键建议：

1. 该切片直接回应“一台笔记本难以模拟复杂网络”的战略风险。
2. 不扩展新的 generator DSL，不新增 topology variant；先把既有 trace-002 变得可见、可运行、可解释。
3. 不从 API shell out `scripts/verify_scenario.py`；应把 verifier 核心逻辑重构为 backend service，API 与 CLI 共用。
4. verifier 会运行 NAT Trace commit，因此必须在隔离 verification case 内执行，不污染当前 Active Case。
5. UI 必须明确标注：trace-002 的 `ambiguous -> blocker / waiting_customer` 是 PASS，不是失败。

Codex 综合判断：采纳以上核心建议，但把 v1 scope 收敛为 read-only scenario detail + explicit verify + Scenario Import UI 展示，不做 scenario 编辑器、批量 verify、真实网络仿真或 generator 扩展。

## 3. 目标

1. Scenario 列表和详情可以显示每个内置 scenario 是否包含 `topology.json`、`golden_assertions.json` 和文件清单。
2. 后端提供只读 scenario detail endpoint，不写 Evidence、Graph、Task、Command、Audit 或文件。
3. 后端提供 explicit verify endpoint，在隔离 verification case 内运行真实 scenario load + NAT Trace preview/commit + golden assertions。
4. CLI `scripts/verify_scenario.py` 改为复用同一个 backend verify service，保持现有 key/value 输出兼容。
5. Scenario Import UI 展示 topology/golden 状态、trace-002 expected semantics、verify 按钮和 verify result。
6. Verify 默认不污染当前 Active Case；默认清理 verification case，需要排查时可通过 `keep_case=true` 保留。
7. Portable smoke 覆盖 scenario detail 和 trace-002 verify 关键 evidence keys。

## 4. 非目标

本切片不做：

* 新的 scenario generator DSL。
* 新 topology variant 或 trace-003。
* Scenario 编辑/创建 UI。
* 真实防火墙、路由器、VM、GNS3/EVE-NG 集成。
* 自动后台 verify。
* LLM / MiniMax 调用。
* 将 verify 作为 AI Direct Command 或通用 shell runner。
* 改变 NAT Trace 的 confirmed fact gating 规则。
* 默认脱敏、命令审批、危险命令拦截或安全减法。

## 5. 后端设计

### 5.1 Scenario Detail Endpoint

新增：

`GET /api/imports/scenarios/{scenario_id}`

返回：

```json
{
  "id": "multi-hop-trace-002",
  "path": "D:/Projects/TraceUSB/samples/scenarios/multi-hop-trace-002",
  "file_count": 16,
  "description": "This synthetic scenario intentionally creates ambiguous NAT Trace results.",
  "has_topology": true,
  "has_golden_assertions": true,
  "topology_rel_path": "samples/scenarios/multi-hop-trace-002/topology.json",
  "golden_rel_path": "samples/scenarios/multi-hop-trace-002/golden_assertions.json",
  "files": [
    {
      "name": "01_bulletin.txt",
      "rel_path": "samples/scenarios/multi-hop-trace-002/01_bulletin.txt",
      "size": 279,
      "sha256": "64 hex"
    }
  ],
  "golden_summary": {
    "scenario_id": "multi-hop-trace-002",
    "expected_result": "ambiguous_blocker",
    "nat_preview_expected_match_count": 2,
    "nat_preview_required_blockers": ["ambiguous_downstream_hosts"],
    "nat_commit_expected_committed": false,
    "nat_commit_expected_blocker_committed": true,
    "required_task_status": "waiting_customer",
    "negative_assertions": {
      "no_confirmed_downstream_host_when_ambiguous": true
    }
  },
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

错误：

* Scenario 不存在：404。
* `golden_assertions.json` 缺失或格式错误：detail endpoint 仍返回 200，但 `has_golden_assertions=false` 或 `warnings` 描述解析问题。

### 5.2 Scenario Verify Service

新增：

`backend/app/services/scenario_verify.py`

核心接口：

```python
@dataclass(frozen=True)
class ScenarioVerifyOptions:
    scenario_id: str
    case_id: str | None = None
    keep_case: bool = False

def verify_scenario(runtime: RuntimePaths, scenario_dir: Path, options: ScenarioVerifyOptions) -> dict:
    ...
```

职责：

1. 读取 `golden_assertions.json`。
2. 生成或校验 verification `case_id`：
   * 如果请求提供 `case_id`，必须匹配 `CASE-YYYYMMDD-<suffix>`。
   * 如果未提供，生成 `CASE-<today>-VERIFY-<scenario-id>-<short suffix>`。
3. 使用 `load_builtin_scenario(...)` 真实导入 scenario 到 verification case。
4. 使用 `run_nat_trace(..., commit=False)` 执行 preview。
5. 使用 `run_nat_trace(..., commit=True)` 执行 commit。
6. 读取 verification case 的 graph / tasks。
7. 与 golden assertions 对比。
8. 写入 `scenario.verified` audit 到 verification case。
9. 根据 `keep_case` 决定是否删除 verification case 目录。
10. 返回结构化结果和稳定 key/value evidence lines。

返回字段：

```json
{
  "scenario_id": "multi-hop-trace-002",
  "case_id": "CASE-20260630-VERIFY-multi-hop-trace-002-a1b2c3",
  "status": "passed",
  "cleanup_completed": true,
  "verification_case_retained": false,
  "loaded_evidence_count": 13,
  "evidence_source_type_count": 7,
  "nat_preview_match_count": 2,
  "nat_preview_blockers": ["ambiguous_downstream_hosts"],
  "nat_commit_committed": false,
  "nat_commit_blocker_committed": true,
  "required_task_status_present": true,
  "no_confirmed_downstream_host_edge": true,
  "assertions": [
    {"name": "nat_preview_match_count", "passed": true, "expected": 2, "actual": 2}
  ],
  "evidence_lines": [
    "scenario_id=multi-hop-trace-002",
    "verify_status=passed",
    "nat_preview_match_count=2"
  ],
  "side_effects": {
    "writes_verification_case": true,
    "writes_active_case": false,
    "writes_audit": true,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

如果 assertion 失败，service 返回 `status="failed"` 并包含失败 assertions；API 返回 200，因为 verify failure 是业务结果，不是 HTTP 500。只有 scenario 缺失、golden 缺失、case_id 非法等请求错误返回 4xx。

### 5.3 Verify Endpoint

新增：

`POST /api/imports/scenarios/{scenario_id}/verify`

请求：

```json
{
  "case_id": "CASE-20260630-VERIFY-trace002-manual",
  "keep_case": false
}
```

`case_id` 可选。`keep_case` 默认 false。

边界：

* 必须显式点击或显式 API 调用才运行。
* 不读取或修改 runtime `active_case_id`。
* 不在用户当前 Active Case 中执行 NAT commit。
* 不 shell out 到 PowerShell / Python / CMD。
* 不调用 MiniMax。

### 5.4 CLI Wrapper

保留 `scripts/verify_scenario.py` 的现有 CLI：

```powershell
python scripts\verify_scenario.py --scenario-id multi-hop-trace-002 --case-id CASE-20260628-trace002-test --home <tmp>
```

但内部改为：

1. 设置 `TRACEUSB_HOME`（如果传了 `--home`）。
2. resolve scenario dir。
3. 调用 `verify_scenario(..., keep_case=True)`，保持现有测试可以检查 case side effects。
4. 打印 `evidence_lines`，并额外打印 `verify_status=passed/failed`。
5. `status=failed` 或 exception 时 exit code 为非 0。

## 6. 前端设计

修改 `frontend/src/pages/ScenarioImport.tsx` 和 `frontend/src/api/client.ts`。

### 6.1 API Client

新增类型和函数：

* `ScenarioFileEntry`
* `ScenarioGoldenSummary`
* `ScenarioSideEffects`
* `ScenarioDetailResponse`
* `ScenarioVerifyRequest`
* `ScenarioVerifyAssertion`
* `ScenarioVerifyResponse`
* `getScenarioDetail(scenarioId)`
* `verifyScenario(scenarioId, request)`

### 6.2 Scenario Import UI

在左侧 scenario list / 右侧结果区增加：

* 选择 scenario 时自动加载 detail。
* 显示：
  * `topology.json` presence。
  * `golden_assertions.json` presence。
  * file_count / selected file inventory。
  * Expected semantics。
* 对 `multi-hop-trace-002` 或任何带 golden 的 scenario，展示：
  * `Golden Verification`
  * `ambiguous_downstream_hosts = PASS`
  * `不会写入当前 Active Case`
  * `默认创建临时 Verification Case 并清理`
* 显式按钮：`运行 Golden Verify`
* Verify result 展示：
  * status tag。
  * verification case id。
  * cleanup status。
  * NAT preview match count。
  * blocker committed。
  * no confirmed downstream edge。
  * evidence lines。

UI 文案使用中文 UI + English security terms。

## 7. Side Effects 与隔离策略

Scenario Detail 是只读，无副作用。

Scenario Verify 是有副作用的真实路径验证，因为它会运行 NAT Trace commit。v1 允许这些副作用，但必须满足：

1. 副作用只发生在 verification case。
2. verification case 不等于当前 Active Case，除非调用者显式传入对应 case_id；UI 不提供这种用法。
3. `side_effects.writes_active_case=false` 必须在 response 中明确返回。
4. `scenario.verified` audit 写入 verification case。
5. 默认 `keep_case=false` 时，verification case 在返回前删除，并返回 `cleanup_completed=true`。
6. `keep_case=true` 时，保留 verification case 供人工排查，并返回 `verification_case_retained=true`。

## 8. 测试策略

### 8.1 Backend

新增或扩展：

* `backend/tests/test_api_scenario_import.py`
* `backend/tests/test_scenario_verifier.py`

覆盖：

1. `GET /api/imports/scenarios/{scenario_id}` 返回 topology/golden/file inventory。
2. Detail endpoint 对缺失 scenario 返回 404。
3. Detail endpoint 为 trace-002 返回 `expected_result=ambiguous_blocker`。
4. `verify_scenario` service 对 trace-002 返回 `status=passed`。
5. trace-002 verify 返回 `nat_preview_match_count=2`、`nat_commit_committed=False`、`nat_commit_blocker_committed=True`、`no_confirmed_downstream_host_edge=True`。
6. Verify 默认清理 verification case。
7. `keep_case=true` 时保留 verification case，并能看到 `scenario.verified` audit。
8. Verify 不修改已有 active/demo case。
9. CLI `scripts/verify_scenario.py` 仍输出旧 key/value 行并 exit 0。

### 8.2 Frontend

扩展 `frontend/src/pages/__tests__/ui-state.test.mjs`：

1. API client exposes scenario detail / verify contract。
2. ScenarioImport 调用 `getScenarioDetail` 和 `verifyScenario`。
3. UI 渲染 `Golden Verification`、`ambiguous_downstream_hosts = PASS`。
4. UI 文案说明不写当前 Active Case / verification case 隔离。
5. Verify result 渲染 evidence lines。

### 8.3 Portable Smoke

扩展 `scripts/smoke_portable.py`：

新增 smoke keys：

```text
scenario_detail_status=200
scenario_detail_has_topology=True
scenario_detail_has_golden=True
scenario_detail_expected_ambiguous_blocker=True
scenario_verify_status=200
scenario_verify_result=passed
scenario_verify_match_count=2
scenario_verify_blocker_committed=True
scenario_verify_no_confirmed_edge=True
scenario_verify_cleanup_completed=True
scenario_verify_no_active_case_pollution=True
```

## 9. 文档更新

更新：

* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

记录：

* Scenario Validation Workbench v1 是 P1 能力。
* trace-002 的 ambiguity blocker 是 passing result。
* Verify 走真实 scenario/NAT pipeline，不走 shell 命令。
* Verify 默认使用隔离 verification case，不污染 Active Case。
* Verify 不调用 MiniMax，不执行主机命令。

## 10. Acceptance Criteria

本切片完成条件：

1. Scenario detail API 可读取 topology/golden/file inventory。
2. Scenario verify service/API 可验证 trace-002 golden assertions。
3. Verify 逻辑被 API 和 CLI 共用。
4. Verify 默认不污染当前 Active Case，并可清理 verification case。
5. UI 可以展示 scenario detail、expected semantics 和 verify result。
6. UI 明确展示 `ambiguous_downstream_hosts = PASS`。
7. Backend focused tests 通过。
8. Frontend UI-state tests 通过。
9. Frontend build 通过。
10. Portable smoke 包含 scenario detail / verify keys。
11. 状态矩阵记录新 P1 增量验证证据。

## 11. Fallback

如果接近北京时间 04:00 且 UI 不能稳定完成：

1. 优先完成 backend service/API/CLI/tests。
2. 更新 docs 和 status matrix 标记 UI pending。
3. 不声明 full slice complete；只记录 backend checkpoint。

首选目标仍是完整 v1，包括 UI 和 portable smoke。
