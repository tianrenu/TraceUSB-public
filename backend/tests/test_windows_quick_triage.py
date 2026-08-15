from dataclasses import dataclass
import json

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from sqlmodel import select

from app.db.models import AuditEventRecord, EvidenceRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.case_graph import upsert_task_records
from app.services.cases import create_case_workspace
from app.services.playbooks.windows_quick_triage import (
    WINDOWS_QUICK_TRIAGE_STEPS,
    run_windows_quick_triage,
)


@dataclass(frozen=True)
class FakeCommandResult:
    command_id: str
    case_id: str
    command_text: str
    shell_type: str
    evidence_id: str
    exit_code: int
    stdout_rel_path: str
    stderr_rel_path: str
    evidence_rel_path: str
    output_sha256: str = "b" * 64


def _create_case(runtime: RuntimePaths, case_id: str):
    return create_case_workspace(
        runtime=runtime,
        case_id=case_id,
        name="Quick Triage Test",
        customer_name="Synthetic Lab",
    )


def test_windows_quick_triage_runs_steps_writes_manifest_and_completes_task(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = _create_case(runtime, "CASE-20260625-quick")
    upsert_task_records(
        workspace.case_dir_abs,
        workspace.case_id,
        [
            {
                "task_id": "TASK-SCENARIO-HOST-TRIAGE-WIN-FIN-023",
                "title": "对 WIN-FIN-023 执行 Windows Persistence Triage",
                "status": "ready",
                "priority": 95,
                "blocker_reason": "",
                "related_evidence_id": "",
            }
        ],
    )
    calls = []

    def fake_runner(**kwargs):
        calls.append(kwargs)
        return FakeCommandResult(
            command_id=kwargs["command_id"],
            case_id=kwargs["case_id"],
            command_text=kwargs["command_text"],
            shell_type=kwargs["shell_type"],
            evidence_id=f"EV-{kwargs['command_id']}",
            exit_code=0,
            stdout_rel_path=f"cases/{kwargs['case_id']}/evidence/commands/{kwargs['command_id']}.stdout.txt",
            stderr_rel_path=f"cases/{kwargs['case_id']}/evidence/commands/{kwargs['command_id']}.stderr.txt",
            evidence_rel_path=f"cases/{kwargs['case_id']}/evidence/commands/{kwargs['command_id']}.evidence.json",
        )

    result = run_windows_quick_triage(
        runtime=runtime,
        case_id=workspace.case_id,
        run_id="UNIT",
        target_host="WIN-FIN-023",
        command_runner=fake_runner,
    )

    assert result["status"] == "completed"
    assert result["run_id"] == "UNIT"
    assert len(calls) == len(WINDOWS_QUICK_TRIAGE_STEPS)
    assert len(result["steps"]) == len(WINDOWS_QUICK_TRIAGE_STEPS)
    assert all(call["generated_by"] == "windows_quick_triage" for call in calls)
    assert all(call["prompt_context_id"] == "UNIT" for call in calls)
    assert result["manifest_evidence_id"] == "EV-20260625-QT-UNIT"
    assert result["manifest_evidence_id"] in result["evidence_ids"]
    assert "EV-QT-UNIT-01-host-info" in result["progress_note"]
    assert "TASK-SCENARIO-HOST-TRIAGE-WIN-FIN-023" in result["completed_task_ids"]

    manifest_path = tmp_path / result["manifest_rel_path"]
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["playbook_id"] == "windows_quick_triage"
    assert manifest["evidence_ids"][0] == "EV-QT-UNIT-01-host-info"

    with create_session(workspace.case_dir_abs / "case.db") as session:
        manifest_record = session.get(EvidenceRecord, result["manifest_evidence_id"])
        assert manifest_record is not None
        assert manifest_record.source_type == "quick_triage_manifest"
        task = session.get(TaskRecord, "TASK-SCENARIO-HOST-TRIAGE-WIN-FIN-023")
        assert task is not None
        assert task.status == "completed"
        assert task.related_evidence_id == result["manifest_evidence_id"]
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "quick_triage.completed"
            )
        ).first()
        assert audit is not None


def test_windows_quick_triage_step_failure_does_not_stop_run(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = _create_case(runtime, "CASE-20260625-partial")

    def fake_runner(**kwargs):
        if "services" in kwargs["command_id"]:
            raise RuntimeError("service collection failed")
        return {
            "command_id": kwargs["command_id"],
            "case_id": kwargs["case_id"],
            "command_text": kwargs["command_text"],
            "shell_type": kwargs["shell_type"],
            "evidence_id": f"EV-{kwargs['command_id']}",
            "exit_code": 0,
            "stdout_rel_path": "stdout.txt",
            "stderr_rel_path": "stderr.txt",
            "evidence_rel_path": "evidence.json",
            "output_sha256": "c" * 64,
        }

    result = run_windows_quick_triage(
        runtime=runtime,
        case_id=workspace.case_id,
        run_id="PARTIAL",
        command_runner=fake_runner,
    )

    assert result["status"] == "partial"
    assert any(step["status"] == "failed" for step in result["steps"])
    assert any("service collection failed" in step.get("error", "") for step in result["steps"])
    assert result["manifest_evidence_id"] in result["evidence_ids"]
    assert "service collection failed" in result["progress_note"]


def test_windows_quick_triage_api_does_not_expose_minimax_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)

    def fake_quick_triage(**kwargs):
        return {
            "run_id": "API",
            "case_id": kwargs["case_id"],
            "target_host": "",
            "status": "completed",
            "started_at": "2026-06-25T00:00:00+00:00",
            "finished_at": "2026-06-25T00:00:01+00:00",
            "commands": [],
            "steps": [],
            "manifest_evidence_id": "EV-20260625-QT-API",
            "manifest_abs_path": str(tmp_path / "manifest.json"),
            "manifest_rel_path": "cases/CASE-20260625-api/evidence/playbooks/manifest.json",
            "manifest_sha256": "d" * 64,
            "evidence_ids": ["EV-20260625-QT-API"],
            "summary": "ok",
            "progress_note": "# AI 阶段推进记录\n",
            "completed_task_ids": [],
        }

    monkeypatch.setattr("app.api.playbooks.run_windows_quick_triage", fake_quick_triage)
    client = TestClient(app)

    response = client.post(
        "/api/playbooks/windows-quick-triage/run",
        json={"case_id": "CASE-20260625-api", "target_host": "WIN-FIN-023"},
    )

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
