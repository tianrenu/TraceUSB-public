from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from threading import RLock
from typing import Any, Iterator
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session, select

from app.application.ports import RecoveryDecision, RunStorePort, RuntimeProjectionStorePort
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.migrations.runner import CaseDatabaseBusy, ensure_case_schema
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CaseRecord,
    CommandRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    InvestigationStepRecord,
    utc_now,
)
from app.db.session import create_sqlite_engine, create_sqlite_read_only_engine
from app.domain.investigation_runs import (
    ArtifactRef,
    CreateRuntimeRun,
    CreateRun,
    EvidenceGateStatus,
    InvestigationRun,
    InvestigationRunAggregate,
    InvestigationStep,
    MAX_ERROR_CHARS,
    PlanDraft,
    PlannerMode,
    InvalidTransition,
    RunStatus,
    RuntimeCallClaim,
    RuntimeCallDecision,
    RuntimeOwnerLease,
    RuntimeToolCallCorrelation,
    SideEffects,
    StepStatus,
    ToolCall,
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
    make_idempotency_key,
    runtime_command_id,
    sanitize_bounded,
    transition_run,
    transition_step,
    transition_tool_call,
)
from app.services.audit import (
    AuditMirrorError,
    mirror_existing_audit_event,
)
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.command_output_preview import build_command_output_preview
from app.services.runtime_cancellation import (
    CANCEL_DISPOSITION_AUDIT_ACTION,
    CANCEL_REQUEST_AUDIT_ACTION,
    cancel_disposition_audit_id,
    cancel_disposition_details,
    cancel_request_audit_id,
    cancel_request_details,
    validate_cancel_disposition_details,
    write_cancel_terminal_artifact,
)


MAX_SUMMARY_CHARS = 4_000
_RUNTIME_TERMINAL_AUDIT_ACTION = "agent.runtime.turn.finalized"

_TOOL_CATEGORIES = {
    # Task 5 的 Tool Registry validator 将成为权威入口；Task 3 只持久化封闭的 Phase 1 identity。
    ("case_status_read", "1.0.0"): ToolCategory.READ,
    ("evidence_search", "1.0.0"): ToolCategory.READ,
    ("notebook_summary", "1.0.0"): ToolCategory.READ,
    ("investigation_review_generate", "1.0.0"): ToolCategory.WRITE_ARTIFACT,
    ("final_report_draft_generate", "1.0.0"): ToolCategory.WRITE_ARTIFACT,
}

_ACTIVE_STEP_STATUSES = {StepStatus.RUNNING.value}
_ACTIVE_CALL_STATUSES = {
    ToolCallStatus.PLANNED.value,
    ToolCallStatus.VALIDATED.value,
    ToolCallStatus.RUNNING.value,
}
_TERMINAL_RUN_STATUSES = {
    RunStatus.COMPLETED,
    RunStatus.PLANNING_FAILED,
    RunStatus.MAX_STEPS_REACHED,
    RunStatus.FAILED,
    RunStatus.CANCELLED,
}
_MINIMAX_KEY_ASSIGNMENT = re.compile(
    r'''(?ix)\bMiniMax_API_KEY\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s;,]+)'''
)
_TRACEUSB_MCP_ASSIGNMENT = re.compile(
    r'''(?ix)\bTRACEUSB_MCP_[A-Z0-9_]+\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s;,]+)'''
)


class RunStoreError(RuntimeError):
    code = "run_store_error"


class RunNotFound(RunStoreError):
    code = "run_not_found"


class RunConflict(RunStoreError):
    code = "run_conflict"


class RunDataCorruption(RunStoreError):
    code = "run_data_corruption"


@dataclass(frozen=True, slots=True)
class RuntimeCancellationResult:
    run: InvestigationRun
    disposition: str
    request_audit_id: str = ""
    active_child_ids: tuple[str, ...] = ()
    active_side_effecting_child: bool = False
    disposition_audit_id: str = ""
    terminal_audit_id: str = ""
    terminal_artifact_rel_path: str = ""
    terminal_artifact_sha256: str = ""
    audit_refs: tuple[str, ...] = ()
    audit_mirror_status: str = "pass"


class _CancellationAlreadySettled(Exception):
    """Internal control flow for an exact duplicate cancellation adoption.

    The exception is raised only after the per-case ``BEGIN IMMEDIATE`` lock
    has re-read and validated an existing disposition.  ``_write_session``
    rolls back the read-only transaction and the caller mirrors the already
    committed Audit outside the lock.  This prevents a concurrent duplicate
    request from being reclassified as ``completed_race``.
    """

    def __init__(self, result: RuntimeCancellationResult):
        super().__init__("Runtime cancellation was already durably settled.")
        self.result = result


