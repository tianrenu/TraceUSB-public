# TraceUSB Phase 1 Durable InvestigationRun Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不破坏现有 `POST /api/agent/chat`、P0 Case/Evidence/Audit/portable 不变量的前提下，建立可迁移、可恢复、可审计且 Evidence-gated 的 durable InvestigationRun/Step/ToolCall 核心。

**Architecture:** 采用 Durable Core Strangler：现有 Agent Chat route 继续作为 compatibility facade，新 `InvestigationCoordinator` 仅依赖 Ports 和纯 domain 类型；SQLite migration/store、MiniMax、CaseSnapshot、typed tools、Evidence Gate、Audit 和 filesystem 都位于 adapters。Phase 1 仍是同步 HTTP 调用，但每个 Run/Step/ToolCall 在执行前后落入 case-local SQLite，未知写入结果进入 `outcome_unknown`，不得自动重复。

**Tech Stack:** Python 3.11、FastAPI、Pydantic 2、SQLModel/SQLAlchemy、SQLite、httpx、pytest、React/Vite UI compatibility checks、PowerShell portable build/relocation/package smoke。

## Global Constraints

- Canonical baseline 固定为 `codex/phase0-integration-baseline@0faeb87`；实现分支为 `codex/phase1-durable-investigation-run`。
- 当前阶段是 Initial Full-Access Prototype：不增加命令白名单、默认脱敏、危险命令阻断或审批 gate。
- Phase 1 不接入 command Tool，不实现 AI Direct Command conversational execution，但不得改变未来 full-access command 能力边界。
- `MiniMax_API_KEY` 只从系统环境变量或 `config/local.env` 读取，禁止出现在 UI、日志、Artifact、Audit、报告、异常 detail 或测试快照中。
- 当前案件根固定为 `TRACEUSB_HOME/cases/`；持久化 identity 使用相对 `TRACEUSB_HOME` 路径和 SHA256，绝对路径只作为当前运行时 observed path。
- 所有 `confirmed` claim 必须引用当前 Case 内真实、metadata 完整且路径可恢复的 Evidence ID；LLM 输出默认只能是 `advisory` 或 `hypothesis`。
- 单个 Run 最多 10 个计划 Step；completed ToolCall 永不重跑；write/command 结果不明确时必须保持 `outcome_unknown`，禁止自动重试。
- 配置 MiniMax 时必须使用 MiniMax Planner；timeout、transport、invalid JSON 或 invalid Plan 必须 `planning_failed`，不得静默切到 deterministic Planner。
- 无 Key 时允许明确标识的 `deterministic_no_key`；tests/smoke 使用 dependency-injected `deterministic_test`，两者都不得冒充 MiniMax。
- Phase 1 不增加 SSE/WebSocket、后台队列、新 Console 页面、公开 Run API、完整 Tool Registry、通用 Outbox 或 Process Supervisor。
- Migration 采用内置 forward-only runner：v0→v1、`BEGIN IMMEDIATE`、一致性 backup、checksum ledger、禁止 `executescript()`、失败 rollback 并保留 sanitized diagnostic sidecar。
- 真实 SSD/cross-host、code signing、Outbox exactly-once 和 Phase 2–4 能力保持 deferred，simulated-media 结果不得表述为真实 SSD 证据。
- 每个任务使用 TDD、独立 commit，并经过 fresh spec-compliance reviewer 和 code-quality reviewer；共享核心文件不得由多个实现任务并行修改。

---

## File/Responsibility Map

| Path | Responsibility |
|---|---|
| `backend/app/db/models.py` | v1 SQLModel durable records；只定义 persistence schema |
| `backend/app/db/init_db.py` | 区分全新 DB 初始化与既有 DB，防止 `create_all()` 绕过 migration |
| `backend/app/db/migrations/registry.py` | forward-only migration 定义、版本和 checksum |
| `backend/app/db/migrations/runner.py` | case path guard、lock、backup、transaction、ledger、migration Audit 和 diagnostic |
| `backend/app/domain/investigation_runs.py` | Pydantic domain types、状态机、canonical input 和 idempotency key |
| `backend/app/application/ports.py` | Coordinator 所依赖的 Planner/Store/Snapshot/Registry/Audit protocols |
| `backend/app/application/investigation.py` | durable Coordinator、resume/recovery use cases；不依赖 FastAPI/SQLModel/filesystem/subprocess |
| `backend/app/services/investigation_store.py` | `RunStore` 的 case-local SQLite adapter |
| `backend/app/services/case_snapshot.py` | 单一 read transaction 的 bounded immutable snapshot |
| `backend/app/services/evidence_gate.py` | claim/Evidence ownership、metadata 和 portable path validation |
| `backend/app/services/investigation_planner.py` | MiniMax/deterministic planner adapters 与 typed Plan validation |
| `backend/app/services/investigation_tools.py` | 五个 Phase 1 durable Tool 的 typed registry 和 existing-service adapters |
| `backend/app/services/investigation_audit.py` | `AuditPort` 到现有 case-local Audit service 的 bounded adapter |
| `backend/app/services/agent_coordinator.py` | scenario bootstrap + Agent Chat compatibility facade + Agent Turn projection |
| `backend/app/api/agent.py` | bounded domain error 到 HTTP contract 的映射 |
| `backend/app/services/case_archive.py` | schema-versioned archive export、staging restore 与 migration coordination |
| `scripts/smoke_portable.py` | durable run、migration、idempotency、Evidence Gate 和 secret markers |
| `docs/design/25_AGENT_ARCHITECTURE.md` | durable core 的 canonical architecture 状态 |
| `docs/design/22_P0_STATUS_MATRIX.md`, `docs/dev/CURRENT_STATE.md`, `docs/dev/ROADMAP.md` | 只记录 fresh verification 事实与 remaining gaps |

## Stable Cross-Task Interfaces

后续任务必须复用这些名称，不得创建同义的第二套接口：

```python
# backend/app/application/ports.py
class PlannerPort(Protocol):
    async def plan(
        self,
        snapshot: CaseSnapshot,
        goal: str,
        registry_manifest: list[ToolManifest],
        max_steps: int,
    ) -> PlanDraft:
        raise NotImplementedError

class RunStorePort(Protocol):
    def create_run(self, request: CreateRun) -> InvestigationRun: raise NotImplementedError
    def save_plan(self, run_id: str, case_id: str, plan: PlanDraft) -> list[InvestigationStep]: raise NotImplementedError
    def claim_step(self, case_id: str, run_id: str, step_id: str, owner_instance_id: str) -> ToolCall: raise NotImplementedError
    def complete_call(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> None: raise NotImplementedError
    def fail_call(self, case_id: str, tool_call_id: str, error_code: str, error_detail: str) -> None: raise NotImplementedError
    def block_call(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> None: raise NotImplementedError
    def mark_call_outcome_unknown(self, case_id: str, tool_call_id: str, error_code: str) -> None: raise NotImplementedError
    def get_run(self, case_id: str, run_id: str) -> InvestigationRunAggregate: raise NotImplementedError

class SnapshotReaderPort(Protocol):
    def read(self, case_id: str, run_id: str | None = None) -> CaseSnapshot: raise NotImplementedError

class ToolRegistryPort(Protocol):
    def manifest(self) -> list[ToolManifest]: raise NotImplementedError
    def validate(self, tool_name: str, tool_version: str, arguments: dict[str, Any]) -> BaseModel: raise NotImplementedError
    def execute(self, tool_name: str, tool_version: str, case_id: str, arguments: BaseModel) -> ToolOutcome: raise NotImplementedError

class EvidenceGatePort(Protocol):
    def evaluate(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> GateResult: raise NotImplementedError

class AuditPort(Protocol):
    def append(self, case_id: str, action_type: str, details: dict[str, Any]) -> str | None: raise NotImplementedError
```

---

### Task 1: Forward-Only v0→v1 Migration And Durable SQL Schema

**Files:**
- Create: `backend/app/db/migrations/__init__.py`
- Create: `backend/app/db/migrations/registry.py`
- Create: `backend/app/db/migrations/runner.py`
- Modify: `backend/app/db/models.py`
- Modify: `backend/app/db/init_db.py`
- Create: `backend/tests/test_case_migrations.py`
- Modify: `backend/tests/test_db_models.py`

