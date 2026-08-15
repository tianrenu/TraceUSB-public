from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import io
from ipaddress import ip_address
import json
import os
from pathlib import Path
import shutil
from threading import Event
from typing import Any, Callable

from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
)
from app.db.session import create_session
from app.domain.investigation_runs import (
    ToolCallStatus,
    ToolOutcome,
)
from app.services.action_policy import (
    ActionRiskTier,
    assess_windows_command,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import (
    safe_case_dir,
    safe_case_managed_path,
    validate_case_id,
)
from app.services.command_executor import (
    CommandActionApprovalRequired,
    CommandExecutionUncertain,
    CommandPolicyExecutionUnknown,
    CommandResult,
    execute_command,
)
from app.services.evidence_gate import EvidenceGate
from app.services.windows_host_collection_profile import (
    WINDOWS_HOST_COLLECTION_SCHEMA,
    WINDOWS_HOST_COLLECTION_TOOL_NAME,
    WINDOWS_HOST_COLLECTOR_BY_NAME,
    WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA,
    WINDOWS_HOST_COLLECTOR_PROFILES,
    WindowsHostCollectorProfile,
)
from app.services.windows_collection_authority import (
    validate_completed_collection_command,
    validate_runtime_collection_authority,
)


WINDOWS_HOST_COLLECTION_GENERATED_BY = "windows_host_collection"
WINDOWS_HOST_COLLECTION_ACTION = "windows_host_collection.completed"
WINDOWS_HOST_COLLECTION_ROOT = Path("evidence/host_collections")
WINDOWS_HOST_COLLECTION_MAX_STDOUT_BYTES = 64 * 1024 * 1024

_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "collector",
        "host_name",
        "observed_at",
        "row_limit",
        "row_count",
        "has_more",
        "rows",
    }
)
_PROCESS_KEYS = frozenset(
    {
        "ProcessId",
        "ParentProcessId",
        "Name",
        "ExecutablePath",
        "CommandLine",
    }
)
_TCP_KEYS = frozenset(
    {
        "LocalAddress",
        "LocalPort",
        "RemoteAddress",
        "RemotePort",
        "State",
        "OwningProcess",
    }
)
_SERVICE_KEYS = frozenset(
    {
        "Name",
        "DisplayName",
        "State",
        "StartMode",
        "PathName",
        "StartName",
    }
)
_MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "case_id",
        "run_id",
        "source_tool_call_id",
        "collection_id",
        "audit_id",
        "manifest_evidence_id",
        "host_name",
        "observed_start",
        "observed_end",
        "collection_status",
        "sections",
        "limitations",
        "advisory_only",
        "confirmed_fact",
        "malware_confirmed",
        "incident_attribution",
        "host_compromise_confirmed",
        "remote_execution",
        "credential_use",
        "host_state_changed",
    }
)
_MANIFEST_SECTION_KEYS = frozenset(
    {
        "collector",
        "status",
        "error_code",
        "row_limit",
        "row_count",
        "has_more",
        "observed_at",
        "source_command_id",
        "source_command_evidence_id",
        "command_audit_id",
        "evidence_id",
        "source_type",
        "stored_rel_path",
        "sha256",
        "size",
    }
)
_KNOWN_SECTION_FAILURES = frozenset(
    {
        "collector_start_failed",
        "collector_command_failed",
        "collector_output_invalid",
        "collector_host_mismatch",
    }
)
_BASE_LIMITATIONS = (
    "snapshot_only",
    "tcp_only",
    "protected_process_fields_may_be_null",
    "no_signature_or_file_hash_validation",
    "no_malware_or_incident_attribution",
)
_SECTION_SUFFIX = {
    "processes": "PROC",
    "tcp_connections": "NET",
    "services": "SVC",
}
_COMMAND_SUFFIX = {
    "processes": "PROC",
    "tcp_connections": "NET",
    "services": "SVC",
}


class WindowsHostCollectionError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        snapshot: dict[str, Any] | None = None,
    ):
        self.code = code
        self.snapshot = snapshot or {}
        super().__init__(message)


class WindowsHostCollectionOutcomeUnknown(WindowsHostCollectionError):
    def __init__(self, message: str, snapshot: dict[str, Any] | None = None):
        super().__init__(
            "windows_host_collection_outcome_unknown",
            message,
            snapshot,
        )


CommandRunner = Callable[..., CommandResult]


@dataclass(frozen=True, slots=True)
class ParsedCollectorOutput:
    collector: str
    host_name: str
    observed_at: str
    row_limit: int
    row_count: int
    has_more: bool
    rows: tuple[dict[str, Any], ...]


@dataclass(frozen=True, slots=True)
class CollectorAttempt:
    collector: str
    status: str
    error_code: str
    profile: WindowsHostCollectorProfile
    command: CommandResult | None
    parsed: ParsedCollectorOutput | None


