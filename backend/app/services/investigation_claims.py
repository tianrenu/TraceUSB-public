from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
from typing import Iterable
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import select

from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import AgentToolCallRecord, AuditEventRecord, utc_now
from app.db.session import create_session
from app.domain.investigation_claims import (
    AnyClaimProjection,
    ClaimDecision,
    ClaimProjection,
    ClaimProjectionV2,
    ClaimProposal,
    FindingMetadata,
    GraphConfirmedClaimInput,
    ReportConfirmedClaimInput,
    parse_claim_projection,
)
from app.domain.investigation_runs import (
    Claim,
    ClaimClassification,
    EvidenceGateStatus,
    InvestigationRunAggregate,
    ToolCall,
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.application.agent_runtime import redact_runtime_secrets
from app.services.evidence_gate import EvidenceGate, _open_verified_case_file
from app.services.investigation_store import (
    RunStoreError,
    SQLiteRuntimeProjectionStore,
)


CLAIM_AUDIT_ACTION = "agent.claim.proposed"
CLAIM_TOOL_NAME = "claim_propose"
CLAIM_AUTHORITY_SCHEMA_VERSION = "traceusb.verified_claim_authority.v1"


class InvestigationClaimError(RuntimeError):
    """The server-bound durable Claim context is inconsistent."""


_VERIFIED_CLAIM_TOKEN = object()


class VerifiedClaimProjection:
    """Live opaque adapter input bound to one durable Claim authority chain."""

    __slots__ = (
        "_runtime",
        "_store",
        "_case_id",
        "_run_id",
        "_tool_call_id",
        "_expected_classification",
        "_canonical_payload",
    )

    def __init__(
        self,
        projection: AnyClaimProjection,
        *,
        runtime: RuntimePaths,
        store: SQLiteRuntimeProjectionStore,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        expected_classification: ClaimClassification,
        _token: object,
    ):
        if _token is not _VERIFIED_CLAIM_TOKEN:
            raise InvestigationClaimError(
                "Verified Claim projections require durable outcome validation."
            )
        object.__setattr__(self, "_runtime", runtime)
        object.__setattr__(self, "_store", store)
        object.__setattr__(self, "_case_id", case_id)
        object.__setattr__(self, "_run_id", run_id)
        object.__setattr__(self, "_tool_call_id", tool_call_id)
        object.__setattr__(
            self,
            "_expected_classification",
            expected_classification,
        )
        object.__setattr__(
            self,
            "_canonical_payload",
            canonical_json(projection.model_dump(mode="json")),
        )

    def __setattr__(self, name: str, value) -> None:
        raise AttributeError("Verified Claim projections are immutable.")

    @property
    def case_id(self) -> str:
        return self._case_id

    @property
    def run_id(self) -> str:
        return self._run_id

    def _current_projection(self) -> AnyClaimProjection | None:
        projection = _load_verified_claim_projection(
            self._runtime,
            self._store,
            case_id=self._case_id,
            run_id=self._run_id,
            tool_call_id=self._tool_call_id,
            expected_classification=self._expected_classification,
        )
        if (
            projection is None
            or canonical_json(projection.model_dump(mode="json"))
            != self._canonical_payload
        ):
            return None
        return projection

    @property
    def projection(self) -> AnyClaimProjection:
        projection = self._current_projection()
        if projection is None:
            raise InvestigationClaimError(
                "Verified Claim durable authority is no longer current."
            )
        return projection


class InvestigationClaimService:
    """Validate one runtime Claim against durable Run and Evidence state.

    ``source_tool_call_ids`` may use either a runtime call ID or a durable
    TraceUSB ToolCall ID.  Every alias is canonicalized to the latest durable
    attempt, and a source is valid only when its Step precedes the current
    ``claim_propose`` Step and its latest attempt is completed.
    """

    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        store: SQLiteRuntimeProjectionStore | None = None,
        evidence_gate: EvidenceGate | None = None,
    ):
        claim_store = (
            store if store is not None else SQLiteRuntimeProjectionStore(runtime)
        )
        claim_evidence_gate = (
            evidence_gate if evidence_gate is not None else EvidenceGate(runtime)
        )
        authority_home = _single_runtime_authority_home(
            runtime,
            claim_store.runtime,
            claim_evidence_gate.runtime,
        )
        self._runtime = runtime
        self._store = claim_store
        self._evidence_gate = claim_evidence_gate
        self._authority_home = authority_home

    def propose(
        self,
        *,
        case_id: str,
        run_id: str,
        proposal_tool_call_id: str,
        proposal: ClaimProposal,
        secret_values: tuple[str, ...] = (),
    ) -> AnyClaimProjection:
        self._assert_runtime_authority()
        normalized = ClaimProposal.model_validate(
            proposal.model_dump(mode="python"),
            strict=True,
        )
        configured_secrets = get_minimax_api_key_values(self._runtime.config_dir)
        secret_values = tuple(
            dict.fromkeys(
                value
                for value in (*configured_secrets, *secret_values)
                if type(value) is str and value
            )
        )
        safe_text = redact_runtime_secrets(
            normalized.text,
            secret_values=secret_values,
        )
        safe_evidence_ids = [
            item
            for item in normalized.evidence_ids
            if redact_runtime_secrets(item, secret_values=secret_values) == item
        ]
        safe_source_ids = [
            item
            for item in normalized.source_tool_call_ids
            if redact_runtime_secrets(item, secret_values=secret_values) == item
        ]
        secret_ref_rejected = (
            len(safe_evidence_ids) != len(normalized.evidence_ids)
            or len(safe_source_ids) != len(normalized.source_tool_call_ids)
        )
        safe_finding = normalized.finding
        if normalized.finding is not None:
            finding_json = canonical_json(normalized.finding.model_dump(mode="json"))
            safe_finding = FindingMetadata.model_validate(
                json.loads(
                    redact_runtime_secrets(
                        finding_json,
                        secret_values=secret_values,
                    )
                )
            )
        safe_proposal = normalized.model_copy(
            update={
                "text": safe_text,
                "evidence_ids": safe_evidence_ids,
                "source_tool_call_ids": safe_source_ids,
                "finding": safe_finding,
            }
        )
        requested_classification = ClaimClassification(
            safe_proposal.requested_classification
        )
        aggregate = self._store.get_run(case_id, run_id)
        current_call, current_sequence = _current_claim_context(
            aggregate,
            case_id=case_id,
            run_id=run_id,
            proposal_tool_call_id=proposal_tool_call_id,
        )
        if not _claim_input_matches_durable_call(
            current_call,
            normalized,
            safe_text=safe_text,
            secret_values=secret_values,
        ):
            raise InvestigationClaimError(
                "Claim proposal does not match the durable ToolCall input."
            )
        source_calls, source_warnings = _canonical_source_calls(
            aggregate,
            current_call=current_call,
            current_sequence=current_sequence,
            requested_ids=safe_proposal.source_tool_call_ids,
        )
        if secret_ref_rejected:
            source_warnings.add("claim_gate.secret_ref_rejected")
        source_calls = _verified_source_calls(
            self._store,
            case_id=case_id,
            source_calls=source_calls,
            warnings=source_warnings,
        )
        canonical_source_ids = sorted(item.tool_call_id for item in source_calls)
        observed_evidence_ids = {
            evidence_id
            for item in source_calls
            for evidence_id in item.evidence_refs
        }
        evidence_source_mismatch = not set(safe_proposal.evidence_ids).issubset(
            observed_evidence_ids
        )
        warnings = set(source_warnings)
        if evidence_source_mismatch:
            warnings.add("claim_gate.evidence_source_mismatch")

        valid_evidence_ids: list[str] = []
        evidence_invalid = False
        if safe_proposal.evidence_ids:
            gate = self._validate_evidence(
                case_id,
                proposal_tool_call_id,
                safe_proposal,
            )
            warnings.update(gate.warnings)
            valid_evidence_ids = sorted(gate.evidence_refs)
            evidence_invalid = (
                gate.status is not EvidenceGateStatus.PASSED
                or set(valid_evidence_ids) != set(safe_proposal.evidence_ids)
            )
        if safe_proposal.finding is not None and not set(
            safe_proposal.finding.coverage.data_source_evidence_ids
        ).issubset(valid_evidence_ids):
            evidence_invalid = True
            warnings.add("claim_gate.coverage_evidence_mismatch")

        invalid_provenance = bool(source_warnings) or evidence_source_mismatch
        if invalid_provenance or evidence_invalid:
            decision = ClaimDecision.REJECTED
            effective = (
                ClaimClassification.HYPOTHESIS
                if requested_classification is ClaimClassification.CONFIRMED
                else requested_classification
            )
        elif (
            requested_classification is ClaimClassification.CONFIRMED
            and not safe_proposal.evidence_ids
        ):
            decision = ClaimDecision.DOWNGRADED
            effective = ClaimClassification.HYPOTHESIS
            warnings.add("claim_gate.confirmed_without_evidence")
        else:
            decision = ClaimDecision.ACCEPTED
            effective = requested_classification

        claim_id, audit_id = _claim_projection_ids(
            case_id,
            run_id,
            proposal_tool_call_id,
        )
        confirmed = (
            decision is ClaimDecision.ACCEPTED
            and effective is ClaimClassification.CONFIRMED
            and bool(valid_evidence_ids)
        )
        projection_type = (
            ClaimProjectionV2 if safe_proposal.finding is not None else ClaimProjection
        )
        projection_kwargs = dict(
            claim_id=claim_id,
            decision=decision,
            requested_classification=requested_classification,
            effective_classification=effective,
            text=safe_text,
            requested_evidence_ids=safe_proposal.evidence_ids,
            valid_evidence_ids=valid_evidence_ids,
            source_tool_call_ids=canonical_source_ids,
            warnings=sorted(warnings),
            audit_id=audit_id,
            advisory=not confirmed,
            confirmed_fact=confirmed,
        )
        if safe_proposal.finding is not None:
            projection_kwargs["finding"] = safe_proposal.finding
        projection = projection_type(**projection_kwargs)
        self._assert_runtime_authority()
        self._persist_audit(
            case_id=case_id,
            run_id=run_id,
            proposal_tool_call_id=proposal_tool_call_id,
            projection=projection,
        )
        return projection

    def _assert_runtime_authority(self) -> None:
        current_home = _single_runtime_authority_home(
            self._runtime,
            self._store.runtime,
            self._evidence_gate.runtime,
        )
        if current_home != self._authority_home:
            raise InvestigationClaimError(
                "Claim authority TRACEUSB_HOME changed after service construction."
            )

    def _validate_evidence(
        self,
        case_id: str,
        proposal_tool_call_id: str,
        proposal: ClaimProposal,
    ):
        legacy_claim = Claim(
            claim_id="AGCLAIM-EVIDENCE-VALIDATION",
            text=proposal.text,
            classification=ClaimClassification.CONFIRMED,
            evidence_ids=proposal.evidence_ids,
            source_tool_call_id=proposal_tool_call_id,
        )
        return self._evidence_gate.evaluate(
            case_id,
            proposal_tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                claims=[legacy_claim],
                evidence_refs=proposal.evidence_ids,
            ),
        )

    def _persist_audit(
        self,
        *,
        case_id: str,
        run_id: str,
        proposal_tool_call_id: str,
        projection: AnyClaimProjection,
    ) -> None:
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = _private_case_managed_file(
            self._runtime,
            case_id,
            "case.db",
            must_exist=True,
        )
        _private_case_managed_file(
            self._runtime,
            case_id,
            "audit.log",
            must_exist=False,
        )
        details = {
            "schema_version": projection.schema_version,
            "case_id": case_id,
            "run_id": run_id,
            "proposal_tool_call_id": proposal_tool_call_id,
            "claim_projection": projection.model_dump(mode="json"),
        }
        expected_json = canonical_json(details)
        with _open_verified_case_file(
            db_path,
            case_dir,
            deny_delete=True,
        ):
            _persist_claim_audit_under_guard(
                self._runtime,
                case_id,
                case_dir,
                db_path,
                projection,
                expected_json,
            )