**Interfaces:**
- Produces: `CURRENT_SCHEMA_VERSION = 1`, `ensure_case_schema(runtime, case_id) -> MigrationResult`, `initialize_current_schema(db_path) -> None`。
- Produces persistence records: `SchemaMigrationRecord`, `InvestigationRunRecord`, `InvestigationStepRecord`, `AgentToolCallRecord`。
- Consumed by Tasks 3, 6, 7 and 8 before any durable Run access.

- [ ] **Step 1: Write failing migration contract tests**

Create `backend/tests/test_case_migrations.py` with a Phase 0 fixture that creates only the eight existing P0 tables, inserts one row into `cases`, `evidence`, `commands`, `tasks`, `graph_nodes`, `graph_edges`, and `audit_events`, then exercises these named tests:

```python
def test_v0_case_migrates_to_v1_without_changing_phase0_rows(tmp_path):
    runtime, case_id, before = make_phase0_case(tmp_path)
    result = ensure_case_schema(runtime, case_id)
    assert result.source_version == 0
    assert result.target_version == 1
    assert result.applied_versions == [1]
    assert read_phase0_rows(runtime, case_id) == before
    assert current_version(runtime.case_dir(case_id) / "case.db") == 1
    assert durable_tables(runtime, case_id) == {
        "schema_migrations",
        "investigation_runs",
        "investigation_steps",
        "agent_tool_calls",
    }


def test_migration_is_idempotent_and_does_not_duplicate_audit(tmp_path):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    first = ensure_case_schema(runtime, case_id)
    second = ensure_case_schema(runtime, case_id)
    assert first.applied_versions == [1]
    assert second.applied_versions == []
    assert migration_audit_ids(runtime, case_id) == [first.audit_id]


def test_migration_failure_rolls_back_and_preserves_backup_and_diagnostic(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)
    monkeypatch.setattr(runner, "apply_migration", raise_sql_failure)
    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)
    assert exc_info.value.code == "case_db_migration_failed"
    assert current_version(runtime.case_dir(case_id) / "case.db") == 0
    assert read_phase0_rows(runtime, case_id) == before
    assert exc_info.value.backup_path.is_file()
    assert latest_diagnostic(runtime, case_id)["error_code"] == "case_db_migration_failed"
    assert "MiniMax_API_KEY" not in latest_diagnostic_text(runtime, case_id)


def test_migration_rejects_checksum_mismatch(tmp_path):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    ensure_case_schema(runtime, case_id)
    overwrite_ledger_checksum(runtime, case_id, "0" * 64)
    with pytest.raises(MigrationChecksumMismatch):
        ensure_case_schema(runtime, case_id)


def test_new_case_database_starts_at_v1_without_pre_v1_backup(tmp_path):
    db_path = tmp_path / "cases" / "CASE-20260712-NEW" / "case.db"
    initialize_current_schema(db_path)
    assert current_version(db_path) == 1
    assert not list(db_path.parent.glob("backups/schema/*.db"))
```

Also add tests for `BEGIN IMMEDIATE` lock timeout → `case_db_busy`, backup SHA256/integrity, no overwrite, failed `audit.log` mirror → `migration_audit_mirror_pending`, and idempotent mirror repair by `audit_id`.

- [ ] **Step 2: Run migration tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_case_migrations.py tests/test_db_models.py -q
Pop-Location
```

Expected: FAIL during import because migration modules and durable records do not exist.

- [ ] **Step 3: Add durable SQLModel records and exact uniqueness constraints**

Append these record names and table identities to `backend/app/db/models.py`; use `UTCDateTime()` for all timestamps and SQLAlchemy `UniqueConstraint`/`Index` matching the spec:

```python
class SchemaMigrationRecord(SQLModel, table=True):
    __tablename__ = "schema_migrations"
    version: int = Field(primary_key=True)
    name: str
    checksum: str
    applied_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))


class InvestigationRunRecord(SQLModel, table=True):
    __tablename__ = "investigation_runs"
    run_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    goal: str
    status: str
    planner_mode: str
    fallback_reason: str = ""
    bootstrap_refs_json: str = "[]"
    plan_revision: int = 1
    max_steps: int = 10
    completed_step_count: int = 0
    owner_instance_id: str = ""
    lease_expires_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    error_code: str = ""
    error_detail: str = ""


class InvestigationStepRecord(SQLModel, table=True):
    __tablename__ = "investigation_steps"
    step_id: str = Field(primary_key=True)
    run_id: str = Field(index=True)
    case_id: str = Field(index=True)
    plan_revision: int = 1
    sequence: int
    title: str
    tool_name: str
    tool_version: str
    arguments_json: str
    depends_on_json: str = "[]"
    status: str
    idempotency_key: str
    result_summary: str = ""
    error_code: str = ""
    error_detail: str = ""
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))


class AgentToolCallRecord(SQLModel, table=True):
    __tablename__ = "agent_tool_calls"
    tool_call_id: str = Field(primary_key=True)
    run_id: str = Field(index=True)
    step_id: str = Field(index=True)
    case_id: str = Field(index=True)
    attempt_no: int
    tool_name: str
    tool_version: str
    category: str
    status: str
    idempotency_key: str
    input_json: str
    input_sha256: str
    result_summary_json: str = "{}"
    evidence_refs_json: str = "[]"
    artifact_refs_json: str = "[]"
    audit_refs_json: str = "[]"
    side_effects_json: str = "{}"
    evidence_gate_status: str = "not_applicable"
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    error_code: str = ""
    error_detail: str = ""
```

Use table constraints exactly as follows: `(run_id, plan_revision, sequence)`, `(case_id, idempotency_key)`, and `(step_id, attempt_no)` are unique; `(case_id, status)` and `(case_id, updated_at)` are indexed on runs.

- [ ] **Step 4: Implement migration registry and runner**

In `registry.py`, expose an immutable migration definition:

```python
CURRENT_SCHEMA_VERSION = 1

@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: Sequence[str]

    @property
    def checksum(self) -> str:
        canonical = "\n".join(statement.strip() for statement in self.statements)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

MIGRATIONS: Sequence[Migration] = (
    Migration(version=1, name="durable_investigation_run_core", statements=V1_STATEMENTS),
)
```

`V1_STATEMENTS` must create the four tables and exact indexes/constraints from Step 3 using individual `connection.execute(statement)` calls. Do not use `executescript()`.

In `runner.py`, expose:

```python
@dataclass(frozen=True)
class MigrationResult:
    case_id: str
    source_version: int
    target_version: int
    applied_versions: list[int]
    backup_rel_path: str | None
    backup_sha256: str | None
    audit_id: str | None

def ensure_case_schema(runtime: RuntimePaths, case_id: str) -> MigrationResult: raise NotImplementedError
def initialize_current_schema(db_path: str | Path) -> None: raise NotImplementedError
def get_case_schema_version(db_path: str | Path) -> int: raise NotImplementedError
```

Implementation order is mandatory: validate `safe_case_dir` and `case.db`; open sqlite3 connection with bounded timeout; `BEGIN IMMEDIATE`; re-read/check ledger; create backup through a separate read-only source connection while the guard transaction remains open and before any write; integrity-check and hash a new temp backup; atomic rename without overwrite; execute each statement; insert ledger; insert preallocated `AuditEventRecord`; commit; append the same `audit_id` event to `audit.log`. On SQL/backup/checksum failure, rollback, preserve backup, write a unique sanitized JSON sidecar under `cases/<case_id>/logs/migrations/`, and raise a typed error. On audit mirror failure, keep committed schema and write `migration_audit_mirror_pending`; next access deduplicates `audit.log` by `audit_id` before repairing it.

- [ ] **Step 5: Prevent `create_all()` from bypassing migration**

Change `init_db()` so an empty/new database calls `initialize_current_schema()`, while a database containing user tables is left unchanged for `ensure_case_schema()`:

```python
def init_db(db_path: str | Path) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if _has_user_tables(path):
        return
    initialize_current_schema(path)
```

`_has_user_tables()` must query `sqlite_master` read-only and ignore `sqlite_%` tables. Add a regression test proving a Phase 0 DB passed to `init_db()` remains v0 and receives no durable tables.

- [ ] **Step 6: Run focused migration tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_case_migrations.py tests/test_db_models.py tests/test_evidence.py tests/test_command_executor.py tests/test_windows_quick_triage.py -q
Pop-Location
```

