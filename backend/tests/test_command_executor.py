import json
import os
import subprocess
from threading import Event, Thread
import time
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlmodel import select

from app.db.models import AuditEventRecord, CommandRecord, EvidenceRecord
from app.db.session import create_session
from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.command_executor import CommandExecutionUncertain, execute_command


def _create_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo")
    return runtime, case


def _expected_output_sha256(result):
    evidence = json.loads(Path(result.evidence_abs_path).read_text(encoding="utf-8"))
    payload_without_hash = {key: value for key, value in evidence.items() if key != "output_sha256"}
    canonical_evidence = json.dumps(
        payload_without_hash,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(
        Path(result.stdout_abs_path).read_bytes()
        + Path(result.stderr_abs_path).read_bytes()
        + canonical_evidence
    ).hexdigest()


def _create_directory_alias(alias_path: Path, target_path: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                str(alias_path),
                str(target_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return
    try:
        alias_path.symlink_to(target_path, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory alias creation is unavailable: {exc}")


def test_execute_command_writes_stdout_and_relative_paths(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0001",
        command_text="Write-Output traceusb-test",
        shell_type="powershell",
    )

    assert result.exit_code == 0
    assert Path(result.stdout_abs_path).exists()
    assert "traceusb-test" in Path(result.stdout_abs_path).read_text(encoding="utf-8")
    assert result.stdout_rel_path == "cases/CASE-20260624-001/evidence/commands/CMD-0001.stdout.txt"
    assert result.traceusb_home_abs == str(tmp_path.resolve())


def test_execute_command_supports_cmd_shell(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0002",
        command_text="echo traceusb-cmd-test",
        shell_type="cmd",
    )

    assert result.exit_code == 0
    assert "traceusb-cmd-test" in Path(result.stdout_abs_path).read_text(encoding="utf-8")
    assert Path(result.stderr_abs_path).read_text(encoding="utf-8") == ""


def test_failed_command_saves_stdout_stderr_and_exit_code_without_raise(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0003",
        command_text="Write-Output before-failure; Write-Error traceusb-error; exit 7",
        shell_type="powershell",
    )

    assert result.exit_code == 7
    assert "before-failure" in Path(result.stdout_abs_path).read_text(encoding="utf-8")
    assert "traceusb-error" in Path(result.stderr_abs_path).read_text(encoding="utf-8")


@pytest.mark.skipif(os.name != "nt", reason="Windows Command Job Object contract")
def test_cancelled_command_persists_partial_evidence_and_interrupted_audit(tmp_path):
    runtime, case = _create_case(tmp_path)
    marker = case.case_dir_abs / "command-started.marker"
    escaped = str(marker).replace("'", "''")
    cancellation = Event()
    failures: list[CommandExecutionUncertain] = []

    def run() -> None:
        try:
            execute_command(
                runtime=runtime,
                case_id=case.case_id,
                command_id="CMD-CANCELLED",
                command_text=(
                    "[Console]::Out.WriteLine('partial-output'); "
                    "[Console]::Out.Flush(); "
                    f"Set-Content -LiteralPath '{escaped}' -Value started; "
                    "Start-Sleep -Seconds 120"
                ),
                cancellation=cancellation,
            )
        except CommandExecutionUncertain as exc:
            failures.append(exc)

    worker = Thread(target=run, name="traceusb-command-cancel-test")
    worker.start()
    deadline = time.monotonic() + 15
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert marker.is_file()
    cancellation.set()
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(failures) == 1
    failure = failures[0]
    assert failure.disposition == "cancelled"
    result = failure.result
    assert result.disposition == "cancelled"
    assert b"partial-output" in Path(result.stdout_abs_path).read_bytes()
    evidence = json.loads(Path(result.evidence_abs_path).read_text(encoding="utf-8"))
    assert evidence["disposition"] == "cancelled"
    assert evidence["exit_code"] is None
    assert result.exit_code is None
    assert _expected_output_sha256(result) == result.output_sha256
    with create_session(case.case_dir_abs / "case.db") as session:
        command = session.get(CommandRecord, result.command_id)
        assert command is not None
        assert command.exit_code is None
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "command.interrupted"
            )
        ).all()
        assert len(audits) == 1


def test_command_output_and_audit_details_are_not_redacted(tmp_path):
    runtime, case = _create_case(tmp_path)
    secret_text = "Authorization=Bearer secret-token; password=p@ssw0rd"

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0004",
        command_text=f"Write-Output '{secret_text}'",
        shell_type="powershell",
    )

    stdout_text = Path(result.stdout_abs_path).read_text(encoding="utf-8")
    audit_text = (case.case_dir_abs / "audit.log").read_text(encoding="utf-8")
    assert secret_text in stdout_text
    assert secret_text in audit_text


def test_command_environment_excludes_system_credentials_and_persists_no_values(
    tmp_path,
    monkeypatch,
):
    runtime, case = _create_case(tmp_path)
    minimax_value = "synthetic-minimax-process-secret"
    capability_value = "synthetic-mcp-process-capability"
    monkeypatch.setenv("MiniMax_API_KEY", minimax_value)
    monkeypatch.setenv("TRACEUSB_MCP_CAPABILITY", capability_value)
    command_text = (
        "$key=[Environment]::GetEnvironmentVariable('MiniMax_API_KEY','Process'); "
        "$cap=[Environment]::GetEnvironmentVariable('TRACEUSB_MCP_CAPABILITY','Process'); "
        "Write-Output ('env=' + $key + ',' + $cap)"
    )

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-ENV-BOUNDARY",
        command_text=command_text,
        shell_type="powershell",
    )

    stdout = Path(result.stdout_abs_path).read_bytes()
    stderr = Path(result.stderr_abs_path).read_bytes()
    evidence = Path(result.evidence_abs_path).read_text(encoding="utf-8")
    assert b"env=," in stdout
    assert minimax_value.encode() not in stdout
    assert capability_value.encode() not in stderr
    assert minimax_value not in evidence
    assert capability_value not in evidence
    assert command_text in evidence
    assert _expected_output_sha256(result) == result.output_sha256