def collect_windows_host(
    runtime: RuntimePaths,
    case_id: str,
    *,
    run_id: str,
    tool_call_id: str,
    cancellation: Event | None,
    command_runner: CommandRunner = execute_command,
    platform_name: str | None = None,
) -> dict[str, Any]:
    if not run_id or len(run_id) > 256:
        raise WindowsHostCollectionError(
            "windows_host_runtime_authority_missing",
            "A bounded durable Runtime Run is required.",
        )
    if not tool_call_id or len(tool_call_id) > 256:
        raise WindowsHostCollectionError(
            "windows_host_runtime_authority_missing",
            "A bounded durable Runtime ToolCall is required.",
        )
    effective_platform = os.name if platform_name is None else platform_name
    if effective_platform != "nt":
        raise WindowsHostCollectionError(
            "windows_host_platform_unsupported",
            "Windows Host Collection requires Windows 10 or Windows 11.",
        )

    case_date = validate_case_id(case_id)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir() or not db_path.is_file():
        raise WindowsHostCollectionError(
            "windows_host_case_not_found",
            "The current Case workspace is unavailable.",
        )
    _validate_runtime_authority(
        db_path=db_path,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
    )

    identity = _collection_identity(tool_call_id)
    collection_id = f"WHC-{identity}"
    audit_id = f"AUD-WHC-{identity}"
    final_dir = safe_case_managed_path(
        runtime,
        case_id,
        WINDOWS_HOST_COLLECTION_ROOT / collection_id,
    )
    staging_dir = safe_case_managed_path(
        runtime,
        case_id,
        WINDOWS_HOST_COLLECTION_ROOT / f".{collection_id}.staging",
    )
    evidence_ids = _evidence_ids(case_date, identity)
    command_ids = {
        profile.collector: f"CMD-WHC-{identity}-{_COMMAND_SUFFIX[profile.collector]}"
        for profile in WINDOWS_HOST_COLLECTOR_PROFILES
    }

    adopted = _adopt_completed_collection(
        runtime=runtime,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        collection_id=collection_id,
        audit_id=audit_id,
        final_dir=final_dir,
        evidence_ids=evidence_ids,
        command_ids=command_ids,
    )
    if adopted is not None:
        return adopted
    _reject_unresolved_identity(
        db_path=db_path,
        final_dir=final_dir,
        staging_dir=staging_dir,
        audit_id=audit_id,
        evidence_ids=evidence_ids,
        command_ids=command_ids,
    )

    for profile in WINDOWS_HOST_COLLECTOR_PROFILES:
        _verify_profile_action_policy(profile)
    attempts: list[CollectorAttempt] = []
    for profile in WINDOWS_HOST_COLLECTOR_PROFILES:
        command_id = command_ids[profile.collector]
        try:
            command = command_runner(
                runtime=runtime,
                case_id=case_id,
                command_id=command_id,
                command_text=profile.command_text,
                shell_type="powershell",
                timeout_seconds=profile.timeout_seconds,
                generated_by=WINDOWS_HOST_COLLECTION_GENERATED_BY,
                prompt_context_id=tool_call_id,
                secret_values=(),
                cancellation=cancellation,
            )
        except CommandExecutionUncertain as exc:
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="outcome_unknown",
                    error_code="collector_outcome_unknown",
                    profile=profile,
                    command=exc.result,
                    parsed=None,
                )
            )
            raise WindowsHostCollectionOutcomeUnknown(
                "A fixed host collector was interrupted after execution started.",
                _unknown_snapshot(
                    collection_id,
                    attempts,
                    evidence_ids,
                    audit_id,
                ),
            ) from exc
        except (CommandPolicyExecutionUnknown, CommandActionApprovalRequired) as exc:
            raise WindowsHostCollectionOutcomeUnknown(
                "The Command policy boundary could not prove a collector outcome.",
                _unknown_snapshot(
                    collection_id,
                    attempts,
                    evidence_ids,
                    audit_id,
                ),
            ) from exc
        except Exception:
            if _command_identity_exists(db_path, command_id):
                raise WindowsHostCollectionOutcomeUnknown(
                    "A fixed host collector left unresolved durable Command state.",
                    _unknown_snapshot(
                        collection_id,
                        attempts,
                        evidence_ids,
                        audit_id,
                    ),
                ) from None
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="failed",
                    error_code="collector_start_failed",
                    profile=profile,
                    command=None,
                    parsed=None,
                )
            )
            continue

        if command.disposition != "completed":
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="outcome_unknown",
                    error_code="collector_outcome_unknown",
                    profile=profile,
                    command=command,
                    parsed=None,
                )
            )
            raise WindowsHostCollectionOutcomeUnknown(
                "A fixed host collector did not return a proven terminal result.",
                _unknown_snapshot(
                    collection_id,
                    attempts,
                    evidence_ids,
                    audit_id,
                ),
            )
        try:
            _validate_completed_command_authority(
                runtime=runtime,
                case_id=case_id,
                tool_call_id=tool_call_id,
                profile=profile,
                expected_command_id=command_id,
                command=command,
            )
        except WindowsHostCollectionOutcomeUnknown as exc:
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="outcome_unknown",
                    error_code="collector_command_authority_invalid",
                    profile=profile,
                    command=command,
                    parsed=None,
                )
            )
            raise WindowsHostCollectionOutcomeUnknown(
                "A completed collector lacks exact Command Evidence/Audit authority.",
                _unknown_snapshot(
                    collection_id,
                    attempts,
                    evidence_ids,
                    audit_id,
                ),
            ) from exc
        if command.exit_code != 0:
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="failed",
                    error_code="collector_command_failed",
                    profile=profile,
                    command=command,
                    parsed=None,
                )
            )
            continue
        try:
            parsed = parse_windows_host_collector_output(
                Path(command.stdout_abs_path),
                profile,
            )
        except WindowsHostCollectionError:
            attempts.append(
                CollectorAttempt(
                    collector=profile.collector,
                    status="failed",
                    error_code="collector_output_invalid",
                    profile=profile,
                    command=command,
                    parsed=None,
                )
            )
            continue
        attempts.append(
            CollectorAttempt(
                collector=profile.collector,
                status="completed",
                error_code="",
                profile=profile,
                command=command,
                parsed=parsed,
            )
        )

    return _persist_collection(
        runtime=runtime,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        collection_id=collection_id,
        audit_id=audit_id,
        case_date=case_date,
        final_dir=final_dir,
        staging_dir=staging_dir,
        evidence_ids=evidence_ids,
        command_ids=command_ids,
        attempts=attempts,
    )


def parse_windows_host_collector_output(
    stdout_path: Path,
    profile: WindowsHostCollectorProfile,
) -> ParsedCollectorOutput:
    try:
        size = stdout_path.stat().st_size
    except OSError as exc:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector stdout is unavailable.",
        ) from exc
    if size <= 0 or size > WINDOWS_HOST_COLLECTION_MAX_STDOUT_BYTES:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector stdout exceeds the fixed byte contract.",
        )
    try:
        text = stdout_path.read_text(encoding="utf-8", errors="strict")
        payload = json.loads(text, object_pairs_hook=_unique_json_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector stdout is not strict UTF-8 JSON.",
        ) from exc
    if type(payload) is not dict or frozenset(payload) != _ROOT_KEYS:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector output root schema is invalid.",
        )
    if payload["schema_version"] != WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector output schema version is invalid.",
        )
    if payload["collector"] != profile.collector:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector output identity is invalid.",
        )
    host_name = _bounded_text(payload["host_name"], 255, required=True)
    observed_at = _utc_timestamp(payload["observed_at"])
    row_limit = _strict_int(payload["row_limit"], 1, profile.row_limit)
    if row_limit != profile.row_limit:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector output row limit drifted.",
        )
    row_count = _strict_int(payload["row_count"], 0, profile.row_limit)
    has_more = payload["has_more"]
    rows = payload["rows"]
    if type(has_more) is not bool or type(rows) is not list:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector Coverage fields are invalid.",
        )
    if len(rows) != row_count or len(rows) > profile.row_limit:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector row count is inconsistent.",
        )
    if has_more and row_count != profile.row_limit:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector truncation sentinel is inconsistent.",
        )
    normalized = tuple(
        _normalize_collector_row(profile.collector, row)
        for row in rows
    )
    return ParsedCollectorOutput(
        collector=profile.collector,
        host_name=host_name,
        observed_at=observed_at,
        row_limit=row_limit,
        row_count=row_count,
        has_more=has_more,
        rows=normalized,
    )


def _normalize_collector_row(
    collector: str,
    value: Any,
) -> dict[str, Any]:
    if type(value) is not dict:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector rows must be JSON objects.",
        )
    if collector == "processes":
        if frozenset(value) != _PROCESS_KEYS:
            raise WindowsHostCollectionError(
                "collector_output_invalid",
                "Process row schema is invalid.",
            )
        return {
            "ProcessId": _strict_int(value["ProcessId"], 0, 4_294_967_295),
            "ParentProcessId": _strict_int(
                value["ParentProcessId"],
                0,
                4_294_967_295,
            ),
            "Name": _bounded_text(value["Name"], 512),
            "ExecutablePath": _bounded_text(value["ExecutablePath"], 2048),
            "CommandLine": _bounded_text(value["CommandLine"], 4096),
        }
    if collector == "tcp_connections":
        if frozenset(value) != _TCP_KEYS:
            raise WindowsHostCollectionError(
                "collector_output_invalid",
                "TCP connection row schema is invalid.",
            )
        return {
            "LocalAddress": _canonical_ip(value["LocalAddress"]),
            "LocalPort": _strict_int(value["LocalPort"], 0, 65_535),
            "RemoteAddress": _canonical_ip(value["RemoteAddress"]),
            "RemotePort": _strict_int(value["RemotePort"], 0, 65_535),
            "State": _bounded_text(value["State"], 64),
            "OwningProcess": _strict_int(
                value["OwningProcess"],
                0,
                4_294_967_295,
            ),
        }
    if collector == "services":
        if frozenset(value) != _SERVICE_KEYS:
            raise WindowsHostCollectionError(
                "collector_output_invalid",
                "Service row schema is invalid.",
            )
        return {
            "Name": _bounded_text(value["Name"], 512),
            "DisplayName": _bounded_text(value["DisplayName"], 512),
            "State": _bounded_text(value["State"], 64),
            "StartMode": _bounded_text(value["StartMode"], 64),
            "PathName": _bounded_text(value["PathName"], 4096),
            "StartName": _bounded_text(value["StartName"], 512),
        }
    raise WindowsHostCollectionError(
        "collector_output_invalid",
        "Collector identity is unsupported.",
    )