class SQLiteRunStore(RunStorePort):
    def __init__(self, runtime: RuntimePaths, *, lease_seconds: int = 60):
        if type(lease_seconds) is not int or lease_seconds <= 0:
            raise ValueError("lease_seconds must be a positive strict integer.")
        self.runtime = runtime
        self.lease_seconds = lease_seconds
        self._secret_values: tuple[str, ...] = ()
        self._secret_values_lock = RLock()

    def remember_secret_values(self, secret_values: tuple[str, ...]) -> None:
        """Retain Turn-scoped system secrets for every later durable write.

        The configured MiniMax key can rotate while a runtime Turn is alive.
        Store writes must therefore scrub both the current key and values that
        were authoritative earlier in the same Turn.
        """

        with self._secret_values_lock:
            self._secret_values = tuple(
                dict.fromkeys(
                    (
                        *self._secret_values,
                        *(
                            value
                            for value in secret_values
                            if type(value) is str and value
                        ),
                    )
                )
            )

    def create_run(self, request: CreateRun) -> InvestigationRun:
        if request.planner_mode is PlannerMode.CODEX_RUNTIME:
            raise RunConflict(
                "Codex runtime Runs must use the dedicated runtime projection store path."
            )
        with self._write_session(request.case_id) as session:
            case_record = session.exec(
                select(CaseRecord).where(CaseRecord.case_id == request.case_id)
            ).first()
            if case_record is None:
                raise RunNotFound("Case record was not found in the current Case database.")
            secrets = _session_secrets(session)
            now = utc_now()
            record = InvestigationRunRecord(
                run_id=f"AGRUN-{uuid4().hex}",
                case_id=request.case_id,
                goal=_bounded_persistence_text(request.goal, MAX_SUMMARY_CHARS, secrets),
                status=RunStatus.CREATED.value,
                planner_mode=request.planner_mode.value,
                fallback_reason=_bounded_persistence_text(
                    request.fallback_reason,
                    MAX_SUMMARY_CHARS,
                    secrets,
                ),
                bootstrap_refs_json=canonical_json(
                    _sanitize_for_persistence(request.bootstrap_refs, secrets)
                ),
                max_steps=request.max_steps,
                owner_instance_id=_bounded_persistence_text(
                    request.owner_instance_id,
                    256,
                    secrets,
                ),
                created_at=now,
                updated_at=now,
            )
            session.add(record)
            session.flush()
            return _rebuild_run(record)

    def save_plan(self, run_id: str, case_id: str, plan: PlanDraft) -> list[InvestigationStep]:
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            if RunStatus(run.status) is not RunStatus.PLANNING:
                raise RunConflict("Plan may only be saved while the Run is planning.")
            existing = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == case_id,
                    InvestigationStepRecord.run_id == run_id,
                )
            ).first()
            if existing is not None:
                raise RunConflict("Run already has a persisted plan.")
            if len(plan.steps) > run.max_steps:
                raise RunConflict("Plan exceeds the Run step limit.")

            client_keys = [step.client_step_key for step in plan.steps]
            if len(client_keys) != len(set(client_keys)):
                raise RunConflict("Plan contains duplicate client step keys.")
            known_keys = set(client_keys)
            for draft in plan.steps:
                if any(dependency not in known_keys for dependency in draft.depends_on):
                    raise RunConflict("Plan contains an unknown dependency.")

            step_ids = {key: f"AGSTEP-{uuid4().hex}" for key in client_keys}
            secrets = _session_secrets(session)
            now = utc_now()
            records: list[InvestigationStepRecord] = []
            for index, draft in enumerate(plan.steps, start=1):
                _tool_category(draft.tool_name, draft.tool_version)
                step_id = step_ids[draft.client_step_key]
                arguments = _sanitize_for_persistence(draft.arguments, secrets)
                initial_status = StepStatus.PLANNED
                if index == 1:
                    initial_status = transition_step(StepStatus.PLANNED, StepStatus.READY)
                record = InvestigationStepRecord(
                    step_id=step_id,
                    run_id=run_id,
                    case_id=case_id,
                    plan_revision=run.plan_revision,
                    sequence=index,
                    title=_bounded_persistence_text(draft.title, MAX_SUMMARY_CHARS, secrets),
                    tool_name=draft.tool_name,
                    tool_version=draft.tool_version,
                    arguments_json=canonical_json(arguments),
                    depends_on_json=canonical_json([step_ids[value] for value in draft.depends_on]),
                    status=initial_status.value,
                    idempotency_key=make_idempotency_key(
                        case_id,
                        run_id,
                        step_id,
                        draft.tool_name,
                        draft.tool_version,
                        arguments,
                    ),
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)
                records.append(record)
            session.flush()
            return [_rebuild_step(record) for record in records]

    def claim_step(
        self,
        case_id: str,
        run_id: str,
        step_id: str,
        owner_instance_id: str,
    ) -> ToolCall:
        if not owner_instance_id or len(owner_instance_id) > 256:
            raise RunConflict("owner_instance_id is invalid.")
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            if RunStatus(run.status) is not RunStatus.RUNNING:
                raise RunConflict("Step may only be claimed while the Run is running.")
            step = self._step_record(session, case_id, run_id, step_id)
            safe_owner_instance_id = _bounded_persistence_text(
                owner_instance_id,
                256,
                _session_secrets(session),
            )

            if StepStatus(step.status) is StepStatus.COMPLETED:
                completed = session.exec(
                    select(AgentToolCallRecord)
                    .where(
                        AgentToolCallRecord.case_id == case_id,
                        AgentToolCallRecord.run_id == run_id,
                        AgentToolCallRecord.step_id == step_id,
                        AgentToolCallRecord.status == ToolCallStatus.COMPLETED.value,
                    )
                    .order_by(AgentToolCallRecord.attempt_no.desc())
                ).first()
                if completed is None:
                    raise RunConflict("Completed Step has no completed ToolCall result.")
                return _rebuild_call(completed)

            now = utc_now()
            if (
                run.owner_instance_id
                and run.owner_instance_id != safe_owner_instance_id
                and run.lease_expires_at is not None
                and run.lease_expires_at > now
            ):
                raise RunConflict("Run has an active lease owned by another instance.")
            if StepStatus(step.status) is not StepStatus.READY:
                raise RunConflict("Step is not ready to be claimed.")

            attempts = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.run_id == run_id,
                    AgentToolCallRecord.step_id == step_id,
                )
            ).all()
            attempt_no = max((item.attempt_no for item in attempts), default=0) + 1
            step.status = transition_step(StepStatus(step.status), StepStatus.RUNNING).value
            step.started_at = now
            step.updated_at = now
            run.owner_instance_id = safe_owner_instance_id
            run.lease_expires_at = now + timedelta(seconds=self.lease_seconds)
            run.started_at = run.started_at or now
            run.updated_at = now
            input_json = step.arguments_json
            call_status = transition_tool_call(ToolCallStatus.PLANNED, ToolCallStatus.VALIDATED)
            call_status = transition_tool_call(call_status, ToolCallStatus.RUNNING)
            call = AgentToolCallRecord(
                tool_call_id=f"AGTC-{uuid4().hex}",
                run_id=run_id,
                step_id=step_id,
                case_id=case_id,
                attempt_no=attempt_no,
                tool_name=step.tool_name,
                tool_version=step.tool_version,
                category=_tool_category(step.tool_name, step.tool_version).value,
                status=call_status.value,
                idempotency_key=step.idempotency_key,
                input_json=input_json,
                input_sha256=hashlib.sha256(input_json.encode("utf-8")).hexdigest(),
                started_at=now,
            )
            session.add(step)
            session.add(run)
            session.add(call)
            session.flush()
            return _rebuild_call(call)

    def complete_call(
        self,
        case_id: str,
        tool_call_id: str,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
    ) -> None:
        if outcome.status is not ToolCallStatus.COMPLETED:
            raise RunConflict("Completion outcome must have completed status.")
        gate_status = _evidence_gate_status(evidence_gate_status)
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_running_run(run)
            now = utc_now()
            call.status = transition_tool_call(ToolCallStatus(call.status), ToolCallStatus.COMPLETED).value
            _apply_outcome(call, outcome, _session_secrets(session))
            call.evidence_gate_status = gate_status.value
            call.finished_at = now
            step.status = transition_step(StepStatus(step.status), StepStatus.COMPLETED).value
            step.result_summary = _bounded_persistence_text(
                outcome.summary,
                MAX_SUMMARY_CHARS,
                _session_secrets(session),
            )
            step.error_code = ""
            step.error_detail = ""
            step.finished_at = now
            step.updated_at = now
            run.completed_step_count += 1
            run.updated_at = now
            self._ready_next_step(session, run, step.sequence, now)
            session.add(call)
            session.add(step)
            session.add(run)

    def fail_call(
        self,
        case_id: str,
        tool_call_id: str,
        error_code: str,
        error_detail: str,
    ) -> None:
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_running_run(run)
            now = utc_now()
            secrets = _session_secrets(session)
            safe_code = _bounded_persistence_text(error_code, 256, secrets)
            safe_detail = _bounded_persistence_text(error_detail, MAX_ERROR_CHARS, secrets)
            call.status = transition_tool_call(ToolCallStatus(call.status), ToolCallStatus.FAILED).value
            call.error_code = safe_code
            call.error_detail = safe_detail
            call.finished_at = now
            step.status = transition_step(StepStatus(step.status), StepStatus.FAILED).value
            step.error_code = safe_code
            step.error_detail = safe_detail
            step.finished_at = now
            step.updated_at = now
            if RunStatus(run.status) is RunStatus.RUNNING:
                run.status = transition_run(RunStatus.RUNNING, RunStatus.FAILED).value
            run.error_code = safe_code
            run.error_detail = safe_detail
            run.finished_at = now
            run.owner_instance_id = ""
            run.lease_expires_at = None
            run.updated_at = now
            session.add(call)
            session.add(step)
            session.add(run)

    def block_call(
        self,
        case_id: str,
        tool_call_id: str,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
    ) -> None:
        if outcome.status is not ToolCallStatus.BLOCKED:
            raise RunConflict("Blocked outcome must have blocked status.")
        gate_status = _evidence_gate_status(evidence_gate_status)
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_running_run(run)
            now = utc_now()
            call.status = transition_tool_call(ToolCallStatus(call.status), ToolCallStatus.BLOCKED).value
            _apply_outcome(call, outcome, _session_secrets(session))
            call.evidence_gate_status = gate_status.value
            call.finished_at = now
            step.status = transition_step(StepStatus(step.status), StepStatus.BLOCKED).value
            step.result_summary = _bounded_persistence_text(
                outcome.summary,
                MAX_SUMMARY_CHARS,
                _session_secrets(session),
            )
            step.finished_at = now
            step.updated_at = now
            if RunStatus(run.status) is RunStatus.RUNNING:
                run.status = transition_run(RunStatus.RUNNING, RunStatus.WAITING_INPUT).value
            run.owner_instance_id = ""
            run.lease_expires_at = None
            run.updated_at = now
            session.add(call)
            session.add(step)
            session.add(run)

    def mark_call_outcome_unknown(self, case_id: str, tool_call_id: str, error_code: str) -> None:
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_running_run(run)
            self._mark_unknown(
                call,
                step,
                run,
                _bounded_persistence_text(error_code, 256, _session_secrets(session)),
                utc_now(),
            )
            session.add(call)
            session.add(step)
            session.add(run)

    def transition_run(
        self,
        case_id: str,
        run_id: str,
        target: RunStatus,
        *,
        error_code: str = "",
        error_detail: str = "",
    ) -> InvestigationRun:
        try:
            target = RunStatus(target)
        except (TypeError, ValueError) as exc:
            raise RunConflict("Unknown Run status target.") from exc
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            current = RunStatus(run.status)
            if target in {RunStatus.WAITING_INPUT, RunStatus.INTERRUPTED}:
                raise RunConflict(
                    "Run waiting/interrupted states require an atomic ToolCall recovery path."
                )
            steps = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == case_id,
                    InvestigationStepRecord.run_id == run_id,
                )
            ).all()
            calls = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.run_id == run_id,
                )
            ).all()
            active_child = any(step.status in _ACTIVE_STEP_STATUSES for step in steps) or any(
                call.status in _ACTIVE_CALL_STATUSES for call in calls
            )
            if target is RunStatus.RUNNING and current is RunStatus.PLANNING:
                if not (1 <= len(steps) <= min(run.max_steps, 10)):
                    raise RunConflict("Run requires a persisted plan containing 1 to 10 Steps.")
            if target is RunStatus.RUNNING and current in {RunStatus.INTERRUPTED, RunStatus.WAITING_INPUT}:
                unresolved = session.exec(
                    select(InvestigationStepRecord).where(
                        InvestigationStepRecord.case_id == case_id,
                        InvestigationStepRecord.run_id == run_id,
                        InvestigationStepRecord.status.in_(
                            [StepStatus.OUTCOME_UNKNOWN.value, StepStatus.BLOCKED.value]
                        ),
                    )
                ).first()
                if unresolved is not None:
                    raise RunConflict("Run still contains an unresolved Step.")
            if target is RunStatus.COMPLETED:
                if not steps or any(step.status != StepStatus.COMPLETED.value for step in steps):
                    raise RunConflict("Run cannot complete until every Step is completed.")
                if active_child:
                    raise RunConflict("Run cannot complete while a child record is active.")
            elif target in {
                RunStatus.WAITING_INPUT,
                RunStatus.INTERRUPTED,
                RunStatus.PLANNING_FAILED,
                RunStatus.MAX_STEPS_REACHED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            } and active_child:
                raise RunConflict("Generic Run transition cannot terminate an active child record.")
            now = utc_now()
            run.status = transition_run(current, target).value
            secrets = _session_secrets(session)
            run.error_code = _bounded_persistence_text(error_code, 256, secrets)
            run.error_detail = _bounded_persistence_text(error_detail, MAX_ERROR_CHARS, secrets)
            run.updated_at = now
            if target is RunStatus.RUNNING:
                run.started_at = run.started_at or now
            if target in {
                RunStatus.COMPLETED,
                RunStatus.PLANNING_FAILED,
                RunStatus.MAX_STEPS_REACHED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            }:
                run.finished_at = now
                run.owner_instance_id = ""
                run.lease_expires_at = None
            session.add(run)
            session.flush()
            return _rebuild_run(run)

    def get_run(self, case_id: str, run_id: str) -> InvestigationRunAggregate:
        with self._read_session(case_id) as session:
            return self._aggregate(session, case_id, run_id)

    def get_run_read_only(
        self,
        case_id: str,
        run_id: str,
    ) -> InvestigationRunAggregate:
        """Read one aggregate without schema migration or any writable connection."""

        case_dir = safe_case_dir(self.runtime, case_id)
        engine = create_sqlite_read_only_engine(case_dir / "case.db")
        try:
            with Session(engine) as session:
                return self._aggregate(session, case_id, run_id)
        finally:
            engine.dispose()

    def list_runtime_runs_read_only(
        self,
        case_id: str,
        *,
        limit: int = 20,
    ) -> tuple[list[InvestigationRun], int]:
        """List bounded current-Case Runtime Runs without migration or writes."""

        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Runtime Run history limit must be between 1 and 50.")
        case_dir = safe_case_dir(self.runtime, case_id)
        engine = create_sqlite_read_only_engine(case_dir / "case.db")
        try:
            with Session(engine) as session:
                runtime_filter = (
                    InvestigationRunRecord.planner_mode
                    == PlannerMode.CODEX_RUNTIME.value
                )
                total = session.exec(
                    select(func.count())
                    .select_from(InvestigationRunRecord)
                    .where(
                        InvestigationRunRecord.case_id == case_id,
                        runtime_filter,
                    )
                ).one()
                records = session.exec(
                    select(InvestigationRunRecord)
                    .where(
                        InvestigationRunRecord.case_id == case_id,
                        runtime_filter,
                    )
                    .order_by(
                        InvestigationRunRecord.created_at.desc(),
                        InvestigationRunRecord.run_id.desc(),
                    )
                    .limit(limit)
                ).all()
                return [_rebuild_run(record) for record in records], int(total)
        finally:
            engine.dispose()

    def _runtime_cancellation_projection_from_session(
        self,
        session: Session,
        case_id: str,
        run_id: str,
    ) -> dict[str, object] | None:
        """Validate and read cancellation authority from an existing Session."""

        request_id = cancel_request_audit_id(case_id, run_id)
        request = session.get(AuditEventRecord, request_id)
        if request is None:
            return None
        expected_request = cancel_request_details(case_id, run_id)
        if (
            request.case_id != case_id
            or request.action_type != CANCEL_REQUEST_AUDIT_ACTION
            or request.target != run_id
            or request.details_json != canonical_json(expected_request)
        ):
            raise RunDataCorruption(
                "Runtime cancellation request Audit projection conflicts."
            )
        run_record = session.get(InvestigationRunRecord, run_id)
        try:
            runtime_mode = (
                run_record is not None
                and run_record.case_id == case_id
                and PlannerMode(run_record.planner_mode)
                is PlannerMode.CODEX_RUNTIME
            )
        except (TypeError, ValueError):
            runtime_mode = False
        if not runtime_mode:
            raise RunDataCorruption(
                "Runtime cancellation Run authority is missing or invalid."
            )
        disposition_rows = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.case_id == case_id,
                AuditEventRecord.action_type == CANCEL_DISPOSITION_AUDIT_ACTION,
                AuditEventRecord.target == run_id,
            )
        ).all()
        if len(disposition_rows) > 1:
            raise RunDataCorruption(
                "Runtime cancellation has multiple disposition Audits."
            )
        if not disposition_rows:
            return {"request_audit_id": request_id, "audit_refs": [request_id]}
        disposition = disposition_rows[0]
        try:
            details = json.loads(disposition.details_json)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RunDataCorruption(
                "Runtime cancellation disposition Audit is invalid."
            ) from exc
        try:
            validate_cancel_disposition_details(
                details,
                case_id=case_id,
                run_id=run_id,
                request_audit_id=request_id,
                disposition_audit_id=disposition.audit_id,
            )
        except (TypeError, ValueError) as exc:
            raise RunDataCorruption(
                "Runtime cancellation disposition Audit identity conflicts."
            ) from exc
        disposition_name = str(details["disposition"])
        try:
            run_status = RunStatus(run_record.status)
        except (TypeError, ValueError) as exc:
            raise RunDataCorruption(
                "Runtime cancellation Run status is invalid."
            ) from exc
        has_terminal_refs = bool(
            run_record.terminal_artifact_rel_path
            or run_record.terminal_artifact_sha256
            or run_record.terminal_audit_id
        )
        if disposition_name == "cancelled":
            if run_status is not RunStatus.CANCELLED or not all(
                (
                    run_record.terminal_artifact_rel_path,
                    run_record.terminal_artifact_sha256,
                    run_record.terminal_audit_id,
                )
            ):
                raise RunDataCorruption(
                    "Cancelled Runtime Run is missing terminal authority."
                )
            try:
                _validate_runtime_terminal_artifact(
                    self.runtime,
                    case_id,
                    run_id,
                    run_record.terminal_artifact_rel_path,
                    run_record.terminal_artifact_sha256,
                )
                _require_runtime_terminal_audit(
                    session,
                    case_id,
                    run_id,
                    run_record.terminal_audit_id,
                    _runtime_terminal_audit_details(
                        run_record,
                        RunStatus.CANCELLED,
                        run_record.terminal_artifact_rel_path,
                        run_record.terminal_artifact_sha256,
                    ),
                )
            except (OSError, RunConflict, RunDataCorruption, ValueError) as exc:
                raise RunDataCorruption(
                    "Cancelled Runtime terminal Artifact is invalid."
                ) from exc
        elif disposition_name == "interrupted":
            if run_status is not RunStatus.INTERRUPTED or has_terminal_refs:
                raise RunDataCorruption(
                    "Interrupted Runtime Run has inconsistent terminal authority."
                )
        elif disposition_name == "completed_race":
            if run_status not in _TERMINAL_RUN_STATUSES:
                raise RunDataCorruption(
                    "Completed-race cancellation is not terminal."
                )
        elif run_status in _TERMINAL_RUN_STATUSES:
            raise RunDataCorruption(
                "Unavailable cancellation disposition is unexpectedly terminal."
            )
        audit_refs = [request_id, disposition.audit_id]
        if run_record.terminal_audit_id:
            terminal_audit = session.get(
                AuditEventRecord,
                run_record.terminal_audit_id,
            )
            if terminal_audit is None or (
                terminal_audit.case_id != case_id
                or terminal_audit.action_type != _RUNTIME_TERMINAL_AUDIT_ACTION
                or terminal_audit.target != run_id
            ):
                raise RunDataCorruption(
                    "Runtime cancellation terminal Audit reference is invalid."
                )
            audit_refs.append(run_record.terminal_audit_id)
        return {
            "request_audit_id": request_id,
            "disposition_audit_id": disposition.audit_id,
            "audit_refs": audit_refs[:10],
            "disposition": disposition_name,
            "active_child_ids": list(details["active_child_ids"]),
            "active_side_effecting_child": bool(
                details.get("active_side_effecting_child", False)
            ),
            "error_code": details["error_code"],
        }

    def get_runtime_cancellation_projection(
        self,
        case_id: str,
        run_id: str,
    ) -> dict[str, object] | None:
        """Read the deterministic cancellation Audit projection without writes."""

        case_dir = safe_case_dir(self.runtime, case_id)
        engine = create_sqlite_read_only_engine(case_dir / "case.db")
        try:
            with Session(engine) as session:
                return self._runtime_cancellation_projection_from_session(
                    session, case_id, run_id
                )
        finally:
            engine.dispose()

    def reconcile_call(
        self,
        case_id: str,
        tool_call_id: str,
        decision: RecoveryDecision,
    ) -> InvestigationRunAggregate:
        if decision not in {"completed", "retry_safe", "failed", "unresolved"}:
            raise RunConflict("Unknown reconciliation decision.")
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            if ToolCallStatus(call.status) is not ToolCallStatus.OUTCOME_UNKNOWN:
                raise RunConflict("ToolCall is not awaiting reconciliation.")
            if StepStatus(step.status) is not StepStatus.OUTCOME_UNKNOWN:
                raise RunConflict("Step is not awaiting reconciliation.")
            if decision == "unresolved":
                return self._aggregate(session, case_id, run.run_id)

            now = utc_now()
            if decision == "retry_safe":
                if ToolCategory(call.category) is not ToolCategory.READ:
                    raise RunConflict("Only read ToolCalls may be retried automatically.")
                step.status = transition_step(
                    StepStatus.OUTCOME_UNKNOWN,
                    StepStatus.READY,
                    via_reconciliation=True,
                ).value
                step.started_at = None
                step.finished_at = None
                step.error_code = ""
                step.error_detail = ""
            elif decision == "completed":
                step.status = transition_step(
                    StepStatus.OUTCOME_UNKNOWN,
                    StepStatus.COMPLETED,
                    via_reconciliation=True,
                ).value
                step.finished_at = now
                step.error_code = ""
                step.error_detail = ""
                run.completed_step_count += 1
                self._ready_next_step(session, run, step.sequence, now)
            else:
                step.status = transition_step(
                    StepStatus.OUTCOME_UNKNOWN,
                    StepStatus.FAILED,
                    via_reconciliation=True,
                ).value
                step.finished_at = now
                step.error_code = "reconciliation_failed"
                step.error_detail = _bounded_persistence_text(
                    "ToolCall outcome was reconciled as failed.",
                    MAX_ERROR_CHARS,
                    _session_secrets(session),
                )
                call.error_code = step.error_code
                call.error_detail = step.error_detail
            step.updated_at = now

            if RunStatus(run.status) is RunStatus.INTERRUPTED:
                run.status = transition_run(RunStatus.INTERRUPTED, RunStatus.RUNNING).value
            if decision == "failed":
                run.status = transition_run(RunStatus.RUNNING, RunStatus.FAILED).value
                run.error_code = step.error_code
                run.error_detail = step.error_detail
                run.finished_at = now
            else:
                run.error_code = ""
                run.error_detail = ""
            run.owner_instance_id = ""
            run.lease_expires_at = None
            run.updated_at = now
            session.add(step)
            session.add(call)
            session.add(run)
            session.flush()
            return self._aggregate(session, case_id, run.run_id)

    def recover_expired(self, case_id: str, now: datetime) -> list[str]:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        with self._write_session(case_id) as session:
            runs = session.exec(
                select(InvestigationRunRecord).where(
                    InvestigationRunRecord.case_id == case_id,
                    InvestigationRunRecord.status == RunStatus.RUNNING.value,
                )
            ).all()
            recovered: list[str] = []
            for run in sorted(runs, key=lambda item: item.run_id):
                if run.lease_expires_at is None or run.lease_expires_at > now:
                    continue
                calls = session.exec(
                    select(AgentToolCallRecord).where(
                        AgentToolCallRecord.case_id == case_id,
                        AgentToolCallRecord.run_id == run.run_id,
                        AgentToolCallRecord.status == ToolCallStatus.RUNNING.value,
                    )
                ).all()
                for call in calls:
                    step = self._step_record(session, case_id, run.run_id, call.step_id)
                    self._mark_unknown(call, step, run, "lease_expired", now)
                    session.add(call)
                    session.add(step)
                if RunStatus(run.status) is RunStatus.RUNNING:
                    run.status = transition_run(RunStatus.RUNNING, RunStatus.INTERRUPTED).value
                run.owner_instance_id = ""
                run.lease_expires_at = None
                run.updated_at = now
                session.add(run)
                recovered.append(run.run_id)
            return recovered

    def resume_blocked_step(
        self,
        case_id: str,
        run_id: str,
        step_id: str,
        evidence_ids: list[str],
    ) -> InvestigationRunAggregate:
        ordered_ids = _ordered_evidence_ids(evidence_ids)
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            step = self._step_record(session, case_id, run_id, step_id)
            if RunStatus(run.status) is not RunStatus.WAITING_INPUT:
                raise RunConflict("Run is not waiting for input.")
            if StepStatus(step.status) is not StepStatus.BLOCKED:
                raise RunConflict("Step is not blocked.")
            for evidence_id in ordered_ids:
                evidence = session.exec(
                    select(EvidenceRecord).where(
                        EvidenceRecord.case_id == case_id,
                        EvidenceRecord.evidence_id == evidence_id,
                    )
                ).first()
                if evidence is None:
                    raise RunConflict("Required Evidence is missing from the current Case.")
            now = utc_now()
            step.status = transition_step(
                StepStatus.BLOCKED,
                StepStatus.READY,
                via_reconciliation=True,
            ).value
            step.started_at = None
            step.finished_at = None
            step.error_code = ""
            step.error_detail = ""
            step.updated_at = now
            run.status = transition_run(RunStatus.WAITING_INPUT, RunStatus.RUNNING).value
            run.owner_instance_id = ""
            run.lease_expires_at = None
            run.updated_at = now
            session.add(step)
            session.add(run)
            session.flush()
            return self._aggregate(session, case_id, run_id)

    def _mark_unknown(
        self,
        call: AgentToolCallRecord,
        step: InvestigationStepRecord,
        run: InvestigationRunRecord,
        error_code: str,
        now: datetime,
    ) -> None:
        call.status = transition_tool_call(
            ToolCallStatus(call.status),
            ToolCallStatus.OUTCOME_UNKNOWN,
        ).value
        call.error_code = _bounded_text(error_code, 256)
        call.finished_at = now
        step.status = transition_step(StepStatus(step.status), StepStatus.OUTCOME_UNKNOWN).value
        step.error_code = call.error_code
        step.finished_at = now
        step.updated_at = now
        if RunStatus(run.status) is RunStatus.RUNNING:
            run.status = transition_run(RunStatus.RUNNING, RunStatus.INTERRUPTED).value
        # Keep the Run-level diagnostic aligned with the durable unknown
        # ToolCall.  Without this projection, a lease/persistence interruption
        # clears the owner and leaves the Run error code empty; a later
        # read-only quality/UX projection can only report the generic
        # ``runtime_status_interrupted`` and cannot distinguish the safe,
        # server-owned boundary that caused it.
        run.error_code = call.error_code
        run.owner_instance_id = ""
        run.lease_expires_at = None
        run.updated_at = now

    def _ready_next_step(
        self,
        session: Session,
        run: InvestigationRunRecord,
        sequence: int,
        now: datetime,
    ) -> None:
        next_step = session.exec(
            select(InvestigationStepRecord).where(
                InvestigationStepRecord.case_id == run.case_id,
                InvestigationStepRecord.run_id == run.run_id,
                InvestigationStepRecord.sequence == sequence + 1,
            )
        ).first()
        if next_step is not None and StepStatus(next_step.status) is StepStatus.PLANNED:
            next_step.status = transition_step(StepStatus.PLANNED, StepStatus.READY).value
            next_step.updated_at = now
            session.add(next_step)

    @staticmethod
    def _require_running_run(run: InvestigationRunRecord) -> None:
        if RunStatus(run.status) is not RunStatus.RUNNING:
            raise RunConflict("ToolCall mutation requires a running Run.")

    def _aggregate(self, session: Session, case_id: str, run_id: str) -> InvestigationRunAggregate:
        run = self._run_record(session, case_id, run_id)
        steps = session.exec(
            select(InvestigationStepRecord)
            .where(
                InvestigationStepRecord.case_id == case_id,
                InvestigationStepRecord.run_id == run_id,
            )
            .order_by(InvestigationStepRecord.sequence, InvestigationStepRecord.step_id)
        ).all()
        calls = session.exec(
            select(AgentToolCallRecord)
            .where(
                AgentToolCallRecord.case_id == case_id,
                AgentToolCallRecord.run_id == run_id,
            )
        ).all()
        sequence_by_step = {step.step_id: step.sequence for step in steps}
        calls = sorted(
            calls,
            key=lambda call: (
                sequence_by_step.get(call.step_id, 11),
                call.attempt_no,
                call.tool_call_id,
            ),
        )
        try:
            return InvestigationRunAggregate(
                run=_run_domain(run),
                steps=[_step_domain(step) for step in steps],
                tool_calls=[_call_domain(call) for call in calls],
            )
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError, KeyError):
            raise RunDataCorruption("Persisted Investigation Run data is invalid.") from None

    def _run_record(self, session: Session, case_id: str, run_id: str) -> InvestigationRunRecord:
        record = session.exec(
            select(InvestigationRunRecord).where(
                InvestigationRunRecord.case_id == case_id,
                InvestigationRunRecord.run_id == run_id,
            )
        ).first()
        if record is None:
            raise RunNotFound("Investigation Run was not found in the current Case.")
        return record

    def _step_record(
        self,
        session: Session,
        case_id: str,
        run_id: str,
        step_id: str,
    ) -> InvestigationStepRecord:
        record = session.exec(
            select(InvestigationStepRecord).where(
                InvestigationStepRecord.case_id == case_id,
                InvestigationStepRecord.run_id == run_id,
                InvestigationStepRecord.step_id == step_id,
            )
        ).first()
        if record is None:
            raise RunNotFound("Investigation Step was not found in the current Case.")
        return record

    def _call_context(
        self,
        session: Session,
        case_id: str,
        tool_call_id: str,
    ) -> tuple[AgentToolCallRecord, InvestigationStepRecord, InvestigationRunRecord]:
        call = session.exec(
            select(AgentToolCallRecord).where(
                AgentToolCallRecord.case_id == case_id,
                AgentToolCallRecord.tool_call_id == tool_call_id,
            )
        ).first()
        if call is None:
            raise RunNotFound("ToolCall was not found in the current Case.")
        step = self._step_record(session, case_id, call.run_id, call.step_id)
        run = self._run_record(session, case_id, call.run_id)
        return call, step, run

    def _case_db(self, case_id: str) -> Path:
        case_dir = safe_case_dir(self.runtime, case_id)
        ensure_case_schema(self.runtime, case_id)
        return case_dir / "case.db"

    @contextmanager
    def _write_session(self, case_id: str) -> Iterator[Session]:
        engine = create_sqlite_engine(self._case_db(case_id))
        try:
            with Session(engine, expire_on_commit=False) as session:
                configured_secrets = get_minimax_api_key_values(
                    self.runtime.config_dir
                )
                with self._secret_values_lock:
                    retained_secrets = self._secret_values
                session.info["traceusb_secret_values"] = tuple(
                    dict.fromkeys(
                        value
                        for value in (*configured_secrets, *retained_secrets)
                        if type(value) is str and value
                    )
                )
                try:
                    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                    yield session
                    session.commit()
                except IntegrityError as exc:
                    session.rollback()
                    raise RunConflict("Durable Run uniqueness constraint was violated.") from exc
                except InvalidTransition as exc:
                    session.rollback()
                    raise RunConflict("Durable state transition was rejected.") from exc
                except OperationalError as exc:
                    session.rollback()
                    if _is_sqlite_busy(exc):
                        raise CaseDatabaseBusy(
                            "Case database is busy; retry the durable Run operation."
                        ) from None
                    raise
                except Exception:
                    session.rollback()
                    raise
        finally:
            engine.dispose()

    @contextmanager
    def _read_session(self, case_id: str) -> Iterator[Session]:
        engine = create_sqlite_engine(self._case_db(case_id))
        try:
            with Session(engine) as session:
                yield session
        finally:
            engine.dispose()


