import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, CommandRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.scenarios import load_builtin_scenario
from app.services.triage_correlation import (
    correlate_triage,
    correlate_triage_scoped,
    parse_process_json,
    parse_tcp_connection_json,
    parse_windows_netstat_csv_rows,
    parse_windows_process_csv_rows,
)


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)


def test_parse_windows_netstat_csv_rows_extracts_connection():
    rows = [
        {
            "collected_at": "2026-06-24 02:21:20",
            "timezone": "+08:00",
            "hostname": "WIN-FIN-023",
            "local_address": "192.168.50.23",
            "local_port": "53544",
            "foreign_address": "203.0.113.23",
            "foreign_port": "443",
            "state": "ESTABLISHED",
            "pid": "4104",
            "process_name": "svhost.exe",
        }
    ]

    parsed = parse_windows_netstat_csv_rows(rows, "EV-20260624-0007")

    assert len(parsed) == 1
    assert parsed[0].hostname == "WIN-FIN-023"
    assert parsed[0].local_address == "192.168.50.23"
    assert parsed[0].remote_address == "203.0.113.23"
    assert parsed[0].remote_port == "443"
    assert parsed[0].pid == "4104"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].evidence_id == "EV-20260624-0007"


def test_parse_windows_process_csv_rows_extracts_process():
    rows = [
        {
            "hostname": "WIN-FIN-023",
            "pid": "4104",
            "ppid": "1988",
            "process_name": "svhost.exe",
            "process_path": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe",
            "user": r"WIN-FIN-023\finance01",
            "command_line": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --silent",
            "signature_status": "unsigned",
            "sha256": "7f4d5f4d0b8a5bb4a7d11d6ad8e70f9a0a4bd3c924e8269f4dbd573aa0ef0101",
        }
    ]

    parsed = parse_windows_process_csv_rows(rows, "EV-20260624-0008")

    assert len(parsed) == 1
    assert parsed[0].hostname == "WIN-FIN-023"
    assert parsed[0].pid == "4104"
    assert parsed[0].ppid == "1988"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].signature_status == "unsigned"
    assert parsed[0].evidence_id == "EV-20260624-0008"


def test_parse_tcp_connection_json_accepts_object_and_array():
    payload = json.dumps(
        {
            "LocalAddress": "192.168.50.23",
            "LocalPort": 53544,
            "RemoteAddress": "203.0.113.23",
            "RemotePort": 443,
            "State": "Established",
            "OwningProcess": 4104,
        }
    )

    parsed = parse_tcp_connection_json(payload, "EV-QT-TCP")

    assert len(parsed) == 1
    assert parsed[0].local_port == "53544"
    assert parsed[0].remote_address == "203.0.113.23"
    assert parsed[0].pid == "4104"
    assert parsed[0].source == "quick_triage_tcp_connections"


def test_parse_process_json_accepts_quick_triage_process_output():
    payload = json.dumps(
        [
            {
                "ProcessId": 4104,
                "ParentProcessId": 1988,
                "Name": "svhost.exe",
                "ExecutablePath": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe",
                "CommandLine": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --silent",
            }
        ]
    )

    parsed = parse_process_json(payload, "EV-QT-PROC")

    assert len(parsed) == 1
    assert parsed[0].pid == "4104"
    assert parsed[0].ppid == "1988"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].process_path.endswith("svhost.exe")
    assert parsed[0].source == "quick_triage_processes"


def test_builtin_scenario_preview_uses_existing_csv_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-csv-preview",
    )

    result = correlate_triage(runtime, "CASE-20260627-csv-preview", commit=False)

    assert result["case_id"] == "CASE-20260627-csv-preview"
    assert result["committed"] is False
    assert result["matches"]
    assert all(match["remote_ip"] == "203.0.113.23" for match in result["matches"])


def test_builtin_scenario_preview_finds_high_confidence_match_without_writes(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-preview",
    )

    before = correlate_triage(runtime, "CASE-20260627-preview", commit=False)
    after = correlate_triage(runtime, "CASE-20260627-preview", commit=False)

    assert before["committed"] is False
    assert before["audit_id"] is None
    assert len(before["matches"]) >= 1
    match = before["matches"][0]
    assert match["confidence"] == "high"
    assert match["remote_ip"] == "203.0.113.23"
    assert match["host_ip"] == "192.168.50.23"
    assert match["hostname"] == "WIN-FIN-023"
    assert match["process_id"] == "4104"
    assert match["process_name"] == "svhost.exe"
    assert "EV-20260627-0007" in match["supporting_evidence_ids"]
    assert "EV-20260627-0008" in match["supporting_evidence_ids"]
    assert before == after