def _persist_collection(
    *,
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    audit_id: str,
    case_date: str,
    final_dir: Path,
    staging_dir: Path,
    evidence_ids: dict[str, str],
    command_ids: dict[str, str],
    attempts: list[CollectorAttempt],
) -> dict[str, Any]:
    completed = [item for item in attempts if item.status == "completed"]
    collection_status = (
        "completed"
        if len(completed) == len(WINDOWS_HOST_COLLECTOR_PROFILES)
        else "partial"
        if completed
        else "failed"
    )
    host_names = {
        item.parsed.host_name.casefold()
        for item in completed
        if item.parsed is not None
    }
    if len(host_names) > 1:
        completed = []
        attempts = [
            CollectorAttempt(
                collector=item.collector,
                status="failed" if item.status == "completed" else item.status,
                error_code=(
                    "collector_host_mismatch"
                    if item.status == "completed"
                    else item.error_code
                ),
                profile=item.profile,
                command=item.command,
                parsed=None if item.status == "completed" else item.parsed,
            )
            for item in attempts
        ]
        collection_status = "failed"

    host_name = (
        completed[0].parsed.host_name
        if completed and completed[0].parsed is not None
        else ""
    )
    observed_values = sorted(
        item.parsed.observed_at
        for item in completed
        if item.parsed is not None
    )
    observed_start = observed_values[0] if observed_values else ""
    observed_end = observed_values[-1] if observed_values else ""
    limitations = _collection_limitations(attempts)

    parent_dir = safe_case_managed_path(
        runtime,
        case_id,
        WINDOWS_HOST_COLLECTION_ROOT,
    )
    parent_dir.mkdir(parents=True, exist_ok=True)
    safe_case_managed_path(runtime, case_id, WINDOWS_HOST_COLLECTION_ROOT)
    if final_dir.exists() or staging_dir.exists():
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection output identity exists before the write boundary.",
            _unknown_snapshot(
                collection_id,
                attempts,
                evidence_ids,
                audit_id,
            ),
        )

    artifacts: dict[str, dict[str, Any]] = {}
    try:
        staging_dir.mkdir()
        process_names = _process_names_by_pid(completed)
        for attempt in completed:
            assert attempt.parsed is not None
            output_path = staging_dir / attempt.profile.filename
            if attempt.collector == "processes":
                _write_process_csv(
                    output_path,
                    attempt.parsed,
                )
            elif attempt.collector == "tcp_connections":
                _write_network_csv(
                    output_path,
                    attempt.parsed,
                    process_names,
                )
            elif attempt.collector == "services":
                _write_services_json(
                    output_path,
                    attempt.parsed,
                )
            else:
                raise WindowsHostCollectionError(
                    "windows_host_collection_write_failed",
                    "Collector output identity is unsupported.",
                )
            artifacts[attempt.collector] = _artifact_metadata(
                runtime,
                output_path,
                evidence_ids[attempt.collector],
                attempt.profile.source_type,
                collection_id,
                final_dir,
            )

        manifest_path = staging_dir / "manifest.json"
        manifest = _manifest_payload(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            collection_id=collection_id,
            audit_id=audit_id,
            host_name=host_name,
            observed_start=observed_start,
            observed_end=observed_end,
            collection_status=collection_status,
            attempts=attempts,
            artifacts=artifacts,
            limitations=limitations,
            manifest_evidence_id=evidence_ids["manifest"],
        )
        _write_json(manifest_path, manifest)
        artifacts["manifest"] = _artifact_metadata(
            runtime,
            manifest_path,
            evidence_ids["manifest"],
            "windows_host_collection_manifest",
            collection_id,
            final_dir,
        )
        if (
            safe_case_managed_path(
                runtime,
                case_id,
                WINDOWS_HOST_COLLECTION_ROOT / f".{collection_id}.staging",
            )
            != staging_dir
            or safe_case_managed_path(
                runtime,
                case_id,
                WINDOWS_HOST_COLLECTION_ROOT / collection_id,
            )
            != final_dir
        ):
            raise WindowsHostCollectionError(
                "windows_host_collection_write_failed",
                "Canonical collection paths changed before finalization.",
            )
        os.replace(staging_dir, final_dir)
    except WindowsHostCollectionOutcomeUnknown:
        raise
    except Exception as exc:
        if staging_dir.is_dir() and not final_dir.exists():
            _remove_owned_staging(runtime, case_id, staging_dir)
            raise WindowsHostCollectionError(
                "windows_host_collection_write_failed",
                "Canonical host Evidence could not be written.",
                _known_failure_snapshot(
                    collection_id,
                    attempts,
                    evidence_ids,
                    audit_id,
                ),
            ) from exc
        raise WindowsHostCollectionOutcomeUnknown(
            "Canonical host Evidence crossed an uncertain file boundary.",
            _unknown_snapshot(
                collection_id,
                attempts,
                evidence_ids,
                audit_id,
            ),
        ) from exc

    final_artifacts = _rebase_artifacts(runtime, final_dir, artifacts)
    manifest = _read_manifest(final_dir / "manifest.json")
    _validate_collection_manifest(
        runtime=runtime,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        collection_id=collection_id,
        audit_id=audit_id,
        final_dir=final_dir,
        evidence_ids=evidence_ids,
        command_ids=command_ids,
        manifest=manifest,
    )
    db_path = safe_case_dir(runtime, case_id) / "case.db"
    try:
        with create_session(db_path) as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            for evidence_id in evidence_ids.values():
                if session.get(EvidenceRecord, evidence_id) is not None:
                    raise WindowsHostCollectionOutcomeUnknown(
                        "Derived Evidence identity already exists.",
                        _unknown_snapshot(
                            collection_id,
                            attempts,
                            evidence_ids,
                            audit_id,
                        ),
                    )
            if session.get(AuditEventRecord, audit_id) is not None:
                raise WindowsHostCollectionOutcomeUnknown(
                    "Collection Audit identity already exists.",
                    _unknown_snapshot(
                        collection_id,
                        attempts,
                        evidence_ids,
                        audit_id,
                    ),
                )
            for key, artifact in final_artifacts.items():
                related_command_id = ""
                if key != "manifest":
                    related = next(
                        item for item in attempts if item.collector == key
                    )
                    related_command_id = (
                        related.command.command_id if related.command is not None else ""
                    )
                session.add(
                    EvidenceRecord(
                        evidence_id=str(artifact["evidence_id"]),
                        case_id=case_id,
                        source_type=str(artifact["source_type"]),
                        original_filename=Path(str(artifact["abs_path"])).name,
                        stored_abs_path=str(artifact["abs_path"]),
                        stored_rel_path=str(artifact["rel_path"]),
                        sha256=str(artifact["sha256"]),
                        size=int(artifact["size"]),
                        parser_status="parsed",
                        related_command_id=related_command_id or None,
                        notes=_evidence_notes(
                            collection_id=collection_id,
                            key=key,
                            attempts=attempts,
                            manifest_sha256=str(
                                final_artifacts["manifest"]["sha256"]
                            ),
                        ),
                    )
                )
            audit_details = _audit_details(
                case_id=case_id,
                run_id=run_id,
                tool_call_id=tool_call_id,
                collection_id=collection_id,
                collection_status=collection_status,
                attempts=attempts,
                final_artifacts=final_artifacts,
                limitations=limitations,
            )
            session.add(
                AuditEventRecord(
                    audit_id=audit_id,
                    case_id=case_id,
                    action_type=WINDOWS_HOST_COLLECTION_ACTION,
                    target=collection_id,
                    details_json=json.dumps(
                        audit_details,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                )
            )
            session.commit()
    except WindowsHostCollectionOutcomeUnknown:
        raise
    except Exception as exc:
        raise WindowsHostCollectionOutcomeUnknown(
            "Canonical host Evidence crossed an uncertain database boundary.",
            _unknown_snapshot(
                collection_id,
                attempts,
                evidence_ids,
                audit_id,
            ),
        ) from exc

    try:
        mirror_existing_audit_event(safe_case_dir(runtime, case_id), audit_id)
    except Exception as exc:
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection Audit mirror could not be reconciled.",
            _unknown_snapshot(
                collection_id,
                attempts,
                evidence_ids,
                audit_id,
            ),
        ) from exc

    return _result_from_manifest(
        manifest=manifest,
        final_artifacts=final_artifacts,
        audit_id=audit_id,
        adopted=False,
    )


