from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.db.models import AuditEventRecord, EvidenceRecord
from app.db.session import create_session
from app.main import app
from app.services.progress_notes import PROGRESS_NOTE_SECTION_TITLES


def test_import_scenarios_lists_builtin_multi_hop_trace():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(item for item in scenarios if item["id"] == "multi-hop-trace-001")
    assert scenario["path"].endswith("samples/scenarios/multi-hop-trace-001")
    assert scenario["file_count"] >= 9


def test_import_scenarios_lists_trace002_after_generation():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(item for item in scenarios if item["id"] == "multi-hop-trace-002")
    assert scenario["path"].endswith("samples/scenarios/multi-hop-trace-002")
    assert scenario["file_count"] >= 15


def test_import_scenarios_lists_trace003_complex_lab():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(item for item in scenarios if item["id"] == "multi-hop-trace-003")
    assert scenario["path"].endswith("samples/scenarios/multi-hop-trace-003")
    assert scenario["file_count"] >= 21


def test_import_scenarios_lists_human_ai_field_golden_scenario():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(
        item for item in scenarios if item["id"] == "human-ai-field-ir-001"
    )
    assert scenario["path"].endswith(
        "samples/scenarios/human-ai-field-ir-001"
    )
    assert scenario["file_count"] == 15


def test_import_scenario_detail_exposes_trace002_topology_and_golden_metadata():
    response = TestClient(app).get("/api/imports/scenarios/multi-hop-trace-002")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "multi-hop-trace-002"
    assert payload["has_topology"] is True
    assert payload["has_golden_assertions"] is True
    assert payload["topology_rel_path"].endswith(
        "samples/scenarios/multi-hop-trace-002/topology.json"
    )
    assert payload["golden_rel_path"].endswith(
        "samples/scenarios/multi-hop-trace-002/golden_assertions.json"
    )
    assert payload["golden_summary"]["expected_result"] == "ambiguous_blocker"
    assert payload["golden_summary"]["nat_preview_expected_match_count"] == 2
    assert payload["golden_summary"]["nat_preview_required_blockers"] == [
        "ambiguous_downstream_hosts"
    ]
    assert payload["golden_summary"]["nat_commit_expected_committed"] is False
    assert payload["golden_summary"]["nat_commit_expected_blocker_committed"] is True
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert any(item["name"] == "golden_assertions.json" for item in payload["files"])


def test_import_scenario_detail_exposes_trace003_complex_golden_metadata():
    response = TestClient(app).get("/api/imports/scenarios/multi-hop-trace-003")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "multi-hop-trace-003"
    assert payload["has_topology"] is True
    assert payload["has_golden_assertions"] is True
    assert payload["golden_summary"]["expected_result"] == "complex_cross_type_blocker"
    assert payload["golden_summary"]["web_log_analysis"]["expected_hypothesis_types"] == [
        "web_auth_candidate_path"
    ]
    assert "linux_suspicious_process_path" in payload["golden_summary"][
        "linux_triage_analysis"
    ]["expected_finding_types"]
    assert payload["golden_summary"]["negative_assertions"][
        "no_confirmed_compromise"
    ] is True
    assert any(item["name"] == "14_web_access.log" for item in payload["files"])
    assert any(item["name"] == "19_linux_systemd.txt" for item in payload["files"])