class SQLiteRuntimeProjectionStore(SQLiteRunStore, RuntimeProjectionStorePort):
    """Codex runtime 动态事件的 durable projection store。

    Legacy ``save_plan()/claim_step()`` invariant 由父类原样保留；本类只增加
    ``PlannerMode.CODEX_RUNTIME`` 使用的动态 Step/attempt 入口。
    """

    def __init__(self, runtime: RuntimePaths, *, lease_seconds: int = 300):
        super().__init__(runtime, lease_seconds=lease_seconds)

    def create_runtime_run(self, request: CreateRuntimeRun) -> InvestigationRun:
        with self._write_session(request.case_id) as session:
            case_record = session.exec(
                select(CaseRecord).where(CaseRecord.case_id == request.case_id)
            ).first()
            if case_record is None:
                raise RunNotFound("Case record was not found in the current Case database.")
            secrets = _session_secrets(session)
            now = utc_now()
            record = InvestigationRunRecord(
                run_id=f"AGRUN-{uuid4().hex}",
                case_id=request.case_id,
                goal=_bounded_persistence_text(request.goal, MAX_SUMMARY_CHARS, secrets),
                status=transition_run(RunStatus.CREATED, RunStatus.PLANNING).value,
                planner_mode=PlannerMode.CODEX_RUNTIME.value,
                bootstrap_refs_json=canonical_json(
                    _sanitize_for_persistence(request.bootstrap_refs, secrets)
                ),
                max_steps=request.max_steps,
                owner_instance_id="",
                created_at=now,
                updated_at=now,
            )
            session.add(record)
            session.flush()
            return _rebuild_run(record)

    def reserve_runtime_run(
        self,
        request: CreateRuntimeRun,
        owner_instance_id: str,
        *,
        owner_observed_pid: int | None = None,
        now: datetime | None = None,
    ) -> tuple[InvestigationRun, RuntimeOwnerLease]:
        """Atomically create a Runtime Run and claim its first owner lease."""

        current = _runtime_now(now)
        _validate_runtime_owner(owner_instance_id, owner_observed_pid)
        with self._write_session(request.case_id) as session:
            case_record = session.exec(
                select(CaseRecord).where(CaseRecord.case_id == request.case_id)
            ).first()
            if case_record is None:
                raise RunNotFound("Case record was not found in the current Case database.")

            runtime_runs = session.exec(
                select(InvestigationRunRecord).where(
                    InvestigationRunRecord.case_id == request.case_id,
                    InvestigationRunRecord.planner_mode
                    == PlannerMode.CODEX_RUNTIME.value,
                )
            ).all()
            for run in runtime_runs:
                if not run.owner_instance_id:
                    continue
                if run.lease_expires_at is not None and run.lease_expires_at > current:
                    raise RunConflict("Case already has an active runtime owner.")
                self._recover_expired_runtime_run(session, run, current)
            session.flush()

            secrets = _session_secrets(session)
            generation = max(
                (run.owner_generation for run in runtime_runs),
                default=0,
            ) + 1
            record = InvestigationRunRecord(
                run_id=f"AGRUN-{uuid4().hex}",
                case_id=request.case_id,
                goal=_bounded_persistence_text(request.goal, MAX_SUMMARY_CHARS, secrets),
                status=transition_run(RunStatus.CREATED, RunStatus.PLANNING).value,
                planner_mode=PlannerMode.CODEX_RUNTIME.value,
                bootstrap_refs_json=canonical_json(
                    _sanitize_for_persistence(request.bootstrap_refs, secrets)
                ),
                max_steps=request.max_steps,
                owner_instance_id=owner_instance_id,
                owner_generation=generation,
                owner_observed_pid=owner_observed_pid,
                lease_expires_at=current + timedelta(seconds=self.lease_seconds),
                created_at=current,
                updated_at=current,
            )
            session.add(record)
            session.flush()
            return _rebuild_run(record), _runtime_lease(record)

    def acquire_runtime_owner(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        *,
        owner_observed_pid: int | None = None,
        now: datetime | None = None,
    ) -> RuntimeOwnerLease:
        current = _runtime_now(now)
        _validate_runtime_owner(owner_instance_id, owner_observed_pid)
        with self._write_session(case_id) as session:
            target = self._run_record(session, case_id, run_id)
            self._require_runtime_run(target)
            if RunStatus(target.status) in _TERMINAL_RUN_STATUSES:
                raise RunConflict(
                    "Terminal runtime Run does not acquire an execution owner for replay."
                )
            runtime_runs = session.exec(
                select(InvestigationRunRecord).where(
                    InvestigationRunRecord.case_id == case_id,
                    InvestigationRunRecord.planner_mode == PlannerMode.CODEX_RUNTIME.value,
                )
            ).all()

            for run in runtime_runs:
                if not run.owner_instance_id:
                    continue
                if run.owner_instance_id == owner_instance_id and run.run_id == run_id:
                    if run.lease_expires_at is not None and run.lease_expires_at > current:
                        run.owner_observed_pid = owner_observed_pid
                        run.lease_expires_at = current + timedelta(seconds=self.lease_seconds)
                        run.updated_at = current
                        session.add(run)
                        session.flush()
                        return _runtime_lease(run)
                if run.lease_expires_at is not None and run.lease_expires_at > current:
                    raise RunConflict("Case already has an active runtime owner.")
                self._recover_expired_runtime_run(session, run, current)

            # Clear every expired Case owner before assigning the new partial-unique owner.
            session.flush()

            generation = max((run.owner_generation for run in runtime_runs), default=0) + 1
            target = self._run_record(session, case_id, run_id)
            if RunStatus(target.status) is RunStatus.INTERRUPTED:
                target.status = transition_run(RunStatus.INTERRUPTED, RunStatus.RUNNING).value
                target.started_at = target.started_at or current
            target.owner_instance_id = owner_instance_id
            target.owner_generation = generation
            target.owner_observed_pid = owner_observed_pid
            target.lease_expires_at = current + timedelta(seconds=self.lease_seconds)
            target.updated_at = current
            session.add(target)

            validated_calls = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.run_id == run_id,
                    AgentToolCallRecord.status == ToolCallStatus.VALIDATED.value,
                )
            ).all()
            for call in validated_calls:
                call.owner_instance_id = owner_instance_id
                call.owner_generation = generation
                session.add(call)
            session.flush()
            return _runtime_lease(target)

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
    ) -> InvestigationRun:
        current = _runtime_now(now)
        _validate_runtime_identifier("runtime_thread_id", runtime_thread_id)
        _validate_runtime_identifier("runtime_turn_id", runtime_turn_id)
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            if run.runtime_thread_id and run.runtime_thread_id != runtime_thread_id:
                raise RunConflict("Runtime Thread correlation changed for the Run.")
            if run.runtime_turn_id and run.runtime_turn_id != runtime_turn_id:
                raise RunConflict("Runtime Turn correlation changed for the Run.")
            run.runtime_thread_id = runtime_thread_id
            run.runtime_turn_id = runtime_turn_id
            status = RunStatus(run.status)
            if status is RunStatus.PLANNING:
                run.status = transition_run(status, RunStatus.RUNNING).value
                run.started_at = current
            elif status is RunStatus.INTERRUPTED:
                run.status = transition_run(status, RunStatus.RUNNING).value
                run.started_at = run.started_at or current
            elif status is not RunStatus.RUNNING and status not in _TERMINAL_RUN_STATUSES:
                raise RunConflict("Runtime Turn cannot bind in the current Run state.")
            run.updated_at = current
            session.add(run)
            session.flush()
            return _rebuild_run(run)

    def renew_runtime_owner(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeOwnerLease:
        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            run.lease_expires_at = current + timedelta(seconds=self.lease_seconds)
            run.updated_at = current
            session.add(run)
            session.flush()
            return _runtime_lease(run)

    def ensure_runtime_call(
        self,
        correlation: RuntimeToolCallCorrelation,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim:
        current = _runtime_now(now)
        with self._write_session(correlation.case_id) as session:
            run = self._run_record(session, correlation.case_id, correlation.run_id)
            self._require_runtime_run(run)
            self._require_runtime_turn_correlation(run, correlation)

            step = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == correlation.case_id,
                    InvestigationStepRecord.run_id == correlation.run_id,
                    InvestigationStepRecord.runtime_call_id == correlation.runtime_call_id,
                )
            ).first()
            if step is not None:
                calls = session.exec(
                    select(AgentToolCallRecord)
                    .where(
                        AgentToolCallRecord.case_id == correlation.case_id,
                        AgentToolCallRecord.run_id == correlation.run_id,
                        AgentToolCallRecord.step_id == step.step_id,
                    )
                    .order_by(AgentToolCallRecord.attempt_no.desc())
                ).all()
                if not calls:
                    raise RunDataCorruption("Runtime Step has no durable ToolCall attempt.")
                call = calls[0]
                self._require_exact_runtime_call(step, call, correlation)
                if _outcome_from_record(call) is None:
                    self._require_runtime_owner(
                        run,
                        owner_instance_id,
                        owner_generation,
                        current,
                        require_unexpired=True,
                    )
                return _runtime_claim(run, step, call)

            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            if RunStatus(run.status) is not RunStatus.RUNNING:
                raise RunConflict("New runtime ToolCall requires a running Run.")
            active_call = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == correlation.case_id,
                    AgentToolCallRecord.run_id == correlation.run_id,
                    AgentToolCallRecord.status.in_(sorted(_ACTIVE_CALL_STATUSES)),
                )
            ).first()
            if active_call is not None:
                active_step = self._step_record(
                    session,
                    correlation.case_id,
                    correlation.run_id,
                    active_call.step_id,
                )
                return _runtime_claim(
                    run,
                    active_step,
                    active_call,
                    decision=RuntimeCallDecision.BUSY,
                )
            unresolved_step = session.exec(
                select(InvestigationStepRecord)
                .where(
                    InvestigationStepRecord.case_id == correlation.case_id,
                    InvestigationStepRecord.run_id == correlation.run_id,
                    InvestigationStepRecord.status == StepStatus.OUTCOME_UNKNOWN.value,
                )
                .order_by(InvestigationStepRecord.sequence)
            ).first()
            if unresolved_step is not None:
                unresolved_calls = self._runtime_step_calls(
                    session,
                    correlation.case_id,
                    correlation.run_id,
                    unresolved_step.step_id,
                )
                if not unresolved_calls:
                    raise RunDataCorruption(
                        "Unresolved runtime Step has no durable ToolCall attempt."
                    )
                return _runtime_claim(
                    run,
                    unresolved_step,
                    unresolved_calls[-1],
                    decision=RuntimeCallDecision.UNRESOLVED,
                )
            steps = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == correlation.case_id,
                    InvestigationStepRecord.run_id == correlation.run_id,
                )
            ).all()
            if len(steps) >= run.max_steps:
                return RuntimeCallClaim(
                    decision=RuntimeCallDecision.MAX_STEPS_REACHED,
                    run_id=run.run_id,
                    runtime_call_id=correlation.runtime_call_id,
                    owner_instance_id=owner_instance_id,
                    owner_generation=owner_generation,
                    error_code="max_steps_reached",
                )

            digest = hashlib.sha256(
                canonical_json(
                    {
                        "case_id": correlation.case_id,
                        "run_id": correlation.run_id,
                        "runtime_thread_id": correlation.runtime_thread_id,
                        "runtime_turn_id": correlation.runtime_turn_id,
                        "runtime_call_id": correlation.runtime_call_id,
                    }
                ).encode("utf-8")
            ).hexdigest()
            step_id = f"AGSTEP-RUNTIME-{digest[:24]}"
            tool_call_id = f"AGTC-RUNTIME-{digest[:24]}-01"
            secrets = _session_secrets(session)
            stored_arguments = _sanitize_for_persistence(correlation.arguments, secrets)
            step = InvestigationStepRecord(
                step_id=step_id,
                run_id=correlation.run_id,
                case_id=correlation.case_id,
                plan_revision=run.plan_revision,
                sequence=len(steps) + 1,
                title=_bounded_persistence_text(
                    f"Runtime Tool: {correlation.tool_name}", MAX_SUMMARY_CHARS, secrets
                ),
                tool_name=correlation.tool_name,
                tool_version=correlation.tool_version,
                arguments_json=canonical_json(stored_arguments),
                depends_on_json="[]",
                status=StepStatus.READY.value,
                idempotency_key=digest,
                runtime_call_id=correlation.runtime_call_id,
                created_at=current,
                updated_at=current,
            )
            call = AgentToolCallRecord(
                tool_call_id=tool_call_id,
                run_id=correlation.run_id,
                step_id=step_id,
                case_id=correlation.case_id,
                attempt_no=1,
                tool_name=correlation.tool_name,
                tool_version=correlation.tool_version,
                category=correlation.category.value,
                status=ToolCallStatus.VALIDATED.value,
                idempotency_key=digest,
                input_json=canonical_json(stored_arguments),
                input_sha256=correlation.input_sha256,
                owner_instance_id=owner_instance_id,
                owner_generation=owner_generation,
            )
            session.add(step)
            session.add(call)
            session.flush()
            return _runtime_claim(
                run, step, call, decision=RuntimeCallDecision.EXECUTE
            )

    def observe_runtime_call(
        self,
        correlation: RuntimeToolCallCorrelation,
    ) -> RuntimeCallClaim | None:
        """Read an existing invocation without creating state or requiring an owner.

        This is the only path used by completed stdio observations and by
        side-effect-free replay after the execution owner has been released.
        """

        with self._read_session(correlation.case_id) as session:
            run = self._run_record(session, correlation.case_id, correlation.run_id)
            self._require_runtime_run(run)
            if not run.runtime_thread_id and not run.runtime_turn_id:
                return None
            self._require_runtime_turn_correlation(run, correlation)
            step = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == correlation.case_id,
                    InvestigationStepRecord.run_id == correlation.run_id,
                    InvestigationStepRecord.runtime_call_id
                    == correlation.runtime_call_id,
                )
            ).first()
            if step is None:
                return None
            calls = self._runtime_step_calls(
                session,
                correlation.case_id,
                correlation.run_id,
                step.step_id,
            )
            if not calls:
                raise RunDataCorruption("Runtime Step has no durable ToolCall attempt.")
            call = calls[-1]
            self._require_exact_runtime_call(step, call, correlation)
            return _runtime_claim(run, step, call)

    def mark_runtime_call_running(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim:
        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            existing = _outcome_from_record(call)
            if existing is not None:
                return _runtime_claim(run, step, call, outcome=existing)
            status = ToolCallStatus(call.status)
            if status is ToolCallStatus.RUNNING:
                return _runtime_claim(
                    run, step, call, decision=RuntimeCallDecision.BUSY
                )
            if status is ToolCallStatus.OUTCOME_UNKNOWN:
                return _runtime_claim(
                    run, step, call, decision=RuntimeCallDecision.UNRESOLVED
                )
            if status is not ToolCallStatus.VALIDATED:
                raise RunDataCorruption("Runtime ToolCall terminal state has no durable outcome.")
            if RunStatus(run.status) is not RunStatus.RUNNING:
                raise RunConflict("Runtime ToolCall execution requires a running Run.")
            if (
                call.owner_instance_id != owner_instance_id
                or call.owner_generation != owner_generation
            ):
                raise RunConflict("Runtime ToolCall owner generation is stale.")
            call.status = transition_tool_call(
                ToolCallStatus.VALIDATED, ToolCallStatus.RUNNING
            ).value
            call.started_at = current
            step.status = transition_step(StepStatus.READY, StepStatus.RUNNING).value
            step.started_at = current
            step.updated_at = current
            run.lease_expires_at = current + timedelta(seconds=self.lease_seconds)
            run.updated_at = current
            session.add(call)
            session.add(step)
            session.add(run)
            session.flush()
            return _runtime_claim(
                run, step, call, decision=RuntimeCallDecision.EXECUTE
            )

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
    ) -> ToolOutcome:
        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            call, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            secrets = _session_secrets(session)
            durable_outcome = _sanitize_runtime_outcome(outcome, secrets)
            serialized = canonical_json(durable_outcome.model_dump(mode="json"))
            existing = _outcome_from_record(call)
            if existing is not None:
                if canonical_json(existing.model_dump(mode="json")) != serialized:
                    raise RunConflict("Runtime ToolCall completion conflicts with durable outcome.")
            else:
                if ToolCallStatus(call.status) is not ToolCallStatus.RUNNING:
                    raise RunConflict("Runtime ToolCall must be running before completion.")
                if (
                    call.owner_instance_id != owner_instance_id
                    or call.owner_generation != owner_generation
                ):
                    raise RunConflict("Runtime ToolCall owner generation is stale.")
                target = durable_outcome.status
                if target in {
                    ToolCallStatus.PLANNED,
                    ToolCallStatus.VALIDATED,
                    ToolCallStatus.RUNNING,
                }:
                    raise RunConflict("Runtime ToolCall outcome must be terminal.")
                call.status = transition_tool_call(ToolCallStatus.RUNNING, target).value
                call.outcome_json = serialized
                call.evidence_gate_status = _evidence_gate_status(
                    evidence_gate_status
                ).value
                call.finished_at = current
                _apply_outcome(call, durable_outcome, secrets)
                _finish_runtime_step(step, run, durable_outcome, current)
                session.add(call)
                session.add(step)
                session.add(run)
                session.flush()

        persisted = self.get_runtime_outcome(case_id, tool_call_id)
        if persisted is None:
            raise RunDataCorruption("Committed runtime ToolCall outcome is missing.")
        return persisted

    def retry_runtime_read_call(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim:
        """Create a new validated attempt only after an explicit read retry decision."""

        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            source, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            calls = self._runtime_step_calls(session, case_id, run.run_id, step.step_id)
            latest = calls[-1]
            if latest.attempt_no > source.attempt_no:
                return _runtime_claim(run, step, latest)
            if ToolCategory(source.category) is not ToolCategory.READ:
                raise RunConflict("Only read runtime ToolCalls may use retry_safe.")
            if (
                ToolCallStatus(source.status) is not ToolCallStatus.OUTCOME_UNKNOWN
                or StepStatus(step.status) is not StepStatus.OUTCOME_UNKNOWN
            ):
                raise RunConflict("Runtime ToolCall is not awaiting retry reconciliation.")
            source_outcome = _outcome_from_record(source)
            if (
                source_outcome is None
                or source_outcome.status is not ToolCallStatus.OUTCOME_UNKNOWN
            ):
                raise RunDataCorruption("Unknown runtime attempt has no durable unknown outcome.")
            if RunStatus(run.status) is not RunStatus.RUNNING:
                raise RunConflict("Runtime read retry requires a running Run.")

            attempt_no = source.attempt_no + 1
            retry = _new_runtime_attempt(
                source,
                attempt_no=attempt_no,
                status=ToolCallStatus.VALIDATED,
                owner_instance_id=owner_instance_id,
                owner_generation=owner_generation,
            )
            step.status = transition_step(
                StepStatus.OUTCOME_UNKNOWN,
                StepStatus.READY,
                via_reconciliation=True,
            ).value
            step.result_summary = ""
            step.error_code = ""
            step.error_detail = ""
            step.started_at = None
            step.finished_at = None
            step.updated_at = current
            run.error_code = ""
            run.error_detail = ""
            run.updated_at = current
            session.add(retry)
            session.add(step)
            session.add(run)
            session.flush()
            return _runtime_claim(
                run,
                step,
                retry,
                decision=RuntimeCallDecision.EXECUTE,
            )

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
    ) -> RuntimeCallClaim:
        """Persist a verified completion as a new attempt without rewriting unknown history."""

        if outcome.status is not ToolCallStatus.COMPLETED:
            raise RunConflict("Completed reconciliation requires a completed ToolOutcome.")
        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            source, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            secrets = _session_secrets(session)
            durable_outcome = _sanitize_runtime_outcome(outcome, secrets)
            serialized = canonical_json(durable_outcome.model_dump(mode="json"))
            calls = self._runtime_step_calls(session, case_id, run.run_id, step.step_id)
            latest = calls[-1]
            if latest.attempt_no > source.attempt_no:
                existing = _outcome_from_record(latest)
                if (
                    existing is None
                    or canonical_json(existing.model_dump(mode="json")) != serialized
                ):
                    raise RunConflict(
                        "Runtime ToolCall reconciliation conflicts with a later attempt."
                    )
                return _runtime_claim(run, step, latest, outcome=existing)
            if (
                ToolCallStatus(source.status) is not ToolCallStatus.OUTCOME_UNKNOWN
                or StepStatus(step.status) is not StepStatus.OUTCOME_UNKNOWN
            ):
                raise RunConflict("Runtime ToolCall is not awaiting completed reconciliation.")
            source_outcome = _outcome_from_record(source)
            if (
                source_outcome is None
                or source_outcome.status is not ToolCallStatus.OUTCOME_UNKNOWN
            ):
                raise RunDataCorruption("Unknown runtime attempt has no durable unknown outcome.")
            if RunStatus(run.status) is not RunStatus.RUNNING:
                raise RunConflict("Runtime completion reconciliation requires a running Run.")

            reconciled = _new_runtime_attempt(
                source,
                attempt_no=source.attempt_no + 1,
                status=ToolCallStatus.COMPLETED,
                owner_instance_id=owner_instance_id,
                owner_generation=owner_generation,
                outcome_json=serialized,
                finished_at=current,
            )
            reconciled.evidence_gate_status = _evidence_gate_status(
                evidence_gate_status
            ).value
            _apply_outcome(reconciled, durable_outcome, secrets)
            step.status = transition_step(
                StepStatus.OUTCOME_UNKNOWN,
                StepStatus.COMPLETED,
                via_reconciliation=True,
            ).value
            step.result_summary = durable_outcome.summary
            step.error_code = ""
            step.error_detail = ""
            step.finished_at = current
            step.updated_at = current
            run.completed_step_count += 1
            run.error_code = ""
            run.error_detail = ""
            run.updated_at = current
            session.add(reconciled)
            session.add(step)
            session.add(run)
            session.flush()
            reconciled_tool_call_id = reconciled.tool_call_id

        with self._read_session(case_id) as session:
            persisted_call, persisted_step, persisted_run = self._call_context(
                session,
                case_id,
                reconciled_tool_call_id,
            )
            persisted_outcome = _outcome_from_record(persisted_call)
            if persisted_outcome is None:
                raise RunDataCorruption(
                    "Committed runtime reconciliation outcome is missing."
                )
            return _runtime_claim(
                persisted_run,
                persisted_step,
                persisted_call,
                decision=RuntimeCallDecision.REPLAY_COMPLETED,
                outcome=persisted_outcome,
            )

    def reconcile_runtime_command(
        self,
        case_id: str,
        tool_call_id: str,
        owner_instance_id: str,
        owner_generation: int,
        *,
        now: datetime | None = None,
    ) -> RuntimeCallClaim:
        """Adopt a complete deterministic Command chain; never execute the Command here."""

        outcome = self._reconstruct_runtime_command_outcome(case_id, tool_call_id)
        if outcome is not None:
            return self.reconcile_runtime_call_completed(
                case_id,
                tool_call_id,
                owner_instance_id,
                owner_generation,
                outcome,
                now=now,
            )

        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            source, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            calls = self._runtime_step_calls(session, case_id, run.run_id, step.step_id)
            latest = calls[-1]
            if latest.attempt_no > source.attempt_no:
                return _runtime_claim(run, step, latest)
            if (
                ToolCategory(source.category) is not ToolCategory.COMMAND
                or ToolCallStatus(source.status) is not ToolCallStatus.OUTCOME_UNKNOWN
                or StepStatus(step.status) is not StepStatus.OUTCOME_UNKNOWN
            ):
                raise RunConflict("Runtime Command is not awaiting reconciliation.")
            return _runtime_claim(
                run,
                step,
                source,
                decision=RuntimeCallDecision.UNRESOLVED,
            )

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
    ) -> InvestigationRun:
        """Interrupt the current runtime generation without waiting for lease expiry."""

        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            self._require_runtime_run(run)
            status = RunStatus(run.status)
            if status in _TERMINAL_RUN_STATUSES:
                return _rebuild_run(run)
            if status is RunStatus.INTERRUPTED and not run.owner_instance_id:
                if run.error_code:
                    return _rebuild_run(run)
                if (
                    run.terminal_artifact_rel_path
                    or run.terminal_artifact_sha256
                    or run.terminal_audit_id
                ):
                    raise RunConflict(
                        "Runtime failure refinement cannot modify terminal authority."
                    )
                _validate_runtime_owner(owner_instance_id, None)
                calls = session.exec(
                    select(AgentToolCallRecord).where(
                        AgentToolCallRecord.case_id == case_id,
                        AgentToolCallRecord.run_id == run_id,
                    )
                ).all()
                if not calls:
                    raise RunConflict(
                        "Runtime failure refinement requires an unresolved ToolCall."
                    )
                latest_generation = max(call.owner_generation for call in calls)
                if (
                    owner_generation != run.owner_generation
                    or owner_generation != latest_generation
                ):
                    raise RunConflict(
                        "Runtime failure refinement owner generation is stale."
                    )
                matching_unknown = any(
                    call.owner_generation == latest_generation
                    and call.owner_instance_id == owner_instance_id
                    and ToolCallStatus(call.status) is ToolCallStatus.OUTCOME_UNKNOWN
                    for call in calls
                )
                if not matching_unknown:
                    raise RunConflict(
                        "Runtime failure refinement requires the latest unresolved owner."
                    )
                secrets = _session_secrets(session)
                run.error_code = _bounded_persistence_text(error_code, 256, secrets)
                run.error_detail = _bounded_persistence_text(
                    error_detail,
                    MAX_ERROR_CHARS,
                    secrets,
                )
                run.updated_at = current
                session.add(run)
                session.flush()
                return _rebuild_run(run)
            self._require_runtime_owner(
                run,
                owner_instance_id,
                owner_generation,
                current,
                require_unexpired=False,
            )
            secrets = _session_secrets(session)
            running_calls = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.run_id == run_id,
                    AgentToolCallRecord.status == ToolCallStatus.RUNNING.value,
                )
            ).all()
            for call in running_calls:
                step = self._step_record(session, case_id, run_id, call.step_id)
                unknown = _sanitize_runtime_outcome(
                    ToolOutcome(
                        status=ToolCallStatus.OUTCOME_UNKNOWN,
                        summary=(
                            "Runtime Tool execution outcome is unknown; "
                            "do not retry automatically."
                        ),
                        side_effects=_possible_runtime_side_effects(
                            ToolCategory(call.category)
                        ),
                        error_code=error_code,
                        error_detail=error_detail,
                    ),
                    secrets,
                )
                call.status = transition_tool_call(
                    ToolCallStatus.RUNNING,
                    ToolCallStatus.OUTCOME_UNKNOWN,
                ).value
                call.outcome_json = canonical_json(unknown.model_dump(mode="json"))
                call.finished_at = current
                _apply_outcome(call, unknown, secrets)
                step.status = transition_step(
                    StepStatus.RUNNING,
                    StepStatus.OUTCOME_UNKNOWN,
                ).value
                step.result_summary = unknown.summary
                step.error_code = unknown.error_code
                step.error_detail = unknown.error_detail
                step.finished_at = current
                step.updated_at = current
                session.add(call)
                session.add(step)

            if status is RunStatus.PLANNING:
                run.status = transition_run(status, RunStatus.PLANNING_FAILED).value
                run.finished_at = current
            elif status is RunStatus.RUNNING:
                run.status = transition_run(status, RunStatus.INTERRUPTED).value
            elif status not in {RunStatus.INTERRUPTED, RunStatus.WAITING_INPUT}:
                raise RunConflict("Runtime Run cannot be interrupted in the current state.")
            run.error_code = _bounded_persistence_text(error_code, 256, secrets)
            run.error_detail = _bounded_persistence_text(
                error_detail,
                MAX_ERROR_CHARS,
                secrets,
            )
            run.owner_instance_id = ""
            run.lease_expires_at = None
            run.updated_at = current
            session.add(run)
            session.flush()
            return _rebuild_run(run)

    def cancel_runtime_run(
        self,
        case_id: str,
        run_id: str,
        *,
        request_audit_id: str,
        owner_instance_id: str = "",
        owner_generation: int = 0,
        now: datetime | None = None,
    ) -> RuntimeCancellationResult:
        """Settle one operator cancel using a fresh, locked Run aggregate.

        The method is deliberately the only write path for the cancellation
        disposition.  It classifies latest child attempts inside the same
        transaction, creates a synthetic terminal marker only for a safe
        cancellation, and records a deterministic disposition Audit.  A
        running or structurally uncertain child remains interrupted.
        """

        current = _runtime_now(now)
        mirror_ids: list[str] = []
        result: RuntimeCancellationResult | None = None
        expected_request_audit_id = cancel_request_audit_id(case_id, run_id)
        if request_audit_id != expected_request_audit_id:
            raise RunConflict("Runtime cancellation request Audit identity is invalid.")
        try:
            with self._write_session(case_id) as session:
                # Re-read the existing disposition only after BEGIN IMMEDIATE.
                # A pre-lock read lets concurrent duplicate requests race into
                # different dispositions (cancelled vs completed_race).
                existing_projection = self._runtime_cancellation_projection_from_session(
                    session, case_id, run_id
                )
                if existing_projection is not None and existing_projection.get(
                    "disposition"
                ):
                    run = self._run_record(session, case_id, run_id)
                    self._require_runtime_run(run)
                    disposition_audit_id = str(
                        existing_projection.get("disposition_audit_id", "")
                    )
                    result = RuntimeCancellationResult(
                        run=_rebuild_run(run),
                        disposition=str(existing_projection["disposition"]),
                        request_audit_id=str(
                            existing_projection.get("request_audit_id", request_audit_id)
                        ),
                        active_child_ids=tuple(
                            existing_projection.get("active_child_ids", ())
                        ),
                        active_side_effecting_child=bool(
                            existing_projection.get("active_side_effecting_child", False)
                        ),
                        disposition_audit_id=disposition_audit_id,
                        terminal_audit_id=run.terminal_audit_id,
                        terminal_artifact_rel_path=run.terminal_artifact_rel_path,
                        terminal_artifact_sha256=run.terminal_artifact_sha256,
                        audit_refs=tuple(existing_projection.get("audit_refs", ())),
                    )
                    if result.terminal_audit_id:
                        mirror_ids.append(result.terminal_audit_id)
                    raise _CancellationAlreadySettled(result)
                run = self._run_record(session, case_id, run_id)
                self._require_runtime_run(run)
                self._require_cancel_request_audit(
                    session,
                    case_id,
                    run_id,
                    request_audit_id,
                )
                status = RunStatus(run.status)
                # ``INTERRUPTED`` is resumable for the normal Runtime owner
                # recovery path, but an operator cancel must not reinterpret
                # that already-unknown result as a new safe cancellation.
                already_interrupted = status is RunStatus.INTERRUPTED
                terminal_race = status in _TERMINAL_RUN_STATUSES or already_interrupted
                if terminal_race:
                    secrets = _session_secrets(session)
                    steps = []
                    calls = []
                    unresolved = False
                    active_side_effecting = False
                    active_child_ids = []
                    structurally_uncertain = False
                    target = status
                    disposition = "interrupted" if already_interrupted else "completed_race"
                    persisted_code = (
                        "operator_cancel_already_interrupted"
                        if already_interrupted
                        else "operator_cancel_completed_race"
                    )
                    persisted_detail = (
                        "Operator cancellation arrived after the Runtime Run had already "
                        "been interrupted; the unknown result was preserved."
                        if already_interrupted
                        else "Operator cancellation arrived after the Runtime Run had already "
                        "reached a terminal state; the original result was preserved."
                    )
                else:
                    if run.owner_instance_id:
                        if not owner_instance_id or owner_generation <= 0:
                            raise RunConflict("Runtime Run has an active owner.")
                        self._require_runtime_owner(
                            run,
                            owner_instance_id,
                            owner_generation,
                            current,
                            require_unexpired=True,
                        )

                    secrets = _session_secrets(session)
                    steps = session.exec(
                        select(InvestigationStepRecord).where(
                            InvestigationStepRecord.case_id == case_id,
                            InvestigationStepRecord.run_id == run_id,
                        )
                    ).all()
                    step_by_id = {step.step_id: step for step in steps}
                    calls = session.exec(
                        select(AgentToolCallRecord).where(
                            AgentToolCallRecord.case_id == case_id,
                            AgentToolCallRecord.run_id == run_id,
                        )
                    ).all()
                    latest_calls: dict[str, AgentToolCallRecord] = {}
                    calls_by_step: dict[str, list[AgentToolCallRecord]] = {}
                    for call in calls:
                        calls_by_step.setdefault(call.step_id, []).append(call)
                        previous = latest_calls.get(call.step_id)
                        if previous is None or call.attempt_no > previous.attempt_no:
                            latest_calls[call.step_id] = call

                    unresolved = False
                    active_side_effecting = False
                    active_child_ids: list[str] = []
                    structurally_uncertain = False

                    # A retry/reconciliation history is part of the authority.  A
                    # non-latest active or unknown attempt means the execution
                    # boundary is not proven safe, even when the newest attempt is
                    # merely VALIDATED.  Do not silently discard that history.
                    for step_id, attempts in calls_by_step.items():
                        ordered_attempts = sorted(
                            attempts,
                            key=lambda item: (item.attempt_no, item.tool_call_id),
                        )
                        seen_attempts: set[int] = set()
                        for attempt in ordered_attempts:
                            if (
                                type(attempt.attempt_no) is not int
                                or attempt.attempt_no <= 0
                                or attempt.attempt_no in seen_attempts
                            ):
                                structurally_uncertain = True
                                unresolved = True
                                active_child_ids.append(attempt.tool_call_id)
                            seen_attempts.add(attempt.attempt_no)
                        for historical in ordered_attempts[:-1]:
                            historical_step = step_by_id.get(historical.step_id)
                            if historical_step is None:
                                structurally_uncertain = True
                                unresolved = True
                                active_child_ids.append(historical.tool_call_id)
                                active_side_effecting = True
                                continue
                            authority_reason, authority_category = _cancel_call_authority(
                                run,
                                historical_step,
                                historical,
                            )
                            if authority_reason:
                                structurally_uncertain = True
                                unresolved = True
                                active_child_ids.append(historical.tool_call_id)
                                active_side_effecting = True
                                continue
                            try:
                                historical_status = ToolCallStatus(historical.status)
                                historical_category = authority_category or ToolCategory(
                                    historical.category
                                )
                            except (TypeError, ValueError):
                                structurally_uncertain = True
                                unresolved = True
                                active_child_ids.append(historical.tool_call_id)
                                active_side_effecting = True
                                continue
                            if historical_status in {
                                ToolCallStatus.PLANNED,
                                ToolCallStatus.VALIDATED,
                                ToolCallStatus.RUNNING,
                                ToolCallStatus.OUTCOME_UNKNOWN,
                            }:
                                unresolved = True
                                active_child_ids.append(historical.tool_call_id)
                                possible = _possible_runtime_side_effects(historical_category)
                                try:
                                    persisted = _call_domain(historical).side_effects
                                except (
                                    RunDataCorruption,
                                    TypeError,
                                    ValueError,
                                    KeyError,
                                    ValidationError,
                                ):
                                    _persist_cancel_outcome_unknown(
                                        historical,
                                        historical_step,
                                        current=current,
                                        secrets=secrets,
                                        reason="historical_tool_call_structure_invalid",
                                        category=historical_category,
                                    )
                                    session.add(historical)
                                    session.add(historical_step)
                                    active_side_effecting = True
                                    continue
                                active_side_effecting = active_side_effecting or any(
                                    (
                                        possible.writes_case_db or persisted.writes_case_db,
                                        possible.writes_files or persisted.writes_files,
                                        possible.writes_audit or persisted.writes_audit,
                                        possible.calls_llm or persisted.calls_llm,
                                        possible.executes_command or persisted.executes_command,
                                    )
                                )

                    invalid_latest_call_ids: set[str] = set()
                    # Validate every latest child before deciding whether its
                    # pre-execution state is safely cancellable.  In particular,
                    # never let an unknown category or a tampered Step runtime
                    # correlation fall through to the safe-cancel branch.
                    for call in latest_calls.values():
                        step = step_by_id.get(call.step_id)
                        authority_reason, authority_category = (
                            ("missing_step", None)
                            if step is None
                            else _cancel_call_authority(run, step, call)
                        )
                        if not authority_reason:
                            continue
                        invalid_latest_call_ids.add(call.tool_call_id)
                        structurally_uncertain = True
                        unresolved = True
                        active_child_ids.append(call.tool_call_id)
                        active_side_effecting = True
                        _persist_cancel_outcome_unknown(
                            call,
                            step,
                            current=current,
                            secrets=secrets,
                            reason=authority_reason,
                            category=authority_category,
                        )
                        session.add(call)
                        if step is not None:
                            session.add(step)

                    for call in sorted(
                        latest_calls.values(),
                        key=lambda item: (item.step_id, item.attempt_no, item.tool_call_id),
                    ):
                        if call.tool_call_id in invalid_latest_call_ids:
                            continue
                        step = step_by_id.get(call.step_id)
                        if step is None:
                            structurally_uncertain = True
                            unresolved = True
                            active_child_ids.append(call.tool_call_id)
                            continue
                        try:
                            call_status = ToolCallStatus(call.status)
                            step_status = StepStatus(step.status)
                        except (TypeError, ValueError):
                            structurally_uncertain = True
                            unresolved = True
                            active_child_ids.append(call.tool_call_id)
                            active_side_effecting = True
                            _persist_cancel_outcome_unknown(
                                call,
                                step,
                                current=current,
                                secrets=secrets,
                                reason="invalid_step_or_call_status",
                                category=ToolCategory(call.category),
                            )
                            session.add(call)
                            session.add(step)
                            continue

                        expected_statuses = _expected_cancel_call_statuses(step_status)
                        if expected_statuses is not None and call_status not in expected_statuses:
                            structurally_uncertain = True
                            unresolved = True
                            active_child_ids.append(call.tool_call_id)
                            active_side_effecting = True
                            _persist_cancel_outcome_unknown(
                                call,
                                step,
                                current=current,
                                secrets=secrets,
                                reason="step_call_status_mismatch",
                                category=ToolCategory(call.category),
                            )
                            session.add(call)
                            session.add(step)
                            continue

                        if call_status is ToolCallStatus.RUNNING:
                            active_child_ids.append(call.tool_call_id)
                            try:
                                category = ToolCategory(call.category)
                                possible_effects = _possible_runtime_side_effects(category)
                                persisted = _call_domain(call).side_effects
                                possible_effects = SideEffects(
                                    writes_case_db=(
                                        possible_effects.writes_case_db or persisted.writes_case_db
                                    ),
                                    writes_files=(
                                        possible_effects.writes_files or persisted.writes_files
                                    ),
                                    writes_audit=(
                                        possible_effects.writes_audit or persisted.writes_audit
                                    ),
                                    calls_llm=(
                                        possible_effects.calls_llm or persisted.calls_llm
                                    ),
                                    executes_command=(
                                        possible_effects.executes_command
                                        or persisted.executes_command
                                    ),
                                )
                                side_effecting = any(
                                    (
                                        possible_effects.writes_case_db,
                                        possible_effects.writes_files,
                                        possible_effects.writes_audit,
                                        possible_effects.calls_llm,
                                        possible_effects.executes_command,
                                    )
                                )
                            except (
                                RunDataCorruption,
                                TypeError,
                                ValueError,
                                KeyError,
                                ValidationError,
                            ):
                                category = ToolCategory.COMMAND
                                possible_effects = _possible_runtime_side_effects(category)
                                side_effecting = True
                                structurally_uncertain = True
                            active_side_effecting = active_side_effecting or side_effecting
                            outcome = _sanitize_runtime_outcome(
                                ToolOutcome(
                                    status=ToolCallStatus.OUTCOME_UNKNOWN,
                                    summary=(
                                        "Operator cancellation crossed an active Tool boundary; "
                                        "the execution outcome is unknown and must not be retried automatically."
                                    ),
                                    side_effects=possible_effects,
                                    error_code="operator_cancel_outcome_unknown",
                                    error_detail=(
                                        "The operator requested cancellation while this ToolCall "
                                        "was active."
                                    ),
                                ),
                                secrets,
                            )
                            call.status = transition_tool_call(
                                call_status,
                                ToolCallStatus.OUTCOME_UNKNOWN,
                            ).value
                            call.outcome_json = canonical_json(outcome.model_dump(mode="json"))
                            call.finished_at = current
                            _apply_outcome(call, outcome, secrets)
                            if step_status is StepStatus.RUNNING:
                                step.status = transition_step(
                                    step_status,
                                    StepStatus.OUTCOME_UNKNOWN,
                                ).value
                                step.result_summary = outcome.summary
                                step.error_code = outcome.error_code
                                step.error_detail = outcome.error_detail
                                step.finished_at = current
                                step.updated_at = current
                            else:
                                structurally_uncertain = True
                            session.add(call)
                            session.add(step)
                            unresolved = True
                            continue

                        if call_status is ToolCallStatus.OUTCOME_UNKNOWN:
                            unresolved = True
                            active_child_ids.append(call.tool_call_id)
                            try:
                                category = ToolCategory(call.category)
                                possible = _possible_runtime_side_effects(category)
                                persisted = _call_domain(call).side_effects
                                active_side_effecting = active_side_effecting or any(
                                    (
                                        possible.writes_case_db or persisted.writes_case_db,
                                        possible.writes_files or persisted.writes_files,
                                        possible.writes_audit or persisted.writes_audit,
                                        possible.calls_llm or persisted.calls_llm,
                                        possible.executes_command or persisted.executes_command,
                                    )
                                )
                            except (
                                RunDataCorruption,
                                TypeError,
                                ValueError,
                                KeyError,
                                ValidationError,
                            ):
                                structurally_uncertain = True
                                active_side_effecting = True
                                _persist_cancel_outcome_unknown(
                                    call,
                                    step,
                                    current=current,
                                    secrets=secrets,
                                    reason="outcome_unknown_tool_call_structure_invalid",
                                    category=None,
                                )
                                session.add(call)
                                session.add(step)
                            continue

                        if call_status in {
                            ToolCallStatus.PLANNED,
                            ToolCallStatus.VALIDATED,
                            ToolCallStatus.BLOCKED,
                        }:
                            if step_status not in {
                                StepStatus.PLANNED,
                                StepStatus.READY,
                                StepStatus.BLOCKED,
                            }:
                                structurally_uncertain = True
                                unresolved = True
                                active_child_ids.append(call.tool_call_id)
                                continue
                            outcome = _sanitize_runtime_outcome(
                                ToolOutcome(
                                    status=ToolCallStatus.CANCELLED,
                                    summary="Operator cancelled the ToolCall before execution.",
                                    side_effects=SideEffects(),
                                    error_code="operator_cancelled",
                                    error_detail=(
                                        "The ToolCall had not crossed its execution boundary."
                                    ),
                                ),
                                secrets,
                            )
                            call.status = transition_tool_call(
                                call_status,
                                ToolCallStatus.CANCELLED,
                            ).value
                            call.outcome_json = canonical_json(outcome.model_dump(mode="json"))
                            call.finished_at = current
                            _apply_outcome(call, outcome, secrets)
                            step.status = transition_step(
                                step_status,
                                StepStatus.CANCELLED,
                            ).value
                            step.result_summary = outcome.summary
                            step.error_code = outcome.error_code
                            step.error_detail = outcome.error_detail
                            step.finished_at = current
                            step.updated_at = current
                            session.add(call)
                            session.add(step)

                    for step in steps:
                        try:
                            step_status = StepStatus(step.status)
                        except (TypeError, ValueError):
                            structurally_uncertain = True
                            unresolved = True
                            active_child_ids.append(step.step_id)
                            continue
                        if step_status is StepStatus.OUTCOME_UNKNOWN:
                            unresolved = True
                            active_child_ids.append(step.step_id)
                            continue
                        if step_status is StepStatus.RUNNING:
                            # A running Step without a matching latest call cannot be
                            # proven to be side-effect free.
                            unresolved = True
                            active_child_ids.append(step.step_id)
                            active_side_effecting = True
                            step.status = transition_step(
                                step_status,
                                StepStatus.OUTCOME_UNKNOWN,
                            ).value
                            step.result_summary = (
                                "Operator cancellation found a running Step without a "
                                "durable latest ToolCall; the outcome is unknown."
                            )
                            step.error_code = "operator_cancel_outcome_unknown"
                            step.error_detail = (
                                "The Step execution boundary could not be matched to a "
                                "durable ToolCall."
                            )
                            step.finished_at = current
                            step.updated_at = current
                            session.add(step)
                            continue
                        if step_status in {
                            StepStatus.PLANNED,
                            StepStatus.READY,
                            StepStatus.BLOCKED,
                        }:
                            if step.step_id not in latest_calls:
                                step.status = transition_step(
                                    step_status,
                                    StepStatus.CANCELLED,
                                ).value
                                step.result_summary = "Operator cancelled the investigation Step."
                                step.error_code = "operator_cancelled"
                                step.error_detail = (
                                    "The Step had no execution-bound child at cancellation time."
                                )
                                step.finished_at = current
                                step.updated_at = current
                                session.add(step)

                    if unresolved or structurally_uncertain:
                        target = RunStatus.INTERRUPTED
                        disposition = "interrupted"
                        persisted_code = "operator_cancel_outcome_unknown"
                        persisted_detail = (
                            "Operator cancellation left an execution boundary unresolved; "
                            "reconcile the affected ToolCall before resuming."
                        )
                    else:
                        target = RunStatus.CANCELLED
                        disposition = "cancelled"
                        persisted_code = "operator_cancelled"
                        persisted_detail = (
                            "Operator cancelled the Runtime Run before an unresolved side effect boundary."
                        )

                    if status is not target:
                        run.status = transition_run(status, target).value
                    run.error_code = _bounded_persistence_text(persisted_code, 256, secrets)
                    run.error_detail = _bounded_persistence_text(
                        persisted_detail,
                        MAX_ERROR_CHARS,
                        secrets,
                    )
                    run.updated_at = current
                    run.owner_instance_id = ""
                    run.lease_expires_at = None

                terminal_audit_id = ""
                terminal_artifact_rel_path = ""
                terminal_artifact_sha256 = ""
                disposition_audit_id = cancel_disposition_audit_id(
                    request_audit_id,
                    disposition,
                )
                if target is RunStatus.CANCELLED and disposition != "completed_race":
                    terminal_audit_id = _runtime_terminal_audit_id(run_id)
                cancellation_audit_refs = [request_audit_id, disposition_audit_id]
                if terminal_audit_id:
                    cancellation_audit_refs.append(terminal_audit_id)
                if target is RunStatus.CANCELLED and disposition != "completed_race":
                    run_domain = _rebuild_run(run)
                    step_domains = [_rebuild_step(item) for item in steps]
                    call_domains = [_rebuild_call(item) for item in calls]
                    terminal_artifact_rel_path, terminal_artifact_sha256 = (
                        write_cancel_terminal_artifact(
                            self.runtime,
                            run_domain,
                            step_domains,
                            call_domains,
                            error_detail=persisted_detail,
                            cancellation_audit_refs=cancellation_audit_refs,
                        )
                    )
                    terminal_details = _runtime_terminal_audit_details(
                        run,
                        target,
                        terminal_artifact_rel_path,
                        terminal_artifact_sha256,
                    )
                    existing_terminal = session.get(AuditEventRecord, terminal_audit_id)
                    if existing_terminal is None:
                        session.add(
                            AuditEventRecord(
                                audit_id=terminal_audit_id,
                                case_id=case_id,
                                action_type=_RUNTIME_TERMINAL_AUDIT_ACTION,
                                target=run_id,
                                details_json=canonical_json(terminal_details),
                                created_at=current,
                            )
                        )
                    else:
                        _require_runtime_terminal_audit(
                            session,
                            case_id,
                            run_id,
                            terminal_audit_id,
                            terminal_details,
                        )
                    run.terminal_artifact_rel_path = terminal_artifact_rel_path
                    run.terminal_artifact_sha256 = terminal_artifact_sha256
                    run.terminal_audit_id = terminal_audit_id
                    run.finished_at = run.finished_at or current
                    mirror_ids.append(terminal_audit_id)

                disposition_details = cancel_disposition_details(
                    case_id,
                    run_id,
                    request_audit_id=request_audit_id,
                    disposition=disposition,
                    active_child_ids=active_child_ids,
                    active_side_effecting_child=active_side_effecting,
                    error_code=persisted_code,
                )
                existing_disposition = session.get(
                    AuditEventRecord,
                    disposition_audit_id,
                )
                if existing_disposition is None:
                    session.add(
                        AuditEventRecord(
                            audit_id=disposition_audit_id,
                            case_id=case_id,
                            action_type=CANCEL_DISPOSITION_AUDIT_ACTION,
                            target=run_id,
                            details_json=canonical_json(disposition_details),
                            created_at=current,
                        )
                    )
                else:
                    if (
                        existing_disposition.case_id != case_id
                        or existing_disposition.action_type
                        != CANCEL_DISPOSITION_AUDIT_ACTION
                        or existing_disposition.target != run_id
                        or existing_disposition.details_json
                        != canonical_json(disposition_details)
                    ):
                        raise RunConflict("Runtime cancellation disposition Audit conflicts.")
                if not terminal_race:
                    run.updated_at = current
                session.add(run)
                session.flush()
                result_audit_refs = list(
                    dict.fromkeys(
                        [
                            *cancellation_audit_refs,
                            *([run.terminal_audit_id] if run.terminal_audit_id else []),
                        ]
                    )
                )[:10]
                result = RuntimeCancellationResult(
                    run=_rebuild_run(run),
                    disposition=disposition,
                    request_audit_id=request_audit_id,
                    active_child_ids=tuple(sorted(set(active_child_ids))[:10]),
                    active_side_effecting_child=active_side_effecting,
                    disposition_audit_id=disposition_audit_id,
                    terminal_audit_id=terminal_audit_id,
                    terminal_artifact_rel_path=terminal_artifact_rel_path,
                    terminal_artifact_sha256=terminal_artifact_sha256,
                    audit_refs=tuple(result_audit_refs),
                )

        except _CancellationAlreadySettled as settled:
            result = settled.result

        mirror_status = "pass"
        for audit_id in [*mirror_ids, result.disposition_audit_id]:
            try:
                mirror_existing_audit_event(safe_case_dir(self.runtime, case_id), audit_id)
            except (AuditMirrorError, OSError, ValueError):
                mirror_status = "unknown"
                break
        return replace(result, audit_mirror_status=mirror_status)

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
    ) -> InvestigationRun:
        """Atomically adopt terminal refs, write the DB audit projection, and release owner."""

        target = _runtime_terminal_status(target_status)
        normalized_sha = _validate_runtime_terminal_artifact(
            self.runtime,
            case_id,
            run_id,
            terminal_artifact_rel_path,
            terminal_artifact_sha256,
        )
        current = _runtime_now(now)
        audit_id = _runtime_terminal_audit_id(run_id)
        with self._write_session(case_id) as session:
            run = self._run_record(session, case_id, run_id)
            self._require_runtime_run(run)
            audit_details = _runtime_terminal_audit_details(
                run,
                target,
                terminal_artifact_rel_path,
                normalized_sha,
            )
            if (
                run.terminal_artifact_rel_path
                or run.terminal_artifact_sha256
                or run.terminal_audit_id
            ):
                if (
                    RunStatus(run.status) is not target
                    or run.terminal_artifact_rel_path != terminal_artifact_rel_path
                    or run.terminal_artifact_sha256 != normalized_sha
                    or run.terminal_audit_id != audit_id
                ):
                    raise RunConflict("Runtime terminal projection conflicts with durable state.")
                _require_runtime_terminal_audit(
                    session,
                    case_id,
                    run_id,
                    audit_id,
                    audit_details,
                )
                if run.owner_instance_id:
                    self._require_runtime_owner(
                        run,
                        owner_instance_id,
                        owner_generation,
                        current,
                        require_unexpired=False,
                    )
                    run.owner_instance_id = ""
                    run.lease_expires_at = None
                    run.updated_at = current
                    session.add(run)
                    session.flush()
                return _rebuild_run(run)

            self._require_runtime_owner(
                run, owner_instance_id, owner_generation, current, require_unexpired=True
            )
            calls = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.run_id == run_id,
                )
            ).all()
            latest_calls_by_step: dict[str, AgentToolCallRecord] = {}
            for call in calls:
                existing = latest_calls_by_step.get(call.step_id)
                if existing is None or call.attempt_no > existing.attempt_no:
                    latest_calls_by_step[call.step_id] = call
            latest_calls = tuple(latest_calls_by_step.values())
            active_call = next(
                (
                    call
                    for call in latest_calls
                    if call.status in _ACTIVE_CALL_STATUSES
                ),
                None,
            )
            active_step = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == case_id,
                    InvestigationStepRecord.run_id == run_id,
                    InvestigationStepRecord.status.in_(
                        sorted(
                            {
                                StepStatus.PLANNED.value,
                                StepStatus.READY.value,
                                StepStatus.RUNNING.value,
                            }
                        )
                    ),
                )
            ).first()
            if active_call is not None or active_step is not None:
                raise RunConflict("Runtime Run cannot finalize with an active ToolCall.")
            unresolved_call = next(
                (
                    call
                    for call in latest_calls
                    if call.status == ToolCallStatus.OUTCOME_UNKNOWN.value
                ),
                None,
            )
            unresolved_step = session.exec(
                select(InvestigationStepRecord).where(
                    InvestigationStepRecord.case_id == case_id,
                    InvestigationStepRecord.run_id == run_id,
                    InvestigationStepRecord.status == StepStatus.OUTCOME_UNKNOWN.value,
                )
            ).first()
            if unresolved_call is not None or unresolved_step is not None:
                raise RunConflict(
                    "Runtime Run cannot finalize with an unresolved ToolCall outcome."
                )

            status = RunStatus(run.status)
            if status is not target:
                run.status = transition_run(status, target).value
            existing_audit = session.get(AuditEventRecord, audit_id)
            if existing_audit is None:
                session.add(
                    AuditEventRecord(
                        audit_id=audit_id,
                        case_id=case_id,
                        action_type=_RUNTIME_TERMINAL_AUDIT_ACTION,
                        target=run_id,
                        details_json=canonical_json(audit_details),
                        created_at=current,
                    )
                )
            else:
                _require_runtime_terminal_audit(
                    session,
                    case_id,
                    run_id,
                    audit_id,
                    audit_details,
                )
            secrets = _session_secrets(session)
            run.terminal_artifact_rel_path = terminal_artifact_rel_path
            run.terminal_artifact_sha256 = normalized_sha
            run.terminal_audit_id = audit_id
            run.error_code = _bounded_persistence_text(error_code, 256, secrets)
            run.error_detail = _bounded_persistence_text(
                error_detail,
                MAX_ERROR_CHARS,
                secrets,
            )
            run.finished_at = run.finished_at or current
            run.updated_at = current
            run.owner_instance_id = ""
            run.lease_expires_at = None
            session.add(run)
            session.flush()
            return _rebuild_run(run)

    def recover_expired_runtime_owners(
        self,
        case_id: str,
        *,
        now: datetime,
    ) -> list[str]:
        current = _runtime_now(now)
        with self._write_session(case_id) as session:
            runs = session.exec(
                select(InvestigationRunRecord).where(
                    InvestigationRunRecord.case_id == case_id,
                    InvestigationRunRecord.planner_mode == PlannerMode.CODEX_RUNTIME.value,
                )
            ).all()
            recovered: list[str] = []
            for run in sorted(runs, key=lambda item: item.run_id):
                if (
                    not run.owner_instance_id
                    or run.lease_expires_at is None
                    or run.lease_expires_at > current
                ):
                    continue
                self._recover_expired_runtime_run(session, run, current)
                recovered.append(run.run_id)
            return recovered

    def get_runtime_outcome(self, case_id: str, tool_call_id: str) -> ToolOutcome | None:
        with self._read_session(case_id) as session:
            call = session.exec(
                select(AgentToolCallRecord).where(
                    AgentToolCallRecord.case_id == case_id,
                    AgentToolCallRecord.tool_call_id == tool_call_id,
                )
            ).first()
            if call is None:
                raise RunNotFound("ToolCall was not found in the current Case.")
            return _outcome_from_record(call)

    @staticmethod
    def _runtime_step_calls(
        session: Session,
        case_id: str,
        run_id: str,
        step_id: str,
    ) -> list[AgentToolCallRecord]:
        calls = session.exec(
            select(AgentToolCallRecord)
            .where(
                AgentToolCallRecord.case_id == case_id,
                AgentToolCallRecord.run_id == run_id,
                AgentToolCallRecord.step_id == step_id,
            )
            .order_by(AgentToolCallRecord.attempt_no)
        ).all()
        if not calls:
            raise RunDataCorruption("Runtime Step has no durable ToolCall attempt.")
        return list(calls)

    def _reconstruct_runtime_command_outcome(
        self,
        case_id: str,
        tool_call_id: str,
    ) -> ToolOutcome | None:
        with self._read_session(case_id) as session:
            source, step, run = self._call_context(session, case_id, tool_call_id)
            self._require_runtime_run(run)
            calls = self._runtime_step_calls(session, case_id, run.run_id, step.step_id)
            if calls[-1].attempt_no > source.attempt_no:
                return None
            if (
                ToolCategory(source.category) is not ToolCategory.COMMAND
                or ToolCallStatus(source.status) is not ToolCallStatus.OUTCOME_UNKNOWN
                or StepStatus(step.status) is not StepStatus.OUTCOME_UNKNOWN
            ):
                raise RunConflict("Runtime Command is not awaiting reconciliation.")
            try:
                arguments = json.loads(source.input_json)
            except (json.JSONDecodeError, TypeError, ValueError):
                raise RunDataCorruption("Runtime Command input is invalid.") from None
            if not isinstance(arguments, dict):
                raise RunDataCorruption("Runtime Command input is invalid.")

            command_id = runtime_command_id(source.tool_call_id)
            command = session.get(CommandRecord, command_id)
            if command is None or not command.evidence_id:
                return None
            evidence = session.get(EvidenceRecord, command.evidence_id)
            if evidence is None:
                return None
            audits = session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.case_id == case_id,
                    AuditEventRecord.action_type == "command.finished",
                    AuditEventRecord.target == command_id,
                )
            ).all()
            configured_secrets = get_minimax_api_key_values(
                self.runtime.config_dir
            )
            return _runtime_command_outcome_from_chain(
                self.runtime,
                case_id,
                source,
                arguments,
                command,
                evidence,
                list(audits),
                configured_secrets,
            )

    @staticmethod
    def _require_runtime_run(run: InvestigationRunRecord) -> None:
        if PlannerMode(run.planner_mode) is not PlannerMode.CODEX_RUNTIME:
            raise RunConflict("Run does not use the Codex runtime projection mode.")

    @staticmethod
    def _require_runtime_owner(
        run: InvestigationRunRecord,
        owner_instance_id: str,
        owner_generation: int,
        now: datetime,
        *,
        require_unexpired: bool,
    ) -> None:
        if (
            run.owner_instance_id != owner_instance_id
            or run.owner_generation != owner_generation
        ):
            raise RunConflict("Runtime owner identity or generation is stale.")
        if require_unexpired and (
            run.lease_expires_at is None or run.lease_expires_at <= now
        ):
            raise RunConflict("Runtime owner lease has expired.")

    @staticmethod
    def _require_runtime_turn_correlation(
        run: InvestigationRunRecord,
        correlation: RuntimeToolCallCorrelation,
    ) -> None:
        if (
            not run.runtime_thread_id
            or not run.runtime_turn_id
            or run.runtime_thread_id != correlation.runtime_thread_id
            or run.runtime_turn_id != correlation.runtime_turn_id
        ):
            raise RunConflict("Runtime Thread/Turn correlation does not match the Run.")

    @staticmethod
    def _require_cancel_request_audit(
        session: Session,
        case_id: str,
        run_id: str,
        request_audit_id: str,
    ) -> None:
        expected_id = cancel_request_audit_id(case_id, run_id)
        if request_audit_id != expected_id:
            raise RunConflict("Runtime cancellation request Audit identity is invalid.")
        record = session.get(AuditEventRecord, expected_id)
        expected_details = cancel_request_details(case_id, run_id)
        if (
            record is None
            or record.case_id != case_id
            or record.action_type != CANCEL_REQUEST_AUDIT_ACTION
            or record.target != run_id
            or record.details_json != canonical_json(expected_details)
        ):
            raise RunConflict("Runtime cancellation request Audit is missing or conflicts.")

    @staticmethod
    def _require_exact_runtime_call(
        step: InvestigationStepRecord,
        call: AgentToolCallRecord,
        correlation: RuntimeToolCallCorrelation,
    ) -> None:
        if (
            step.runtime_call_id != correlation.runtime_call_id
            or step.tool_name != correlation.tool_name
            or step.tool_version != correlation.tool_version
            or call.tool_name != correlation.tool_name
            or call.tool_version != correlation.tool_version
            or call.category != correlation.category.value
            or call.input_sha256 != correlation.input_sha256
        ):
            raise RunConflict("Runtime ToolCall correlation identity conflicts with durable state.")

    def _recover_expired_runtime_run(
        self,
        session: Session,
        run: InvestigationRunRecord,
        now: datetime,
    ) -> None:
        calls = session.exec(
            select(AgentToolCallRecord).where(
                AgentToolCallRecord.case_id == run.case_id,
                AgentToolCallRecord.run_id == run.run_id,
                AgentToolCallRecord.status == ToolCallStatus.RUNNING.value,
            )
        ).all()
        secrets = _session_secrets(session)
        for call in calls:
            step = self._step_record(session, run.case_id, run.run_id, call.step_id)
            unknown = ToolOutcome(
                status=ToolCallStatus.OUTCOME_UNKNOWN,
                summary="Runtime Tool execution outcome is unknown; do not retry automatically.",
                side_effects=_possible_runtime_side_effects(ToolCategory(call.category)),
                error_code="runtime_owner_expired",
            )
            durable = _sanitize_runtime_outcome(unknown, secrets)
            call.status = transition_tool_call(
                ToolCallStatus.RUNNING, ToolCallStatus.OUTCOME_UNKNOWN
            ).value
            call.outcome_json = canonical_json(durable.model_dump(mode="json"))
            call.finished_at = now
            _apply_outcome(call, durable, secrets)
            step.status = transition_step(
                StepStatus.RUNNING, StepStatus.OUTCOME_UNKNOWN
            ).value
            step.error_code = durable.error_code
            step.result_summary = durable.summary
            step.finished_at = now
            step.updated_at = now
            session.add(call)
            session.add(step)
        status = RunStatus(run.status)
        if status is RunStatus.PLANNING:
            run.status = transition_run(
                RunStatus.PLANNING,
                RunStatus.PLANNING_FAILED,
            ).value
            run.finished_at = now
        elif status is RunStatus.RUNNING:
            run.status = transition_run(RunStatus.RUNNING, RunStatus.INTERRUPTED).value
        elif status is RunStatus.WAITING_INPUT:
            resumed = transition_run(RunStatus.WAITING_INPUT, RunStatus.RUNNING)
            run.status = transition_run(resumed, RunStatus.INTERRUPTED).value
        if status not in _TERMINAL_RUN_STATUSES:
            run.error_code = "expired_owner_recovered"
            run.error_detail = (
                "Runtime owner lease expired before the backend could finish the Run."
            )
        run.owner_instance_id = ""
        run.lease_expires_at = None
        run.updated_at = now
        session.add(run)


