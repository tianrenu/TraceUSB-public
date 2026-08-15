from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, EvidenceRecord, GraphEdgeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.field_mapping import FieldMappingRequest, apply_field_mapping
from app.services.log_import import import_evidence_path
from app.services.nat_trace import EvidenceRows, NatTraceOptions, correlate_nat_rows, run_nat_trace


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2]
    / "samples"
    / "scenarios"
    / "multi-hop-trace-001"
)


FIREWALL_ROW = {
    "event_time": "2026-06-24 02:14:31",
    "timezone": "+08:00",
    "device_name": "FW-EDGE-01",
    "src_ip": "10.10.0.1",
    "src_port": "49812",
    "dst_ip": "203.0.113.23",
    "dst_port": "443",
    "protocol": "TCP",
    "action": "allow",
    "nat_src_ip": "203.0.113.10",
    "raw_message": "ALLOW TCP 10.10.0.1:49812 -> 203.0.113.23:443",
}

NAT_ROW = {
    "event_time": "2026-06-24 02:14:31",
    "timezone": "+08:00",
    "router_name": "RTR-HQ-EDGE",
    "inside_local_ip": "192.168.50.23",
    "inside_local_port": "53544",
    "inside_global_ip": "10.10.0.1",
    "inside_global_port": "49812",
    "outside_global_ip": "203.0.113.23",
    "outside_global_port": "443",
    "protocol": "TCP",
    "action": "create",
    "raw_message": "NAT CREATE 192.168.50.23:53544 via 10.10.0.1:49812",
}

DHCP_ROW = {
    "lease_time": "2026-06-24 02:00:00",
    "timezone": "+08:00",
    "ip": "192.168.50.23",
    "hostname": "WIN-FIN-023",
    "mac": "00-15-5D-50-23-01",
    "user": "finance01",
    "department": "Finance",
    "asset_owner": "Finance Endpoint Team",
}


def rows(evidence_id: str, source_type: str, items: list[dict[str, str]]) -> EvidenceRows:
    return EvidenceRows(evidence_id=evidence_id, source_type=source_type, rows=items)


def load_demo_case(client: TestClient, case_id: str = "CASE-20260624-nattrace"):
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "NAT Trace Demo",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200
    return response.json()


def test_nat_trace_loads_normalized_mapping_artifact_with_source_evidence_lineage(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260624-natmap",
        "NAT Trace Mapping Case",
        "Synthetic Lab",
    )
    firewall = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "15_boundary_firewall_vendor_alt.csv",
        "generic_log",
    )
    router = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "05_router_nat.csv",
        "router_nat",
    )
    dhcp = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "06_dhcp_inventory.csv",
        "dhcp_inventory",
    )
    apply_field_mapping(
        runtime,
        case.case_id,
        FieldMappingRequest(
            evidence_id=firewall.evidence_id,
            target_source_type="firewall_log",
            column_map={
                "event_time": "事件时间",
                "protocol": "协议",
                "src_ip": "源地址",
                "src_port": "源端口",
                "dst_ip": "目的地址",
                "dst_port": "目的端口",
                "nat_src_ip": "NAT后地址",
            },
            constants={"timezone": "+08:00"},
            time_format="%Y/%m/%d %H:%M:%S",
        ),
    )

    result = run_nat_trace(
        runtime,
        case.case_id,
        NatTraceOptions(
            foreign_ioc="203.0.113.23",
            public_egress_ip="203.0.113.10",
            router_interface="10.10.0.1",
        ),
    )

    assert len(result["matches"]) == 1
    match = result["matches"][0]
    assert match["confidence"] == "high"
    assert match["downstream_host_ip"] == "192.168.50.23"
    assert match["evidence_refs"] == [
        firewall.evidence_id,
        router.evidence_id,
        dhcp.evidence_id,
    ]
    assert (
        match["raw_rows"]["observations"][0]["firewall_evidence_id"]
        == firewall.evidence_id
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        evidence_records = session.exec(
            select(EvidenceRecord).order_by(EvidenceRecord.evidence_id)
        ).all()
    assert [record.evidence_id for record in evidence_records] == [
        firewall.evidence_id,
        router.evidence_id,
        dhcp.evidence_id,
    ]
    assert [record.source_type for record in evidence_records] == [
        "generic_log",
        "router_nat",
        "dhcp_inventory",
    ]


def test_nat_trace_commit_uses_mapped_observation_evidence_lineage(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260624-natmap-commit",
        "NAT Trace Mapping Commit Case",
        "Synthetic Lab",
    )
    firewall = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "15_boundary_firewall_vendor_alt.csv",
        "generic_log",
    )
    router = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "05_router_nat.csv",
        "router_nat",
    )
    dhcp = import_evidence_path(
        runtime,
        case.case_id,
        SCENARIO_DIR / "06_dhcp_inventory.csv",
        "dhcp_inventory",
    )
    apply_field_mapping(
        runtime,
        case.case_id,
        FieldMappingRequest(
            evidence_id=firewall.evidence_id,
            target_source_type="firewall_log",
            column_map={
                "event_time": "事件时间",
                "protocol": "协议",
                "src_ip": "源地址",
                "src_port": "源端口",
                "dst_ip": "目的地址",
                "dst_port": "目的端口",
                "nat_src_ip": "NAT后地址",
            },
            constants={"timezone": "+08:00"},
            time_format="%Y/%m/%d %H:%M:%S",
        ),
    )

    result = run_nat_trace(
        runtime,
        case.case_id,
        NatTraceOptions(
            foreign_ioc="203.0.113.23",
            public_egress_ip="203.0.113.10",
            router_interface="10.10.0.1",
            commit=True,
        ),
    )

    assert result["committed"] is True
    with create_session(case.case_dir_abs / "case.db") as session:
        router_edge = session.get(GraphEdgeRecord, "EDGE-ROUTER-DOWNSTREAM")
        hostname_edge = session.get(GraphEdgeRecord, "EDGE-DOWNSTREAM-HOSTNAME")
        completed_nat_task = session.get(
            TaskRecord,
            "TASK-NAT-TRACE-192-168-50-23-COMPLETE",
        )
        host_triage_task = session.get(TaskRecord, "TASK-HOST-TRIAGE-WIN-FIN-023")

    assert router_edge is not None
    assert router_edge.evidence_id == router.evidence_id
    assert hostname_edge is not None
    assert hostname_edge.evidence_id == dhcp.evidence_id
    assert completed_nat_task is not None
    assert completed_nat_task.related_evidence_id == router.evidence_id
    assert host_triage_task is not None
    assert host_triage_task.related_evidence_id == dhcp.evidence_id


