from __future__ import annotations

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import threading
import time
from types import SimpleNamespace
from uuid import uuid4
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.internal_agent_mcp import create_internal_agent_mcp_app
from app.core.paths import RuntimePaths
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER, TurnStarted
from app.db.models import GraphNodeRecord
from app.db.session import create_session
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus, ToolOutcome
from app.main import app as production_app
from app.services.agent_mcp_sessions import (
    AgentMcpCapabilityRejected,
    AgentMcpMaxStepsReached,
    AgentMcpSessionError,
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
    AgentMcpToolForbidden,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge, TraceUSBToolOutcomeV1
from app.services.case_read import list_audit_events, read_graph
from app.services.cases import create_case_workspace
from app.services.command_output_preview import build_command_output_preview
from app.services.command_executor import execute_command
from app.services.evidence_bundle import EvidenceBundleLimitError
from app.services.evtx_events import EvtxConversionResult
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry, ToolInputInvalid
from app.services.log_import import import_evidence_path, import_pasted_text
from app.services.pcap_protocol_analysis import PcapProtocolAnalysisError
from app.services.ioc_promotion import ioc_candidate_node_id
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.tasks import create_task
from app.services.windows_host_collection import (
    WindowsHostCollectionOutcomeUnknown,
)
from app.services.windows_persistence_collection import (
    WindowsPersistenceCollectionOutcomeUnknown,
)
from app.services.yara_ruleset_pack import (
    YaraRuleSource,
    build_yara_ruleset_manifest,
)


CASE_A = "CASE-20260716-MCP-A"
CASE_B = "CASE-20260716-MCP-B"
RUNTIME_A = "RUNTIME-MCP-A"
RUNTIME_B = "RUNTIME-MCP-B"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    case_a = create_case_workspace(runtime, CASE_A, "MCP A", "TraceUSB Lab A")
    case_b = create_case_workspace(runtime, CASE_B, "MCP B", "TraceUSB Lab B")
    sessions = AgentMcpSessionRegistry()
    bridge = AgentMcpToolBridge(runtime, sessions)
    grant_a = sessions.issue(
        case_id=CASE_A,
        run_id="RUN-A",
        runtime_instance_id=RUNTIME_A,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=300,
    )
    grant_b = sessions.issue(
        case_id=CASE_B,
        run_id="RUN-B",
        runtime_instance_id=RUNTIME_B,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=300,
    )
    return runtime, case_a, case_b, sessions, bridge, grant_a, grant_b


def _tree_bytes(path: Path) -> dict[str, bytes]:
    return {
        item.relative_to(path).as_posix(): item.read_bytes()
        for item in path.rglob("*")
        if item.is_file()
    }


def _create_runtime_projector(
    runtime: RuntimePaths,
    case_id: str,
    *,
    tool_registry: InvestigationToolRegistry | None = None,
):
    case = create_case_workspace(runtime, case_id, "MCP projector", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Validate Bridge authority")
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = tool_registry or InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Validate Bridge authority",
    )
    return case, store, tools, projector


def _runtime_metadata(call_id: str) -> dict:
    return {
        "threadId": "thread-investigation-tools",
        "x-codex-turn-metadata": {
            "thread_id": "thread-investigation-tools",
            "turn_id": "turn-investigation-tools",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _pcap_bytes() -> bytes:
    ethernet = (
        b"\x00\x11\x22\x33\x44\x55"
        + b"\x66\x77\x88\x99\xaa\xbb"
        + b"\x08\x00"
    )
    ip_header = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        40,
        1,
        0,
        64,
        6,
        0,
        bytes([192, 0, 2, 10]),
        bytes([203, 0, 113, 23]),
    )
    packet = ethernet + ip_header + struct.pack("!HH", 21831, 443) + b"\x00" * 16
    return (
        b"\xd4\xc3\xb2\xa1"
        + struct.pack("<HHIIII", 2, 4, 0, 0, 65535, 1)
        + struct.pack("<IIII", 1_700_000_000, 0, len(packet), len(packet))
        + packet
    )


def _pcap_protocol_details(evidence_id: str, tool_call_id: str | None) -> dict:
    return {
        "content_type": "pcap_protocol_analysis",
        "schema_version": "traceusb.pcap_protocol_analysis.v1",
        "requested_evidence_id": evidence_id,
        "consumed_evidence_id": evidence_id,
        "source_tool_call_id": tool_call_id,
        "engine": {
            "name": "tshark",
            "version": "4.6.7",
            "external_process": True,
        },
        "coverage": {
            "requested_packet_start": 1,
            "page_packet_start": 1,
            "page_packet_end": 1,
            "page_packet_count": 1,
            "page_size": 20_000,
            "has_more": False,
            "next_packet_start": None,
            "capture_eof_observed": True,
            "scan_boundary_reached": False,
            "coverage_complete_for_capture": True,
            "page_boundary_may_limit_reassembly": True,
        },
        "protocol_counts": {
            "total": 1,
            "returned": 1,
            "truncated": False,
            "items": [{"protocol": "dns", "packet_count": 1}],
        },
        "flow_summary": {"total": 0, "returned": 0, "truncated": False, "items": []},
        "arp_observations": {
            "total": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        },
        "icmp_summary": {"total": 0, "returned": 0, "truncated": False, "items": []},
        "dns_observations": {
            "total": 1,
            "returned": 1,
            "truncated": False,
            "items": [{"packet_number": 1, "query_names": ["example.test"]}],
        },
        "tls_observations": {
            "total": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        },
        "http_observations": {
            "total": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        },
        "hint_matches": {
            "total": 0,
            "returned": 0,
            "truncated": False,
            "items": [],
        },
        "limitations": [
            "page_boundary_may_limit_reassembly",
            "zero_observations_do_not_prove_historical_absence",
        ],
        "truncated_counts": {},
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "payload_inspected": True,
        "raw_packet_returned": False,
        "raw_stream_returned": False,
        "file_extraction_performed": False,
        "name_resolution_disabled": True,
    }


def _windows_host_collection_details() -> dict:
    return {
        "schema_version": "traceusb.windows_host_collection.v1",
        "collection_id": "WHC-MCP-SYNTHETIC",
        "host_name": "WIN-MCP-SYNTHETIC",
        "observed_start": "2026-07-29T04:00:00+00:00",
        "observed_end": "2026-07-29T04:00:02+00:00",
        "collection_status": "completed",
        "sections": [
            {
                "collector": collector,
                "status": "completed",
                "error_code": "",
                "row_limit": row_limit,
                "row_count": 1,
                "has_more": False,
                "observed_at": "2026-07-29T04:00:00+00:00",
                "evidence_id": "",
                "source_type": source_type,
                "source_command_id": f"CMD-{collector}",
                "source_command_evidence_id": "",
                "command_audit_id": "",
            }
            for collector, row_limit, source_type in (
                ("processes", 5_000, "windows_process"),
                ("tcp_connections", 20_000, "windows_netstat"),
                ("services", 10_000, "windows_services"),
            )
        ],
        "coverage": {
            "requested_collectors": 3,
            "completed_collectors": 3,
            "failed_collectors": 0,
            "row_limit_reached": False,
            "tcp_only": True,
        },
        "limitations": ["snapshot_only"],
        "evidence_refs": [],
        "command_evidence_refs": [],
        "audit_refs": [],
        "artifacts": [],
        "adopted": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "host_compromise_confirmed": False,
    }


def _windows_persistence_collection_details() -> dict:
    return {
        "schema_version": "traceusb.windows_persistence_collection.v1",
        "collection_id": "WPC-MCP-SYNTHETIC",
        "host_name": "WIN-MCP-SYNTHETIC",
        "observed_start": "2026-07-29T06:00:00+00:00",
        "observed_end": "2026-07-29T06:00:03+00:00",
        "collection_status": "completed",
        "sections": [
            {
                "collector": collector,
                "status": "completed",
                "error_code": "",
                "row_limit": row_limit,
                "row_count": 1,
                "has_more": False,
                "observed_at": "2026-07-29T06:00:00+00:00",
                "evidence_id": "",
                "source_type": source_type,
                "source_command_id": f"CMD-{collector}",
                "source_command_evidence_id": "",
                "command_audit_id": "",
            }
            for collector, row_limit, source_type in (
                (
                    "scheduled_tasks",
                    10_000,
                    "windows_scheduled_tasks",
                ),
                (
                    "startup_commands",
                    5_000,
                    "windows_startup_commands",
                ),
                ("run_keys", 10_000, "windows_run_keys"),
                (
                    "wmi_persistence",
                    5_000,
                    "windows_wmi_persistence",
                ),
            )
        ],
        "coverage": {
            "requested_collectors": 4,
            "completed_collectors": 4,
            "failed_collectors": 0,
            "row_limit_reached": False,
            "run_keys_loaded_hives_best_effort": True,
            "wmi_namespace": "root\\subscription",
        },
        "limitations": ["snapshot_only"],
        "evidence_refs": [],
        "command_evidence_refs": [],
        "audit_refs": [],
        "artifacts": [],
        "adopted": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "host_compromise_confirmed": False,
    }


def _setup_durable_bridge(
    tmp_path: Path,
    *,
    tool_registry_factory=None,
):
    runtime = RuntimePaths.from_home(tmp_path)
    tool_registry = (
        tool_registry_factory(runtime)
        if tool_registry_factory is not None
        else None
    )
    case, store, tools, projector = _create_runtime_projector(
        runtime,
        CASE_A,
        tool_registry=tool_registry,
    )
    projector.project(
        TurnStarted(
            thread_id="thread-investigation-tools",
            turn_id="turn-investigation-tools",
            status="inProgress",
        )
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case, store, tools, projector, sessions, bridge, grant


def _contains_forbidden_schema_key(value, forbidden: set[str]) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).lower().replace("-", "_")
            if normalized in forbidden:
                return True
            if _contains_forbidden_schema_key(item, forbidden):
                return True
    elif isinstance(value, list):
        return any(_contains_forbidden_schema_key(item, forbidden) for item in value)
    return False


def test_tool_manifest_is_exact_bounded_and_has_no_model_visible_case_context(tmp_path: Path):
    _runtime, _case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)

    tools = bridge.list_tools(grant_a.capability, runtime_instance_id=RUNTIME_A)

    assert [tool["name"] for tool in tools] == ["case_status_read", "windows_command_execute"]
    assert all(tool["inputSchema"].get("additionalProperties") is False for tool in tools)
    assert all(
        tool["outputSchema"] == TraceUSBToolOutcomeV1.model_json_schema()
        for tool in tools
    )
    forbidden = {
        "case_id",
        "caseid",
        "case_path",
        "cases_root",
        "runtime_root",
        "traceusb_home",
        "cwd",
        "capability",
    }
    assert not _contains_forbidden_schema_key(tools, forbidden)


def test_durable_runtime_manifest_exposes_exact_thirty_nine_tools_with_category_annotations(
    tmp_path: Path,
):
    _runtime, _case, _store, _registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    tools = bridge.list_tools(grant.capability, runtime_instance_id=RUNTIME_A)

    assert [tool["name"] for tool in tools] == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    by_name = {tool["name"]: tool for tool in tools}
    for name in (
        "case_status_read",
        "evidence_search",
        "notebook_summary",
        "timeline_read",
        "traceability_read",
        "nat_trace_analyze",
        "triage_correlation_analyze",
        "pcap_analyze",
        "pcap_protocol_analyze",
        "web_log_analyze",
        "linux_triage_analyze",
        "persistence_analyze",
        "windows_event_analyze",
        "safe_archive_inventory",
    ):
        assert by_name[name]["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }
    for name in (
        "investigation_review_generate",
        "final_report_draft_generate",
        "final_report_export",
        "case_evidence_bundle_generate",
        "customer_request_pack_generate",
        "ioc_candidate_promote",
        "evidence_excerpt_share",
    ):
        assert by_name[name]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        }
    assert by_name["windows_command_execute"]["annotations"]["openWorldHint"] is True
    assert by_name["windows_evtx_parse"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert by_name["windows_host_collect"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert by_name["windows_persistence_collect"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert by_name["windows_authenticode_analyze"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert by_name["image_ocr_analyze"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert by_name["claim_propose"]["annotations"]["openWorldHint"] is False
    for name in ("task_create", "task_block", "task_resume", "task_transition"):
        assert by_name[name]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        }
    assert all(tool["inputSchema"].get("additionalProperties") is False for tool in tools)
    assert all(
        tool["outputSchema"] == TraceUSBToolOutcomeV1.model_json_schema()
        for tool in tools
    )
    forbidden = {
        "case_id",
        "caseid",
        "case_path",
        "cases_root",
        "runtime_root",
        "traceusb_home",
        "cwd",
        "capability",
        "run_id",
    }
    assert not _contains_forbidden_schema_key(tools, forbidden)


def test_durable_nat_trace_analyze_exact_replay_is_read_only(tmp_path: Path):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    scenario_dir = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "scenarios"
        / "multi-hop-trace-001"
    )
    evidence_ids = [
        import_evidence_path(
            runtime,
            CASE_A,
            scenario_dir / filename,
            source_type,
        ).evidence_id
        for filename, source_type in (
            ("02_boundary_firewall.csv", "firewall_log"),
            ("05_router_nat.csv", "router_nat"),
            ("06_dhcp_inventory.csv", "dhcp_inventory"),
        )
    ]
    arguments = {
        "evidence_ids": evidence_ids,
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
    }
    metadata = _runtime_metadata("call-nat-trace-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="nat_trace_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="nat_trace_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["match_count"] == 1
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "nat_trace_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_triage_correlation_analyze_exact_replay_is_read_only(
    tmp_path: Path,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    scenario_dir = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "scenarios"
        / "multi-hop-trace-001"
    )
    evidence_ids = [
        import_evidence_path(
            runtime,
            CASE_A,
            scenario_dir / filename,
            source_type,
        ).evidence_id
        for filename, source_type in (
            ("07_windows_netstat.csv", "windows_netstat"),
            ("08_windows_processes.csv", "windows_process"),
        )
    ]
    arguments = {
        "evidence_ids": evidence_ids,
        "ioc_ipv4s": ["203.0.113.23"],
    }
    metadata = _runtime_metadata("call-triage-correlation-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="triage_correlation_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="triage_correlation_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["match_count"] == 1
    assert first.details["matches"][0]["confidence"] == "high"
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "triage_correlation_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_pcap_analyze_exact_replay_is_read_only(tmp_path: Path):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    capture = tmp_path / "capture.pcap"
    capture.write_bytes(_pcap_bytes())
    evidence_id = import_evidence_path(
        runtime,
        CASE_A,
        capture,
        "packet_capture",
    ).evidence_id
    arguments = {
        "evidence_ids": [evidence_id],
        "filters": [
            {
                "filter_id": "target",
                "ip_address": "203.0.113.23",
                "ip_direction": "destination",
                "dst_port": 443,
                "protocol": "tcp",
            }
        ],
    }
    metadata = _runtime_metadata("call-pcap-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="pcap_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="pcap_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["match_count"] == 1
    assert first.details["payload_not_inspected"] is True
    assert first.details["no_match_is_not_historical_absence"] is True
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "pcap_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_pcap_protocol_analyze_exact_replay_does_not_rerun_engine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    capture = tmp_path / "protocol-capture.pcap"
    capture.write_bytes(_pcap_bytes())
    evidence_id = import_evidence_path(
        runtime,
        CASE_A,
        capture,
        "packet_capture",
    ).evidence_id
    engine_calls: list[dict] = []

    def analyze(*_args, **kwargs):
        engine_calls.append(kwargs)
        return _pcap_protocol_details(
            kwargs["evidence_id"],
            kwargs["source_tool_call_id"],
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_pcap_protocol_scoped",
        analyze,
    )
    arguments = {
        "evidence_id": evidence_id,
        "domain_hints": ["example.test"],
    }
    metadata = _runtime_metadata("call-pcap-protocol-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="pcap_protocol_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="pcap_protocol_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(engine_calls) == 1
    assert engine_calls[0]["cancellation"] is not None
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.evidence_refs == [evidence_id]
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.details["confirmed_fact"] is False
    assert first.side_effects.executes_command is True
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "pcap_protocol_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_pcap_protocol_timeout_is_settled_without_partial_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    capture = tmp_path / "protocol-timeout.pcap"
    capture.write_bytes(_pcap_bytes())
    evidence_id = import_evidence_path(
        runtime,
        CASE_A,
        capture,
        "packet_capture",
    ).evidence_id

    def analyze(*_args, **_kwargs):
        raise PcapProtocolAnalysisError(
            "tshark_timeout",
            "untrusted raw engine error",
            stdout_bytes=321,
            stderr_bytes=12,
            partial_rows_discarded=4,
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_pcap_protocol_scoped",
        analyze,
    )
    outcome = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="pcap_protocol_analyze",
        arguments={"evidence_id": evidence_id},
        runtime_metadata=_runtime_metadata("call-pcap-protocol-timeout"),
    )

    assert outcome.status is ToolCallStatus.TIMED_OUT
    assert outcome.error_code == "tshark_timeout"
    assert outcome.details["partial_results_returned"] is False
    assert outcome.details["partial_rows_discarded"] == 4
    assert outcome.side_effects.executes_command is True
    assert "untrusted raw engine error" not in json.dumps(outcome.model_dump(mode="json"))
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "pcap_protocol_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.TIMED_OUT
    assert matching[0].side_effects.executes_command is True


def test_durable_bridge_cancels_active_pcap_protocol_analysis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    capture = tmp_path / "protocol-cancel.pcap"
    capture.write_bytes(_pcap_bytes())
    evidence_id = import_evidence_path(
        runtime,
        CASE_A,
        capture,
        "packet_capture",
    ).evidence_id
    started = threading.Event()
    observed_cancellation: list[object] = []

    def analyze(*_args, **kwargs):
        cancellation = kwargs["cancellation"]
        observed_cancellation.append(cancellation)
        started.set()
        assert cancellation.wait(timeout=15)
        raise PcapProtocolAnalysisError(
            "tshark_cancelled",
            "untrusted cancellation detail",
            stdout_bytes=123,
            stderr_bytes=7,
            partial_rows_discarded=3,
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_pcap_protocol_scoped",
        analyze,
    )
    outcomes: list[ToolOutcome] = []

    def run() -> None:
        outcomes.append(
            bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_A,
                tool_name="pcap_protocol_analyze",
                arguments={"evidence_id": evidence_id},
                runtime_metadata=_runtime_metadata("call-pcap-protocol-cancel"),
            )
        )

    worker = threading.Thread(
        target=run,
        name="traceusb-mcp-pcap-protocol-cancel-test",
    )
    worker.start()
    assert started.wait(timeout=15)
    assert bridge.cancel_active_tools() == 1
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(observed_cancellation) == 1
    assert observed_cancellation[0].is_set()
    assert len(outcomes) == 1
    assert outcomes[0].status is ToolCallStatus.CANCELLED
    assert outcomes[0].error_code == "tshark_cancelled"
    assert outcomes[0].details["partial_results_returned"] is False
    assert outcomes[0].side_effects.executes_command is True
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "pcap_protocol_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.CANCELLED
    assert matching[0].side_effects.executes_command is True
    assert bridge.cancel_active_tools() == 0


def test_durable_windows_host_collect_exact_replay_does_not_rerun_collectors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    calls: list[dict] = []

    def collect(*_args, **kwargs):
        calls.append(kwargs)
        assert kwargs["cancellation"] is not None
        return _windows_host_collection_details()

    monkeypatch.setattr(
        "app.services.investigation_tools.collect_windows_host",
        collect,
    )
    metadata = _runtime_metadata("call-windows-host-collect")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_host_collect",
        arguments={},
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_host_collect",
        arguments={},
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(calls) == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == "windows_host_collection"
    assert first.details["confirmed_fact"] is False
    assert first.side_effects.executes_command is True
    assert first.side_effects.writes_case_db is True
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_host_collect"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_bridge_cancels_active_windows_host_collection_as_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    started = threading.Event()
    observed_cancellation: list[object] = []

    def collect(*_args, **kwargs):
        cancellation = kwargs["cancellation"]
        observed_cancellation.append(cancellation)
        started.set()
        assert cancellation.wait(timeout=15)
        raise WindowsHostCollectionOutcomeUnknown(
            "synthetic cancellation after Command start",
            {
                "schema_version": "traceusb.windows_host_collection.v1",
                "collection_id": "WHC-MCP-CANCEL",
                "collection_status": "partial",
                "sections": [],
            },
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.collect_windows_host",
        collect,
    )
    outcomes: list[ToolOutcome] = []

    def run() -> None:
        outcomes.append(
            bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_A,
                tool_name="windows_host_collect",
                arguments={},
                runtime_metadata=_runtime_metadata(
                    "call-windows-host-collect-cancel"
                ),
            )
        )

    worker = threading.Thread(
        target=run,
        name="traceusb-mcp-windows-host-cancel-test",
    )
    worker.start()
    assert started.wait(timeout=15)
    assert bridge.cancel_active_tools() == 1
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(observed_cancellation) == 1
    assert observed_cancellation[0].is_set()
    assert len(outcomes) == 1
    assert outcomes[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcomes[0].error_code == "tool_outcome_unknown"
    assert outcomes[0].details["confirmed_fact"] is False
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_host_collect"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert matching[0].side_effects.executes_command is True
    assert bridge.cancel_active_tools() == 0


def test_durable_windows_persistence_collect_exact_replay_does_not_rerun(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    calls: list[dict] = []

    def collect(*_args, **kwargs):
        calls.append(kwargs)
        assert kwargs["cancellation"] is not None
        return _windows_persistence_collection_details()

    monkeypatch.setattr(
        "app.services.investigation_tools.collect_windows_persistence",
        collect,
    )
    metadata = _runtime_metadata("call-windows-persistence-collect")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_persistence_collect",
        arguments={},
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_persistence_collect",
        arguments={},
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(calls) == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == (
        "windows_persistence_collection"
    )
    assert first.details["confirmed_fact"] is False
    assert first.side_effects.executes_command is True
    assert first.side_effects.writes_case_db is True
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_persistence_collect"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_bridge_cancels_active_windows_persistence_as_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    started = threading.Event()
    observed_cancellation: list[object] = []

    def collect(*_args, **kwargs):
        cancellation = kwargs["cancellation"]
        observed_cancellation.append(cancellation)
        started.set()
        assert cancellation.wait(timeout=15)
        raise WindowsPersistenceCollectionOutcomeUnknown(
            "synthetic cancellation after Command start",
            {
                "schema_version": (
                    "traceusb.windows_persistence_collection.v1"
                ),
                "collection_id": "WPC-MCP-CANCEL",
                "collection_status": "partial",
                "sections": [],
            },
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.collect_windows_persistence",
        collect,
    )
    outcomes: list[ToolOutcome] = []

    def run() -> None:
        outcomes.append(
            bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_A,
                tool_name="windows_persistence_collect",
                arguments={},
                runtime_metadata=_runtime_metadata(
                    "call-windows-persistence-collect-cancel"
                ),
            )
        )

    worker = threading.Thread(
        target=run,
        name="traceusb-mcp-windows-persistence-cancel-test",
    )
    worker.start()
    assert started.wait(timeout=15)
    assert bridge.cancel_active_tools() == 1
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(observed_cancellation) == 1
    assert observed_cancellation[0].is_set()
    assert len(outcomes) == 1
    assert outcomes[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcomes[0].error_code == "tool_outcome_unknown"
    assert outcomes[0].details["confirmed_fact"] is False
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_persistence_collect"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert matching[0].side_effects.executes_command is True
    assert bridge.cancel_active_tools() == 0


def test_durable_file_sample_analyze_exact_replay_is_read_only(
    tmp_path: Path,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    sample = tmp_path / "sample.bin"
    sample.write_bytes(
        b"\x00\xffTRACEUSB_SAMPLE_RAW\x00"
        b"https://update.example.test/a 203.0.113.23\x00"
    )
    evidence_id = import_evidence_path(
        runtime,
        CASE_A,
        sample,
        "file_sample",
    ).evidence_id
    arguments = {"evidence_id": evidence_id}
    metadata = _runtime_metadata("call-file-sample-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="file_sample_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="file_sample_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["schema_version"] == "traceusb.file_sample_analysis.v2"
    assert first.details["file_format"] == "binary"
    assert first.details["pe"]["imports"]["parsed"] is False
    assert first.details["pe"]["exports"]["parsed"] is False
    assert first.details["ioc_candidates"]["ipv4"] == ["203.0.113.23"]
    assert first.details["sample_executed"] is False
    assert first.details["malware_confirmed"] is False
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    assert "TRACEUSB_SAMPLE_RAW" not in json.dumps(first.details)
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "file_sample_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_windows_authenticode_exact_replay_does_not_rerun_wintrust(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    sample = tmp_path / "authenticode-sample.exe"
    sample.write_bytes(b"MZTRACEUSB_AUTHENTICODE_RAW")
    imported = import_evidence_path(
        runtime,
        CASE_A,
        sample,
        "file_sample",
    )
    calls: list[dict] = []

    def analyze(*_args, **kwargs):
        calls.append(kwargs)
        assert kwargs["cancellation"] is not None
        evidence_id = kwargs["evidence_id"]
        return {
            "schema_version": "traceusb.windows_authenticode_analysis.v1",
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "trust": {
                "status": "not_signed",
                "hresult": "0x800b0100",
                "signature_present": False,
                "signature_integrity_valid": None,
                "current_host_trust_accepted": False,
            },
            "signer_certificate": None,
            "coverage": {
                "embedded_signature_checked": True,
                "catalog_signature_checked": False,
                "network_retrieval_disabled": True,
                "revocation_checked": False,
            },
            "limitations": ["catalog_signatures_not_checked"],
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "sample_executed": False,
            "external_lookup_performed": False,
            "network_retrieval_disabled": True,
            "revocation_checked": False,
            "catalog_signature_checked": False,
            "primary_signature_only": True,
            "raw_payload_not_returned": True,
            "host_path_not_returned": True,
        }

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_windows_authenticode_scoped",
        analyze,
    )
    arguments = {"evidence_id": imported.evidence_id}
    metadata = _runtime_metadata("call-windows-authenticode")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_authenticode_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    runtime.abs_from_rel(imported.stored_rel_path).write_bytes(
        b"MZtampered-after-complete"
    )
    after_tamper = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_authenticode_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(calls) == 1
    assert after_first != after_tamper
    assert _tree_bytes(case.case_dir_abs) == after_tamper
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == "windows_authenticode_analysis"
    assert first.details["trust"]["status"] == "not_signed"
    assert first.details["confirmed_fact"] is False
    assert first.details["raw_payload_not_returned"] is True
    assert first.side_effects.executes_command is True
    assert first.side_effects.writes_case_db is False
    assert "TRACEUSB_AUTHENTICODE_RAW" not in json.dumps(first.details)
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_authenticode_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_image_ocr_exact_replay_does_not_rerun_windows_media_ocr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    image = tmp_path / "screen.png"
    image.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">IIBBBBB", 1200, 360, 8, 2, 0, 0, 0)
        + b"TRACEUSB_IMAGE_OCR_RAW"
    )
    imported = import_evidence_path(
        runtime,
        CASE_A,
        image,
        "image_file",
    )
    calls: list[dict] = []

    def analyze(*_args, **kwargs):
        calls.append(kwargs)
        assert kwargs["cancellation"] is not None
        evidence_id = kwargs["evidence_id"]
        region = {"x": 40.0, "y": 50.0, "width": 300.0, "height": 40.0}
        return {
            "schema_version": "traceusb.image_ocr_analysis.v1",
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "engine": {
                "name": "windows_media_ocr",
                "powershell_version": "5.1.26100.7462",
                "script_sha256": "2" * 64,
                "recognizer_language": "zh-Hans-CN",
                "available_recognizer_languages": ["zh-Hans-CN"],
                "max_image_dimension": 10_000,
                "job_object_used": True,
            },
            "observed_at": "2026-07-30T01:02:03+00:00",
            "image": {
                "format": "png",
                "width": 1200,
                "height": 360,
                "pixel_count": 432_000,
            },
            "text_chunks": ["IOC 203.0.113.23"],
            "text_observed": True,
            "text_character_count": 16,
            "returned_text_character_count": 16,
            "text_truncated": False,
            "text_angle_degrees": 0.0,
            "line_count": 1,
            "returned_line_count": 1,
            "lines_truncated": False,
            "word_count": 1,
            "returned_word_count": 1,
            "words_truncated": False,
            "lines": [
                {
                    "line_index": 0,
                    "text": "IOC 203.0.113.23",
                    "text_truncated": False,
                    "region": region,
                    "words": [
                        {
                            "word_index": 0,
                            "text": "203.0.113.23",
                            "region": region,
                        }
                    ],
                }
            ],
            "ioc_candidate_count": 1,
            "ioc_candidates": [
                {
                    "candidate_id": "OCR-IOC-0001",
                    "kind": "ipv4",
                    "value": "203.0.113.23",
                    "line_index": 0,
                    "region": region,
                    "ocr_derived": True,
                    "confirmed_fact": False,
                }
            ],
            "coverage": {
                "source_evidence_verified_before": True,
                "source_evidence_verified_after": True,
                "network_used": False,
            },
            "limitations": ["ocr_text_may_contain_character_and_line_errors"],
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "external_lookup_performed": False,
            "network_used": False,
            "raw_image_not_returned": True,
            "host_path_not_returned": True,
            "ocr_text_is_not_original_image_fact": True,
            "ioc_candidates_are_ocr_derived": True,
            "zero_text_is_not_absence_proof": True,
        }

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_image_ocr_scoped",
        analyze,
    )
    arguments = {"evidence_id": imported.evidence_id}
    metadata = _runtime_metadata("call-image-ocr")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="image_ocr_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    runtime.abs_from_rel(imported.stored_rel_path).write_bytes(
        b"tampered-after-complete"
    )
    after_tamper = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="image_ocr_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(calls) == 1
    assert after_first != after_tamper
    assert _tree_bytes(case.case_dir_abs) == after_tamper
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == "image_ocr_analysis"
    assert first.details["text_chunks"] == ["IOC 203.0.113.23"]
    assert first.details["ioc_candidates"][0]["ocr_derived"] is True
    assert first.details["confirmed_fact"] is False
    assert first.details["raw_image_not_returned"] is True
    assert first.side_effects.executes_command is True
    assert first.side_effects.writes_case_db is False
    assert "TRACEUSB_IMAGE_OCR_RAW" not in json.dumps(first.details)
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "image_ocr_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_yara_x_exact_replay_does_not_rerun_engine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    raw_sample = b"MZTRACEUSB_YARA_X_REPLAY_RAW"
    sample_path = tmp_path / "yara-replay-sample.bin"
    sample_path.write_bytes(raw_sample)
    sample = import_evidence_path(
        runtime,
        CASE_A,
        sample_path,
        "file_sample",
    )
    rule_content = (
        b'rule TraceUSB_Yara_Replay { strings: $a = "TRACEUSB_YARA_X_REPLAY" '
        b"condition: $a }\n"
    )
    license_bytes = b"Apache-2.0 synthetic fixture\n"
    rule = YaraRuleSource(
        path="rules/replay.yar",
        size=len(rule_content),
        sha256=sha256(rule_content).hexdigest(),
        content=rule_content,
    )
    manifest = build_yara_ruleset_manifest(
        name="TraceUSB YARA Replay Rules",
        version="1.0",
        source_kind="local_curated",
        source_uri="https://example.invalid/yara-replay",
        source_revision="synthetic-v1",
        license_expression="Apache-2.0",
        license_bytes=license_bytes,
        rules=[rule],
    )
    ruleset_path = tmp_path / "yara-replay-ruleset.zip"
    with zipfile.ZipFile(
        ruleset_path,
        "w",
        compression=zipfile.ZIP_STORED,
    ) as archive:
        for name, content in (
            (
                "manifest.json",
                json.dumps(
                    manifest,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode(),
            ),
            ("licenses/RULESET_LICENSE.txt", license_bytes),
            (rule.path, rule.content),
        ):
            info = zipfile.ZipInfo(
                name,
                date_time=(1980, 1, 1, 0, 0, 0),
            )
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    ruleset = import_evidence_path(
        runtime,
        CASE_A,
        ruleset_path,
        "yara_ruleset",
    )
    calls: list[dict] = []

    def analyze(*_args, **kwargs):
        calls.append(kwargs)
        assert kwargs["cancellation"] is not None
        assert kwargs["protected_values"]
        return {
            "content_type": "yara_x_scan",
            "schema_version": "traceusb.yara_x_scan.v1",
            "requested_evidence_ids": [
                kwargs["sample_evidence_id"],
                kwargs["ruleset_evidence_id"],
            ],
            "consumed_evidence_ids": [
                kwargs["sample_evidence_id"],
                kwargs["ruleset_evidence_id"],
            ],
            "sample": {
                "evidence_id": kwargs["sample_evidence_id"],
                "size": len(raw_sample),
                "sha256": sha256(raw_sample).hexdigest(),
            },
            "ruleset": {
                "evidence_id": kwargs["ruleset_evidence_id"],
                "name": "TraceUSB YARA Replay Rules",
                "version": "1.0",
                "license": {"expression": "Apache-2.0"},
            },
            "engine": {
                "name": "yara-x",
                "version": "1.19.0",
                "source_commit": (
                    "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
                ),
                "pack_manifest_sha256": "1" * 64,
                "public_binary_ready": False,
            },
            "matching_rule_count": 1,
            "matches": [
                {
                    "identifier": "TraceUSB_Yara_Replay",
                    "namespace": "traceusb_rules",
                    "tags": [],
                    "meta": [],
                    "strings": [
                        {
                            "identifier": "$a",
                            "offset": 2,
                            "match_length": 22,
                            "matched_bytes_returned": False,
                        }
                    ],
                }
            ],
            "coverage": {
                "sample_scan_complete": True,
                "result_truncated": False,
                "match_bytes_returned": False,
            },
            "limitations": ["rule_match_is_not_malware_verdict"],
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "sample_executed": False,
            "network_used": False,
            "external_lookup_performed": False,
            "raw_sample_not_returned": True,
            "raw_rules_not_returned": True,
            "matched_bytes_not_returned": True,
            "host_path_not_returned": True,
            "rule_match_is_not_malware_verdict": True,
            "no_match_is_not_safety_or_absence_proof": True,
            "ruleset_provenance_is_operator_declaration": True,
            "license_legality_not_verified": True,
        }

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_yara_x_scoped",
        analyze,
    )
    arguments = {
        "sample_evidence_id": sample.evidence_id,
        "ruleset_evidence_id": ruleset.evidence_id,
    }
    metadata = _runtime_metadata("call-yara-x-replay")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="yara_x_scan",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    runtime.abs_from_rel(sample.stored_rel_path).write_bytes(
        b"tampered-after-complete"
    )
    after_tamper = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="yara_x_scan",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert len(calls) == 1
    assert after_first != after_tamper
    assert _tree_bytes(case.case_dir_abs) == after_tamper
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == "yara_x_scan"
    assert first.details["matching_rule_count"] == 1
    assert first.details["confirmed_fact"] is False
    assert first.details["matched_bytes_not_returned"] is True
    assert first.side_effects.executes_command is True
    assert first.side_effects.writes_case_db is False
    assert "TRACEUSB_YARA_X_REPLAY_RAW" not in json.dumps(first.details)
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "yara_x_scan"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED
    assert matching[0].side_effects.executes_command is True


def test_durable_safe_archive_inventory_exact_replay_is_read_only(
    tmp_path: Path,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    archive_path = tmp_path / "evidence.zip"
    with zipfile.ZipFile(
        archive_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr("logs/firewall.csv", "RAW_ARCHIVE_MEMBER")
        archive.writestr("nested/sample.zip", "NOT_OPENED")
    imported = import_evidence_path(
        runtime,
        CASE_A,
        archive_path,
        "archive_file",
    )
    arguments = {"evidence_id": imported.evidence_id}
    metadata = _runtime_metadata("call-safe-archive-inventory")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="safe_archive_inventory",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    runtime.abs_from_rel(imported.stored_rel_path).write_bytes(b"tampered-after-complete")
    after_tamper = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="safe_archive_inventory",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert after_first != after_tamper
    assert _tree_bytes(case.case_dir_abs) == after_tamper
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["archive"]["member_count"] == 2
    assert first.details["archive"]["nested_archive_candidate_count"] == 1
    assert first.details["member_content_read"] is False
    assert first.details["members_extracted"] is False
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    assert "RAW_ARCHIVE_MEMBER" not in json.dumps(first.details)
    assert "NOT_OPENED" not in json.dumps(first.details)
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "safe_archive_inventory"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_dns_log_analyze_exact_replay_is_read_only(
    tmp_path: Path,
):
    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    evidence_id = import_pasted_text(
        runtime,
        CASE_A,
        "\n".join(
            [
                "timestamp,client_ip,server_ip,query_name,query_type,response_code,answers",
                (
                    "2026-07-28T06:07:08Z,192.0.2.10,192.0.2.53,"
                    "update.example.test,A,NOERROR,203.0.113.23"
                ),
                (
                    "2026-07-28T06:07:09Z,192.0.2.10,192.0.2.53,"
                    "missing.example.test,A,NXDOMAIN,"
                ),
            ]
        ),
        "dns_log",
        filename="synthetic-dns.csv",
    ).evidence_id
    arguments = {
        "evidence_ids": [evidence_id],
        "query_hints": [
            {
                "hint_id": "domain-hit",
                "kind": "domain",
                "value": "update.example.test",
            },
            {
                "hint_id": "ip-hit",
                "kind": "ipv4",
                "value": "203.0.113.23",
            },
        ],
    }
    metadata = _runtime_metadata("call-dns-log-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="dns_log_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="dns_log_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["summary"]["parsed_query_count"] == 2
    assert first.details["summary"]["nxdomain_count"] == 1
    assert [item["match_count"] for item in first.details["hint_results"]] == [
        1,
        1,
    ]
    assert first.details["confirmed_fact"] is False
    assert first.details["malware_confirmed"] is False
    assert first.details["incident_attribution"] is False
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "dns_log_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_web_log_analyze_exact_replay_is_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    web = import_pasted_text(
        runtime,
        CASE_A,
        "\n".join(
            [
                (
                    '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] '
                    '"GET /../../etc/passwd HTTP/1.1" 404 512 "-" "curl/8.0"'
                ),
                (
                    '203.0.113.45 - - [24/Jun/2026:02:14:40 +0000] '
                    '"GET /wp-login.php HTTP/1.1" 404 321 "-" "curl/8.0"'
                ),
                (
                    '203.0.113.45 - - [24/Jun/2026:02:14:50 +0000] '
                    '"GET /phpmyadmin HTTP/1.1" 404 321 "-" "curl/8.0"'
                ),
                (
                    '203.0.113.45 - - [24/Jun/2026:02:15:00 +0000] '
                    '"GET /.env HTTP/1.1" 403 128 "-" "curl/8.0"'
                ),
                (
                    '203.0.113.45 - - [24/Jun/2026:02:15:10 +0000] '
                    '"GET /admin.php HTTP/1.1" 404 256 "-" "curl/8.0"'
                ),
            ]
        ),
        "web_log",
        filename="durable-access.log",
    )
    calls = 0
    original = investigation_tools.analyze_web_logs_scoped

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(investigation_tools, "analyze_web_logs_scoped", counted)
    arguments = {
        "evidence_ids": [web.evidence_id],
        "assume_year": 2026,
    }
    metadata = _runtime_metadata("call-web-log-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="web_log_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="web_log_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["finding_count"] >= 2
    assert first.details["raw_events_not_returned"] is True
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "web_log_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_linux_triage_analyze_exact_replay_is_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    process = import_pasted_text(
        runtime,
        CASE_A,
        (
            "USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND\n"
            "root 4242 0.0 0.1 100 100 ? S 00:00 0:00 /tmp/.cache/runner"
        ),
        "linux_processes",
        filename="durable-linux-ps.txt",
    )
    calls = 0
    original = investigation_tools.analyze_linux_triage_scoped

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "analyze_linux_triage_scoped",
        counted,
    )
    arguments = {"evidence_ids": [process.evidence_id]}
    metadata = _runtime_metadata("call-linux-triage-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="linux_triage_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="linux_triage_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["finding_count"] == 1
    assert first.details["raw_observations_not_returned"] is True
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "linux_triage_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_persistence_analyze_exact_replay_is_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    services = import_pasted_text(
        runtime,
        CASE_A,
        json.dumps(
            [
                {
                    "Name": "WinUpdateSvc",
                    "PathName": (
                        r"C:\Users\operator\AppData\Roaming\svhost\svhost.exe "
                        "--service"
                    ),
                    "StartName": "LocalSystem",
                }
            ]
        ),
        "windows_services",
        filename="durable-persistence-services.json",
    )
    calls = 0
    original = investigation_tools.analyze_persistence_scoped

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "analyze_persistence_scoped",
        counted,
    )
    arguments = {
        "evidence_ids": [services.evidence_id],
        "indicator_hints": [
            {
                "indicator_id": "proc-1",
                "kind": "process_name",
                "value": "svhost.exe",
            }
        ],
    }
    metadata = _runtime_metadata("call-persistence-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="persistence_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="persistence_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["match_count"] == 1
    assert first.details["hypothesis_count"] == 1
    assert first.details["raw_records_not_returned"] is True
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "persistence_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_durable_windows_event_analyze_exact_replay_is_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    events = import_pasted_text(
        runtime,
        CASE_A,
        json.dumps(
            [
                {
                    "TimeCreated": "2026-07-26T00:00:00Z",
                    "Id": 4625,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LogName": "Security",
                    "MachineName": "WIN-LAB-001",
                    "Message": (
                        "protected raw event content user=message-only-user "
                        "ip=198.51.100.200"
                    ),
                    "EventData": {
                        "TargetUserName": "durable-user",
                        "TargetDomainName": "LAB",
                        "LogonType": "3",
                        "IpAddress": "203.0.113.77",
                        "IpPort": "445",
                        "AuthenticationPackageName": "NTLM",
                        "Status": "0xC000006D",
                        "SubStatus": "3221225578",
                    },
                }
            ]
        ),
        "windows_event_log",
        filename="durable-windows-events.json",
    )
    calls = 0
    original = investigation_tools.analyze_windows_events_scoped

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        counted,
    )
    arguments = {
        "evidence_ids": [events.evidence_id],
        "event_id_hints": [4625],
    }
    metadata = _runtime_metadata("call-windows-event-analyze")

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_event_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_event_analyze",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay == first
    assert calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["query_match_count"] == 1
    assert first.details["security_observation_count"] == 1
    assert first.details["schema_version"] == "traceusb.windows_event_analysis.v5"
    assert first.details["authentication_observation_count"] == 1
    assert first.details["returned_authentication_observation_count"] == 1
    authentication = first.details["authentication_observations"][0]
    assert authentication["category"] == "authentication_failure"
    assert authentication["details"] == {
        "target_user": "durable-user",
        "target_domain": "LAB",
        "logon_type": 3,
        "source_ip": "203.0.113.77",
        "source_port": 445,
        "authentication_package": "NTLM",
        "status": "0xC000006D",
        "sub_status": "0xC000006A",
        "logon_type_label": "network",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "bad_password",
    }
    assert first.details["raw_events_not_returned"] is True
    assert first.details["message_not_parsed"] is True
    assert first.details["xml_not_parsed"] is True
    assert first.details[
        "passwords_and_authentication_material_not_returned"
    ] is True
    assert first.details["authentication_status_semantics_closed"] is True
    assert first.details["authentication_status_semantics_server_recomputed"] is True
    assert first.details[
        "authentication_status_semantics_not_credential_verdict"
    ] is True
    assert first.details["authentication_failure_bursts_bounded"] is True
    assert first.details["authentication_failure_bursts_server_recomputed"] is True
    assert first.details["authentication_failure_bursts_not_attack_verdict"] is True
    assert first.details["authentication_failure_burst_analysis"]["candidate_count"] == 0
    assert first.details["authentication_failure_then_success_bounded"] is True
    assert first.details[
        "authentication_failure_then_success_server_recomputed"
    ] is True
    assert first.details[
        "authentication_failure_then_success_not_credential_verdict"
    ] is True
    assert first.details[
        "authentication_failure_then_success_analysis"
    ]["candidate_count"] == 0
    serialized = json.dumps(first.details)
    assert "protected raw event content" not in serialized
    assert "message-only-user" not in serialized
    assert "198.51.100.200" not in serialized
    assert first.details["source_tool_call_id"].startswith("AGTC-")
    assert first.side_effects == first.side_effects.__class__()
    aggregate = store.get_run(CASE_A, projector.run_id)
    matching = [
        item
        for item in aggregate.tool_calls
        if item.tool_name == "windows_event_analyze"
    ]
    assert len(matching) == 1
    assert matching[0].status is ToolCallStatus.COMPLETED


def test_nat_trace_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "minimax-secret-must-not-persist"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="nat_trace_analyze",
            arguments={
                "evidence_ids": ["EV-SYNTHETIC"],
                "foreign_ioc": secret,
            },
            runtime_metadata=_runtime_metadata("call-nat-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "nat_trace_analyze"
        for item in aggregate.tool_calls
    )


def test_ioc_candidate_promote_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "IOC-PROMOTION-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="ioc_candidate_promote",
            arguments={
                "evidence_id": "EV-SYNTHETIC",
                "ioc_type": "hash",
                "value": secret,
            },
            runtime_metadata=_runtime_metadata("call-ioc-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "ioc_candidate_promote"
        for item in aggregate.tool_calls
    )


def test_triage_correlation_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "EV-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="triage_correlation_analyze",
            arguments={
                "evidence_ids": [secret],
                "ioc_ipv4s": ["203.0.113.23"],
            },
            runtime_metadata=_runtime_metadata("call-triage-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "triage_correlation_analyze"
        for item in aggregate.tool_calls
    )


def test_pcap_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "PCAP-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="pcap_analyze",
            arguments={
                "evidence_ids": ["EV-SYNTHETIC"],
                "filters": [
                    {
                        "filter_id": secret,
                        "dst_port": 443,
                    }
                ],
            },
            runtime_metadata=_runtime_metadata("call-pcap-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "pcap_analyze"
        for item in aggregate.tool_calls
    )


def test_pcap_protocol_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "PCAP-PROTOCOL-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="pcap_protocol_analyze",
            arguments={
                "evidence_id": "EV-SYNTHETIC",
                "domain_hints": [secret],
            },
            runtime_metadata=_runtime_metadata("call-pcap-protocol-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "pcap_protocol_analyze"
        for item in aggregate.tool_calls
    )


def test_file_sample_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "FILE-SAMPLE-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="file_sample_analyze",
            arguments={"evidence_id": secret},
            runtime_metadata=_runtime_metadata("call-file-sample-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "file_sample_analyze"
        for item in aggregate.tool_calls
    )


def test_windows_authenticode_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "AUTHENTICODE-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": secret},
            runtime_metadata=_runtime_metadata("call-authenticode-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "windows_authenticode_analyze"
        for item in aggregate.tool_calls
    )


def test_image_ocr_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "IMAGE-OCR-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": secret},
            runtime_metadata=_runtime_metadata("call-image-ocr-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "image_ocr_analyze"
        for item in aggregate.tool_calls
    )