def _adopt_completed_collection(
    *,
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    audit_id: str,
    final_dir: Path,
    evidence_ids: dict[str, str],
    command_ids: dict[str, str],
) -> dict[str, Any] | None:
    db_path = safe_case_dir(runtime, case_id) / "case.db"
    with create_session(db_path) as session:
        audit = session.get(AuditEventRecord, audit_id)
        records = {
            key: session.get(EvidenceRecord, evidence_id)
            for key, evidence_id in evidence_ids.items()
        }
        commands = {
            key: session.get(CommandRecord, command_id)
            for key, command_id in command_ids.items()
        }
    if audit is None and not any(records.values()) and not final_dir.exists():
        return None
    if (
        audit is None
        or audit.case_id != case_id
        or audit.action_type != WINDOWS_HOST_COLLECTION_ACTION
        or not final_dir.is_dir()
        or records["manifest"] is None
    ):
        return None
    manifest = _read_manifest(final_dir / "manifest.json")
    try:
        _validate_collection_manifest(
            runtime=runtime,
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            collection_id=collection_id,
            audit_id=audit_id,
            final_dir=final_dir,
            evidence_ids=evidence_ids,
            command_ids=command_ids,
            manifest=manifest,
        )
    except WindowsHostCollectionOutcomeUnknown:
        return None
    final_artifacts: dict[str, dict[str, Any]] = {}
    expected_sections = {
        str(item.get("collector"))
        for item in manifest.get("sections", [])
        if type(item) is dict and item.get("status") == "completed"
    }
    expected_keys = {*expected_sections, "manifest"}
    for key in expected_keys:
        record = records.get(key)
        if record is None or record.case_id != case_id:
            return None
        try:
            path = runtime.abs_from_rel(record.stored_rel_path)
        except ValueError:
            return None
        if not _validate_existing_evidence_path(
            runtime,
            case_id,
            path,
            record.stored_rel_path,
            record.sha256,
            record.size,
        ):
            return None
        final_artifacts[key] = {
            "artifact_type": _artifact_type(key),
            "evidence_id": record.evidence_id,
            "source_type": record.source_type,
            "abs_path": str(path),
            "rel_path": record.stored_rel_path,
            "sha256": record.sha256,
            "size": record.size,
        }
        manifest_section = next(
            (
                item
                for item in manifest["sections"]
                if type(item) is dict and item.get("collector") == key
            ),
            None,
        )
        expected_source_type = (
            "windows_host_collection_manifest"
            if key == "manifest"
            else WINDOWS_HOST_COLLECTOR_BY_NAME[key].source_type
        )
        expected_command_id = (
            None if key == "manifest" else command_ids[key]
        )
        if (
            record.evidence_id != evidence_ids[key]
            or record.source_type != expected_source_type
            or record.original_filename != path.name
            or record.parser_status != "parsed"
            or record.related_command_id != expected_command_id
            or (
                manifest_section is not None
                and (
                    manifest_section["evidence_id"] != record.evidence_id
                    or manifest_section["stored_rel_path"]
                    != record.stored_rel_path
                    or manifest_section["sha256"] != record.sha256
                    or manifest_section["size"] != record.size
                )
            )
        ):
            return None
    for key, record in records.items():
        if key not in expected_keys and record is not None:
            return None
    if not _validate_adopted_collection_authority(
        runtime=runtime,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        collection_id=collection_id,
        audit_id=audit_id,
        audit=audit,
        manifest=manifest,
        records=records,
        commands=commands,
        evidence_ids=evidence_ids,
        command_ids=command_ids,
    ):
        return None
    mirror_existing_audit_event(safe_case_dir(runtime, case_id), audit_id)
    return _result_from_manifest(
        manifest=manifest,
        final_artifacts=final_artifacts,
        audit_id=audit_id,
        adopted=True,
    )


