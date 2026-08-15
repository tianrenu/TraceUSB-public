from pathlib import Path

from fastapi.testclient import TestClient

from app.db.models import CommandRecord, EvidenceRecord
from app.db.session import create_session
from app.main import app


def load_demo_case(client: TestClient, case_id: str = "CASE-20260624-read") -> dict:
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "Read API Demo",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200
    return response.json()


def test_case_read_endpoints_return_persisted_scenario_state(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client)

    cases = client.get("/api/cases")
    assert cases.status_code == 200
    assert any(case["case_id"] == "CASE-20260624-read" for case in cases.json()["cases"])

    case_detail = client.get("/api/cases/CASE-20260624-read")
    assert case_detail.status_code == 200
    assert case_detail.json()["case_dir_rel"] == "cases/CASE-20260624-read"

    graph = client.get("/api/cases/CASE-20260624-read/graph")
    assert graph.status_code == 200
    graph_payload = graph.json()
    assert len(graph_payload["nodes"]) == 6
    assert len(graph_payload["edges"]) == 5
    assert any(
        "EV-20260624-" in evidence_id
        for node in graph_payload["nodes"]
        for evidence_id in node["properties"].get("evidence_ids", [])
    )

    evidence = client.get("/api/cases/CASE-20260624-read/evidence")
    assert evidence.status_code == 200
    evidence_payload = evidence.json()["evidence"]
    assert len(evidence_payload) == 13
    source_types = {item["source_type"] for item in evidence_payload}
    assert {
        "windows_services",
        "windows_startup_commands",
        "windows_run_keys",
        "windows_scheduled_tasks",
    }.issubset(source_types)
    assert evidence_payload[0]["stored_rel_path"].startswith(
        "cases/CASE-20260624-read/evidence/raw/"
    )

    tasks = client.get("/api/cases/CASE-20260624-read/tasks")
    assert tasks.status_code == 200
    assert any(task["status"] == "waiting_customer" for task in tasks.json()["tasks"])

    audit = client.get("/api/cases/CASE-20260624-read/audit")
    assert audit.status_code == 200
    assert any(
        event["action_type"] == "scenario.loaded"
        for event in audit.json()["audit_events"]
    )


def test_case_commands_endpoint_reads_ai_direct_command_outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client, "CASE-20260624-cmdread")

    command_response = client.post(
        "/api/commands/run",
        json={
            "case_id": "CASE-20260624-cmdread",
            "command_id": "CMD-READ-0001",
            "command_text": "echo command-read",
            "shell_type": "cmd",
            "timeout_seconds": 30,
        },
    )
    assert command_response.status_code == 200

    commands = client.get("/api/cases/CASE-20260624-cmdread/commands")
    assert commands.status_code == 200
    command = commands.json()["commands"][0]
    assert command["command_id"] == "CMD-READ-0001"
    assert command["exit_code"] == 0
    assert command["evidence_id"].startswith("EV-20260624-CMD-")
    assert Path(command["stdout_abs_path"]).is_file()
    assert command["stdout_rel_path"].startswith(
        "cases/CASE-20260624-cmdread/evidence/commands/"
    )


def test_case_read_recalculates_absolute_paths_from_relative_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client, "CASE-20260624-pathread")

    command_response = client.post(
        "/api/commands/run",
        json={
            "case_id": "CASE-20260624-pathread",
            "command_id": "CMD-PATH-0001",
            "command_text": "echo path-read",
            "shell_type": "cmd",
            "timeout_seconds": 30,
        },
    )
    assert command_response.status_code == 200

    db_path = tmp_path / "cases" / "CASE-20260624-pathread" / "case.db"
    with create_session(db_path) as session:
        evidence = session.get(EvidenceRecord, "EV-20260624-0001")
        assert evidence is not None
        evidence.stored_abs_path = r"Z:\stale\TraceUSB\cases\CASE-20260624-pathread\evidence\raw\old.txt"
        session.add(evidence)

        command = session.get(CommandRecord, "CMD-PATH-0001")
        assert command is not None
        command.stdout_abs_path = r"Z:\stale\TraceUSB\cases\CASE-20260624-pathread\evidence\commands\old.stdout.txt"
        command.stderr_abs_path = r"Z:\stale\TraceUSB\cases\CASE-20260624-pathread\evidence\commands\old.stderr.txt"
        command.evidence_abs_path = r"Z:\stale\TraceUSB\cases\CASE-20260624-pathread\evidence\commands\old.evidence.json"
        session.add(command)
        session.commit()

    evidence_response = client.get("/api/cases/CASE-20260624-pathread/evidence")
    assert evidence_response.status_code == 200
    first_evidence = next(
        item
        for item in evidence_response.json()["evidence"]
        if item["evidence_id"] == "EV-20260624-0001"
    )
    assert first_evidence["stored_abs_path"].startswith(str(tmp_path.resolve()))
    assert "Z:\\stale" not in first_evidence["stored_abs_path"]

    command_read = client.get("/api/cases/CASE-20260624-pathread/commands")
    assert command_read.status_code == 200
    command_payload = command_read.json()["commands"][0]
    assert command_payload["stdout_abs_path"].startswith(str(tmp_path.resolve()))
    assert "Z:\\stale" not in command_payload["stdout_abs_path"]


def test_case_read_missing_case_returns_404_and_invalid_case_returns_400(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    missing = client.get("/api/cases/CASE-20260624-missing")
    assert missing.status_code == 404

    invalid = client.get("/api/cases/not-a-case")
    assert invalid.status_code == 400


def test_case_read_does_not_expose_minimax_api_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    load_demo_case(client, "CASE-20260624-nokeyread")

    for path in [
        "/api/cases",
        "/api/cases/CASE-20260624-nokeyread",
        "/api/cases/CASE-20260624-nokeyread/graph",
        "/api/cases/CASE-20260624-nokeyread/evidence",
        "/api/cases/CASE-20260624-nokeyread/tasks",
        "/api/cases/CASE-20260624-nokeyread/audit",
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert secret_key not in response.text
        assert "MiniMax_API_KEY" not in response.text