Expected: all selected tests pass; existing P0 create/import/command behavior remains intact.

- [ ] **Step 7: Commit migration slice**

```powershell
git add backend/app/db/models.py backend/app/db/init_db.py backend/app/db/migrations backend/tests/test_case_migrations.py backend/tests/test_db_models.py
git commit -m "feat: add case database migration runner"
```

---

### Task 2: Investigation Domain Types, State Machines, And Ports

**Files:**
- Create: `backend/app/domain/__init__.py`
- Create: `backend/app/domain/investigation_runs.py`
- Create: `backend/app/application/__init__.py`
- Create: `backend/app/application/ports.py`
- Create: `backend/tests/test_investigation_domain.py`

**Interfaces:**
- Produces all stable domain types and Protocols used by Tasks 3–6.
- Depends only on Python stdlib and Pydantic; must not import FastAPI, SQLModel, `RuntimePaths`, filesystem or subprocess.

- [ ] **Step 1: Write failing state-machine and canonicalization tests**

```python
def test_run_transition_rejects_resumed_as_durable_status():
    assert transition_run(RunStatus.WAITING_INPUT, RunStatus.RUNNING) is RunStatus.RUNNING
    with pytest.raises(InvalidTransition):
        transition_run(RunStatus.WAITING_INPUT, "resumed")


def test_completed_tool_call_is_terminal():
    for target in ToolCallStatus:
        with pytest.raises(InvalidTransition):
            transition_tool_call(ToolCallStatus.COMPLETED, target)


def test_write_timeout_with_uncertain_result_becomes_outcome_unknown():
    assert terminal_call_status(ToolCategory.WRITE_ARTIFACT, timed_out=True, side_effect_absence_proven=False) is ToolCallStatus.OUTCOME_UNKNOWN
    assert terminal_call_status(ToolCategory.READ, timed_out=True, side_effect_absence_proven=True) is ToolCallStatus.TIMED_OUT


def test_idempotency_key_is_stable_for_reordered_json_keys():
    left = make_idempotency_key("CASE-1", "RUN-1", "STEP-1", "tool", "1.0.0", {"b": 2, "a": 1})
    right = make_idempotency_key("CASE-1", "RUN-1", "STEP-1", "tool", "1.0.0", {"a": 1, "b": 2})
    assert left == right


def test_plan_rejects_more_than_ten_steps():
    with pytest.raises(ValidationError):
        PlanDraft(goal_summary="x", steps=[plan_step(i) for i in range(11)], stop_reason="")
```

Add explicit tests for every legal and illegal Run/Step/ToolCall transition, blocked→ready only via resume policy, outcome_unknown reconciliation decisions, bounded text, ordered unique Evidence refs, and secret sanitization.

- [ ] **Step 2: Run domain tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_domain.py -q
Pop-Location
```

Expected: FAIL because `app.domain.investigation_runs` and `app.application.ports` do not exist.

- [ ] **Step 3: Implement exact domain enums and Pydantic types**

Define these enum values exactly:

```python
class RunStatus(StrEnum):
    CREATED = "created"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_INPUT = "waiting_input"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    PLANNING_FAILED = "planning_failed"
    MAX_STEPS_REACHED = "max_steps_reached"
    FAILED = "failed"
    CANCELLED = "cancelled"

class StepStatus(StrEnum):
    PLANNED = "planned"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"
    OUTCOME_UNKNOWN = "outcome_unknown"

class ToolCallStatus(StrEnum):
    PLANNED = "planned"
    VALIDATED = "validated"
    RUNNING = "running"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    OUTCOME_UNKNOWN = "outcome_unknown"
```

Also define `ToolCategory`, `EvidenceGateStatus`, `ClaimClassification`, `PlannerMode`, `ArtifactRef`, `SideEffects`, `Claim`, `Blocker`, `ToolOutcome`, `GateResult`, `ToolManifest`, `PlanStepDraft`, `PlanDraft`, `CaseSnapshot`, `CreateRun`, `InvestigationRun`, `InvestigationStep`, `ToolCall`, and `InvestigationRunAggregate`. Use `ConfigDict(frozen=True, extra="forbid")`, bounded strings/lists, `max_steps: Literal[10] = 10`, and a `PlanDraft.steps` length of 1–10.

- [ ] **Step 4: Implement pure transition and identity helpers**

Expose exact helpers:

```python
def transition_run(current: RunStatus, target: RunStatus) -> RunStatus: raise NotImplementedError
def transition_step(current: StepStatus, target: StepStatus, *, via_reconciliation: bool = False) -> StepStatus: raise NotImplementedError
def transition_tool_call(current: ToolCallStatus, target: ToolCallStatus) -> ToolCallStatus: raise NotImplementedError
def terminal_call_status(category: ToolCategory, *, timed_out: bool, side_effect_absence_proven: bool) -> ToolCallStatus: raise NotImplementedError
def canonical_json(value: Any) -> str: raise NotImplementedError
def make_idempotency_key(case_id: str, run_id: str, step_id: str, tool_name: str, tool_version: str, arguments: dict[str, Any]) -> str: raise NotImplementedError
def sanitize_bounded(value: Any, *, secret_values: Iterable[str] = ()) -> Any: raise NotImplementedError
```

State transition maps must be module constants and deny every transition not explicitly listed. `sanitize_bounded()` replaces the key name and configured secret value with `[secret]`, caps nested string/list/dict sizes, and never reads environment variables itself.

- [ ] **Step 5: Define application Ports**

Create `ports.py` using the Stable Cross-Task Interfaces above. Add `RecoveryDecision = Literal["completed", "retry_safe", "failed", "unresolved"]` and these methods:

```python
class RunStorePort(Protocol):
    def transition_run(self, case_id: str, run_id: str, target: RunStatus, *, error_code: str = "", error_detail: str = "") -> InvestigationRun: raise NotImplementedError
    def reconcile_call(self, case_id: str, tool_call_id: str, decision: RecoveryDecision) -> InvestigationRunAggregate: raise NotImplementedError
    def recover_expired(self, case_id: str, now: datetime) -> list[str]: raise NotImplementedError
```

- [ ] **Step 6: Run domain tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_domain.py -q
Pop-Location
```

Expected: all domain tests pass with no database or filesystem fixture.

- [ ] **Step 7: Commit domain slice**

```powershell
git add backend/app/domain backend/app/application backend/tests/test_investigation_domain.py
git commit -m "feat: define investigation run domain"
```

---

### Task 3: SQLite Run Store, Lease Recovery, Resume, And Idempotency

**Files:**
- Create: `backend/app/services/investigation_store.py`
- Create: `backend/tests/test_investigation_store.py`

**Interfaces:**
- Consumes: Task 1 records and Task 2 `RunStorePort` domain types.
- Produces: `SQLiteRunStore(runtime: RuntimePaths)` implementing the stable store interface.

- [ ] **Step 1: Write failing store reconstruction and recovery tests**

```python
def test_store_rebuilds_run_steps_and_calls_from_sqlite(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(create_run(case_runtime.case_id))
    steps = store.save_plan(run.run_id, run.case_id, two_step_plan())
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.complete_call(run.case_id, call.tool_call_id, completed_outcome())
    rebuilt = store.get_run(run.case_id, run.run_id)
    assert rebuilt.run.run_id == run.run_id
    assert [step.status for step in rebuilt.steps] == [StepStatus.COMPLETED, StepStatus.READY]
    assert rebuilt.tool_calls[0].status is ToolCallStatus.COMPLETED


def test_completed_step_returns_saved_result_without_new_attempt(case_runtime):
    store, run, step, first_call = completed_read_step(case_runtime)
    replay = store.claim_step(run.case_id, run.run_id, step.step_id, "INSTANCE-B")
    assert replay.tool_call_id == first_call.tool_call_id
    assert len(store.get_run(run.case_id, run.run_id).tool_calls) == 1


def test_expired_running_call_becomes_outcome_unknown_and_run_interrupted(case_runtime):
    store, run, step, call = running_call_with_expired_lease(case_runtime)
    recovered = store.recover_expired(run.case_id, utc_now())
    aggregate = store.get_run(run.case_id, run.run_id)
    assert recovered == [run.run_id]
    assert aggregate.run.status is RunStatus.INTERRUPTED
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_unresolved_write_outcome_cannot_resume(case_runtime):
    store, run, call = interrupted_write_call(case_runtime)
    with pytest.raises(RunConflict):
        store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)


def test_read_reconciliation_retry_creates_attempt_two_not_new_step(case_runtime):
    store, run, step, call = interrupted_read_call(case_runtime)
    store.reconcile_call(run.case_id, call.tool_call_id, "retry_safe")
    retry = store.claim_step(run.case_id, run.run_id, step.step_id, "INSTANCE-B")
    assert retry.attempt_no == 2
    assert retry.step_id == step.step_id
```

