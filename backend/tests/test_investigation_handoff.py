import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.db.models import GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_case,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.command_executor import execute_command
from app.services.evidence import import_file_as_evidence
from app.services.investigation_handoff import (
    InvestigationHandoffError,
    InvestigationHandoffIntegrityError,
    export_investigation_handoff,
    list_investigation_handoffs,
    resolve_investigation_handoff_download,
    restore_investigation_handoff,
    _project_continuation_readiness,
)
from app.services.log_import import import_evidence_path
from app.services.reports import save_final_report_draft_artifact


def _seed_handoff_case(
    home: Path,
    case_id: str = "CASE-20260729-HANDOFF",
):
    runtime = RuntimePaths.from_home(home)
    workspace = create_case_workspace(
        runtime,
        case_id,
        "Offline Handoff Case",
        "Trace Lab",
    )
    source = home / "handoff-firewall.csv"
    source.write_text(
        "event_time,src_ip,src_port,dst_ip,dst_port,protocol,action\n"
        "2026-07-29T01:02:03Z,10.20.30.40,51000,203.0.113.80,443,tcp,allow\n",
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "firewall_log",
    )
    screenshot_source = home / "screen.png"
    screenshot_source.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-handoff-screen")
    screenshot = import_file_as_evidence(
        runtime,
        case_id,
        screenshot_source,
        "screenshot",
        2,
    )
    command = execute_command(
        runtime,
        case_id=case_id,
        command_id="CMD-HANDOFF-0001",
        command_text="echo offline-handoff-command",
        shell_type="cmd",
        timeout_seconds=30,
    )
    report = save_final_report_draft_artifact(runtime, case_id)
    with create_session(workspace.case_dir_abs / "case.db") as session:
        session.add(
            GraphNodeRecord(
                node_id="NODE-HANDOFF-HOST",
                case_id=case_id,
                node_type="host",
                label="host-offline",
            )
        )
        session.add(
            GraphNodeRecord(
                node_id="NODE-HANDOFF-IP",
                case_id=case_id,
                node_type="ip",
                label="203.0.113.80",
            )
        )
        session.add(
            GraphEdgeRecord(
                edge_id="EDGE-HANDOFF-OBSERVED",
                case_id=case_id,
                source_node_id="NODE-HANDOFF-HOST",
                target_node_id="NODE-HANDOFF-IP",
                edge_type="observed",
                evidence_id=evidence.evidence_id,
            )
        )
        session.add(
            TaskRecord(
                task_id="TASK-HANDOFF-0001",
                case_id=case_id,
                title="Collect target host process and network state",
                status="waiting_customer",
                priority=10,
                blocker_reason="Target host is offline from the investigation network.",
                related_evidence_id=evidence.evidence_id,
                source="test",
            )
        )
        session.commit()
    append_audit_event(
        workspace.case_dir_abs,
        "handoff.seeded",
        {
            "case_id": case_id,
            "evidence_ids": [evidence.evidence_id, screenshot.evidence_id],
            "next_action": "Collect fresh target state when authorized.",
        },
    )
    return (
        runtime,
        workspace,
        evidence,
        screenshot,
        command,
        report,
    )