def test_safe_archive_inventory_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "SAFE-ARCHIVE-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="safe_archive_inventory",
            arguments={"evidence_id": secret},
            runtime_metadata=_runtime_metadata("call-safe-archive-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "safe_archive_inventory"
        for item in aggregate.tool_calls
    )


def test_dns_log_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "DNS-LOG-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="dns_log_analyze",
            arguments={
                "evidence_ids": ["EV-SYNTHETIC"],
                "query_hints": [
                    {
                        "hint_id": secret,
                        "kind": "domain",
                        "value": "update.example.test",
                    }
                ],
            },
            runtime_metadata=_runtime_metadata("call-dns-log-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "dns_log_analyze"
        for item in aggregate.tool_calls
    )


def test_web_log_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "WEB-LOG-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="web_log_analyze",
            arguments={
                "evidence_ids": [secret],
                "assume_year": 2026,
            },
            runtime_metadata=_runtime_metadata("call-web-log-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "web_log_analyze"
        for item in aggregate.tool_calls
    )


def test_linux_triage_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "LINUX-TRIAGE-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="linux_triage_analyze",
            arguments={
                "evidence_ids": [secret],
                "assume_year": 2026,
            },
            runtime_metadata=_runtime_metadata("call-linux-triage-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "linux_triage_analyze"
        for item in aggregate.tool_calls
    )