Add tests for case ownership on every query, duplicate sequence/idempotency rejection, active lease conflict, blocked→ready requiring Evidence IDs, completed_step_count transactionality, max 10 Steps, and bounded JSON/error fields.

- [ ] **Step 2: Run store tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_store.py -q
Pop-Location
```

Expected: FAIL because `SQLiteRunStore` does not exist.

- [ ] **Step 3: Implement transactional store methods**

Create:

```python
class SQLiteRunStore(RunStorePort):
    def __init__(self, runtime: RuntimePaths, *, lease_seconds: int = 60): raise NotImplementedError
    def create_run(self, request: CreateRun) -> InvestigationRun: raise NotImplementedError
    def save_plan(self, run_id: str, case_id: str, plan: PlanDraft) -> list[InvestigationStep]: raise NotImplementedError
    def claim_step(self, case_id: str, run_id: str, step_id: str, owner_instance_id: str) -> ToolCall: raise NotImplementedError
    def complete_call(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> None: raise NotImplementedError
    def fail_call(self, case_id: str, tool_call_id: str, error_code: str, error_detail: str) -> None: raise NotImplementedError
    def block_call(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> None: raise NotImplementedError
    def mark_call_outcome_unknown(self, case_id: str, tool_call_id: str, error_code: str) -> None: raise NotImplementedError
    def transition_run(self, case_id: str, run_id: str, target: RunStatus, *, error_code: str = "", error_detail: str = "") -> InvestigationRun: raise NotImplementedError
    def get_run(self, case_id: str, run_id: str) -> InvestigationRunAggregate: raise NotImplementedError
    def reconcile_call(self, case_id: str, tool_call_id: str, decision: RecoveryDecision) -> InvestigationRunAggregate: raise NotImplementedError
    def recover_expired(self, case_id: str, now: datetime) -> list[str]: raise NotImplementedError
```

Every public method resolves `safe_case_dir`, includes `case_id` in selections, runs one SQL transaction for related Run/Step/Call mutations, validates transitions through Task 2 helpers, and serializes JSON via `canonical_json()`. `claim_step()` returns the existing completed call before attempting an insert. New attempts use `max(attempt_no)+1` inside the same write transaction. No method calls Tool handlers, Audit, filesystem artifact writers or MiniMax.

- [ ] **Step 4: Add resume Evidence verification at the store boundary**

Add:

```python
def resume_blocked_step(
    self,
    case_id: str,
    run_id: str,
    step_id: str,
    evidence_ids: list[str],
) -> InvestigationRunAggregate: raise NotImplementedError
```

It must query `EvidenceRecord` for every ordered unique Evidence ID in the same Case, reject empty/missing/cross-case refs, transition Step `blocked -> ready` and Run `waiting_input -> running` in one transaction, and not create a ToolCall until `claim_step()` is called.

- [ ] **Step 5: Run store and migration tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_store.py tests/test_case_migrations.py tests/test_investigation_domain.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 6: Commit store slice**

```powershell
git add backend/app/services/investigation_store.py backend/tests/test_investigation_store.py
git commit -m "feat: persist investigation run state"
```

---

### Task 4: Bounded CaseSnapshot And Evidence Gate

**Files:**
- Create: `backend/app/services/case_snapshot.py`
- Create: `backend/app/services/evidence_gate.py`
- Create: `backend/tests/test_case_snapshot.py`
- Create: `backend/tests/test_evidence_gate.py`

**Interfaces:**
- Produces: `CaseSnapshotBuilder.read(case_id, run_id=None) -> CaseSnapshot`.
- Produces: `EvidenceGate.evaluate(case_id, tool_call_id, outcome) -> GateResult`.
- Consumed by Tasks 5 and 6.

- [ ] **Step 1: Write failing snapshot consistency and secret-boundary tests**

```python
def test_snapshot_is_built_in_one_read_transaction_and_has_bounded_sections(case_runtime):
    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    assert snapshot.schema_version == "traceusb.case_snapshot.v1"
    assert snapshot.case_id == CASE_ID
    assert len(snapshot.evidence) <= 200
    assert len(snapshot.tasks) <= 200
    assert all("stored_abs_path" not in item for item in snapshot.evidence)


def test_snapshot_excludes_key_environment_and_unbounded_raw_logs(case_runtime, monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "snapshot-secret")
    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    serialized = snapshot.model_dump_json()
    assert "snapshot-secret" not in serialized
    assert "MiniMax_API_KEY" not in serialized
    assert len(serialized) <= 256_000


def test_snapshot_reader_has_no_audit_or_artifact_side_effect(case_runtime):
    before = case_fingerprint(case_runtime, CASE_ID)
    CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    assert case_fingerprint(case_runtime, CASE_ID) == before
```

- [ ] **Step 2: Write failing Evidence Gate tests**

```python
def test_gate_accepts_confirmed_claim_with_current_case_evidence(case_runtime):
    outcome = outcome_with_claim("confirmed", ["EV-20260712-0001"])
    result = EvidenceGate(case_runtime).evaluate(CASE_ID, "AGTC-1", outcome)
    assert result.status is EvidenceGateStatus.PASSED
    assert result.outcome.claims[0].classification is ClaimClassification.CONFIRMED


@pytest.mark.parametrize("evidence_id", ["EV-FAKE", "EV-OTHER-CASE"])
def test_gate_rejects_fake_or_cross_case_evidence(case_runtime, evidence_id):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        outcome_with_claim("confirmed", [evidence_id]),
    )
    assert result.status is EvidenceGateStatus.REJECTED
    assert not [claim for claim in result.outcome.claims if claim.classification is ClaimClassification.CONFIRMED]


def test_gate_downgrades_unrecoverable_path_or_incomplete_metadata(case_runtime):
    break_evidence_path(case_runtime, CASE_ID, "EV-20260712-0001")
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        outcome_with_claim("confirmed", ["EV-20260712-0001"]),
    )
    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
```

Add tests for no-claim → `not_applicable`, LLM claim default classification, ordered refs, path containment under current home, missing SHA256/size/source_type, warning codes, and no confirmed case mutation.

- [ ] **Step 3: Run snapshot/gate tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_case_snapshot.py tests/test_evidence_gate.py -q
Pop-Location
```

Expected: FAIL because adapters do not exist.

- [ ] **Step 4: Implement immutable bounded snapshot**

Expose:

```python
class CaseSnapshotBuilder(SnapshotReaderPort):
    MAX_ITEMS = 200
    MAX_TEXT_CHARS = 4_000
    MAX_SERIALIZED_CHARS = 256_000

    def __init__(self, runtime: RuntimePaths): raise NotImplementedError
    def read(self, case_id: str, run_id: str | None = None) -> CaseSnapshot: raise NotImplementedError
```

Use one SQLAlchemy `Session` transaction for Case/Evidence/Graph/Task/Command/Audit and optional Run/Step/ToolCall reads. Return relative paths, SHA256 and bounded summaries; do not return environment values, API keys, complete stdout/stderr or arbitrary raw logs. Sort every section deterministically and truncate with explicit counts/warnings.

- [ ] **Step 5: Implement Evidence Gate**

Expose:

```python
class EvidenceGate(EvidenceGatePort):
    def __init__(self, runtime: RuntimePaths): raise NotImplementedError
    def evaluate(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> GateResult: raise NotImplementedError
```

For each `confirmed` claim, load Evidence by `(case_id, evidence_id)`, require nonempty source type/SHA256, nonnegative size, relative path contained by `RuntimePaths.abs_from_rel()`, and an existing resolved file. Missing or cross-case refs reject the confirmed claim; incomplete/unrecoverable current-case evidence downgrades to `hypothesis`. Preserve advisory/hypothesis claims. Return stable warning codes and sanitized details; do not write database, file or Audit here—the Coordinator records the decision after evaluation.

