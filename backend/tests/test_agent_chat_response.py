from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.application.agent_runtime import (
    AgentMessageCompleted,
    ProtocolError,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    Blocker,
    CreateRuntimeRun,
    RunStatus,
    SideEffects,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.agent_chat_response import (
    AgentChatResponseError,
    _registry_hive_result_projection,
    _yara_x_result_projection,
    map_runtime_agent_chat_response,
)
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.runtime_turn_materials import (
    RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
    RuntimeTurnMaterialContext,
    RuntimeTurnMaterialRef,
)


CASE_ID = "CASE-20260718-RESPONSE"
THREAD_ID = "thread-response"
TURN_ID = "turn-response"


def _setup(
    tmp_path: Path,
    *,
    bootstrap_refs: dict[str, object] | None = None,
):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Response Mapper", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(
            case_id=CASE_ID,
            goal="分析当前案件",
            bootstrap_refs=bootstrap_refs or {},
        )
    )
    lease = store.acquire_runtime_owner(CASE_ID, run.run_id, str(uuid4()))
    projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="分析当前案件",
    )
    projector.project(
        TurnStarted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="inProgress",
        )
    )
    return runtime, store, run, projector


def _complete(
    runtime,
    store,
    run,
    projector,
    *,
    conversation_context_count: int = 3,
):
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-response",
            text="已完成本轮分析。",
            completed_at_ms=2,
        )
    )
    projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )
    return map_runtime_agent_chat_response(
        runtime,
        case_id=CASE_ID,
        run_id=run.run_id,
        conversation_context_count=conversation_context_count,
    )


def test_maps_durable_terminal_run_to_additive_agent_chat_v1(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)

    response = _complete(runtime, store, run, projector)

    assert response["schema_version"] == "traceusb.agent_chat.v1"
    assert response["case_id"] == CASE_ID
    assert response["turn_id"] == f"AGTURN-{run.run_id}"
    assert response["assistant_message"] == "已完成本轮分析。"
    assert response["planner"] == {
        "mode": "codex_runtime",
        "calls_llm": True,
        "tool_budget": 10,
    }
    assert response["runtime_context"] == {
        "run_id": run.run_id,
        "thread_id": THREAD_ID,
        "turn_id": TURN_ID,
        "status": "completed",
    }
    assert response["conversation_context_count"] == 3
    assert response["terminal_artifact"] == response["turn_artifact"]
    assert response["terminal_artifact"]["rel_path"].startswith(
        f"cases/{CASE_ID}/ai/agent/"
    )
    assert Path(response["terminal_artifact"]["abs_path"]).is_file()
    assert response["terminal_artifact"]["sha256"] == (
        store.get_run(CASE_ID, run.run_id).run.terminal_artifact_sha256
    )
    assert response["side_effects"]["calls_llm"] is True
    assert response["advisory"] is True
    assert response["confirmed_fact"] is False


def test_response_mapper_rejects_conversation_context_metadata_conflicts(
    tmp_path: Path,
):
    turn_id = "AGTURN-AGRUN-" + "a" * 32
    runtime, store, run, projector = _setup(
        tmp_path,
        bootstrap_refs={
            "conversation_context_schema_version": (
                "traceusb.runtime_conversation_context.v1"
            ),
            "conversation_context_count": 1,
            "conversation_context_turn_ids": [turn_id],
            "conversation_context_sha256": "b" * 64,
        },
    )

    with pytest.raises(
        AgentChatResponseError,
        match="count conflicts",
    ):
        _complete(
            runtime,
            store,
            run,
            projector,
            conversation_context_count=0,
        )


@pytest.mark.parametrize(
    "bootstrap_refs",
    [
        {
            "conversation_context_schema_version": (
                "traceusb.runtime_conversation_context.v1"
            ),
            "conversation_context_count": 1,
            "conversation_context_turn_ids": [],
            "conversation_context_sha256": "b" * 64,
        },
        {
            "conversation_context_schema_version": (
                "traceusb.runtime_conversation_context.v1"
            ),
            "conversation_context_count": 1,
            "conversation_context_turn_ids": [
                "AGTURN-AGRUN-" + "a" * 32,
            ],
            "conversation_context_sha256": "invalid",
        },
        {
            "conversation_context_count": 1,
            "conversation_context_turn_ids": [
                "AGTURN-AGRUN-" + "a" * 32,
            ],
            "conversation_context_sha256": "b" * 64,
        },
    ],
)
def test_response_mapper_rejects_invalid_conversation_context_metadata(
    tmp_path: Path,
    bootstrap_refs: dict[str, object],
):
    runtime, store, run, projector = _setup(
        tmp_path,
        bootstrap_refs=bootstrap_refs,
    )

    with pytest.raises(
        AgentChatResponseError,
        match="metadata is invalid",
    ):
        _complete(
            runtime,
            store,
            run,
            projector,
            conversation_context_count=1,
        )


def test_response_mapper_projects_durable_current_turn_material_receipt(
    tmp_path: Path,
):
    refs = (
        RuntimeTurnMaterialRef("attachment", "ATT-" + "A" * 32),
        RuntimeTurnMaterialRef("evidence", "EV-20260823-0001"),
    )
    canonical = json.dumps(
        {
            "schema_version": RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
            "refs": [item.as_dict() for item in refs],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    context = RuntimeTurnMaterialContext(
        refs=refs,
        sha256=hashlib.sha256(canonical).hexdigest(),
    )
    runtime, store, run, projector = _setup(
        tmp_path,
        bootstrap_refs=context.bootstrap_refs(),
    )

    response = _complete(runtime, store, run, projector)

    assert response["runtime_context"]["turn_materials"] == {
        "schema_version": RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
        "count": 2,
        "refs": [item.as_dict() for item in refs],
        "sha256": context.sha256,
        "advisory": True,
        "confirmed_fact": False,
    }


def test_maps_durable_tool_call_to_existing_frontend_shape(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response",
        tool_name="case_status_read",
        arguments={},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Case Status loaded.",
            details={"status": "active"},
            blockers=[
                Blocker(
                    code="customer_input_required",
                    reason="需要客户提供 NAT 日志。",
                    required_evidence=["router_nat_log"],
                )
            ],
            side_effects=SideEffects(writes_case_db=True),
        ),
    )

    response = _complete(runtime, store, run, projector)

    assert len(response["plan"]) == 1
    assert response["plan"][0].keys() == {
        "step",
        "tool_name",
        "arguments",
        "status",
    }
    assert len(response["tool_calls"]) == 1
    tool_call = response["tool_calls"][0]
    assert tool_call["tool_name"] == "case_status_read"
    assert tool_call["arguments_summary"] == {}
    assert tool_call["result_summary"] == "Case Status loaded."
    assert tool_call["status"] == "completed"
    assert tool_call["blockers"][0] == {
        "blocker_id": f"BLOCKER-{tool_call['tool_call_id']}-01",
        "source": "runtime_tool",
        "tool_name": "case_status_read",
        "title": "customer_input_required",
        "message": "需要客户提供 NAT 日志。",
        "required_evidence": ["router_nat_log"],
        "advisory": True,
        "confirmed_fact": False,
    }
    assert response["blockers"] == tool_call["blockers"]
    assert response["side_effects"]["writes_case_db"] is True


def test_maps_graph_hypothesis_refs_without_promoting_confirmed_fact(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-graph",
        tool_name="graph_hypothesis_commit",
        arguments={"claim_id": "AGCLAIM-RESPONSE"},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Hypothesis committed as advisory.",
            details={
                "node_id": "AGH-CLAIM-RESPONSE",
                "edge_ids": ["AGH-EDGE-RESPONSE"],
                "advisory": True,
                "confirmed_fact": False,
            },
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
            ),
        ),
    )

    response = _complete(runtime, store, run, projector)

    assert response["tool_calls"][0]["graph_refs"] == {
        "node_id": "AGH-CLAIM-RESPONSE",
        "edge_ids": ["AGH-EDGE-RESPONSE"],
        "classification": "hypothesis",
        "advisory": True,
        "confirmed_fact": False,
    }
    assert response["confirmed_fact"] is False


