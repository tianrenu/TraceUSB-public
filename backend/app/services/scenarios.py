import json
from dataclasses import asdict
from pathlib import Path

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, utc_now
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_graph import upsert_graph_records, upsert_task_records
from app.services.cases import CaseWorkspace, create_case_workspace, validate_case_id
from app.services.evidence import EvidenceArtifact, import_file_as_evidence, sha256_file
from app.services.importers import load_csv_rows, load_text
from app.services.nat_trace import NatTraceOptions, run_nat_trace
from app.services.progress_notes import render_progress_note


DEFAULT_SCENARIO_CASE_ID = "CASE-20260624-demo"
DEFAULT_SCENARIO_CASE_NAME = "Multi-Hop Trace Demo"
DEFAULT_SCENARIO_CUSTOMER_NAME = "Synthetic Lab"


SCENARIO_FILE_SOURCE_TYPES = {
    "01_bulletin.txt": "bulletin",
    "02_boundary_firewall.csv": "firewall_log",
    "03_asset_inventory.csv": "asset_inventory",
    "04_customer_answer.md": "customer_answer",
    "05_router_nat.csv": "router_nat",
    "06_dhcp_inventory.csv": "dhcp_inventory",
    "07_windows_netstat.csv": "windows_netstat",
    "08_windows_processes.csv": "windows_processes",
    "09_expected_ai_progress_note.md": "ai_progress_note_sample",
    "10_windows_services.json": "windows_services",
    "11_windows_startup_commands.json": "windows_startup_commands",
    "12_windows_run_keys.txt": "windows_run_keys",
    "13_windows_scheduled_tasks.csv": "windows_scheduled_tasks",
    "14_web_access.log": "web_log",
    "15_linux_auth.log": "auth_log",
    "16_linux_processes.txt": "linux_processes",
    "17_linux_network.txt": "linux_network",
    "18_linux_cron.txt": "linux_cron",
    "19_linux_systemd.txt": "linux_systemd",
}

HUMAN_AI_FIELD_SCENARIO_ID = "human-ai-field-ir-001"
HUMAN_AI_FIELD_FILE_SOURCE_TYPES = {
    "01_incident_bulletin.json": "incident_bulletin",
    "02_shared_egress_topology.json": "network_topology",
    "03_historical_evidence_gap.json": "historical_evidence_gap",
    "04_short_window_observation.json": "short_window_observation",
    "05_host_alpha_evidence_loss.json": "field_observation",
    "06_host_bravo_independent_risk.csv": "host_risk_observation",
    "07_host_charlie_query_refinement.json": "query_refinement_history",
    "08_control_validation.csv": "firewall_log",
    "09_final_disposition.json": "investigation_disposition",
    "10_short_window_netstat.csv": "windows_netstat",
    "11_short_window_processes.csv": "windows_process",
    "12_control_nat_trace.csv": "router_nat",
}


SCENARIO_EXPECTED_SUMMARIES = {
    "multi-hop-trace-001": {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "192.168.50.23",
        "hostname": "WIN-FIN-023",
        "suspicious_process": "svhost.exe",
    },
    "multi-hop-trace-002": {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "",
        "hostname": "",
        "suspicious_process": "svhost.exe",
    },
    "multi-hop-trace-003": {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "",
        "hostname": "",
        "suspicious_process": "svhost.exe",
    },
    HUMAN_AI_FIELD_SCENARIO_ID: {
        "foreign_ioc": "203.0.113.77",
        "public_egress_ip": "198.51.100.24",
        "router_interface": "10.77.0.1",
        "downstream_host_ip": "",
        "hostname": "",
        "suspicious_process": "",
        "scenario_kind": "human_ai_field_ir",
    },
}

EXPECTED_CHAIN_SUMMARY = SCENARIO_EXPECTED_SUMMARIES["multi-hop-trace-001"]