def test_command_refreshes_system_secret_after_child_before_any_persistence(
    tmp_path,
    monkeypatch,
):
    from app.services import command_executor as command_executor_module

    runtime, case = _create_case(tmp_path)
    prior_secret = "command-before-child-secret"
    rotated_secret = "command-after-child-secret"
    monkeypatch.setenv("MiniMax_API_KEY", prior_secret)

    def rotate_during_child(*_args, **_kwargs):
        monkeypatch.setenv("MiniMax_API_KEY", rotated_secret)
        return SimpleNamespace(
            stdout=f"rotated={rotated_secret}\n".encode(),
            stderr=rotated_secret.encode(),
            returncode=0,
        )

    monkeypatch.setattr(
        command_executor_module.subprocess,
        "run",
        rotate_during_child,
    )
    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-ROTATED-SECRET",
        command_text="Write-Output synthetic-safe-command",
        shell_type="powershell",
    )

    serialized_result = json.dumps(result.__dict__, ensure_ascii=False).encode()
    assert rotated_secret.encode() not in serialized_result
    for path in case.case_dir_abs.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert prior_secret.encode() not in content
            assert rotated_secret.encode() not in content
    assert _expected_output_sha256(result) == result.output_sha256


def test_command_result_contains_required_metadata_and_evidence_json(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0005",
        command_text="Write-Output metadata-test",
        shell_type="powershell",
        task_id="TASK-20260624-0001",
        generated_by="ai_direct_command",
        prompt_context_id="CTX-20260624-0001",
    )

    assert result.command_id == "CMD-0005"
    assert result.case_id == case.case_id
    assert result.command_text == "Write-Output metadata-test"
    assert result.shell_type == "powershell"
    assert result.traceusb_home_abs == str(tmp_path.resolve())
    assert result.case_dir_abs == str(case.case_dir_abs)
    assert result.cwd_abs == str(case.case_dir_abs)
    assert result.cwd_rel == "cases/CASE-20260624-001"
    assert result.stdout_abs_path == str(case.case_dir_abs / "evidence" / "commands" / "CMD-0005.stdout.txt")
    assert result.stderr_abs_path == str(case.case_dir_abs / "evidence" / "commands" / "CMD-0005.stderr.txt")
    assert result.stdout_rel_path == "cases/CASE-20260624-001/evidence/commands/CMD-0005.stdout.txt"
    assert result.stderr_rel_path == "cases/CASE-20260624-001/evidence/commands/CMD-0005.stderr.txt"
    assert result.evidence_abs_path == str(case.case_dir_abs / "evidence" / "commands" / "CMD-0005.evidence.json")
    assert result.evidence_rel_path == "cases/CASE-20260624-001/evidence/commands/CMD-0005.evidence.json"
    assert len(result.output_sha256) == 64
    assert result.exit_code == 0
    assert result.started_at
    assert result.finished_at
    assert result.evidence_id == "EV-20260624-CMD-CMD-0005"

    evidence_json = json.loads(Path(result.evidence_abs_path).read_text(encoding="utf-8"))
    assert evidence_json["command_id"] == result.command_id
    assert evidence_json["case_id"] == result.case_id
    assert evidence_json["command_text"] == result.command_text
    assert evidence_json["shell_type"] == result.shell_type
    assert evidence_json["stdout_rel_path"] == result.stdout_rel_path
    assert evidence_json["stderr_rel_path"] == result.stderr_rel_path
    assert evidence_json["exit_code"] == result.exit_code
    assert evidence_json["output_sha256"] == result.output_sha256
    assert evidence_json["started_at"] == result.started_at
    assert evidence_json["finished_at"] == result.finished_at
    assert evidence_json["evidence_id"] == result.evidence_id
    assert evidence_json["task_id"] == "TASK-20260624-0001"
    assert evidence_json["generated_by"] == "ai_direct_command"
    assert evidence_json["prompt_context_id"] == "CTX-20260624-0001"
    assert _expected_output_sha256(result) == result.output_sha256