def _persist_claim_audit_under_guard(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    db_path: Path,
    projection: AnyClaimProjection,
    expected_json: str,
) -> None:
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            existing = session.get(AuditEventRecord, projection.audit_id)
            if existing is None:
                session.add(
                    AuditEventRecord(
                        audit_id=projection.audit_id,
                        case_id=case_id,
                        action_type=CLAIM_AUDIT_ACTION,
                        target=projection.claim_id,
                        details_json=expected_json,
                        created_at=utc_now(),
                    )
                )
            elif (
                existing.case_id != case_id
                or existing.action_type != CLAIM_AUDIT_ACTION
                or existing.target != projection.claim_id
                or canonical_json(json.loads(existing.details_json)) != expected_json
            ):
                raise InvestigationClaimError(
                    "Deterministic Claim Audit conflicts with durable state."
                )
            session.commit()
        except Exception:
            session.rollback()
            raise
    _private_case_managed_file(runtime, case_id, "case.db", must_exist=True)
    audit_path = _private_case_managed_file(
        runtime,
        case_id,
        "audit.log",
        must_exist=True,
    )
    mirror_existing_audit_event(
        case_dir,
        projection.audit_id,
        audit_stream_factory=lambda: _open_verified_case_file(
            audit_path,
            case_dir,
            mode="r+b",
        ),
        audit_stream_appender=lambda audit_stream, event_line: (
            _replace_audit_mirror_with_appended_line(
                runtime,
                case_id,
                audit_path,
                case_dir,
                audit_stream,
                event_line,
            )
        ),
    )
    _private_case_managed_file(runtime, case_id, "case.db", must_exist=True)
    _private_case_managed_file(runtime, case_id, "audit.log", must_exist=True)