def load_builtin_scenario(
    runtime: RuntimePaths,
    scenario_id: str,
    scenario_dir: Path,
    case_id: str | None = None,
    case_name: str = DEFAULT_SCENARIO_CASE_NAME,
    customer_name: str = DEFAULT_SCENARIO_CUSTOMER_NAME,
) -> dict:
    resolved_case_id = case_id or DEFAULT_SCENARIO_CASE_ID
    workspace = create_case_workspace(
        runtime=runtime,
        case_id=resolved_case_id,
        name=case_name,
        customer_name=customer_name,
    )
    scenario_path = scenario_dir.resolve()
    summary = _build_verified_summary(scenario_path)
    evidence = _import_or_reuse_scenario_evidence(runtime, workspace, scenario_path)
    evidence_by_filename = {item.original_filename: item for item in evidence}
    tasks = _upsert_tasks(workspace, evidence_by_filename, summary)
    nat_trace = _scenario_nat_trace(runtime, workspace.case_id, summary)
    graph = _upsert_graph(workspace, evidence_by_filename, nat_trace)
    progress_note = _render_scenario_progress_note(evidence_by_filename, summary, nat_trace)

    append_audit_event(
        workspace.case_dir_abs,
        "scenario.loaded",
        {
            "case_id": workspace.case_id,
            "scenario_id": scenario_id,
            "scenario_path": str(scenario_path),
            "evidence_count": len(evidence),
            "summary": summary,
        },
    )

    return {
        "scenario_id": scenario_id,
        "case": {
            "case_id": workspace.case_id,
            "name": workspace.name,
            "customer_name": workspace.customer_name,
            "case_dir_abs": str(workspace.case_dir_abs),
            "case_dir_rel": workspace.case_dir_rel,
        },
        "summary": summary,
        "evidence": [_evidence_response(item) for item in evidence],
        "tasks": tasks,
        "graph": graph,
        "progress_note": progress_note,
    }


def _build_verified_summary(scenario_dir: Path) -> dict[str, str]:
    if scenario_dir.name == HUMAN_AI_FIELD_SCENARIO_ID:
        return _build_human_ai_field_summary(scenario_dir)
    expected = SCENARIO_EXPECTED_SUMMARIES.get(
        scenario_dir.name, SCENARIO_EXPECTED_SUMMARIES["multi-hop-trace-001"]
    )
    bulletin = load_text(scenario_dir / "01_bulletin.txt")
    firewall_rows = load_csv_rows(scenario_dir / "02_boundary_firewall.csv")
    asset_rows = load_csv_rows(scenario_dir / "03_asset_inventory.csv")
    nat_rows = load_csv_rows(scenario_dir / "05_router_nat.csv")
    dhcp_rows = load_csv_rows(scenario_dir / "06_dhcp_inventory.csv")
    netstat_rows = load_csv_rows(scenario_dir / "07_windows_netstat.csv")
    process_rows = load_csv_rows(scenario_dir / "08_windows_processes.csv")

    _require(expected["foreign_ioc"] in bulletin, "bulletin missing foreign IOC")
    _require(
        expected["public_egress_ip"] in bulletin,
        "bulletin missing public egress IP",
    )
    _require(
        any(
            row.get("src_ip") == expected["router_interface"]
            and row.get("dst_ip") == expected["foreign_ioc"]
            and row.get("nat_src_ip") == expected["public_egress_ip"]
            for row in firewall_rows
        ),
        "firewall log missing IOC hit",
    )
    _require(
        any(
            row.get("ip") == expected["router_interface"]
            and row.get("asset_type") == "router"
            for row in asset_rows
        ),
        "asset inventory missing router interface",
    )
    _require(
        any(
            row.get("inside_global_ip") == expected["router_interface"]
            and row.get("outside_global_ip") == expected["foreign_ioc"]
            for row in nat_rows
        ),
        "router NAT log missing router-to-IOC mapping",
    )
    if expected.get("downstream_host_ip"):
        _require(
            any(
                row.get("inside_local_ip") == expected["downstream_host_ip"]
                and row.get("inside_global_ip") == expected["router_interface"]
                and row.get("outside_global_ip") == expected["foreign_ioc"]
                for row in nat_rows
            ),
            "router NAT log missing downstream host mapping",
        )
        _require(
            any(
                row.get("ip") == expected["downstream_host_ip"]
                and row.get("hostname") == expected["hostname"]
                for row in dhcp_rows
            ),
            "DHCP inventory missing hostname mapping",
        )
        _require(
            any(
                row.get("hostname") == expected["hostname"]
                and row.get("foreign_address") == expected["foreign_ioc"]
                and row.get("process_name") == expected["suspicious_process"]
                for row in netstat_rows
            ),
            "Windows netstat missing suspicious connection",
        )
    else:
        _require(
            len(
                {
                    row.get("inside_local_ip")
                    for row in nat_rows
                    if row.get("inside_global_ip") == expected["router_interface"]
                    and row.get("outside_global_ip") == expected["foreign_ioc"]
                }
            )
            >= 2,
            "ambiguous scenario requires at least two downstream NAT candidates",
        )
    _require(
        any(
            row.get("process_name") == expected["suspicious_process"]
            and row.get("signature_status") == "unsigned"
            for row in process_rows
        ),
        "Windows process list missing unsigned suspicious process",
    )
    return dict(expected)


