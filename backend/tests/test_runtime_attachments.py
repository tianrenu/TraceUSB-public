from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER, TurnStarted
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, StagedAttachmentRecord
from app.db.session import create_session
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus, canonical_json
from app.services.agent_mcp_sessions import (
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.case_read import list_audit_events, list_evidence
from app.services.cases import create_case_workspace, safe_case_dir
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.runtime_attachments import (
    RuntimeAttachmentOutcomeUnknown,
    RuntimeAttachmentService,
    RuntimeAttachmentValidationError,
)
from app.services.staged_attachments import stage_attachment


CASE_ID = "CASE-20260723-RUNTIME-ATTACHMENT"
RUNTIME_ID = "runtime-attachment-test"
THREAD_ID = "thread-runtime-attachment"
TURN_ID = "turn-runtime-attachment"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime Attachment", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Exercise Runtime attachment tools")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID, run.run_id, str(uuid4()), owner_observed_pid=4242
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Exercise Runtime attachment tools",
    )
    projector.project(
        TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, store, run, bridge, grant


def _call(bridge, grant, tool_name: str, arguments: dict, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata={
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "runtime-attachment-test",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _stage(runtime: RuntimePaths, content: bytes = b"src_ip,dst_ip\n10.0.0.1,198.51.100.8\n"):
    return stage_attachment(
        runtime,
        CASE_ID,
        r"C:\operator\incoming\firewall.csv",
        BytesIO(content),
    )


def _record(runtime: RuntimePaths, attachment_id: str) -> StagedAttachmentRecord:
    with create_session(safe_case_dir(runtime, CASE_ID) / "case.db") as session:
        record = session.get(StagedAttachmentRecord, attachment_id)
        assert record is not None
        return StagedAttachmentRecord.model_validate(record.model_dump())


def _audit_record(runtime: RuntimePaths, audit_id: str) -> AuditEventRecord:
    with create_session(safe_case_dir(runtime, CASE_ID) / "case.db") as session:
        record = session.get(AuditEventRecord, audit_id)
        assert record is not None
        return AuditEventRecord.model_validate(record.model_dump())


def test_runtime_stage_list_import_replay_and_reuse(tmp_path: Path):
    runtime, _store, run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)

    listed = _call(
        bridge,
        grant,
        "staged_attachment_list",
        {"limit": 20},
        "call-attachment-list",
    )
    assert listed.status is ToolCallStatus.COMPLETED
    assert listed.side_effects.writes_case_db is False
    assert listed.details["attachments"][0]["attachment_id"] == staged.attachment_id
    serialized = str(listed.model_dump(mode="json"))
    assert str(runtime.traceusb_home) not in serialized
    assert "staged_abs_path" not in serialized
    assert "staged_rel_path" not in serialized

    arguments = {
        "attachment_id": staged.attachment_id,
        "source_type": "generic_log",
    }
    imported = _call(
        bridge,
        grant,
        "evidence_import_staged",
        arguments,
        "call-attachment-import",
    )
    replay = _call(
        bridge,
        grant,
        "evidence_import_staged",
        arguments,
        "call-attachment-import",
    )
    reused = _call(
        bridge,
        grant,
        "evidence_import_staged",
        arguments,
        "call-attachment-reuse",
    )

    assert imported == replay
    assert imported.status is ToolCallStatus.COMPLETED
    assert imported.details["confirmed_fact"] is True
    assert imported.details["attachment"]["status"] == "imported"
    assert imported.details["raw_preview"]
    assert imported.evidence_refs == reused.evidence_refs
    assert reused.details["reused"] is True
    assert reused.side_effects.writes_case_db is False
    assert len(list_evidence(runtime, CASE_ID)) == 1
    record = _record(runtime, staged.attachment_id)
    assert record.status == "imported"
    assert record.evidence_id == imported.evidence_refs[0]
    assert record.import_audit_id in imported.audit_refs
    audit = _audit_record(runtime, record.import_audit_id)
    audit_details = json.loads(audit.details_json)
    expected_audit_digest = sha256(
        canonical_json(
            {
                "case_id": CASE_ID,
                "run_id": run.run_id,
                "tool_call_id": imported.details["source_tool_call_id"],
                "action": "evidence_import_staged",
            }
        ).encode("utf-8")
    ).hexdigest()[:24].upper()
    assert audit.audit_id == f"AUD-AGATT-{expected_audit_digest}"
    assert audit_details["tool_name"] == "evidence_import_staged"
    assert "batch_index" not in audit_details

    conflict = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "customer_note",
        },
        "call-attachment-source-conflict",
    )
    assert conflict.status is ToolCallStatus.FAILED
    assert conflict.error_code == "attachment_source_type_conflict"
    assert len(list_evidence(runtime, CASE_ID)) == 1


