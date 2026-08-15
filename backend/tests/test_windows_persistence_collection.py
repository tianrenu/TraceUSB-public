from __future__ import annotations

from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
from sqlmodel import select

import app.services.windows_persistence_collection as collection_module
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
from app.services.audit import append_audit_event
from app.services.cases import create_case_workspace
from app.services.command_executor import (
    CommandExecutionUncertain,
    CommandResult,
)
from app.services.parsers.persistence import (
    parse_run_keys_text,
    parse_scheduled_tasks_csv,
    parse_startup_commands_json,
    parse_wmi_persistence_json,
)
from app.services.windows_persistence_collection import (
    WindowsPersistenceCollectionError,
    WindowsPersistenceCollectionOutcomeUnknown,
    collect_windows_persistence,
)
from app.services.windows_persistence_collection_profile import (
    WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA,
    WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
)


CASE_ID = "CASE-20260729-PERSIST-COLLECT"
RUN_ID = "AGRUN-persist-collect"
TOOL_CALL_ID = "AGTC-persist-collect"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    runtime.traceusb_home.mkdir(parents=True)
    runtime.cases_root.mkdir()
    runtime.config_dir.mkdir()
    runtime.logs_dir.mkdir()
    create_case_workspace(runtime, CASE_ID, "Persistence Collection", "")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            InvestigationRunRecord(
                run_id=RUN_ID,
                case_id=CASE_ID,
                goal="Collect a fixed Windows persistence snapshot",
                status="running",
                planner_mode="codex_runtime",
            )
        )
        session.add(
            InvestigationStepRecord(
                step_id="AGSTEP-persist-collect",
                run_id=RUN_ID,
                case_id=CASE_ID,
                sequence=1,
                title="Runtime Tool: windows_persistence_collect",
                tool_name="windows_persistence_collect",
                tool_version="1.0.0",
                arguments_json="{}",
                status="running",
                idempotency_key="persist-collect",
                runtime_call_id="call-persist-collect",
            )
        )
        session.add(
            AgentToolCallRecord(
                tool_call_id=TOOL_CALL_ID,
                run_id=RUN_ID,
                step_id="AGSTEP-persist-collect",
                case_id=CASE_ID,
                attempt_no=1,
                tool_name="windows_persistence_collect",
                tool_version="1.0.0",
                category="command",
                status="running",
                idempotency_key="persist-collect",
                input_json="{}",
                input_sha256=sha256(b"{}").hexdigest(),
            )
        )
        session.commit()
    return runtime