def _runtime_now(value: datetime | None) -> datetime:
    current = value or utc_now()
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("Runtime projection timestamps must be timezone-aware.")
    return current.astimezone(timezone.utc)


def _validate_runtime_owner(owner_instance_id: str, owner_observed_pid: int | None) -> None:
    try:
        parsed = UUID(owner_instance_id)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Runtime owner identity must be a canonical UUID.") from None
    if str(parsed) != owner_instance_id:
        raise ValueError("Runtime owner identity must be a canonical UUID.")
    if owner_observed_pid is not None and (
        type(owner_observed_pid) is not int or owner_observed_pid <= 0
    ):
        raise ValueError("owner_observed_pid must be a positive strict integer.")


def _validate_runtime_identifier(name: str, value: str) -> None:
    if type(value) is not str or not value or len(value) > 256:
        raise ValueError(f"{name} must be a bounded non-empty string.")


def _runtime_lease(record: InvestigationRunRecord) -> RuntimeOwnerLease:
    if record.lease_expires_at is None:
        raise RunDataCorruption("Runtime owner lease expiry is missing.")
    return RuntimeOwnerLease(
        case_id=record.case_id,
        run_id=record.run_id,
        owner_instance_id=record.owner_instance_id,
        owner_generation=record.owner_generation,
        owner_observed_pid=record.owner_observed_pid,
        lease_expires_at=record.lease_expires_at,
    )