def test_runtime_import_tamper_marks_invalid_with_audit(tmp_path: Path):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    staged_path = runtime.traceusb_home / staged.staged_rel_path
    staged_path.write_text("tampered\n", encoding="utf-8")

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-tamper",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "attachment_integrity_invalid"
    assert rejected.audit_refs
    assert rejected.side_effects.writes_case_db is True
    assert _record(runtime, staged.attachment_id).status == "invalid"
    assert list_evidence(runtime, CASE_ID) == []
    assert any(
        item["action_type"] == "agent.attachment.invalidated"
        for item in list_audit_events(runtime, CASE_ID)
    )


def test_runtime_batch_and_single_attachment_claim_is_serialized(tmp_path: Path):
    runtime, _store, _run, _bridge, _grant = _setup(tmp_path)
    staged = _stage(runtime)
    service = RuntimeAttachmentService(runtime)
    record = _record(runtime, staged.attachment_id)
    staged_path = runtime.traceusb_home / staged.staged_rel_path

    def claim(call_id: str):
        try:
            service._claim(
                case_id=CASE_ID,
                attachment_id=staged.attachment_id,
                tool_call_id=call_id,
                source_type="generic_log",
                staged_path=staged_path,
            )
            return "claimed"
        except RuntimeAttachmentValidationError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                claim,
                ("call-batch-import-claim", "call-single-import-claim"),
            )
        )

    assert sorted(results) == ["attachment_already_importing", "claimed"]
    claimed = _record(runtime, staged.attachment_id)
    assert claimed.status == "importing"
    assert claimed.claim_tool_call_id in {
        "call-batch-import-claim",
        "call-single-import-claim",
    }
    assert record.status == "staged"