def test_scoped_preview_preserves_ambiguous_pid_and_requested_coverage(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260725-SCOPED-AMBIGUOUS",
        "Scoped ambiguous",
        "Lab",
    )
    netstat = tmp_path / "scoped-netstat.csv"
    netstat.write_text(
        "\n".join(
            [
                "hostname,local_address,local_port,foreign_address,foreign_port,state,pid,process_name",
                "WIN-AMB,192.168.50.23,53544,203.0.113.23,443,ESTABLISHED,4104,",
            ]
        ),
        encoding="utf-8",
    )
    processes = tmp_path / "scoped-processes.csv"
    processes.write_text(
        "\n".join(
            [
                "hostname,pid,ppid,process_name,process_path,user,command_line,signature_status,sha256",
                r"WIN-AMB,4104,100,alpha.exe,C:\alpha.exe,user,alpha.exe,unsigned,",
                r"WIN-AMB,4104,100,beta.exe,C:\beta.exe,user,beta.exe,unsigned,",
            ]
        ),
        encoding="utf-8",
    )
    netstat_record = import_evidence_path(
        runtime,
        case.case_id,
        netstat,
        "windows_netstat",
    )
    process_record = import_evidence_path(
        runtime,
        case.case_id,
        processes,
        "windows_process",
    )

    result = correlate_triage_scoped(
        runtime,
        case.case_id,
        evidence_ids=(netstat_record.evidence_id, process_record.evidence_id),
        ioc_ipv4s=("203.0.113.23",),
    )

    assert result["source_evidence_refs"] == sorted(
        [netstat_record.evidence_id, process_record.evidence_id]
    )
    assert result["matches"][0]["confidence"] == "ambiguous"
    assert result["matches"][0]["process_name"] == ""
    assert any(
        blocker["type"] == "ambiguous_process_pid"
        for blocker in result["blockers"]
    )


def test_scoped_preview_never_binds_same_pid_process_from_another_host(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260725-SCOPED-CROSS-HOST",
        "Scoped cross-host",
        "Lab",
    )
    netstat = tmp_path / "cross-host-netstat.csv"
    netstat.write_text(
        "\n".join(
            [
                "hostname,local_address,local_port,foreign_address,foreign_port,state,pid,process_name",
                "HOST-A,192.168.50.23,53544,203.0.113.23,443,ESTABLISHED,4104,",
            ]
        ),
        encoding="utf-8",
    )
    processes = tmp_path / "cross-host-processes.csv"
    processes.write_text(
        "\n".join(
            [
                "hostname,pid,ppid,process_name,process_path,user,command_line,signature_status,sha256",
                r"HOST-B,4104,100,foreign.exe,C:\foreign.exe,user,foreign.exe,unsigned,",
            ]
        ),
        encoding="utf-8",
    )
    netstat_record = import_evidence_path(
        runtime,
        case.case_id,
        netstat,
        "windows_netstat",
    )
    process_record = import_evidence_path(
        runtime,
        case.case_id,
        processes,
        "windows_process",
    )

    result = correlate_triage_scoped(
        runtime,
        case.case_id,
        evidence_ids=(netstat_record.evidence_id, process_record.evidence_id),
        ioc_ipv4s=("203.0.113.23",),
    )

    match = result["matches"][0]
    assert match["confidence"] == "medium"
    assert match["process_name"] == ""
    assert match["process_evidence_id"] == ""
    assert match["supporting_evidence_ids"] == [netstat_record.evidence_id]
    assert process_record.evidence_id in result["source_evidence_refs"]