def _replace_audit_mirror_with_appended_line(
    runtime: RuntimePaths,
    case_id: str,
    audit_path: Path,
    case_dir: Path,
    audit_stream,
    event_line: str,
) -> None:
    """Append a Claim Audit by atomically replacing the verified inode.

    Copy-on-write prevents a hardlink created after the initial handle check
    from receiving the new Audit bytes.  The old inode is never modified.
    """

    source_stat = os.fstat(audit_stream.fileno())
    temp_relative = Path(f".audit-{uuid4().hex}.tmp")
    temp_path = safe_case_managed_path(runtime, case_id, temp_relative)
    try:
        audit_stream.seek(0)
        with temp_path.open("xb") as temp_stream:
            for chunk in iter(lambda: audit_stream.read(1024 * 1024), b""):
                temp_stream.write(chunk)
            temp_stream.write(f"{event_line}\n".encode("utf-8"))
            temp_stream.flush()
            os.fsync(temp_stream.fileno())

        with _open_verified_case_file(temp_path, case_dir) as verified_temp:
            if not stat.S_ISREG(os.fstat(verified_temp.fileno()).st_mode):
                raise InvestigationClaimError(
                    "Claim Audit replacement is not a regular file."
                )

        current_stat = os.stat(audit_path, follow_symlinks=False)
        if (
            not stat.S_ISREG(current_stat.st_mode)
            or (current_stat.st_dev, current_stat.st_ino)
            != (source_stat.st_dev, source_stat.st_ino)
        ):
            raise InvestigationClaimError(
                "Claim Audit authority changed before atomic replacement."
            )

        # Windows cannot replace an open destination.  The verified source was
        # copied already; close it, recheck file identity, then replace only the
        # directory entry.  Any late hardlink keeps the unchanged old inode.
        audit_stream.close()
        current_stat = os.stat(audit_path, follow_symlinks=False)
        if (
            not stat.S_ISREG(current_stat.st_mode)
            or (current_stat.st_dev, current_stat.st_ino)
            != (source_stat.st_dev, source_stat.st_ino)
        ):
            raise InvestigationClaimError(
                "Claim Audit authority changed before atomic replacement."
            )
        os.replace(temp_path, audit_path)
        with _open_verified_case_file(audit_path, case_dir):
            pass
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _private_case_managed_file(
    runtime: RuntimePaths,
    case_id: str,
    relative_path: str,
    *,
    must_exist: bool,
) -> Path:
    path = safe_case_managed_path(runtime, case_id, relative_path)
    if not path.exists():
        if must_exist:
            raise InvestigationClaimError(
                f"Claim authority file is missing: {relative_path}."
            )
        return path
    try:
        stat = path.stat()
    except OSError as exc:
        raise InvestigationClaimError(
            f"Claim authority file is unavailable: {relative_path}."
        ) from exc
    if not path.is_file() or stat.st_nlink != 1:
        raise InvestigationClaimError(
            f"Claim authority file must be a private managed file: {relative_path}."
        )
    return path