def test_persistence_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "PERSISTENCE-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="persistence_analyze",
            arguments={
                "evidence_ids": ["EV-SAFE"],
                "indicator_hints": [
                    {
                        "indicator_id": "secret",
                        "kind": "process_name",
                        "value": secret,
                    }
                ],
            },
            runtime_metadata=_runtime_metadata("call-persistence-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "persistence_analyze"
        for item in aggregate.tool_calls
    )


def test_windows_event_analyze_secret_input_is_rejected_before_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "WINDOWS-EVENT-PROTECTED-MINIMAX-SECRET"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, _case, store, _tools, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )

    with pytest.raises(AgentMcpSessionError) as exc:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_event_analyze",
            arguments={
                "evidence_ids": [secret],
                "event_id_hints": [4625],
            },
            runtime_metadata=_runtime_metadata("call-windows-event-secret"),
        )

    assert exc.value.error_code == "runtime_correlation_invalid"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert not any(
        item.tool_name == "windows_event_analyze"
        for item in aggregate.tool_calls
    )


def test_hidden_registry_tool_is_rejected_before_validation_or_step_reservation(tmp_path: Path):
    _runtime, case_a, case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before_a = _tree_bytes(case_a.case_dir_abs)
    before_b = _tree_bytes(case_b.case_dir_abs)

    with pytest.raises(AgentMcpToolForbidden):
        bridge.call_tool(
            grant_a.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="evidence_search",
            arguments={"query": "must-not-run"},
        )

    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before_a
    assert _tree_bytes(case_b.case_dir_abs) == before_b