def _payload(collector: str, *, host_name: str = "WIN-SYNTHETIC") -> dict:
    rows = {
        "scheduled_tasks": [
            {
                "TaskName": "CacheUpdate",
                "TaskPath": "\\Synthetic\\",
                "Action": (
                    '"C:\\Users\\analyst\\AppData\\Roaming\\cache.exe" --task'
                ),
                "RunAsUser": "SYSTEM",
                "Author": "Synthetic Lab",
                "State": "Ready",
                "RunLevel": "Highest",
                "LogonType": "ServiceAccount",
                "ActionCount": 1,
                "TriggerCount": 1,
            }
        ],
        "startup_commands": [
            {
                "Name": "SyntheticUpdater",
                "Command": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\updater.exe --silent"
                ),
                "Location": (
                    "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"
                ),
                "User": "WIN-SYNTHETIC\\analyst",
                "UserSID": "S-1-5-21-1000",
            }
        ],
        "run_keys": [
            {
                "KeyPath": (
                    "HKEY_USERS\\S-1-5-21-1000\\Software\\Microsoft\\Windows"
                    "\\CurrentVersion\\RunOnce"
                ),
                "Name": "SyntheticBeacon",
                "ValueType": "String",
                "Data": (
                    "powershell.exe -NoProfile -File "
                    "C:\\Users\\analyst\\AppData\\Roaming\\beacon.ps1"
                ),
                "UserSID": "S-1-5-21-1000",
            }
        ],
        "wmi_persistence": [
            {
                "Kind": "consumer",
                "Namespace": "root\\subscription",
                "Name": "SyntheticConsumer",
                "ConsumerType": "CommandLineEventConsumer",
                "Query": "",
                "QueryLanguage": "",
                "EventNamespace": "",
                "CommandLineTemplate": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                ),
                "ExecutablePath": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                ),
                "ScriptingEngine": "",
                "ScriptText": "",
                "FilterRef": "",
                "ConsumerRef": "",
            }
        ],
    }[collector]
    profile = next(
        item
        for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
        if item.collector == collector
    )
    return {
        "schema_version": WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA,
        "collector": collector,
        "host_name": host_name,
        "observed_at": "2026-07-29T06:00:00.0000000Z",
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
    mismatch_collector: str = "",
):
    calls: list[dict] = []

    def run(**kwargs):
        calls.append(dict(kwargs))
        command_id = kwargs["command_id"]
        command_text = kwargs["command_text"]
        profile = next(
            item
            for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
            if item.command_text == command_text
        )
        command_dir = runtime.case_dir(CASE_ID) / "evidence" / "commands"
        command_dir.mkdir(parents=True, exist_ok=True)
        stdout_path = command_dir / f"{command_id}.stdout.txt"
        stderr_path = command_dir / f"{command_id}.stderr.txt"
        evidence_path = command_dir / f"{command_id}.evidence.json"
        stdout_path.write_text(
            json.dumps(
                _payload(
                    profile.collector,
                    host_name=(
                        "WIN-OTHER"
                        if profile.collector == mismatch_collector
                        else "WIN-SYNTHETIC"
                    ),
                ),
                ensure_ascii=False,
            ),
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
        evidence_id = f"EV-CMD-PERSIST-{profile.collector}"
        started_at = "2026-07-29T06:00:00+00:00"
        finished_at = "2026-07-29T06:00:01+00:00"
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
        result = replace(result, audit_id=audit_id)
        if profile.collector == uncertain_collector:
            raise CommandExecutionUncertain("cancelled", result)
        return result

    return run, calls


def test_collect_windows_persistence_writes_four_chains_and_manifest(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    result = collect_windows_persistence(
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
        "requested_collectors": 4,
        "completed_collectors": 4,
        "failed_collectors": 0,
        "row_limit_reached": False,
        "run_keys_loaded_hives_best_effort": True,
        "wmi_namespace": "root\\subscription",
    }
    assert len(calls) == 4
    assert all(
        call["generated_by"] == "windows_persistence_collection"
        for call in calls
    )
    assert all(call["prompt_context_id"] == TOOL_CALL_ID for call in calls)
    assert len(result["evidence_refs"]) == 5
    assert len(result["command_evidence_refs"]) == 4
    assert result["confirmed_fact"] is False
    assert result["malware_confirmed"] is False
    assert result["incident_attribution"] is False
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
        "windows_persistence_collection_manifest",
        "windows_run_keys",
        "windows_scheduled_tasks",
        "windows_startup_commands",
        "windows_wmi_persistence",
    }
    assert audit is not None
    assert audit.action_type == "windows_persistence_collection.completed"
    assert '"confirmed_fact":false' in audit.details_json

    by_source = {
        item.source_type: item
        for item in records
        if item.source_type != "command_output"
    }
    scheduled = parse_scheduled_tasks_csv(
        Path(by_source["windows_scheduled_tasks"].stored_abs_path).read_text(
            encoding="utf-8"
        ),
        by_source["windows_scheduled_tasks"].evidence_id,
    )
    startup = parse_startup_commands_json(
        Path(by_source["windows_startup_commands"].stored_abs_path).read_text(
            encoding="utf-8"
        ),
        by_source["windows_startup_commands"].evidence_id,
    )
    run_keys = parse_run_keys_text(
        Path(by_source["windows_run_keys"].stored_abs_path).read_text(
            encoding="utf-8"
        ),
        by_source["windows_run_keys"].evidence_id,
    )
    wmi = parse_wmi_persistence_json(
        Path(by_source["windows_wmi_persistence"].stored_abs_path).read_text(
            encoding="utf-8"
        ),
        by_source["windows_wmi_persistence"].evidence_id,
    )
    assert scheduled[0]["name"] == "CacheUpdate"
    assert startup[0]["name"] == "SyntheticUpdater"
    assert run_keys[0]["name"] == "SyntheticBeacon"
    assert wmi[0]["kind"] == "wmi_event_consumer"


def test_collect_windows_persistence_preserves_partial_failure(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, _calls = _fake_runner(
        runtime,
        failed_collector="wmi_persistence",
    )
    result = collect_windows_persistence(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    sections = {item["collector"]: item for item in result["sections"]}
    assert result["collection_status"] == "partial"
    assert result["coverage"]["completed_collectors"] == 3
    assert result["coverage"]["failed_collectors"] == 1
    assert sections["wmi_persistence"]["status"] == "failed"
    assert (
        sections["wmi_persistence"]["error_code"]
        == "collector_command_failed"
    )
    assert sections["wmi_persistence"]["evidence_id"] == ""
    assert "partial_collection" in result["limitations"]
    assert len(result["evidence_refs"]) == 4


def test_collect_windows_persistence_adopts_completed_without_rerun(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    first = collect_windows_persistence(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    second = collect_windows_persistence(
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
    assert len(calls) == 4


def test_collect_windows_persistence_rejects_tampered_adoption(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    result = collect_windows_persistence(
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
    with pytest.raises(WindowsPersistenceCollectionOutcomeUnknown):
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 4


def test_collect_windows_persistence_rejects_tampered_derived_evidence(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    result = collect_windows_persistence(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        derived = session.get(EvidenceRecord, result["evidence_refs"][0])
    assert derived is not None
    Path(derived.stored_abs_path).write_text(
        "tampered",
        encoding="utf-8",
    )
    with pytest.raises(WindowsPersistenceCollectionOutcomeUnknown):
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 4


def test_collect_windows_persistence_recovers_after_audit_mirror_uncertainty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    real_mirror = collection_module.mirror_existing_audit_event

    def fail_collection_mirror(*_args, **_kwargs):
        raise OSError("synthetic collection audit mirror failure")

    monkeypatch.setattr(
        collection_module,
        "mirror_existing_audit_event",
        fail_collection_mirror,
    )
    with pytest.raises(WindowsPersistenceCollectionOutcomeUnknown):
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 4

    monkeypatch.setattr(
        collection_module,
        "mirror_existing_audit_event",
        real_mirror,
    )
    adopted = collect_windows_persistence(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert adopted["adopted"] is True
    assert adopted["collection_status"] == "completed"
    assert len(calls) == 4


def test_collect_windows_persistence_rejects_missing_command_audit(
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

    with pytest.raises(WindowsPersistenceCollectionOutcomeUnknown) as raised:
        collect_windows_persistence(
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


def test_collect_windows_persistence_known_write_failure_cleans_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)

    def fail_write(*_args, **_kwargs):
        raise OSError("synthetic derived write failure")

    monkeypatch.setattr(
        collection_module,
        "_write_scheduled_tasks_csv",
        fail_write,
    )
    with pytest.raises(WindowsPersistenceCollectionError) as raised:
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert (
        raised.value.code
        == "windows_persistence_collection_write_failed"
    )
    assert raised.value.snapshot["collection_status"] == "failed"
    assert raised.value.snapshot["command_results_preserved"] is True
    assert len(raised.value.snapshot["sections"]) == 4
    assert len(calls) == 4
    root = (
        runtime.case_dir(CASE_ID)
        / "evidence"
        / "persistence_collections"
    )
    assert not any(root.iterdir())


def test_collect_windows_persistence_returns_failed_manifest(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)

    def runner(**kwargs):
        profile = next(
            item
            for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
            if item.command_text == kwargs["command_text"]
        )
        fake, _calls = _fake_runner(
            runtime,
            failed_collector=profile.collector,
        )
        return fake(**kwargs)

    result = collect_windows_persistence(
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
    assert result["coverage"]["failed_collectors"] == 4
    assert len(result["evidence_refs"]) == 1
    assert result["artifacts"][0]["artifact_type"] == (
        "windows_persistence_collection_manifest"
    )


def test_collect_windows_persistence_stops_on_uncertain_command(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(
        runtime,
        uncertain_collector="run_keys",
    )
    with pytest.raises(WindowsPersistenceCollectionOutcomeUnknown) as raised:
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert len(calls) == 3
    assert raised.value.snapshot["collection_status"] == "partial"
    assert raised.value.snapshot["sections"][-1]["status"] == (
        "outcome_unknown"
    )
    assert not list(
        (
            runtime.case_dir(CASE_ID)
            / "evidence"
            / "persistence_collections"
        ).glob("WPC-*")
    )


def test_collect_windows_persistence_rejects_host_mismatch(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, _calls = _fake_runner(
        runtime,
        mismatch_collector="wmi_persistence",
    )
    result = collect_windows_persistence(
        runtime,
        CASE_ID,
        run_id=RUN_ID,
        tool_call_id=TOOL_CALL_ID,
        cancellation=None,
        command_runner=runner,
        platform_name="nt",
    )
    assert result["collection_status"] == "failed"
    assert all(
        section["error_code"] == "collector_host_mismatch"
        for section in result["sections"]
    )
    assert len(result["evidence_refs"]) == 1


def test_collect_windows_persistence_blocks_non_windows_and_phantom_authority(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runner, calls = _fake_runner(runtime)
    with pytest.raises(WindowsPersistenceCollectionError) as raised:
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="posix",
        )
    assert (
        raised.value.code
        == "windows_persistence_platform_unsupported"
    )
    assert calls == []

    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, TOOL_CALL_ID)
        assert call is not None
        session.delete(call)
        session.commit()
    with pytest.raises(WindowsPersistenceCollectionError) as raised:
        collect_windows_persistence(
            runtime,
            CASE_ID,
            run_id=RUN_ID,
            tool_call_id=TOOL_CALL_ID,
            cancellation=None,
            command_runner=runner,
            platform_name="nt",
        )
    assert raised.value.code == (
        "windows_persistence_runtime_authority_invalid"
    )
    assert calls == []