def _build_human_ai_field_summary(scenario_dir: Path) -> dict[str, str]:
    expected = SCENARIO_EXPECTED_SUMMARIES[HUMAN_AI_FIELD_SCENARIO_ID]
    bulletin = _load_json_object(scenario_dir / "01_incident_bulletin.json")
    topology = _load_json_object(scenario_dir / "02_shared_egress_topology.json")
    evidence_gap = _load_json_object(scenario_dir / "03_historical_evidence_gap.json")
    short_window = _load_json_object(scenario_dir / "04_short_window_observation.json")
    alpha = _load_json_object(scenario_dir / "05_host_alpha_evidence_loss.json")
    bravo_rows = load_csv_rows(scenario_dir / "06_host_bravo_independent_risk.csv")
    charlie = _load_json_object(scenario_dir / "07_host_charlie_query_refinement.json")
    control_rows = load_csv_rows(scenario_dir / "08_control_validation.csv")
    disposition = _load_json_object(scenario_dir / "09_final_disposition.json")
    short_window_netstat_rows = load_csv_rows(
        scenario_dir / "10_short_window_netstat.csv"
    )
    short_window_process_rows = load_csv_rows(
        scenario_dir / "11_short_window_processes.csv"
    )
    control_nat_rows = load_csv_rows(scenario_dir / "12_control_nat_trace.csv")

    _require(
        bulletin.get("public_source_ip") == expected["public_egress_ip"],
        "human field bulletin missing shared public egress",
    )
    _require(
        bulletin.get("destination_ip") == expected["foreign_ioc"]
        and bulletin.get("destination_port") == 443,
        "human field bulletin missing synthetic destination IOC",
    )
    _require(
        topology.get("public_egress_ip") == expected["public_egress_ip"]
        and topology.get("nat_gateway", {}).get("inside_ip")
        == expected["router_interface"],
        "human field topology missing shared NAT gateway",
    )
    hostnames = {
        str(item.get("hostname") or "")
        for item in topology.get("candidate_hosts", [])
        if isinstance(item, dict)
    }
    _require(
        hostnames == {"HOST-ALPHA", "HOST-BRAVO", "HOST-CHARLIE"},
        "human field topology must contain exactly three synthetic candidate hosts",
    )
    _require(
        set(evidence_gap.get("missing_sources", []))
        >= {
            "historical_nat_mapping",
            "historical_session_log",
            "historical_dhcp_lease",
        },
        "human field scenario missing historical Evidence gap",
    )
    _require(
        short_window.get("target") == "203.0.113.77:443"
        and short_window.get("hit_count") == 0
        and bool(short_window.get("known_limitations")),
        "human field scenario missing bounded zero-hit observation",
    )
    _require(
        alpha.get("target") == "HOST-ALPHA"
        and alpha.get("volatile_collection_completed") is False
        and bool(alpha.get("evidence_loss")),
        "human field scenario missing HOST-ALPHA Evidence loss",
    )
    _require(
        any(
            row.get("hostname") == "HOST-BRAVO"
            and row.get("incident_ioc_hit") == "false"
            and row.get("incident_time_linkage") == "false"
            for row in bravo_rows
        ),
        "human field scenario missing independent HOST-BRAVO risk",
    )
    attempts = charlie.get("attempts", [])
    _require(
        len(attempts) == 2
        and attempts[0].get("result_classification") == "false_positive"
        and attempts[1].get("result_classification") == "bounded_no_match",
        "human field scenario missing query refinement history",
    )
    _require(
        any(
            row.get("source_host") == "HOST-CHARLIE"
            and row.get("dst_ip") == expected["foreign_ioc"]
            and row.get("recorded") == "true"
            for row in control_rows
        ),
        "human field scenario missing control validation row",
    )
    _require(
        disposition.get("incident_attribution")
        == "unresolved_due_evidence_gap"
        and disposition.get("confirmed_source_host") is None,
        "human field scenario final disposition must remain unresolved",
    )
    _require(
        len(short_window_netstat_rows) == 1
        and short_window_netstat_rows[0].get("hostname") == "HOST-CHARLIE"
        and short_window_netstat_rows[0].get("foreign_address") == "192.0.2.44"
        and short_window_netstat_rows[0].get("foreign_address")
        != expected["foreign_ioc"],
        "human field scenario missing bounded no-hit netstat analyzer fixture",
    )
    _require(
        len(short_window_process_rows) == 1
        and short_window_process_rows[0].get("hostname") == "HOST-CHARLIE"
        and short_window_process_rows[0].get("pid")
        == short_window_netstat_rows[0].get("pid")
        and short_window_process_rows[0].get("process_name")
        == "normal-agent.exe",
        "human field scenario missing bounded process analyzer fixture",
    )
    _require(
        len(control_nat_rows) == 1
        and control_nat_rows[0].get("inside_local_ip") == "10.77.10.33"
        and control_nat_rows[0].get("inside_global_ip")
        == expected["router_interface"]
        and control_nat_rows[0].get("outside_global_ip")
        == expected["foreign_ioc"],
        "human field scenario missing control NAT analyzer fixture",
    )
    return dict(expected)