- [ ] **Step 6: Run snapshot/gate tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_case_snapshot.py tests/test_evidence_gate.py tests/test_investigation_review.py tests/test_reports.py -q
Pop-Location
```

Expected: all selected tests pass and report Evidence behavior remains unchanged.

- [ ] **Step 7: Commit snapshot/gate slice**

```powershell
git add backend/app/services/case_snapshot.py backend/app/services/evidence_gate.py backend/tests/test_case_snapshot.py backend/tests/test_evidence_gate.py
git commit -m "feat: add case snapshot and evidence gate"
```

---

### Task 5: MiniMax Planner, Plan Validator, And Typed Limited Tool Registry

**Files:**
- Create: `backend/app/services/investigation_planner.py`
- Create: `backend/app/services/investigation_tools.py`
- Modify: `backend/app/services/agent_tools.py`
- Create: `backend/tests/test_investigation_planner.py`
- Create: `backend/tests/test_investigation_tools.py`
- Modify: `backend/tests/test_agent_tools.py`

**Interfaces:**
- Produces: `MiniMaxPlanner`, `DeterministicPlanner`, `PlanValidator`, `InvestigationToolRegistry`.
- Registry contains exactly five durable tools at semantic version `1.0.0`; `scenario_load` remains compatibility bootstrap only.
- Consumed by Task 6 Coordinator.

- [ ] **Step 1: Write failing typed registry tests**

```python
def test_registry_contains_only_phase1_durable_tools(case_runtime):
    registry = InvestigationToolRegistry(case_runtime)
    assert [item.name for item in registry.manifest()] == [
        "case_status_read",
        "evidence_search",
        "notebook_summary",
        "investigation_review_generate",
        "final_report_draft_generate",
    ]
    assert all(item.version == "1.0.0" for item in registry.manifest())
    assert "scenario_load" not in [item.name for item in registry.manifest()]


def test_registry_rejects_unknown_fields_and_invalid_report_variant(case_runtime):
    registry = InvestigationToolRegistry(case_runtime)
    with pytest.raises(ToolInputInvalid):
        registry.validate("case_status_read", "1.0.0", {"case_id": "client-controlled"})
    with pytest.raises(ToolInputInvalid):
        registry.validate("final_report_draft_generate", "1.0.0", {"variant": "pdf"})


def test_registry_adapts_existing_service_result_to_tool_outcome(case_runtime):
    registry = InvestigationToolRegistry(case_runtime)
    arguments = registry.validate("evidence_search", "1.0.0", {"query": "203.0.113.23", "limit": 8})
    outcome = registry.execute("evidence_search", "1.0.0", CASE_ID, arguments)
    assert outcome.status == "completed"
    assert outcome.side_effects.writes_case_db is False
    assert all(value.startswith("EV-") for value in outcome.evidence_refs)
```

- [ ] **Step 2: Write failing Planner/Validator tests**

```python
def test_minimax_valid_plan_is_typed_and_validated(snapshot, registry, fake_create_message):
    fake_create_message.return_value = valid_plan_json()
    draft = asyncio.run(
        MiniMaxPlanner(fake_create_message).plan(snapshot, "分析当前案件", registry.manifest(), 10)
    )
    validated = PlanValidator(registry).validate(snapshot.case_id, draft)
    assert validated.steps[0].tool_name == "case_status_read"


def test_minimax_invalid_json_does_not_fallback(snapshot, registry, fake_create_message):
    fake_create_message.return_value = "not-json"
    with pytest.raises(PlanInvalid):
        asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, "分析", registry.manifest(), 10))


def test_validator_rejects_unknown_tool_cycle_and_client_case_override(snapshot, registry):
    validator = PlanValidator(registry)
    for draft in [unknown_tool_plan(), cyclic_plan(), client_case_override_plan()]:
        with pytest.raises(PlanInvalid):
            validator.validate(snapshot.case_id, draft)
```

Add tests for 0/11 Steps, unknown semantic version, invalid Pydantic arguments, dependencies that do not exist, non-linear Phase 1 DAG, prompt/plan secret sanitization, MiniMax transport timeout classification, and deterministic modes explicitly labeled.

- [ ] **Step 3: Run planner/tool tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_planner.py tests/test_investigation_tools.py tests/test_agent_tools.py -q
Pop-Location
```

Expected: FAIL because typed adapters do not exist.

- [ ] **Step 4: Implement exact typed Tool inputs and registry**

Define:

```python
class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class EvidenceSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    query: str = Field(min_length=1, max_length=512)
    source_type: str | None = Field(default=None, max_length=128)
    limit: int = Field(default=10, ge=1, le=50)

class FinalReportDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    variant: Literal["full", "brief"] = "brief"
```

Use `EmptyInput` for status/notebook/review. `InvestigationToolRegistry.manifest()` returns bounded Pydantic JSON schemas, category, side effects, idempotency/evidence/audit policy. `execute()` calls the existing service functions directly and converts results into `ToolOutcome`; it never calls TraceUSB HTTP endpoints. Retain `scenario_load` in legacy `get_agent_tool_registry()` only for bootstrap compatibility and add a comment/test stating it is absent from the durable Registry.

- [ ] **Step 5: Implement async planners and strict PlanValidator**

Expose:

```python
class MiniMaxPlanner(PlannerPort):
    def __init__(self, create_message: Callable[[str], Awaitable[str]]): raise NotImplementedError
    async def plan(self, snapshot: CaseSnapshot, goal: str, registry_manifest: list[ToolManifest], max_steps: int) -> PlanDraft: raise NotImplementedError

class DeterministicPlanner(PlannerPort):
    def __init__(self, mode: Literal["deterministic_no_key", "deterministic_test"]): raise NotImplementedError
    async def plan(self, snapshot: CaseSnapshot, goal: str, registry_manifest: list[ToolManifest], max_steps: int) -> PlanDraft: raise NotImplementedError

class PlanValidator:
    def __init__(self, registry: InvestigationToolRegistry): raise NotImplementedError
    def validate(self, case_id: str, draft: PlanDraft) -> PlanDraft: raise NotImplementedError
```

MiniMax prompt includes only sanitized goal, bounded snapshot and Registry manifest; parse optional fenced JSON into `PlanDraft`. Unknown tools/versions/arguments/dependencies/cycles/Step count raise `PlanInvalid`. Transport/timeout raises `PlannerUnavailable`. `DeterministicPlanner` emits a linear five-tool plan capped at `max_steps`, uses the goal’s first IPv4 or `203.0.113.23` as query, and never claims MiniMax use.

- [ ] **Step 6: Run planner/tool tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_planner.py tests/test_investigation_tools.py tests/test_agent_tools.py tests/test_minimax_client.py -q
Pop-Location
```

Expected: all selected tests pass; existing MiniMax client contract remains intact.

- [ ] **Step 7: Commit planner/registry slice**

```powershell
git add backend/app/services/investigation_planner.py backend/app/services/investigation_tools.py backend/app/services/agent_tools.py backend/tests/test_investigation_planner.py backend/tests/test_investigation_tools.py backend/tests/test_agent_tools.py
git commit -m "feat: add typed investigation planner tools"
```

---

### Task 6: Durable Coordinator, Compatibility Facade, API Errors, And Recovery Use Cases

**Files:**
- Create: `backend/app/application/investigation.py`
- Create: `backend/app/services/investigation_audit.py`
- Modify: `backend/app/services/agent_coordinator.py`
- Modify: `backend/app/api/agent.py`
- Create: `backend/tests/test_investigation_coordinator.py`
- Modify: `backend/tests/test_agent_coordinator.py`
- Modify: `backend/tests/test_api_agent.py`

**Interfaces:**
- Produces: `InvestigationCoordinator.start_run()`, `resume_run()`, `recover_case_runs()`.
- Preserves existing `traceusb.agent_chat.v1` response and adds `run_id`, `run_status`, and planner metadata.
- Calls `ensure_case_schema()` after optional audited scenario bootstrap and before Run creation.

- [ ] **Step 1: Write failing Coordinator flow and zero-side-effect tests**

```python
def test_coordinator_persists_completed_run_step_and_call(coordinator, case_runtime):
    result = asyncio.run(coordinator.start_run(CASE_ID, "分析 203.0.113.23"))
    aggregate = coordinator.store.get_run(CASE_ID, result.run_id)
    assert result.status is RunStatus.COMPLETED
    assert len(aggregate.steps) >= 2
    assert all(step.status is StepStatus.COMPLETED for step in aggregate.steps)
    assert all(call.status is ToolCallStatus.COMPLETED for call in aggregate.tool_calls)


