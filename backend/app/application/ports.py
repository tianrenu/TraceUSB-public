from datetime import datetime
from threading import Event
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    CaseSnapshot,
    CreateRun,
    EvidenceGateStatus,
    GateResult,
    InvestigationRun,
    InvestigationRunAggregate,
    InvestigationStep,
    PlanDraft,
    CreateRuntimeRun,
    RuntimeCallClaim,
    RuntimeOwnerLease,
    RuntimeToolCallCorrelation,
    RunStatus,
    ToolCall,
    ToolManifest,
    ToolOutcome,
)


RecoveryDecision = Literal["completed", "retry_safe", "failed", "unresolved"]


class PlannerPort(Protocol):
    async def plan(
        self,
        snapshot: CaseSnapshot,
        goal: str,
        registry_manifest: list[ToolManifest],
        max_steps: int,
    ) -> PlanDraft: ...


class RunStorePort(Protocol):
    def create_run(self, request: CreateRun) -> InvestigationRun: ...
    def save_plan(self, run_id: str, case_id: str, plan: PlanDraft) -> list[InvestigationStep]: ...
    def claim_step(self, case_id: str, run_id: str, step_id: str, owner_instance_id: str) -> ToolCall: ...
    def complete_call(
        self,
        case_id: str,
        tool_call_id: str,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
    ) -> None: ...
    def fail_call(self, case_id: str, tool_call_id: str, error_code: str, error_detail: str) -> None: ...
    def block_call(
        self,
        case_id: str,
        tool_call_id: str,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
    ) -> None: ...
    def mark_call_outcome_unknown(self, case_id: str, tool_call_id: str, error_code: str) -> None: ...
    def transition_run(
        self,
        case_id: str,
        run_id: str,
        target: RunStatus,
        *,
        error_code: str = "",
        error_detail: str = "",
    ) -> InvestigationRun: ...
    def get_run(self, case_id: str, run_id: str) -> InvestigationRunAggregate: ...
    def reconcile_call(
        self,
        case_id: str,
        tool_call_id: str,
        decision: RecoveryDecision,
    ) -> InvestigationRunAggregate: ...
    def recover_expired(self, case_id: str, now: datetime) -> list[str]: ...
    def resume_blocked_step(
        self,
        case_id: str,
        run_id: str,
        step_id: str,
        evidence_ids: list[str],
    ) -> InvestigationRunAggregate: ...


class RuntimeProjectionStorePort(Protocol):
    runtime: RuntimePaths

    def remember_secret_values(self, secret_values: tuple[str, ...]) -> None: ...
    def get_run(self, case_id: str, run_id: str) -> InvestigationRunAggregate: ...
    def create_runtime_run(self, request: CreateRuntimeRun) -> InvestigationRun: ...
    def acquire_runtime_owner(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        *,
        owner_observed_pid: int | None = None,
        now: datetime | None = None,
    ) -> RuntimeOwnerLease: ...
    def bind_runtime_turn(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        runtime_thread_id: str,
        runtime_turn_id: str,
        *,
        now: datetime | None = None,
    ) -> InvestigationRun: ...
    def renew_runtime_owner(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeOwnerLease: ...
    def ensure_runtime_call(
        self,
        correlation: RuntimeToolCallCorrelation,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim: ...
    def observe_runtime_call(
        self,
        correlation: RuntimeToolCallCorrelation,
    ) -> RuntimeCallClaim | None: ...
    def mark_runtime_call_running(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim: ...
    def complete_runtime_call(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
        now: datetime | None = None,
    ) -> ToolOutcome: ...
    def retry_runtime_read_call(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim: ...
    def reconcile_runtime_call_completed(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
        now: datetime | None = None,
    ) -> RuntimeCallClaim: ...
    def reconcile_runtime_command(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim: ...
    def interrupt_runtime_run(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        error_code: str,
        error_detail: str = "",
        now: datetime | None = None,
    ) -> InvestigationRun: ...
    def finalize_runtime_run(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        target_status: RunStatus,
        terminal_artifact_rel_path: str,
        terminal_artifact_sha256: str,
        *,
        error_code: str = "",
        error_detail: str = "",
        now: datetime | None = None,
    ) -> InvestigationRun: ...
    def recover_expired_runtime_owners(
        self,
        case_id: str,
        *,
        now: datetime,
    ) -> list[str]: ...
    def get_runtime_outcome(self, case_id: str, tool_call_id: str) -> ToolOutcome | None: ...


class SnapshotReaderPort(Protocol):
    def read(self, case_id: str, run_id: str | None = None) -> CaseSnapshot: ...


class ToolRegistryPort(Protocol):
    @property
    def runtime(self) -> RuntimePaths: ...

    def manifest(self) -> list[ToolManifest]: ...
    def validate(self, tool_name: str, tool_version: str, arguments: dict[str, Any]) -> BaseModel: ...
    def execute(
        self,
        tool_name: str,
        tool_version: str,
        case_id: str,
        arguments: BaseModel,
        *,
        runtime_tool_call_id: str | None = None,
        runtime_run_id: str | None = None,
        runtime_secret_values: tuple[str, ...] = (),
        tool_cancellation: Event | None = None,
    ) -> ToolOutcome: ...


class EvidenceGatePort(Protocol):
    def evaluate(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> GateResult: ...


class AuditPort(Protocol):
    def append(self, case_id: str, action_type: str, details: dict[str, Any]) -> str | None: ...


__all__ = [
    "AuditPort",
    "EvidenceGatePort",
    "PlannerPort",
    "RecoveryDecision",
    "RunStorePort",
    "RuntimeProjectionStorePort",
    "SnapshotReaderPort",
    "ToolRegistryPort",
]