def test_claim_tool_is_hidden_without_durable_runtime_projector(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, CASE_A, "MCP A", "TraceUSB Lab A")
    sessions = AgentMcpSessionRegistry()
    bridge = AgentMcpToolBridge(runtime, sessions)
    grant = sessions.issue(
        case_id=CASE_A,
        run_id="RUN-CLAIM-NO-PROJECTOR",
        runtime_instance_id=RUNTIME_A,
        allowed_tools={"claim_propose"},
        ttl_seconds=300,
    )
    before = _tree_bytes(case.case_dir_abs)

    assert bridge.list_tools(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
    ) == []
    with pytest.raises(AgentMcpToolForbidden):
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="claim_propose",
            arguments={
                "text": "A Claim requires durable runtime correlation.",
                "requested_classification": "confirmed",
                "evidence_ids": [],
                "source_tool_call_ids": ["call-source"],
            },
        )

    snapshot = sessions.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 0
    assert snapshot.in_flight_steps == 0
    assert _tree_bytes(case.case_dir_abs) == before


def test_bridge_constructor_rejects_registry_from_another_home_without_case_side_effects(
    tmp_path: Path,
):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    case_a = create_case_workspace(runtime_a, CASE_A, "MCP A", "TraceUSB Lab A")
    case_b = create_case_workspace(runtime_b, CASE_B, "MCP B", "TraceUSB Lab B")
    tools_b = InvestigationToolRegistry(runtime_b)
    before_a = _tree_bytes(case_a.case_dir_abs)
    before_b = _tree_bytes(case_b.case_dir_abs)

    with pytest.raises(ValueError, match="canonical TRACEUSB_HOME"):
        AgentMcpToolBridge(
            runtime_a,
            AgentMcpSessionRegistry(),
            tool_registry=tools_b,
        )

    assert _tree_bytes(case_a.case_dir_abs) == before_a
    assert _tree_bytes(case_b.case_dir_abs) == before_b


def test_bridge_constructor_rejects_projector_from_another_home_without_case_side_effects(
    tmp_path: Path,
):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    case_a = create_case_workspace(runtime_a, CASE_A, "MCP A", "TraceUSB Lab A")
    case_b, _store_b, _tools_b, projector_b = _create_runtime_projector(
        runtime_b,
        CASE_B,
    )
    before_a = _tree_bytes(case_a.case_dir_abs)
    before_b = _tree_bytes(case_b.case_dir_abs)

    with pytest.raises(ValueError, match="one Tool Registry"):
        AgentMcpToolBridge(
            runtime_a,
            AgentMcpSessionRegistry(),
            runtime_projector=projector_b,
        )

    assert _tree_bytes(case_a.case_dir_abs) == before_a
    assert _tree_bytes(case_b.case_dir_abs) == before_b


