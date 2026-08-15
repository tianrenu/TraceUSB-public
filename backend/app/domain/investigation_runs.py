from __future__ import annotations

from datetime import datetime
from enum import Enum, StrEnum
import hashlib
import json
import math
import re
from typing import Any, Iterable, Literal, Mapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


MAX_TEXT_CHARS = 4_000
MAX_ERROR_CHARS = 2_000
MAX_ITEMS = 100
MAX_SNAPSHOT_ITEMS = 200
MAX_NESTING_DEPTH = 8
SECRET_KEY_NAME = "MiniMax_API_KEY"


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


class ToolCategory(StrEnum):
    READ = "read"
    WRITE_ARTIFACT = "write_artifact"
    WRITE_CASE = "write_case"
    COMMAND = "command"


class EvidenceGateStatus(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    PASSED = "passed"
    DOWNGRADED = "downgraded"
    REJECTED = "rejected"


class ClaimClassification(StrEnum):
    ADVISORY = "advisory"
    HYPOTHESIS = "hypothesis"
    CONFIRMED = "confirmed"


class PlannerMode(StrEnum):
    MINIMAX = "minimax"
    DETERMINISTIC_NO_KEY = "deterministic_no_key"
    DETERMINISTIC_TEST = "deterministic_test"
    CODEX_RUNTIME = "codex_runtime"


class RuntimeCallDecision(StrEnum):
    EXECUTE = "execute"
    REPLAY_COMPLETED = "replay_completed"
    BUSY = "busy"
    UNRESOLVED = "unresolved"
    MAX_STEPS_REACHED = "max_steps_reached"


class InvalidTransition(ValueError):
    pass


RUN_TRANSITIONS: Mapping[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset({RunStatus.PLANNING, RunStatus.CANCELLED}),
    RunStatus.PLANNING: frozenset({RunStatus.RUNNING, RunStatus.PLANNING_FAILED, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_INPUT,
            RunStatus.INTERRUPTED,
            RunStatus.COMPLETED,
            RunStatus.MAX_STEPS_REACHED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.WAITING_INPUT: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.INTERRUPTED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
}

STEP_TRANSITIONS: Mapping[StepStatus, frozenset[StepStatus]] = {
    StepStatus.PLANNED: frozenset({StepStatus.READY, StepStatus.CANCELLED}),
    StepStatus.READY: frozenset({StepStatus.RUNNING, StepStatus.CANCELLED}),
    StepStatus.RUNNING: frozenset(
        {
            StepStatus.COMPLETED,
            StepStatus.BLOCKED,
            StepStatus.FAILED,
            StepStatus.CANCELLED,
            StepStatus.OUTCOME_UNKNOWN,
        }
    ),
    StepStatus.BLOCKED: frozenset({StepStatus.READY, StepStatus.CANCELLED}),
    StepStatus.OUTCOME_UNKNOWN: frozenset({StepStatus.READY, StepStatus.COMPLETED, StepStatus.FAILED}),
}

TOOL_CALL_TRANSITIONS: Mapping[ToolCallStatus, frozenset[ToolCallStatus]] = {
    ToolCallStatus.PLANNED: frozenset({ToolCallStatus.VALIDATED, ToolCallStatus.CANCELLED}),
    ToolCallStatus.VALIDATED: frozenset({ToolCallStatus.RUNNING, ToolCallStatus.CANCELLED}),
    ToolCallStatus.RUNNING: frozenset(
        {
            ToolCallStatus.COMPLETED,
            ToolCallStatus.BLOCKED,
            ToolCallStatus.FAILED,
            ToolCallStatus.TIMED_OUT,
            ToolCallStatus.CANCELLED,
            ToolCallStatus.OUTCOME_UNKNOWN,
        }
    ),
    ToolCallStatus.BLOCKED: frozenset({ToolCallStatus.CANCELLED}),
}

_POLICY_GATED_STEP_TRANSITIONS = frozenset(
    {
        (StepStatus.BLOCKED, StepStatus.READY),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.READY),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.COMPLETED),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.FAILED),
    }
)


def transition_run(current: RunStatus, target: RunStatus) -> RunStatus:
    current_status = _coerce_status(RunStatus, current)
    target_status = _coerce_status(RunStatus, target)
    if target_status not in RUN_TRANSITIONS.get(current_status, frozenset()):
        raise InvalidTransition(f"Invalid Run transition: {current_status.value} -> {target_status.value}")
    return target_status