def _validate_adopted_collection_authority(
    *,
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    audit_id: str,
    audit: AuditEventRecord,
    manifest: dict[str, Any],
    records: dict[str, EvidenceRecord | None],
    commands: dict[str, CommandRecord | None],
    evidence_ids: dict[str, str],
    command_ids: dict[str, str],
) -> bool:
    if (
        audit.audit_id != audit_id
        or audit.case_id != case_id
        or audit.action_type != WINDOWS_HOST_COLLECTION_ACTION
        or audit.target != collection_id
    ):
        return False
    try:
        audit_details = json.loads(
            audit.details_json,
            object_pairs_hook=_unique_json_object,
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    if type(audit_details) is not dict:
        return False
    expected_audit_values = {
        "case_id": case_id,
        "run_id": run_id,
        "source_tool_call_id": tool_call_id,
        "tool_name": WINDOWS_HOST_COLLECTION_TOOL_NAME,
        "collection_id": collection_id,
        "collection_status": manifest["collection_status"],
        "limitations": manifest["limitations"],
        "advisory_only": True,
        "confirmed_fact": False,
    }
    if any(
        audit_details.get(key) != value
        for key, value in expected_audit_values.items()
    ):
        return False
    raw_audit_sections = audit_details.get("sections")
    if type(raw_audit_sections) is not list or len(raw_audit_sections) != len(
        WINDOWS_HOST_COLLECTOR_PROFILES
    ):
        return False
    manifest_by_collector = {
        str(section["collector"]): section
        for section in manifest["sections"]
    }
    for audit_section in raw_audit_sections:
        if type(audit_section) is not dict:
            return False
        collector = str(audit_section.get("collector") or "")
        manifest_section = manifest_by_collector.get(collector)
        if manifest_section is None:
            return False
        expected_section = {
            "collector": collector,
            "status": manifest_section["status"],
            "error_code": manifest_section["error_code"],
            "row_count": manifest_section["row_count"],
            "has_more": manifest_section["has_more"],
            "command_id": manifest_section["source_command_id"],
            "command_evidence_id": manifest_section[
                "source_command_evidence_id"
            ],
            "evidence_id": manifest_section["evidence_id"],
        }
        if any(
            audit_section.get(key) != value
            for key, value in expected_section.items()
        ):
            return False

    expected_derived_ids = [
        record.evidence_id
        for record in records.values()
        if record is not None
    ]
    raw_audit_evidence = audit_details.get("evidence_ids")
    if (
        type(raw_audit_evidence) is not list
        or any(type(value) is not str for value in raw_audit_evidence)
        or len(raw_audit_evidence) != len(expected_derived_ids)
        or set(raw_audit_evidence) != set(expected_derived_ids)
    ):
        return False
    try:
        derived_gate = EvidenceGate(runtime).evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                evidence_refs=expected_derived_ids,
            ),
        )
    except Exception:
        return False
    if (
        derived_gate.warnings
        or sorted(derived_gate.evidence_refs)
        != sorted(expected_derived_ids)
    ):
        return False

    for profile in WINDOWS_HOST_COLLECTOR_PROFILES:
        section = manifest_by_collector[profile.collector]
        command_record = commands[profile.collector]
        if not section["source_command_id"]:
            if command_record is not None:
                return False
            continue
        if command_record is None:
            return False
        if (
            command_record.command_id != command_ids[profile.collector]
            or command_record.case_id != case_id
            or command_record.generated_by
            != WINDOWS_HOST_COLLECTION_GENERATED_BY
            or command_record.prompt_context_id != tool_call_id
            or command_record.command_text != profile.command_text
            or command_record.shell_type != "powershell"
            or command_record.evidence_id
            != section["source_command_evidence_id"]
            or not _is_sha256(command_record.output_sha256)
            or (
                section["status"] == "completed"
                and command_record.exit_code != 0
            )
            or (
                section["error_code"] == "collector_command_failed"
                and (
                    type(command_record.exit_code) is not int
                    or command_record.exit_code == 0
                )
            )
            or (
                section["error_code"]
                in {"collector_output_invalid", "collector_host_mismatch"}
                and command_record.exit_code != 0
            )
        ):
            return False
        with create_session(
            safe_case_dir(runtime, case_id) / "case.db"
        ) as session:
            command_evidence = session.get(
                EvidenceRecord,
                section["source_command_evidence_id"],
            )
            command_audit = session.get(
                AuditEventRecord,
                section["command_audit_id"],
            )
        if (
            command_evidence is None
            or command_evidence.case_id != case_id
            or command_evidence.source_type != "command_output"
            or command_evidence.related_command_id
            != command_record.command_id
            or command_evidence.sha256 != command_record.output_sha256
            or command_audit is None
            or command_audit.case_id != case_id
            or command_audit.action_type != "command.finished"
            or command_audit.target != command_record.command_id
        ):
            return False
        try:
            command_gate = EvidenceGate(runtime).evaluate(
                case_id,
                tool_call_id,
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=[command_evidence.evidence_id],
                ),
            )
            command_audit_details = json.loads(
                command_audit.details_json,
                object_pairs_hook=_unique_json_object,
            )
        except Exception:
            return False
        if (
            command_gate.warnings
            or command_gate.evidence_refs != [command_evidence.evidence_id]
            or type(command_audit_details) is not dict
            or command_audit_details.get("case_id") != case_id
            or command_audit_details.get("command_id")
            != command_record.command_id
            or command_audit_details.get("evidence_id")
            != command_evidence.evidence_id
            or command_audit_details.get("output_sha256")
            != command_record.output_sha256
            or command_audit_details.get("generated_by")
            != WINDOWS_HOST_COLLECTION_GENERATED_BY
            or command_audit_details.get("prompt_context_id") != tool_call_id
            or command_audit_details.get("command_text")
            != profile.command_text
            or command_audit_details.get("disposition") != "completed"
        ):
            return False
        try:
            mirror_existing_audit_event(
                safe_case_dir(runtime, case_id),
                command_audit.audit_id,
            )
        except Exception as exc:
            raise WindowsHostCollectionOutcomeUnknown(
                "Adopted collector Command Audit mirror cannot be proven."
            ) from exc
    return True


def _reject_unresolved_identity(
    *,
    db_path: Path,
    final_dir: Path,
    staging_dir: Path,
    audit_id: str,
    evidence_ids: dict[str, str],
    command_ids: dict[str, str],
) -> None:
    if final_dir.exists() or staging_dir.exists():
        raise WindowsHostCollectionOutcomeUnknown(
            "A prior host collection left unresolved filesystem state."
        )
    with create_session(db_path) as session:
        if session.get(AuditEventRecord, audit_id) is not None:
            raise WindowsHostCollectionOutcomeUnknown(
                "A prior host collection left unresolved Audit state."
            )
        if any(
            session.get(EvidenceRecord, evidence_id) is not None
            for evidence_id in evidence_ids.values()
        ):
            raise WindowsHostCollectionOutcomeUnknown(
                "A prior host collection left unresolved Evidence state."
            )
        if any(
            session.get(CommandRecord, command_id) is not None
            for command_id in command_ids.values()
        ):
            raise WindowsHostCollectionOutcomeUnknown(
                "A prior host collection left unresolved Command state."
            )


def _verify_profile_action_policy(profile: WindowsHostCollectorProfile) -> None:
    assessment = assess_windows_command(profile.command_text, "powershell")
    if (
        assessment.risk_tier is not ActionRiskTier.AUTO_COLLECT
        or assessment.vetted_collection_id != profile.collection_id
    ):
        raise WindowsHostCollectionError(
            "windows_host_collection_policy_drift",
            "A fixed host collector no longer matches its reviewed Action Policy.",
        )


def _validate_runtime_authority(
    *,
    db_path: Path,
    case_id: str,
    run_id: str,
    tool_call_id: str,
) -> None:
    validate_runtime_collection_authority(
        db_path=db_path,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        tool_name=WINDOWS_HOST_COLLECTION_TOOL_NAME,
        error_type=WindowsHostCollectionError,
        error_code="windows_host_runtime_authority_invalid",
        label="Windows Host Collection",
    )

def _validate_completed_command_authority(
    *,
    runtime: RuntimePaths,
    case_id: str,
    tool_call_id: str,
    profile: WindowsHostCollectorProfile,
    expected_command_id: str,
    command: CommandResult,
) -> None:
    validate_completed_collection_command(
        runtime=runtime,
        case_id=case_id,
        tool_call_id=tool_call_id,
        profile=profile,
        expected_command_id=expected_command_id,
        command=command,
        generated_by=WINDOWS_HOST_COLLECTION_GENERATED_BY,
        outcome_type=WindowsHostCollectionOutcomeUnknown,
    )

def _manifest_payload(
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    audit_id: str,
    host_name: str,
    observed_start: str,
    observed_end: str,
    collection_status: str,
    attempts: list[CollectorAttempt],
    artifacts: dict[str, dict[str, Any]],
    limitations: list[str],
    manifest_evidence_id: str,
) -> dict[str, Any]:
    return {
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "case_id": case_id,
        "run_id": run_id,
        "source_tool_call_id": tool_call_id,
        "collection_id": collection_id,
        "audit_id": audit_id,
        "manifest_evidence_id": manifest_evidence_id,
        "host_name": host_name,
        "observed_start": observed_start,
        "observed_end": observed_end,
        "collection_status": collection_status,
        "sections": [
            {
                "collector": attempt.collector,
                "status": attempt.status,
                "error_code": attempt.error_code,
                "row_limit": attempt.profile.row_limit,
                "row_count": (
                    attempt.parsed.row_count if attempt.parsed is not None else 0
                ),
                "has_more": (
                    attempt.parsed.has_more if attempt.parsed is not None else False
                ),
                "observed_at": (
                    attempt.parsed.observed_at if attempt.parsed is not None else ""
                ),
                "source_command_id": (
                    attempt.command.command_id if attempt.command is not None else ""
                ),
                "source_command_evidence_id": (
                    attempt.command.evidence_id if attempt.command is not None else ""
                ),
                "command_audit_id": (
                    attempt.command.audit_id if attempt.command is not None else ""
                ),
                "evidence_id": (
                    artifacts[attempt.collector]["evidence_id"]
                    if attempt.collector in artifacts
                    else ""
                ),
                "source_type": (
                    artifacts[attempt.collector]["source_type"]
                    if attempt.collector in artifacts
                    else attempt.profile.source_type
                ),
                "stored_rel_path": (
                    artifacts[attempt.collector]["rel_path"]
                    if attempt.collector in artifacts
                    else ""
                ),
                "sha256": (
                    artifacts[attempt.collector]["sha256"]
                    if attempt.collector in artifacts
                    else ""
                ),
                "size": (
                    artifacts[attempt.collector]["size"]
                    if attempt.collector in artifacts
                    else 0
                ),
            }
            for attempt in attempts
        ],
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
        "remote_execution": False,
        "credential_use": False,
        "host_state_changed": False,
    }