def _current_claim_context(
    aggregate: InvestigationRunAggregate,
    *,
    case_id: str,
    run_id: str,
    proposal_tool_call_id: str,
) -> tuple[ToolCall, int]:
    if aggregate.run.case_id != case_id or aggregate.run.run_id != run_id:
        raise InvestigationClaimError("Claim service Run binding is inconsistent.")
    current = next(
        (
            item
            for item in aggregate.tool_calls
            if item.tool_call_id == proposal_tool_call_id
        ),
        None,
    )
    if (
        current is None
        or current.case_id != case_id
        or current.run_id != run_id
        or current.tool_name != CLAIM_TOOL_NAME
        or current.status is not ToolCallStatus.RUNNING
    ):
        raise InvestigationClaimError(
            "Claim proposal requires the current running durable ToolCall."
        )
    step = next((item for item in aggregate.steps if item.step_id == current.step_id), None)
    if step is None:
        raise InvestigationClaimError("Claim proposal ToolCall has no durable Step.")
    return current, step.sequence


def _claim_input_matches_durable_call(
    current_call: ToolCall,
    proposal: ClaimProposal,
    *,
    safe_text: str,
    secret_values: tuple[str, ...],
) -> bool:
    durable = current_call.input
    expected_keys = {
        "text",
        "requested_classification",
        "evidence_ids",
        "source_tool_call_ids",
    }
    if proposal.finding is not None:
        expected_keys.add("finding")
    if set(durable) != expected_keys:
        return False
    if (
        type(durable.get("text")) is not str
        or not durable["text"].strip()
        or durable["text"].strip() != safe_text
        or durable.get("requested_classification")
        != proposal.requested_classification
        or type(durable.get("evidence_ids")) is not list
        or type(durable.get("source_tool_call_ids")) is not list
        or any(type(item) is not str for item in durable["evidence_ids"])
        or any(type(item) is not str for item in durable["source_tool_call_ids"])
    ):
        return False
    submitted_evidence = sorted(
        {
            redact_runtime_secrets(item, secret_values=secret_values)
            for item in proposal.evidence_ids
        }
    )
    submitted_sources = sorted(
        {
            redact_runtime_secrets(item, secret_values=secret_values)
            for item in proposal.source_tool_call_ids
        }
    )
    durable_evidence = sorted(set(durable["evidence_ids"]))
    durable_sources = sorted(set(durable["source_tool_call_ids"]))
    finding_matches = (
        proposal.finding is None
        or durable.get("finding")
        == json.loads(
            redact_runtime_secrets(
                canonical_json(proposal.finding.model_dump(mode="json")),
                secret_values=secret_values,
            )
        )
    )
    return (
        submitted_evidence == durable_evidence
        and submitted_sources == durable_sources
        and finding_matches
    )