def transition_step(
    current: StepStatus,
    target: StepStatus,
    *,
    via_reconciliation: bool = False,
) -> StepStatus:
    _require_bool("via_reconciliation", via_reconciliation)
    current_status = _coerce_status(StepStatus, current)
    target_status = _coerce_status(StepStatus, target)
    transition = (current_status, target_status)
    if target_status not in STEP_TRANSITIONS.get(current_status, frozenset()):
        raise InvalidTransition(f"Invalid Step transition: {current_status.value} -> {target_status.value}")
    if transition in _POLICY_GATED_STEP_TRANSITIONS and not via_reconciliation:
        raise InvalidTransition("Step recovery transition requires an explicit resume/reconciliation policy.")
    return target_status


def transition_tool_call(current: ToolCallStatus, target: ToolCallStatus) -> ToolCallStatus:
    current_status = _coerce_status(ToolCallStatus, current)
    target_status = _coerce_status(ToolCallStatus, target)
    if target_status not in TOOL_CALL_TRANSITIONS.get(current_status, frozenset()):
        raise InvalidTransition(f"Invalid ToolCall transition: {current_status.value} -> {target_status.value}")
    return target_status


def terminal_call_status(
    category: ToolCategory,
    *,
    timed_out: bool,
    side_effect_absence_proven: bool,
) -> ToolCallStatus:
    _require_bool("timed_out", timed_out)
    _require_bool("side_effect_absence_proven", side_effect_absence_proven)
    _coerce_status(ToolCategory, category)
    if not timed_out:
        return ToolCallStatus.COMPLETED
    if side_effect_absence_proven:
        return ToolCallStatus.TIMED_OUT
    return ToolCallStatus.OUTCOME_UNKNOWN