def test_nat_trace_propagates_mapping_profile_load_blockers(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260624-mapblock",
        "NAT Trace Mapping Blocker Case",
        "Synthetic Lab",
    )
    mapping_dir = case.case_dir_abs / "config" / "mappings"
    mapping_dir.mkdir(parents=True)
    bad_profile = mapping_dir / "bad-profile.json"
    bad_profile.write_text("{not valid json", encoding="utf-8")

    result = run_nat_trace(runtime, case.case_id, NatTraceOptions())

    blocker = next(
        item
        for item in result["blockers"]
        if item["type"] == "mapping_profile_load_failed"
    )
    assert blocker["severity"] == "warning"
    assert blocker["profile_path"] == str(bad_profile)


def test_nat_trace_correlates_firewall_nat_and_dhcp_rows():
    result = correlate_nat_rows(
        [rows("EV-FW", "firewall_log", [FIREWALL_ROW])],
        [rows("EV-NAT", "router_nat", [NAT_ROW])],
        [rows("EV-DHCP", "dhcp_inventory", [DHCP_ROW])],
        NatTraceOptions(foreign_ioc="203.0.113.23", router_interface="10.10.0.1"),
    )

    assert result["blockers"] == []
    assert len(result["matches"]) == 1
    match = result["matches"][0]
    assert match["confidence"] == "high"
    assert match["downstream_host_ip"] == "192.168.50.23"
    assert match["hostname"] == "WIN-FIN-023"
    assert match["evidence_refs"] == ["EV-FW", "EV-NAT", "EV-DHCP"]
    assert match["raw_rows"]["observations"][0]["firewall"]["raw_message"].startswith("ALLOW")


def test_nat_trace_no_nat_match_returns_blocker_not_false_conclusion():
    shifted_nat = {**NAT_ROW, "inside_global_port": "49999"}

    result = correlate_nat_rows(
        [rows("EV-FW", "firewall_log", [FIREWALL_ROW])],
        [rows("EV-NAT", "router_nat", [shifted_nat])],
        [rows("EV-DHCP", "dhcp_inventory", [DHCP_ROW])],
        NatTraceOptions(foreign_ioc="203.0.113.23", router_interface="10.10.0.1"),
    )

    assert result["matches"] == []
    assert any(blocker["type"] == "router_nat_no_match" for blocker in result["blockers"])


def test_nat_trace_missing_dhcp_still_identifies_downstream_ip_with_enrichment_blocker():
    result = correlate_nat_rows(
        [rows("EV-FW", "firewall_log", [FIREWALL_ROW])],
        [rows("EV-NAT", "router_nat", [NAT_ROW])],
        [],
        NatTraceOptions(foreign_ioc="203.0.113.23", router_interface="10.10.0.1"),
    )

    assert len(result["matches"]) == 1
    assert result["matches"][0]["downstream_host_ip"] == "192.168.50.23"
    assert result["matches"][0]["hostname"] == ""
    assert any(blocker["type"] == "missing_dhcp_inventory" for blocker in result["blockers"])