def _read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _assert_no_absolute_metadata(value):
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            assert not lowered.endswith("_abs_path")
            assert not lowered.endswith("_abs")
            assert lowered not in {
                "traceusb_home_abs",
                "case_dir_abs",
                "cwd_abs",
                "stored_abs_path",
                "stdout_abs_path",
                "stderr_abs_path",
            }
            _assert_no_absolute_metadata(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_absolute_metadata(item)


def test_continuation_readiness_is_three_state_and_bounded():
    ready = _project_continuation_readiness(
        artifact_status="ready",
        integrity_verified=True,
        snapshot={
            "authority": {
                "verified_claim_authority": {
                    "verified_claim_ids": ["CLM-READY"],
                    "evidence_ids": ["EV-READY"],
                    "claim_audit_ids": ["AUD-READY"],
                },
                "advisory_claim_ids": [],
                "advisory_evidence_ids": [],
                "case_findings_invalid_count": 0,
            },
            "advisory_findings": [],
            "investigation_review": {"hypotheses": [{"kind": "no_open_hypothesis"}]},
            "status": {"blockers": []},
            "tasks": [],
            "warnings": [],
            "agent_run_history": {"truncated": False},
        },
        warnings=[],
    )
    assert ready["status"] == "ready"
    assert ready["confirmed_fact"] is False
    assert ready["claim_refs"] == ["CLM-READY"]

    review = _project_continuation_readiness(
        artifact_status="ready",
        integrity_verified=True,
        snapshot={
            "authority": {
                "verified_claim_authority": {"verified_claim_ids": []},
                "advisory_claim_ids": ["CLM-ADVISORY"],
                "advisory_evidence_ids": ["EV-ADVISORY"],
                "case_findings_invalid_count": 0,
            },
            "advisory_findings": [{"claim_id": "CLM-ADVISORY"}],
            "investigation_review": {"hypotheses": [{"kind": "open"}]},
            "status": {"blockers": [{"task_id": "TASK-BLOCKED"}]},
            "tasks": [{"task_id": "TASK-BLOCKED", "status": "blocked"}],
            "warnings": [],
            "agent_run_history": {"truncated": False},
        },
        warnings=[],
    )
    assert review["status"] == "review_required"
    assert {
        "advisory_findings_present",
        "no_verified_claims",
        "open_hypotheses",
        "open_blockers",
    } <= set(review["reason_codes"])
    assert review["claim_refs"] == ["CLM-ADVISORY"]
    assert review["evidence_refs"] == ["EV-ADVISORY"]
    assert review["task_refs"] == ["TASK-BLOCKED"]

    unavailable = _project_continuation_readiness(
        artifact_status="integrity_metadata_mismatch",
        integrity_verified=False,
        snapshot=None,
        warnings=["handoff_integrity_verification_failed"],
    )
    assert unavailable["status"] == "unavailable"
    assert unavailable["confirmed_fact"] is False
    assert unavailable["next_actions"] == ["repair_or_reexport_handoff"]
def _mutate_outer_zip(
    source_path: str | Path,
    *,
    replace_member: str | None = None,
    replacement: bytes = b"tampered",
    extra_member: tuple[str, bytes] | None = None,
) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(source_path) as source, zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == replace_member:
                payload = replacement
            compression = (
                zipfile.ZIP_STORED
                if info.filename == "traceusb/case-archive.zip"
                else zipfile.ZIP_DEFLATED
            )
            target.writestr(info.filename, payload, compress_type=compression)
        if extra_member is not None:
            target.writestr(extra_member[0], extra_member[1])
    return output.getvalue()


def _mutate_outer_manifest(
    source_path: str | Path,
    mutate,
) -> bytes:
    with zipfile.ZipFile(source_path) as source:
        manifest = json.loads(source.read("manifest.json").decode("utf-8"))
    mutate(manifest)
    return _mutate_outer_zip(
        source_path,
        replace_member="manifest.json",
        replacement=json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8"),
    )


def test_export_handoff_contains_open_projection_and_complete_case_archive(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv(
        "MiniMax_API_KEY",
        "handoff-system-secret-value-123456",
    )
    (
        runtime,
        workspace,
        evidence,
        screenshot,
        command,
        report,
    ) = _seed_handoff_case(tmp_path)

    result = export_investigation_handoff(runtime, workspace.case_id)

    assert result["schema_version"] == "traceusb.investigation_handoff.v1"
    assert result["case_id"] == workspace.case_id
    assert result["handoff_id"].startswith("IHO-")
    assert result["component_count"] == 6
    assert result["case_archive"]["file_count"] > 0
    assert result["open_snapshot_summary"]["evidence_count"] == 3
    assert result["open_snapshot_summary"]["task_count"] == 1
    assert result["open_snapshot_summary"]["command_count"] == 1
    assert result["audit"]["action_type"] == "investigation.handoff.exported"
    assert result["side_effects"]["calls_llm"] is False
    assert result["side_effects"]["executes_commands"] is False

    for key in (
        "manifest_json_abs_path",
        "snapshot_json_abs_path",
        "readme_zh_abs_path",
        "readme_en_abs_path",
        "zip_abs_path",
    ):
        assert Path(result[key]).is_file()
    assert hashlib.sha256(Path(result["zip_abs_path"]).read_bytes()).hexdigest() == result[
        "zip_sha256"
    ]

    manifest = _read_json(result["manifest_json_abs_path"])
    snapshot = _read_json(result["snapshot_json_abs_path"])
    assert manifest["handoff_id"] == result["handoff_id"]
    assert manifest["integrity"]["component_count"] == 6
    assert manifest["case_archive"]["archive_id"] == result["case_archive"]["archive_id"]
    assert snapshot["case_id"] == workspace.case_id
    assert snapshot["authority"]["complete_authority"] == "traceusb/case-archive.zip"
    assert snapshot["agent_run_history"]["truncated"] is False
    assert evidence.evidence_id in {
        item["evidence_id"] for item in snapshot["evidence"]
    }
    assert screenshot.evidence_id in {
        item["evidence_id"] for item in snapshot["evidence"]
    }
    assert command.command_id in {
        item["command_id"] for item in snapshot["commands"]
    }
    assert any(
        event["action_type"] == "case.archive.exported"
        for event in snapshot["audit_events"]
    )
    assert any(
        item["task_id"] == "TASK-HANDOFF-0001"
        for item in snapshot["tasks"]
    )
    serialized_control = json.dumps(
        {"manifest": manifest, "snapshot": snapshot},
        ensure_ascii=False,
    )
    assert "handoff-system-secret-value-123456" not in serialized_control
    assert "MiniMax_API_KEY" not in serialized_control
    assert str(tmp_path.resolve()) not in serialized_control
    _assert_no_absolute_metadata(snapshot)

    component_by_id = {
        item["component_id"]: item for item in manifest["components"]
    }
    with zipfile.ZipFile(result["zip_abs_path"]) as handoff_zip:
        assert set(handoff_zip.namelist()) == {
            "manifest.json",
            "README.zh-CN.md",
            "README.en-US.md",
            "open/case-snapshot.json",
            "traceusb/case-archive-manifest.json",
            "traceusb/case-archive-manifest.md",
            "traceusb/case-archive.zip",
        }
        for item in manifest["components"]:
            payload = handoff_zip.read(item["bundle_rel_path"])
            assert len(payload) == item["size"]
            assert hashlib.sha256(payload).hexdigest() == item["sha256"]

        nested_bytes = handoff_zip.read("traceusb/case-archive.zip")
        assert hashlib.sha256(nested_bytes).hexdigest() == component_by_id[
            "case_archive_zip"
        ]["sha256"]
        with zipfile.ZipFile(io.BytesIO(nested_bytes)) as nested:
            names = set(nested.namelist())
            assert (
                f"case/{workspace.case_id}/"
                f"{Path(evidence.stored_rel_path).relative_to(Path('cases') / workspace.case_id).as_posix()}"
            ) in names
            assert (
                f"case/{workspace.case_id}/"
                f"{Path(screenshot.stored_rel_path).relative_to(Path('cases') / workspace.case_id).as_posix()}"
            ) in names
            assert (
                f"case/{workspace.case_id}/"
                f"{Path(command.stdout_rel_path).relative_to(Path('cases') / workspace.case_id).as_posix()}"
            ) in names
            assert (
                f"case/{workspace.case_id}/"
                f"{Path(report['rel_path']).relative_to(Path('cases') / workspace.case_id).as_posix()}"
            ) in names


def test_handoff_history_is_read_only_and_download_revalidates_hash(tmp_path):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-HISTORY",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    audits_before = list_audit_events(runtime, workspace.case_id)

    history = list_investigation_handoffs(runtime, workspace.case_id)
    audits_after = list_audit_events(runtime, workspace.case_id)

    assert audits_after == audits_before
    assert history["schema_version"] == "traceusb.investigation_handoff.list.v2"
    assert history["total"] == 1
    assert history["returned"] == 1
    item = history["handoffs"][0]
    assert item["handoff_id"] == exported["handoff_id"]
    assert item["status"] == "ready"
    assert item["warnings"] == []
    assert item["zip_sha256"] == exported["zip_sha256"]
    assert item["integrity_verification"] == "verified_at_list"
    assert item["continuation_readiness"]["status"] == "review_required"
    assert "open_blockers" in item["continuation_readiness"]["reason_codes"]
    assert "no_verified_claims" in item["continuation_readiness"]["reason_codes"]

    resolved = resolve_investigation_handoff_download(
        runtime,
        workspace.case_id,
        exported["handoff_id"],
        "zip",
    )
    assert resolved["path"] == Path(exported["zip_abs_path"])
    assert resolved["sha256"] == exported["zip_sha256"]

    snapshot_path = Path(exported["snapshot_json_abs_path"])
    snapshot_path.write_text('{"tampered":true}\n', encoding="utf-8")

    history_after_tamper = list_investigation_handoffs(runtime, workspace.case_id)
    tampered_item = history_after_tamper["handoffs"][0]
    assert tampered_item["status"] == "integrity_metadata_mismatch"
    assert "handoff_integrity_verification_failed" in tampered_item["warnings"]
    assert tampered_item["integrity_verification"] == "deferred_until_download"
    assert tampered_item["continuation_readiness"]["status"] == "unavailable"
    assert tampered_item["continuation_readiness"]["confirmed_fact"] is False
    assert tampered_item["continuation_readiness"]["next_actions"] == [
        "repair_or_reexport_handoff"
    ]

    with pytest.raises(
        InvestigationHandoffIntegrityError,
        match="match",
    ):
        resolve_investigation_handoff_download(
            runtime,
            workspace.case_id,
            exported["handoff_id"],
            "snapshot_json",
        )


def test_handoff_history_degrades_one_incomplete_snapshot_without_failing_list(
    tmp_path,
):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-DEGRADED",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    bad_id = "IHO-20260729T010203Z-deadbeef"
    bad_dir = (
        tmp_path
        / "exports"
        / "investigation-handoffs"
        / workspace.case_id
        / bad_id
    )
    bad_dir.mkdir(parents=True)
    (bad_dir / "manifest.json").write_text("{not-json", encoding="utf-8")

    history = list_investigation_handoffs(runtime, workspace.case_id)
    by_id = {item["handoff_id"]: item for item in history["handoffs"]}

    assert by_id[exported["handoff_id"]]["status"] == "ready"
    assert by_id[bad_id]["status"] == "invalid_manifest"
    assert "manifest_json_invalid" in by_id[bad_id]["warnings"]
    assert "zip_missing" in by_id[bad_id]["warnings"]


def test_restore_handoff_to_new_home_preserves_case_and_rewrites_paths(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, evidence, screenshot, command, *_ = _seed_handoff_case(
        source_home,
        "CASE-20260729-HANDOFF-RESTORE",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    handoff_bytes = Path(exported["zip_abs_path"]).read_bytes()

    target_runtime = RuntimePaths.from_home(target_home)
    restored = restore_investigation_handoff(
        target_runtime,
        io.BytesIO(handoff_bytes),
        "offline-handoff.zip",
    )

    assert restored["schema_version"] == "traceusb.investigation_handoff.restore.v1"
    assert restored["case_id"] == workspace.case_id
    assert restored["handoff_id"] == exported["handoff_id"]
    assert restored["verified_file_count"] > 0
    assert restored["path_rewrite_counts"]["cases"] == 1
    assert restored["path_rewrite_counts"]["evidence"] >= 3
    assert restored["path_rewrite_counts"]["commands"] == 1
    assert restored["audit"]["action_type"] == "investigation.handoff.restored"
    assert restored["case_archive_restore_audit"]["action_type"] == "case.archive.restored"

    restored_case = read_case(target_runtime, workspace.case_id)
    restored_evidence = list_evidence(target_runtime, workspace.case_id)
    restored_commands = list_commands(target_runtime, workspace.case_id)
    assert restored_case["case_dir_abs"].startswith(str(target_home.resolve()))
    assert {item["evidence_id"] for item in restored_evidence} >= {
        evidence.evidence_id,
        screenshot.evidence_id,
        command.evidence_id,
    }
    restored_command = next(
        item
        for item in restored_commands
        if item["command_id"] == command.command_id
    )
    assert restored_command["stdout_abs_path"].startswith(
        str(target_home.resolve())
    )
    assert Path(restored_command["stdout_abs_path"]).read_text(
        encoding="utf-8"
    ).strip() == "offline-handoff-command"
    assert list_tasks(target_runtime, workspace.case_id)[0]["task_id"] == "TASK-HANDOFF-0001"
    assert read_graph(target_runtime, workspace.case_id)["edges"][0][
        "evidence_id"
    ] == evidence.evidence_id
    restored_audits = list_audit_events(target_runtime, workspace.case_id)
    assert any(
        event["action_type"] == "case.archive.restored"
        for event in restored_audits
    )
    assert any(
        event["action_type"] == "investigation.handoff.restored"
        for event in restored_audits
    )


def test_restore_handoff_rejects_existing_case_without_overwrite(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_handoff_case(
        source_home,
        "CASE-20260729-HANDOFF-CONFLICT",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    target_runtime = RuntimePaths.from_home(target_home)
    create_case_workspace(
        target_runtime,
        workspace.case_id,
        "Existing",
        "Trace Lab",
    )

    from app.services.case_archive import CaseArchiveConflictError

    with pytest.raises(CaseArchiveConflictError, match="already exists"):
        restore_investigation_handoff(
            target_runtime,
            io.BytesIO(Path(exported["zip_abs_path"]).read_bytes()),
            "handoff.zip",
        )
    assert read_case(target_runtime, workspace.case_id)["name"] == "Existing"


def test_restore_handoff_rejects_tampered_component_and_extra_member(tmp_path):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-TAMPER",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)

    tampered = _mutate_outer_zip(
        exported["zip_abs_path"],
        replace_member="open/case-snapshot.json",
    )
    with pytest.raises(
        InvestigationHandoffIntegrityError,
        match="mismatch",
    ):
        restore_investigation_handoff(
            RuntimePaths.from_home(tmp_path / "target-tamper"),
            io.BytesIO(tampered),
            "tampered.zip",
        )

    extra = _mutate_outer_zip(
        exported["zip_abs_path"],
        extra_member=("../outside.txt", b"bad"),
    )
    with pytest.raises(
        InvestigationHandoffError,
        match="exactly seven",
    ):
        restore_investigation_handoff(
            RuntimePaths.from_home(tmp_path / "target-extra"),
            io.BytesIO(extra),
            "extra.zip",
        )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda manifest: manifest["case_archive"].__setitem__(
            "file_count",
            manifest["case_archive"]["file_count"] + 1,
        ),
        lambda manifest: manifest["case_archive"].__setitem__(
            "total_bytes",
            manifest["case_archive"]["total_bytes"] + 1,
        ),
        lambda manifest: manifest.__setitem__(
            "traceusb_version",
            "0.1.0-tampered",
        ),
    ],
    ids=[
        "case-archive-file-count",
        "case-archive-total-bytes",
        "traceusb-version",
    ],
)
def test_restore_handoff_cross_checks_outer_case_archive_authority(
    tmp_path,
    mutation,
):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-AUTHORITY",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    tampered = _mutate_outer_manifest(exported["zip_abs_path"], mutation)

    with pytest.raises(
        InvestigationHandoffIntegrityError,
        match="Nested Case Archive authority",
    ):
        restore_investigation_handoff(
            RuntimePaths.from_home(tmp_path / "target-authority"),
            io.BytesIO(tampered),
            "authority-tampered.zip",
        )


def test_restore_handoff_rejects_invalid_outer_case_id_before_restore(tmp_path):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-CASE-ID",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    tampered = _mutate_outer_manifest(
        exported["zip_abs_path"],
        lambda manifest: manifest.__setitem__("case_id", "../outside"),
    )

    with pytest.raises(
        InvestigationHandoffError,
        match="Case ID is invalid",
    ):
        restore_investigation_handoff(
            RuntimePaths.from_home(tmp_path / "target-case-id"),
            io.BytesIO(tampered),
            "invalid-case-id.zip",
        )


def test_handoff_snapshot_size_limit_fails_before_case_archive_side_effect(
    tmp_path,
    monkeypatch,
):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-LIMIT",
    )
    monkeypatch.setattr(
        "app.services.investigation_handoff.MAX_OPEN_SNAPSHOT_BYTES",
        1,
    )

    with pytest.raises(
        InvestigationHandoffError,
        match="32 MiB",
    ):
        export_investigation_handoff(runtime, workspace.case_id)

    assert not (
        tmp_path / "exports" / "case-archives" / workspace.case_id
    ).exists()
    assert not (
        tmp_path
        / "exports"
        / "investigation-handoffs"
        / workspace.case_id
    ).exists()
    assert all(
        event["action_type"] != "case.archive.exported"
        for event in list_audit_events(runtime, workspace.case_id)
    )


def test_handoff_download_rejects_traversal_and_unsupported_artifact(tmp_path):
    runtime, workspace, *_ = _seed_handoff_case(
        tmp_path,
        "CASE-20260729-HANDOFF-DOWNLOAD",
    )

    with pytest.raises(ValueError, match="handoff_id"):
        resolve_investigation_handoff_download(
            runtime,
            workspace.case_id,
            "../config",
            "zip",
        )
    with pytest.raises(ValueError, match="Unsupported"):
        resolve_investigation_handoff_download(
            runtime,
            workspace.case_id,
            "IHO-20260729T010203Z-deadbeef",
            "secrets",
        )


def test_handoff_api_exports_lists_downloads_and_restores(tmp_path, monkeypatch):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_handoff_case(
        source_home,
        "CASE-20260729-HANDOFF-API",
    )
    monkeypatch.setenv("TRACEUSB_HOME", str(source_home))
    client = TestClient(app)

    export_response = client.post(
        f"/api/cases/{workspace.case_id}/handoffs"
    )
    assert export_response.status_code == 200
    exported = export_response.json()
    assert exported["schema_version"] == "traceusb.investigation_handoff.v1"

    list_response = client.get(
        f"/api/cases/{workspace.case_id}/handoffs",
        params={"limit": 5},
    )
    assert list_response.status_code == 200
    assert list_response.json()["handoffs"][0]["handoff_id"] == exported[
        "handoff_id"
    ]

    download_response = client.get(
        (
            f"/api/cases/{workspace.case_id}/handoffs/"
            f"{exported['handoff_id']}/download"
        ),
        params={"artifact": "zip"},
    )
    assert download_response.status_code == 200
    assert download_response.headers["content-type"].startswith(
        "application/zip"
    )
    assert hashlib.sha256(download_response.content).hexdigest() == exported[
        "zip_sha256"
    ]

    monkeypatch.setenv("TRACEUSB_HOME", str(target_home))
    restore_response = client.post(
        "/api/investigation-handoffs/restore",
        files={
            "file": (
                "investigation-handoff.zip",
                download_response.content,
                "application/zip",
            )
        },
    )
    assert restore_response.status_code == 200
    restored = restore_response.json()
    assert restored["case_id"] == workspace.case_id
    assert read_case(
        RuntimePaths.from_home(target_home),
        workspace.case_id,
    )["case_id"] == workspace.case_id


def test_handoff_api_maps_bad_upload_and_existing_case_conflict(
    tmp_path,
    monkeypatch,
):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_handoff_case(
        source_home,
        "CASE-20260729-HANDOFF-API-CONFLICT",
    )
    exported = export_investigation_handoff(runtime, workspace.case_id)
    handoff_bytes = Path(exported["zip_abs_path"]).read_bytes()
    target_runtime = RuntimePaths.from_home(target_home)
    create_case_workspace(
        target_runtime,
        workspace.case_id,
        "Existing",
        "Trace Lab",
    )
    monkeypatch.setenv("TRACEUSB_HOME", str(target_home))
    client = TestClient(app)

    bad = client.post(
        "/api/investigation-handoffs/restore",
        files={"file": ("bad.zip", b"not-a-zip", "application/zip")},
    )
    assert bad.status_code == 400

    conflict = client.post(
        "/api/investigation-handoffs/restore",
        files={
            "file": (
                "handoff.zip",
                handoff_bytes,
                "application/zip",
            )
        },
    )
    assert conflict.status_code == 409
    assert "already exists" in conflict.json()["detail"]