def canonical_json(value: Any) -> str:
    return json.dumps(_jsonable(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def make_idempotency_key(
    case_id: str,
    run_id: str,
    step_id: str,
    tool_name: str,
    tool_version: str,
    arguments: dict[str, Any],
) -> str:
    identity = {
        "case_id": case_id,
        "run_id": run_id,
        "step_id": step_id,
        "tool_name": tool_name,
        "tool_version": tool_version,
        "arguments": arguments,
    }
    return hashlib.sha256(canonical_json(identity).encode("utf-8")).hexdigest()


def runtime_command_id(tool_call_id: str) -> str:
    """Return the deterministic Command identity for one durable runtime attempt."""

    if type(tool_call_id) is not str or not tool_call_id or len(tool_call_id) > 256:
        raise ValueError("tool_call_id must be a bounded non-empty string.")
    return f"CMD-AGENT-{hashlib.sha256(tool_call_id.encode('utf-8')).hexdigest()[:24]}"


def sanitize_bounded(value: Any, *, secret_values: Iterable[str] = ()) -> Any:
    secrets = tuple(sorted({str(item) for item in secret_values if str(item)}, key=len, reverse=True))
    return _sanitize(value, secrets=secrets, depth=0)


def _ordered_unique_strings(value: Any) -> list[str]:
    if type(value) is not list:
        raise ValueError("Expected a list of strings.")
    if len(value) > MAX_ITEMS:
        raise ValueError("String list exceeds the maximum item count.")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if type(item) is not str:
            raise ValueError("List items must be strings.")
        if not item or len(item) > 256:
            raise ValueError("String reference must contain 1 to 256 characters.")
        if item not in seen:
            result.append(item)
            seen.add(item)
    return result


def _ordered_unique_values(value: Any) -> list[Any]:
    if type(value) is not list:
        raise ValueError("Expected a list.")
    if len(value) > MAX_ITEMS:
        raise ValueError("List exceeds the maximum item count.")
    result: list[Any] = []
    seen: set[str] = set()
    for item in value:
        identity = canonical_json(item)
        if identity not in seen:
            result.append(item)
            seen.add(identity)
    return result


def _validate_json_mapping(value: Any) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValueError("Expected a JSON object.")
    _validate_bounded_json(value, depth=0)
    return value


def _validate_snapshot_mapping_list(value: Any) -> list[dict[str, Any]]:
    if type(value) is not list:
        raise ValueError("Expected a list of JSON objects.")
    if len(value) > MAX_SNAPSHOT_ITEMS:
        raise ValueError("Snapshot section exceeds 200 items.")
    for item in value:
        if type(item) is not dict:
            raise ValueError("Snapshot section items must be JSON objects.")
        _validate_bounded_json(item, depth=0)
    return value


def _validate_truncated_counts(value: Any) -> dict[str, int]:
    if type(value) is not dict or len(value) > MAX_ITEMS:
        raise ValueError("Truncation counts must be a bounded object.")
    for key, count in value.items():
        if type(key) is not str or not key or len(key) > 256:
            raise ValueError("Truncation count keys must be bounded strings.")
        if type(count) is not int or count < 0:
            raise ValueError("Truncation counts must be non-negative strict integers.")
    return value


def _strict_literal_ten(value: Any) -> int:
    if type(value) is not int or value != 10:
        raise ValueError("max_steps must be the strict integer literal 10.")
    return value


def _require_bool(name: str, value: Any) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{name} must be a bool.")
    return value


def _validate_bounded_json(value: Any, *, depth: int) -> None:
    if depth > MAX_NESTING_DEPTH:
        raise ValueError("JSON value exceeds the maximum nesting depth.")
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite.")
        return
    if type(value) is str:
        if len(value) > MAX_TEXT_CHARS:
            raise ValueError("JSON string exceeds the maximum length.")
        return
    if type(value) is list:
        if len(value) > MAX_ITEMS:
            raise ValueError("JSON list exceeds the maximum item count.")
        for item in value:
            _validate_bounded_json(item, depth=depth + 1)
        return
    if type(value) is dict:
        if len(value) > MAX_ITEMS:
            raise ValueError("JSON object exceeds the maximum item count.")
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("JSON object keys must be strings.")
            if not key or len(key) > 256:
                raise ValueError("JSON object keys must contain 1 to 256 characters.")
            _validate_bounded_json(item, depth=depth + 1)
        return
    raise ValueError("Value is not a supported JSON type.")


def _timezone_aware(value: datetime | None) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError("Timestamp must be timezone-aware.")
    return value


def _canonical_owner_uuid(value: str) -> str:
    try:
        parsed = UUID(value)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Runtime owner identity must be a UUID.") from None
    canonical = str(parsed)
    if value.lower() != canonical:
        raise ValueError("Runtime owner identity must use canonical UUID text.")
    return canonical


class DomainModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ArtifactRef(DomainModel):
    kind: str = Field(min_length=1, max_length=128)
    rel_path: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")

    _portable_rel_path = field_validator("rel_path")(
        lambda value: _validate_portable_rel_path(value)
    )


class SideEffects(DomainModel):
    writes_case_db: bool = Field(default=False, strict=True)
    writes_files: bool = Field(default=False, strict=True)
    writes_audit: bool = Field(default=False, strict=True)
    calls_llm: bool = Field(default=False, strict=True)
    executes_command: bool = Field(default=False, strict=True)


class Claim(DomainModel):
    claim_id: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    classification: ClaimClassification = ClaimClassification.ADVISORY
    evidence_ids: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    source_tool_call_id: str = Field(min_length=1, max_length=256)

    _dedupe_evidence = field_validator("evidence_ids", mode="before")(_ordered_unique_strings)


class Blocker(DomainModel):
    code: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    required_evidence: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)

    _dedupe_required = field_validator("required_evidence", mode="before")(_ordered_unique_strings)


class ToolOutcome(DomainModel):
    status: ToolCallStatus
    summary: str = Field(default="", max_length=MAX_TEXT_CHARS)
    details: dict[str, Any] = Field(default_factory=dict)
    claims: list[Claim] = Field(default_factory=list, max_length=MAX_ITEMS)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    artifact_refs: list[ArtifactRef] = Field(default_factory=list, max_length=MAX_ITEMS)
    audit_refs: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    blockers: list[Blocker] = Field(default_factory=list, max_length=MAX_ITEMS)
    side_effects: SideEffects = Field(default_factory=SideEffects)
    error_code: str = Field(default="", max_length=256)
    error_detail: str = Field(default="", max_length=MAX_ERROR_CHARS)

    _dedupe_evidence = field_validator("evidence_refs", mode="before")(_ordered_unique_strings)
    _dedupe_audit = field_validator("audit_refs", mode="before")(_ordered_unique_strings)
    _dedupe_artifacts = field_validator("artifact_refs", mode="before")(_ordered_unique_values)
    _bound_details = field_validator("details", mode="before")(_validate_json_mapping)


class GateResult(DomainModel):
    status: EvidenceGateStatus
    outcome: ToolOutcome
    warnings: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)

    _dedupe_warnings = field_validator("warnings", mode="before")(_ordered_unique_strings)
    _dedupe_evidence = field_validator("evidence_refs", mode="before")(_ordered_unique_strings)


