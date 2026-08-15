from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from sqlmodel import select

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    EvidenceRecord,
    StagedAttachmentRecord,
    utc_now,
)
from app.db.session import create_session
from app.domain.investigation_runs import (
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.evidence import sha256_file
from app.services.evidence_gate import EvidenceGate
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.log_import import (
    ALLOWED_SOURCE_TYPES,
    import_evidence_path,
    validate_import_source,
)
from app.services.staged_attachments import (
    MAX_LIST_ATTACHMENTS,
    list_staged_attachments,
)


RUNTIME_ATTACHMENT_LIST = "staged_attachment_list"
RUNTIME_ATTACHMENT_IMPORT = "evidence_import_staged"
RUNTIME_ATTACHMENT_BATCH_IMPORT = "evidence_import_staged_batch"
RUNTIME_ATTACHMENT_IMPORTED_ACTION = "agent.evidence.imported_staged"
RUNTIME_ATTACHMENT_INVALID_ACTION = "agent.attachment.invalidated"
RUNTIME_ATTACHMENT_UNKNOWN_ACTION = "agent.attachment.import_outcome_unknown"
MAX_BATCH_ATTACHMENTS = 8
MAX_BATCH_TOTAL_BYTES = 256 * 1024 * 1024


class RuntimeAttachmentError(RuntimeError):
    """Base Runtime staged attachment failure."""


class RuntimeAttachmentValidationError(RuntimeAttachmentError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        audit_id: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.audit_id = audit_id


class RuntimeAttachmentConflict(RuntimeAttachmentError):
    """Runtime authority or deterministic attachment state conflicts."""


class RuntimeAttachmentOutcomeUnknown(RuntimeAttachmentError):
    """The import crossed its side-effect point and cannot be safely classified."""


class RuntimeAttachmentService:
    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        store: SQLiteRuntimeProjectionStore | None = None,
        evidence_gate: EvidenceGate | None = None,
    ):
        self._runtime = runtime
        self._store = store or SQLiteRuntimeProjectionStore(runtime)
        self._evidence_gate = evidence_gate or EvidenceGate(runtime)
        homes = {
            Path(item.traceusb_home).resolve(strict=False)
            for item in (runtime, self._store.runtime, self._evidence_gate.runtime)
        }
        if len(homes) != 1:
            raise ValueError("Runtime Attachment authorities must share TRACEUSB_HOME.")
        self._authority_home = homes.pop()

    def list(self, *, case_id: str, limit: int = 20) -> dict[str, Any]:
        attachments = list_staged_attachments(
            self._runtime,
            case_id,
            limit=max(1, min(int(limit), MAX_LIST_ATTACHMENTS)),
        )
        return {
            "content_type": "staged_attachment_list",
            "advisory_only": True,
            "confirmed_fact": False,
            "attachments": [
                {
                    "attachment_id": item.attachment_id,
                    "filename": item.original_filename,
                    "stored_filename": item.stored_filename,
                    "sha256": item.sha256,
                    "size": item.size,
                    "status": item.status,
                    "claimed_source_type": item.claimed_source_type or None,
                    "evidence_id": item.evidence_id or None,
                    "error_code": item.error_code or None,
                    "guidance": _status_guidance(item.status),
                    "created_at": item.created_at,
                    "updated_at": item.updated_at,
                }
                for item in attachments
            ],
        }

    def import_staged(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        self._reject_secrets(normalized, secret_values)
        self._validate_context(
            case_id,
            run_id,
            tool_call_id,
            normalized,
            tool_name=RUNTIME_ATTACHMENT_IMPORT,
        )
        attachment_id = str(normalized["attachment_id"])
        source_type = str(normalized["source_type"])
        return self._import_one_core(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            attachment_id=attachment_id,
            source_type=source_type,
            tool_name=RUNTIME_ATTACHMENT_IMPORT,
        )

    def import_staged_batch(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        self._reject_secrets(normalized, secret_values)
        items = _batch_items(normalized)
        self._validate_context(
            case_id,
            run_id,
            tool_call_id,
            normalized,
            tool_name=RUNTIME_ATTACHMENT_BATCH_IMPORT,
        )
        self._preflight_batch(
            case_id=case_id,
            tool_call_id=tool_call_id,
            items=items,
        )

        results: list[dict[str, Any]] = []
        evidence_refs: list[str] = []
        audit_refs: list[str] = []
        mutated = False
        for index, item in enumerate(items):
            attachment_id = item["attachment_id"]
            source_type = item["source_type"]
            try:
                result = self._import_one_core(
                    case_id=case_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    attachment_id=attachment_id,
                    source_type=source_type,
                    tool_name=RUNTIME_ATTACHMENT_BATCH_IMPORT,
                    batch_index=index,
                )
            except RuntimeAttachmentValidationError as exc:
                item_result = {
                    "attachment_id": attachment_id,
                    "source_type": source_type,
                    "status": "rejected",
                    "error_code": exc.code,
                    "audit_id": exc.audit_id,
                }
                results.append(item_result)
                if exc.audit_id:
                    mutated = True
                continue
            except Exception:
                results.append(
                    self._unknown_item_snapshot(
                        case_id=case_id,
                        attachment_id=attachment_id,
                        source_type=source_type,
                        possible_audit_id=_runtime_attachment_audit_id(
                            case_id,
                            run_id,
                            tool_call_id,
                            f"{RUNTIME_ATTACHMENT_BATCH_IMPORT}_unknown",
                            attachment_id=attachment_id,
                        ),
                    )
                )
                for remaining in items[index + 1 :]:
                    results.append(
                        {
                            "attachment_id": remaining["attachment_id"],
                            "source_type": remaining["source_type"],
                            "status": "not_started",
                        }
                    )
                return _batch_result(
                    status="outcome_unknown",
                    batch_status="partial_unknown",
                    results=results,
                    evidence_refs=evidence_refs,
                    audit_refs=audit_refs,
                    mutated=True,
                )

            evidence = dict(result["evidence"])
            reused = bool(result.get("reused"))
            item_result = {
                "attachment_id": attachment_id,
                "source_type": source_type,
                "status": "reused" if reused else "imported",
                "evidence": evidence,
                "audit_id": str(result["audit_id"]),
                "adopted": bool(result.get("adopted")),
                "reused": reused,
            }
            results.append(item_result)
            evidence_refs.extend(str(item) for item in result["evidence_refs"])
            audit_refs.append(str(result["audit_id"]))
            mutated = mutated or not reused

        batch_status = (
            "partial_failure"
            if any(item["status"] == "rejected" for item in results)
            else "completed"
        )
        return _batch_result(
            status="completed",
            batch_status=batch_status,
            results=results,
            evidence_refs=evidence_refs,
            audit_refs=audit_refs,
            mutated=mutated,
        )

    def _preflight_batch(
        self,
        *,
        case_id: str,
        tool_call_id: str,
        items: list[dict[str, str]],
    ) -> None:
        total_bytes = 0
        for item in items:
            attachment_id = item["attachment_id"]
            source_type = item["source_type"]
            db_path = safe_case_dir(self._runtime, case_id) / "case.db"
            with create_session(db_path) as session:
                record = session.get(StagedAttachmentRecord, attachment_id)
                if record is None or record.case_id != case_id:
                    raise RuntimeAttachmentValidationError(
                        "attachment_not_found",
                        "Staged attachment was not found in the current Case.",
                    )
                record = StagedAttachmentRecord.model_validate(record.model_dump())

            if record.status == "imported":
                try:
                    self._reuse_imported(
                        record,
                        case_id=case_id,
                        tool_call_id=tool_call_id,
                        source_type=source_type,
                    )
                except RuntimeAttachmentValidationError:
                    raise
                except Exception as exc:
                    raise RuntimeAttachmentValidationError(
                        "attachment_import_linkage_invalid",
                        "Imported attachment linkage failed batch preflight.",
                    ) from exc
                continue
            if record.status == "importing":
                if record.claim_tool_call_id != tool_call_id:
                    raise RuntimeAttachmentValidationError(
                        "attachment_already_importing",
                        "Staged attachment is bound to another unresolved import.",
                    )
                if record.claimed_source_type != source_type:
                    raise RuntimeAttachmentValidationError(
                        "attachment_source_type_conflict",
                        "Attachment source type conflicts with its durable import claim.",
                    )
            elif record.status in {"invalid", "outcome_unknown"}:
                raise RuntimeAttachmentValidationError(
                    f"attachment_{record.status}",
                    f"Staged attachment is {record.status} and cannot be imported.",
                )
            elif record.status != "staged":
                raise RuntimeAttachmentConflict(
                    "Unsupported staged attachment status."
                )

            try:
                staged_path = self._validated_staged_path(
                    case_id,
                    attachment_id,
                    record,
                )
                validate_import_source(
                    self._runtime,
                    case_id,
                    staged_path,
                    source_type,
                )
            except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
                if _is_integrity_failure(
                    record,
                    self._runtime,
                    case_id,
                    attachment_id,
                ):
                    audit_id = self._mark_invalid(
                        case_id=case_id,
                        attachment_id=attachment_id,
                        error_code="attachment_integrity_invalid",
                        expected_status=record.status,
                    )
                    raise RuntimeAttachmentValidationError(
                        "attachment_integrity_invalid",
                        "Staged attachment failed batch integrity preflight.",
                        audit_id=audit_id,
                    ) from exc
                raise RuntimeAttachmentValidationError(
                    "attachment_source_invalid",
                    "Staged attachment is incompatible with the selected source type.",
                ) from exc
            total_bytes += record.size
            if total_bytes > MAX_BATCH_TOTAL_BYTES:
                raise RuntimeAttachmentValidationError(
                    "attachment_batch_bytes_exceeded",
                    "Batch staged bytes exceed the bounded import limit.",
                )

    def _import_one_core(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        attachment_id: str,
        source_type: str,
        tool_name: str,
        batch_index: int | None = None,
    ) -> dict[str, Any]:
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = case_dir / "case.db"

        with create_session(db_path) as session:
            record = session.get(StagedAttachmentRecord, attachment_id)
            if record is None or record.case_id != case_id:
                raise RuntimeAttachmentValidationError(
                    "attachment_not_found",
                    "Staged attachment was not found in the current Case.",
                )
            if record.status == "imported":
                return self._reuse_imported(
                    record,
                    case_id=case_id,
                    tool_call_id=tool_call_id,
                    source_type=source_type,
                )
            if record.status in {"invalid", "outcome_unknown"}:
                raise RuntimeAttachmentValidationError(
                    f"attachment_{record.status}",
                    f"Staged attachment is {record.status} and cannot be imported.",
                )
            if record.status == "importing":
                if record.claim_tool_call_id != tool_call_id:
                    raise RuntimeAttachmentValidationError(
                        "attachment_already_importing",
                        "Staged attachment is already bound to another unresolved import.",
                    )
                if record.claimed_source_type != source_type:
                    raise RuntimeAttachmentValidationError(
                        "attachment_source_type_conflict",
                        "Attachment source type conflicts with its durable import claim.",
                    )
                adopted = self._find_adoptable_evidence(record, source_type)
                if adopted is not None:
                    return self._finalize_import(
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        attachment_id=attachment_id,
                        source_type=source_type,
                        evidence=adopted,
                        adopted=True,
                        tool_name=tool_name,
                        batch_index=batch_index,
                    )
                self._mark_outcome_unknown(
                    case_id=case_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    attachment_id=attachment_id,
                    tool_name=tool_name,
                )
                raise RuntimeAttachmentOutcomeUnknown(
                    "The unresolved import could not be uniquely adopted."
                )
            if record.status != "staged":
                raise RuntimeAttachmentConflict("Unsupported staged attachment status.")

        try:
            staged_path = self._validated_staged_path(
                case_id,
                attachment_id,
                record,
            )
            validate_import_source(
                self._runtime,
                case_id,
                staged_path,
                source_type,
            )
        except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
            if _is_integrity_failure(record, self._runtime, case_id, attachment_id):
                audit_id = self._mark_invalid(
                    case_id=case_id,
                    attachment_id=attachment_id,
                    error_code="attachment_integrity_invalid",
                )
                raise RuntimeAttachmentValidationError(
                    "attachment_integrity_invalid",
                    "Staged attachment failed its managed file integrity check.",
                    audit_id=audit_id,
                ) from exc
            raise RuntimeAttachmentValidationError(
                "attachment_source_invalid",
                "Staged attachment is incompatible with the selected source type.",
            ) from exc

        self._claim(
            case_id=case_id,
            attachment_id=attachment_id,
            tool_call_id=tool_call_id,
            source_type=source_type,
            staged_path=staged_path,
        )
        try:
            # Recheck after the durable claim so pre-claim tampering cannot be
            # silently accepted at the import side-effect boundary.
            with create_session(db_path) as session:
                claimed = session.get(StagedAttachmentRecord, attachment_id)
                if claimed is None:
                    raise RuntimeAttachmentConflict("Claimed attachment disappeared.")
                staged_path = self._validated_staged_path(
                    case_id,
                    attachment_id,
                    claimed,
                )
        except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
            audit_id = self._mark_invalid(
                case_id=case_id,
                attachment_id=attachment_id,
                error_code="attachment_integrity_invalid",
                expected_status="importing",
            )
            raise RuntimeAttachmentValidationError(
                "attachment_integrity_invalid",
                "Staged attachment failed its managed file integrity check.",
                audit_id=audit_id,
            ) from exc

        try:
            imported = import_evidence_path(
                self._runtime,
                case_id,
                staged_path,
                source_type,
            )
        except Exception as exc:
            with create_session(db_path) as session:
                current = session.get(StagedAttachmentRecord, attachment_id)
                adopted = (
                    self._find_adoptable_evidence(current, source_type)
                    if current is not None
                    else None
                )
            if adopted is not None:
                return self._finalize_import(
                    case_id=case_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    attachment_id=attachment_id,
                    source_type=source_type,
                    evidence=adopted,
                    adopted=True,
                    tool_name=tool_name,
                    batch_index=batch_index,
                )
            self._mark_outcome_unknown(
                case_id=case_id,
                run_id=run_id,
                tool_call_id=tool_call_id,
                attachment_id=attachment_id,
                tool_name=tool_name,
            )
            raise RuntimeAttachmentOutcomeUnknown(
                "Staged attachment import crossed an uncertain side-effect boundary."
            ) from exc

        with create_session(db_path) as session:
            evidence = session.get(EvidenceRecord, imported.evidence_id)
            if evidence is None:
                self._mark_outcome_unknown(
                    case_id=case_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    attachment_id=attachment_id,
                    tool_name=tool_name,
                )
                raise RuntimeAttachmentOutcomeUnknown(
                    "Imported Evidence could not be reloaded from durable Case state."
                )
        return self._finalize_import(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            attachment_id=attachment_id,
            source_type=source_type,
            evidence=evidence,
            adopted=False,
            import_result=asdict(imported),
            tool_name=tool_name,
            batch_index=batch_index,
        )

    def _unknown_item_snapshot(
        self,
        *,
        case_id: str,
        attachment_id: str,
        source_type: str,
        possible_audit_id: str | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "attachment_id": attachment_id,
            "source_type": source_type,
            "status": "outcome_unknown",
            "error_code": "attachment_import_outcome_unknown",
        }
        with create_session(safe_case_dir(self._runtime, case_id) / "case.db") as session:
            record = session.get(StagedAttachmentRecord, attachment_id)
            if record is None or record.case_id != case_id:
                return result
            if record.evidence_id:
                result["possible_evidence_id"] = record.evidence_id
            if record.import_audit_id:
                result["possible_audit_id"] = record.import_audit_id
            elif (
                possible_audit_id
                and session.get(AuditEventRecord, possible_audit_id) is not None
            ):
                result["possible_audit_id"] = possible_audit_id
        return result

    def _claim(
        self,
        *,
        case_id: str,
        attachment_id: str,
        tool_call_id: str,
        source_type: str,
        staged_path: Path,
    ) -> None:
        db_path = safe_case_dir(self._runtime, case_id) / "case.db"
        with create_session(db_path) as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(StagedAttachmentRecord, attachment_id)
                if record is None or record.case_id != case_id:
                    raise RuntimeAttachmentValidationError(
                        "attachment_not_found",
                        "Staged attachment was not found in the current Case.",
                    )
                if record.status != "staged":
                    raise RuntimeAttachmentValidationError(
                        "attachment_already_importing",
                        "Staged attachment is no longer available for claim.",
                    )
                record.status = "importing"
                record.claim_tool_call_id = tool_call_id
                record.claimed_source_type = source_type
                record.staged_abs_path = str(staged_path.resolve())
                record.error_code = ""
                record.error_detail = ""
                record.updated_at = utc_now()
                session.add(record)
                session.commit()
            except Exception:
                session.rollback()
                raise

    def _finalize_import(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        attachment_id: str,
        source_type: str,
        evidence: EvidenceRecord,
        adopted: bool,
        import_result: dict[str, Any] | None = None,
        tool_name: str = RUNTIME_ATTACHMENT_IMPORT,
        batch_index: int | None = None,
    ) -> dict[str, Any]:
        try:
            gate_refs = self._validated_evidence_refs(
                case_id,
                tool_call_id,
                [evidence.evidence_id],
            )
        except RuntimeAttachmentOutcomeUnknown:
            self._mark_outcome_unknown(
                case_id=case_id,
                run_id=run_id,
                tool_call_id=tool_call_id,
                attachment_id=attachment_id,
                tool_name=tool_name,
            )
            raise
        audit_id = _runtime_attachment_audit_id(
            case_id,
            run_id,
            tool_call_id,
            tool_name,
            attachment_id=(
                attachment_id
                if tool_name == RUNTIME_ATTACHMENT_BATCH_IMPORT
                else None
            ),
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = case_dir / "case.db"
        already_imported: StagedAttachmentRecord | None = None
        with create_session(db_path) as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(StagedAttachmentRecord, attachment_id)
                if record is None or record.case_id != case_id:
                    raise RuntimeAttachmentConflict("Claimed attachment is missing.")
                if record.status == "imported":
                    already_imported = StagedAttachmentRecord.model_validate(
                        record.model_dump()
                    )
                    session.rollback()
                elif record.status != "importing":
                    raise RuntimeAttachmentConflict(
                        "Attachment cannot finalize outside importing state."
                    )
                elif (
                    record.claimed_source_type
                    and record.claimed_source_type != source_type
                ):
                    raise RuntimeAttachmentConflict(
                        "Attachment source type conflicts with its durable claim."
                    )
                elif record.claim_tool_call_id != tool_call_id:
                    raise RuntimeAttachmentConflict(
                        "Attachment is bound to a different durable ToolCall."
                    )
                if already_imported is not None:
                    pass
                else:
                    details: dict[str, Any] = {
                        "schema_version": "traceusb.runtime_staged_import.v1",
                        "case_id": case_id,
                        "run_id": run_id,
                        "tool_call_id": tool_call_id,
                        "tool_name": tool_name,
                        "attachment_id": attachment_id,
                        "source_type": source_type,
                        "evidence_id": evidence.evidence_id,
                        "evidence_sha256": evidence.sha256,
                        "evidence_size": evidence.size,
                        "evidence_stored_rel_path": evidence.stored_rel_path,
                        "adopted": adopted,
                    }
                    if batch_index is not None:
                        details["batch_index"] = batch_index
                    existing_audit = session.get(AuditEventRecord, audit_id)
                    if existing_audit is not None:
                        if (
                            existing_audit.action_type
                            != RUNTIME_ATTACHMENT_IMPORTED_ACTION
                            or existing_audit.target != attachment_id
                            or json.loads(existing_audit.details_json) != details
                        ):
                            raise RuntimeAttachmentConflict(
                                "Deterministic staged import Audit conflicts."
                            )
                    else:
                        session.add(
                            AuditEventRecord(
                                audit_id=audit_id,
                                case_id=case_id,
                                action_type=RUNTIME_ATTACHMENT_IMPORTED_ACTION,
                                target=attachment_id,
                                details_json=canonical_json(details),
                                created_at=utc_now(),
                            )
                        )
                    record.status = "imported"
                    record.claimed_source_type = source_type
                    record.evidence_id = evidence.evidence_id
                    record.import_audit_id = audit_id
                    record.error_code = ""
                    record.error_detail = ""
                    record.updated_at = utc_now()
                    session.add(record)
                    session.commit()
                    session.refresh(record)
                    attachment = _model_attachment(record)
            except Exception:
                session.rollback()
                raise
        if already_imported is not None:
            return self._reuse_imported(
                already_imported,
                case_id=case_id,
                tool_call_id=tool_call_id,
                source_type=source_type,
            )
        try:
            mirror_existing_audit_event(case_dir, audit_id)
        except Exception as exc:
            raise RuntimeAttachmentOutcomeUnknown(
                "Evidence import committed, but Runtime Audit mirroring failed."
            ) from exc
        return {
            "attachment": attachment,
            "evidence": {
                "evidence_id": evidence.evidence_id,
                "source_type": evidence.source_type,
                "sha256": evidence.sha256,
                "size": evidence.size,
                "stored_rel_path": evidence.stored_rel_path,
            },
            "evidence_refs": gate_refs,
            "audit_id": audit_id,
            "adopted": adopted,
            "reused": False,
            "import_result": import_result or {},
        }

    def _reuse_imported(
        self,
        record: StagedAttachmentRecord,
        *,
        case_id: str,
        tool_call_id: str,
        source_type: str,
    ) -> dict[str, Any]:
        if record.claimed_source_type != source_type:
            raise RuntimeAttachmentValidationError(
                "attachment_source_type_conflict",
                "Attachment was already imported with a different source type.",
            )
        if not record.evidence_id or not record.import_audit_id:
            raise RuntimeAttachmentConflict("Imported attachment linkage is incomplete.")
        with create_session(safe_case_dir(self._runtime, case_id) / "case.db") as session:
            evidence = session.get(EvidenceRecord, record.evidence_id)
            audit = session.get(AuditEventRecord, record.import_audit_id)
            if (
                evidence is None
                or evidence.case_id != case_id
                or audit is None
                or audit.case_id != case_id
                or audit.action_type != RUNTIME_ATTACHMENT_IMPORTED_ACTION
                or audit.target != record.attachment_id
            ):
                raise RuntimeAttachmentValidationError(
                    "attachment_import_linkage_invalid",
                    "Imported attachment linkage is no longer valid.",
                )
            evidence_snapshot = {
                "evidence_id": evidence.evidence_id,
                "source_type": evidence.source_type,
                "sha256": evidence.sha256,
                "size": evidence.size,
                "stored_rel_path": evidence.stored_rel_path,
            }
        refs = self._validated_evidence_refs(
            case_id,
            tool_call_id,
            [record.evidence_id],
        )
        return {
            "attachment": _model_attachment(record),
            "evidence": evidence_snapshot,
            "evidence_refs": refs,
            "audit_id": record.import_audit_id,
            "adopted": False,
            "reused": True,
            "import_result": {},
        }

    def _validated_staged_path(
        self,
        case_id: str,
        attachment_id: str,
        record: StagedAttachmentRecord,
    ) -> Path:
        home_relative = Path(record.staged_rel_path)
        case_prefix = Path("cases") / case_id
        try:
            case_relative = home_relative.relative_to(case_prefix)
        except ValueError as exc:
            raise ValueError("Staged attachment path is outside the current Case.") from exc
        expected_parent = (
            Path("imports") / "staged" / attachment_id / "source"
        )
        if case_relative.parent != expected_parent or case_relative.name != record.stored_filename:
            raise ValueError("Staged attachment path does not match its identity.")
        staged_path = safe_case_managed_path(
            self._runtime,
            case_id,
            case_relative,
        )
        if not staged_path.is_file():
            raise FileNotFoundError("Staged attachment managed file is missing.")
        if staged_path.stat().st_size != record.size:
            raise ValueError("Staged attachment size does not match.")
        if sha256_file(staged_path) != record.sha256:
            raise ValueError("Staged attachment SHA256 does not match.")
        return staged_path

    def _find_adoptable_evidence(
        self,
        record: StagedAttachmentRecord | None,
        source_type: str,
    ) -> EvidenceRecord | None:
        if record is None or record.case_id == "":
            return None
        db_path = safe_case_dir(self._runtime, record.case_id) / "case.db"
        with create_session(db_path) as session:
            candidates = session.exec(
                select(EvidenceRecord).where(
                    EvidenceRecord.case_id == record.case_id,
                    EvidenceRecord.source_type == source_type,
                    EvidenceRecord.sha256 == record.sha256,
                )
            ).all()
            matches: list[EvidenceRecord] = []
            for evidence in candidates:
                try:
                    notes = json.loads(evidence.notes or "{}")
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if notes.get("source_rel_path") == record.staged_rel_path:
                    matches.append(evidence)
            if len(matches) != 1:
                return None
            match = matches[0]
            # Return a detached immutable-value-like SQLModel snapshot.
            return EvidenceRecord.model_validate(match.model_dump())

    def _mark_invalid(
        self,
        *,
        case_id: str,
        attachment_id: str,
        error_code: str,
        expected_status: str = "staged",
    ) -> str:
        return self._mark_attachment_failure(
            case_id=case_id,
            attachment_id=attachment_id,
            audit_id=f"AUD-ATT-INVALID-{attachment_id.removeprefix('ATT-')}",
            action_type=RUNTIME_ATTACHMENT_INVALID_ACTION,
            status="invalid",
            error_code=error_code,
            expected_status=expected_status,
        )

    def _mark_outcome_unknown(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        attachment_id: str,
        tool_name: str = RUNTIME_ATTACHMENT_IMPORT,
    ) -> str:
        return self._mark_attachment_failure(
            case_id=case_id,
            attachment_id=attachment_id,
            audit_id=_runtime_attachment_audit_id(
                case_id,
                run_id,
                tool_call_id,
                f"{tool_name}_unknown",
                attachment_id=(
                    attachment_id
                    if tool_name == RUNTIME_ATTACHMENT_BATCH_IMPORT
                    else None
                ),
            ),
            action_type=RUNTIME_ATTACHMENT_UNKNOWN_ACTION,
            status="outcome_unknown",
            error_code="attachment_import_outcome_unknown",
            expected_status="importing",
            details_extra=(
                {"tool_name": tool_name}
                if tool_name == RUNTIME_ATTACHMENT_BATCH_IMPORT
                else None
            ),
        )

    def _mark_attachment_failure(
        self,
        *,
        case_id: str,
        attachment_id: str,
        audit_id: str,
        action_type: str,
        status: str,
        error_code: str,
        expected_status: str,
        details_extra: Mapping[str, Any] | None = None,
    ) -> str:
        case_dir = safe_case_dir(self._runtime, case_id)
        details = {
            "schema_version": "traceusb.staged_attachment_failure.v1",
            "case_id": case_id,
            "attachment_id": attachment_id,
            "status": status,
            "error_code": error_code,
        }
        if details_extra:
            details.update(dict(details_extra))
        with create_session(case_dir / "case.db") as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(StagedAttachmentRecord, attachment_id)
                if record is None or record.case_id != case_id:
                    raise RuntimeAttachmentConflict("Attachment failure target is missing.")
                if record.status != expected_status:
                    raise RuntimeAttachmentConflict(
                        "Attachment failure state changed concurrently."
                    )
                record.status = status
                record.error_code = error_code
                record.error_detail = ""
                record.updated_at = utc_now()
                session.add(record)
                existing = session.get(AuditEventRecord, audit_id)
                if existing is None:
                    session.add(
                        AuditEventRecord(
                            audit_id=audit_id,
                            case_id=case_id,
                            action_type=action_type,
                            target=attachment_id,
                            details_json=canonical_json(details),
                            created_at=utc_now(),
                        )
                    )
                elif (
                    existing.action_type != action_type
                    or existing.target != attachment_id
                    or json.loads(existing.details_json) != details
                ):
                    raise RuntimeAttachmentConflict(
                        "Deterministic Attachment failure Audit conflicts."
                    )
                session.commit()
            except Exception:
                session.rollback()
                raise
        mirror_existing_audit_event(case_dir, audit_id)
        return audit_id

    def _validate_context(
        self,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: dict[str, Any],
        *,
        tool_name: str,
    ) -> None:
        if Path(self._runtime.traceusb_home).resolve(strict=False) != self._authority_home:
            raise RuntimeAttachmentConflict(
                "Runtime Attachment TRACEUSB_HOME authority changed."
            )
        aggregate = self._store.get_run(case_id, run_id)
        current = next(
            (item for item in aggregate.tool_calls if item.tool_call_id == tool_call_id),
            None,
        )
        if (
            aggregate.run.case_id != case_id
            or aggregate.run.run_id != run_id
            or current is None
            or current.case_id != case_id
            or current.run_id != run_id
            or current.tool_name != tool_name
            or current.category is not ToolCategory.WRITE_CASE
            or current.status is not ToolCallStatus.RUNNING
            or canonical_json(current.input) != canonical_json(arguments)
        ):
            raise RuntimeAttachmentConflict(
                "Attachment import requires the matching running durable ToolCall."
            )

    def _validated_evidence_refs(
        self,
        case_id: str,
        tool_call_id: str,
        evidence_ids: list[str],
    ) -> list[str]:
        gate = self._evidence_gate.evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                evidence_refs=evidence_ids,
            ),
        )
        expected = sorted(set(evidence_ids))
        if sorted(gate.evidence_refs) != expected or gate.warnings:
            raise RuntimeAttachmentOutcomeUnknown(
                "Imported Evidence did not pass the current Case integrity gate."
            )
        return expected

    def _reject_secrets(
        self,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...],
    ) -> None:
        configured = get_minimax_api_key_values(self._runtime.config_dir)
        values = tuple(dict.fromkeys((*configured, *secret_values)))
        if contains_runtime_secret_value(canonical_json(arguments), secret_values=values):
            raise RuntimeAttachmentValidationError(
                "runtime_secret_input",
                "Attachment input contains a protected system secret.",
            )


def _is_integrity_failure(
    record: StagedAttachmentRecord,
    runtime: RuntimePaths,
    case_id: str,
    attachment_id: str,
) -> bool:
    try:
        home_relative = Path(record.staged_rel_path)
        case_relative = home_relative.relative_to(Path("cases") / case_id)
        expected_parent = Path("imports") / "staged" / attachment_id / "source"
        if case_relative.parent != expected_parent or case_relative.name != record.stored_filename:
            return True
        path = safe_case_managed_path(runtime, case_id, case_relative)
        return (
            not path.is_file()
            or path.stat().st_size != record.size
            or sha256_file(path) != record.sha256
        )
    except (OSError, RuntimeError, ValueError):
        return True


def _model_attachment(record: StagedAttachmentRecord) -> dict[str, Any]:
    return {
        "attachment_id": record.attachment_id,
        "case_id": record.case_id,
        "filename": record.original_filename,
        "sha256": record.sha256,
        "size": record.size,
        "status": record.status,
        "claimed_source_type": record.claimed_source_type or None,
        "evidence_id": record.evidence_id or None,
    }


def _runtime_attachment_audit_id(
    case_id: str,
    run_id: str,
    tool_call_id: str,
    action: str,
    *,
    attachment_id: str | None = None,
) -> str:
    identity = {
        "case_id": case_id,
        "run_id": run_id,
        "tool_call_id": tool_call_id,
        "action": action,
    }
    if attachment_id is not None:
        identity["attachment_id"] = attachment_id
    digest = sha256(
        canonical_json(identity).encode("utf-8")
    ).hexdigest()[:24].upper()
    return f"AUD-AGATT-{digest}"


def _plain_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise RuntimeAttachmentValidationError(
            "attachment_input_invalid",
            "Attachment input must be an object.",
        )
    return json.loads(canonical_json(dict(value)))


def _batch_items(value: Mapping[str, Any]) -> list[dict[str, str]]:
    if set(value) != {"items"} or type(value.get("items")) is not list:
        raise RuntimeAttachmentValidationError(
            "attachment_batch_input_invalid",
            "Batch import input must contain only an items array.",
        )
    raw_items = value["items"]
    if not 1 <= len(raw_items) <= MAX_BATCH_ATTACHMENTS:
        raise RuntimeAttachmentValidationError(
            "attachment_batch_size_invalid",
            f"Batch import requires 1-{MAX_BATCH_ATTACHMENTS} items.",
        )
    items: list[dict[str, str]] = []
    for raw in raw_items:
        if type(raw) is not dict or set(raw) != {"attachment_id", "source_type"}:
            raise RuntimeAttachmentValidationError(
                "attachment_batch_item_invalid",
                "Each batch item requires only attachment_id and source_type.",
            )
        attachment_id = raw.get("attachment_id")
        source_type = raw.get("source_type")
        if (
            type(attachment_id) is not str
            or len(attachment_id) != 36
            or not attachment_id.startswith("ATT-")
            or any(character not in "0123456789ABCDEF" for character in attachment_id[4:])
            or type(source_type) is not str
            or source_type not in ALLOWED_SOURCE_TYPES
        ):
            raise RuntimeAttachmentValidationError(
                "attachment_batch_item_invalid",
                "Batch item identity or source type is invalid.",
            )
        items.append(
            {
                "attachment_id": attachment_id,
                "source_type": source_type,
            }
        )
    attachment_ids = [item["attachment_id"] for item in items]
    if len(attachment_ids) != len(set(attachment_ids)):
        raise RuntimeAttachmentValidationError(
            "attachment_batch_duplicate",
            "Batch attachment_id values must be unique.",
        )
    return items


def _batch_result(
    *,
    status: str,
    batch_status: str,
    results: list[dict[str, Any]],
    evidence_refs: list[str],
    audit_refs: list[str],
    mutated: bool,
) -> dict[str, Any]:
    counts = {
        "imported": sum(item.get("status") == "imported" for item in results),
        "reused": sum(item.get("status") == "reused" for item in results),
        "rejected": sum(item.get("status") == "rejected" for item in results),
        "outcome_unknown": sum(
            item.get("status") == "outcome_unknown" for item in results
        ),
        "not_started": sum(
            item.get("status") == "not_started" for item in results
        ),
    }
    return {
        "status": status,
        "batch_status": batch_status,
        "results": results,
        "counts": counts,
        "evidence_refs": list(dict.fromkeys(evidence_refs)),
        "audit_refs": list(dict.fromkeys(audit_refs)),
        "mutated": mutated,
    }


def _status_guidance(status: str) -> str:
    return {
        "staged": "ready_for_import",
        "importing": "do_not_retry_import_in_progress",
        "imported": "use_existing_evidence_id",
        "invalid": "operator_must_replace_attachment",
        "outcome_unknown": "operator_verification_required",
    }.get(status, "operator_verification_required")


__all__ = [
    "MAX_BATCH_ATTACHMENTS",
    "MAX_BATCH_TOTAL_BYTES",
    "RUNTIME_ATTACHMENT_BATCH_IMPORT",
    "RUNTIME_ATTACHMENT_IMPORT",
    "RUNTIME_ATTACHMENT_LIST",
    "RuntimeAttachmentConflict",
    "RuntimeAttachmentOutcomeUnknown",
    "RuntimeAttachmentService",
    "RuntimeAttachmentValidationError",
]