def _canonical_source_calls(
    aggregate: InvestigationRunAggregate,
    *,
    current_call: ToolCall,
    current_sequence: int,
    requested_ids: list[str],
) -> tuple[list[ToolCall], set[str]]:
    steps = {item.step_id: item for item in aggregate.steps}
    latest_by_step: dict[str, ToolCall] = {}
    for call in aggregate.tool_calls:
        existing = latest_by_step.get(call.step_id)
        if existing is None or call.attempt_no > existing.attempt_no:
            latest_by_step[call.step_id] = call

    aliases: dict[str, set[str]] = {}
    calls_by_id = {item.tool_call_id: item for item in aggregate.tool_calls}
    warnings: set[str] = set()
    for call in aggregate.tool_calls:
        aliases.setdefault(call.tool_call_id, set()).add(call.tool_call_id)
    for step_id, call in latest_by_step.items():
        step = steps.get(step_id)
        if step is None:
            warnings.add("claim_gate.source_tool_call_invalid")
            continue
        runtime_call_id = step.runtime_call_id
        if runtime_call_id:
            aliases.setdefault(runtime_call_id, set()).add(call.tool_call_id)

    resolved: dict[str, ToolCall] = {}
    for requested in requested_ids:
        candidate_ids = aliases.get(requested, set())
        if len(candidate_ids) != 1:
            warnings.add("claim_gate.source_tool_call_invalid")
            continue
        candidate = calls_by_id[next(iter(candidate_ids))]
        step = steps.get(candidate.step_id)
        latest = latest_by_step.get(candidate.step_id)
        if (
            step is None
            or candidate.tool_call_id == current_call.tool_call_id
            or step.sequence >= current_sequence
            or latest is None
            or latest.tool_call_id != candidate.tool_call_id
            or candidate.status is not ToolCallStatus.COMPLETED
        ):
            warnings.add("claim_gate.source_tool_call_invalid")
            continue
        resolved[candidate.tool_call_id] = candidate
    return [resolved[key] for key in sorted(resolved)], warnings


def _verified_source_calls(
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    source_calls: list[ToolCall],
    warnings: set[str],
) -> list[ToolCall]:
    verified: list[ToolCall] = []
    for source_call in source_calls:
        durable_source_outcome = store.get_runtime_outcome(
            case_id,
            source_call.tool_call_id,
        )
        if (
            durable_source_outcome is None
            or durable_source_outcome.status is not ToolCallStatus.COMPLETED
            or durable_source_outcome.evidence_refs != source_call.evidence_refs
        ):
            warnings.add("claim_gate.source_tool_call_invalid")
            continue
        verified.append(source_call)
    return verified


def claim_gate_status(outcome: ToolOutcome) -> EvidenceGateStatus:
    raw = outcome.details.get("claim_projection")
    if raw is None:
        return EvidenceGateStatus.NOT_APPLICABLE
    try:
        projection = parse_claim_projection(raw)
    except (TypeError, ValueError):
        return EvidenceGateStatus.REJECTED
    if projection.decision is ClaimDecision.REJECTED:
        return EvidenceGateStatus.REJECTED
    if projection.decision is ClaimDecision.DOWNGRADED:
        return EvidenceGateStatus.DOWNGRADED
    if projection.confirmed_fact:
        return EvidenceGateStatus.PASSED
    return EvidenceGateStatus.NOT_APPLICABLE


def _claim_projection_ids(
    case_id: str,
    run_id: str,
    proposal_tool_call_id: str,
) -> tuple[str, str]:
    identity = {
        "case_id": case_id,
        "run_id": run_id,
        "proposal_tool_call_id": proposal_tool_call_id,
    }
    digest = sha256(canonical_json(identity).encode("utf-8")).hexdigest()[:24]
    return f"AGCLAIM-{digest}", f"AUD-AGCLAIM-{digest}"


def _canonical_runtime_home(runtime: RuntimePaths) -> Path:
    try:
        return Path(runtime.traceusb_home).resolve(strict=False)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        raise InvestigationClaimError(
            "Claim authority requires a canonical TRACEUSB_HOME."
        ) from exc


def _single_runtime_authority_home(
    *runtimes: RuntimePaths,
) -> Path:
    homes = [_canonical_runtime_home(runtime) for runtime in runtimes]
    if not homes or any(home != homes[0] for home in homes[1:]):
        raise InvestigationClaimError(
            "Claim authorities must share one canonical TRACEUSB_HOME."
        )
    return homes[0]


