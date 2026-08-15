from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path
from app.services.pcap_protocol_analysis import PcapProtocolAnalysisError
from app.services.tshark_toolpack import TsharkToolPackUnavailable


CASE_ID = "CASE-20260729-PCAP-PROTOCOL-TOOL"


def _runtime_with_capture(tmp_path: Path) -> tuple[RuntimePaths, str]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "PCAP protocol", "Synthetic")
    capture = tmp_path / "capture.pcap"
    capture.write_bytes(b"synthetic packet capture")
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        capture,
        "packet_capture",
    )
    return runtime, imported.evidence_id


def _completed_details(evidence_id: str, tool_call_id: str | None) -> dict:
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
        "tool_pack": {
            "component": "wireshark-tshark",
            "version": "4.6.7",
            "platform": "windows-x64",
            "manifest_sha256": "d" * 64,
            "file_count": 44,
            "total_bytes": 115_217_362,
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
            "items": [
                {
                    "packet_number": 1,
                    "query_names": ["example.test"],
                }
            ],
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
            "total": 1,
            "returned": 1,
            "truncated": False,
            "items": [
                {
                    "kind": "domain",
                    "value": "example.test",
                    "source": "dns.qry.name",
                    "packet_count": 1,
                }
            ],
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


def test_pcap_protocol_manifest_and_input_are_closed(tmp_path: Path) -> None:
    runtime, evidence_id = _runtime_with_capture(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item for item in registry.manifest() if item.name == "pcap_protocol_analyze"
    )

    assert manifest.category.value == "read"
    assert manifest.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": True,
        "calls_llm": False,
    }
    assert set(manifest.input_schema["properties"]) == {
        "evidence_id",
        "packet_start",
        "ip_hints",
        "domain_hints",
        "port_hints",
    }
    registry.validate(
        "pcap_protocol_analyze",
        "1.0.0",
        {
            "evidence_id": evidence_id,
            "packet_start": 20_001,
            "ip_hints": ["203.0.113.23"],
            "domain_hints": ["example.test"],
            "port_hints": [443],
        },
    )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "pcap_protocol_analyze",
            "1.0.0",
            {"evidence_id": evidence_id, "path": r"C:\capture.pcap"},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "pcap_protocol_analyze",
            "1.0.0",
            {"evidence_id": evidence_id, "packet_start": 2},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "pcap_protocol_analyze",
            "1.0.0",
            {"evidence_id": evidence_id, "domain_hints": ["Example.Test"]},
        )


def test_pcap_protocol_completed_projection_is_read_only_and_advisory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, evidence_id = _runtime_with_capture(tmp_path)
    before = {
        "tasks": list_tasks(runtime, CASE_ID),
        "graph": read_graph(runtime, CASE_ID),
        "audits": list_audit_events(runtime, CASE_ID),
        "commands": list_commands(runtime, CASE_ID),
    }
    from app.services import investigation_tools

    calls: list[dict] = []

    def analyze(*_args, **kwargs):
        calls.append(kwargs)
        return _completed_details(
            kwargs["evidence_id"],
            kwargs["source_tool_call_id"],
        )

    monkeypatch.setattr(
        investigation_tools,
        "analyze_pcap_protocol_scoped",
        analyze,
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "pcap_protocol_analyze",
        "1.0.0",
        {
            "evidence_id": evidence_id,
            "domain_hints": ["example.test"],
        },
    )
    outcome = registry.execute(
        "pcap_protocol_analyze",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_tool_call_id="AGTC-PCAP-PROTOCOL",
    )

    assert len(calls) == 1
    assert outcome.status.value == "completed"
    assert outcome.evidence_refs == [evidence_id]
    assert outcome.details["source_tool_call_id"] == "AGTC-PCAP-PROTOCOL"
    assert outcome.details["dns_observations"]["total"] == 1
    assert outcome.details["confirmed_fact"] is False
    assert outcome.side_effects.executes_command is True
    serialized = json.dumps(outcome.details)
    assert "raw packet capture" not in serialized
    assert list_tasks(runtime, CASE_ID) == before["tasks"]
    assert read_graph(runtime, CASE_ID) == before["graph"]
    assert list_audit_events(runtime, CASE_ID) == before["audits"]
    assert list_commands(runtime, CASE_ID) == before["commands"]


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (
            TsharkToolPackUnavailable("tool_pack_unavailable", "raw path"),
            "blocked",
            "tool_pack_unavailable",
        ),
        (
            PcapProtocolAnalysisError(
                "tshark_timeout",
                r"raw C:\customer\capture.pcap",
                stdout_bytes=123,
                stderr_bytes=45,
                partial_rows_discarded=7,
                pack_manifest_sha256="d" * 64,
            ),
            "timed_out",
            "tshark_timeout",
        ),
        (
            PcapProtocolAnalysisError(
                "tshark_output_limit_exceeded",
                "raw stderr",
                stdout_bytes=64 * 1024 * 1024 + 1,
                stderr_bytes=256 * 1024 + 1,
                partial_rows_discarded=20_001,
            ),
            "failed",
            "tshark_output_limit_exceeded",
        ),
    ],
)
def test_pcap_protocol_failures_are_controlled_and_partial_rows_discarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
    status: str,
    code: str,
) -> None:
    runtime, evidence_id = _runtime_with_capture(tmp_path)
    from app.services import investigation_tools

    def analyze(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(
        investigation_tools,
        "analyze_pcap_protocol_scoped",
        analyze,
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "pcap_protocol_analyze",
        "1.0.0",
        {"evidence_id": evidence_id},
    )
    outcome = registry.execute(
        "pcap_protocol_analyze",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_tool_call_id="AGTC-PCAP-PROTOCOL-FAIL",
    )

    assert outcome.status.value == status
    assert outcome.error_code == code
    assert outcome.details["partial_results_returned"] is False
    assert outcome.details["confirmed_fact"] is False
    serialized = json.dumps(outcome.details)
    assert r"C:\\customer" not in serialized
    assert "raw stderr" not in serialized
    assert "raw path" not in serialized