def test_execute_command_persists_command_evidence_and_audit_to_sqlite(tmp_path):
    runtime, case = _create_case(tmp_path)
    command_text = "Write-Output 'Authorization=Bearer secret-token'"

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0014",
        command_text=command_text,
        shell_type="powershell",
        task_id="TASK-20260624-0001",
        generated_by="ai_direct_command",
        prompt_context_id="CTX-20260624-0001",
    )

    with create_session(case.case_dir_abs / "case.db") as session:
        command = session.get(CommandRecord, result.command_id)
        assert command is not None
        assert command.case_id == case.case_id
        assert command.task_id == "TASK-20260624-0001"
        assert command.generated_by == "ai_direct_command"
        assert command.prompt_context_id == "CTX-20260624-0001"
        assert command.command_text == command_text
        assert command.shell_type == "powershell"
        assert command.cwd_abs == result.cwd_abs
        assert command.cwd_rel == result.cwd_rel
        assert command.traceusb_home_abs == result.traceusb_home_abs
        assert command.case_dir_abs == result.case_dir_abs
        assert command.stdout_abs_path == result.stdout_abs_path
        assert command.stderr_abs_path == result.stderr_abs_path
        assert command.stdout_rel_path == result.stdout_rel_path
        assert command.stderr_rel_path == result.stderr_rel_path
        assert command.evidence_abs_path == result.evidence_abs_path
        assert command.evidence_rel_path == result.evidence_rel_path
        assert command.output_sha256 == result.output_sha256
        assert command.exit_code == result.exit_code
        assert command.evidence_id == result.evidence_id
        assert command.started_at is not None
        assert command.finished_at is not None

        evidence = session.get(EvidenceRecord, result.evidence_id)
        assert evidence is not None
        assert evidence.case_id == case.case_id
        assert evidence.source_type == "command_output"
        assert evidence.original_filename == "CMD-0014.evidence.json"
        assert evidence.stored_abs_path == result.evidence_abs_path
        assert evidence.stored_rel_path == result.evidence_rel_path
        assert evidence.sha256 == result.output_sha256
        assert evidence.related_task_id == "TASK-20260624-0001"
        assert evidence.related_command_id == result.command_id

        audits = session.exec(select(AuditEventRecord).where(AuditEventRecord.action_type == "command.finished")).all()
        assert len(audits) == 1
        assert audits[0].case_id == case.case_id
        assert audits[0].target == result.command_id
        assert command_text in audits[0].details_json
        assert "secret-token" in audits[0].details_json


def test_repeated_command_id_refuses_to_overwrite_outputs(tmp_path):
    runtime, case = _create_case(tmp_path)
    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0006",
        command_text="Write-Output first",
    )

    with pytest.raises(FileExistsError):
        execute_command(
            runtime=runtime,
            case_id=case.case_id,
            command_id="CMD-0006",
            command_text="Write-Output second",
        )

    assert Path(result.stdout_abs_path).read_text(encoding="utf-8").strip() == "first"


def test_explicit_cwd_records_relative_path_when_under_traceusb_home(tmp_path):
    runtime, case = _create_case(tmp_path)
    cwd = runtime.traceusb_home / "tools"
    cwd.mkdir()

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0007",
        command_text="Write-Output cwd-test",
        cwd=cwd,
    )

    assert result.cwd_abs == str(cwd.resolve())
    assert result.cwd_rel == "tools"


def test_explicit_cwd_outside_traceusb_home_records_empty_relative_path(tmp_path):
    runtime, case = _create_case(tmp_path / "traceusb")
    outside_cwd = tmp_path / "external-cwd"
    outside_cwd.mkdir()

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0008",
        command_text="Write-Output external-cwd-test",
        cwd=outside_cwd,
    )

    assert result.cwd_abs == str(outside_cwd.resolve())
    assert result.cwd_rel == ""


