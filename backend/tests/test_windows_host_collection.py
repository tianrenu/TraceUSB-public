from __future__ import annotations

from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
from sqlmodel import select

import app.services.windows_host_collection as host_collection_module
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    InvestigationStepRecord,
)
from app.db.session import create_session
from app.services.action_policy import ActionRiskTier, assess_windows_command
from app.services.audit import append_audit_event
from app.services.cases import create_case_workspace
from app.services.command_executor import (
    CommandExecutionUncertain,
    CommandResult,
)
from app.services.importers import load_csv_rows
from app.services.parsers.persistence import parse_services_json
from app.services.triage_correlation import (
    parse_windows_netstat_csv_rows,
    parse_windows_process_csv_rows,
)
from app.services.windows_host_collection import (
    WindowsHostCollectionError,
    WindowsHostCollectionOutcomeUnknown,
    collect_windows_host,
    parse_windows_host_collector_output,
)
from app.services.windows_host_collection_profile import (
    WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA,
    WINDOWS_HOST_COLLECTOR_PROFILES,
)


CASE_ID = "CASE-20260729-HOST-COLLECT"
RUN_ID = "AGRUN-host-collect"
TOOL_CALL_ID = "AGTC-host-collect"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    runtime.traceusb_home.mkdir(parents=True)
    runtime.cases_root.mkdir()
    runtime.config_dir.mkdir()
    runtime.logs_dir.mkdir()
    create_case_workspace(runtime, CASE_ID, "Host Collection", "")
    input_json = "{}"
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            InvestigationRunRecord(
                run_id=RUN_ID,
                case_id=CASE_ID,
                goal="Collect a fixed Windows host snapshot",
                status="running",
                planner_mode="codex_runtime",
            )
        )
        session.add(
            InvestigationStepRecord(
                step_id="AGSTEP-host-collect",
                run_id=RUN_ID,
                case_id=CASE_ID,
                sequence=1,
                title="Runtime Tool: windows_host_collect",
                tool_name="windows_host_collect",
                tool_version="1.0.0",
                arguments_json=input_json,
                status="running",
                idempotency_key="host-collect",
                runtime_call_id="call-host-collect",
            )
        )
        session.add(
            AgentToolCallRecord(
                tool_call_id=TOOL_CALL_ID,
                run_id=RUN_ID,
                step_id="AGSTEP-host-collect",
                case_id=CASE_ID,
                attempt_no=1,
                tool_name="windows_host_collect",
                tool_version="1.0.0",
                category="command",
                status="running",
                idempotency_key="host-collect",
                input_json=input_json,
                input_sha256=sha256(input_json.encode("utf-8")).hexdigest(),
            )
        )
        session.commit()
    return runtime


def _payload(collector: str) -> dict:
    rows = {
        "processes": [
            {
                "ProcessId": 4104,
                "ParentProcessId": 900,
                "Name": "sample.exe",
                "ExecutablePath": r"C:\Program Files\Sample\sample.exe",
                "CommandLine": r'"C:\Program Files\Sample\sample.exe" --worker',
            }
        ],
        "tcp_connections": [
            {
                "LocalAddress": "192.0.2.10",
                "LocalPort": 53544,
                "RemoteAddress": "203.0.113.23",
                "RemotePort": 443,
                "State": "Established",
                "OwningProcess": 4104,
            }
        ],
        "services": [
            {
                "Name": "SampleSvc",
                "DisplayName": "Sample Service",
                "State": "Running",
                "StartMode": "Auto",
                "PathName": r'"C:\Program Files\Sample\sample.exe" --service',
                "StartName": "LocalSystem",
            }
        ],
    }[collector]
    profile = next(
        item for item in WINDOWS_HOST_COLLECTOR_PROFILES
        if item.collector == collector
    )
    return {
        "schema_version": WINDOWS_HOST_COLLECTOR_OUTPUT_SCHEMA,
        "collector": collector,
        "host_name": "WIN-SYNTHETIC",
        "observed_at": "2026-07-29T03:00:00.0000000Z",
        "row_limit": profile.row_limit,
        "row_count": len(rows),
        "has_more": False,
        "rows": rows,
    }