def test_scoped_preview_does_not_silently_choose_duplicate_process_provenance(
    tmp_path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260725-SCOPED-DUP-PROVENANCE",
        "Scoped duplicate provenance",
        "Lab",
    )
    netstat = tmp_path / "dup-netstat.csv"
    netstat.write_text(
        "hostname,local_address,foreign_address,foreign_port,state,pid\n"
        "HOST-A,192.168.50.23,203.0.113.23,443,ESTABLISHED,4104\n",
        encoding="utf-8",
    )
    process_text = (
        "hostname,pid,process_name,process_path\n"
        r"HOST-A,4104,same.exe,C:\same.exe"
        "\n"
    )
    process_a = tmp_path / "dup-process-a.csv"
    process_b = tmp_path / "dup-process-b.csv"
    process_a.write_text(process_text, encoding="utf-8")
    process_b.write_text(process_text, encoding="utf-8")
    netstat_record = import_evidence_path(
        runtime, case.case_id, netstat, "windows_netstat"
    )
    process_records = [
        import_evidence_path(runtime, case.case_id, path, "windows_process")
        for path in (process_a, process_b)
    ]

    result = correlate_triage_scoped(
        runtime,
        case.case_id,
        evidence_ids=(
            netstat_record.evidence_id,
            process_records[0].evidence_id,
            process_records[1].evidence_id,
        ),
        ioc_ipv4s=("203.0.113.23",),
    )

    assert result["matches"][0]["confidence"] == "ambiguous"
    assert result["matches"][0]["process_evidence_id"] == ""
    assert any(
        blocker["type"] == "ambiguous_process_pid"
        and set(blocker["evidence_refs"])
        == {
            netstat_record.evidence_id,
            process_records[0].evidence_id,
            process_records[1].evidence_id,
        }
        for blocker in result["blockers"]
    )


def test_invalid_quick_triage_json_returns_blocker_not_exception(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-invalid-json",
    )
    case_dir = Path(scenario["case"]["case_dir_abs"])

    stdout_path = case_dir / "evidence" / "commands" / "bad.stdout.txt"
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_path.write_text("{not valid json", encoding="utf-8")

    with create_session(case_dir / "case.db") as session:
        session.add(
            CommandRecord(
                command_id="CMD-QT-BAD-tcp-connections",
                case_id="CASE-20260627-invalid-json",
                generated_by="windows_quick_triage",
                command_text="Get-NetTCPConnection",
                stdout_abs_path=str(stdout_path),
                stdout_rel_path=runtime.rel_to_home(stdout_path).as_posix(),
                evidence_id="EV-BAD-TCP",
            )
        )
        session.commit()

    result = correlate_triage(runtime, "CASE-20260627-invalid-json", commit=False)

    assert any(blocker["type"] == "json_parse_failed" for blocker in result["blockers"])
    assert result["matches"]