def test_invalid_plan_is_persisted_as_planning_failed_with_no_tool_side_effect(coordinator, fingerprint_case):
    coordinator.planner = InvalidPlanner()
    before = fingerprint_case()
    with pytest.raises(PlanInvalid) as exc_info:
        asyncio.run(coordinator.start_run(CASE_ID, "分析"))
    assert exc_info.value.run_id.startswith("AGRUN-")
    assert coordinator.store.get_run(CASE_ID, exc_info.value.run_id).run.status is RunStatus.PLANNING_FAILED
    assert fingerprint_case(exclude_tables={"investigation_runs", "audit_events"}) == before


def test_resume_does_not_repeat_completed_tool_call(coordinator, waiting_run):
    before_ids = completed_call_ids(coordinator.store, waiting_run.run_id)
    result = asyncio.run(
        coordinator.resume_run(CASE_ID, waiting_run.run_id, waiting_run.step_id, [waiting_run.new_evidence_id])
    )
    assert completed_call_ids(coordinator.store, waiting_run.run_id)[:len(before_ids)] == before_ids
    assert len(set(completed_call_ids(coordinator.store, waiting_run.run_id))) == len(completed_call_ids(coordinator.store, waiting_run.run_id))


def test_unresolved_write_outcome_stays_interrupted(coordinator, interrupted_write_run):
    with pytest.raises(RunConflict):
        asyncio.run(
            coordinator.resume_run(CASE_ID, interrupted_write_run.run_id, interrupted_write_run.step_id, [])
        )