def test_import_scenario_detail_exposes_human_field_golden_metadata():
    response = TestClient(app).get(
        "/api/imports/scenarios/human-ai-field-ir-001"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "human-ai-field-ir-001"
    assert payload["has_topology"] is True
    assert payload["has_golden_assertions"] is True
    assert payload["golden_summary"]["expected_result"] == (
        "unresolved_due_evidence_gap"
    )
    assert payload["golden_summary"]["golden_acceptance_count"] == 12
    assert len(payload["golden_summary"]["expected_findings"]) == 4
    assert len(payload["golden_summary"]["required_source_types"]) == 12
    assert payload["side_effects"]["calls_llm"] is False
    assert payload["side_effects"]["executes_commands"] is False
    assert any(
        item["name"] == "04_short_window_observation.json"
        for item in payload["files"]
    )


def test_import_scenario_detail_returns_404_for_unknown_scenario():
    response = TestClient(app).get("/api/imports/scenarios/not-a-real-scenario")

    assert response.status_code == 404


def test_verify_trace002_scenario_endpoint_uses_isolated_cleanup_case(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-002/verify",
        json={
            "case_id": "CASE-20260630-VERIFY-trace002-api",
            "keep_case": False,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "multi-hop-trace-002"
    assert payload["case_id"] == "CASE-20260630-VERIFY-trace002-api"
    assert payload["status"] == "passed"
    assert payload["nat_preview_match_count"] == 2
    assert payload["nat_commit_committed"] is False
    assert payload["nat_commit_blocker_committed"] is True
    assert payload["no_confirmed_downstream_host_edge"] is True
    assert payload["cleanup_completed"] is True
    assert payload["verification_case_retained"] is False
    assert payload["side_effects"]["writes_active_case"] is False
    assert not (tmp_path / "cases" / "CASE-20260630-VERIFY-trace002-api").exists()


def test_verify_human_field_scenario_endpoint_uses_isolated_cleanup_case(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260726-VERIFY-HF-API"

    response = client.post(
        "/api/imports/scenarios/human-ai-field-ir-001/verify",
        json={"case_id": case_id, "keep_case": False},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "human-ai-field-ir-001"
    assert payload["case_id"] == case_id
    assert payload["status"] == "passed"
    assert payload["golden_assertion_count"] == 12
    assert payload["golden_assertion_passed_count"] == 12
    assert payload["unresolved_attribution_terminal"] is True
    assert payload["no_confirmed_source_host"] is True
    assert payload["durable_reopen_can_continue"] is True
    assert payload["review_final_boundary_passed"] is True
    assert payload["query_refinement_durable"] is True
    assert payload["runtime_tool_call_count"] == 10
    assert payload["cleanup_completed"] is True
    assert payload["verification_case_retained"] is False
    assert payload["side_effects"]["writes_active_case"] is False
    assert payload["side_effects"]["calls_llm"] is False
    assert payload["side_effects"]["executes_commands"] is False
    assert not (tmp_path / "cases" / case_id).exists()


def test_load_builtin_scenario_creates_case_evidence_tasks_graph_and_progress_note(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": "CASE-20260624-scenario",
            "case_name": "Multi-Hop Trace Demo Test",
            "customer_name": "Synthetic Lab Test",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "multi-hop-trace-001"
    assert payload["case"]["case_id"] == "CASE-20260624-scenario"
    assert payload["summary"] == {
        "foreign_ioc": "203.0.113.23",
        "public_egress_ip": "203.0.113.10",
        "router_interface": "10.10.0.1",
        "downstream_host_ip": "192.168.50.23",
        "hostname": "WIN-FIN-023",
        "suspicious_process": "svhost.exe",
    }

    evidence = payload["evidence"]
    assert len(evidence) >= 9
    source_types = {item["source_type"] for item in evidence}
    assert {
        "bulletin",
        "firewall_log",
        "asset_inventory",
        "customer_answer",
        "router_nat",
        "dhcp_inventory",
        "windows_netstat",
        "windows_processes",
        "ai_progress_note_sample",
    }.issubset(source_types)

    for item in evidence:
        assert item["evidence_id"].startswith("EV-20260624-")
        assert len(item["sha256"]) == 64
        assert item["size"] > 0
        assert Path(item["stored_abs_path"]).is_file()
        assert item["stored_rel_path"].startswith(
            "cases/CASE-20260624-scenario/evidence/raw/"
        )

    case_dir = tmp_path / "cases" / "CASE-20260624-scenario"
    with create_session(case_dir / "case.db") as session:
        db_evidence = session.exec(select(EvidenceRecord)).all()
        assert len(db_evidence) == len(evidence)
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "scenario.loaded"
            )
        ).all()
        assert len(audits) == 1
        assert audits[0].case_id == "CASE-20260624-scenario"

    waiting_tasks = [
        task for task in payload["tasks"] if task["status"] == "waiting_customer"
    ]
    assert waiting_tasks
    assert "NAT" in waiting_tasks[0]["blocker_reason"]
    host_tasks = [
        task
        for task in payload["tasks"]
        if task["status"] in {"ready", "completed"} and "WIN-FIN-023" in task["title"]
    ]
    assert host_tasks

    graph = payload["graph"]
    node_labels = {node["label"] for node in graph["nodes"]}
    assert {"203.0.113.23", "10.10.0.1", "192.168.50.23", "svhost.exe"}.issubset(
        node_labels
    )
    assert any(edge.get("evidence_id") for edge in graph["edges"])

    progress_note = payload["progress_note"]
    for section in PROGRESS_NOTE_SECTION_TITLES:
        assert section in progress_note
    assert "WIN-FIN-023" in progress_note
    assert "当前瓶颈" in progress_note
    assert "EV-20260624-" in progress_note


def test_load_trace002_scenario_creates_ambiguous_fixture_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-002/load",
        json={
            "case_id": "CASE-20260628-trace002-api",
            "case_name": "Trace002 Ambiguous NAT",
            "customer_name": "Synthetic Lab",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "multi-hop-trace-002"
    assert payload["summary"]["foreign_ioc"] == "203.0.113.23"
    assert payload["summary"]["public_egress_ip"] == "203.0.113.10"
    assert payload["summary"]["router_interface"] == "10.10.0.1"

    source_types = {item["source_type"] for item in payload["evidence"]}
    assert {
        "firewall_log",
        "router_nat",
        "dhcp_inventory",
        "windows_netstat",
        "windows_processes",
    }.issubset(source_types)
    assert not any(
        edge["edge_type"] == "router_nat_maps_to_downstream_host"
        for edge in payload["graph"]["edges"]
    )
    assert not any(
        task["status"] == "completed" and "NAT/DHCP" in task["title"]
        for task in payload["tasks"]
    )
    assert any(task["status"] == "waiting_customer" for task in payload["tasks"])

    nat = client.post(
        "/api/cases/CASE-20260628-trace002-api/nat-trace",
        json={
            "foreign_ioc": "203.0.113.23",
            "public_egress_ip": "203.0.113.10",
            "router_interface": "10.10.0.1",
            "time_window_minutes": 5,
            "commit": False,
        },
    )
    assert nat.status_code == 200
    nat_payload = nat.json()
    assert len(nat_payload["matches"]) == 2
    assert {match["confidence"] for match in nat_payload["matches"]} == {"ambiguous"}
    assert any(
        blocker["type"] == "ambiguous_downstream_hosts"
        for blocker in nat_payload["blockers"]
    )


def test_load_trace003_scenario_imports_cross_type_evidence_without_confirmed_compromise(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-003/load",
        json={
            "case_id": "CASE-20260701-trace003-api",
            "case_name": "Trace003 Complex Synthetic Lab",
            "customer_name": "Synthetic Lab",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "multi-hop-trace-003"
    assert payload["summary"]["foreign_ioc"] == "203.0.113.23"
    assert payload["summary"]["public_egress_ip"] == "203.0.113.10"
    assert payload["summary"]["router_interface"] == "10.10.0.1"
    assert payload["summary"]["downstream_host_ip"] == ""

    source_types = {item["source_type"] for item in payload["evidence"]}
    assert {
        "web_log",
        "auth_log",
        "linux_processes",
        "linux_network",
        "linux_cron",
        "linux_systemd",
    }.issubset(source_types)
    assert not any(
        edge["edge_type"] == "confirmed_compromise"
        for edge in payload["graph"]["edges"]
    )
    assert not any(
        edge["edge_type"] == "router_nat_maps_to_downstream_host"
        for edge in payload["graph"]["edges"]
    )
    assert any(task["status"] == "waiting_customer" for task in payload["tasks"])


def test_load_builtin_scenario_is_idempotent_for_same_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    request_body = {
        "case_id": "CASE-20260624-repeat",
        "case_name": "Repeat Demo",
        "customer_name": "Synthetic Lab",
    }

    first = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load", json=request_body
    )
    second = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load", json=request_body
    )

    assert first.status_code == 200
    assert second.status_code == 200
    first_evidence_ids = [item["evidence_id"] for item in first.json()["evidence"]]
    second_evidence_ids = [item["evidence_id"] for item in second.json()["evidence"]]
    assert second_evidence_ids == first_evidence_ids

    case_dir = tmp_path / "cases" / "CASE-20260624-repeat"
    with create_session(case_dir / "case.db") as session:
        db_evidence = session.exec(select(EvidenceRecord)).all()
        assert len(db_evidence) == len(first_evidence_ids)


def test_load_unknown_scenario_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).post(
        "/api/imports/scenarios/not-a-real-scenario/load",
        json={"case_id": "CASE-20260624-missing"},
    )

    assert response.status_code == 404


def test_load_builtin_scenario_does_not_expose_minimax_api_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)

    response = TestClient(app).post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={"case_id": "CASE-20260624-nokey"},
    )

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