def test_runtime_post_claim_tamper_is_invalid_not_unknown(
    tmp_path: Path, monkeypatch
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    service = bridge._tools._attachment_service
    original_claim = service._claim

    def claim_then_tamper(**kwargs):
        original_claim(**kwargs)
        (runtime.traceusb_home / staged.staged_rel_path).write_text(
            "post-claim tamper\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(service, "_claim", claim_then_tamper)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-post-claim-tamper",
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.error_code == "attachment_integrity_invalid"
    assert outcome.audit_refs
    assert _record(runtime, staged.attachment_id).status == "invalid"
    assert list_evidence(runtime, CASE_ID) == []


def test_runtime_import_cross_case_handle_fails_closed(tmp_path: Path):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    other_case_id = "CASE-20260723-RUNTIME-ATTACHMENT-OTHER"
    create_case_workspace(runtime, other_case_id, "Other", "TraceUSB Lab")
    staged = stage_attachment(
        runtime,
        other_case_id,
        "other.log",
        BytesIO(b"other case\n"),
    )

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-cross-case",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "attachment_not_found"
    assert list_evidence(runtime, CASE_ID) == []


def test_runtime_import_unique_adoption_after_import_exception(
    tmp_path: Path, monkeypatch
):
    from app.services import runtime_attachments

    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    original_import = runtime_attachments.import_evidence_path

    def import_then_fail(*args, **kwargs):
        original_import(*args, **kwargs)
        raise OSError("simulated crash after durable Evidence import")

    monkeypatch.setattr(runtime_attachments, "import_evidence_path", import_then_fail)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-adopt",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert outcome.details["adopted"] is True
    assert len(list_evidence(runtime, CASE_ID)) == 1
    assert _record(runtime, staged.attachment_id).status == "imported"


def test_runtime_import_evidence_gate_failure_marks_attachment_unknown(
    tmp_path: Path, monkeypatch
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    service = bridge._tools._attachment_service

    def fail_gate(*_args, **_kwargs):
        raise RuntimeAttachmentOutcomeUnknown("simulated Evidence Gate failure")

    monkeypatch.setattr(service, "_validated_evidence_refs", fail_gate)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-gate-failure",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert _record(runtime, staged.attachment_id).status == "outcome_unknown"
    assert len(list_evidence(runtime, CASE_ID)) == 1
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED


def test_runtime_import_ambiguous_adoption_becomes_outcome_unknown(
    tmp_path: Path, monkeypatch
):
    from app.services import runtime_attachments

    runtime, store, run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    original_import = runtime_attachments.import_evidence_path

    def import_twice_then_fail(*args, **kwargs):
        original_import(*args, **kwargs)
        original_import(*args, **kwargs)
        raise OSError("simulated ambiguous crash")

    monkeypatch.setattr(runtime_attachments, "import_evidence_path", import_twice_then_fail)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-ambiguous",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert _record(runtime, staged.attachment_id).status == "outcome_unknown"
    assert len(list_evidence(runtime, CASE_ID)) == 2
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[-1].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_runtime_import_audit_mirror_failure_preserves_imported_linkage(
    tmp_path: Path, monkeypatch
):
    from app.services import runtime_attachments

    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated Runtime audit mirror failure")

    monkeypatch.setattr(runtime_attachments, "mirror_existing_audit_event", fail_mirror)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-mirror-failure",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    record = _record(runtime, staged.attachment_id)
    assert record.status == "imported"
    assert record.evidence_id
    assert record.import_audit_id
    assert len(list_evidence(runtime, CASE_ID)) == 1
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED


def test_runtime_attachment_secret_is_rejected_and_list_redacts(
    tmp_path: Path, monkeypatch
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime)
    monkeypatch.setenv("MiniMax_API_KEY", staged.attachment_id)

    listed = _call(
        bridge,
        grant,
        "staged_attachment_list",
        {},
        "call-attachment-secret-list",
    )
    assert staged.attachment_id not in str(listed)

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "generic_log",
        },
        "call-attachment-secret-import",
    )
    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "runtime_secret_input"
    assert staged.attachment_id not in str(rejected)
    assert list_evidence(runtime, CASE_ID) == []


def test_runtime_batch_imports_multiple_items_with_unique_audits_and_replay(
    tmp_path: Path,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"first batch attachment\n")
    second = _stage(runtime, b"second batch attachment\n")
    arguments = {
        "items": [
            {
                "attachment_id": first.attachment_id,
                "source_type": "generic_log",
            },
            {
                "attachment_id": second.attachment_id,
                "source_type": "generic_log",
            },
        ]
    }

    imported = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        arguments,
        "call-attachment-batch-happy",
    )
    replay = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        arguments,
        "call-attachment-batch-happy",
    )

    assert imported == replay
    assert imported.status is ToolCallStatus.COMPLETED
    assert imported.details["batch_status"] == "completed"
    assert imported.details["counts"]["imported"] == 2
    assert [item["status"] for item in imported.details["results"]] == [
        "imported",
        "imported",
    ]
    assert len(imported.evidence_refs) == 2
    assert len(imported.audit_refs) == 2
    assert len(set(imported.audit_refs)) == 2
    assert len(list_evidence(runtime, CASE_ID)) == 2
    audit_details = [
        json.loads(_audit_record(runtime, audit_id).details_json)
        for audit_id in imported.audit_refs
    ]
    assert [item["attachment_id"] for item in audit_details] == [
        first.attachment_id,
        second.attachment_id,
    ]
    assert [item["batch_index"] for item in audit_details] == [0, 1]
    assert {
        item["tool_name"]
        for item in audit_details
    } == {"evidence_import_staged_batch"}
    serialized = str(imported.model_dump(mode="json"))
    assert str(runtime.traceusb_home) not in serialized
    assert "raw_preview" not in serialized