def _load_verified_claim_projection_without_db_guard(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    expected_classification: ClaimClassification = ClaimClassification.CONFIRMED,
) -> AnyClaimProjection | None:
    """Load and revalidate the complete durable Claim authority chain.

    Callers cannot supply a preconstructed ToolCall or ToolOutcome.  The
    factory reads both from the Case Store, rechecks source provenance and
    current Evidence integrity, and requires the exact deterministic DB Audit
    before issuing the opaque adapter wrapper.
    """

    try:
        _single_runtime_authority_home(runtime, store.runtime)
        db_path = _private_case_managed_file(
            runtime,
            case_id,
            "case.db",
            must_exist=True,
        )
        aggregate = store.get_run(case_id, run_id)
        if aggregate.run.case_id != case_id or aggregate.run.run_id != run_id:
            return None
        tool_call = next(
            (item for item in aggregate.tool_calls if item.tool_call_id == tool_call_id),
            None,
        )
        outcome = store.get_runtime_outcome(case_id, tool_call_id)
        if (
            tool_call is None
            or tool_call.case_id != case_id
            or tool_call.run_id != run_id
            or tool_call.tool_name != CLAIM_TOOL_NAME
            or tool_call.category is not ToolCategory.WRITE_CASE
            or tool_call.status is not ToolCallStatus.COMPLETED
            or tool_call.evidence_gate_status
            is not (
                EvidenceGateStatus.PASSED
                if expected_classification is ClaimClassification.CONFIRMED
                else EvidenceGateStatus.NOT_APPLICABLE
            )
            or outcome is None
            or outcome.status is not ToolCallStatus.COMPLETED
            or set(outcome.details) != {"claim_projection"}
            or outcome.claims
            or outcome.artifact_refs
            or outcome.blockers
            or outcome.error_code
            or outcome.error_detail
            or not outcome.side_effects.writes_case_db
            or not outcome.side_effects.writes_files
            or not outcome.side_effects.writes_audit
            or outcome.side_effects.calls_llm
            or outcome.side_effects.executes_command
        ):
            return None
        projection = parse_claim_projection(
            outcome.details["claim_projection"]
        )
        expected_claim_id, expected_audit_id = _claim_projection_ids(
            case_id,
            run_id,
            tool_call_id,
        )
        if (
            projection.claim_id != expected_claim_id
            or projection.audit_id != expected_audit_id
            or projection.decision is not ClaimDecision.ACCEPTED
            or projection.confirmed_fact
            is (expected_classification is not ClaimClassification.CONFIRMED)
            or projection.advisory
            is (expected_classification is ClaimClassification.CONFIRMED)
            or projection.effective_classification is not expected_classification
            or not projection.valid_evidence_ids
            or projection.valid_evidence_ids != outcome.evidence_refs
            or projection.valid_evidence_ids != tool_call.evidence_refs
            or outcome.audit_refs != [projection.audit_id]
            or tool_call.audit_refs != [projection.audit_id]
        ):
            return None

        proposal = ClaimProposal.model_validate(tool_call.input, strict=True)
        if (
            proposal.text != projection.text
            or ClaimClassification(proposal.requested_classification)
            is not expected_classification
            or proposal.evidence_ids != projection.requested_evidence_ids
            or (
                getattr(projection, "finding", None) is None
                and proposal.finding is not None
            )
            or (
                getattr(projection, "finding", None) is not None
                and proposal.finding != projection.finding
            )
        ):
            return None
        steps = {item.step_id: item for item in aggregate.steps}
        current_step = steps.get(tool_call.step_id)
        if current_step is None:
            return None
        source_warnings: set[str] = set()
        source_calls, source_warnings = _canonical_source_calls(
            aggregate,
            current_call=tool_call,
            current_sequence=current_step.sequence,
            requested_ids=proposal.source_tool_call_ids,
        )
        source_calls = _verified_source_calls(
            store,
            case_id=case_id,
            source_calls=source_calls,
            warnings=source_warnings,
        )
        if source_warnings or [
            item.tool_call_id for item in source_calls
        ] != projection.source_tool_call_ids:
            return None
        observed_evidence = {
            evidence_id
            for source_call in source_calls
            for evidence_id in source_call.evidence_refs
        }
        if not set(projection.valid_evidence_ids).issubset(observed_evidence):
            return None
        gate = EvidenceGate(runtime).evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                claims=[
                    Claim(
                        claim_id=projection.claim_id,
                        text=projection.text,
                        classification=ClaimClassification.CONFIRMED,
                        evidence_ids=projection.requested_evidence_ids,
                        source_tool_call_id=tool_call_id,
                    )
                ],
                evidence_refs=projection.requested_evidence_ids,
            ),
        )
        if (
            gate.status is not EvidenceGateStatus.PASSED
            or gate.evidence_refs != projection.valid_evidence_ids
        ):
            return None

        expected_details = canonical_json(
            {
                "schema_version": projection.schema_version,
                "case_id": case_id,
                "run_id": run_id,
                "proposal_tool_call_id": tool_call_id,
                "claim_projection": projection.model_dump(mode="json"),
            }
        )
        with create_session(db_path) as session:
            audit = session.get(AuditEventRecord, projection.audit_id)
            if (
                audit is None
                or audit.case_id != case_id
                or audit.action_type != CLAIM_AUDIT_ACTION
                or audit.target != projection.claim_id
                or canonical_json(json.loads(audit.details_json)) != expected_details
            ):
                return None
        return projection
    except (
        InvestigationClaimError,
        RunStoreError,
        OSError,
        sqlite3.Error,
        SQLAlchemyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ):
        return None