def _new_runtime_attempt(
    source: AgentToolCallRecord,
    *,
    attempt_no: int,
    status: ToolCallStatus,
    owner_instance_id: str,
    owner_generation: int,
    outcome_json: str = "{}",
    finished_at: datetime | None = None,
) -> AgentToolCallRecord:
    return AgentToolCallRecord(
        tool_call_id=f"AGTC-RUNTIME-{source.idempotency_key[:24]}-{attempt_no:02d}",
        run_id=source.run_id,
        step_id=source.step_id,
        case_id=source.case_id,
        attempt_no=attempt_no,
        tool_name=source.tool_name,
        tool_version=source.tool_version,
        category=source.category,
        status=status.value,
        idempotency_key=source.idempotency_key,
        input_json=source.input_json,
        input_sha256=source.input_sha256,
        outcome_json=outcome_json,
        owner_instance_id=owner_instance_id,
        owner_generation=owner_generation,
        finished_at=finished_at,
    )


def _runtime_command_outcome_from_chain(
    runtime: RuntimePaths,
    case_id: str,
    source: AgentToolCallRecord,
    arguments: dict,
    command: CommandRecord,
    evidence: EvidenceRecord,
    audits: list[AuditEventRecord],
    secret_values: tuple[str, ...],
) -> ToolOutcome | None:
    """Validate the full Command/Evidence/Artifact/Audit chain without mutating it."""

    try:
        command_id = runtime_command_id(source.tool_call_id)
        if set(arguments) - {"command_text", "shell_type", "timeout_seconds"}:
            return None
        command_text = arguments.get("command_text")
        shell_type = arguments.get("shell_type", "powershell")
        timeout_seconds = arguments.get("timeout_seconds", 120)
        if (
            type(command_text) is not str
            or not command_text
            or shell_type not in {"powershell", "cmd"}
            or type(timeout_seconds) is not int
            or not 1 <= timeout_seconds <= 180
        ):
            return None
        if (
            command.command_id != command_id
            or command.case_id != case_id
            or command.generated_by != "codex_cli_runtime"
            or command.prompt_context_id != source.tool_call_id
            or command.command_text != command_text
            or command.shell_type != shell_type
            or command.exit_code is None
            or command.started_at is None
            or command.finished_at is None
            or not command.evidence_id
            or not re.fullmatch(r"[0-9a-fA-F]{64}", command.output_sha256 or "")
        ):
            return None

        # Reconciliation must enforce the same descendant-alias boundary as the
        # live Command Executor.  Resolving an existing junction here would
        # otherwise turn a cross-Case target into an apparently valid chain and
        # adopt it as a completed runtime call.
        safe_case_managed_path(runtime, case_id, Path("evidence") / "commands")
        stdout_path = safe_case_managed_path(
            runtime,
            case_id,
            Path("evidence") / "commands" / f"{command_id}.stdout.txt",
        )
        stderr_path = safe_case_managed_path(
            runtime,
            case_id,
            Path("evidence") / "commands" / f"{command_id}.stderr.txt",
        )
        evidence_path = safe_case_managed_path(
            runtime,
            case_id,
            Path("evidence") / "commands" / f"{command_id}.evidence.json",
        )
        for path in (stdout_path, stderr_path, evidence_path):
            if not path.is_file():
                return None
        stdout_rel = runtime.rel_to_home(stdout_path).as_posix()
        stderr_rel = runtime.rel_to_home(stderr_path).as_posix()
        evidence_rel = runtime.rel_to_home(evidence_path).as_posix()
        if (
            command.stdout_rel_path != stdout_rel
            or command.stderr_rel_path != stderr_rel
            or command.evidence_rel_path != evidence_rel
        ):
            return None

        payload = json.loads(evidence_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None
        required_payload = {
            "command_id": command.command_id,
            "case_id": command.case_id,
            "task_id": command.task_id,
            "generated_by": command.generated_by,
            "prompt_context_id": command.prompt_context_id,
            "command_text": command.command_text,
            "shell_type": command.shell_type,
            "cwd_abs": command.cwd_abs,
            "cwd_rel": command.cwd_rel,
            "traceusb_home_abs": command.traceusb_home_abs,
            "case_dir_abs": command.case_dir_abs,
            "stdout_abs_path": command.stdout_abs_path,
            "stderr_abs_path": command.stderr_abs_path,
            "stdout_rel_path": command.stdout_rel_path,
            "stderr_rel_path": command.stderr_rel_path,
            "evidence_abs_path": command.evidence_abs_path,
            "evidence_rel_path": command.evidence_rel_path,
            "exit_code": command.exit_code,
            "started_at": command.started_at.isoformat(),
            "finished_at": command.finished_at.isoformat(),
            "evidence_id": command.evidence_id,
            "output_sha256": command.output_sha256,
        }
        if any(payload.get(key) != value for key, value in required_payload.items()):
            return None
        without_hash = {key: value for key, value in payload.items() if key != "output_sha256"}
        recomputed_output_sha = _runtime_command_output_sha256(
            stdout_path,
            stderr_path,
            without_hash,
        )
        if recomputed_output_sha != command.output_sha256.lower():
            return None

        if (
            evidence.evidence_id != command.evidence_id
            or evidence.case_id != case_id
            or evidence.source_type != "command_output"
            or evidence.original_filename != evidence_path.name
            or evidence.stored_abs_path != command.evidence_abs_path
            or evidence.stored_rel_path != evidence_rel
            or evidence.sha256.lower() != recomputed_output_sha
            or evidence.size != evidence_path.stat().st_size
            or evidence.related_task_id != command.task_id
            or evidence.related_command_id != command_id
        ):
            return None
        notes = json.loads(evidence.notes or "{}")
        expected_notes = {
            "stdout_abs_path": command.stdout_abs_path,
            "stderr_abs_path": command.stderr_abs_path,
            "stdout_rel_path": stdout_rel,
            "stderr_rel_path": stderr_rel,
            "output_sha256": recomputed_output_sha,
        }
        if not isinstance(notes, dict) or any(
            notes.get(key) != value for key, value in expected_notes.items()
        ):
            return None

        if len(audits) != 1:
            return None
        audit = audits[0]
        audit_details = json.loads(audit.details_json)
        if not isinstance(audit_details, dict):
            return None
        required_audit = {
            **required_payload,
            "task_id": command.task_id,
            "generated_by": command.generated_by,
            "prompt_context_id": source.tool_call_id,
        }
        if any(audit_details.get(key) != value for key, value in required_audit.items()):
            return None

        stdout_sha = _sha256_runtime_file(stdout_path)
        stderr_sha = _sha256_runtime_file(stderr_path)
        evidence_sha = _sha256_runtime_file(evidence_path)
        return ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary=(
                f"Command {command_id} completed with exit_code={command.exit_code}; "
                f"Evidence {command.evidence_id}, output_sha256={recomputed_output_sha}."
            ),
            details={
                "command_id": command_id,
                "exit_code": command.exit_code,
                "output_sha256": recomputed_output_sha,
                "stdout_rel_path": stdout_rel,
                "stderr_rel_path": stderr_rel,
                "evidence_rel_path": evidence_rel,
                "stdout_preview": build_command_output_preview(
                    stdout_path,
                    secret_values,
                ),
                "stderr_preview": build_command_output_preview(
                    stderr_path,
                    secret_values,
                ),
            },
            evidence_refs=[command.evidence_id],
            artifact_refs=[
                ArtifactRef(kind="command_stdout", rel_path=stdout_rel, sha256=stdout_sha),
                ArtifactRef(kind="command_stderr", rel_path=stderr_rel, sha256=stderr_sha),
                ArtifactRef(
                    kind="command_evidence",
                    rel_path=evidence_rel,
                    sha256=evidence_sha,
                ),
            ],
            audit_refs=[audit.audit_id],
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
                executes_command=True,
            ),
        )
    except (
        json.JSONDecodeError,
        OSError,
        TypeError,
        ValueError,
    ):
        return None