def _validate_collection_manifest(
    *,
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    audit_id: str,
    final_dir: Path,
    evidence_ids: dict[str, str],
    command_ids: dict[str, str],
    manifest: dict[str, Any],
) -> None:
    if frozenset(manifest) != _MANIFEST_KEYS:
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest root schema is invalid."
        )
    if (
        manifest["schema_version"] != WINDOWS_HOST_COLLECTION_SCHEMA
        or manifest["case_id"] != case_id
        or manifest["run_id"] != run_id
        or manifest["source_tool_call_id"] != tool_call_id
        or manifest["collection_id"] != collection_id
        or manifest["audit_id"] != audit_id
        or manifest["manifest_evidence_id"] != evidence_ids["manifest"]
        or manifest["advisory_only"] is not True
        or manifest["confirmed_fact"] is not False
        or manifest["malware_confirmed"] is not False
        or manifest["incident_attribution"] is not False
        or manifest["host_compromise_confirmed"] is not False
        or manifest["remote_execution"] is not False
        or manifest["credential_use"] is not False
        or manifest["host_state_changed"] is not False
    ):
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest authority is invalid."
        )
    raw_sections = manifest["sections"]
    if type(raw_sections) is not list or len(raw_sections) != len(
        WINDOWS_HOST_COLLECTOR_PROFILES
    ):
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest section count is invalid."
        )

    completed_observed: list[str] = []
    normalized_sections: list[dict[str, Any]] = []
    for profile, section in zip(
        WINDOWS_HOST_COLLECTOR_PROFILES,
        raw_sections,
        strict=True,
    ):
        if type(section) is not dict or frozenset(section) != _MANIFEST_SECTION_KEYS:
            raise WindowsHostCollectionOutcomeUnknown(
                "Collection manifest section schema is invalid."
            )
        status = section["status"]
        error_code = section["error_code"]
        if (
            section["collector"] != profile.collector
            or status not in {"completed", "failed"}
            or type(error_code) is not str
            or section["row_limit"] != profile.row_limit
            or type(section["row_count"]) is not int
            or not 0 <= section["row_count"] <= profile.row_limit
            or type(section["has_more"]) is not bool
            or (
                section["has_more"]
                and section["row_count"] != profile.row_limit
            )
            or section["source_type"] != profile.source_type
        ):
            raise WindowsHostCollectionOutcomeUnknown(
                "Collection manifest section values are invalid."
            )
        if status == "completed":
            if (
                error_code
                or section["source_command_id"]
                != command_ids[profile.collector]
                or not _bounded_identifier(
                    section["source_command_evidence_id"]
                )
                or not _bounded_identifier(section["command_audit_id"])
                or section["evidence_id"]
                != evidence_ids[profile.collector]
                or section["stored_rel_path"]
                != runtime.rel_to_home(
                    final_dir / profile.filename
                ).as_posix()
                or not _is_sha256(section["sha256"])
                or type(section["size"]) is not int
                or section["size"] <= 0
            ):
                raise WindowsHostCollectionOutcomeUnknown(
                    "Completed collection manifest section is invalid."
                )
            try:
                completed_observed.append(
                    _utc_timestamp(section["observed_at"])
                )
            except WindowsHostCollectionError as exc:
                raise WindowsHostCollectionOutcomeUnknown(
                    "Completed collection timestamp is invalid."
                ) from exc
        else:
            if error_code not in _KNOWN_SECTION_FAILURES:
                raise WindowsHostCollectionOutcomeUnknown(
                    "Failed collection manifest section is invalid."
                )
            command_expected = error_code != "collector_start_failed"
            if (
                section["row_count"] != 0
                or section["has_more"] is not False
                or section["observed_at"] != ""
                or section["evidence_id"] != ""
                or section["stored_rel_path"] != ""
                or section["sha256"] != ""
                or section["size"] != 0
                or (
                    command_expected
                    and (
                        section["source_command_id"]
                        != command_ids[profile.collector]
                        or not _bounded_identifier(
                            section["source_command_evidence_id"]
                        )
                        or not _bounded_identifier(
                            section["command_audit_id"]
                        )
                    )
                )
                or (
                    not command_expected
                    and (
                        section["source_command_id"] != ""
                        or section["source_command_evidence_id"] != ""
                        or section["command_audit_id"] != ""
                    )
                )
            ):
                raise WindowsHostCollectionOutcomeUnknown(
                    "Failed collection manifest authority is invalid."
                )
        normalized_sections.append(section)

    completed_count = sum(
        1 for section in normalized_sections if section["status"] == "completed"
    )
    expected_status = (
        "completed"
        if completed_count == len(WINDOWS_HOST_COLLECTOR_PROFILES)
        else "partial"
        if completed_count
        else "failed"
    )
    expected_limitations = list(_BASE_LIMITATIONS)
    if completed_count != len(WINDOWS_HOST_COLLECTOR_PROFILES):
        expected_limitations.append("partial_collection")
    if any(section["has_more"] for section in normalized_sections):
        expected_limitations.append("row_limit_reached")
    process_ok = normalized_sections[0]["status"] == "completed"
    network_ok = normalized_sections[1]["status"] == "completed"
    if network_ok and not process_ok:
        expected_limitations.append("process_name_join_unavailable")
    sorted_observed = sorted(completed_observed)
    expected_start = sorted_observed[0] if sorted_observed else ""
    expected_end = sorted_observed[-1] if sorted_observed else ""
    try:
        canonical_host_name = (
            _bounded_text(
                manifest["host_name"],
                255,
                required=True,
            )
            if completed_count
            else ""
        )
    except WindowsHostCollectionError as exc:
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest host identity is invalid."
        ) from exc
    if (
        manifest["collection_status"] != expected_status
        or manifest["limitations"] != expected_limitations
        or manifest["observed_start"] != expected_start
        or manifest["observed_end"] != expected_end
        or (completed_count and canonical_host_name != manifest["host_name"])
        or (not completed_count and manifest["host_name"] != "")
    ):
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest Coverage is invalid."
        )