def test_runtime_batch_mixes_reuse_and_new_import_without_repeating_side_effects(
    tmp_path: Path,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"existing batch attachment\n")
    second = _stage(runtime, b"new batch attachment\n")
    first_arguments = {
        "attachment_id": first.attachment_id,
        "source_type": "generic_log",
    }
    first_import = _call(
        bridge,
        grant,
        "evidence_import_staged",
        first_arguments,
        "call-attachment-single-before-batch",
    )
    batch_arguments = {
        "items": [
            first_arguments,
            {
                "attachment_id": second.attachment_id,
                "source_type": "generic_log",
            },
        ]
    }

    mixed = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        batch_arguments,
        "call-attachment-batch-mixed",
    )
    reused = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        batch_arguments,
        "call-attachment-batch-all-reused",
    )

    assert [item["status"] for item in mixed.details["results"]] == [
        "reused",
        "imported",
    ]
    assert mixed.evidence_refs[0] == first_import.evidence_refs[0]
    assert mixed.side_effects.writes_case_db is True
    assert [item["status"] for item in reused.details["results"]] == [
        "reused",
        "reused",
    ]
    assert reused.side_effects.writes_case_db is False
    assert len(list_evidence(runtime, CASE_ID)) == 2


def test_runtime_batch_preflight_failure_does_not_import_other_items(
    tmp_path: Path,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"current case first\n")
    last = _stage(runtime, b"current case last\n")
    other_case_id = "CASE-20260723-RUNTIME-BATCH-OTHER"
    create_case_workspace(runtime, other_case_id, "Other Batch", "TraceUSB Lab")
    foreign = stage_attachment(
        runtime,
        other_case_id,
        "foreign.log",
        BytesIO(b"foreign case attachment\n"),
    )

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": foreign.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-preflight-fail",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "attachment_not_found"
    assert list_evidence(runtime, CASE_ID) == []
    assert _record(runtime, first.attachment_id).status == "staged"
    assert _record(runtime, last.attachment_id).status == "staged"


def test_runtime_batch_integrity_preflight_marks_only_tampered_item_invalid(
    tmp_path: Path,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"batch integrity first\n")
    tampered = _stage(runtime, b"batch integrity tampered\n")
    last = _stage(runtime, b"batch integrity last\n")
    (runtime.traceusb_home / tampered.staged_rel_path).write_text(
        "tampered after staging\n",
        encoding="utf-8",
    )

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": tampered.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-integrity-preflight",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "attachment_integrity_invalid"
    assert len(rejected.audit_refs) == 1
    assert rejected.side_effects.writes_case_db is True
    invalid_audit = _audit_record(runtime, rejected.audit_refs[0])
    assert invalid_audit.action_type == "agent.attachment.invalidated"
    assert invalid_audit.target == tampered.attachment_id
    assert _record(runtime, first.attachment_id).status == "staged"
    assert _record(runtime, tampered.attachment_id).status == "invalid"
    assert _record(runtime, last.attachment_id).status == "staged"
    assert list_evidence(runtime, CASE_ID) == []


def test_runtime_batch_preflight_enforces_total_staged_bytes(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_attachments

    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime, b"bounded batch bytes\n")
    monkeypatch.setattr(runtime_attachments, "MAX_BATCH_TOTAL_BYTES", 1)

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": staged.attachment_id,
                    "source_type": "generic_log",
                }
            ]
        },
        "call-attachment-batch-bytes",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "attachment_batch_bytes_exceeded"
    assert list_evidence(runtime, CASE_ID) == []
    assert _record(runtime, staged.attachment_id).status == "staged"