def _fake_runner(
    runtime: RuntimePaths,
    *,
    failed_collector: str = "",
    uncertain_collector: str = "",
):
    calls: list[dict] = []

    def run(**kwargs):
        calls.append(dict(kwargs))
        command_id = kwargs["command_id"]
        command_text = kwargs["command_text"]
        profile = next(
            item for item in WINDOWS_HOST_COLLECTOR_PROFILES
            if item.command_text == command_text
        )
        command_dir = runtime.case_dir(CASE_ID) / "evidence" / "commands"
        command_dir.mkdir(parents=True, exist_ok=True)
        stdout_path = command_dir / f"{command_id}.stdout.txt"
        stderr_path = command_dir / f"{command_id}.stderr.txt"
        evidence_path = command_dir / f"{command_id}.evidence.json"
        stdout_path.write_text(
            json.dumps(_payload(profile.collector), ensure_ascii=False),
            encoding="utf-8",
            newline="\n",
        )
        stderr_path.write_text("", encoding="utf-8", newline="\n")
        exit_code = 1 if profile.collector == failed_collector else 0
        disposition = (
            "cancelled"
            if profile.collector == uncertain_collector
            else "completed"
        )
        evidence_id = f"EV-CMD-{profile.collector}"
        started_at = "2026-07-29T03:00:00+00:00"
        finished_at = "2026-07-29T03:00:01+00:00"
        stdout_rel_path = runtime.rel_to_home(stdout_path).as_posix()
        stderr_rel_path = runtime.rel_to_home(stderr_path).as_posix()
        evidence_rel_path = runtime.rel_to_home(evidence_path).as_posix()
        evidence_payload = {
            "command_id": command_id,
            "case_id": CASE_ID,
            "task_id": None,
            "generated_by": kwargs["generated_by"],
            "prompt_context_id": kwargs["prompt_context_id"],
            "command_text": command_text,
            "shell_type": "powershell",
            "cwd_abs": str(runtime.case_dir(CASE_ID)),
            "cwd_rel": f"cases/{CASE_ID}",
            "traceusb_home_abs": str(runtime.traceusb_home),
            "case_dir_abs": str(runtime.case_dir(CASE_ID)),
            "stdout_abs_path": str(stdout_path),
            "stderr_abs_path": str(stderr_path),
            "stdout_rel_path": stdout_rel_path,
            "stderr_rel_path": stderr_rel_path,
            "evidence_abs_path": str(evidence_path),
            "evidence_rel_path": evidence_rel_path,
            "exit_code": exit_code if disposition == "completed" else None,
            "started_at": started_at,
            "finished_at": finished_at,
            "evidence_id": evidence_id,
            "disposition": disposition,
        }
        canonical = json.dumps(
            evidence_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        output_sha256 = sha256(
            stdout_path.read_bytes()
            + stderr_path.read_bytes()
            + canonical
        ).hexdigest()
        evidence_path.write_text(
            json.dumps(
                {**evidence_payload, "output_sha256": output_sha256},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
            newline="\n",
        )
        result = CommandResult(
            command_id=command_id,
            case_id=CASE_ID,
            command_text=command_text,
            shell_type="powershell",
            traceusb_home_abs=str(runtime.traceusb_home),
            case_dir_abs=str(runtime.case_dir(CASE_ID)),
            cwd_abs=str(runtime.case_dir(CASE_ID)),
            cwd_rel=f"cases/{CASE_ID}",
            stdout_abs_path=str(stdout_path),
            stderr_abs_path=str(stderr_path),
            stdout_rel_path=stdout_rel_path,
            stderr_rel_path=stderr_rel_path,
            evidence_abs_path=str(evidence_path),
            evidence_rel_path=evidence_rel_path,
            output_sha256=output_sha256,
            exit_code=exit_code if disposition == "completed" else None,
            started_at=started_at,
            finished_at=finished_at,
            evidence_id=evidence_id,
            disposition=disposition,
        )
        with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
            session.add(
                CommandRecord(
                    command_id=command_id,
                    case_id=CASE_ID,
                    generated_by=kwargs["generated_by"],
                    prompt_context_id=kwargs["prompt_context_id"],
                    command_text=command_text,
                    shell_type="powershell",
                    cwd_abs=str(runtime.case_dir(CASE_ID)),
                    cwd_rel=f"cases/{CASE_ID}",
                    traceusb_home_abs=str(runtime.traceusb_home),
                    case_dir_abs=str(runtime.case_dir(CASE_ID)),
                    stdout_abs_path=str(stdout_path),
                    stderr_abs_path=str(stderr_path),
                    stdout_rel_path=stdout_rel_path,
                    stderr_rel_path=stderr_rel_path,
                    evidence_abs_path=str(evidence_path),
                    evidence_rel_path=evidence_rel_path,
                    output_sha256=output_sha256,
                    exit_code=(
                        exit_code if disposition == "completed" else None
                    ),
                    evidence_id=evidence_id,
                )
            )
            session.add(
                EvidenceRecord(
                    evidence_id=evidence_id,
                    case_id=CASE_ID,
                    source_type="command_output",
                    original_filename=evidence_path.name,
                    stored_abs_path=str(evidence_path),
                    stored_rel_path=evidence_rel_path,
                    sha256=output_sha256,
                    size=evidence_path.stat().st_size,
                    parser_status="pending",
                    related_command_id=command_id,
                    notes=json.dumps(
                        {
                            "stdout_abs_path": str(stdout_path),
                            "stderr_abs_path": str(stderr_path),
                            "stdout_rel_path": stdout_rel_path,
                            "stderr_rel_path": stderr_rel_path,
                            "output_sha256": output_sha256,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                )
            )
            session.commit()
        audit_details = {
            **asdict(result),
            "task_id": None,
            "generated_by": kwargs["generated_by"],
            "prompt_context_id": kwargs["prompt_context_id"],
        }
        audit_details.pop("audit_id", None)
        audit_id = append_audit_event(
            runtime.case_dir(CASE_ID),
            (
                "command.finished"
                if disposition == "completed"
                else "command.interrupted"
            ),
            audit_details,
        )
        assert audit_id
        result = replace(result, audit_id=audit_id)
        if profile.collector == uncertain_collector:
            raise CommandExecutionUncertain(
                "cancelled",
                result,
            )
        return result

    return run, calls


def test_host_collection_profiles_are_exact_auto_collect() -> None:
    assert [item.collector for item in WINDOWS_HOST_COLLECTOR_PROFILES] == [
        "processes",
        "tcp_connections",
        "services",
    ]
    for profile in WINDOWS_HOST_COLLECTOR_PROFILES:
        assessment = assess_windows_command(
            profile.command_text,
            "powershell",
        )
        assert assessment.risk_tier is ActionRiskTier.AUTO_COLLECT
        assert assessment.vetted_collection_id == profile.collection_id
        assert len(profile.command_text) < 16_384


@pytest.mark.parametrize(
    "profile",
    WINDOWS_HOST_COLLECTOR_PROFILES,
    ids=lambda item: item.collector,
)
def test_strict_collector_parser_accepts_locked_envelope(
    tmp_path: Path,
    profile,
) -> None:
    path = tmp_path / f"{profile.collector}.json"
    path.write_text(
        json.dumps(_payload(profile.collector), ensure_ascii=False),
        encoding="utf-8",
    )
    parsed = parse_windows_host_collector_output(path, profile)
    assert parsed.collector == profile.collector
    assert parsed.host_name == "WIN-SYNTHETIC"
    assert parsed.row_count == 1
    assert parsed.row_limit == profile.row_limit
    assert parsed.has_more is False
    assert parsed.observed_at.endswith("+00:00")


def test_strict_collector_parser_rejects_schema_type_and_ip_drift(
    tmp_path: Path,
) -> None:
    profile = next(
        item for item in WINDOWS_HOST_COLLECTOR_PROFILES
        if item.collector == "tcp_connections"
    )
    invalid_payloads = []
    wrong_schema = _payload(profile.collector)
    wrong_schema["unexpected"] = True
    invalid_payloads.append(wrong_schema)
    wrong_count = _payload(profile.collector)
    wrong_count["row_count"] = True
    invalid_payloads.append(wrong_count)
    wrong_ip = _payload(profile.collector)
    wrong_ip["rows"][0]["RemoteAddress"] = "203.000.113.023"
    invalid_payloads.append(wrong_ip)
    duplicate = (
        '{"schema_version":"traceusb.windows_host_collector_output.v1",'
        '"schema_version":"traceusb.windows_host_collector_output.v1"}'
    )
    for index, payload in enumerate(invalid_payloads):
        path = tmp_path / f"invalid-{index}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(
            WindowsHostCollectionError,
            match="Collector",
        ):
            parse_windows_host_collector_output(path, profile)
    duplicate_path = tmp_path / "duplicate.json"
    duplicate_path.write_text(duplicate, encoding="utf-8")
    with pytest.raises(WindowsHostCollectionError):
        parse_windows_host_collector_output(duplicate_path, profile)


def test_strict_collector_parser_preserves_multiline_text_and_canonicalizes_ip(
    tmp_path: Path,
) -> None:
    process_profile = next(
        item for item in WINDOWS_HOST_COLLECTOR_PROFILES
        if item.collector == "processes"
    )
    process_payload = _payload("processes")
    process_payload["rows"][0]["CommandLine"] = "line one\r\nline two"
    process_path = tmp_path / "processes.json"
    process_path.write_text(json.dumps(process_payload), encoding="utf-8")
    parsed_process = parse_windows_host_collector_output(
        process_path,
        process_profile,
    )
    assert parsed_process.rows[0]["CommandLine"] == "line one\r\nline two"

    network_profile = next(
        item for item in WINDOWS_HOST_COLLECTOR_PROFILES
        if item.collector == "tcp_connections"
    )
    network_payload = _payload("tcp_connections")
    network_payload["rows"][0]["RemoteAddress"] = (
        "0:0:0:0:0:0:0:1"
    )
    network_path = tmp_path / "network.json"
    network_path.write_text(json.dumps(network_payload), encoding="utf-8")
    parsed_network = parse_windows_host_collector_output(
        network_path,
        network_profile,
    )
    assert parsed_network.rows[0]["RemoteAddress"] == "::1"


def test_strict_collector_parser_rejects_inconsistent_has_more(
    tmp_path: Path,
) -> None:
    profile = next(
        item for item in WINDOWS_HOST_COLLECTOR_PROFILES
        if item.collector == "services"
    )
    payload = _payload("services")
    payload["has_more"] = True
    path = tmp_path / "services.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(
        WindowsHostCollectionError,
        match="truncation sentinel",
    ):
        parse_windows_host_collector_output(path, profile)


def test_collect_windows_host_writes_canonical_evidence_and_audit(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    result = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert result["collection_status"] == "completed"
    assert result["coverage"] == {
        "requested_collectors": 3,
        "completed_collectors": 3,
        "failed_collectors": 0,
        "row_limit_reached": False,
        "tcp_only": True,
    }
    assert len(calls) == 3
    assert all(call["generated_by"] == "windows_host_collection" for call in calls)
    assert all(call["prompt_context_id"] == TOOL_CALL_ID for call in calls)
    assert len(result["evidence_refs"]) == 4
    assert len(result["command_evidence_refs"]) == 3
    assert result["confirmed_fact"] is False
    assert result["host_compromise_confirmed"] is False

    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == CASE_ID)
            .order_by(EvidenceRecord.source_type)
        ).all()
        audit = session.get(AuditEventRecord, result["audit_id"])
    assert {item.source_type for item in records} == {
        "command_output",
        "windows_host_collection_manifest",
        "windows_netstat",
        "windows_process",
        "windows_services",
    }
    assert audit is not None
    assert audit.action_type == "windows_host_collection.completed"
    assert '"confirmed_fact":false' in audit.details_json

    by_source = {
        item.source_type: item
        for item in records
        if item.source_type != "command_output"
    }
    processes = parse_windows_process_csv_rows(
        load_csv_rows(Path(by_source["windows_process"].stored_abs_path)),
        by_source["windows_process"].evidence_id,
    )
    connections = parse_windows_netstat_csv_rows(
        load_csv_rows(Path(by_source["windows_netstat"].stored_abs_path)),
        by_source["windows_netstat"].evidence_id,
    )
    services = parse_services_json(
        Path(by_source["windows_services"].stored_abs_path).read_text(
            encoding="utf-8"
        ),
        by_source["windows_services"].evidence_id,
    )
    assert processes[0].process_name == "sample.exe"
    assert connections[0].process_name == "sample.exe"
    assert connections[0].remote_address == "203.0.113.23"
    assert services[0]["name"] == "SampleSvc"


def test_collect_windows_host_preserves_partial_failure(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, _calls = _fake_runner(runtime, failed_collector="services")
    result = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert result["collection_status"] == "partial"
    assert result["coverage"]["completed_collectors"] == 2
    assert result["coverage"]["failed_collectors"] == 1
    sections = {item["collector"]: item for item in result["sections"]}
    assert sections["services"]["status"] == "failed"
    assert sections["services"]["error_code"] == "collector_command_failed"
    assert sections["services"]["evidence_id"] == ""
    assert "partial_collection" in result["limitations"]
    assert len(result["evidence_refs"]) == 3


def test_collect_windows_host_adopts_completed_snapshot_without_rerun(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    first = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    second = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert first["adopted"] is False
    assert second["adopted"] is True
    assert second["evidence_refs"] == first["evidence_refs"]
    assert second["audit_refs"] == first["audit_refs"]
    assert len(calls) == 3


def test_collect_windows_host_rejects_tampered_command_authority_on_adoption(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    result = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        command_evidence = session.get(
            EvidenceRecord,
            result["command_evidence_refs"][0],
        )
    assert command_evidence is not None
    Path(command_evidence.stored_abs_path).write_text(
        '{"tampered":true}',
        encoding="utf-8",
    )
    with pytest.raises(WindowsHostCollectionOutcomeUnknown):
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 3


def test_collect_windows_host_rejects_missing_command_audit_authority(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)

    def missing_audit_runner(**kwargs):
        result = runner(**kwargs)
        with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
            audit = session.get(AuditEventRecord, result.audit_id)
            assert audit is not None
            session.delete(audit)
            session.commit()
        return result

    with pytest.raises(WindowsHostCollectionOutcomeUnknown) as raised:
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=missing_audit_runner,
            platform_name="nt",
        )
    assert len(calls) == 1
    assert (
        raised.value.snapshot["sections"][0]["error_code"]
        == "collector_command_authority_invalid"
    )


def test_collect_windows_host_known_derived_write_failure_preserves_command_refs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)

    def fail_write(*_args, **_kwargs):
        raise OSError("synthetic derived write failure")

    monkeypatch.setattr(
        host_collection_module,
        "_write_process_csv",
        fail_write,
    )
    with pytest.raises(WindowsHostCollectionError) as raised:
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert raised.value.code == "windows_host_collection_write_failed"
    assert raised.value.snapshot["collection_status"] == "failed"
    assert raised.value.snapshot["command_results_preserved"] is True
    assert len(raised.value.snapshot["sections"]) == 3
    assert len(calls) == 3
    collection_root = (
        runtime.case_dir(CASE_ID) / "evidence" / "host_collections"
    )
    assert not any(collection_root.iterdir())


def test_collect_windows_host_returns_failed_manifest_when_all_sections_fail(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)

    def runner(**kwargs):
        profile = next(
            item for item in WINDOWS_HOST_COLLECTOR_PROFILES
            if item.command_text == kwargs["command_text"]
        )
        fake, _calls = _fake_runner(
            runtime,
            failed_collector=profile.collector,
        )
        return fake(**kwargs)

    result = collect_windows_host(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert result["collection_status"] == "failed"
    assert result["coverage"]["completed_collectors"] == 0
    assert result["coverage"]["failed_collectors"] == 3
    assert len(result["evidence_refs"]) == 1
    assert result["artifacts"][0]["artifact_type"] == (
        "windows_host_collection_manifest"
    )


def test_collect_windows_host_stops_on_uncertain_command(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(
        runtime,
        uncertain_collector="tcp_connections",
    )
    with pytest.raises(WindowsHostCollectionOutcomeUnknown) as raised:
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 2
    assert raised.value.snapshot["collection_status"] == "partial"
    assert raised.value.snapshot["sections"][-1]["status"] == "outcome_unknown"
    assert not list(
        (runtime.case_dir(CASE_ID) / "evidence" / "host_collections").glob(
            "WHC-*"
        )
    )


def test_collect_windows_host_blocks_non_windows_before_side_effects(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    with pytest.raises(WindowsHostCollectionError) as raised:
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="posix",
        )
    assert raised.value.code == "windows_host_platform_unsupported"
    assert calls == []


def test_collect_windows_host_rejects_phantom_runtime_authority_before_commands(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, TOOL_CALL_ID)
        assert call is not None
        session.delete(call)
        session.commit()

    with pytest.raises(WindowsHostCollectionError) as raised:
        collect_windows_host(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )

    assert raised.value.code == "windows_host_runtime_authority_invalid"
    assert calls == []