def _scenario_nat_trace(
    runtime: RuntimePaths,
    case_id: str,
    summary: dict[str, str],
) -> dict:
    if summary.get("scenario_kind") == "human_ai_field_ir":
        return {
            "schema_version": "traceusb.synthetic_scenario_no_nat_trace.v1",
            "matches": [],
            "blockers": [
                {
                    "type": "historical_nat_session_dhcp_evidence_missing",
                    "message": "Historical NAT/session/DHCP Evidence is unavailable.",
                }
            ],
            "committed": False,
            "advisory": True,
            "confirmed_fact": False,
        }
    return run_nat_trace(
        runtime=runtime,
        case_id=case_id,
        options=NatTraceOptions(
            foreign_ioc=summary["foreign_ioc"],
            public_egress_ip=summary["public_egress_ip"],
            router_interface=summary["router_interface"],
            commit=False,
        ),
    )


def _import_or_reuse_scenario_evidence(
    runtime: RuntimePaths, workspace: CaseWorkspace, scenario_dir: Path
) -> list[EvidenceArtifact]:
    evidence: list[EvidenceArtifact] = []
    source_types = (
        HUMAN_AI_FIELD_FILE_SOURCE_TYPES
        if scenario_dir.name == HUMAN_AI_FIELD_SCENARIO_ID
        else SCENARIO_FILE_SOURCE_TYPES
    )
    for sequence, (filename, source_type) in enumerate(source_types.items(), start=1):
        source_path = scenario_dir / filename
        if not source_path.is_file():
            continue
        evidence.append(
            _import_or_reuse_evidence(
                runtime=runtime,
                workspace=workspace,
                source_path=source_path,
                source_type=source_type,
                sequence=sequence,
            )
        )
    return evidence


def _import_or_reuse_evidence(
    runtime: RuntimePaths,
    workspace: CaseWorkspace,
    source_path: Path,
    source_type: str,
    sequence: int,
) -> EvidenceArtifact:
    case_date = validate_case_id(workspace.case_id)
    evidence_id = f"EV-{case_date}-{sequence:04d}"
    db_path = workspace.case_dir_abs / "case.db"

    with create_session(db_path) as session:
        existing = session.get(EvidenceRecord, evidence_id)
        if existing is not None:
            return _artifact_from_record(existing)

    try:
        return import_file_as_evidence(
            runtime=runtime,
            case_id=workspace.case_id,
            source_path=source_path,
            source_type=source_type,
            sequence=sequence,
        )
    except FileExistsError:
        return _recover_existing_file(runtime, workspace, source_path, source_type, evidence_id)