def test_bridge_constructor_rejects_split_execution_and_projector_registries(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case, _store, _projector_tools, projector = _create_runtime_projector(
        runtime,
        CASE_A,
    )
    execution_tools = InvestigationToolRegistry(runtime)
    before = _tree_bytes(case.case_dir_abs)

    with pytest.raises(ValueError, match="one Tool Registry"):
        AgentMcpToolBridge(
            runtime,
            AgentMcpSessionRegistry(),
            tool_registry=execution_tools,
            runtime_projector=projector,
        )

    assert _tree_bytes(case.case_dir_abs) == before


def test_bridge_revalidates_registry_home_before_each_list_and_call(
    tmp_path: Path,
):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    case_a = create_case_workspace(runtime_a, CASE_A, "MCP A", "TraceUSB Lab A")
    case_b = create_case_workspace(runtime_b, CASE_B, "MCP B", "TraceUSB Lab B")
    sessions = AgentMcpSessionRegistry()
    tools = InvestigationToolRegistry(runtime_a)
    bridge = AgentMcpToolBridge(runtime_a, sessions, tool_registry=tools)
    grant = sessions.issue(
        case_id=CASE_A,
        run_id="RUN-AUTHORITY-REBIND",
        runtime_instance_id=RUNTIME_A,
        allowed_tools={"case_status_read"},
        ttl_seconds=300,
    )
    before_a = _tree_bytes(case_a.case_dir_abs)
    before_b = _tree_bytes(case_b.case_dir_abs)

    tools._runtime = runtime_b

    with pytest.raises(ValueError, match="canonical TRACEUSB_HOME"):
        bridge.list_tools(grant.capability, runtime_instance_id=RUNTIME_A)
    with pytest.raises(ValueError, match="canonical TRACEUSB_HOME"):
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="case_status_read",
            arguments={},
        )

    snapshot = sessions.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 0
    assert snapshot.in_flight_steps == 0
    assert _tree_bytes(case_a.case_dir_abs) == before_a
    assert _tree_bytes(case_b.case_dir_abs) == before_b


def test_internal_mcp_route_is_not_mounted_on_the_production_app():
    assert "/internal/agent/mcp" not in {
        getattr(route, "path", "") for route in production_app.routes
    }


def test_two_capabilities_read_only_their_server_bound_case(tmp_path: Path):
    runtime, _case_a, _case_b, _sessions, bridge, grant_a, grant_b = _setup(tmp_path)
    execute_command(runtime, CASE_A, "CMD-CASE-A", "Write-Output A")
    execute_command(runtime, CASE_B, "CMD-CASE-B", "Write-Output B")

    outcome_a = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_status_read",
        arguments={},
    )
    outcome_b = bridge.call_tool(
        grant_b.capability,
        runtime_instance_id=RUNTIME_B,
        tool_name="case_status_read",
        arguments={},
    )

    serialized_a = json.dumps(outcome_a.model_dump(mode="json"), ensure_ascii=False)
    serialized_b = json.dumps(outcome_b.model_dump(mode="json"), ensure_ascii=False)
    assert "CMD-CASE-A" in serialized_a
    assert "CMD-CASE-B" not in serialized_a
    assert "CMD-CASE-B" in serialized_b
    assert "CMD-CASE-A" not in serialized_b


@pytest.mark.parametrize(
    "forbidden_key",
    ["case_id", "case_path", "cases_root", "runtime_root", "traceusb_home", "cwd", "command_id"],
)
def test_model_arguments_cannot_override_server_bound_context(tmp_path: Path, forbidden_key: str):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)

    with pytest.raises(ToolInputInvalid):
        bridge.call_tool(
            grant_a.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_command_execute",
            arguments={"command_text": "Write-Output should-not-run", forbidden_key: "override"},
        )

    assert _tree_bytes(case_a.case_dir_abs) == before
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0


def test_windows_command_reuses_executor_and_returns_evidence_audit_hash_and_portable_refs(tmp_path: Path):
    runtime, case_a, case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before_b = _tree_bytes(case_b.case_dir_abs)

    outcome = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_command_execute",
        arguments={"command_text": "Write-Output traceusb-mcp-command", "shell_type": "powershell"},
    )

    assert outcome.status == "completed"
    assert outcome.evidence_refs and outcome.audit_refs
    assert outcome.details["command_id"].startswith("CMD-AGENT-")
    assert outcome.details["exit_code"] == 0
    assert len(outcome.details["output_sha256"]) == 64
    assert outcome.side_effects.executes_command is True
    assert outcome.side_effects.writes_case_db is True
    assert outcome.side_effects.writes_files is True
    assert outcome.side_effects.writes_audit is True
    assert {item.kind for item in outcome.artifact_refs} == {
        "command_stdout",
        "command_stderr",
        "command_evidence",
    }
    for artifact in outcome.artifact_refs:
        assert artifact.rel_path.startswith(f"cases/{CASE_A}/evidence/commands/")
        artifact_path = runtime.abs_from_rel(artifact.rel_path)
        assert sha256(artifact_path.read_bytes()).hexdigest() == artifact.sha256
    assert _tree_bytes(case_b.case_dir_abs) == before_b
    payload = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    assert str(runtime.traceusb_home) not in payload
    assert CASE_B not in payload
    assert case_a.case_dir_abs.joinpath("audit.log").is_file()
    assert sessions.snapshot(grant_a.session_id).in_flight_steps == 0
    structured = bridge.structured_outcome("windows_command_execute", outcome)
    validated = TraceUSBToolOutcomeV1.model_validate_json(
        json.dumps(structured),
        strict=True,
    )
    assert validated.model_dump(mode="json") == structured
    assert "command_id" not in structured
    assert structured["details"]["command_id"] == outcome.details["command_id"]


@pytest.mark.skipif(os.name != "nt", reason="Windows Command Job Object contract")
def test_durable_bridge_cancels_active_command_and_settles_outcome_unknown(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    case, store, tools, projector = _create_runtime_projector(runtime, CASE_A)
    projector.project(
        TurnStarted(thread_id="thread-cancel", turn_id="turn-cancel", status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools={"windows_command_execute"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        heartbeat_interval_seconds=0.1,
    )
    marker = case.case_dir_abs / "mcp-command-started.marker"
    escaped = str(marker).replace("'", "''")
    outcomes: list[ToolOutcome] = []

    def run() -> None:
        outcomes.append(
            bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_A,
                tool_name="windows_command_execute",
                arguments={
                    "command_text": (
                        "[Console]::Out.WriteLine('partial-mcp-output'); "
                        "[Console]::Out.Flush(); "
                        f"Set-Content -LiteralPath '{escaped}' -Value started; "
                        "Start-Sleep -Seconds 120"
                    )
                },
                runtime_metadata={
                    "threadId": "thread-cancel",
                    "x-codex-turn-metadata": {
                        "thread_id": "thread-cancel",
                        "turn_id": "turn-cancel",
                    },
                    "traceusb/runtimeCallId": "call-command-cancel",
                },
            )
        )

    worker = threading.Thread(target=run, name="traceusb-mcp-command-cancel-test")
    worker.start()
    deadline = time.monotonic() + 15
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert marker.is_file()
    assert bridge.cancel_active_tools() == 1
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(outcomes) == 1
    assert outcomes[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcomes[0].error_code == "tool_outcome_unknown"
    assert len(outcomes[0].evidence_refs) == 1
    assert len(outcomes[0].artifact_refs) == 3
    assert len(outcomes[0].audit_refs) == 1
    assert outcomes[0].details["disposition"] == "cancelled"
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    durable = aggregate.tool_calls[0]
    assert durable.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert durable.evidence_refs == outcomes[0].evidence_refs
    assert durable.artifact_refs == outcomes[0].artifact_refs
    assert durable.audit_refs == outcomes[0].audit_refs
    command_files = list((case.case_dir_abs / "evidence" / "commands").glob("*"))
    assert len(command_files) == 3
    assert b"partial-mcp-output" in next(
        path for path in command_files if path.name.endswith(".stdout.txt")
    ).read_bytes()
    assert "command.interrupted" in (case.case_dir_abs / "audit.log").read_text(
        encoding="utf-8"
    )
    assert "command.finished" not in (case.case_dir_abs / "audit.log").read_text(
        encoding="utf-8"
    )
    assert bridge.cancel_active_tools() == 0


def test_forged_capability_is_rejected_before_any_command_side_effect(tmp_path: Path):
    _runtime, case_a, case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before_a = _tree_bytes(case_a.case_dir_abs)
    before_b = _tree_bytes(case_b.case_dir_abs)
    forged = grant_a.capability[:-1] + ("A" if grant_a.capability[-1] != "A" else "B")

    with pytest.raises(AgentMcpCapabilityRejected):
        bridge.call_tool(
            forged,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_command_execute",
            arguments={"command_text": "Write-Output should-not-run"},
        )

    assert _tree_bytes(case_a.case_dir_abs) == before_a
    assert _tree_bytes(case_b.case_dir_abs) == before_b


def test_eleventh_domain_step_is_rejected_before_command_execution(tmp_path: Path):
    _runtime, case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    for _index in range(10):
        bridge.call_tool(
            grant_a.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="case_status_read",
            arguments={},
        )
    before = _tree_bytes(case_a.case_dir_abs)

    with pytest.raises(AgentMcpMaxStepsReached):
        bridge.call_tool(
            grant_a.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_command_execute",
            arguments={"command_text": "Write-Output step-eleven-must-not-run"},
        )

    assert _tree_bytes(case_a.case_dir_abs) == before


def test_eleventh_durable_read_is_rejected_before_registry_handler(tmp_path: Path, monkeypatch):
    _runtime, case, _store, registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_execute = registry.execute
    calls: list[str] = []

    def observed_execute(tool_name, *args, **kwargs):
        calls.append(tool_name)
        return original_execute(tool_name, *args, **kwargs)

    monkeypatch.setattr(registry, "execute", observed_execute)
    for index in range(10):
        outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="evidence_search",
            arguments={"query": f"missing-{index}"},
            runtime_metadata=_runtime_metadata(f"call-read-{index}"),
        )
        assert outcome.status is ToolCallStatus.COMPLETED
    before = {
        path: content
        for path, content in _tree_bytes(case.case_dir_abs).items()
        if path != "case.db"
    }

    with pytest.raises(AgentMcpMaxStepsReached):
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="evidence_search",
            arguments={"query": "must-not-reach-handler"},
            runtime_metadata=_runtime_metadata("call-read-10"),
        )

    assert calls == ["evidence_search"] * 10
    assert {
        path: content
        for path, content in _tree_bytes(case.case_dir_abs).items()
        if path != "case.db"
    } == before


def test_write_artifact_completed_replay_does_not_repeat_files_or_audit(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import investigation_tools

    _runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_investigation_review_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_investigation_review_artifact",
        observed_save,
    )
    metadata = _runtime_metadata("call-review-replay")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="investigation_review_generate",
        arguments={},
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    second = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="investigation_review_generate",
        arguments={},
        runtime_metadata=metadata,
    )

    assert first == second
    assert first.status is ToolCallStatus.COMPLETED
    assert first.artifact_refs and first.audit_refs
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_timeline_read_completed_replay_is_exact_and_does_not_repeat_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    imported = import_pasted_text(
        runtime,
        CASE_A,
        "timeline replay synthetic evidence",
        "generic_log",
        "timeline-replay.txt",
    )
    original_read = investigation_tools.read_evidence_timeline
    read_calls = 0

    def observed_read(*args, **kwargs):
        nonlocal read_calls
        read_calls += 1
        return original_read(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "read_evidence_timeline",
        observed_read,
    )
    metadata = _runtime_metadata("call-timeline-read-replay")
    arguments = {
        "evidence_ids": [imported.evidence_id],
        "source_types": ["evidence"],
        "order": "asc",
        "limit": 10,
    }
    before = _tree_bytes(case.case_dir_abs)
    audits_before = list_audit_events(runtime, CASE_A)
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="timeline_read",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="timeline_read",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert read_calls == 1
    assert first.details["matched_event_count"] == 1
    assert first.evidence_refs == [imported.evidence_id]
    assert {
        path: content for path, content in after_first.items() if path != "case.db"
    } == {
        path: content for path, content in before.items() if path != "case.db"
    }
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_before
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_traceability_read_completed_replay_is_exact_and_does_not_repeat_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    imported = import_pasted_text(
        runtime,
        CASE_A,
        "traceability replay synthetic evidence",
        "generic_log",
        "traceability-replay.txt",
    )
    original_read = investigation_tools.read_evidence_traceability
    read_calls = 0

    def observed_read(*args, **kwargs):
        nonlocal read_calls
        read_calls += 1
        return original_read(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "read_evidence_traceability",
        observed_read,
    )
    metadata = _runtime_metadata("call-traceability-read-replay")
    arguments = {
        "evidence_ids": [imported.evidence_id],
        "limit_per_relation": 10,
    }
    before = _tree_bytes(case.case_dir_abs)
    audits_before = list_audit_events(runtime, CASE_A)
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="traceability_read",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="traceability_read",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert read_calls == 1
    assert first.details["anchor_count"] == 1
    assert first.evidence_refs == [imported.evidence_id]
    assert {
        path: content for path, content in after_first.items() if path != "case.db"
    } == {
        path: content for path, content in before.items() if path != "case.db"
    }
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_before
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_windows_evtx_parse_completed_replay_does_not_repeat_converter_or_audit(
    tmp_path: Path,
):
    converter_calls: list[tuple[Path, int]] = []

    def fake_converter(evtx_path: Path, max_events: int) -> EvtxConversionResult:
        converter_calls.append((evtx_path, max_events))
        return EvtxConversionResult(
            status="converted",
            rows=[
                {
                    "TimeCreated": "2026-07-27T02:03:04Z",
                    "Id": 4624,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LevelDisplayName": "Information",
                    "LogName": "Security",
                    "MachineName": "WIN-RUNTIME-REPLAY",
                    "RecordId": 11,
                    "Message": "Synthetic raw EVTX replay message",
                    "EventData": {
                        "TargetUserName": "svc-runtime-replay",
                        "LogonType": "3",
                        "IpAddress": "203.0.113.46",
                    },
                    "EventDataExtractionStatus": "extracted",
                }
            ],
        )

    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(
            tmp_path,
            tool_registry_factory=lambda runtime: InvestigationToolRegistry(
                runtime,
                evtx_converter_runner=fake_converter,
            ),
        )
    )
    source = tmp_path / "runtime-replay.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime Replay")
    imported = import_evidence_path(
        runtime,
        CASE_A,
        source,
        "windows_event_log",
    )
    metadata = _runtime_metadata("call-windows-evtx-parse-replay")
    arguments = {"evidence_id": imported.evidence_id, "max_events": 25}

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_evtx_parse",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    audits_after_first = list_audit_events(runtime, CASE_A)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_evtx_parse",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert len(converter_calls) == 1
    assert converter_calls[0][1] == 25
    assert [item.kind for item in first.artifact_refs] == [
        "windows_evtx_converted_json",
        "windows_event_parsed_json",
    ]
    assert len(first.audit_refs) == 2
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_after_first
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_final_report_export_completed_replay_does_not_repeat_report_or_audit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_final_report_draft_docx_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_final_report_draft_docx_artifact",
        observed_save,
    )
    metadata = _runtime_metadata("call-final-report-docx-replay")
    arguments = {"variant": "brief", "format": "docx"}
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="final_report_export",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    audits_after_first = list_audit_events(runtime, CASE_A)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="final_report_export",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert save_calls == 1
    assert len(first.artifact_refs) == 1
    assert first.artifact_refs[0].kind == "final_report_docx"
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_after_first
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_customer_request_pack_completed_replay_does_not_repeat_files_or_audit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    create_task(
        case.case_dir_abs,
        CASE_A,
        "Collect synthetic router session logs",
        status="waiting_customer",
        priority=90,
        blocker_reason="Need customer-provided router session logs.",
        source="manual",
    )
    original_save = investigation_tools.save_customer_request_pack_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_customer_request_pack_artifact",
        observed_save,
    )
    metadata = _runtime_metadata("call-request-pack-replay")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="customer_request_pack_generate",
        arguments={},
        runtime_metadata=metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    audits_after_first = list_audit_events(runtime, CASE_A)
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="customer_request_pack_generate",
        arguments={},
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert save_calls == 1
    assert [item.kind for item in first.artifact_refs] == [
        "customer_request_pack_markdown",
        "customer_request_pack_json",
    ]
    assert len(first.audit_refs) == 1
    assert first.evidence_refs == []
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_after_first
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].attempt_no == 1