def test_maps_bounded_pcap_protocol_result_for_console_without_raw_data(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-pcap-protocol",
        tool_name="pcap_protocol_analyze",
        arguments={"evidence_id": "EV-PCAP-PROTOCOL"},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Deep PCAP protocol analysis completed.",
            details={
                "content_type": "pcap_protocol_analysis",
                "schema_version": "traceusb.pcap_protocol_analysis.v1",
                "coverage": {
                    "requested_packet_start": 1,
                    "page_packet_start": 1,
                    "page_packet_end": 20_000,
                    "page_packet_count": 20_000,
                    "page_size": 20_000,
                    "has_more": True,
                    "next_packet_start": 20_001,
                    "capture_eof_observed": False,
                    "scan_boundary_reached": False,
                    "coverage_complete_for_capture": False,
                    "page_boundary_may_limit_reassembly": True,
                },
                "protocol_counts": {"total": 4},
                "flow_summary": {"total": 2},
                "arp_observations": {"total": 1},
                "icmp_summary": {"total": 0},
                "dns_observations": {"total": 3},
                "tls_observations": {"total": 2},
                "http_observations": {"total": 1},
                "hint_matches": {"total": 2},
                "limitations": [
                    "page_boundary_may_limit_reassembly",
                    "zero_observations_do_not_prove_historical_absence",
                ],
                "raw_packet": "must-not-be-projected",
                "raw_stderr": r"C:\customer\capture.pcap",
                "advisory_only": True,
                "confirmed_fact": False,
                "malware_confirmed": False,
                "incident_attribution": False,
            },
            evidence_refs=["EV-PCAP-PROTOCOL"],
            side_effects=SideEffects(executes_command=True),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["pcap_protocol_result"]

    assert projected == {
        "schema_version": "traceusb.pcap_protocol_console_result.v1",
        "status": "completed",
        "error_code": "",
        "coverage": {
            "capture_eof_observed": False,
            "coverage_complete_for_capture": False,
            "has_more": True,
            "next_packet_start": 20_001,
            "page_boundary_may_limit_reassembly": True,
            "page_packet_count": 20_000,
            "page_packet_end": 20_000,
            "page_packet_start": 1,
            "page_size": 20_000,
            "requested_packet_start": 1,
            "scan_boundary_reached": False,
        },
        "page_request": {},
        "observation_counts": {
            "protocols": 4,
            "flows": 2,
            "arp": 1,
            "icmp": 0,
            "dns": 3,
            "tls": 2,
            "http": 1,
            "hint_matches": 2,
        },
        "limitations": [
            "page_boundary_may_limit_reassembly",
            "zero_observations_do_not_prove_historical_absence",
        ],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
    }
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_windows_host_collection_for_console_without_raw_data(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-windows-host",
        tool_name="windows_host_collect",
        arguments={},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Windows Host Collection completed.",
            details={
                "content_type": "windows_host_collection",
                "schema_version": "traceusb.windows_host_collection.v1",
                "collection_id": "WHC-RESPONSE",
                "host_name": "WIN-SYNTHETIC",
                "observed_start": "2026-07-29T04:00:00+00:00",
                "observed_end": "2026-07-29T04:00:02+00:00",
                "collection_status": "partial",
                "sections": [
                    {
                        "collector": "processes",
                        "status": "completed",
                        "error_code": "",
                        "row_limit": 5_000,
                        "row_count": 42,
                        "has_more": False,
                        "evidence_id": "EV-PROCESSES",
                        "source_command_id": "CMD-PROCESSES",
                        "source_command_evidence_id": "EV-CMD-PROCESSES",
                        "raw_command_line": "must-not-be-projected",
                    },
                    {
                        "collector": "tcp_connections",
                        "status": "completed",
                        "error_code": "",
                        "row_limit": 20_000,
                        "row_count": 7,
                        "has_more": False,
                        "evidence_id": "EV-NETWORK",
                        "source_command_id": "CMD-NETWORK",
                        "source_command_evidence_id": "EV-CMD-NETWORK",
                        "absolute_path": r"C:\customer\network.csv",
                    },
                    {
                        "collector": "services",
                        "status": "failed",
                        "error_code": "collector_command_failed",
                        "row_limit": 10_000,
                        "row_count": 0,
                        "has_more": False,
                        "evidence_id": "",
                        "source_command_id": "CMD-SERVICES",
                        "source_command_evidence_id": "EV-CMD-SERVICES",
                        "raw_stderr": "must-not-be-projected",
                    },
                ],
                "coverage": {
                    "requested_collectors": 3,
                    "completed_collectors": 2,
                    "failed_collectors": 1,
                    "row_limit_reached": False,
                    "tcp_only": True,
                },
                "limitations": [
                    "snapshot_only",
                    "partial_collection",
                ],
                "raw_stdout": "must-not-be-projected",
                "advisory_only": True,
                "confirmed_fact": False,
                "host_compromise_confirmed": False,
            },
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
                executes_command=True,
            ),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0][
        "windows_host_collection_result"
    ]

    assert projected["schema_version"] == (
        "traceusb.windows_host_collection_console_result.v1"
    )
    assert projected["status"] == "completed"
    assert projected["collection_status"] == "partial"
    assert projected["host_name"] == "WIN-SYNTHETIC"
    assert projected["coverage"] == {
        "completed_collectors": 2,
        "failed_collectors": 1,
        "requested_collectors": 3,
        "row_limit_reached": False,
        "tcp_only": True,
    }
    assert projected["sections"][0]["row_count"] == 42
    assert projected["sections"][2]["status"] == "failed"
    assert projected["sections"][2]["error_code"] == (
        "collector_command_failed"
    )
    assert projected["confirmed_fact"] is False
    assert projected["host_compromise_confirmed"] is False
    assert projected["raw_command_output_returned"] is False
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_windows_persistence_collection_for_console_without_raw_data(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-windows-persistence",
        tool_name="windows_persistence_collect",
        arguments={},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    collectors = (
        (
            "scheduled_tasks",
            "windows_scheduled_tasks",
            "EV-SCHEDULED-TASKS",
            194,
            "completed",
            "",
        ),
        (
            "startup_commands",
            "windows_startup_commands",
            "EV-STARTUP-COMMANDS",
            10,
            "completed",
            "",
        ),
        (
            "run_keys",
            "windows_run_keys",
            "EV-RUN-KEYS",
            9,
            "completed",
            "",
        ),
        (
            "wmi_persistence",
            "windows_wmi_persistence",
            "",
            0,
            "failed",
            "collector_command_failed",
        ),
    )
    sections = []
    for index, (
        collector,
        source_type,
        evidence_id,
        row_count,
        status,
        error_code,
    ) in enumerate(collectors, start=1):
        sections.append(
            {
                "collector": collector,
                "status": status,
                "error_code": error_code,
                "row_limit": 10_000,
                "row_count": row_count,
                "has_more": collector == "scheduled_tasks",
                "observed_at": "2026-07-29T05:00:00+00:00",
                "evidence_id": evidence_id,
                "source_type": source_type,
                "source_command_id": f"CMD-PERSISTENCE-{index}",
                "source_command_evidence_id": f"EV-CMD-PERSISTENCE-{index}",
                "command_audit_id": f"AUD-CMD-PERSISTENCE-{index}",
                "registry_value": "must-not-be-projected",
                "wmi_script_text": "must-not-be-projected",
                "absolute_path": r"C:\customer\persistence.json",
                "raw_stderr": "must-not-be-projected",
            }
        )
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Windows Persistence Collection partial.",
            details={
                "content_type": "windows_persistence_collection",
                "schema_version": "traceusb.windows_persistence_collection.v1",
                "collection_id": "WPC-RESPONSE",
                "host_name": "WIN-SYNTHETIC",
                "observed_start": "2026-07-29T05:00:00+00:00",
                "observed_end": "2026-07-29T05:00:04+00:00",
                "collection_status": "partial",
                "sections": sections,
                "coverage": {
                    "requested_collectors": 4,
                    "completed_collectors": 3,
                    "failed_collectors": 1,
                    "row_limit_reached": True,
                    "run_keys_loaded_hives_best_effort": True,
                    "wmi_namespace": r"root\subscription",
                },
                "limitations": [
                    "snapshot_only",
                    "partial_collection",
                    "run_keys_loaded_hives_best_effort",
                ],
                "raw_stdout": "must-not-be-projected",
                "advisory_only": True,
                "confirmed_fact": False,
                "host_compromise_confirmed": False,
            },
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
                executes_command=True,
            ),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0][
        "windows_persistence_collection_result"
    ]

    assert projected["schema_version"] == (
        "traceusb.windows_persistence_collection_console_result.v1"
    )
    assert projected["status"] == "completed"
    assert projected["collection_status"] == "partial"
    assert projected["host_name"] == "WIN-SYNTHETIC"
    assert projected["coverage"] == {
        "completed_collectors": 3,
        "failed_collectors": 1,
        "requested_collectors": 4,
        "row_limit_reached": True,
        "run_keys_loaded_hives_best_effort": True,
        "wmi_namespace": r"root\subscription",
    }
    assert projected["sections"][0]["row_count"] == 194
    assert projected["sections"][0]["has_more"] is True
    assert projected["sections"][3]["status"] == "failed"
    assert projected["sections"][3]["error_code"] == (
        "collector_command_failed"
    )
    assert projected["sections"][0]["command_audit_id"] == (
        "AUD-CMD-PERSISTENCE-1"
    )
    assert projected["confirmed_fact"] is False
    assert projected["host_compromise_confirmed"] is False
    assert projected["raw_command_output_returned"] is False
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_windows_authenticode_result_without_raw_or_host_path(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-windows-authenticode",
        tool_name="windows_authenticode_analyze",
        arguments={"evidence_id": "EV-AUTHENTICODE"},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Windows Authenticode analysis completed.",
            evidence_refs=["EV-AUTHENTICODE"],
            details={
                "content_type": "windows_authenticode_analysis",
                "schema_version": (
                    "traceusb.windows_authenticode_analysis.v1"
                ),
                "observed_at": "2026-07-29T06:00:00+00:00",
                "trust": {
                    "status": "valid",
                    "hresult": "0x00000000",
                    "signature_present": True,
                    "signature_integrity_valid": True,
                    "current_host_trust_accepted": True,
                    "raw_wintrust_state": "must-not-be-projected",
                },
                "signer_certificate": {
                    "subject": "CN=TraceUSB Synthetic Publisher",
                    "issuer": "CN=TraceUSB Synthetic Root",
                    "thumbprint_sha1": "1" * 40,
                    "certificate_sha256": "2" * 64,
                    "serial_number": "00ab12",
                    "not_before_utc": "2025-01-01T00:00:00+00:00",
                    "not_after_utc": "2030-01-01T00:00:00+00:00",
                    "signature_algorithm_oid": "1.2.840.113549.1.1.11",
                    "public_key_algorithm_oid": "1.2.840.113549.1.1.1",
                    "enhanced_key_usages": [
                        {
                            "oid": "1.3.6.1.5.5.7.3.3",
                            "name": "Code Signing",
                            "raw_der": "must-not-be-projected",
                        }
                    ],
                    "raw_der": "must-not-be-projected",
                    "private_key": "must-not-be-projected",
                },
                "engine": {
                    "name": "winverifytrust_embedded_offline",
                    "powershell_version": "5.1.22621.4391",
                    "script_sha256": "3" * 64,
                    "job_object_used": True,
                    "invocation": "must-not-be-projected",
                },
                "coverage": {
                    "source_evidence_verified_before": True,
                    "source_evidence_verified_after": True,
                    "embedded_signature_checked": True,
                    "catalog_signature_checked": False,
                    "primary_signature_only": True,
                    "network_retrieval_disabled": True,
                    "revocation_checked": False,
                    "current_host_trust_store_used": True,
                    "sample_executed": False,
                    "external_lookup_performed": False,
                    "absolute_path": r"C:\customer\sample.exe",
                },
                "limitations": [
                    "catalog_signatures_not_checked",
                    "signature_status_is_not_a_malware_verdict",
                ],
                "raw_stdout": "must-not-be-projected",
                "host_path": r"C:\customer\sample.exe",
                "confirmed_fact": False,
                "malware_confirmed": False,
                "host_infection_confirmed": False,
                "incident_attribution": False,
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["windows_authenticode_result"]

    assert projected["schema_version"] == (
        "traceusb.windows_authenticode_console_result.v1"
    )
    assert projected["status"] == "completed"
    assert projected["trust"] == {
        "status": "valid",
        "hresult": "0x00000000",
        "signature_present": True,
        "signature_integrity_valid": True,
        "current_host_trust_accepted": True,
    }
    assert projected["signer_certificate"]["subject"] == (
        "CN=TraceUSB Synthetic Publisher"
    )
    assert projected["signer_certificate"]["enhanced_key_usages"] == [
        {"oid": "1.3.6.1.5.5.7.3.3", "name": "Code Signing"}
    ]
    assert projected["engine"]["job_object_used"] is True
    assert projected["coverage"]["catalog_signature_checked"] is False
    assert projected["coverage"]["network_retrieval_disabled"] is True
    assert projected["coverage"]["revocation_checked"] is False
    assert projected["confirmed_fact"] is False
    assert projected["malware_confirmed"] is False
    assert projected["host_infection_confirmed"] is False
    assert projected["raw_payload_not_returned"] is True
    assert projected["host_path_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_image_ocr_result_without_raw_image_or_host_path(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-image-ocr",
        tool_name="image_ocr_analyze",
        arguments={"evidence_id": "EV-IMAGE"},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    region = {"x": 40.0, "y": 50.0, "width": 500.0, "height": 40.0}
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Image OCR analysis completed.",
            evidence_refs=["EV-IMAGE"],
            details={
                "content_type": "image_ocr_analysis",
                "schema_version": "traceusb.image_ocr_analysis.v1",
                "consumed_evidence_ids": ["EV-IMAGE"],
                "observed_at": "2026-07-30T06:00:00+00:00",
                "engine": {
                    "name": "windows_media_ocr",
                    "powershell_version": "5.1.26100.7462",
                    "script_sha256": "3" * 64,
                    "recognizer_language": "zh-Hans-CN",
                    "available_recognizer_languages": ["zh-Hans-CN"],
                    "max_image_dimension": 10_000,
                    "job_object_used": True,
                    "invocation": "must-not-be-projected",
                },
                "image": {
                    "format": "png",
                    "width": 1200,
                    "height": 360,
                    "pixel_count": 432_000,
                    "absolute_path": r"C:\customer\screen.png",
                },
                "text_chunks": ["IOC 203.0.113.23 c2.example.test"],
                "text_observed": True,
                "text_character_count": 34,
                "returned_text_character_count": 34,
                "text_truncated": False,
                "text_angle_degrees": 0.0,
                "line_count": 1,
                "returned_line_count": 1,
                "lines_truncated": False,
                "word_count": 2,
                "returned_word_count": 2,
                "words_truncated": False,
                "lines": [
                    {
                        "line_index": 0,
                        "text": "IOC 203.0.113.23 c2.example.test",
                        "text_truncated": False,
                        "region": region,
                        "words": [
                            {
                                "word_index": 0,
                                "text": "203.0.113.23",
                                "region": region,
                                "raw_bitmap": "must-not-be-projected",
                            }
                        ],
                        "raw_line": "must-not-be-projected",
                    }
                ],
                "ioc_candidates": [
                    {
                        "candidate_id": "OCR-IOC-0001",
                        "kind": "ipv4",
                        "value": "203.0.113.23",
                        "line_index": 0,
                        "region": region,
                        "ocr_derived": True,
                        "confirmed_fact": False,
                        "raw_match": "must-not-be-projected",
                    }
                ],
                "coverage": {
                    "source_evidence_verified_before": True,
                    "source_evidence_verified_after": True,
                    "image_byte_limit": 32 * 1024 * 1024,
                    "image_dimension_limit": 10_000,
                    "image_pixel_limit": 40_000_000,
                    "text_character_limit": 64_000,
                    "line_limit": 100,
                    "word_limit": 2_000,
                    "line_word_limit": 100,
                    "network_used": False,
                    "language_or_model_downloaded": False,
                    "raw_image_returned": False,
                    "absolute_path": r"C:\customer\screen.png",
                },
                "limitations": [
                    "ocr_text_may_contain_character_and_line_errors",
                    "zero_text_is_not_proof_of_no_visible_text",
                ],
                "raw_image_bytes": "must-not-be-projected",
                "host_path": r"C:\customer\screen.png",
                "confirmed_fact": False,
                "malware_confirmed": False,
                "host_infection_confirmed": False,
                "incident_attribution": False,
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["image_ocr_result"]

    assert projected["schema_version"] == (
        "traceusb.image_ocr_console_result.v1"
    )
    assert projected["status"] == "completed"
    assert projected["evidence_id"] == "EV-IMAGE"
    assert projected["engine"]["recognizer_language"] == "zh-Hans-CN"
    assert projected["image"] == {
        "format": "png",
        "width": 1200,
        "height": 360,
        "pixel_count": 432_000,
    }
    assert projected["text_chunks"] == [
        "IOC 203.0.113.23 c2.example.test"
    ]
    assert projected["lines"][0]["region"] == region
    assert projected["lines"][0]["words"][0]["text"] == "203.0.113.23"
    assert projected["ioc_candidates"][0]["ocr_derived"] is True
    assert projected["coverage"]["network_used"] is False
    assert projected["confirmed_fact"] is False
    assert projected["raw_image_not_returned"] is True
    assert projected["host_path_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_registry_hive_result_with_dirty_and_missing_semantics(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-registry-hive",
        tool_name="registry_hive_analyze",
        arguments={
            "evidence_id": "EV-REGISTRY",
            "key_paths": [
                "@ROOT",
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                r"Software\Missing",
            ],
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Registry Hive analysis completed.",
            evidence_refs=["EV-REGISTRY"],
            details={
                "content_type": "registry_hive_analysis",
                "schema_version": "traceusb.registry_hive_analysis.v1",
                "requested_evidence_ids": ["EV-REGISTRY"],
                "consumed_evidence_ids": ["EV-REGISTRY"],
                "requested_key_paths": [
                    "@ROOT",
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    r"Software\Missing",
                ],
                "observed_at": "2026-07-30T06:00:00+00:00",
                "engine": {
                    "name": "python-registry",
                    "commit": "e649a288b8c62e341eee4a6b95a1337a41c1c163",
                    "pack_manifest_sha256": "1" * 64,
                    "pack_lock_sha256": "2" * 64,
                    "helper_sha256": "3" * 64,
                    "request_sha256": "4" * 64,
                    "job_object_used": True,
                    "peak_private_commit_bytes": 12_345_678,
                    "invocation": "must-not-be-projected",
                },
                "hive": {
                    "hive_type": "ntuser.dat",
                    "format_major": 1,
                    "format_minor": 5,
                    "primary_file": True,
                    "sequence1": 9,
                    "sequence2": 8,
                    "sequence_numbers_match": False,
                    "checksum_valid": True,
                    "recovery_required_header": True,
                    "recovery_required_data": False,
                    "base_hive_may_be_stale_or_inconsistent": True,
                    "transaction_logs_applied": False,
                    "modification_time_utc": "2026-07-30T05:59:59+00:00",
                    "absolute_path": r"C:\customer\NTUSER.DAT",
                },
                "keys": [
                    {
                        "requested_path": (
                            r"Software\Microsoft\Windows\CurrentVersion\Run"
                        ),
                        "found": True,
                        "last_write_time_utc": "2026-07-30T05:55:00+00:00",
                        "total_subkey_count": 1,
                        "returned_subkey_count": 1,
                        "subkeys_truncated": False,
                        "direct_subkeys": ["Synthetic"],
                        "total_value_count": 2,
                        "returned_value_count": 2,
                        "values_truncated": False,
                        "values": [
                            {
                                "name": "Updater",
                                "type_code": 1,
                                "type_name": "RegSZ",
                                "kind": "string",
                                "data": "https://c2.example.test/update",
                                "data_length": 30,
                                "truncated": False,
                                "raw_bytes": "must-not-be-projected",
                            },
                            {
                                "name": "Opaque",
                                "type_code": 3,
                                "type_name": "RegBin",
                                "kind": "binary",
                                "data": "must-not-be-projected",
                                "data_length": 512,
                                "data_sha256": "5" * 64,
                                "truncated": False,
                            },
                        ],
                    },
                    {
                        "requested_path": r"Software\Missing",
                        "found": False,
                        "direct_subkeys": [],
                        "values": [],
                    },
                ],
                "ioc_candidates": [
                    {
                        "candidate_id": "REG-IOC-0001",
                        "kind": "url",
                        "value": "https://c2.example.test/update",
                        "key_path": (
                            r"Software\Microsoft\Windows\CurrentVersion\Run"
                        ),
                        "value_name": "Updater",
                        "registry_string_derived": True,
                        "confirmed_fact": False,
                        "raw_match": "must-not-be-projected",
                    }
                ],
                "coverage": {
                    "requested_key_count": 3,
                    "found_key_count": 2,
                    "key_limit": 8,
                    "direct_subkey_limit_per_key": 64,
                    "value_limit_per_key": 64,
                    "total_value_limit": 256,
                    "ioc_candidate_limit": 100,
                    "source_evidence_verified_before": True,
                    "source_evidence_verified_after": True,
                    "tool_pack_verified_before": True,
                    "tool_pack_verified_after": True,
                    "helper_verified_before": True,
                    "helper_verified_after": True,
                    "request_verified_before": True,
                    "request_verified_after": True,
                    "transaction_logs_applied": False,
                    "base_hive_may_be_stale_or_inconsistent": True,
                    "network_used": False,
                    "raw_hive_returned": False,
                    "absolute_path": r"C:\customer\NTUSER.DAT",
                },
                "limitations": [
                    "transaction_logs_not_applied",
                    "missing_key_is_not_absence_proof",
                ],
                "captured_stdout_bytes": 8_192,
                "captured_stderr_bytes": 0,
                "peak_private_commit_bytes": 12_345_678,
                "raw_hive": "must-not-be-projected",
                "host_path": r"C:\customer\NTUSER.DAT",
                "confirmed_fact": False,
                "malware_confirmed": False,
                "host_infection_confirmed": False,
                "persistence_confirmed": False,
                "incident_attribution": False,
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["registry_hive_result"]

    assert projected["schema_version"] == (
        "traceusb.registry_hive_console_result.v1"
    )
    assert projected["status"] == "completed"
    assert projected["evidence_id"] == "EV-REGISTRY"
    assert projected["engine"]["job_object_used"] is True
    assert projected["hive"]["recovery_required_header"] is True
    assert projected["hive"]["base_hive_may_be_stale_or_inconsistent"] is True
    assert projected["hive"]["transaction_logs_applied"] is False
    assert projected["keys"][0]["found"] is True
    assert projected["keys"][0]["values"][0]["kind"] == "string"
    assert projected["keys"][0]["values"][1]["data"] is None
    assert projected["keys"][0]["values"][1]["data_sha256"] == "5" * 64
    assert projected["keys"][1]["found"] is False
    assert projected["ioc_candidates"][0]["registry_string_derived"] is True
    assert projected["coverage"]["source_evidence_verified_after"] is True
    assert projected["confirmed_fact"] is False
    assert projected["persistence_confirmed"] is False
    assert projected["missing_key_is_not_absence_proof"] is True
    assert projected["raw_hive_not_returned"] is True
    assert projected["host_path_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


@pytest.mark.parametrize(
    ("tool_status", "error_code"),
    [
        (ToolCallStatus.BLOCKED, "registry_tool_pack_unavailable"),
        (ToolCallStatus.FAILED, "registry_tool_pack_integrity_failed"),
    ],
)
def test_maps_registry_hive_blocked_and_failed_without_partial_observations(
    tmp_path: Path,
    tool_status: ToolCallStatus,
    error_code: str,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id=f"call-response-registry-hive-{tool_status.value}",
        tool_name="registry_hive_analyze",
        arguments={
            "evidence_id": "EV-REGISTRY",
            "key_paths": ["@ROOT"],
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=tool_status,
            summary="Registry Hive analysis returned no partial result.",
            evidence_refs=["EV-REGISTRY"],
            error_code=error_code,
            details={
                "content_type": "registry_hive_analysis_rejected",
                "schema_version": "traceusb.registry_hive_analysis.v1",
                "requested_evidence_ids": ["EV-REGISTRY"],
                "consumed_evidence_ids": [],
                "requested_key_paths": ["@ROOT"],
                "error_code": error_code,
                "engine_commit": (
                    "e649a288b8c62e341eee4a6b95a1337a41c1c163"
                ),
                "helper_sha256": "3" * 64,
                "captured_stdout_bytes": 0,
                "captured_stderr_bytes": 0,
                "peak_private_commit_bytes": 0,
                "gate_warnings": [],
                "partial_result_returned": False,
                "confirmed_fact": False,
                "persistence_confirmed": False,
                "raw_hive": "must-not-be-projected",
                "host_path": r"C:\customer\NTUSER.DAT",
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )

    if tool_status is ToolCallStatus.BLOCKED:
        aggregate = store.get_run(CASE_ID, run.run_id)
        durable_outcome = store.get_runtime_outcome(
            CASE_ID,
            aggregate.tool_calls[0].tool_call_id,
        )
        assert durable_outcome is not None
        projected = _registry_hive_result_projection(
            aggregate.tool_calls[0],
            durable_outcome,
        )
        assert projected is not None
    else:
        response = _complete(runtime, store, run, projector)
        projected = response["tool_calls"][0]["registry_hive_result"]

    assert projected["status"] == tool_status.value
    assert projected["error_code"] == error_code
    assert projected["keys"] == []
    assert projected["ioc_candidates"] == []
    assert projected["partial_result_returned"] is False
    assert projected["confirmed_fact"] is False
    assert projected["raw_hive_not_returned"] is True
    assert projected["host_path_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_yara_x_result_without_raw_sample_rule_or_host_path(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-yara-x",
        tool_name="yara_x_scan",
        arguments={
            "sample_evidence_id": "EV-SAMPLE",
            "ruleset_evidence_id": "EV-RULESET",
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="YARA-X scan completed.",
            evidence_refs=["EV-SAMPLE", "EV-RULESET"],
            details={
                "content_type": "yara_x_scan",
                "schema_version": "traceusb.yara_x_scan.v1",
                "requested_evidence_ids": ["EV-SAMPLE", "EV-RULESET"],
                "consumed_evidence_ids": ["EV-SAMPLE", "EV-RULESET"],
                "sample": {
                    "evidence_id": "EV-SAMPLE",
                    "size": 4096,
                    "sha256": "1" * 64,
                    "host_path": r"C:\customer\sample.exe",
                    "raw_sample": "must-not-be-projected",
                },
                "ruleset": {
                    "evidence_id": "EV-RULESET",
                    "pack_size": 2048,
                    "pack_sha256": "2" * 64,
                    "name": "Synthetic Rules",
                    "version": "2026.07",
                    "namespace": "traceusb_rules",
                    "source": {
                        "kind": "git_repository",
                        "uri": "https://example.invalid/rules",
                        "revision": "abc123",
                        "provenance_status": (
                            "operator_declared_not_cryptographically_verified"
                        ),
                        "local_path": r"C:\customer\rules",
                    },
                    "license": {
                        "expression": "Apache-2.0",
                        "review_status": (
                            "operator_declared_not_legally_verified"
                        ),
                        "sha256": "3" * 64,
                        "redistribution_in_traceusb": False,
                        "raw_license": "must-not-be-projected",
                    },
                    "compile_policy": {
                        "includes_allowed": False,
                        "external_variables_allowed": False,
                        "module_data_allowed": False,
                        "imported_modules": ["pe"],
                    },
                    "rule_file_count": 1,
                    "total_rule_bytes": 512,
                    "payload_files_manifest_sha256": "4" * 64,
                    "rules": [{"source": "must-not-be-projected"}],
                },
                "engine": {
                    "name": "yara-x",
                    "version": "1.19.0",
                    "tag": "v1.19.0",
                    "source_commit": (
                        "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
                    ),
                    "pack_manifest_sha256": "5" * 64,
                    "binary_path": r"C:\customer\yr.exe",
                    "command_line": "must-not-be-projected",
                },
                "matching_rule_count": 1,
                "matches": [
                    {
                        "identifier": "Synthetic_C2_Marker",
                        "namespace": "traceusb_rules",
                        "tags": ["synthetic", "network"],
                        "meta": [
                            {
                                "key": "reference",
                                "value": (
                                    "https://example.invalid/very/long/reference"
                                ),
                            },
                            {
                                "key": "description",
                                "value": "Synthetic marker only",
                            },
                        ],
                        "strings": [
                            {
                                "identifier": "$marker",
                                "offset": 128,
                                "match_length": 24,
                                "matched_bytes_returned": False,
                                "matched_bytes": "must-not-be-projected",
                            }
                        ],
                        "raw_rule": "must-not-be-projected",
                    }
                ],
                "coverage": {
                    "sample_bytes": 4096,
                    "sample_sha256": "1" * 64,
                    "ruleset_pack_sha256": "2" * 64,
                    "rule_source_file_count": 1,
                    "rule_source_total_bytes": 512,
                    "imported_modules": ["pe"],
                    "include_allowed": False,
                    "external_variables_used": False,
                    "module_data_used": False,
                    "namespace": "traceusb_rules",
                    "max_matches_per_pattern": 8,
                    "matching_rule_limit": 256,
                    "string_occurrence_limit": 1024,
                    "match_bytes_returned": False,
                    "sample_scan_complete": True,
                    "result_truncated": False,
                    "job_object_used": True,
                    "host_path": r"C:\customer\sample.exe",
                },
                "limitations": [
                    "rule_match_is_not_malware_or_infection_verdict",
                    "no_match_is_not_safety_or_historical_absence_proof",
                ],
                "raw_sample": "must-not-be-projected",
                "raw_rules": "must-not-be-projected",
                "host_path": r"C:\customer\sample.exe",
                "confirmed_fact": False,
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["yara_x_result"]

    assert projected["schema_version"] == "traceusb.yara_x_console_result.v1"
    assert projected["status"] == "completed"
    assert projected["sample_evidence_id"] == "EV-SAMPLE"
    assert projected["ruleset_evidence_id"] == "EV-RULESET"
    assert projected["sample"]["sha256"] == "1" * 64
    assert projected["ruleset"]["source"]["kind"] == "git_repository"
    assert projected["ruleset"]["license"]["expression"] == "Apache-2.0"
    assert projected["engine"]["binary_authenticode_signed"] is False
    assert projected["matching_rule_count"] == 1
    assert projected["matches"][0]["identifier"] == "Synthetic_C2_Marker"
    assert projected["matches"][0]["strings"][0] == {
        "identifier": "$marker",
        "offset": 128,
        "match_length": 24,
        "matched_bytes_returned": False,
    }
    assert projected["coverage"]["sample_scan_complete"] is True
    assert projected["coverage"]["job_object_used"] is True
    assert projected["confirmed_fact"] is False
    assert projected["malware_confirmed"] is False
    assert projected["raw_sample_not_returned"] is True
    assert projected["raw_rules_not_returned"] is True
    assert projected["matched_bytes_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


@pytest.mark.parametrize(
    ("tool_status", "error_code"),
    [
        (ToolCallStatus.BLOCKED, "yara_x_tool_pack_unavailable"),
        (ToolCallStatus.FAILED, "yara_ruleset_pack_invalid"),
        (ToolCallStatus.FAILED, "yara_x_scan_failed"),
        (ToolCallStatus.TIMED_OUT, "yara_x_timed_out"),
        (ToolCallStatus.FAILED, "yara_x_memory_limit_exceeded"),
        (ToolCallStatus.FAILED, "yara_x_output_limit_exceeded"),
    ],
)
def test_maps_yara_x_failures_without_partial_matches(
    tmp_path: Path,
    tool_status: ToolCallStatus,
    error_code: str,
):
    runtime, store, _run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id=f"call-response-yara-x-{error_code}",
        tool_name="yara_x_scan",
        arguments={
            "sample_evidence_id": "EV-SAMPLE",
            "ruleset_evidence_id": "EV-RULESET",
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=tool_status,
            summary="YARA-X scan returned no partial observation.",
            evidence_refs=["EV-SAMPLE", "EV-RULESET"],
            error_code=error_code,
            details={
                "content_type": "yara_x_scan_rejected",
                "schema_version": "traceusb.yara_x_scan.v1",
                "requested_evidence_ids": ["EV-SAMPLE", "EV-RULESET"],
                "consumed_evidence_ids": [],
                "error_code": error_code,
                "pack_manifest_sha256": "5" * 64,
                "ruleset_pack_sha256": "2" * 64,
                "captured_stdout_bytes": 8192,
                "captured_stderr_bytes": 256,
                "peak_private_commit_bytes": 4096,
                "partial_results_discarded": True,
                "partial_result_returned": False,
                "matches": [
                    {
                        "identifier": "must-not-be-projected",
                        "namespace": "traceusb_rules",
                    }
                ],
                "raw_stderr": r"C:\customer\rules\compile failed",
                "confirmed_fact": False,
            },
            side_effects=SideEffects(executes_command=True),
        ),
    )
    aggregate = store.get_run(CASE_ID, claim.run_id)
    durable_outcome = store.get_runtime_outcome(
        CASE_ID,
        aggregate.tool_calls[0].tool_call_id,
    )
    assert durable_outcome is not None
    projected = _yara_x_result_projection(
        aggregate.tool_calls[0],
        durable_outcome,
    )
    assert projected is not None

    assert projected["status"] == tool_status.value
    assert projected["error_code"] == error_code
    assert projected["matches"] == []
    assert projected["matching_rule_count"] == 0
    assert projected["partial_results_discarded"] is True
    assert projected["partial_result_returned"] is False
    assert projected["confirmed_fact"] is False
    assert projected["matched_bytes_not_returned"] is True
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_safe_archive_inventory_for_console_without_member_bytes(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-safe-archive",
        tool_name="safe_archive_inventory",
        arguments={"evidence_id": "EV-ARCHIVE"},
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Safe archive inventory completed.",
            evidence_refs=["EV-ARCHIVE"],
            details={
                "content_type": "safe_archive_inventory",
                "schema_version": "traceusb.safe_archive_inventory.v2",
                "consumed_evidence_ids": ["EV-ARCHIVE"],
                "archive": {
                    "format": "zip",
                    "member_count": 3,
                    "file_count": 2,
                    "directory_count": 1,
                    "link_member_count": 0,
                    "encrypted_member_count": 1,
                    "nested_archive_candidate_count": 1,
                    "unsafe_path_member_count": 1,
                    "unsupported_compression_member_count": 0,
                    "prefix_bytes": 0,
                    "local_header_consistent_member_count": 1,
                    "local_header_inconsistent_member_count": 1,
                    "member_extent_overlap_count": 0,
                    "data_descriptor_member_count": 0,
                    "total_compressed_bytes": 120,
                    "total_uncompressed_bytes": 300,
                    "max_compression_ratio": 2.5,
                    "collision_group_counts": {
                        "exact_duplicate": 0,
                        "casefold": 1,
                        "unicode_nfc": 0,
                    },
                    "absolute_path": r"C:\customer\bundle.zip",
                },
                "members": [
                    {
                        "index": 1,
                        "normalized_path": "logs/firewall.csv",
                        "entry_kind": "file",
                        "compressed_size": 100,
                        "uncompressed_size": 240,
                        "compression_ratio": 2.4,
                        "compression_ratio_unbounded": False,
                        "compression_method": {
                            "code": 8,
                            "name": "deflate",
                            "supported_by_v1": True,
                        },
                        "crc32": "deadbeef",
                        "encrypted": False,
                        "nested_archive_candidate": False,
                        "path_issues": [],
                        "exact_duplicate": False,
                        "casefold_collision": True,
                        "unicode_nfc_collision": False,
                        "local_header": {
                            "status": "consistent",
                            "issues": [],
                            "uses_data_descriptor": False,
                            "header_offset": 0,
                            "raw_local_bytes": "must-not-be-projected",
                        },
                        "raw_member_bytes": "must-not-be-projected",
                    },
                    {
                        "index": 2,
                        "normalized_path": "../nested/sample.zip",
                        "entry_kind": "file",
                        "compressed_size": 20,
                        "uncompressed_size": 60,
                        "compression_ratio": 3.0,
                        "compression_ratio_unbounded": False,
                        "compression_method": {
                            "code": 8,
                            "name": "deflate",
                            "supported_by_v1": True,
                        },
                        "crc32": "00000000",
                        "encrypted": True,
                        "nested_archive_candidate": True,
                        "path_issues": ["parent_segment"],
                        "exact_duplicate": False,
                        "casefold_collision": False,
                        "unicode_nfc_collision": False,
                        "local_header": {
                            "status": "inconsistent",
                            "issues": [
                                "local_filename_mismatch",
                                "unknown-untrusted-issue",
                            ],
                            "uses_data_descriptor": False,
                        },
                    },
                ],
                "coverage": {
                    "central_directory_complete": True,
                    "members_total": 3,
                    "members_returned": 2,
                    "members_truncated": True,
                    "collision_groups_total": 1,
                    "collision_groups_returned": 1,
                    "collision_groups_truncated": False,
                    "declared_expansion_threshold_exceeded": False,
                    "local_headers_scanned": 3,
                    "local_headers_complete": True,
                    "local_headers_consistent": False,
                    "local_headers_validated": True,
                    "local_header_name_bytes_read": 42,
                    "local_header_bytes_read": 132,
                    "local_extra_bytes_skipped": 0,
                    "local_header_read_limit_bytes": 2_397_152,
                    "member_content_read": False,
                    "crc_verified": False,
                    "nested_members_opened": False,
                },
                "extraction_policy": {
                    "blocked": True,
                    "reason_codes": [
                        "encrypted_member",
                        "member_path_collision",
                        "unsafe_member_path",
                        "local_header_inconsistency",
                    ],
                    "safe_to_extract_confirmed": False,
                },
                "limitations": [
                    "archive_structure_metadata_only",
                    "member_content_not_read",
                ],
                "member_content_read": False,
                "members_extracted": False,
                "confirmed_fact": False,
                "malware_confirmed": False,
                "incident_attribution": False,
                "archive_comment": "must-not-be-projected",
            },
            side_effects=SideEffects(),
        ),
    )

    response = _complete(runtime, store, run, projector)
    projected = response["tool_calls"][0]["safe_archive_inventory_result"]

    assert projected["schema_version"] == (
        "traceusb.safe_archive_inventory_console_result.v2"
    )
    assert projected["status"] == "completed"
    assert projected["evidence_id"] == "EV-ARCHIVE"
    assert projected["archive"]["member_count"] == 3
    assert projected["archive"]["collision_group_counts"]["casefold"] == 1
    assert projected["archive"]["local_header_inconsistent_member_count"] == 1
    assert projected["coverage"]["members_truncated"] is True
    assert projected["coverage"]["local_headers_consistent"] is False
    assert projected["extraction_policy"]["blocked"] is True
    assert projected["members"][1]["path_issues"] == ["parent_segment"]
    assert projected["members"][1]["nested_archive_candidate"] is True
    assert projected["members"][0]["local_header"] == {
        "status": "consistent",
        "issues": [],
        "uses_data_descriptor": False,
    }
    assert projected["members"][1]["local_header"]["issues"] == [
        "local_filename_mismatch"
    ]
    assert projected["member_content_read"] is False
    assert projected["members_extracted"] is False
    assert projected["confirmed_fact"] is False
    serialized = json.dumps(projected)
    assert "must-not-be-projected" not in serialized
    assert "customer" not in serialized


def test_maps_bounded_operator_confirmation_request_for_console_card(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-confirmation",
        tool_name="confirmation_request",
        arguments={
            "question": "是否继续核查？",
            "context": "需要operator确认调查方向。",
            "requested_action": "读取下一组Evidence。",
            "evidence_ids": [],
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    confirmation_id = "CONF-0123456789ABCDEF01234567"
    request_audit_id = "AUD-CONF-REQ-0123456789ABCDEF01234567"
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Operator confirmation is pending.",
            details={
                "content_type": "operator_confirmation_request",
                "confirmation": {
                    "schema_version": "traceusb.runtime_confirmation.v1",
                    "confirmation_id": confirmation_id,
                    "status": "pending",
                    "question": "是否继续核查？",
                    "context": "需要operator确认调查方向。",
                    "requested_action": "读取下一组Evidence。",
                    "evidence_ids": [],
                    "source_run_id": run.run_id,
                    "source_tool_call_id": claim.tool_call_id,
                    "request_audit_id": request_audit_id,
                    "advisory_only": True,
                    "confirmed_fact": False,
                    "workflow_state_not_confirmed_fact": True,
                },
            },
            audit_refs=[request_audit_id],
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
            ),
        ),
    )

    response = _complete(runtime, store, run, projector)

    confirmation = response["tool_calls"][0]["confirmation_request"]
    assert confirmation["confirmation_id"] == confirmation_id
    assert confirmation["status"] == "pending"
    assert confirmation["source_run_id"] == run.run_id
    assert confirmation["source_tool_call_id"] == claim.tool_call_id
    assert confirmation["confirmed_fact"] is False
    assert response["confirmed_fact"] is False


def test_does_not_map_confirmation_request_when_authority_refs_are_not_exact(
    tmp_path: Path,
):
    runtime, store, run, projector = _setup(tmp_path)
    claim = projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id="call-response-confirmation-inexact",
        tool_name="confirmation_request",
        arguments={
            "question": "是否继续核查？",
            "context": "需要operator确认调查方向。",
            "requested_action": "读取下一组Evidence。",
            "evidence_ids": [],
        },
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    confirmation_id = "CONF-0123456789ABCDEF01234567"
    request_audit_id = "AUD-CONF-REQ-0123456789ABCDEF01234567"
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Operator confirmation is pending.",
            details={
                "content_type": "operator_confirmation_request",
                "confirmation": {
                    "schema_version": "traceusb.runtime_confirmation.v1",
                    "confirmation_id": confirmation_id,
                    "status": "pending",
                    "question": "是否继续核查？",
                    "context": "需要operator确认调查方向。",
                    "requested_action": "读取下一组Evidence。",
                    "evidence_ids": [],
                    "source_run_id": run.run_id,
                    "source_tool_call_id": claim.tool_call_id,
                    "request_audit_id": request_audit_id,
                    "advisory_only": True,
                    "confirmed_fact": False,
                    "workflow_state_not_confirmed_fact": True,
                },
            },
            audit_refs=[request_audit_id, "AUD-UNEXPECTED"],
        ),
    )

    response = _complete(runtime, store, run, projector)

    assert "confirmation_request" not in response["tool_calls"][0]


def test_maps_interrupted_run_without_fabricating_terminal_artifact(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)
    projector.project(
        ProtocolError(
            code="runtime_protocol_failure",
            detail="bounded failure",
            fatal=True,
        )
    )

    response = map_runtime_agent_chat_response(
        runtime,
        case_id=CASE_ID,
        run_id=run.run_id,
    )

    assert response["runtime_context"]["status"] == "interrupted"
    assert response["assistant_message"] == "Runtime Turn 未完成：Runtime protocol boundary failed."
    assert "terminal_artifact" not in response
    assert "turn_artifact" not in response
    assert response["blockers"][0]["title"] == "runtime_protocol_failure"
    assert response["failure_guidance"]["schema_version"] == (
        "traceusb.agent_run_failure_guidance.v1"
    )
    assert response["failure_guidance"]["automatic_retry"] is False
    assert response["failure_guidance"]["raw_error_detail_exposed"] is False
    assert response["failure_guidance"]["raw_error_detail_included"] is False
    assert response["confirmed_fact"] is False


def test_mapper_rejects_nonterminal_run(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)

    with pytest.raises(AgentChatResponseError, match="terminal or interrupted"):
        map_runtime_agent_chat_response(
            runtime,
            case_id=CASE_ID,
            run_id=run.run_id,
        )


def test_mapper_rejects_finalized_run_without_terminal_artifact(
    tmp_path: Path,
    monkeypatch,
):
    runtime, store, run, projector = _setup(tmp_path)
    aggregate = store.get_run(CASE_ID, run.run_id)
    incomplete = aggregate.model_copy(
        update={
            "run": aggregate.run.model_copy(update={"status": RunStatus.COMPLETED})
        }
    )
    monkeypatch.setattr(
        SQLiteRuntimeProjectionStore,
        "get_run",
        lambda self, case_id, run_id: incomplete,
    )

    with pytest.raises(AgentChatResponseError, match="missing its terminal artifact"):
        map_runtime_agent_chat_response(
            runtime,
            case_id=CASE_ID,
            run_id=run.run_id,
        )


def test_mapper_rejects_tampered_terminal_artifact(tmp_path: Path):
    runtime, store, run, projector = _setup(tmp_path)
    response = _complete(runtime, store, run, projector)
    artifact = Path(response["terminal_artifact"]["abs_path"])
    artifact.write_text("{}", encoding="utf-8")

    with pytest.raises(AgentChatResponseError, match="integrity"):
        map_runtime_agent_chat_response(
            runtime,
            case_id=CASE_ID,
            run_id=run.run_id,
        )


def test_mapper_does_not_emit_configured_minimax_secret(tmp_path: Path, monkeypatch):
    secret = "response-mapper-secret"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, store, run, projector = _setup(tmp_path)
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-secret",
            text=f"MiniMax_API_KEY={secret}",
            completed_at_ms=2,
        )
    )
    projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )

    response = map_runtime_agent_chat_response(
        runtime,
        case_id=CASE_ID,
        run_id=run.run_id,
    )

    serialized = json.dumps(response, ensure_ascii=False)
    assert secret not in serialized
    assert "MiniMax_API_KEY" not in serialized