def _recover_existing_file(
    runtime: RuntimePaths,
    workspace: CaseWorkspace,
    source_path: Path,
    source_type: str,
    evidence_id: str,
) -> EvidenceArtifact:
    stored_path = workspace.case_dir_abs / "evidence" / "raw" / f"{evidence_id}-{source_path.name}"
    if not stored_path.is_file():
        raise FileExistsError(f"Evidence file already exists but cannot be reused: {stored_path}")

    artifact = EvidenceArtifact(
        evidence_id=evidence_id,
        case_id=workspace.case_id,
        source_type=source_type,
        original_filename=source_path.name,
        source_abs_path=str(source_path.resolve()),
        source_rel_path=_source_rel_to_home(runtime, source_path.resolve()),
        stored_abs_path=str(stored_path.resolve()),
        stored_rel_path=runtime.rel_to_home(stored_path).as_posix(),
        sha256=sha256_file(stored_path),
        size=stored_path.stat().st_size,
        imported_at=utc_now().isoformat(),
    )
    with create_session(workspace.case_dir_abs / "case.db") as session:
        session.add(
            EvidenceRecord(
                evidence_id=artifact.evidence_id,
                case_id=artifact.case_id,
                source_type=artifact.source_type,
                original_filename=artifact.original_filename,
                stored_abs_path=artifact.stored_abs_path,
                stored_rel_path=artifact.stored_rel_path,
                sha256=artifact.sha256,
                size=artifact.size,
                parser_status="pending",
                notes=json.dumps(
                    {
                        "source_abs_path": artifact.source_abs_path,
                        "source_rel_path": artifact.source_rel_path,
                        "imported_at": artifact.imported_at,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            )
        )
        session.commit()
    return artifact


def _artifact_from_record(record: EvidenceRecord) -> EvidenceArtifact:
    notes = _notes_json(record.notes)
    stored_path = Path(record.stored_abs_path)
    return EvidenceArtifact(
        evidence_id=record.evidence_id,
        case_id=record.case_id,
        source_type=record.source_type,
        original_filename=record.original_filename,
        source_abs_path=str(notes.get("source_abs_path", "")),
        source_rel_path=notes.get("source_rel_path"),
        stored_abs_path=record.stored_abs_path,
        stored_rel_path=record.stored_rel_path,
        sha256=record.sha256 or (sha256_file(stored_path) if stored_path.is_file() else ""),
        size=record.size,
        imported_at=str(notes.get("imported_at", record.created_at.isoformat())),
    )


def _upsert_tasks(
    workspace: CaseWorkspace,
    evidence_by_filename: dict[str, EvidenceArtifact],
    summary: dict[str, str],
) -> list[dict]:
    if summary.get("scenario_kind") == "human_ai_field_ir":
        return []
    if summary.get("downstream_host_ip"):
        task_defs = [
            {
                "task_id": "TASK-SCENARIO-ROUTER-NAT-GAP",
                "title": "等待客户补充 RTR-HQ-EDGE 路由器 NAT 日志",
                "status": "waiting_customer",
                "priority": 90,
                "blocker_reason": "10.10.0.1 已定位为 router interface，需要客户补充 NAT 日志确认真实下游主机。",
                "related_evidence_id": evidence_by_filename["03_asset_inventory.csv"].evidence_id,
            },
            {
                "task_id": "TASK-SCENARIO-NAT-DHCP-COMPLETE",
                "title": "已完成 NAT/DHCP 关联定位 WIN-FIN-023",
                "status": "completed",
                "priority": 85,
                "blocker_reason": "",
                "related_evidence_id": evidence_by_filename["06_dhcp_inventory.csv"].evidence_id,
            },
            {
                "task_id": "TASK-SCENARIO-HOST-TRIAGE-WIN-FIN-023",
                "title": "对 WIN-FIN-023 执行 Windows Persistence Triage",
                "status": "ready",
                "priority": 95,
                "blocker_reason": "",
                "related_evidence_id": evidence_by_filename["08_windows_processes.csv"].evidence_id,
            },
        ]
    else:
        task_defs = [
            {
                "task_id": "TASK-SCENARIO-ROUTER-NAT-GAP",
                "title": "等待客户确认 RTR-HQ-EDGE 多候选 NAT Trace",
                "status": "waiting_customer",
                "priority": 95,
                "blocker_reason": "NAT Trace 存在多个 downstream host candidates，需要客户补充 DHCP、终端或网络设备日志确认。",
                "related_evidence_id": evidence_by_filename["05_router_nat.csv"].evidence_id,
            },
            {
                "task_id": "TASK-SCENARIO-DHCP-GAP",
                "title": "补充缺失 DHCP lease 以消除 NAT Trace 歧义",
                "status": "waiting_customer",
                "priority": 90,
                "blocker_reason": "multi-hop-trace-002 故意缺失部分 DHCP Evidence，不能把候选主机写成 confirmed fact。",
                "related_evidence_id": evidence_by_filename["06_dhcp_inventory.csv"].evidence_id,
            },
        ]
    return upsert_task_records(workspace.case_dir_abs, workspace.case_id, task_defs)


def _upsert_graph(
    workspace: CaseWorkspace,
    evidence_by_filename: dict[str, EvidenceArtifact],
    nat_trace: dict,
) -> dict[str, list[dict]]:
    if (
        "01_incident_bulletin.json" in evidence_by_filename
        and "02_shared_egress_topology.json" in evidence_by_filename
    ):
        return _upsert_human_ai_field_graph(
            workspace,
            evidence_by_filename,
            SCENARIO_EXPECTED_SUMMARIES[HUMAN_AI_FIELD_SCENARIO_ID],
        )
    nodes = [
        _node("NODE-FOREIGN-IOC", "ClueNode", "203.0.113.23", evidence_by_filename["01_bulletin.txt"]),
        _node("NODE-PUBLIC-EGRESS", "AssetNode", "203.0.113.10", evidence_by_filename["02_boundary_firewall.csv"]),
        _node("NODE-ROUTER-INTERFACE", "AssetNode", "10.10.0.1", evidence_by_filename["03_asset_inventory.csv"]),
        _node("NODE-SUSPICIOUS-PROCESS", "ProcessNode", "svhost.exe", evidence_by_filename["08_windows_processes.csv"]),
    ]
    edges = [
        _edge(
            "EDGE-IOC-PUBLIC-EGRESS",
            "NODE-FOREIGN-IOC",
            "NODE-PUBLIC-EGRESS",
            "ioc_observed_via_public_egress",
            evidence_by_filename["01_bulletin.txt"],
        ),
        _edge(
            "EDGE-PUBLIC-ROUTER",
            "NODE-PUBLIC-EGRESS",
            "NODE-ROUTER-INTERFACE",
            "firewall_nat_maps_to_router_interface",
            evidence_by_filename["02_boundary_firewall.csv"],
        ),
    ]
    match = _first_nat_trace_match(nat_trace)
    if match is not None:
        nodes.append(
            _node_with_evidence_ids(
                "NODE-DOWNSTREAM-HOST",
                "AssetNode",
                match["downstream_host_ip"],
                match["evidence_refs"],
                {
                    "nat_trace": {
                        "confidence": match["confidence"],
                        "matched_observations": match["matched_observations"],
                        "router_interface": match["router_interface"],
                        "foreign_ioc": match["foreign_ioc"],
                        "public_egress_ip": match["public_egress_ip"],
                    }
                },
            )
        )
        edges.append(
            _edge_with_evidence_id(
                "EDGE-ROUTER-DOWNSTREAM",
                "NODE-ROUTER-INTERFACE",
                "NODE-DOWNSTREAM-HOST",
                "router_nat_maps_to_downstream_host",
                _first_evidence_ref(match, evidence_by_filename["05_router_nat.csv"].evidence_id),
            )
        )
        if match.get("hostname"):
            nodes.append(
                _node_with_evidence_ids(
                    "NODE-HOSTNAME",
                    "AssetNode",
                    match["hostname"],
                    match["evidence_refs"],
                    {
                        "ip": match["downstream_host_ip"],
                        "user": match.get("user", ""),
                        "department": match.get("department", ""),
                        "asset_owner": match.get("asset_owner", ""),
                    },
                )
            )
            edges.extend(
                [
                    _edge_with_evidence_id(
                        "EDGE-DOWNSTREAM-HOSTNAME",
                        "NODE-DOWNSTREAM-HOST",
                        "NODE-HOSTNAME",
                        "dhcp_maps_ip_to_hostname",
                        evidence_by_filename["06_dhcp_inventory.csv"].evidence_id,
                    ),
                    _edge(
                        "EDGE-HOST-PROCESS",
                        "NODE-HOSTNAME",
                        "NODE-SUSPICIOUS-PROCESS",
                        "host_runs_process",
                        evidence_by_filename["08_windows_processes.csv"],
                    ),
                ]
            )

    return upsert_graph_records(workspace.case_dir_abs, workspace.case_id, nodes, edges)


def _upsert_human_ai_field_graph(
    workspace: CaseWorkspace,
    evidence_by_filename: dict[str, EvidenceArtifact],
    summary: dict[str, str],
) -> dict[str, list[dict]]:
    bulletin = evidence_by_filename["01_incident_bulletin.json"]
    topology = evidence_by_filename["02_shared_egress_topology.json"]
    nodes = [
        _node("NODE-HF-IOC", "ClueNode", f"{summary['foreign_ioc']}:443", bulletin),
        _node(
            "NODE-HF-SHARED-EGRESS",
            "AssetNode",
            summary["public_egress_ip"],
            topology,
        ),
        _node(
            "NODE-HF-NAT-ATTRIBUTION-QUESTION",
            "QuestionNode",
            "Which historical inside source mapped to the shared egress?",
            evidence_by_filename["03_historical_evidence_gap.json"],
        ),
    ]
    for hostname, filename in (
        ("HOST-ALPHA", "05_host_alpha_evidence_loss.json"),
        ("HOST-BRAVO", "06_host_bravo_independent_risk.csv"),
        ("HOST-CHARLIE", "07_host_charlie_query_refinement.json"),
    ):
        nodes.append(
            _node(
                f"NODE-HF-{hostname}",
                "AssetNode",
                hostname,
                evidence_by_filename[filename],
            )
        )
    edges = [
        _edge(
            "EDGE-HF-EGRESS-OBSERVED-IOC",
            "NODE-HF-SHARED-EGRESS",
            "NODE-HF-IOC",
            "shared_egress_observed_destination",
            bulletin,
        ),
        _edge(
            "EDGE-HF-GAP-BLOCKS-ATTRIBUTION",
            "NODE-HF-NAT-ATTRIBUTION-QUESTION",
            "NODE-HF-SHARED-EGRESS",
            "historical_evidence_gap_blocks_attribution",
            evidence_by_filename["03_historical_evidence_gap.json"],
        ),
    ]
    return upsert_graph_records(workspace.case_dir_abs, workspace.case_id, nodes, edges)


def _render_scenario_progress_note(
    evidence_by_filename: dict[str, EvidenceArtifact],
    summary: dict[str, str],
    nat_trace: dict,
) -> str:
    if summary.get("scenario_kind") == "human_ai_field_ir":
        return _render_human_ai_field_progress_note(evidence_by_filename)
    if not summary.get("downstream_host_ip"):
        candidate_count = len(nat_trace.get("matches") or [])
        return render_progress_note(
            current_progress=(
                "已从通报 IOC 203.0.113.23 回溯到公网出口 203.0.113.10 与路由器接口 "
                f"10.10.0.1，但 NAT Trace 返回 {candidate_count} 个 downstream host candidates。"
            ),
            facts=[
                f"{evidence_by_filename['01_bulletin.txt'].evidence_id} 显示通报 IOC 包含 203.0.113.23 与 203.0.113.10。",
                f"{evidence_by_filename['02_boundary_firewall.csv'].evidence_id} 显示 10.10.0.1 与 203.0.113.23 存在通信。",
                f"{evidence_by_filename['05_router_nat.csv'].evidence_id} 显示至少两个内网主机候选经 10.10.0.1 访问 203.0.113.23。",
            ],
            judgment="当前证据不足以确认唯一下游主机；该场景必须停留在 blocker / waiting_customer。",
            high_confidence_judgments=[],
            hypotheses=[
                "192.168.50.23 与 192.168.60.44 都是 downstream host candidates，需要补充 Evidence 后再确认。"
            ],
            bottlenecks=["当前瓶颈是 NAT Trace 多候选且部分 DHCP lease 缺失。"],
            customer_questions=["请补充缺失 DHCP lease、路由器会话明细或候选主机取证结果。"],
            executed_commands=[],
            new_evidence_ids=[artifact.evidence_id for artifact in evidence_by_filename.values()],
            next_steps=[
                "不要写入 confirmed downstream host edge。",
                "创建 waiting_customer 任务，等待客户补充或人工确认候选主机。",
                "补充证据后重新执行 NAT Trace。",
            ],
        )
    return render_progress_note(
        current_progress=(
            "已从通报 IOC 203.0.113.23 回溯到公网出口 203.0.113.10 与路由器接口 "
            "10.10.0.1，并通过 NAT、DHCP 与 Windows triage 样例定位到 WIN-FIN-023。"
        ),
        facts=[
            f"{evidence_by_filename['01_bulletin.txt'].evidence_id} 显示通报 IOC 包含 203.0.113.23 与 203.0.113.10。",
            f"{evidence_by_filename['02_boundary_firewall.csv'].evidence_id} 显示 10.10.0.1 与 203.0.113.23 存在 HTTPS 通信。",
            f"{evidence_by_filename['05_router_nat.csv'].evidence_id} 显示 192.168.50.23 经 10.10.0.1 访问 203.0.113.23。",
            f"{evidence_by_filename['06_dhcp_inventory.csv'].evidence_id} 显示 192.168.50.23 映射到 WIN-FIN-023。",
        ],
        judgment="WIN-FIN-023 是当前优先取证主机；unsigned svhost.exe 仍需继续验证持久化与文件来源。",
        high_confidence_judgments=[
            (
                f"{evidence_by_filename['02_boundary_firewall.csv'].evidence_id}、"
                f"{evidence_by_filename['05_router_nat.csv'].evidence_id} 与 "
                f"{evidence_by_filename['06_dhcp_inventory.csv'].evidence_id} 共同支持 WIN-FIN-023 作为下游主机。"
            )
        ],
        hypotheses=[
            "WIN-FIN-023 上的 unsigned svhost.exe 可能与异常外联相关，需要进一步采集启动项、计划任务和文件 hash。"
        ],
        bottlenecks=["当前瓶颈是尚未完成 WIN-FIN-023 的 Windows Persistence Triage。"],
        customer_questions=["请确认 WIN-FIN-023 当前是否可进行现场快速取证。"],
        executed_commands=[],
        new_evidence_ids=[artifact.evidence_id for artifact in evidence_by_filename.values()],
        next_steps=[
            "对 WIN-FIN-023 执行 Windows Persistence Triage。",
            "围绕 svhost.exe 采集文件 hash、启动项、计划任务、服务和事件日志。",
            "将后续命令输出继续保存为 Evidence 并关联到当前图谱节点。",
        ],
    )


def _render_human_ai_field_progress_note(
    evidence_by_filename: dict[str, EvidenceArtifact],
) -> str:
    return render_progress_note(
        current_progress=(
            "已将共享公网出口 198.51.100.24 重构为历史 NAT attribution 问题，"
            "并建立 HOST-ALPHA、HOST-BRAVO、HOST-CHARLIE 三个可并行调查分支。"
        ),
        facts=[
            (
                f"{evidence_by_filename['01_incident_bulletin.json'].evidence_id} "
                "记录 synthetic shared-egress communication bulletin。"
            ),
            (
                f"{evidence_by_filename['03_historical_evidence_gap.json'].evidence_id} "
                "记录历史 NAT/session/DHCP Evidence 缺失。"
            ),
            (
                f"{evidence_by_filename['04_short_window_observation.json'].evidence_id} "
                "只记录 bounded five-minute 0-hit observation。"
            ),
        ],
        judgment=(
            "当前 incident attribution 必须保持 unresolved_due_evidence_gap；"
            "不得生成 confirmed source host。"
        ),
        high_confidence_judgments=[],
        hypotheses=[
            "三个候选主机分支可以继续调查，但任何独立风险都不能自动建立历史事件 linkage。"
        ],
        bottlenecks=["历史 NAT/session/DHCP mapping 无法恢复。"],
        customer_questions=[
            "请确认是否存在独立保留的历史 NAT、session 或 DHCP Evidence。"
        ],
        executed_commands=[],
        new_evidence_ids=[
            artifact.evidence_id for artifact in evidence_by_filename.values()
        ],
        next_steps=[
            "创建历史 Evidence gap blocker。",
            "保留 HOST-ALPHA volatile Evidence loss 与 preservation warning。",
            "分别验证 HOST-BRAVO 独立风险和 HOST-CHARLIE query refinement。",
            "以 Finding Coverage 生成 Review 与 Final Report Draft。",
        ],
    )


def _evidence_response(artifact: EvidenceArtifact) -> dict:
    data = asdict(artifact)
    return {
        key: data[key]
        for key in (
            "evidence_id",
            "source_type",
            "original_filename",
            "stored_abs_path",
            "stored_rel_path",
            "sha256",
            "size",
        )
    }


def _node(
    node_id: str, node_type: str, label: str, evidence: EvidenceArtifact
) -> dict:
    return _node_with_evidence_ids(node_id, node_type, label, [evidence.evidence_id])


def _node_with_evidence_ids(
    node_id: str,
    node_type: str,
    label: str,
    evidence_ids: list[str],
    extra_properties: dict | None = None,
) -> dict:
    properties = {"evidence_ids": evidence_ids}
    if extra_properties:
        properties.update(extra_properties)
    return {
        "node_id": node_id,
        "node_type": node_type,
        "label": label,
        "status": "active",
        "properties": properties,
    }


def _edge(
    edge_id: str,
    source_node_id: str,
    target_node_id: str,
    edge_type: str,
    evidence: EvidenceArtifact,
) -> dict:
    return _edge_with_evidence_id(
        edge_id, source_node_id, target_node_id, edge_type, evidence.evidence_id
    )


def _edge_with_evidence_id(
    edge_id: str,
    source_node_id: str,
    target_node_id: str,
    edge_type: str,
    evidence_id: str,
) -> dict:
    return {
        "edge_id": edge_id,
        "source_node_id": source_node_id,
        "target_node_id": target_node_id,
        "edge_type": edge_type,
        "evidence_id": evidence_id,
    }


def _first_nat_trace_match(nat_trace: dict) -> dict | None:
    matches = nat_trace.get("matches") or []
    high_matches = [match for match in matches if match.get("confidence") == "high"]
    if high_matches:
        return high_matches[0]
    return None


def _first_evidence_ref(match: dict, fallback: str) -> str:
    for evidence_id in match.get("evidence_refs", []):
        if "-0005" in evidence_id:
            return evidence_id
    return fallback


def _notes_json(notes: str) -> dict:
    if not notes:
        return {}
    try:
        parsed = json.loads(notes)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _source_rel_to_home(runtime: RuntimePaths, source_abs_path: Path) -> str | None:
    try:
        return runtime.rel_to_home(source_abs_path).as_posix()
    except ValueError:
        return None


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _load_json_object(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Scenario JSON root must be an object: {path.name}")
    return data