class ToolManifest(DomainModel):
    name: str = Field(min_length=1, max_length=256)
    version: str = Field(min_length=1, max_length=128)
    category: ToolCategory
    description: str = Field(default="", max_length=MAX_TEXT_CHARS)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    side_effects: SideEffects = Field(default_factory=SideEffects)
    idempotency_policy: str = Field(default="", max_length=MAX_TEXT_CHARS)
    evidence_policy: str = Field(default="", max_length=MAX_TEXT_CHARS)
    audit_policy: str = Field(default="", max_length=MAX_TEXT_CHARS)

    _bound_input = field_validator("input_schema", mode="before")(_validate_json_mapping)
    _bound_output = field_validator("output_schema", mode="before")(_validate_json_mapping)


class PlanStepDraft(DomainModel):
    client_step_key: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    tool_name: str = Field(min_length=1, max_length=256)
    tool_version: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, max_length=10)

    _bound_arguments = field_validator("arguments", mode="before")(_validate_json_mapping)
    _dedupe_dependencies = field_validator("depends_on", mode="before")(_ordered_unique_strings)


class PlanDraft(DomainModel):
    goal_summary: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    steps: list[PlanStepDraft] = Field(min_length=1, max_length=10)
    stop_reason: str = Field(default="", max_length=MAX_TEXT_CHARS)


class CaseSnapshot(DomainModel):
    case_id: str = Field(min_length=1, max_length=256)
    schema_version: Literal["traceusb.case_snapshot.v1"] = "traceusb.case_snapshot.v1"
    case_db_schema_version: int = Field(ge=0, strict=True)
    case_metadata: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    artifacts: list[ArtifactRef] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    graph_nodes: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    graph_edges: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    tasks: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    blockers: list[Blocker] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    commands: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SNAPSHOT_ITEMS)
    notebook_summary: str = Field(default="", max_length=MAX_TEXT_CHARS)
    investigation_status: str = Field(default="", max_length=MAX_TEXT_CHARS)
    current_run: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    truncated_counts: dict[str, int] = Field(default_factory=dict)

    _bound_case = field_validator("case_metadata", "current_run", mode="before")(_validate_json_mapping)
    _bound_evidence = field_validator("evidence", "graph_nodes", "graph_edges", "tasks", "commands", mode="before")(_validate_snapshot_mapping_list)
    _dedupe_warnings = field_validator("warnings", mode="before")(_ordered_unique_strings)
    _strict_truncated_counts = field_validator("truncated_counts", mode="before")(_validate_truncated_counts)


class CreateRun(DomainModel):
    case_id: str = Field(min_length=1, max_length=256)
    goal: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    planner_mode: PlannerMode
    fallback_reason: str = Field(default="", max_length=MAX_TEXT_CHARS)
    bootstrap_refs: dict[str, Any] = Field(default_factory=dict)
    owner_instance_id: str = Field(default="traceusb-local", min_length=1, max_length=256)
    max_steps: Literal[10] = 10

    _bound_bootstrap = field_validator("bootstrap_refs", mode="before")(_validate_json_mapping)
    _strict_max_steps = field_validator("max_steps", mode="before")(_strict_literal_ten)


class CreateRuntimeRun(DomainModel):
    case_id: str = Field(min_length=1, max_length=256)
    goal: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    bootstrap_refs: dict[str, Any] = Field(default_factory=dict)
    max_steps: Literal[10] = 10

    _bound_bootstrap = field_validator("bootstrap_refs", mode="before")(_validate_json_mapping)
    _strict_max_steps = field_validator("max_steps", mode="before")(_strict_literal_ten)


class RuntimeOwnerLease(DomainModel):
    case_id: str = Field(min_length=1, max_length=256)
    run_id: str = Field(min_length=1, max_length=256)
    owner_instance_id: str = Field(min_length=36, max_length=36)
    owner_generation: int = Field(ge=1, strict=True)
    owner_observed_pid: int | None = Field(default=None, ge=1, strict=True)
    lease_expires_at: datetime

    _canonical_owner = field_validator("owner_instance_id")(_canonical_owner_uuid)
    _aware_expiry = field_validator("lease_expires_at")(_timezone_aware)