def test_ioc_candidate_promote_is_evidence_gated_and_completed_replay_is_exact(
    tmp_path: Path,
):
    runtime, case, store, _registry, projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "synthetic-ioc-bulletin.txt"
    source.write_text("Observed documentation IOC 203.0.113.23.", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    before = {
        "graph": read_graph(runtime, CASE_A),
        "audits": list_audit_events(runtime, CASE_A),
    }
    metadata = _runtime_metadata("call-ioc-candidate-promote")
    arguments = {
        "evidence_id": imported.evidence_id,
        "ioc_type": "ipv4",
        "value": "203.0.113.23",
    }

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_first = {
        "graph": read_graph(runtime, CASE_A),
        "audits": list_audit_events(runtime, CASE_A),
    }
    replay = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert first.details["content_type"] == "ioc_candidate_promotion"
    assert first.details["node_type"] == "ClueNode"
    assert first.details["node_status"] == "candidate"
    assert first.details["candidate_only"] is True
    assert first.details["reputation_checked"] is False
    assert first.details["confirmed_fact"] is False
    assert first.details["incident_attribution"] is False
    assert first.evidence_refs == [imported.evidence_id]
    assert len(first.audit_refs) == 1
    assert first.artifact_refs == []
    assert first.side_effects.model_dump() == {
        "writes_case_db": True,
        "writes_files": True,
        "writes_audit": True,
        "calls_llm": False,
        "executes_command": False,
    }
    nodes = [
        item
        for item in after_first["graph"]["nodes"]
        if item["node_id"] == first.details["node_id"]
    ]
    assert len(nodes) == 1
    assert nodes[0]["node_type"] == "ClueNode"
    assert nodes[0]["status"] == "candidate"
    assert nodes[0]["properties"]["evidence_ids"] == [imported.evidence_id]
    new_audits = after_first["audits"][len(before["audits"]) :]
    assert len(new_audits) == 1
    assert new_audits[0]["audit_id"] == first.audit_refs[0]
    assert new_audits[0]["action_type"] == "ioc.promoted_to_graph"
    assert replay == first
    assert read_graph(runtime, CASE_A) == after_first["graph"]
    assert list_audit_events(runtime, CASE_A) == after_first["audits"]
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert aggregate.tool_calls[-1].attempt_no == 1
    assert aggregate.tool_calls[-1].status is ToolCallStatus.COMPLETED


def test_ioc_candidate_promote_rejects_tampered_evidence_before_graph_mutation(
    tmp_path: Path,
):
    runtime, _case, _store, _registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "tampered-ioc-bulletin.txt"
    source.write_text("IOC 203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    runtime.abs_from_rel(imported.stored_rel_path).write_text(
        "IOC 203.0.113.24",
        encoding="utf-8",
    )
    graph_before = read_graph(runtime, CASE_A)
    audits_before = list_audit_events(runtime, CASE_A)

    outcome = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments={
            "evidence_id": imported.evidence_id,
            "ioc_type": "ipv4",
            "value": "203.0.113.23",
        },
        runtime_metadata=_runtime_metadata("call-ioc-tampered"),
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.error_code == "ioc_evidence_invalid"
    assert read_graph(runtime, CASE_A) == graph_before
    assert list_audit_events(runtime, CASE_A) == audits_before


def test_ioc_candidate_promote_merges_new_evidence_without_duplicate_node(
    tmp_path: Path,
):
    runtime, _case, _store, _registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source_a = tmp_path / "ioc-a.txt"
    source_b = tmp_path / "ioc-b.txt"
    source_a.write_text("IOC 203.0.113.23", encoding="utf-8")
    source_b.write_text("Repeated IOC 203.0.113.23", encoding="utf-8")
    evidence_a = import_evidence_path(runtime, CASE_A, source_a, "bulletin")
    evidence_b = import_evidence_path(runtime, CASE_A, source_b, "customer_supplement")

    outcomes = [
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="ioc_candidate_promote",
            arguments={
                "evidence_id": evidence.evidence_id,
                "ioc_type": "ipv4",
                "value": "203.0.113.23",
            },
            runtime_metadata=_runtime_metadata(f"call-ioc-merge-{index}"),
        )
        for index, evidence in enumerate((evidence_a, evidence_b), start=1)
    ]

    assert all(item.status is ToolCallStatus.COMPLETED for item in outcomes)
    assert outcomes[0].details["node_id"] == outcomes[1].details["node_id"]
    graph = read_graph(runtime, CASE_A)
    nodes = [
        item
        for item in graph["nodes"]
        if item["node_id"] == outcomes[0].details["node_id"]
    ]
    assert len(nodes) == 1
    assert nodes[0]["properties"]["evidence_ids"] == sorted(
        [evidence_a.evidence_id, evidence_b.evidence_id]
    )
    promotion_audits = [
        item
        for item in list_audit_events(runtime, CASE_A)
        if item["action_type"] == "ioc.promoted_to_graph"
    ]
    assert len(promotion_audits) == 2


def test_ioc_candidate_promote_rejects_wrong_candidate_and_cross_case_evidence(
    tmp_path: Path,
):
    runtime, _case, _store, _registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "ioc-current-case.txt"
    source.write_text("IOC 203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    create_case_workspace(runtime, CASE_B, "MCP B", "TraceUSB Lab B")
    cross_dummy = tmp_path / "ioc-cross-case-dummy.txt"
    cross_dummy.write_text("No candidate here", encoding="utf-8")
    import_evidence_path(runtime, CASE_B, cross_dummy, "customer_note")
    cross_source = tmp_path / "ioc-cross-case.txt"
    cross_source.write_text("IOC 203.0.113.24", encoding="utf-8")
    cross = import_evidence_path(runtime, CASE_B, cross_source, "bulletin")
    graph_before = read_graph(runtime, CASE_A)
    audits_before = list_audit_events(runtime, CASE_A)

    wrong = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments={
            "evidence_id": imported.evidence_id,
            "ioc_type": "ipv4",
            "value": "203.0.113.24",
        },
        runtime_metadata=_runtime_metadata("call-ioc-wrong-candidate"),
    )
    cross_case = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments={
            "evidence_id": cross.evidence_id,
            "ioc_type": "ipv4",
            "value": "203.0.113.24",
        },
        runtime_metadata=_runtime_metadata("call-ioc-cross-case"),
    )

    assert wrong.status is ToolCallStatus.FAILED
    assert wrong.error_code == "ioc_candidate_not_in_evidence"
    assert cross_case.status is ToolCallStatus.FAILED
    assert cross_case.error_code == "ioc_evidence_invalid"
    assert read_graph(runtime, CASE_A) == graph_before
    assert list_audit_events(runtime, CASE_A) == audits_before


def test_ioc_candidate_promote_rejects_graph_identity_collision_without_overwrite(
    tmp_path: Path,
):
    runtime, case, _store, _registry, _projector, _sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "ioc-collision.txt"
    source.write_text("IOC 203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    node_id = ioc_candidate_node_id("ipv4", "203.0.113.23")
    with create_session(case.case_dir_abs / "case.db") as session:
        session.add(
            GraphNodeRecord(
                node_id=node_id,
                case_id=CASE_A,
                node_type="HostNode",
                label="collision-host",
                status="active",
                properties_json="{}",
            )
        )
        session.commit()
    graph_before = read_graph(runtime, CASE_A)
    audits_before = list_audit_events(runtime, CASE_A)

    outcome = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments={
            "evidence_id": imported.evidence_id,
            "ioc_type": "ipv4",
            "value": "203.0.113.23",
        },
        runtime_metadata=_runtime_metadata("call-ioc-collision"),
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.error_code == "ioc_promotion_conflict"
    assert read_graph(runtime, CASE_A) == graph_before
    assert list_audit_events(runtime, CASE_A) == audits_before


def test_ioc_candidate_promote_mirror_failure_is_unknown_and_never_reexecutes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import ioc_promotion

    runtime, case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "ioc-mirror-failure.txt"
    source.write_text("IOC 203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    mirror_calls = 0

    def fail_mirror(*args, **kwargs):
        nonlocal mirror_calls
        mirror_calls += 1
        raise RuntimeError("synthetic IOC promotion mirror failure")

    monkeypatch.setattr(ioc_promotion, "mirror_existing_audit_event", fail_mirror)
    metadata = _runtime_metadata("call-ioc-mirror-unknown")
    arguments = {
        "evidence_id": imported.evidence_id,
        "ioc_type": "ipv4",
        "value": "203.0.113.23",
    }
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    graph_after = read_graph(runtime, CASE_A)
    audits_after = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert mirror_calls == 1
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    assert any(
        item["action_type"] == "ioc.promoted_to_graph"
        for item in audits_after
    )
    assert any(
        item["node_type"] == "ClueNode"
        and item["label"] == "203.0.113.23"
        for item in graph_after["nodes"]
    )

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert mirror_calls == 1
    assert read_graph(runtime, CASE_A) == graph_after
    assert list_audit_events(runtime, CASE_A) == audits_after
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_ioc_candidate_promote_completion_failure_is_unknown_and_never_reexecutes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, _case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    source = tmp_path / "ioc-completion-failure.txt"
    source.write_text("IOC 203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, CASE_A, source, "bulletin")
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic IOC promotion completion failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-ioc-completion-unknown")
    arguments = {
        "evidence_id": imported.evidence_id,
        "ioc_type": "ipv4",
        "value": "203.0.113.23",
    }
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    graph_after = read_graph(runtime, CASE_A)
    audits_after = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    assert len(
        [
            item
            for item in audits_after
            if item["action_type"] == "ioc.promoted_to_graph"
        ]
    ) == 1

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="ioc_candidate_promote",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert read_graph(runtime, CASE_A) == graph_after
    assert list_audit_events(runtime, CASE_A) == audits_after
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_case_evidence_bundle_new_calls_create_snapshots_and_completed_replay_is_exact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_case_evidence_bundle
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_case_evidence_bundle",
        observed_save,
    )
    first_metadata = _runtime_metadata("call-bundle-snapshot-1")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=first_metadata,
    )
    after_first = _tree_bytes(case.case_dir_abs)
    audits_after_first = list_audit_events(runtime, CASE_A)
    first_bundle_dirs = sorted(
        path.name
        for path in (case.case_dir_abs / "exports" / "bundles").iterdir()
        if path.is_dir()
    )

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=first_metadata,
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert replay == first
    assert replay.details["bundle_id"] == first.details["bundle_id"]
    assert replay.artifact_refs == first.artifact_refs
    assert replay.audit_refs == first.audit_refs
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_first
    assert list_audit_events(runtime, CASE_A) == audits_after_first
    assert first_bundle_dirs == [first.details["bundle_id"]]

    second = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=_runtime_metadata("call-bundle-snapshot-2"),
    )
    bundle_dirs = sorted(
        path.name
        for path in (case.case_dir_abs / "exports" / "bundles").iterdir()
        if path.is_dir()
    )

    assert second.status is ToolCallStatus.COMPLETED
    assert second.details["bundle_id"] != first.details["bundle_id"]
    assert second.artifact_refs != first.artifact_refs
    assert second.audit_refs != first.audit_refs
    assert save_calls == 2
    assert bundle_dirs == sorted(
        [first.details["bundle_id"], second.details["bundle_id"]]
    )
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert [call.tool_name for call in aggregate.tool_calls] == [
        "case_evidence_bundle_generate",
        "case_evidence_bundle_generate",
    ]