def _runtime_command_output_sha256(
    stdout_path: Path,
    stderr_path: Path,
    evidence_without_hash: dict,
) -> str:
    digest = hashlib.sha256()
    for path in (stdout_path, stderr_path):
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    digest.update(
        json.dumps(
            evidence_without_hash,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )
    return digest.hexdigest()


def _sha256_runtime_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _runtime_terminal_status(value: RunStatus) -> RunStatus:
    try:
        status = RunStatus(value)
    except (TypeError, ValueError):
        raise RunConflict("Unknown runtime terminal Run status.") from None
    if status not in {
        RunStatus.COMPLETED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }:
        raise RunConflict("Runtime terminal projection requires a terminal Run status.")
    return status


def _validate_runtime_terminal_artifact(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    rel_path: str,
    expected_sha256: str,
) -> str:
    expected_rel = runtime.rel_to_home(
        safe_case_dir(runtime, case_id) / "ai" / "agent" / f"AGTURN-{run_id}.json"
    ).as_posix()
    normalized_sha = str(expected_sha256 or "").lower()
    if rel_path != expected_rel:
        raise RunConflict("Runtime terminal Artifact path is not deterministic.")
    if re.fullmatch(r"[0-9a-f]{64}", normalized_sha) is None:
        raise RunConflict("Runtime terminal Artifact SHA256 is invalid.")
    try:
        path = runtime.abs_from_rel(rel_path)
        path.relative_to(safe_case_dir(runtime, case_id).resolve())
        if not path.is_file() or _sha256_runtime_file(path) != normalized_sha:
            raise RunConflict("Runtime terminal Artifact is missing or has changed.")
    except (OSError, ValueError):
        raise RunConflict("Runtime terminal Artifact is missing or has changed.") from None
    return normalized_sha


def _runtime_terminal_audit_id(run_id: str) -> str:
    return f"AUD-AGTURN-{hashlib.sha256(run_id.encode('utf-8')).hexdigest()[:24]}"


def _runtime_terminal_audit_details(
    run: InvestigationRunRecord,
    target: RunStatus,
    rel_path: str,
    sha256: str,
) -> dict:
    return {
        "schema_version": "traceusb.agent_turn_finalize.v1",
        "case_id": run.case_id,
        "run_id": run.run_id,
        "runtime_thread_id": run.runtime_thread_id,
        "runtime_turn_id": run.runtime_turn_id,
        "status": target.value,
        "terminal_artifact_rel_path": rel_path,
        "terminal_artifact_sha256": sha256,
        "advisory": True,
        "confirmed_fact": False,
    }


def _require_runtime_terminal_audit(
    session: Session,
    case_id: str,
    run_id: str,
    audit_id: str,
    expected_details: dict,
) -> None:
    audit = session.get(AuditEventRecord, audit_id)
    if audit is None:
        raise RunDataCorruption("Runtime terminal Audit projection is missing.")
    try:
        details = json.loads(audit.details_json)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise RunDataCorruption("Runtime terminal Audit projection is invalid.") from None
    if (
        audit.case_id != case_id
        or audit.action_type != _RUNTIME_TERMINAL_AUDIT_ACTION
        or audit.target != run_id
        or canonical_json(details) != canonical_json(expected_details)
    ):
        raise RunConflict("Runtime terminal Audit projection conflicts with durable state.")


def _outcome_from_record(record: AgentToolCallRecord) -> ToolOutcome | None:
    serialized = record.outcome_json
    if not serialized or serialized == "{}":
        return None
    try:
        payload = json.loads(serialized)
        if not isinstance(payload, dict) or not payload:
            raise ValueError
        return ToolOutcome.model_validate(payload)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError, KeyError):
        raise RunDataCorruption("Persisted runtime ToolOutcome is invalid.") from None