class RuntimeToolCallCorrelation(DomainModel):
    case_id: str = Field(min_length=1, max_length=256)
    run_id: str = Field(min_length=1, max_length=256)
    runtime_thread_id: str = Field(min_length=1, max_length=256)
    runtime_turn_id: str = Field(min_length=1, max_length=256)
    runtime_call_id: str = Field(min_length=1, max_length=256)
    tool_name: str = Field(min_length=1, max_length=256)
    tool_version: str = Field(min_length=1, max_length=128)
    category: ToolCategory
    arguments: dict[str, Any] = Field(default_factory=dict)

    _bound_arguments = field_validator("arguments", mode="before")(_validate_json_mapping)

    @property
    def input_sha256(self) -> str:
        return hashlib.sha256(canonical_json(self.arguments).encode("utf-8")).hexdigest()


class RuntimeCallClaim(DomainModel):
    decision: RuntimeCallDecision
    run_id: str = Field(min_length=1, max_length=256)
    runtime_call_id: str = Field(min_length=1, max_length=256)
    step_id: str = Field(default="", max_length=256)
    tool_call_id: str = Field(default="", max_length=256)
    attempt_no: int = Field(default=0, ge=0, strict=True)
    owner_instance_id: str = Field(min_length=36, max_length=36)
    owner_generation: int = Field(ge=1, strict=True)
    outcome: ToolOutcome | None = None
    error_code: str = Field(default="", max_length=256)

    _canonical_owner = field_validator("owner_instance_id")(_canonical_owner_uuid)


class InvestigationRun(DomainModel):
    run_id: str = Field(min_length=1, max_length=256)
    case_id: str = Field(min_length=1, max_length=256)
    goal: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    status: RunStatus
    planner_mode: PlannerMode
    fallback_reason: str = Field(default="", max_length=MAX_TEXT_CHARS)
    bootstrap_refs: dict[str, Any] = Field(default_factory=dict)
    plan_revision: int = Field(default=1, ge=1, strict=True)
    max_steps: Literal[10] = 10
    completed_step_count: int = Field(default=0, ge=0, le=10, strict=True)
    owner_instance_id: str = Field(default="", max_length=256)
    lease_expires_at: datetime | None = None
    runtime_thread_id: str = Field(default="", max_length=256)
    runtime_turn_id: str = Field(default="", max_length=256)
    owner_generation: int = Field(default=0, ge=0, strict=True)
    owner_observed_pid: int | None = Field(default=None, ge=1, strict=True)
    terminal_artifact_rel_path: str = Field(default="", max_length=MAX_TEXT_CHARS)
    terminal_artifact_sha256: str = Field(default="", max_length=64)
    terminal_audit_id: str = Field(default="", max_length=256)
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_code: str = Field(default="", max_length=256)
    error_detail: str = Field(default="", max_length=MAX_ERROR_CHARS)

    _bound_bootstrap = field_validator("bootstrap_refs", mode="before")(_validate_json_mapping)
    _strict_max_steps = field_validator("max_steps", mode="before")(_strict_literal_ten)
    _aware_datetimes = field_validator(
        "lease_expires_at", "created_at", "updated_at", "started_at", "finished_at"
    )(_timezone_aware)


class InvestigationStep(DomainModel):
    step_id: str = Field(min_length=1, max_length=256)
    run_id: str = Field(min_length=1, max_length=256)
    case_id: str = Field(min_length=1, max_length=256)
    plan_revision: int = Field(default=1, ge=1, strict=True)
    sequence: int = Field(ge=1, le=10, strict=True)
    title: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    tool_name: str = Field(min_length=1, max_length=256)
    tool_version: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, max_length=10)
    status: StepStatus
    idempotency_key: str = Field(min_length=1, max_length=128)
    runtime_call_id: str = Field(default="", max_length=256)
    result_summary: str = Field(default="", max_length=MAX_TEXT_CHARS)
    error_code: str = Field(default="", max_length=256)
    error_detail: str = Field(default="", max_length=MAX_ERROR_CHARS)
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    _bound_arguments = field_validator("arguments", mode="before")(_validate_json_mapping)
    _dedupe_dependencies = field_validator("depends_on", mode="before")(_ordered_unique_strings)
    _aware_datetimes = field_validator("created_at", "updated_at", "started_at", "finished_at")(_timezone_aware)