def test_case_evidence_bundle_prewrite_failure_is_durable_and_keeps_session_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    audits_before = list_audit_events(runtime, CASE_A)
    monkeypatch.setattr(
        investigation_tools,
        "save_case_evidence_bundle",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            EvidenceBundleLimitError(
                "bundle_item_count_limit_exceeded",
                actual=1_001,
                limit=1_000,
            )
        ),
    )

    outcome = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=_runtime_metadata("call-bundle-prewrite-failed"),
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.error_code == "bundle_item_count_limit_exceeded"
    assert outcome.side_effects.model_dump() == {
        "writes_files": False,
        "writes_case_db": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.ACTIVE
    assert not (case.case_dir_abs / "exports" / "bundles").exists()
    assert list_audit_events(runtime, CASE_A) == audits_before
    aggregate = store.get_run(CASE_A, projector.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.FAILED


def test_write_artifact_completion_failure_is_unknown_revokes_and_never_replays(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import investigation_tools

    _runtime, case, _store, registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_investigation_review_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_investigation_review_artifact",
        observed_save,
    )
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-review-unknown")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="investigation_review_generate",
        arguments={},
        runtime_metadata=metadata,
    )
    after_unknown = _tree_bytes(case.case_dir_abs)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="investigation_review_generate",
        arguments={},
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_unknown
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_windows_evtx_parse_completion_failure_is_unknown_and_never_reconverts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    converter_calls: list[tuple[Path, int]] = []

    def fake_converter(evtx_path: Path, max_events: int) -> EvtxConversionResult:
        converter_calls.append((evtx_path, max_events))
        return EvtxConversionResult(
            status="converted",
            rows=[
                {
                    "TimeCreated": "2026-07-27T03:04:05Z",
                    "Id": 7045,
                    "ProviderName": "Service Control Manager",
                    "LevelDisplayName": "Information",
                    "LogName": "System",
                    "MachineName": "WIN-RUNTIME-UNKNOWN",
                    "RecordId": 12,
                    "Message": "Synthetic raw EVTX unknown message",
                }
            ],
        )

    runtime, case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(
            tmp_path,
            tool_registry_factory=lambda runtime: InvestigationToolRegistry(
                runtime,
                evtx_converter_runner=fake_converter,
            ),
        )
    )
    source = tmp_path / "runtime-unknown.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime Unknown")
    imported = import_evidence_path(
        runtime,
        CASE_A,
        source,
        "windows_event_log",
    )
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic EVTX completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-windows-evtx-parse-unknown")
    arguments = {"evidence_id": imported.evidence_id, "max_events": 10}
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_evtx_parse",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_unknown = _tree_bytes(case.case_dir_abs)
    audits_after_unknown = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert first.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": True,
        "writes_audit": True,
        "executes_command": True,
        "calls_llm": False,
    }
    assert len(converter_calls) == 1
    assert len(audits_after_unknown) >= 2
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_evtx_parse",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.error_code == "tool_outcome_unknown"
    assert len(converter_calls) == 1
    assert _tree_bytes(case.case_dir_abs) == after_unknown
    assert list_audit_events(runtime, CASE_A) == audits_after_unknown
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_final_report_export_completion_failure_is_unknown_and_never_regenerates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_final_report_draft_pdf_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_final_report_draft_pdf_artifact",
        observed_save,
    )
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic report completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-final-report-pdf-unknown")
    arguments = {"variant": "full", "format": "pdf"}
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="final_report_export",
        arguments=arguments,
        runtime_metadata=metadata,
    )
    after_unknown = _tree_bytes(case.case_dir_abs)
    audits_after_unknown = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="final_report_export",
        arguments=arguments,
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_unknown
    assert list_audit_events(runtime, CASE_A) == audits_after_unknown
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_customer_request_pack_completion_failure_is_unknown_and_never_regenerates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    create_task(
        case.case_dir_abs,
        CASE_A,
        "Collect synthetic firewall logs",
        status="waiting_customer",
        priority=80,
        blocker_reason="Need customer-provided firewall logs.",
        source="manual",
    )
    original_save = investigation_tools.save_customer_request_pack_artifact
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_customer_request_pack_artifact",
        observed_save,
    )
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic request-pack completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-request-pack-unknown")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="customer_request_pack_generate",
        arguments={},
        runtime_metadata=metadata,
    )
    after_unknown = _tree_bytes(case.case_dir_abs)
    audits_after_unknown = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="customer_request_pack_generate",
        arguments={},
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_unknown
    assert list_audit_events(runtime, CASE_A) == audits_after_unknown
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_case_evidence_bundle_completion_failure_is_unknown_and_never_regenerates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    runtime, case, _store, _registry, projector, sessions, bridge, grant = (
        _setup_durable_bridge(tmp_path)
    )
    original_save = investigation_tools.save_case_evidence_bundle
    save_calls = 0

    def observed_save(*args, **kwargs):
        nonlocal save_calls
        save_calls += 1
        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        investigation_tools,
        "save_case_evidence_bundle",
        observed_save,
    )
    original_complete = projector.complete_runtime_call
    fail_once = True

    def fail_first_completion(*args, **kwargs):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("synthetic bundle completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_first_completion)
    metadata = _runtime_metadata("call-bundle-unknown")
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=metadata,
    )
    after_unknown = _tree_bytes(case.case_dir_abs)
    bundle_dirs = sorted(
        path.name
        for path in (case.case_dir_abs / "exports" / "bundles").iterdir()
        if path.is_dir()
    )
    audits_after_unknown = list_audit_events(runtime, CASE_A)

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert first.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert len(bundle_dirs) == 1
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    replay_grant = sessions.issue(
        case_id=CASE_A,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_A,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_evidence_bundle_generate",
        arguments={},
        runtime_metadata=metadata,
    )

    assert replay.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.error_code == "tool_outcome_unknown"
    assert save_calls == 1
    assert _tree_bytes(case.case_dir_abs) == after_unknown
    assert list_audit_events(runtime, CASE_A) == audits_after_unknown
    assert sessions.snapshot(replay_grant.session_id).state is AgentMcpSessionState.REVOKED


def test_command_child_environment_and_case_artifacts_do_not_leak_system_key_or_capability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "minimax-system-key-must-not-leak"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)

    outcome = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_command_execute",
        arguments={
            "command_text": "Write-Output ([Environment]::GetEnvironmentVariable('MiniMax_API_KEY','Process'))"
        },
    )

    combined = b"\n".join(_tree_bytes(case_a.case_dir_abs).values())
    response = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False).encode()
    assert secret.encode() not in combined
    assert secret.encode() not in response
    assert grant_a.capability.encode() not in combined
    assert grant_a.capability.encode() not in response


@pytest.mark.skipif(os.name != "nt", reason="Windows command boundary")
def test_command_reading_portable_local_env_redacts_exact_system_key_from_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "portable-minimax-key-must-not-enter-case"
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    runtime, case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    local_env = runtime.config_dir / "local.env"
    local_env.parent.mkdir(parents=True, exist_ok=True)
    local_env.write_text(f"MiniMax_API_KEY={secret}\n", encoding="utf-8")
    local_env_argument = str(local_env).replace("'", "''")

    outcome = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_command_execute",
        arguments={
            "command_text": (
                "Get-Content -Raw -LiteralPath "
                f"'{local_env_argument}'"
            )
        },
    )

    combined = b"\n".join(_tree_bytes(case_a.case_dir_abs).values())
    response = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False).encode()
    assert secret.encode() not in combined
    assert secret.encode() not in response
    assert b"MiniMax_API_KEY" not in combined


@pytest.mark.skipif(os.name != "nt", reason="Windows command boundary")
def test_inactive_portable_fallback_value_only_output_is_still_redacted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    environment_secret = "active-environment-minimax-secret"
    fallback_secret = "inactive-portable-minimax-secret"
    monkeypatch.setenv("MiniMax_API_KEY", environment_secret)
    runtime, case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    local_env = runtime.config_dir / "local.env"
    local_env.parent.mkdir(parents=True, exist_ok=True)
    local_env.write_text(
        f"MiniMax_API_KEY={fallback_secret}\n",
        encoding="utf-8",
    )
    local_env_argument = str(local_env).replace("'", "''")

    outcome = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_command_execute",
        arguments={
            "command_text": (
                "$line = Get-Content -Raw -LiteralPath "
                f"'{local_env_argument}'; "
                "Write-Output (($line -split '=', 2)[1].Trim())"
            )
        },
    )

    combined = b"\n".join(_tree_bytes(case_a.case_dir_abs).values())
    response = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False).encode()
    for secret in (environment_secret, fallback_secret):
        assert secret.encode() not in combined
        assert secret.encode() not in response
    assert b"[secret]" in combined


def test_legacy_bridge_retains_rotated_secret_for_command_rejection_and_output_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import command_executor as command_executor_module

    prior_secret = "legacy-bridge-prior-minimax-secret"
    current_secret = "legacy-bridge-current-minimax-secret"
    monkeypatch.setenv("MiniMax_API_KEY", prior_secret)
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    monkeypatch.setenv("MiniMax_API_KEY", current_secret)
    before_tree = _tree_bytes(case_a.case_dir_abs)

    with pytest.raises(AgentMcpSessionError) as exc_info:
        bridge.call_tool(
            grant_a.capability,
            runtime_instance_id=RUNTIME_A,
            tool_name="windows_command_execute",
            arguments={"command_text": f"Write-Output '{prior_secret}'"},
        )
    assert exc_info.value.error_code == "runtime_secret_input"
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before_tree

    def completed_with_retained_secrets(*_args, **_kwargs):
        return SimpleNamespace(
            stdout=f"prior={prior_secret}\ncurrent={current_secret}\n".encode(),
            stderr=prior_secret.encode(),
            returncode=0,
        )

    monkeypatch.setattr(
        command_executor_module.subprocess,
        "run",
        completed_with_retained_secrets,
    )
    outcome = bridge.call_tool(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="windows_command_execute",
        arguments={"command_text": "Write-Output synthetic-safe-output"},
    )

    combined = b"\n".join(_tree_bytes(case_a.case_dir_abs).values())
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False).encode()
    assert prior_secret.encode() not in combined
    assert current_secret.encode() not in combined
    assert prior_secret.encode() not in serialized
    assert current_secret.encode() not in serialized


def test_command_preview_redacts_known_secret_across_head_gap_tail_boundaries(
    tmp_path: Path,
):
    secret = "minimax-boundary-secret-0123456789"
    raw = (b"H" * 990) + secret.encode("utf-8")
    raw += b"T" * (2_001 - len(raw))
    output_path = tmp_path / "boundary.stdout.txt"
    output_path.write_bytes(raw)
    original_sha256 = sha256(raw).hexdigest()

    preview = build_command_output_preview(output_path, (secret,))

    combined = preview["head"] + preview["tail"]
    assert preview["byte_count"] == len(raw)
    assert preview["truncated"] is True
    assert "[secret]" in preview["head"]
    assert "[secret]" in preview["tail"]
    assert secret not in combined
    assert secret[:10] not in preview["head"]
    assert secret[-10:] not in preview["tail"]
    assert len(preview["head"]) <= 1_000
    assert len(preview["tail"]) <= 1_000
    assert sha256(output_path.read_bytes()).hexdigest() == original_sha256


def test_command_preview_redacts_cross_edge_system_assignments_but_keeps_customer_values(
    tmp_path: Path,
):
    customer_line = b"password=customer-owned token=customer-token\n"
    head_prefix = customer_line + (b"H" * (990 - len(customer_line)))
    head_assignment = b"MiniMax_API_KEY=head-boundary-system-secret\n"
    tail_assignment = b"TRACEUSB_MCP_CAPABILITY=tail-boundary-system-secret\n"
    tail_visible = tail_assignment[10:] + customer_line
    tail_visible += b"T" * (1_000 - len(tail_visible))
    raw = (
        head_prefix
        + head_assignment
        + (b"M" * 40_000)
        + b"\n"
        + tail_assignment[:10]
        + tail_visible
    )
    output_path = tmp_path / "assignments.stdout.txt"
    output_path.write_bytes(raw)

    preview = build_command_output_preview(output_path)

    combined = preview["head"] + preview["tail"]
    assert "MiniMax_API_KEY" not in combined
    assert "head-boundary-system-secret" not in combined
    assert "TRACEUSB_MCP_CAPABILITY" not in combined
    assert "tail-boundary-system-secret" not in combined
    assert "password=customer-owned token=customer-token" in combined
    assert len(preview["head"]) <= 1_000
    assert len(preview["tail"]) <= 1_000


def test_command_preview_fails_closed_for_extremely_long_known_secret(tmp_path: Path):
    secret = "extreme-secret-" + ("S" * (32 * 1_024))
    raw = b"customer password remains raw\n" + secret.encode("utf-8")
    output_path = tmp_path / "extreme.stdout.txt"
    output_path.write_bytes(raw)

    preview = build_command_output_preview(output_path, (secret,))

    assert preview == {
        "byte_count": len(raw),
        "encoding": "utf-8-errors-replace",
        "truncated": True,
        "head": "[secret]",
        "tail": "[secret]",
    }
    assert output_path.read_bytes() == raw