def _load_verified_claim_projection(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    expected_classification: ClaimClassification = ClaimClassification.CONFIRMED,
) -> AnyClaimProjection | None:
    """Reload Claim authority while pinning the Case database identity.

    On Windows the verified handle denies delete sharing, so the path cannot be
    replaced while Store and Audit readers reopen SQLite.  Other platforms get
    the same opened-object validation plus a final inode/private-file check;
    TraceUSB P0's authoritative runtime target remains Windows 10/11.
    """

    try:
        _single_runtime_authority_home(runtime, store.runtime)
        case_dir = safe_case_dir(runtime, case_id)
        db_path = _private_case_managed_file(
            runtime,
            case_id,
            "case.db",
            must_exist=True,
        )
        with _open_verified_case_file(
            db_path,
            case_dir,
            deny_delete=True,
        ) as db_guard:
            opened_stat = os.fstat(db_guard.fileno())
            projection = _load_verified_claim_projection_without_db_guard(
                runtime,
                store,
                case_id=case_id,
                run_id=run_id,
                tool_call_id=tool_call_id,
                expected_classification=expected_classification,
            )
            if projection is None:
                return None
            current_path = _private_case_managed_file(
                runtime,
                case_id,
                "case.db",
                must_exist=True,
            )
            current_stat = os.stat(current_path, follow_symlinks=False)
            if (
                not stat.S_ISREG(current_stat.st_mode)
                or current_stat.st_nlink != 1
                or (current_stat.st_dev, current_stat.st_ino)
                != (opened_stat.st_dev, opened_stat.st_ino)
            ):
                return None
            return projection
    except (
        InvestigationClaimError,
        RunStoreError,
        OSError,
        sqlite3.Error,
        SQLAlchemyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ):
        return None


def verified_claim_projection_from_durable_store(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
) -> VerifiedClaimProjection | None:
    projection = _load_verified_claim_projection(
        runtime,
        store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
    )
    if projection is None:
        return None
    return VerifiedClaimProjection(
        projection,
        runtime=runtime,
        store=store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        expected_classification=ClaimClassification.CONFIRMED,
        _token=_VERIFIED_CLAIM_TOKEN,
    )


def verified_hypothesis_projection_from_durable_store(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
) -> VerifiedClaimProjection | None:
    projection = _load_verified_claim_projection(
        runtime,
        store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        expected_classification=ClaimClassification.HYPOTHESIS,
    )
    if projection is None:
        return None
    return VerifiedClaimProjection(
        projection,
        runtime=runtime,
        store=store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        expected_classification=ClaimClassification.HYPOTHESIS,
        _token=_VERIFIED_CLAIM_TOKEN,
    )


def verified_claim_projections_for_case(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
) -> list[VerifiedClaimProjection]:
    """Discover every currently valid durable confirmed Claim in one Case."""

    _single_runtime_authority_home(runtime, store.runtime)
    db_path = _private_case_managed_file(
        runtime,
        case_id,
        "case.db",
        must_exist=True,
    )
    with create_session(db_path) as session:
        records = session.exec(
            select(AgentToolCallRecord)
            .where(AgentToolCallRecord.case_id == case_id)
            .where(AgentToolCallRecord.tool_name == CLAIM_TOOL_NAME)
            .where(AgentToolCallRecord.status == ToolCallStatus.COMPLETED.value)
            .order_by(
                AgentToolCallRecord.run_id,
                AgentToolCallRecord.tool_call_id,
            )
        ).all()
    verified: list[VerifiedClaimProjection] = []
    for record in records:
        item = verified_claim_projection_from_durable_store(
            runtime,
            store,
            case_id=case_id,
            run_id=record.run_id,
            tool_call_id=record.tool_call_id,
        )
        if item is not None:
            verified.append(item)
    return verified