class ToolCall(DomainModel):
    tool_call_id: str = Field(min_length=1, max_length=256)
    run_id: str = Field(min_length=1, max_length=256)
    step_id: str = Field(min_length=1, max_length=256)
    case_id: str = Field(min_length=1, max_length=256)
    attempt_no: int = Field(ge=1, strict=True)
    tool_name: str = Field(min_length=1, max_length=256)
    tool_version: str = Field(min_length=1, max_length=128)
    category: ToolCategory
    status: ToolCallStatus
    idempotency_key: str = Field(min_length=1, max_length=128)
    input: dict[str, Any] = Field(default_factory=dict)
    input_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    result_summary: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    artifact_refs: list[ArtifactRef] = Field(default_factory=list, max_length=MAX_ITEMS)
    audit_refs: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    side_effects: SideEffects = Field(default_factory=SideEffects)
    evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE
    owner_instance_id: str = Field(default="", max_length=256)
    owner_generation: int = Field(default=0, ge=0, strict=True)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_code: str = Field(default="", max_length=256)
    error_detail: str = Field(default="", max_length=MAX_ERROR_CHARS)

    _bound_input = field_validator("input", "result_summary", mode="before")(_validate_json_mapping)
    _dedupe_evidence = field_validator("evidence_refs", mode="before")(_ordered_unique_strings)
    _dedupe_artifacts = field_validator("artifact_refs", mode="before")(_ordered_unique_values)
    _dedupe_audit = field_validator("audit_refs", mode="before")(_ordered_unique_strings)
    _aware_datetimes = field_validator("started_at", "finished_at")(_timezone_aware)


class InvestigationRunAggregate(DomainModel):
    run: InvestigationRun
    steps: list[InvestigationStep] = Field(default_factory=list, max_length=10)
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=MAX_ITEMS)


def _coerce_status(enum_type: type[StrEnum], value: Any):
    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        raise InvalidTransition(f"Unknown {enum_type.__name__}: {value!s}") from exc


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        if any(type(key) is not str for key in value):
            raise TypeError("Canonical JSON object keys must be strings.")
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_jsonable(item) for item in value), key=lambda item: canonical_json(item))
    return value


def _validate_portable_rel_path(value: str) -> str:
    if "\\" in value or value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("Artifact path must be a portable relative POSIX path.")
    segments = value.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        raise ValueError("Artifact path must be normalized and cannot traverse directories.")
    return value


def _sanitize(value: Any, *, secrets: tuple[str, ...], depth: int) -> Any:
    if depth >= MAX_NESTING_DEPTH:
        return "[truncated]"
    if isinstance(value, str):
        sanitized = re.sub(re.escape(SECRET_KEY_NAME), "[secret]", value, flags=re.IGNORECASE)
        for secret in secrets:
            sanitized = sanitized.replace(secret, "[secret]")
        return sanitized[:MAX_TEXT_CHARS]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= MAX_ITEMS:
                break
            clean_key = _sanitize(str(key), secrets=secrets, depth=depth + 1)
            clean_item = _sanitize(item, secrets=secrets, depth=depth + 1)
            result[clean_key] = clean_item
        return result
    if isinstance(value, (list, tuple)):
        return [_sanitize(item, secrets=secrets, depth=depth + 1) for item in value[:MAX_ITEMS]]
    if isinstance(value, (set, frozenset)):
        ordered = sorted(value, key=lambda item: repr(type(item)) + repr(item))[:MAX_ITEMS]
        return [_sanitize(item, secrets=secrets, depth=depth + 1) for item in ordered]
    if isinstance(value, BaseModel):
        return _sanitize(value.model_dump(mode="json"), secrets=secrets, depth=depth + 1)
    return _sanitize(str(value), secrets=secrets, depth=depth + 1)


__all__ = [
    "RUN_TRANSITIONS",
    "STEP_TRANSITIONS",
    "TOOL_CALL_TRANSITIONS",
    "ArtifactRef",
    "Blocker",
    "CaseSnapshot",
    "Claim",
    "ClaimClassification",
    "CreateRun",
    "CreateRuntimeRun",
    "EvidenceGateStatus",
    "GateResult",
    "InvalidTransition",
    "InvestigationRun",
    "InvestigationRunAggregate",
    "InvestigationStep",
    "PlanDraft",
    "PlanStepDraft",
    "PlannerMode",
    "RunStatus",
    "RuntimeCallClaim",
    "RuntimeCallDecision",
    "RuntimeOwnerLease",
    "RuntimeToolCallCorrelation",
    "SideEffects",
    "StepStatus",
    "ToolCall",
    "ToolCallStatus",
    "ToolCategory",
    "ToolManifest",
    "ToolOutcome",
    "canonical_json",
    "make_idempotency_key",
    "runtime_command_id",
    "sanitize_bounded",
    "terminal_call_status",
    "transition_run",
    "transition_step",
    "transition_tool_call",
]