def _result_from_manifest(
    *,
    manifest: dict[str, Any],
    final_artifacts: dict[str, dict[str, Any]],
    audit_id: str,
    adopted: bool,
) -> dict[str, Any]:
    sections = [
        {
            "collector": str(item.get("collector") or ""),
            "status": str(item.get("status") or ""),
            "error_code": str(item.get("error_code") or ""),
            "row_limit": int(item.get("row_limit") or 0),
            "row_count": int(item.get("row_count") or 0),
            "has_more": item.get("has_more") is True,
            "observed_at": str(item.get("observed_at") or ""),
            "evidence_id": str(item.get("evidence_id") or ""),
            "source_type": str(item.get("source_type") or ""),
            "source_command_id": str(item.get("source_command_id") or ""),
            "source_command_evidence_id": str(
                item.get("source_command_evidence_id") or ""
            ),
            "command_audit_id": str(item.get("command_audit_id") or ""),
        }
        for item in manifest.get("sections", [])
        if type(item) is dict
    ]
    evidence_refs = [
        str(item["evidence_id"])
        for item in sections
        if item["evidence_id"]
    ]
    manifest_evidence_id = str(manifest.get("manifest_evidence_id") or "")
    if manifest_evidence_id:
        evidence_refs.append(manifest_evidence_id)
    command_evidence_refs = [
        str(item["source_command_evidence_id"])
        for item in sections
        if item["source_command_evidence_id"]
    ]
    command_audit_refs = [
        str(item["command_audit_id"])
        for item in sections
        if item["command_audit_id"]
    ]
    artifacts = [
        dict(value)
        for _key, value in sorted(final_artifacts.items())
    ]
    return {
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "collection_id": str(manifest.get("collection_id") or ""),
        "host_name": str(manifest.get("host_name") or ""),
        "observed_start": str(manifest.get("observed_start") or ""),
        "observed_end": str(manifest.get("observed_end") or ""),
        "collection_status": str(manifest.get("collection_status") or "failed"),
        "sections": sections,
        "coverage": {
            "requested_collectors": len(WINDOWS_HOST_COLLECTOR_PROFILES),
            "completed_collectors": sum(
                1 for item in sections if item["status"] == "completed"
            ),
            "failed_collectors": sum(
                1 for item in sections if item["status"] == "failed"
            ),
            "row_limit_reached": any(item["has_more"] for item in sections),
            "tcp_only": True,
        },
        "limitations": list(manifest.get("limitations") or []),
        "evidence_refs": _ordered_unique(evidence_refs),
        "command_evidence_refs": _ordered_unique(command_evidence_refs),
        "audit_refs": _ordered_unique([*command_audit_refs, audit_id]),
        "artifacts": artifacts,
        "audit_id": audit_id,
        "adopted": adopted,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _write_process_csv(
    path: Path,
    parsed: ParsedCollectorOutput,
) -> None:
    headers = (
        "hostname",
        "observed_at",
        "pid",
        "ppid",
        "process_name",
        "process_path",
        "user",
        "command_line",
        "signature_status",
        "sha256",
    )
    rows = [
        {
            "hostname": parsed.host_name,
            "observed_at": parsed.observed_at,
            "pid": item["ProcessId"],
            "ppid": item["ParentProcessId"],
            "process_name": item["Name"],
            "process_path": item["ExecutablePath"],
            "user": "",
            "command_line": item["CommandLine"],
            "signature_status": "",
            "sha256": "",
        }
        for item in parsed.rows
    ]
    _write_csv(path, headers, rows)


def _write_network_csv(
    path: Path,
    parsed: ParsedCollectorOutput,
    process_names: dict[int, str],
) -> None:
    headers = (
        "hostname",
        "observed_at",
        "host_ip",
        "local_address",
        "local_port",
        "foreign_address",
        "foreign_port",
        "state",
        "pid",
        "process_name",
        "protocol",
    )
    rows = [
        {
            "hostname": parsed.host_name,
            "observed_at": parsed.observed_at,
            "host_ip": item["LocalAddress"],
            "local_address": item["LocalAddress"],
            "local_port": item["LocalPort"],
            "foreign_address": item["RemoteAddress"],
            "foreign_port": item["RemotePort"],
            "state": item["State"],
            "pid": item["OwningProcess"],
            "process_name": process_names.get(item["OwningProcess"], ""),
            "protocol": "tcp",
        }
        for item in parsed.rows
    ]
    _write_csv(path, headers, rows)


def _write_services_json(
    path: Path,
    parsed: ParsedCollectorOutput,
) -> None:
    payload = [
        {
            **item,
            "HostName": parsed.host_name,
            "ObservedAt": parsed.observed_at,
        }
        for item in parsed.rows
    ]
    _write_json(path, payload)


def _write_csv(
    path: Path,
    headers: tuple[str, ...],
    rows: list[dict[str, Any]],
) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=list(headers),
        extrasaction="raise",
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8", newline="\n")


def _artifact_metadata(
    runtime: RuntimePaths,
    staging_path: Path,
    evidence_id: str,
    source_type: str,
    collection_id: str,
    final_dir: Path,
) -> dict[str, Any]:
    final_path = final_dir / staging_path.name
    return {
        "artifact_type": _artifact_type(staging_path.stem),
        "evidence_id": evidence_id,
        "source_type": source_type,
        "abs_path": str(final_path),
        "rel_path": runtime.rel_to_home(final_path).as_posix(),
        "sha256": _sha256_file(staging_path),
        "size": staging_path.stat().st_size,
        "collection_id": collection_id,
    }


def _rebase_artifacts(
    runtime: RuntimePaths,
    final_dir: Path,
    artifacts: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for key, item in artifacts.items():
        final_path = final_dir / Path(str(item["abs_path"])).name
        if not final_path.is_file():
            raise WindowsHostCollectionOutcomeUnknown(
                "Canonical host Evidence is unavailable after finalization."
            )
        digest = _sha256_file(final_path)
        if digest != item["sha256"] or final_path.stat().st_size != item["size"]:
            raise WindowsHostCollectionOutcomeUnknown(
                "Canonical host Evidence changed after finalization."
            )
        result[key] = {
            **item,
            "artifact_type": _artifact_type(key),
            "abs_path": str(final_path),
            "rel_path": runtime.rel_to_home(final_path).as_posix(),
        }
    return result


def _process_names_by_pid(
    completed: list[CollectorAttempt],
) -> dict[int, str]:
    process_attempt = next(
        (item for item in completed if item.collector == "processes"),
        None,
    )
    if process_attempt is None or process_attempt.parsed is None:
        return {}
    names: dict[int, str] = {}
    ambiguous: set[int] = set()
    for row in process_attempt.parsed.rows:
        pid = int(row["ProcessId"])
        name = str(row["Name"] or "")
        if pid in names and names[pid] != name:
            ambiguous.add(pid)
        else:
            names[pid] = name
    for pid in ambiguous:
        names.pop(pid, None)
    return names


def _collection_limitations(
    attempts: list[CollectorAttempt],
) -> list[str]:
    limitations = list(_BASE_LIMITATIONS)
    if any(item.status != "completed" for item in attempts):
        limitations.append("partial_collection")
    if any(
        item.parsed is not None and item.parsed.has_more
        for item in attempts
    ):
        limitations.append("row_limit_reached")
    process_ok = any(
        item.collector == "processes" and item.status == "completed"
        for item in attempts
    )
    network_ok = any(
        item.collector == "tcp_connections" and item.status == "completed"
        for item in attempts
    )
    if network_ok and not process_ok:
        limitations.append("process_name_join_unavailable")
    return limitations


def _audit_details(
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    collection_id: str,
    collection_status: str,
    attempts: list[CollectorAttempt],
    final_artifacts: dict[str, dict[str, Any]],
    limitations: list[str],
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "run_id": run_id,
        "source_tool_call_id": tool_call_id,
        "tool_name": WINDOWS_HOST_COLLECTION_TOOL_NAME,
        "collection_id": collection_id,
        "collection_status": collection_status,
        "sections": [
            {
                "collector": item.collector,
                "status": item.status,
                "error_code": item.error_code,
                "row_count": (
                    item.parsed.row_count if item.parsed is not None else 0
                ),
                "has_more": (
                    item.parsed.has_more if item.parsed is not None else False
                ),
                "command_id": (
                    item.command.command_id if item.command is not None else ""
                ),
                "command_evidence_id": (
                    item.command.evidence_id if item.command is not None else ""
                ),
                "evidence_id": (
                    final_artifacts[item.collector]["evidence_id"]
                    if item.collector in final_artifacts
                    else ""
                ),
            }
            for item in attempts
        ],
        "evidence_ids": [
            str(item["evidence_id"]) for item in final_artifacts.values()
        ],
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
    }


def _evidence_notes(
    *,
    collection_id: str,
    key: str,
    attempts: list[CollectorAttempt],
    manifest_sha256: str,
) -> str:
    attempt = next(
        (item for item in attempts if item.collector == key),
        None,
    )
    payload = {
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "collection_id": collection_id,
        "section": key,
        "manifest_sha256": manifest_sha256,
        "source_command_id": (
            attempt.command.command_id
            if attempt is not None and attempt.command is not None
            else ""
        ),
        "source_command_evidence_id": (
            attempt.command.evidence_id
            if attempt is not None and attempt.command is not None
            else ""
        ),
        "row_count": (
            attempt.parsed.row_count
            if attempt is not None and attempt.parsed is not None
            else 0
        ),
        "has_more": (
            attempt.parsed.has_more
            if attempt is not None and attempt.parsed is not None
            else False
        ),
        "advisory_only": True,
        "confirmed_fact": False,
    }
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _unknown_snapshot(
    collection_id: str,
    attempts: list[CollectorAttempt],
    evidence_ids: dict[str, str],
    audit_id: str,
) -> dict[str, Any]:
    return {
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "collection_id": collection_id,
        "collection_status": "partial" if attempts else "failed",
        "sections": [
            {
                "collector": item.collector,
                "status": item.status,
                "error_code": item.error_code,
                "source_command_id": (
                    item.command.command_id if item.command is not None else ""
                ),
                "source_command_evidence_id": (
                    item.command.evidence_id if item.command is not None else ""
                ),
                "command_audit_id": (
                    item.command.audit_id if item.command is not None else ""
                ),
            }
            for item in attempts
        ],
        "possible_evidence_ids": list(evidence_ids.values()),
        "possible_audit_id": audit_id,
        "advisory_only": True,
        "confirmed_fact": False,
    }


def _known_failure_snapshot(
    collection_id: str,
    attempts: list[CollectorAttempt],
    evidence_ids: dict[str, str],
    audit_id: str,
) -> dict[str, Any]:
    return {
        **_unknown_snapshot(
            collection_id,
            attempts,
            evidence_ids,
            audit_id,
        ),
        "collection_status": "failed",
        "canonical_evidence_written": False,
        "command_results_preserved": True,
    }


def _evidence_ids(case_date: str, identity: str) -> dict[str, str]:
    prefix = f"EV-{case_date}-WHC-{identity}"
    return {
        "processes": f"{prefix}-PROC",
        "tcp_connections": f"{prefix}-NET",
        "services": f"{prefix}-SVC",
        "manifest": f"{prefix}-MANIFEST",
    }


def _collection_identity(tool_call_id: str) -> str:
    return sha256(tool_call_id.encode("utf-8")).hexdigest()[:20].upper()


def _command_identity_exists(db_path: Path, command_id: str) -> bool:
    with create_session(db_path) as session:
        return session.get(CommandRecord, command_id) is not None


def _validate_existing_evidence_path(
    runtime: RuntimePaths,
    case_id: str,
    path: Path,
    stored_rel_path: str,
    expected_sha256: str,
    expected_size: int,
) -> bool:
    try:
        expected = runtime.abs_from_rel(stored_rel_path)
        canonical = safe_case_managed_path(
            runtime,
            case_id,
            expected.relative_to(safe_case_dir(runtime, case_id)),
        )
    except (OSError, RuntimeError, ValueError):
        return False
    return (
        canonical == path
        and path.is_file()
        and path.stat().st_size == expected_size
        and _sha256_file(path) == expected_sha256
    )


def _artifact_type(key: str) -> str:
    return {
        "processes": "windows_host_processes",
        "tcp_connections": "windows_host_tcp_connections",
        "services": "windows_host_services",
        "manifest": "windows_host_collection_manifest",
    }.get(key, f"windows_host_{key}")


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8", errors="strict"),
            object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest cannot be validated."
        ) from exc
    if type(payload) is not dict:
        raise WindowsHostCollectionOutcomeUnknown(
            "Collection manifest root is invalid."
        )
    return payload


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        ),
        encoding="utf-8",
        newline="\n",
    )