def test_nat_trace_multiple_downstream_hosts_are_ambiguous():
    second_firewall = {**FIREWALL_ROW, "src_port": "50002"}
    second_nat = {
        **NAT_ROW,
        "inside_local_ip": "192.168.50.81",
        "inside_local_port": "54101",
        "inside_global_port": "50002",
    }

    result = correlate_nat_rows(
        [rows("EV-FW", "firewall_log", [FIREWALL_ROW, second_firewall])],
        [rows("EV-NAT", "router_nat", [NAT_ROW, second_nat])],
        [rows("EV-DHCP", "dhcp_inventory", [DHCP_ROW])],
        NatTraceOptions(foreign_ioc="203.0.113.23", router_interface="10.10.0.1"),
    )

    assert len(result["matches"]) == 2
    assert {match["confidence"] for match in result["matches"]} == {"ambiguous"}
    assert any(
        blocker["type"] == "ambiguous_downstream_hosts" for blocker in result["blockers"]
    )


def test_nat_trace_time_window_excludes_stale_mapping():
    stale_nat = {**NAT_ROW, "event_time": "2026-06-24 02:30:31"}

    result = correlate_nat_rows(
        [rows("EV-FW", "firewall_log", [FIREWALL_ROW])],
        [rows("EV-NAT", "router_nat", [stale_nat])],
        [rows("EV-DHCP", "dhcp_inventory", [DHCP_ROW])],
        NatTraceOptions(time_window_minutes=5),
    )

    assert result["matches"] == []
    assert any(blocker["type"] == "router_nat_no_match" for blocker in result["blockers"])


def test_nat_trace_api_preview_and_commit_updates_tasks_and_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client)

    preview = client.post(
        "/api/cases/CASE-20260624-nattrace/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "time_window_minutes": 5,
            "commit": False,
        },
    )
    assert preview.status_code == 200
    preview_payload = preview.json()
    assert preview_payload["committed"] is False
    assert preview_payload["matches"][0]["downstream_host_ip"] == "192.168.50.23"

    commit = client.post(
        "/api/cases/CASE-20260624-nattrace/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "commit": True,
        },
    )
    assert commit.status_code == 200
    commit_payload = commit.json()
    assert commit_payload["committed"] is True
    assert "TASK-SCENARIO-ROUTER-NAT-GAP" in commit_payload["completed_task_ids"]

    case_dir = tmp_path / "cases" / "CASE-20260624-nattrace"
    with create_session(case_dir / "case.db") as session:
        waiting_task = session.get(TaskRecord, "TASK-SCENARIO-ROUTER-NAT-GAP")
        assert waiting_task is not None
        assert waiting_task.status == "completed"
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "nat_trace.committed"
            )
        ).all()
        assert audits


def test_nat_trace_api_no_match_commit_creates_blocker_task(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client, "CASE-20260624-natblock")

    response = client.post(
        "/api/cases/CASE-20260624-natblock/nat-trace",
        json={"foreign_ioc": "198.51.100.200", "commit": True},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["matches"] == []
    assert payload["committed"] is False
    assert payload["blocker_committed"] is True

    tasks = client.get("/api/cases/CASE-20260624-natblock/tasks")
    assert tasks.status_code == 200
    assert any(
        task["task_id"] == "TASK-NAT-TRACE-BLOCKED"
        and task["status"] == "waiting_customer"
        for task in tasks.json()["tasks"]
    )


def test_nat_trace_ambiguous_commit_writes_blocker_not_confirmed_edge(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-002/load",
        json={
            "case_id": "CASE-20260628-trace002-nat",
            "case_name": "Trace002 NAT ambiguity",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200

    commit = client.post(
        "/api/cases/CASE-20260628-trace002-nat/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "commit": True,
        },
    )
    assert commit.status_code == 200
    payload = commit.json()
    assert payload["committed"] is False
    assert payload["blocker_committed"] is True
    assert any(
        blocker["type"] == "ambiguous_downstream_hosts"
        for blocker in payload["blockers"]
    )

    graph = client.get("/api/cases/CASE-20260628-trace002-nat/graph")
    assert graph.status_code == 200
    assert not any(
        edge["edge_type"] == "router_nat_maps_to_downstream_host"
        for edge in graph.json()["edges"]
    )

    tasks = client.get("/api/cases/CASE-20260628-trace002-nat/tasks")
    assert tasks.status_code == 200
    assert any(
        task["task_id"] == "TASK-NAT-TRACE-BLOCKED"
        and task["status"] == "waiting_customer"
        for task in tasks.json()["tasks"]
    )


def test_nat_trace_api_errors_and_does_not_expose_minimax_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    load_demo_case(client, "CASE-20260624-nokeynattrace")

    response = client.post(
        "/api/cases/CASE-20260624-nokeynattrace/nat-trace",
        json={"foreign_ioc": "203.0.113.23"},
    )
    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text

    missing = client.post("/api/cases/CASE-20260624-missing/nat-trace", json={})
    assert missing.status_code == 404

    invalid = client.post("/api/cases/not-a-case/nat-trace", json={})
    assert invalid.status_code == 400