```

Add tests for Evidence Gate decision/Audit refs, blocked Tool→waiting_input, failure stopping linear Run, max_steps_reached, lease recovery, result bounding, and existing Agent Turn artifact containing `run_id`.

- [ ] **Step 2: Write failing compatibility bootstrap and API contract tests**

```python
def test_agent_chat_keeps_v1_fields_and_adds_durable_run(client, monkeypatch):
    response = client.post("/api/agent/chat", json={"case_id": CASE_ID, "message": "分析案件"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["schema_version"] == "traceusb.agent_chat.v1"
    assert payload["turn_id"].startswith("AGTURN-")
    assert payload["run_id"].startswith("AGRUN-")
    assert payload["run_status"] == "completed"
    assert payload["planner"]["mode"] == "deterministic_no_key"


def test_explicit_builtin_scenario_bootstraps_before_run_without_durable_scenario_tool(client):
    response = client.post(
        "/api/agent/chat",
        json={"case_id": "CASE-20260712-BOOT", "message": "导入 multi-hop-trace-002 并分析"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert "scenario_load" not in [call["tool_name"] for call in payload["tool_calls"]]
    assert payload["bootstrap_refs"]["scenario_id"] == "multi-hop-trace-002"
    assert payload["run_id"].startswith("AGRUN-")


def test_missing_case_without_explicit_scenario_is_404_and_creates_no_run(client):
    response = client.post("/api/agent/chat", json={"case_id": "CASE-20260712-MISSING", "message": "分析案件"})
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "case_not_found"


def test_plan_invalid_returns_real_run_id_and_planning_failed(client, inject_invalid_planner):
    response = client.post("/api/agent/chat", json={"case_id": CASE_ID, "message": "分析"})
    assert response.status_code == 422
    assert response.json()["detail"]["run_id"].startswith("AGRUN-")
    assert response.json()["detail"]["run_status"] == "planning_failed"
```

Also cover `case_db_busy=409`, `case_db_migration_failed=503` without run_id, `planner_unavailable=503` with real run_id, `run_conflict=409`, bootstrap crash before Run and idempotent retry, unknown/missing scenario, and no Key leakage in all responses/artifacts/audits.

- [ ] **Step 3: Run Coordinator/API tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_coordinator.py tests/test_agent_coordinator.py tests/test_api_agent.py -q
Pop-Location
```

Expected: FAIL because durable Coordinator and additive contract do not exist.

- [ ] **Step 4: Implement the Port-only Coordinator**

Expose:

```python
class InvestigationCoordinator:
    def __init__(
        self,
        store: RunStorePort,
        planner: PlannerPort,
        snapshot_reader: SnapshotReaderPort,
        registry: ToolRegistryPort,
        evidence_gate: EvidenceGatePort,
        audit: AuditPort,
        *,
        owner_instance_id: str,
    ):
        raise NotImplementedError

    async def start_run(self, case_id: str, goal: str, *, bootstrap_refs: dict[str, Any] | None = None) -> InvestigationRunAggregate: raise NotImplementedError
    async def resume_run(self, case_id: str, run_id: str, step_id: str, evidence_ids: list[str]) -> InvestigationRunAggregate: raise NotImplementedError
    def recover_case_runs(self, case_id: str, now: datetime) -> list[str]: raise NotImplementedError
```

`start_run()` order must match the spec: create Run→snapshot→planning→Planner→validate→save all Steps→running→claim/validate/persist call→execute handler→Evidence Gate→persist terminal call/Step→refresh snapshot→next Step→completed or terminal stop. Persist `running` before calling a handler. Any exception is mapped to a bounded code; handler exceptions never store raw repr. The application module imports only Task 2 domain/ports.

Create `CaseAuditAdapter` in `investigation_audit.py`; it resolves the case through `safe_case_dir()`, sanitizes bounded details, then delegates to existing `append_audit_event()`. The Coordinator receives it through `AuditPort` and never imports that service directly.

- [ ] **Step 5: Convert Agent coordinator into an async compatibility facade**

Keep the public name but make it awaitable. Define the dependency bundle used by unit/integration tests:

```python
@dataclass(frozen=True)
class InvestigationDependencies:
    planner: PlannerPort | None = None
    store: RunStorePort | None = None
    snapshot_reader: SnapshotReaderPort | None = None
    registry: ToolRegistryPort | None = None
    evidence_gate: EvidenceGatePort | None = None
    audit: AuditPort | None = None
    owner_instance_id: str = "traceusb-local"


async def run_agent_chat_turn(
    runtime: RuntimePaths,
    case_id: str,
    user_message: str,
    conversation_context: list[dict[str, Any]] | None = None,
    *,
    dependencies: InvestigationDependencies | None = None,
) -> dict[str, Any]:
    raise NotImplementedError
```

Facade order: detect only valid explicit built-in scenario intent; if absent require existing Case; if present and Case missing, call existing audited `load_builtin_scenario()` once and collect bounded bootstrap refs; call `ensure_case_schema()`; choose an injected Planner when supplied, otherwise MiniMax when `get_minimax_api_key(runtime.config_dir)` returns a key, otherwise `DeterministicPlanner("deterministic_no_key")`; fill remaining dependencies with production adapters; create Coordinator; await `start_run()`; project aggregate into all old response fields plus `run_id`, `run_status`, `planner.mode`, optional `planner.fallback_reason`, and `bootstrap_refs`; save existing `AGTURN` artifact with `run_id`. `scenario_load` must not appear in durable Steps/ToolCalls.

- [ ] **Step 6: Make API route async and map bounded errors**

Change route signature to:

```python
@router.post("/chat")
async def chat(request: AgentChatRequest):
    try:
        return await run_agent_chat_turn(
            resolve_runtime_paths(),
            case_id=request.case_id,
            user_message=request.message,
            conversation_context=request.conversation_context,
        )
    except AgentChatError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.to_detail()) from exc
```

Define typed errors with these mappings:

```python
@dataclass
class AgentChatError(RuntimeError):
    code: str
    http_status: int
    message: str
    run_id: str | None = None
    run_status: str | None = None

    def __str__(self) -> str:
        return self.message

    def to_detail(self) -> dict[str, Any]:
        detail: dict[str, Any] = {"code": self.code, "message": _safe_detail(str(self))}
        if self.run_id is not None:
            detail["run_id"] = self.run_id
        if self.run_status is not None:
            detail["run_status"] = self.run_status
        return detail

ERROR_HTTP_STATUS = {
    "case_not_found": 404,
    "case_db_busy": 409,
    "case_db_migration_failed": 503,
    "planner_unavailable": 503,
    "plan_invalid": 422,
    "run_conflict": 409,
}
```

Planner/validation errors include the real `run_id` and `run_status=planning_failed`; pre-Run failures omit run_id. `_safe_detail()` recursively sanitizes dict/list/string values and does not expose Key, prompt, environment or exception repr.

- [ ] **Step 7: Run Coordinator/API/legacy Agent tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_coordinator.py tests/test_agent_coordinator.py tests/test_api_agent.py tests/test_agent_tools.py -q
Pop-Location
```

Expected: all selected tests pass; legacy response fields remain present and durable records can be reconstructed.

- [ ] **Step 8: Commit Coordinator slice**

```powershell
git add backend/app/application/investigation.py backend/app/services/investigation_audit.py backend/app/services/agent_coordinator.py backend/app/api/agent.py backend/tests/test_investigation_coordinator.py backend/tests/test_agent_coordinator.py backend/tests/test_api_agent.py
git commit -m "feat: coordinate durable investigation runs"
```

---

### Task 7: Schema-Aware Case Archive Export And Staging Restore

**Files:**
- Modify: `backend/app/services/case_archive.py`
- Modify: `backend/tests/test_case_archive.py`

**Interfaces:**
- Consumes: `get_case_schema_version()` and `ensure_case_schema()` from Task 1.
- Preserves existing archive endpoints and response schema while adding DB schema metadata and migration summary.

- [ ] **Step 1: Write failing archive schema-policy tests**

```python
def test_archive_manifest_records_case_db_schema_version_and_excludes_schema_backups(tmp_path):
    runtime, case_id = migrated_case(tmp_path)
    backup = runtime.case_dir(case_id) / "backups" / "schema" / "v0-to-v1.db"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(b"operational backup")
    result = export_case_archive(runtime, case_id)
    manifest = json.loads(Path(result["manifest_json_abs_path"]).read_text(encoding="utf-8"))
    assert manifest["case_db_schema_version"] == 1
    assert manifest["restore_policy"]["schema_migration"] == "forward_only"
    assert not any(item["case_rel_path"].startswith("backups/schema/") for item in manifest["files"])


def test_old_archive_migrates_in_staging_before_atomic_activation(tmp_path):
    source_runtime, archive = export_phase0_archive(tmp_path / "source")
    target_runtime = RuntimePaths.from_home(tmp_path / "target")
    result = restore_case_archive(target_runtime, archive.open("rb"), archive.name)
    assert result["migration"]["source_version"] == 0
    assert result["migration"]["target_version"] == 1
    assert get_case_schema_version(target_runtime.case_dir(result["case_id"]) / "case.db") == 1


def test_failed_staging_migration_never_activates_case(tmp_path, monkeypatch):
    target_runtime, archive, case_id = restore_fixture(tmp_path)
    monkeypatch.setattr(case_archive, "ensure_case_schema", raise_migration_failure)
    with pytest.raises(CaseArchiveError):
        restore_case_archive(target_runtime, archive.open("rb"), archive.name)
    assert not target_runtime.case_dir(case_id).exists()


def test_archive_newer_than_app_is_rejected_before_activation(tmp_path):
    target_runtime, archive, case_id = archive_with_schema_version(tmp_path, 2)
    with pytest.raises(CaseArchiveError, match="minimum schema version 2"):
        restore_case_archive(target_runtime, archive.open("rb"), archive.name)
    assert not target_runtime.case_dir(case_id).exists()
```

- [ ] **Step 2: Run archive tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: new schema-policy tests fail while existing archive tests remain diagnostic context.

- [ ] **Step 3: Implement export metadata and backup exclusion**

Add `case_db_schema_version` to manifest and return payload. Set `restore_policy.schema_migration="forward_only"`. In `_collect_case_files()`, skip only normalized case-relative paths matching `backups/schema/*.db` and include this exact manifest policy:

```python
"operational_exclusions": {
    "schema_migration_backups": "backups/schema/*.db",
    "reason": "operational recovery files are not Case Archive evidence",
}
```

Do not broaden hygiene exclusions to raw Evidence, command output, ordinary reports or Audit.

- [ ] **Step 4: Restore entirely in staging and activate atomically**

Build a staging portable home at `_restore_temp_root()/home/`, place the extracted Case at `_restore_temp_root()/home/cases/<case_id>`, and construct `RuntimePaths.from_home(staging_home)`. Keep the Case there through manifest/Evidence/path validation, `ensure_case_schema(staging_runtime, case_id)`, path rewrite and readability verification. Reject `manifest.case_db_schema_version > CURRENT_SCHEMA_VERSION`. Only after all checks and staging Audit succeed, atomically rename the staging Case directory to final `TRACEUSB_HOME/cases/<case_id>`. Return `migration.source_version`, `target_version`, `applied_versions`, backup refs and restore Audit ref. On failure clean the bounded staging home according to the existing restore cleanup policy and never create or overwrite the final Case.

- [ ] **Step 5: Run archive and migration tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py tests/test_case_migrations.py -q
Pop-Location
```

Expected: all selected tests pass, including existing zip-slip, conflict, path rewrite and Evidence integrity tests.

- [ ] **Step 6: Commit archive slice**

```powershell
git add backend/app/services/case_archive.py backend/tests/test_case_archive.py
git commit -m "feat: migrate restored case archives"
```

---

### Task 8: Portable Durable-Run Smoke And Packaging Coverage

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_smoke_portable_helpers.py`
- Modify only if required by a failing package inclusion test: `scripts/build_portable.ps1`

**Interfaces:**
- Produces the exact durable markers required by the approved spec.
- Must use synthetic/local deterministic fixtures and `deterministic_test`; no real MiniMax request and no command Tool.

- [ ] **Step 1: Add failing text-level smoke marker test**

```python
def test_smoke_portable_exposes_durable_investigation_markers():
    source = SMOKE_PATH.read_text(encoding="utf-8")
    expected = [
        "agent_run_id_present",
        "agent_run_persisted",
        "agent_run_status",
        "agent_run_steps_persisted",
        "agent_tool_calls_persisted",
        "agent_completed_call_not_repeated",
        "agent_plan_invalid_has_no_side_effect",
        "agent_evidence_gate_cross_case_rejected",
        "agent_case_schema_version",
        "agent_case_migration_backup_verified",
        "agent_run_no_key_leak",
    ]
    for marker in expected:
        assert marker in source
```

Add a package-source test asserting `app/db/migrations`, `app/domain`, and `app/application` are copied into the portable backend.

- [ ] **Step 2: Run smoke helper tests and verify RED**

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: FAIL because durable markers are absent.

- [ ] **Step 3: Extend portable smoke with a v0 fixture and durable probes**

Before the Agent Chat probe, create a Phase 0 case database fixture through existing public setup plus a test-only fixture helper bundled in the smoke script, call `/api/agent/chat`, then query `case.db` read-only. Calculate:

```python
agent_run_id_present = str(agent_chat.get("run_id", "")).startswith("AGRUN-")
agent_run_persisted = scalar(db_path, "SELECT COUNT(*) FROM investigation_runs WHERE run_id = ?", [agent_chat["run_id"]]) == 1
agent_run_status = scalar(db_path, "SELECT status FROM investigation_runs WHERE run_id = ?", [agent_chat["run_id"]])
agent_run_steps_persisted = scalar(db_path, "SELECT COUNT(*) FROM investigation_steps WHERE run_id = ?", [agent_chat["run_id"]]) > 0
agent_tool_calls_persisted = scalar(db_path, "SELECT COUNT(*) FROM agent_tool_calls WHERE run_id = ?", [agent_chat["run_id"]]) > 0
agent_case_schema_version = scalar(db_path, "SELECT MAX(version) FROM schema_migrations")
```

Use injected deterministic failure hooks already exposed for tests to prove invalid Plan produces no Tool side effects and cross-case Evidence is rejected. Call application-level resume/recovery through a small packaged smoke helper, then compare completed `tool_call_id` sets before/after to prove no repeat. Scan response, Run/Step/Call rows, Agent Turn artifact, migration sidecars, `audit.log` and reports for both the key name and configured key value.

- [ ] **Step 4: Emit and enforce exact marker values**

Add to the evidence result map and failure predicate:

```python
"agent_run_id_present": agent_run_id_present,
"agent_run_persisted": agent_run_persisted,
"agent_run_status": agent_run_status,
"agent_run_steps_persisted": agent_run_steps_persisted,
"agent_tool_calls_persisted": agent_tool_calls_persisted,
"agent_completed_call_not_repeated": agent_completed_call_not_repeated,
"agent_plan_invalid_has_no_side_effect": agent_plan_invalid_has_no_side_effect,
"agent_evidence_gate_cross_case_rejected": agent_evidence_gate_cross_case_rejected,
"agent_case_schema_version": agent_case_schema_version,
"agent_case_migration_backup_verified": agent_case_migration_backup_verified,
"agent_run_no_key_leak": agent_run_no_key_leak,
```

Required values are `True`, `completed`, positive persisted counts, schema version `1`, verified SHA256 backup, and no key leak. Preserve all existing smoke markers and cleanup containment checks.

- [ ] **Step 5: Run smoke helper and focused Agent tests and verify GREEN**

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py tests/test_api_agent.py tests/test_investigation_coordinator.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 6: Commit smoke slice**

```powershell
git add scripts/smoke_portable.py backend/tests/test_smoke_portable_helpers.py scripts/build_portable.ps1
git commit -m "test: add durable investigation smoke"
```

If `scripts/build_portable.ps1` is unchanged, omit it from `git add` and verify the commit contains only the two smoke files.

---

### Task 9: Full Verification, Canonical Docs, And Phase 1 Evidence Freeze

**Files:**
- Modify: `docs/design/25_AGENT_ARCHITECTURE.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Modify: `docs/dev/CURRENT_STATE.md`
- Modify: `docs/dev/ROADMAP.md`
- Verification artifacts only under existing ignored `logs/release_checkpoints/` paths

**Interfaces:**
- Consumes all prior tasks.
- Produces no new runtime capability; records only observed verification evidence and deferred gaps.

- [ ] **Step 1: Run the focused backend suite**

```powershell
Push-Location backend
python -m pytest `
  tests/test_case_migrations.py `
  tests/test_investigation_domain.py `
  tests/test_investigation_store.py `
  tests/test_case_snapshot.py `
  tests/test_evidence_gate.py `
  tests/test_investigation_planner.py `
  tests/test_investigation_tools.py `
  tests/test_investigation_coordinator.py `
  tests/test_agent_coordinator.py `
  tests/test_api_agent.py `
  tests/test_case_archive.py `
  tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all selected tests pass. Record exact count/warnings from output; do not estimate.

- [ ] **Step 2: Run full backend, frontend compatibility and docs governance**

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\check_docs_governance.py
```

Expected: backend full suite passes; frontend UI-state passes; production build exits 0; docs governance reports every check `pass`. Record exact counts and existing warnings.

- [ ] **Step 3: Build embedded portable package and run local smoke**

```powershell
$stamp = Get-Date -Format 'yyyyMMddTHHmmssZ'
$evidenceRoot = "logs\release_checkpoints\phase1-durable-run\$stamp"
New-Item -ItemType Directory -Force -Path $evidenceRoot | Out-Null

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_portable.ps1 `
  -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> "$evidenceRoot\build-portable.txt"

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260712-DURABLE-SMOKE *> "$evidenceRoot\portable-smoke.txt"
```

Expected: both commands exit 0 and `portable-smoke.txt` contains every exact durable marker from Task 8 with accepted values.

- [ ] **Step 4: Run relocation and extracted-package smoke**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\smoke_relocation.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -CaseId CASE-20260712-DURABLE-RELOC `
  -OutputPath "$evidenceRoot\relocation-smoke.txt"

$checkpoint = Get-ChildItem -LiteralPath logs\release_checkpoints -Filter checkpoint.json -File -Recurse |
  Sort-Object LastWriteTimeUtc -Descending |
  Select-Object -First 1 -ExpandProperty FullName
if (-not $checkpoint) {
  throw "No release checkpoint.json exists under logs/release_checkpoints."
}

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\package_release.ps1 `
  -SourceHome dist\TraceUSB-portable `
  -ReleaseName "TraceUSB-Phase1-Durable-$stamp" `
  -CheckpointPath $checkpoint `
  -CaseId CASE-20260712-DURABLE-PKG *> "$evidenceRoot\release-package.txt"
```

Expected: relocation output contains `relocation_smoke_status=pass` and no source-path residue; package output contains `release_package_status=pass` and `release_extract_smoke_status=pass`. Record the exact resolved `$checkpoint` path; absence of a checkpoint is a hard failure and must not be replaced with a fabricated result.

- [ ] **Step 5: Update canonical architecture and status docs with observed facts**

Update `25_AGENT_ARCHITECTURE.md` so it states: durable Run/Step/ToolCall core is implemented; `scenario_load` is compatibility bootstrap; five limited tools are durable; `resumed` is Audit-only; no public Run API/SSE/command Tool yet. Remove old statements that durable Run is deferred.

Add one Phase 1 Durable InvestigationRun section to the status/current-state/roadmap docs using exact command results and log paths from Steps 1–4. Include these boundaries verbatim:

```text
Phase 1 proves the durable investigation core, not the complete AI-controlled investigation loop.
No SSE, Run history UI, public Run API, command Tool, Outbox, Process Supervisor, real SSD or cross-host evidence is claimed.
Simulated-media and relocation smoke are not real SSD validation.
```

Do not write pass counts until the corresponding command has completed successfully.

- [ ] **Step 6: Run docs, secret and scope sanity checks**

```powershell
python scripts\check_docs_governance.py
git diff --check
rg -n "Durable InvestigationRun|outcome_unknown|deterministic_no_key|Simulated-media" `
  docs/design/25_AGENT_ARCHITECTURE.md `
  docs/design/22_P0_STATUS_MATRIX.md `
  docs/dev/CURRENT_STATE.md `
  docs/dev/ROADMAP.md
rg -n "MiniMax_API_KEY=" docs backend/app scripts
```

Expected: governance and diff checks pass; durable/deferred text is present; the final `rg` finds no committed secret assignment. References to the environment variable name as configuration documentation are allowed, but no value may follow `=`.

- [ ] **Step 7: Commit evidence-backed documentation**

```powershell
git add docs/design/25_AGENT_ARCHITECTURE.md docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md docs/dev/ROADMAP.md
git commit -m "docs: record durable investigation verification"
```

- [ ] **Step 8: Run final current-branch verification gate**

```powershell
git status --short
git diff --check
Push-Location backend
python -m pytest -q
Pop-Location
Push-Location frontend
npm run test:ui-state
Pop-Location
python scripts\check_docs_governance.py
```

Expected: working tree clean except ignored verification artifacts; `git diff --check` exits 0; full backend and UI-state tests pass; docs governance passes. Report exact fresh output, branch HEAD, commits, and residual risks.

## Final Acceptance Checklist

- [ ] Existing `/api/agent/chat` request and response fields remain compatible and additive `run_id` is present.
- [ ] Explicit valid built-in scenario bootstrap remains compatible without becoming a durable Planner Tool.
- [ ] Phase 0 DB upgrades v0→v1 with verified backup, checksum ledger, rollback behavior and preserved P0 rows.
- [ ] New Case DB starts at v1 without a pre-v1 backup.
- [ ] Run/Step/ToolCall reconstruct from SQLite and completed ToolCall does not repeat after resume/recovery.
- [ ] Invalid/unknown MiniMax Plan persists `planning_failed` with zero Tool side effects and no silent fallback.
- [ ] No-key and test deterministic modes are explicit and never represented as MiniMax.
- [ ] Fake/cross-case/unrecoverable Evidence cannot support a confirmed claim.
- [ ] Single Run cannot exceed 10 planned Steps; retries create attempts, not new Steps.
- [ ] Archive restore migrates in staging and activates only after validation/migration success; newer schema archive is rejected.
- [ ] Durable modules and migration registry are present in portable, relocated and extracted packages.
- [ ] Key name/value do not appear in UI, response, Run rows, ToolCall rows, Audit, Artifact, report or diagnostic sidecar.
- [ ] Canonical docs distinguish local/simulated evidence from real SSD/cross-host evidence and keep Phase 2–4 deferred.

## Execution Handoff

The user previously selected **Subagent-Driven**. Execute Tasks 1–9 strictly in order with `superpowers:subagent-driven-development`: one fresh implementer per task, then a spec-compliance review and a code-quality review before the task commit is accepted. Do not dispatch Tasks that touch shared core files concurrently.