def _remove_owned_staging(
    runtime: RuntimePaths,
    case_id: str,
    staging_dir: Path,
) -> None:
    parent_dir = safe_case_managed_path(
        runtime,
        case_id,
        WINDOWS_HOST_COLLECTION_ROOT,
    )
    expected = safe_case_managed_path(
        runtime,
        case_id,
        WINDOWS_HOST_COLLECTION_ROOT / staging_dir.name,
    )
    if (
        expected != staging_dir
        or not staging_dir.name.startswith(".WHC-")
        or not staging_dir.name.endswith(".staging")
    ):
        raise WindowsHostCollectionOutcomeUnknown(
            "Owned staging path does not match the collection identity."
        )
    try:
        resolved_parent = parent_dir.resolve(strict=True)
        resolved_staging = staging_dir.resolve(strict=True)
        resolved_staging.relative_to(resolved_parent)
    except (OSError, RuntimeError, ValueError) as exc:
        raise WindowsHostCollectionOutcomeUnknown(
            "Owned staging path escaped its collection root."
        ) from exc
    if staging_dir.is_dir():
        shutil.rmtree(staging_dir)


def _strict_int(value: Any, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector integer field is invalid.",
        )
    return value


def _bounded_identifier(value: Any) -> bool:
    return (
        type(value) is str
        and 1 <= len(value) <= 256
        and all(ord(char) >= 32 for char in value)
    )


def _is_sha256(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _bounded_text(
    value: Any,
    maximum: int,
    *,
    required: bool = False,
) -> str:
    if value is None and not required:
        return ""
    if type(value) is not str or len(value) > maximum:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector text field is invalid.",
        )
    if required and not value:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector text field is required.",
        )
    if any(
        ord(char) < 32 and char not in {"\t", "\r", "\n"}
        for char in value
    ):
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector text field contains unsupported control characters.",
        )
    return value


def _canonical_ip(value: Any) -> str:
    text = _bounded_text(value, 64, required=True)
    try:
        parsed = ip_address(text)
    except ValueError as exc:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector IP address is invalid.",
        ) from exc
    return str(parsed)


def _utc_timestamp(value: Any) -> str:
    text = _bounded_text(value, 64, required=True)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector timestamp is invalid.",
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise WindowsHostCollectionError(
            "collector_output_invalid",
            "Collector timestamp must be timezone-aware.",
        )
    return parsed.astimezone(timezone.utc).isoformat()


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ordered_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


__all__ = [
    "WINDOWS_HOST_COLLECTION_ACTION",
    "WINDOWS_HOST_COLLECTION_GENERATED_BY",
    "WindowsHostCollectionError",
    "WindowsHostCollectionOutcomeUnknown",
    "collect_windows_host",
    "parse_windows_host_collector_output",
]