def test_audit_log_appends_command_finished_event_with_unredacted_details(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0009",
        command_text="Write-Output audit-secret-token",
    )

    events = [
        json.loads(line)
        for line in (case.case_dir_abs / "audit.log").read_text(encoding="utf-8").splitlines()
    ]
    event = events[-1]
    assert event["action_type"] in {"command.executed", "command.finished"}
    assert event["details"]["command_id"] == "CMD-0009"
    assert event["details"]["exit_code"] == 0
    assert event["details"]["evidence_id"] == result.evidence_id
    assert event["details"]["stdout_rel_path"] == result.stdout_rel_path
    assert event["details"]["stderr_rel_path"] == result.stderr_rel_path
    assert event["details"]["output_sha256"] == result.output_sha256
    assert event["details"]["command_text"] == "Write-Output audit-secret-token"
    assert "audit-secret-token" in json.dumps(event["details"], ensure_ascii=False)


def test_unsupported_shell_type_raises_before_writing_outputs(tmp_path):
    runtime, case = _create_case(tmp_path)

    with pytest.raises(ValueError):
        execute_command(
            runtime=runtime,
            case_id=case.case_id,
            command_id="CMD-0010",
            command_text="echo nope",
            shell_type="bash",
        )

    command_dir = case.case_dir_abs / "evidence" / "commands"
    assert not any(command_dir.glob("CMD-0010*"))


@pytest.mark.parametrize("command_id", ["../CMD-BAD", r"..\CMD-BAD", "nested/CMD-BAD", r"nested\CMD-BAD", ".", ".."])
def test_unsafe_command_id_raises_before_writing_outputs(tmp_path, command_id):
    runtime, case = _create_case(tmp_path)
    command_dir = case.case_dir_abs / "evidence" / "commands"
    evidence_dir = case.case_dir_abs / "evidence"
    before_files = {path.relative_to(case.case_dir_abs).as_posix() for path in case.case_dir_abs.rglob("*") if path.is_file()}

    with pytest.raises(ValueError):
        execute_command(
            runtime=runtime,
            case_id=case.case_id,
            command_id=command_id,
            command_text="Write-Output should-not-run",
        )

    after_files = {path.relative_to(case.case_dir_abs).as_posix() for path in case.case_dir_abs.rglob("*") if path.is_file()}
    assert after_files == before_files
    assert not any(command_dir.glob("*CMD-BAD*"))
    assert not any(evidence_dir.glob("*CMD-BAD*"))


def test_missing_case_workspace_raises_before_creating_command_dir(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    command_dir = runtime.case_dir("CASE-20260624-001") / "evidence" / "commands"

    with pytest.raises(FileNotFoundError):
        execute_command(
            runtime=runtime,
            case_id="CASE-20260624-001",
            command_id="CMD-0011",
            command_text="Write-Output should-not-run",
        )

    assert not command_dir.exists()


def test_missing_cwd_raises_before_creating_command_dir(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case_dir = runtime.case_dir("CASE-20260624-001")
    case_dir.mkdir(parents=True)
    command_dir = case_dir / "evidence" / "commands"

    with pytest.raises(FileNotFoundError):
        execute_command(
            runtime=runtime,
            case_id="CASE-20260624-001",
            command_id="CMD-0012",
            command_text="Write-Output should-not-run",
            cwd=tmp_path / "missing-cwd",
        )

    assert not command_dir.exists()


def test_command_output_rejects_descendant_alias_to_another_case(tmp_path):
    runtime, source_case = _create_case(tmp_path)
    target_case = create_case_workspace(
        runtime,
        "CASE-20260624-002",
        "Alias Target",
        "Demo",
    )
    source_command_dir = source_case.case_dir_abs / "evidence" / "commands"
    target_command_dir = target_case.case_dir_abs / "evidence" / "commands"
    source_command_dir.rmdir()
    _create_directory_alias(source_command_dir, target_command_dir)

    with pytest.raises(ValueError, match="alias"):
        execute_command(
            runtime=runtime,
            case_id=source_case.case_id,
            command_id="CMD-ALIAS-REJECTED",
            command_text="Write-Output should-not-cross-case",
        )

    assert not list(target_command_dir.glob("CMD-ALIAS-REJECTED*"))


def test_stdout_stderr_are_saved_as_raw_bytes_without_text_reencoding(tmp_path):
    runtime, case = _create_case(tmp_path)

    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0013",
        command_text="[Console]::OpenStandardOutput().Write([byte[]](0,255,65),0,3)",
        shell_type="powershell",
    )

    assert result.exit_code == 0
    assert Path(result.stdout_abs_path).read_bytes() == b"\x00\xffA"
    assert Path(result.stderr_abs_path).read_bytes() == b""
    assert _expected_output_sha256(result) == result.output_sha256