def _confirmed_projections(
    projections: Iterable[VerifiedClaimProjection | None],
    *,
    expected_case_id: str,
    expected_runtime: RuntimePaths,
) -> list[AnyClaimProjection]:
    try:
        expected_home = _canonical_runtime_home(expected_runtime)
    except InvestigationClaimError:
        return []
    accepted: dict[str, AnyClaimProjection] = {}
    conflicts: set[str] = set()
    for item in projections:
        if type(item) is not VerifiedClaimProjection:
            continue
        try:
            if item.case_id != expected_case_id:
                continue
            if _canonical_runtime_home(item._runtime) != expected_home:
                continue
            projection = item._current_projection()
        except Exception:
            # A same-process caller can allocate an instance without invoking
            # __init__.  Missing/corrupt wrapper slots are untrusted input, not
            # an adapter availability failure.
            continue
        if projection is None:
            continue
        if (
            projection.decision is not ClaimDecision.ACCEPTED
            or projection.effective_classification
            is not ClaimClassification.CONFIRMED
            or not projection.confirmed_fact
            or projection.advisory
            or not projection.valid_evidence_ids
            or not projection.audit_id
        ):
            continue
        existing = accepted.get(projection.claim_id)
        if existing is not None and existing != projection:
            conflicts.add(projection.claim_id)
            continue
        accepted[projection.claim_id] = projection
    return [
        accepted[claim_id]
        for claim_id in sorted(accepted)
        if claim_id not in conflicts
    ]


def report_confirmed_inputs(
    projections: Iterable[VerifiedClaimProjection | None],
    *,
    expected_case_id: str,
    expected_runtime: RuntimePaths,
) -> list[ReportConfirmedClaimInput]:
    return [
        ReportConfirmedClaimInput(
            claim_id=item.claim_id,
            text=item.text,
            evidence_ids=item.valid_evidence_ids,
            source_tool_call_ids=item.source_tool_call_ids,
            audit_id=item.audit_id,
            finding=getattr(item, "finding", None),
        )
        for item in _confirmed_projections(
            projections,
            expected_case_id=expected_case_id,
            expected_runtime=expected_runtime,
        )
    ]


def graph_confirmed_inputs(
    projections: Iterable[VerifiedClaimProjection | None],
    *,
    expected_case_id: str,
    expected_runtime: RuntimePaths,
) -> list[GraphConfirmedClaimInput]:
    return [
        GraphConfirmedClaimInput(
            claim_id=item.claim_id,
            text=item.text,
            evidence_ids=item.valid_evidence_ids,
            source_tool_call_ids=item.source_tool_call_ids,
            audit_id=item.audit_id,
            finding=getattr(item, "finding", None),
        )
        for item in _confirmed_projections(
            projections,
            expected_case_id=expected_case_id,
            expected_runtime=expected_runtime,
        )
    ]


def confirmed_claim_authority_summary(
    claims: Iterable[ReportConfirmedClaimInput | GraphConfirmedClaimInput],
) -> dict[str, object]:
    """Return a bounded identity summary for a verified Claim projection.

    Report, Graph, Findings and Handoff deliberately have different output
    shapes, but they must never invent independent Claim authority.  Callers
    invoke this helper *after* ``report_confirmed_inputs`` or
    ``graph_confirmed_inputs`` has performed the durable Evidence/Case/runtime
    validation.  The result contains identifiers only; it never carries Claim
    text, Evidence bytes or command output.
    """

    normalized = sorted(
        {
            claim.claim_id: claim
            for claim in claims
            if isinstance(claim, (ReportConfirmedClaimInput, GraphConfirmedClaimInput))
        }.values(),
        key=lambda item: item.claim_id,
    )
    claim_ids = [claim.claim_id for claim in normalized]
    evidence_ids = sorted(
        {
            evidence_id
            for claim in normalized
            for evidence_id in claim.evidence_ids
        }
    )
    audit_ids = sorted({claim.audit_id for claim in normalized})
    source_tool_call_ids = sorted(
        {
            source_id
            for claim in normalized
            for source_id in claim.source_tool_call_ids
        }
    )
    return {
        "schema_version": CLAIM_AUTHORITY_SCHEMA_VERSION,
        "source": "verified_claim_projection",
        "verified_claim_ids": claim_ids,
        "verified_claim_count": len(claim_ids),
        "evidence_ids": evidence_ids,
        "claim_audit_ids": audit_ids,
        "source_tool_call_ids": source_tool_call_ids,
    }


__all__ = [
    "CLAIM_AUTHORITY_SCHEMA_VERSION",
    "CLAIM_AUDIT_ACTION",
    "CLAIM_TOOL_NAME",
    "InvestigationClaimError",
    "InvestigationClaimService",
    "VerifiedClaimProjection",
    "claim_gate_status",
    "confirmed_claim_authority_summary",
    "graph_confirmed_inputs",
    "report_confirmed_inputs",
    "verified_claim_projection_from_durable_store",
    "verified_claim_projections_for_case",
    "verified_hypothesis_projection_from_durable_store",
]