def test_triage_evidence_ioc_summary_does_not_self_seed_known_ioc(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260627-selfseed", "Self Seed", "Lab")
    netstat = tmp_path / "netstat.csv"
    netstat.write_text(
        "\n".join(
            [
                "hostname,local_address,local_port,foreign_address,foreign_port,state,pid,process_name",
                "WIN-FIN-023,192.168.50.23,53544,203.0.113.23,443,ESTABLISHED,4104,svhost.exe",
            ]
        ),
        encoding="utf-8",
    )
    processes = tmp_path / "processes.csv"
    processes.write_text(
        "\n".join(
            [
                "hostname,pid,ppid,process_name,process_path,user,command_line,signature_status,sha256",
                r"WIN-FIN-023,4104,1988,svhost.exe,C:\Users\finance01\AppData\Roaming\svhost\svhost.exe,WIN-FIN-023\finance01,svhost.exe,unsigned,7f4d5f4d0b8a5bb4a7d11d6ad8e70f9a0a4bd3c924e8269f4dbd573aa0ef0101",
            ]
        ),
        encoding="utf-8",
    )

    import_evidence_path(runtime, case.case_id, netstat, "windows_netstat")
    import_evidence_path(runtime, case.case_id, processes, "windows_process")

    result = correlate_triage(runtime, case.case_id, commit=True)

    assert result["committed"] is False
    assert result["matches"] == []
    assert any(blocker["type"] == "no_ioc_connection_match" for blocker in result["blockers"])
    assert _correlation_edges(case.case_dir_abs) == []


def _graph_edges(case_dir: Path) -> list[GraphEdgeRecord]:
    with create_session(case_dir / "case.db") as session:
        return session.exec(select(GraphEdgeRecord).order_by(GraphEdgeRecord.edge_id)).all()


def _correlation_edges(case_dir: Path) -> list[GraphEdgeRecord]:
    return [
        edge
        for edge in _graph_edges(case_dir)
        if edge.edge_type
        in {
            "host_observed_connecting_to_ioc",
            "process_observed_connecting_to_ioc",
            "host_runs_process",
        }
        and edge.edge_id.startswith("EDGE-CORR-")
    ]


def _audit_actions(case_dir: Path) -> list[str]:
    with create_session(case_dir / "case.db") as session:
        return [
            record.action_type
            for record in session.exec(select(AuditEventRecord).order_by(AuditEventRecord.audit_id)).all()
        ]


def _graph_node_properties(case_dir: Path, node_id: str) -> dict:
    with create_session(case_dir / "case.db") as session:
        record = session.get(GraphNodeRecord, node_id)
        assert record is not None
        return json.loads(record.properties_json)


def test_commit_creates_idempotent_graph_edges_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-commit",
    )
    case_dir = Path(scenario["case"]["case_dir_abs"])

    first = correlate_triage(runtime, "CASE-20260627-commit", commit=True)
    after_first_edges = _correlation_edges(case_dir)
    second = correlate_triage(runtime, "CASE-20260627-commit", commit=True)
    after_second_edges = _correlation_edges(case_dir)

    assert first["committed"] is True
    assert first["audit_id"]
    assert "EDGE-CORR-HOST-IOC-WIN-FIN-023-203-0-113-23" in first["created_edge_ids"]
    assert (
        "EDGE-CORR-PROCESS-IOC-WIN-FIN-023-4104-203-0-113-23"
        in first["created_edge_ids"]
    )
    assert {edge.edge_id for edge in after_first_edges} == {
        "EDGE-CORR-HOST-IOC-WIN-FIN-023-203-0-113-23",
        "EDGE-CORR-PROCESS-IOC-WIN-FIN-023-4104-203-0-113-23",
        "EDGE-CORR-HOST-PROCESS-WIN-FIN-023-4104",
    }
    assert all(edge.evidence_id for edge in after_first_edges)
    assert len(after_second_edges) == len(after_first_edges)
    assert {edge.edge_id for edge in after_second_edges} == {
        edge.edge_id for edge in after_first_edges
    }
    assert second["committed"] is True
    assert "triage_correlation.committed" in _audit_actions(case_dir)


def test_commit_preserves_existing_graph_node_properties(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-preserve-node",
    )
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before = _graph_node_properties(case_dir, "NODE-HOSTNAME")

    result = correlate_triage(runtime, "CASE-20260627-preserve-node", commit=True)
    after = _graph_node_properties(case_dir, "NODE-HOSTNAME")

    assert result["committed"] is True
    assert before["department"] == "Finance"
    assert after["department"] == "Finance"
    assert after["asset_owner"] == before["asset_owner"]
    assert after["ip"] == "192.168.50.23"
    assert "triage_correlation" in after
    assert "EV-20260627-0006" in after["evidence_ids"]


def test_no_ioc_match_does_not_write_confirmed_edges(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-no-match",
    )
    case_dir = Path(scenario["case"]["case_dir_abs"])

    with create_session(case_dir / "case.db") as session:
        edges = session.exec(select(GraphEdgeRecord)).all()
        nodes = session.exec(select(GraphNodeRecord)).all()
        for edge in edges:
            session.delete(edge)
        for node in nodes:
            if node.node_type == "ClueNode":
                session.delete(node)
        session.commit()

    result = correlate_triage(runtime, "CASE-20260627-no-match", commit=True)

    assert result["committed"] is False
    assert result["matches"] == []
    assert any(blocker["type"] == "no_ioc_connection_match" for blocker in result["blockers"])
    assert _correlation_edges(case_dir) == []


def test_triage_correlation_api_preview_and_commit(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "test-minimax-key")
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id="CASE-20260627-api",
    )
    client = TestClient(app)

    preview = client.post("/api/cases/CASE-20260627-api/triage-correlation", json={"commit": False})
    commit = client.post("/api/cases/CASE-20260627-api/triage-correlation", json={"commit": True})

    assert preview.status_code == 200
    assert commit.status_code == 200
    assert preview.json()["committed"] is False
    assert commit.json()["committed"] is True
    assert commit.json()["audit_id"]
    assert "MiniMax_API_KEY" not in commit.text
    assert "test-minimax-key" not in commit.text


def test_triage_correlation_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260627-missing/triage-correlation", json={"commit": False})

    assert response.status_code == 404