def _runtime_claim(
    run: InvestigationRunRecord,
    step: InvestigationStepRecord,
    call: AgentToolCallRecord,
    *,
    decision: RuntimeCallDecision | None = None,
    outcome: ToolOutcome | None = None,
) -> RuntimeCallClaim:
    durable_outcome = outcome if outcome is not None else _outcome_from_record(call)
    if decision is None:
        if durable_outcome is not None:
            decision = (
                RuntimeCallDecision.UNRESOLVED
                if durable_outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
                else RuntimeCallDecision.REPLAY_COMPLETED
            )
        else:
            status = ToolCallStatus(call.status)
            if status is ToolCallStatus.VALIDATED:
                decision = RuntimeCallDecision.EXECUTE
            elif status is ToolCallStatus.RUNNING:
                decision = RuntimeCallDecision.BUSY
            elif status is ToolCallStatus.OUTCOME_UNKNOWN:
                decision = RuntimeCallDecision.UNRESOLVED
            else:
                raise RunDataCorruption(
                    "Runtime ToolCall terminal state has no durable outcome."
                )
    return RuntimeCallClaim(
        decision=decision,
        run_id=run.run_id,
        runtime_call_id=step.runtime_call_id,
        step_id=step.step_id,
        tool_call_id=call.tool_call_id,
        attempt_no=call.attempt_no,
        owner_instance_id=call.owner_instance_id,
        owner_generation=call.owner_generation,
        outcome=durable_outcome,
        error_code=call.error_code,
    )


def _sanitize_runtime_outcome(
    outcome: ToolOutcome,
    secret_values: tuple[str, ...],
) -> ToolOutcome:
    payload = outcome.model_dump(mode="json")
    payload["artifact_refs"] = _sanitize_artifact_refs(
        outcome.artifact_refs,
        secret_values,
    )
    for key in (
        "summary",
        "details",
        "claims",
        "evidence_refs",
        "audit_refs",
        "blockers",
        "error_code",
        "error_detail",
    ):
        payload[key] = _sanitize_for_persistence(payload[key], secret_values)
    try:
        return ToolOutcome.model_validate(payload)
    except (ValidationError, TypeError, ValueError):
        raise RunConflict("Runtime ToolOutcome cannot be safely persisted.") from None


def _finish_runtime_step(
    step: InvestigationStepRecord,
    run: InvestigationRunRecord,
    outcome: ToolOutcome,
    now: datetime,
) -> None:
    current = StepStatus(step.status)
    if outcome.status is ToolCallStatus.COMPLETED:
        target = StepStatus.COMPLETED
    elif outcome.status is ToolCallStatus.BLOCKED:
        target = StepStatus.BLOCKED
    elif outcome.status is ToolCallStatus.OUTCOME_UNKNOWN:
        target = StepStatus.OUTCOME_UNKNOWN
    elif outcome.status is ToolCallStatus.CANCELLED:
        target = StepStatus.CANCELLED
    else:
        target = StepStatus.FAILED
    step.status = transition_step(current, target).value
    step.result_summary = outcome.summary
    step.error_code = outcome.error_code
    step.error_detail = outcome.error_detail
    step.finished_at = now
    step.updated_at = now
    if target is StepStatus.COMPLETED:
        run.completed_step_count += 1
    elif target is StepStatus.BLOCKED and RunStatus(run.status) is RunStatus.RUNNING:
        run.status = transition_run(RunStatus.RUNNING, RunStatus.WAITING_INPUT).value
    elif target is StepStatus.OUTCOME_UNKNOWN and RunStatus(run.status) is RunStatus.RUNNING:
        run.status = transition_run(RunStatus.RUNNING, RunStatus.INTERRUPTED).value
        run.owner_instance_id = ""
        run.lease_expires_at = None
    run.updated_at = now


def _possible_runtime_side_effects(category: ToolCategory) -> SideEffects:
    if category is ToolCategory.READ:
        return SideEffects()
    if category is ToolCategory.WRITE_ARTIFACT:
        return SideEffects(writes_files=True, writes_audit=True)
    if category is ToolCategory.WRITE_CASE:
        # Some WRITE_CASE tools (notably claim_propose) mirror their durable
        # audit into audit.log. Recovery must conservatively report every
        # possible side effect after the running boundary.
        return SideEffects(
            writes_case_db=True,
            writes_files=True,
            writes_audit=True,
        )
    return SideEffects(
        writes_case_db=True,
        writes_files=True,
        writes_audit=True,
        executes_command=True,
    )


def _expected_cancel_call_statuses(
    step_status: StepStatus,
) -> frozenset[ToolCallStatus] | None:
    """Return coherent latest-attempt statuses for a Step.

    A ``None`` result means the Step may legitimately have no ToolCall (for
    example a planned or blocked step).  Any explicit mismatch is treated as
    unknown by the cancellation classifier instead of being guessed safe.
    """

    mapping: dict[StepStatus, frozenset[ToolCallStatus]] = {
        StepStatus.PLANNED: frozenset(
            {ToolCallStatus.PLANNED, ToolCallStatus.VALIDATED}
        ),
        StepStatus.RUNNING: frozenset({ToolCallStatus.RUNNING}),
        StepStatus.OUTCOME_UNKNOWN: frozenset({ToolCallStatus.OUTCOME_UNKNOWN}),
        StepStatus.READY: frozenset({ToolCallStatus.VALIDATED}),
        StepStatus.COMPLETED: frozenset({ToolCallStatus.COMPLETED}),
        StepStatus.FAILED: frozenset(
            {ToolCallStatus.FAILED, ToolCallStatus.TIMED_OUT}
        ),
        StepStatus.CANCELLED: frozenset({ToolCallStatus.CANCELLED}),
        StepStatus.BLOCKED: frozenset({ToolCallStatus.BLOCKED}),
    }
    return mapping.get(step_status)