def test_runtime_batch_rejects_protected_secret_before_preflight(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime, b"batch secret rejection\n")
    monkeypatch.setenv("MiniMax_API_KEY", staged.attachment_id)

    rejected = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": staged.attachment_id,
                    "source_type": "generic_log",
                }
            ]
        },
        "call-attachment-batch-secret",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "runtime_secret_input"
    assert staged.attachment_id not in str(rejected)
    assert _record(runtime, staged.attachment_id).status == "staged"
    assert list_evidence(runtime, CASE_ID) == []


def test_runtime_batch_reports_deterministic_middle_rejection_and_continues(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"batch partial first\n")
    middle = _stage(runtime, b"batch partial middle\n")
    last = _stage(runtime, b"batch partial last\n")
    service = bridge._tools._attachment_service
    original_claim = service._claim

    def reject_middle(**kwargs):
        if kwargs["attachment_id"] == middle.attachment_id:
            raise RuntimeAttachmentValidationError(
                "synthetic_middle_rejection",
                "Synthetic deterministic batch rejection.",
            )
        return original_claim(**kwargs)

    monkeypatch.setattr(service, "_claim", reject_middle)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": middle.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-partial",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert outcome.details["batch_status"] == "partial_failure"
    assert [item["status"] for item in outcome.details["results"]] == [
        "imported",
        "rejected",
        "imported",
    ]
    assert outcome.details["results"][1]["error_code"] == (
        "synthetic_middle_rejection"
    )
    assert len(outcome.evidence_refs) == 2
    assert len(outcome.audit_refs) == 2
    assert len(set(outcome.audit_refs)) == 2
    assert _record(runtime, middle.attachment_id).status == "staged"


def test_runtime_batch_post_claim_tamper_is_per_item_rejection_not_top_level_authority(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"batch post-claim first\n")
    middle = _stage(runtime, b"batch post-claim middle\n")
    last = _stage(runtime, b"batch post-claim last\n")
    service = bridge._tools._attachment_service
    original_claim = service._claim

    def tamper_middle_after_claim(**kwargs):
        original_claim(**kwargs)
        if kwargs["attachment_id"] == middle.attachment_id:
            (runtime.traceusb_home / middle.staged_rel_path).write_text(
                "tampered after durable batch claim\n",
                encoding="utf-8",
            )

    monkeypatch.setattr(service, "_claim", tamper_middle_after_claim)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": middle.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-post-claim-tamper",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert outcome.details["batch_status"] == "partial_failure"
    assert [item["status"] for item in outcome.details["results"]] == [
        "imported",
        "rejected",
        "imported",
    ]
    rejected_item = outcome.details["results"][1]
    assert rejected_item["error_code"] == "attachment_integrity_invalid"
    assert rejected_item["audit_id"]
    assert rejected_item["audit_id"] not in outcome.audit_refs
    assert len(outcome.evidence_refs) == 2
    assert len(outcome.audit_refs) == 2
    assert _audit_record(runtime, rejected_item["audit_id"]).target == middle.attachment_id
    assert _record(runtime, middle.attachment_id).status == "invalid"
    assert len(list_evidence(runtime, CASE_ID)) == 2


def test_runtime_batch_adopts_same_tool_call_importing_state(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_attachments

    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime, b"batch same-call adoption\n")
    service = bridge._tools._attachment_service
    original_preflight = service._preflight_batch

    def seed_importing_state(**kwargs):
        service._claim(
            case_id=CASE_ID,
            attachment_id=staged.attachment_id,
            tool_call_id=kwargs["tool_call_id"],
            source_type="generic_log",
            staged_path=runtime.traceusb_home / staged.staged_rel_path,
        )
        runtime_attachments.import_evidence_path(
            runtime,
            CASE_ID,
            runtime.traceusb_home / staged.staged_rel_path,
            "generic_log",
        )
        return original_preflight(**kwargs)

    monkeypatch.setattr(service, "_preflight_batch", seed_importing_state)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": staged.attachment_id,
                    "source_type": "generic_log",
                }
            ]
        },
        "call-attachment-batch-adopt-importing",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert outcome.details["results"][0]["status"] == "imported"
    assert outcome.details["results"][0]["adopted"] is True
    assert _record(runtime, staged.attachment_id).status == "imported"
    assert len(list_evidence(runtime, CASE_ID)) == 1