def test_command_preview_uses_bounded_stream_reads_instead_of_path_read_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    output_path = tmp_path / "bounded.stdout.txt"
    output_path.write_bytes((b"head\n" * 8_000) + (b"tail\n" * 8_000))

    def reject_read_bytes(_path: Path) -> bytes:
        raise AssertionError("command preview must not call Path.read_bytes()")

    monkeypatch.setattr(Path, "read_bytes", reject_read_bytes)

    preview = build_command_output_preview(output_path)

    assert preview["truncated"] is True
    assert len(preview["head"]) <= 1_000
    assert len(preview["tail"]) <= 1_000


def test_multibyte_command_preview_does_not_duplicate_overlapping_windows(
    tmp_path: Path,
):
    output_path = tmp_path / "multibyte.stdout.txt"
    text = "客" * 700
    output_path.write_bytes(text.encode("utf-8"))

    preview = build_command_output_preview(output_path)

    assert preview["byte_count"] == 2_100
    assert preview["truncated"] is True
    assert preview["head"] == text
    assert preview["tail"] == ""


def test_stateless_streamable_http_mcp_lifecycle_and_structured_tool_result(tmp_path: Path):
    _runtime, _case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    app = create_internal_agent_mcp_app(bridge)
    client = TestClient(app, client=("127.0.0.1", 51234))
    headers = {
        "Authorization": f"Bearer {grant_a.capability}",
        "X-TraceUSB-Runtime-Instance": RUNTIME_A,
        "Accept": "text/event-stream, application/json",
    }

    initialized = client.post(
        "/internal/agent/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "codex-mcp-client", "version": "1.0"},
            },
        },
    )
    assert initialized.status_code == 200
    assert initialized.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in initialized.headers
    assert initialized.json()["result"]["protocolVersion"] == "2025-06-18"

    protocol_headers = {**headers, "MCP-Protocol-Version": "2025-06-18"}
    notification = client.post(
        "/internal/agent/mcp",
        headers=protocol_headers,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notification.status_code == 202
    tools = client.post(
        "/internal/agent/mcp",
        headers=protocol_headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    assert tools.status_code == 200
    assert [item["name"] for item in tools.json()["result"]["tools"]] == [
        "case_status_read",
        "windows_command_execute",
    ]
    called = client.post(
        "/internal/agent/mcp",
        headers=protocol_headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "case_status_read", "arguments": {}},
        },
    )
    assert called.status_code == 200
    result = called.json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["schema_version"] == "traceusb.tool_outcome.v1"
    assert result["structuredContent"]["status"] == "completed"
    assert TraceUSBToolOutcomeV1.model_validate_json(
        json.dumps(result["structuredContent"]),
        strict=True,
    ).model_dump(mode="json") == result["structuredContent"]


def test_mcp_request_observer_receives_model_hidden_runtime_call_metadata(
    tmp_path: Path,
):
    _runtime, _case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    observed: list[tuple[str, dict]] = []
    app = create_internal_agent_mcp_app(
        bridge,
        request_observer=lambda method, params: observed.append((method, params)),
    )
    client = TestClient(app, client=("127.0.0.1", 51234))

    response = client.post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "case_status_read",
                "arguments": {},
                "_meta": {
                    "threadId": "thread-exact",
                    "x-codex-turn-metadata": {
                        "thread_id": "thread-exact",
                        "turn_id": "turn-exact",
                    },
                    "traceusb/runtimeCallId": "call-exact",
                },
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["result"]["isError"] is False
    assert observed == [
        (
            "tools/call",
            {
                "name": "case_status_read",
                "arguments": {},
                "_meta": {
                    "threadId": "thread-exact",
                    "x-codex-turn-metadata": {
                        "thread_id": "thread-exact",
                        "turn_id": "turn-exact",
                    },
                    "traceusb/runtimeCallId": "call-exact",
                },
            },
        )
    ]


def test_mcp_auth_happens_before_json_parsing_and_remote_clients_are_rejected(tmp_path: Path):
    _runtime, _case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    app = create_internal_agent_mcp_app(bridge)
    local = TestClient(app, client=("127.0.0.1", 51234))

    missing_auth = local.post(
        "/internal/agent/mcp",
        headers={"Content-Type": "application/json"},
        content="not-json",
    )
    assert missing_auth.status_code == 401
    assert "not-json" not in missing_auth.text
    remote = TestClient(app, client=("192.0.2.10", 51234)).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert remote.status_code == 403


@pytest.mark.parametrize(
    "origin",
    [None, "http://127.0.0.1:8765", "https://localhost", "http://[::1]:8765"],
)
def test_mcp_origin_policy_allows_absent_or_loopback_origin_without_side_effect(
    tmp_path: Path,
    origin: str | None,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)
    headers = {
        "Authorization": f"Bearer {grant_a.capability}",
        "X-TraceUSB-Runtime-Instance": RUNTIME_A,
        "Accept": "text/event-stream, application/json",
        "MCP-Protocol-Version": "2025-06-18",
    }
    if origin is not None:
        headers["Origin"] = origin

    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 20, "method": "tools/list", "params": {}},
    )

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["result"]["tools"]] == [
        "case_status_read",
        "windows_command_execute",
    ]
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


@pytest.mark.parametrize(
    "origin",
    [
        "https://example.com",
        "null",
        "not-an-origin",
        "http://127.0.0.1/path",
        "http://127.0.0.1:bad",
        "http://127.0.0.1:",
        "http://user@127.0.0.1",
        "http://localhost?",
    ],
)
def test_mcp_origin_policy_rejects_remote_or_malformed_origin_before_side_effect(
    tmp_path: Path,
    origin: str,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)

    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
            "Origin": origin,
        },
        json={
            "jsonrpc": "2.0",
            "id": 21,
            "method": "tools/call",
            "params": {
                "name": "windows_command_execute",
                "arguments": {"command_text": "Write-Output must-not-run"},
            },
        },
    )

    assert response.status_code == 403
    assert response.json() == {"error": "origin_not_allowed"}
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


@pytest.mark.parametrize(
    "method",
    [
        "notifications/initialized",
        "notifications/cancelled",
        "notifications/progress",
        "notifications/traceusb-unknown",
    ],
)
def test_all_valid_notifications_return_empty_202_without_side_effect(
    tmp_path: Path,
    method: str,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)

    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={"jsonrpc": "2.0", "method": method, "params": {}},
    )

    assert response.status_code == 202
    assert response.content == b""
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


@pytest.mark.parametrize(
    "method",
    ["notifications/initialized", "notifications/cancelled", "notifications/progress"],
)
def test_notification_with_id_remains_invalid_request_without_side_effect(
    tmp_path: Path,
    method: str,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)

    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={"jsonrpc": "2.0", "id": 22, "method": method, "params": {}},
    )

    assert response.status_code == 200
    assert response.json() == {
        "jsonrpc": "2.0",
        "id": 22,
        "error": {"code": -32600, "message": "Invalid Request"},
    }
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


def test_sync_tool_handler_runs_off_event_loop_and_notification_remains_live(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, _case_a, _case_b, _sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    entered = threading.Event()
    release = threading.Event()
    entered_at: list[float] = []

    def blocking_call_tool(*_args, **_kwargs):
        entered_at.append(time.monotonic())
        entered.set()
        if not release.wait(timeout=5):
            raise TimeoutError("synthetic Tool handler was not released")
        return ToolOutcome(
            status="completed",
            summary="synthetic threaded Tool result",
        )

    monkeypatch.setattr(bridge, "call_tool", blocking_call_tool)
    app = create_internal_agent_mcp_app(bridge)
    headers = {
        "Authorization": f"Bearer {grant_a.capability}",
        "X-TraceUSB-Runtime-Instance": RUNTIME_A,
        "Accept": "text/event-stream, application/json",
        "MCP-Protocol-Version": "2025-06-18",
    }

    async def exercise() -> None:
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 51234))
        watchdog = threading.Timer(3, release.set)
        watchdog.start()
        tool_task = None
        try:
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://traceusb.internal",
            ) as client:
                tool_task = asyncio.create_task(
                    client.post(
                        "/internal/agent/mcp",
                        headers=headers,
                        json={
                            "jsonrpc": "2.0",
                            "id": 23,
                            "method": "tools/call",
                            "params": {
                                "name": "case_status_read",
                                "arguments": {},
                            },
                        },
                    )
                )
                assert await asyncio.to_thread(entered.wait, 1)
                assert time.monotonic() - entered_at[0] < 1

                notification = await asyncio.wait_for(
                    client.post(
                        "/internal/agent/mcp",
                        headers=headers,
                        json={
                            "jsonrpc": "2.0",
                            "method": "notifications/cancelled",
                            "params": {"requestId": 23},
                        },
                    ),
                    timeout=1,
                )
                assert notification.status_code == 202
                assert notification.content == b""

                release.set()
                tool_response = await asyncio.wait_for(tool_task, timeout=2)
                assert tool_response.status_code == 200
                assert tool_response.json()["result"]["isError"] is False
        finally:
            release.set()
            watchdog.cancel()
            if tool_task is not None and not tool_task.done():
                await tool_task

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "payload",
    [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": []},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": ""},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": 0},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": False},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": None},
        {"jsonrpc": "2.0", "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": None, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": True, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 2**53 + 1, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 1, "method": "x" * 257, "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "notifications/initialized",
            "params": {},
        },
    ],
)
def test_jsonrpc_framing_rejects_malformed_params_ids_and_notifications(
    tmp_path: Path,
    payload: dict,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)
    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json=payload,
    )

    assert response.status_code == 200
    assert response.json()["error"]["code"] == -32600
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


def test_oversized_tool_name_is_invalid_params_without_http_500_or_side_effect(
    tmp_path: Path,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)
    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "x" * 257, "arguments": {}},
        },
    )

    assert response.status_code == 200
    assert response.json()["error"]["code"] == -32602
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("resources/list", {}),
        ("resources/templates/list", {}),
        ("resources/read", {"uri": "traceusb://must-not-read"}),
    ],
)
def test_internal_mcp_declares_no_resources_and_resource_methods_have_no_side_effect(
    tmp_path: Path,
    method: str,
    params: dict,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)
    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={"jsonrpc": "2.0", "id": 13, "method": method, "params": params},
    )

    assert response.status_code == 200
    assert response.json() == {
        "jsonrpc": "2.0",
        "id": 13,
        "error": {"code": -32601, "message": "Method not found"},
    }
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


@pytest.mark.parametrize("method", ["tools/list", "tools/call"])
def test_capability_rotation_between_http_preauth_and_dispatch_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    before = _tree_bytes(case_a.case_dir_abs)
    original_authorize = bridge.authorize_session
    calls = 0

    def authorize_then_revoke(capability: str, *, runtime_instance_id: str):
        nonlocal calls
        binding = original_authorize(
            capability,
            runtime_instance_id=runtime_instance_id,
        )
        calls += 1
        if calls == 1:
            sessions.revoke(grant_a.session_id)
        return binding

    monkeypatch.setattr(bridge, "authorize_session", authorize_then_revoke)
    params = (
        {}
        if method == "tools/list"
        else {
            "name": "windows_command_execute",
            "arguments": {"command_text": "Write-Output must-not-run"},
        }
    )
    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={"jsonrpc": "2.0", "id": 10, "method": method, "params": params},
    )

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_capability"}
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 0
    assert _tree_bytes(case_a.case_dir_abs) == before


def test_command_exception_reports_possible_side_effects_as_outcome_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)

    def fail_audit(*_args, **_kwargs):
        raise OSError("synthetic audit failure")

    monkeypatch.setattr("app.services.command_executor.append_audit_event", fail_audit)
    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "windows_command_execute",
                "arguments": {"command_text": "Write-Output partial-side-effect"},
            },
        },
    )

    assert response.status_code == 200
    result = response.json()["result"]
    structured = result["structuredContent"]
    assert result["isError"] is True
    assert structured["status"] == "outcome_unknown"
    assert structured["error_code"] == "tool_outcome_unknown"
    assert structured["side_effects"] == {
        "writes_files": True,
        "writes_case_db": True,
        "writes_audit": True,
        "executes_command": True,
        "calls_llm": False,
    }
    assert len(list((case_a.case_dir_abs / "evidence" / "commands").glob("CMD-AGENT-*"))) == 3
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 1
    assert sessions.snapshot(grant_a.session_id).in_flight_steps == 0


def test_concurrent_domain_call_is_blocked_without_reserving_or_writing(
    tmp_path: Path,
):
    _runtime, case_a, _case_b, sessions, bridge, grant_a, _grant_b = _setup(tmp_path)
    reservation = sessions.reserve_tool_step(
        grant_a.capability,
        runtime_instance_id=RUNTIME_A,
        tool_name="case_status_read",
    )
    before = _tree_bytes(case_a.case_dir_abs)

    response = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    ).post(
        "/internal/agent/mcp",
        headers={
            "Authorization": f"Bearer {grant_a.capability}",
            "X-TraceUSB-Runtime-Instance": RUNTIME_A,
            "Accept": "text/event-stream, application/json",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {
                "name": "windows_command_execute",
                "arguments": {"command_text": "Write-Output must-not-run"},
            },
        },
    )

    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["status"] == "blocked"
    assert result["structuredContent"]["error_code"] == "session_busy"
    assert sessions.snapshot(grant_a.session_id).steps_reserved == 1
    assert _tree_bytes(case_a.case_dir_abs) == before
    sessions.complete_tool_step(reservation.session_id)