def _cancel_call_authority(
    run: InvestigationRunRecord,
    step: InvestigationStepRecord,
    call: AgentToolCallRecord,
) -> tuple[str, ToolCategory | None]:
    """Validate the durable identity needed before classifying a cancel as safe.

    Cancellation is a destructive interpretation of an in-flight boundary.  A
    missing runtime correlation, a Step/Call mismatch, or an invalid category
    therefore cannot be treated as a pre-execution child.  Returning a reason
    instead of raising lets the write transaction persist ``outcome_unknown``
    and a durable interruption disposition.
    """

    try:
        category = ToolCategory(call.category)
    except (TypeError, ValueError):
        return "invalid_tool_category", None
    if (
        run.case_id != call.case_id
        or run.run_id != call.run_id
        or step.case_id != run.case_id
        or step.run_id != run.run_id
        or call.step_id != step.step_id
        or not isinstance(run.runtime_thread_id, str)
        or not run.runtime_thread_id
        or not isinstance(run.runtime_turn_id, str)
        or not run.runtime_turn_id
        or not isinstance(step.runtime_call_id, str)
        or not step.runtime_call_id
        or step.tool_name != call.tool_name
        or step.tool_version != call.tool_version
        or step.idempotency_key != call.idempotency_key
        or not isinstance(step.arguments_json, str)
        or not isinstance(call.input_json, str)
        or not isinstance(call.input_sha256, str)
        or step.arguments_json != call.input_json
        or call.input_sha256
        != hashlib.sha256(call.input_json.encode("utf-8")).hexdigest()
    ):
        return "runtime_call_authority_mismatch", category
    return "", category


def _cancel_call_side_effects(
    call: AgentToolCallRecord,
    category: ToolCategory | None,
) -> SideEffects:
    """Return a conservative effect envelope even for malformed records."""

    possible = _possible_runtime_side_effects(category or ToolCategory.COMMAND)
    try:
        persisted = _call_domain(call).side_effects
    except (
        RunDataCorruption,
        json.JSONDecodeError,
        ValidationError,
        TypeError,
        ValueError,
        KeyError,
    ):
        return _possible_runtime_side_effects(ToolCategory.COMMAND)
    return SideEffects(
        writes_case_db=possible.writes_case_db or persisted.writes_case_db,
        writes_files=possible.writes_files or persisted.writes_files,
        writes_audit=possible.writes_audit or persisted.writes_audit,
        calls_llm=possible.calls_llm or persisted.calls_llm,
        executes_command=possible.executes_command or persisted.executes_command,
    )


def _persist_cancel_outcome_unknown(
    call: AgentToolCallRecord,
    step: InvestigationStepRecord | None,
    *,
    current: datetime,
    secrets: tuple[str, ...],
    reason: str,
    category: ToolCategory | None,
) -> SideEffects:
    """Persist a conservative unknown result for an invalid active boundary.

    Normal transition maps intentionally do not permit a guessed terminal
    status to become unknown.  Authority corruption is the exceptional case:
    it must be represented durably, so every affected ToolCall/Step is written
    to ``outcome_unknown`` directly and remains eligible only for explicit
    reconciliation.  Keeping a completed/failed record after its authority is
    invalid would expose an untrusted result as if it were authoritative.
    """

    effects = _cancel_call_side_effects(call, category)
    outcome = _sanitize_runtime_outcome(
        ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary=(
                "Runtime cancellation found an invalid ToolCall authority; "
                "the execution outcome is unknown and must be reconciled explicitly."
            ),
            side_effects=effects,
            error_code="operator_cancel_authority_unknown",
            error_detail=f"Cancellation authority validation failed: {reason}.",
        ),
        secrets,
    )
    # This exceptional path deliberately bypasses the normal transition map:
    # a malformed terminal row must not remain readable as a trusted result.
    call.status = ToolCallStatus.OUTCOME_UNKNOWN.value
    call.outcome_json = canonical_json(outcome.model_dump(mode="json"))
    call.finished_at = current
    _apply_outcome(call, outcome, secrets)
    if step is not None:
        step.status = StepStatus.OUTCOME_UNKNOWN.value
        step.result_summary = (
            "Runtime Step authority is invalid; execution outcome is unknown."
        )
        step.error_code = "operator_cancel_authority_unknown"
        step.error_detail = f"Cancellation authority validation failed: {reason}."
        step.finished_at = current
        step.updated_at = current
    return effects


def _run_domain(record: InvestigationRunRecord) -> InvestigationRun:
    return InvestigationRun(
        run_id=record.run_id,
        case_id=record.case_id,
        goal=record.goal,
        status=RunStatus(record.status),
        planner_mode=PlannerMode(record.planner_mode),
        fallback_reason=record.fallback_reason,
        bootstrap_refs=json.loads(record.bootstrap_refs_json),
        plan_revision=record.plan_revision,
        max_steps=record.max_steps,
        completed_step_count=record.completed_step_count,
        owner_instance_id=record.owner_instance_id,
        lease_expires_at=record.lease_expires_at,
        runtime_thread_id=record.runtime_thread_id,
        runtime_turn_id=record.runtime_turn_id,
        owner_generation=record.owner_generation,
        owner_observed_pid=record.owner_observed_pid,
        terminal_artifact_rel_path=record.terminal_artifact_rel_path,
        terminal_artifact_sha256=record.terminal_artifact_sha256,
        terminal_audit_id=record.terminal_audit_id,
        created_at=record.created_at,
        updated_at=record.updated_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        error_code=record.error_code,
        error_detail=record.error_detail,
    )


def _is_cancel_authority_unknown(record: Any) -> bool:
    return (
        getattr(record, "status", None) == ToolCallStatus.OUTCOME_UNKNOWN.value
        and getattr(record, "error_code", None) == "operator_cancel_authority_unknown"
    )


def _decode_cancel_json(record: Any, raw: str, fallback: Any) -> Any:
    try:
        return json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        if _is_cancel_authority_unknown(record):
            return fallback
        raise


def _step_domain(record: InvestigationStepRecord) -> InvestigationStep:
    authority_unknown = _is_cancel_authority_unknown(record)
    try:
        step_status = StepStatus(record.status)
    except (TypeError, ValueError):
        if not authority_unknown:
            raise
        step_status = StepStatus.OUTCOME_UNKNOWN
    idempotency_key = record.idempotency_key
    if not isinstance(idempotency_key, str) or not idempotency_key:
        if not authority_unknown:
            raise RunDataCorruption("Persisted Investigation Step idempotency key is invalid.")
        idempotency_key = f"recovered-{hashlib.sha256(record.step_id.encode('utf-8')).hexdigest()[:64]}"
    arguments = _decode_cancel_json(record, record.arguments_json, {})
    depends_on = _decode_cancel_json(record, record.depends_on_json, [])
    if not isinstance(arguments, dict):
        if not authority_unknown:
            raise RunDataCorruption("Persisted Investigation Step arguments are invalid.")
        arguments = {}
    if not isinstance(depends_on, list):
        if not authority_unknown:
            raise RunDataCorruption("Persisted Investigation Step dependencies are invalid.")
        depends_on = []
    return InvestigationStep(
        step_id=record.step_id,
        run_id=record.run_id,
        case_id=record.case_id,
        plan_revision=record.plan_revision,
        sequence=record.sequence,
        title=record.title,
        tool_name=record.tool_name,
        tool_version=record.tool_version,
        arguments=arguments,
        depends_on=[item for item in depends_on if isinstance(item, str)],
        status=step_status,
        idempotency_key=idempotency_key,
        runtime_call_id=(
            record.runtime_call_id
            if isinstance(record.runtime_call_id, str)
            else ""
        ),
        result_summary=record.result_summary,
        error_code=record.error_code,
        error_detail=record.error_detail,
        created_at=record.created_at,
        updated_at=record.updated_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
    )


def _call_domain(record: AgentToolCallRecord) -> ToolCall:
    authority_unknown = _is_cancel_authority_unknown(record)
    try:
        artifact_values = _decode_cancel_json(record, record.artifact_refs_json, [])
        artifacts = [ArtifactRef.model_validate(value) for value in artifact_values]
    except (TypeError, ValueError, ValidationError):
        if not authority_unknown:
            raise
        artifacts = []
    try:
        category = ToolCategory(record.category)
    except (TypeError, ValueError):
        # An operator-cancel authority failure is intentionally durable even
        # when the original category text was malformed.  Expose it as the
        # conservative COMMAND envelope so read projections remain available;
        # the persisted outcome/error still records that the category was
        # invalid and the Run remains interrupted.
        if authority_unknown:
            category = ToolCategory.COMMAND
        else:
            raise
    input_value = _decode_cancel_json(record, record.input_json, {})
    if not isinstance(input_value, dict):
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall input is invalid.")
        input_value = {}
    input_sha256 = record.input_sha256
    if (
        not isinstance(input_sha256, str)
        or len(input_sha256) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in input_sha256)
    ):
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall input hash is invalid.")
        input_sha256 = hashlib.sha256(canonical_json(input_value).encode("utf-8")).hexdigest()
    idempotency_key = record.idempotency_key
    if not isinstance(idempotency_key, str) or not idempotency_key:
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall idempotency key is invalid.")
        idempotency_key = f"recovered-{hashlib.sha256(record.tool_call_id.encode('utf-8')).hexdigest()[:64]}"
    try:
        call_status = ToolCallStatus(record.status)
    except (TypeError, ValueError):
        if not authority_unknown:
            raise
        call_status = ToolCallStatus.OUTCOME_UNKNOWN
    try:
        evidence_gate_status = EvidenceGateStatus(record.evidence_gate_status)
    except (TypeError, ValueError):
        if not authority_unknown:
            raise
        evidence_gate_status = EvidenceGateStatus.NOT_APPLICABLE
    try:
        side_effects = SideEffects.model_validate(
            _decode_cancel_json(record, record.side_effects_json, {})
        )
    except (TypeError, ValueError, ValidationError):
        if not authority_unknown:
            raise
        side_effects = _possible_runtime_side_effects(ToolCategory.COMMAND)
    result_summary = _decode_cancel_json(
        record,
        record.result_summary_json,
        {"summary": "Runtime cancellation authority is unknown.", "claims": [], "blockers": []},
    )
    evidence_refs = _decode_cancel_json(record, record.evidence_refs_json, [])
    audit_refs = _decode_cancel_json(record, record.audit_refs_json, [])
    if not isinstance(result_summary, dict):
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall result summary is invalid.")
        result_summary = {"summary": "Runtime cancellation authority is unknown.", "claims": [], "blockers": []}
    if not isinstance(evidence_refs, list):
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall evidence references are invalid.")
        evidence_refs = []
    if not isinstance(audit_refs, list):
        if not authority_unknown:
            raise RunDataCorruption("Persisted ToolCall Audit references are invalid.")
        audit_refs = []
    return ToolCall(
        tool_call_id=record.tool_call_id,
        run_id=record.run_id,
        step_id=record.step_id,
        case_id=record.case_id,
        attempt_no=(record.attempt_no if type(record.attempt_no) is int and record.attempt_no >= 1 else 1),
        tool_name=(record.tool_name if isinstance(record.tool_name, str) and record.tool_name else "unknown_tool"),
        tool_version=(record.tool_version if isinstance(record.tool_version, str) and record.tool_version else "0.0.0"),
        category=category,
        status=call_status,
        idempotency_key=idempotency_key,
        input=input_value,
        input_sha256=input_sha256,
        result_summary=result_summary,
        evidence_refs=[item for item in evidence_refs if isinstance(item, str)],
        artifact_refs=artifacts,
        audit_refs=[item for item in audit_refs if isinstance(item, str)],
        side_effects=side_effects,
        evidence_gate_status=evidence_gate_status,
        owner_instance_id=record.owner_instance_id,
        owner_generation=record.owner_generation,
        started_at=record.started_at,
        finished_at=record.finished_at,
        error_code=record.error_code,
        error_detail=record.error_detail,
    )


def _apply_outcome(
    record: AgentToolCallRecord,
    outcome: ToolOutcome,
    secret_values: tuple[str, ...],
) -> None:
    summary = _bounded_persistence_text(outcome.summary, MAX_SUMMARY_CHARS, secret_values)
    claims = _sanitize_for_persistence(
        [claim.model_dump(mode="json") for claim in outcome.claims],
        secret_values,
    )
    blockers = _sanitize_for_persistence(
        [blocker.model_dump(mode="json") for blocker in outcome.blockers],
        secret_values,
    )
    record.result_summary_json = canonical_json(
        {
            "summary": summary,
            "claims": claims,
            "blockers": blockers,
        }
    )
    record.evidence_refs_json = canonical_json(
        _sanitize_for_persistence(outcome.evidence_refs, secret_values)
    )
    record.artifact_refs_json = canonical_json(
        _sanitize_artifact_refs(outcome.artifact_refs, secret_values)
    )
    record.audit_refs_json = canonical_json(
        _sanitize_for_persistence(outcome.audit_refs, secret_values)
    )
    record.side_effects_json = canonical_json(
        _sanitize_for_persistence(outcome.side_effects.model_dump(mode="json"), secret_values)
    )
    record.error_code = _bounded_persistence_text(outcome.error_code, 256, secret_values)
    record.error_detail = _bounded_persistence_text(
        outcome.error_detail,
        MAX_ERROR_CHARS,
        secret_values,
    )


def _tool_category(tool_name: str, tool_version: str) -> ToolCategory:
    try:
        return _TOOL_CATEGORIES[(tool_name, tool_version)]
    except KeyError as exc:
        raise RunConflict("Tool identity is not part of the Phase 1 durable Registry.") from exc


def _rebuild_run(record: InvestigationRunRecord) -> InvestigationRun:
    try:
        return _run_domain(record)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError, KeyError):
        raise RunDataCorruption("Persisted Investigation Run data is invalid.") from None


def _rebuild_step(record: InvestigationStepRecord) -> InvestigationStep:
    try:
        return _step_domain(record)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError, KeyError):
        raise RunDataCorruption("Persisted Investigation Step data is invalid.") from None


def _rebuild_call(record: AgentToolCallRecord) -> ToolCall:
    try:
        return _call_domain(record)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError, KeyError):
        raise RunDataCorruption("Persisted ToolCall data is invalid.") from None


def _evidence_gate_status(value: EvidenceGateStatus) -> EvidenceGateStatus:
    try:
        return EvidenceGateStatus(value)
    except (TypeError, ValueError):
        raise RunConflict("Unknown Evidence Gate status.") from None


def _session_secrets(session: Session) -> tuple[str, ...]:
    values = session.info.get("traceusb_secret_values", ())
    return tuple(value for value in values if isinstance(value, str) and value)


def _sanitize_for_persistence(value, secret_values: tuple[str, ...]):
    minimax_key_redacted = _redact_minimax_key_values(value)
    return sanitize_bounded(minimax_key_redacted, secret_values=secret_values)


def _redact_minimax_key_values(value):
    if isinstance(value, str):
        redacted = _MINIMAX_KEY_ASSIGNMENT.sub("[secret]", value)
        redacted = _TRACEUSB_MCP_ASSIGNMENT.sub("[secret]", redacted)
        return re.sub(
            re.escape("MiniMax_API_KEY"),
            "[secret]",
            redacted,
            flags=re.IGNORECASE,
        )
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized_key = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if normalized_key == "minimaxapikey":
                result[key] = "[secret]"
            else:
                result[key] = _redact_minimax_key_values(item)
        return result
    if isinstance(value, list):
        return [_redact_minimax_key_values(item) for item in value]
    return value


def _sanitize_artifact_refs(
    artifact_refs: list[ArtifactRef],
    secret_values: tuple[str, ...],
) -> list[dict]:
    sanitized_refs: list[dict] = []
    for artifact in artifact_refs:
        sanitized = _sanitize_for_persistence(artifact.model_dump(mode="json"), secret_values)
        sha256 = sanitized.get("sha256", "")
        if not isinstance(sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", sha256) is None:
            sanitized["sha256"] = hashlib.sha256(b"[secret]").hexdigest()
        validated = ArtifactRef.model_validate(sanitized)
        sanitized_refs.append(validated.model_dump(mode="json"))
    return sanitized_refs


def _bounded_persistence_text(
    value: str,
    limit: int,
    secret_values: tuple[str, ...],
) -> str:
    sanitized = _sanitize_for_persistence(value, secret_values)
    if not isinstance(sanitized, str):
        sanitized = str(sanitized)
    return sanitized[:limit]


def _is_sqlite_busy(exc: OperationalError) -> bool:
    original = exc.orig
    error_code = getattr(original, "sqlite_errorcode", None)
    if error_code in {5, 6}:
        return True
    message = str(original).lower()
    return "database is locked" in message or "database is busy" in message


def _bounded_text(value: str, limit: int) -> str:
    sanitized = sanitize_bounded(value)
    if not isinstance(sanitized, str):
        sanitized = str(sanitized)
    return sanitized[:limit]


def _ordered_evidence_ids(evidence_ids: list[str]) -> list[str]:
    if type(evidence_ids) is not list or not evidence_ids:
        raise RunConflict("At least one Evidence ID is required.")
    ordered: list[str] = []
    seen: set[str] = set()
    for evidence_id in evidence_ids:
        if type(evidence_id) is not str or not evidence_id or len(evidence_id) > 256:
            raise RunConflict("Evidence IDs must be bounded strings.")
        if evidence_id not in seen:
            seen.add(evidence_id)
            ordered.append(evidence_id)
    return ordered


__all__ = [
    "RunConflict",
    "RunDataCorruption",
    "RunNotFound",
    "RunStoreError",
    "SQLiteRunStore",
    "SQLiteRuntimeProjectionStore",
]