def test_runtime_batch_ambiguous_same_tool_call_adoption_is_unknown(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_attachments

    runtime, _store, _run, bridge, grant = _setup(tmp_path)
    staged = _stage(runtime, b"batch ambiguous adoption\n")
    service = bridge._tools._attachment_service
    original_preflight = service._preflight_batch

    def seed_ambiguous_importing_state(**kwargs):
        service._claim(
            case_id=CASE_ID,
            attachment_id=staged.attachment_id,
            tool_call_id=kwargs["tool_call_id"],
            source_type="generic_log",
            staged_path=runtime.traceusb_home / staged.staged_rel_path,
        )
        for _ in range(2):
            runtime_attachments.import_evidence_path(
                runtime,
                CASE_ID,
                runtime.traceusb_home / staged.staged_rel_path,
                "generic_log",
            )
        return original_preflight(**kwargs)

    monkeypatch.setattr(service, "_preflight_batch", seed_ambiguous_importing_state)
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": staged.attachment_id,
                    "source_type": "generic_log",
                }
            ]
        },
        "call-attachment-batch-ambiguous-adoption",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.details["batch_status"] == "partial_unknown"
    assert outcome.details["results"][0]["status"] == "outcome_unknown"
    assert outcome.details["results"][0]["possible_audit_id"]
    assert outcome.evidence_refs == []
    assert outcome.audit_refs == []
    assert _record(runtime, staged.attachment_id).status == "outcome_unknown"
    assert len(list_evidence(runtime, CASE_ID)) == 2
    assert bridge.sessions.snapshot(grant.session_id).state is (
        AgentMcpSessionState.REVOKED
    )


def test_runtime_batch_unknown_stops_remaining_and_excludes_uncertain_refs(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_attachments

    runtime, _store, run, bridge, grant = _setup(tmp_path)
    first = _stage(runtime, b"batch unknown first\n")
    middle = _stage(runtime, b"batch unknown middle\n")
    last = _stage(runtime, b"batch unknown last\n")
    original_mirror = runtime_attachments.mirror_existing_audit_event
    mirror_count = 0

    def fail_second_import_mirror(*args, **kwargs):
        nonlocal mirror_count
        mirror_count += 1
        if mirror_count == 2:
            raise OSError("synthetic middle batch Audit mirror failure")
        return original_mirror(*args, **kwargs)

    monkeypatch.setattr(
        runtime_attachments,
        "mirror_existing_audit_event",
        fail_second_import_mirror,
    )
    outcome = _call(
        bridge,
        grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": middle.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-unknown",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.details["batch_status"] == "partial_unknown"
    assert [item["status"] for item in outcome.details["results"]] == [
        "imported",
        "outcome_unknown",
        "not_started",
    ]
    assert len(outcome.evidence_refs) == 1
    assert len(outcome.audit_refs) == 1
    assert outcome.details["results"][1]["possible_evidence_id"]
    assert outcome.details["results"][1]["possible_audit_id"]
    assert _record(runtime, last.attachment_id).status == "staged"
    assert len(list_evidence(runtime, CASE_ID)) == 2
    assert bridge.sessions.snapshot(grant.session_id).state is (
        AgentMcpSessionState.REVOKED
    )
    replay_grant = bridge.sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = _call(
        bridge,
        replay_grant,
        "evidence_import_staged_batch",
        {
            "items": [
                {
                    "attachment_id": first.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": middle.attachment_id,
                    "source_type": "generic_log",
                },
                {
                    "attachment_id": last.attachment_id,
                    "source_type": "generic_log",
                },
            ]
        },
        "call-attachment-batch-unknown",
    )
    assert replay == outcome
    assert mirror_count == 2
    assert _record(runtime, last.attachment_id).status == "staged"
    assert len(list_evidence(runtime, CASE_ID)) == 2
    assert bridge.sessions.snapshot(replay_grant.session_id).state is (
        AgentMcpSessionState.REVOKED
    )
