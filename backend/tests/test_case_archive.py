import io
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.models import CaseRecord, CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_archive import export_case_archive, restore_case_archive
from app.services.case_read import list_audit_events, list_commands, list_evidence, list_tasks, read_case, read_graph
from app.services.cases import create_case_workspace
from app.services.command_executor import execute_command
from app.services.log_import import import_evidence_path
from app.services.reports import save_final_report_draft_artifact


def _seed_archive_case(home: Path, case_id: str = "CASE-20260702-ARCHIVE"):
    runtime = RuntimePaths.from_home(home)
    workspace = create_case_workspace(runtime, case_id, "Archive Case", "Trace Lab")
    source = home / "source-web.log"
    source.write_text(
        '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] "GET /admin HTTP/1.1" 200 512\n',
        encoding="utf-8",
    )
    evidence = import_evidence_path(runtime, case_id, source, "web_log")
    command = execute_command(
        runtime,
        case_id=case_id,
        command_id="CMD-ARCHIVE-0001",
        command_text="echo archive-command",
        shell_type="cmd",
        timeout_seconds=30,
    )
    report = save_final_report_draft_artifact(runtime, case_id)
    derived = workspace.case_dir_abs / "derived" / "archive-test" / "finding.json"
    derived.parent.mkdir(parents=True, exist_ok=True)
    derived.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.archive_test.v1",
                "case_id": case_id,
                "evidence_ids": [evidence.evidence_id],
                "confirmed_fact": False,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "archive.seeded",
        {"case_id": case_id, "derived_rel_path": runtime.rel_to_home(derived).as_posix()},
    )
    with create_session(workspace.case_dir_abs / "case.db") as session:
        session.add(GraphNodeRecord(node_id="NODE-ARCHIVE-1", case_id=case_id, node_type="host", label="host-a"))
        session.add(GraphNodeRecord(node_id="NODE-ARCHIVE-2", case_id=case_id, node_type="ip", label="203.0.113.45"))
        session.add(GraphEdgeRecord(edge_id="EDGE-ARCHIVE-1", case_id=case_id, source_node_id="NODE-ARCHIVE-1", target_node_id="NODE-ARCHIVE-2", edge_type="observed", evidence_id=evidence.evidence_id))
        session.add(TaskRecord(task_id="TASK-ARCHIVE-1", case_id=case_id, title="Review archive evidence", status="ready", priority=10, source="test"))
        session.commit()
    return runtime, workspace, evidence, command, report, derived


def _read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _archive_bytes_with_mutated_manifest(zip_path: str | Path, removed_key: str) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(zip_path) as source_archive, zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as mutated_archive:
        for info in source_archive.infolist():
            content = source_archive.read(info.filename)
            if info.filename == "manifest.json":
                manifest = json.loads(content.decode("utf-8"))
                manifest.pop(removed_key)
                content = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            mutated_archive.writestr(info.filename, content)
    return output.getvalue()


def test_restore_case_archive_uses_short_top_level_temp_root(tmp_path):
    from app.services.case_archive import _restore_temp_root

    runtime = RuntimePaths.from_home(tmp_path)

    temp_root = _restore_temp_root(runtime, "R-deadbeef")

    assert temp_root == tmp_path / "_rt" / "R-deadbeef"
    assert "exports" not in temp_root.parts
    assert "case-archives" not in temp_root.parts


def test_extract_archive_supports_windows_extended_length_member_paths(tmp_path):
    from app.services.case_archive import _extract_archive, _io_path

    archive_path = tmp_path / "long-member.zip"
    member = "/".join(
        [
            "case",
            "CASE-20260725-TRIAGE-CORRELATION-POST-REVIEW",
            "ai",
            "runtime",
            "AGRUN-" + "a" * 32,
            "codex-home",
            "sessions",
            "2026",
            "07",
            "26",
            "nested-" + "b" * 80,
            "rollout-" + "c" * 80 + ".jsonl",
        ]
    )
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(member, b'{"status":"ok"}\n')
    output_dir = tmp_path / "extract"

    try:
        _extract_archive(archive_path, output_dir)
        output_path = output_dir / Path(member)
        assert len(str(output_path.resolve(strict=False))) > 260
        assert _io_path(output_path).read_bytes() == b'{"status":"ok"}\n'
        if os.name == "nt":
            assert str(_io_path(output_path)).startswith("\\\\?\\")
    finally:
        shutil.rmtree(_io_path(output_dir), ignore_errors=True)


def test_export_case_archive_writes_full_workspace_manifest_zip_and_audit(tmp_path):
    runtime, workspace, evidence, command, report, derived = _seed_archive_case(tmp_path)
    graph_before = read_graph(runtime, workspace.case_id)
    tasks_before = list_tasks(runtime, workspace.case_id)
    evidence_before = list_evidence(runtime, workspace.case_id)
    commands_before = list_commands(runtime, workspace.case_id)

    result = export_case_archive(runtime, workspace.case_id)

    assert result["schema_version"] == "traceusb.case_archive.v1"
    assert result["case_id"] == workspace.case_id
    assert result["archive_id"].startswith("CARCH-")
    assert result["archive_dir_rel_path"].startswith(f"exports/case-archives/{workspace.case_id}/")
    assert result["zip_rel_path"].endswith("/case-archive.zip")
    assert Path(result["zip_abs_path"]).is_file()
    assert Path(result["manifest_json_abs_path"]).is_file()
    assert Path(result["manifest_md_abs_path"]).is_file()
    assert len(result["zip_sha256"]) == 64
    assert result["file_count"] >= 6
    assert result["total_bytes"] > 0
    assert result["audit"]["action_type"] == "case.archive.exported"
    assert result["side_effects"] == {
        "writes_files": True,
        "writes_audit": True,
        "writes_case_db": False,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
    }

    manifest = _read_json(result["manifest_json_abs_path"])
    assert manifest["schema_version"] == "traceusb.case_archive.v1"
    assert manifest["case_id"] == workspace.case_id
    assert manifest["hygiene"]["passed"] is True
    file_home_paths = {item["home_rel_path"] for item in manifest["files"]}
    assert f"cases/{workspace.case_id}/case.db" in file_home_paths
    assert evidence.stored_rel_path in file_home_paths
    assert command.stdout_rel_path in file_home_paths
    assert report["rel_path"] in file_home_paths
    assert runtime.rel_to_home(derived).as_posix() in file_home_paths
    assert all(len(item["sha256"]) == 64 for item in manifest["files"])

    with zipfile.ZipFile(result["zip_abs_path"]) as archive:
        names = set(archive.namelist())
    assert "manifest.json" in names
    assert "manifest.md" in names
    assert f"case/{workspace.case_id}/case.db" in names
    assert f"case/{workspace.case_id}/evidence/raw/{Path(evidence.stored_rel_path).name}" in names
    assert f"case/{workspace.case_id}/evidence/commands/{Path(command.stdout_rel_path).name}" in names

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    audits = list_audit_events(runtime, workspace.case_id)
    assert any(event["action_type"] == "case.archive.exported" for event in audits)


def test_case_archive_supports_directory_mode_long_io_paths(tmp_path: Path):
    case_id = "CASE-20260803-" + "L" * 60
    home_name_len = max(20, 210 - len(str(tmp_path)) - 82)
    runtime = RuntimePaths.from_home(tmp_path / ("h" * home_name_len))
    workspace = create_case_workspace(runtime, case_id, "Long Archive Case", "Trace Lab")
    assert len(str(workspace.case_dir_abs)) < 240

    source = (
        workspace.case_dir_abs
        / "evidence"
        / "raw"
        / ("long-" + "x" * 150 + ".bin")
    )
    io_path(source).parent.mkdir(parents=True, exist_ok=True)
    io_path(source).write_bytes(b"long archive evidence\n")
    assert len(str(source)) > 260

    result = export_case_archive(runtime, case_id)
    assert len(result["zip_abs_path"]) > 260
    assert io_path(result["zip_abs_path"]).is_file()
    manifest = json.loads(
        io_path(result["manifest_json_abs_path"]).read_text(encoding="utf-8")
    )
    assert runtime.rel_to_home(source).as_posix() in {
        item["home_rel_path"] for item in manifest["files"]
    }

    from app.services.case_archive import list_case_archives, resolve_case_archive_download

    listed = list_case_archives(runtime, case_id)
    assert listed["archives"][0]["status"] == "ready"
    download = resolve_case_archive_download(runtime, case_id, result["archive_id"], "zip")
    assert io_path(download["path"]).is_file()
    assert "\\\\?\\" not in json.dumps({"result": result, "listed": listed, "download": download})


def test_case_archive_round_trip_supports_directory_mode_long_case_roots(tmp_path: Path):
    case_id = "CASE-20260803-" + "R" * 60
    home_name_len = max(20, 200 - len(str(tmp_path)))
    source_runtime = RuntimePaths.from_home(tmp_path / ("source-home-" + "s" * home_name_len))
    workspace = create_case_workspace(source_runtime, case_id, "Long Root Case", "Trace Lab")
    assert len(str(workspace.case_dir_abs)) > 260

    source = workspace.case_dir_abs / "evidence" / "raw" / "long-root.txt"
    io_path(source).parent.mkdir(parents=True, exist_ok=True)
    io_path(source).write_text("long-root-evidence\n", encoding="utf-8")
    exported = export_case_archive(source_runtime, case_id)

    target_runtime = RuntimePaths.from_home(tmp_path / ("target-home-" + "t" * home_name_len))
    with io_path(exported["zip_abs_path"]).open("rb") as archive_file:
        restored = restore_case_archive(target_runtime, archive_file, "long-root.zip")

    assert len(str(target_runtime.case_dir(case_id))) > 260
    assert restored["verified_file_count"] >= 3
    assert read_case(target_runtime, case_id)["case_id"] == case_id
    restored_source = target_runtime.case_dir(case_id) / "evidence" / "raw" / "long-root.txt"
    assert io_path(restored_source).read_text(encoding="utf-8") == "long-root-evidence\n"


def test_list_case_archives_returns_exported_archive_metadata_without_side_effects(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-LIST")
    first = export_case_archive(runtime, workspace.case_id)
    second = export_case_archive(runtime, workspace.case_id)
    audit_before = list_audit_events(runtime, workspace.case_id)

    from app.services.case_archive import list_case_archives

    result = list_case_archives(runtime, workspace.case_id)

    audit_after = list_audit_events(runtime, workspace.case_id)
    assert result["schema_version"] == "traceusb.case_archive.list.v1"
    assert result["case_id"] == workspace.case_id
    assert result["archive_root_rel_path"] == f"exports/case-archives/{workspace.case_id}"
    assert result["side_effects"] == {
        "writes_files": False,
        "writes_audit": False,
        "writes_case_db": False,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
    }
    assert audit_after == audit_before

    archives = result["archives"]
    assert [item["archive_id"] for item in archives] == [
        second["archive_id"],
        first["archive_id"],
    ]
    latest = archives[0]
    assert latest["status"] == "ready"
    assert latest["zip_rel_path"] == second["zip_rel_path"]
    assert latest["zip_sha256"] == second["zip_sha256"]
    assert latest["file_count"] == second["file_count"]
    assert latest["total_bytes"] == second["total_bytes"]
    assert latest["manifest_json_rel_path"] == second["manifest_json_rel_path"]
    assert latest["manifest_md_rel_path"] == second["manifest_md_rel_path"]
    assert latest["warnings"] == []


def test_list_case_archives_marks_incomplete_and_invalid_archives(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-BAD")
    archive_root = tmp_path / "exports" / "case-archives" / workspace.case_id
    incomplete = archive_root / "CARCH-20260703T010203Z-incomplete"
    invalid = archive_root / "CARCH-20260703T010204Z-invalid"
    incomplete.mkdir(parents=True)
    invalid.mkdir(parents=True)
    (incomplete / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.case_archive.v1",
                "archive_id": incomplete.name,
                "case_id": workspace.case_id,
                "created_at": "2026-07-03T01:02:03+00:00",
                "summary": {"file_count": 1, "total_bytes": 2},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (invalid / "manifest.json").write_text("{not-json", encoding="utf-8")

    from app.services.case_archive import list_case_archives

    result = list_case_archives(runtime, workspace.case_id)
    by_id = {item["archive_id"]: item for item in result["archives"]}

    assert by_id[incomplete.name]["status"] == "incomplete"
    assert "manifest_md_missing" in by_id[incomplete.name]["warnings"]
    assert "zip_missing" in by_id[incomplete.name]["warnings"]
    assert by_id[invalid.name]["status"] == "invalid_manifest"
    assert "manifest_json_invalid" in by_id[invalid.name]["warnings"]


def test_list_case_archives_rejects_manifest_archive_id_mismatch(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(
        tmp_path,
        "CASE-20260703-ARCHIVE-ID-MISMATCH",
    )
    archive_root = tmp_path / "exports" / "case-archives" / workspace.case_id
    archive_dir = archive_root / "CARCH-20260703T010205Z-aaaaaaaa"
    wrong_archive_id = "CARCH-20260703T010206Z-bbbbbbbb"
    archive_dir.mkdir(parents=True)
    (archive_dir / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.case_archive.v1",
                "archive_id": wrong_archive_id,
                "case_id": workspace.case_id,
                "created_at": "2026-07-03T01:02:05+00:00",
                "summary": {"file_count": 1, "total_bytes": 2},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (archive_dir / "manifest.md").write_text("# TraceUSB Case Archive\n", encoding="utf-8")
    (archive_dir / "case-archive.zip").write_bytes(b"not-a-real-zip")

    from app.services.case_archive import list_case_archives

    result = list_case_archives(runtime, workspace.case_id)
    item = next(entry for entry in result["archives"] if entry["archive_id"] == archive_dir.name)

    assert item["archive_id"] == archive_dir.name
    assert item["status"] == "invalid_manifest"
    assert "archive_id_mismatch" in item["warnings"]
    assert wrong_archive_id not in {entry["archive_id"] for entry in result["archives"]}


def test_case_archive_download_api_returns_bounded_manifest_and_zip(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-DL")
    archive_result = export_case_archive(RuntimePaths.from_home(tmp_path), workspace.case_id)
    client = TestClient(app)

    list_response = client.get(f"/api/cases/{workspace.case_id}/archives")
    assert list_response.status_code == 200
    listed = list_response.json()
    assert listed["archives"][0]["archive_id"] == archive_result["archive_id"]

    manifest_response = client.get(
        f"/api/cases/{workspace.case_id}/archives/{archive_result['archive_id']}/download",
        params={"artifact": "manifest_json"},
    )
    assert manifest_response.status_code == 200
    assert manifest_response.headers["content-type"].startswith("application/json")
    assert manifest_response.json()["archive_id"] == archive_result["archive_id"]

    zip_response = client.get(
        f"/api/cases/{workspace.case_id}/archives/{archive_result['archive_id']}/download",
        params={"artifact": "zip"},
    )
    assert zip_response.status_code == 200
    assert zip_response.headers["content-type"].startswith("application/zip")
    assert hashlib.sha256(zip_response.content).hexdigest() == archive_result["zip_sha256"]


def test_case_archive_download_api_rejects_bad_artifact_and_missing_archive(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-DL-ERR")
    client = TestClient(app)

    bad_artifact = client.get(
        f"/api/cases/{workspace.case_id}/archives/CARCH-20260703T000000Z-deadbeef/download",
        params={"artifact": "secrets"},
    )
    assert bad_artifact.status_code == 400

    missing = client.get(
        f"/api/cases/{workspace.case_id}/archives/CARCH-20260703T000000Z-deadbeef/download",
        params={"artifact": "zip"},
    )
    assert missing.status_code == 404


def test_resolve_case_archive_download_rejects_archive_id_traversal(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-TRAVERSAL")

    from app.services.case_archive import resolve_case_archive_download

    with pytest.raises(ValueError, match="archive_id"):
        resolve_case_archive_download(runtime, workspace.case_id, "../config", "zip")


def test_export_case_archive_allows_case_local_mapping_config_artifacts(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260702-ARCHIVE-CONFIG")
    mapping = workspace.case_dir_abs / "config" / "mappings" / "MAP-firewall_log-demo.json"
    mapping.parent.mkdir(parents=True, exist_ok=True)
    mapping.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.field_mapping.v1",
                "profile_id": "MAP-firewall_log-demo",
                "target_source_type": "firewall_log",
                "columns": {"timestamp": "time", "src_ip": "source_ip"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = export_case_archive(runtime, workspace.case_id)

    mapping_home_rel = runtime.rel_to_home(mapping).as_posix()
    mapping_archive_rel = f"case/{workspace.case_id}/config/mappings/{mapping.name}"
    manifest = _read_json(result["manifest_json_abs_path"])
    assert mapping_home_rel in {item["home_rel_path"] for item in manifest["files"]}
    with zipfile.ZipFile(result["zip_abs_path"]) as archive:
        assert mapping_archive_rel in set(archive.namelist())


def test_export_case_archive_hygiene_blocks_config_like_path_before_writes(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260702-ARCHIVE-HYGIENE")
    bad = workspace.case_dir_abs / "reports" / "local.env"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("MiniMax_API_KEY=blocked\n", encoding="utf-8")

    from app.services.case_archive import CaseArchiveHygieneError

    try:
        export_case_archive(runtime, workspace.case_id)
    except CaseArchiveHygieneError as exc:
        assert "credential" in str(exc).lower()
    else:
        raise AssertionError("expected hygiene error")

    assert not (tmp_path / "exports" / "case-archives" / workspace.case_id).exists()
    assert all(
        event["action_type"] != "case.archive.exported"
        for event in list_audit_events(runtime, workspace.case_id)
    )


def test_export_case_archive_allows_raw_evidence_with_security_words(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260702-ARCHIVE-RAW",
        "Raw Evidence Archive",
        "Trace Lab",
    )
    source = tmp_path / "security-words.log"
    source.write_text("observed password reset token in raw evidence text\n", encoding="utf-8")
    evidence = import_evidence_path(runtime, workspace.case_id, source, "generic_log")

    result = export_case_archive(runtime, workspace.case_id)

    manifest = _read_json(result["manifest_json_abs_path"])
    assert evidence.stored_rel_path in {item["home_rel_path"] for item in manifest["files"]}


def test_restore_case_archive_to_new_home_rewrites_paths_and_preserves_case_state(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, evidence, command, report, derived = _seed_archive_case(source_home)
    archive_result = export_case_archive(runtime, workspace.case_id)
    archive_bytes = Path(archive_result["zip_abs_path"]).read_bytes()

    from app.services.case_archive import restore_case_archive

    restore_result = restore_case_archive(
        RuntimePaths.from_home(target_home),
        io.BytesIO(archive_bytes),
        "case-archive.zip",
    )

    assert restore_result["schema_version"] == "traceusb.case_archive.v1"
    assert restore_result["case_id"] == workspace.case_id
    assert restore_result["archive_id"] == archive_result["archive_id"]
    assert restore_result["restored_case_dir_rel"] == f"cases/{workspace.case_id}"
    assert Path(restore_result["restored_case_dir_abs"]).is_dir()
    assert restore_result["verified_file_count"] >= archive_result["file_count"]
    assert restore_result["path_rewrite_counts"]["cases"] == 1
    assert restore_result["path_rewrite_counts"]["evidence"] >= 1
    assert restore_result["path_rewrite_counts"]["commands"] >= 1
    assert restore_result["audit"]["action_type"] == "case.archive.restored"

    target_runtime = RuntimePaths.from_home(target_home)
    target_case_dir = target_home.resolve() / "cases" / workspace.case_id
    restored_case = read_case(target_runtime, workspace.case_id)
    restored_evidence = list_evidence(target_runtime, workspace.case_id)
    restored_commands = list_commands(target_runtime, workspace.case_id)
    first_evidence = next(item for item in restored_evidence if item["evidence_id"] == evidence.evidence_id)
    restored_command = next(item for item in restored_commands if item["command_id"] == command.command_id)

    assert restored_case["case_dir_abs"] == str(target_case_dir)
    assert restored_case["case_dir_rel"] == f"cases/{workspace.case_id}"
    assert first_evidence["stored_abs_path"].startswith(str(target_home.resolve()))
    assert first_evidence["stored_rel_path"] == evidence.stored_rel_path
    assert Path(first_evidence["stored_abs_path"]).read_bytes()
    assert restored_command["traceusb_home_abs"] == str(target_home.resolve())
    assert restored_command["case_dir_abs"] == str(target_case_dir)
    assert restored_command["stdout_abs_path"].startswith(str(target_home.resolve()))
    assert restored_command["stdout_rel_path"] == command.stdout_rel_path
    assert Path(restored_command["stdout_abs_path"]).read_text(encoding="utf-8").strip() == "archive-command"
    assert read_graph(target_runtime, workspace.case_id)["edges"][0]["evidence_id"] == evidence.evidence_id
    assert any(
        event["action_type"] == "case.archive.restored"
        for event in list_audit_events(target_runtime, workspace.case_id)
    )

    with create_session(target_case_dir / "case.db") as session:
        case_record = session.get(CaseRecord, workspace.case_id)
        evidence_record = session.get(EvidenceRecord, evidence.evidence_id)
        command_record = session.get(CommandRecord, command.command_id)
        assert case_record is not None
        assert evidence_record is not None
        assert command_record is not None
        assert case_record.case_dir_abs == str(target_case_dir)
        assert case_record.case_dir_rel == f"cases/{workspace.case_id}"
        assert evidence_record.stored_abs_path == str(target_home.resolve() / evidence.stored_rel_path)
        assert evidence_record.stored_rel_path == evidence.stored_rel_path
        assert command_record.traceusb_home_abs == str(target_home.resolve())
        assert command_record.case_dir_abs == str(target_case_dir)
        assert command_record.stdout_abs_path == str(target_home.resolve() / command.stdout_rel_path)
        assert command_record.stdout_rel_path == command.stdout_rel_path


def test_restore_case_archive_rejects_existing_case_without_overwrite(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_archive_case(source_home, "CASE-20260702-ARCHIVE-CONFLICT")
    archive_result = export_case_archive(runtime, workspace.case_id)
    target_runtime = RuntimePaths.from_home(target_home)
    create_case_workspace(target_runtime, workspace.case_id, "Existing", "Trace Lab")

    from app.services.case_archive import CaseArchiveConflictError, restore_case_archive

    try:
        restore_case_archive(
            target_runtime,
            io.BytesIO(Path(archive_result["zip_abs_path"]).read_bytes()),
            "case-archive.zip",
        )
    except CaseArchiveConflictError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("expected conflict")

    assert (target_home / "cases" / workspace.case_id / "case.db").is_file()
    assert not any(
        event["action_type"] == "case.archive.restored"
        for event in list_audit_events(target_runtime, workspace.case_id)
    )


def test_restore_case_archive_rejects_zip_slip_without_case_output(tmp_path):
    target_runtime = RuntimePaths.from_home(tmp_path)
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("../evil.txt", "bad")
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "schema_version": "traceusb.case_archive.v1",
                    "archive_id": "CARCH-20260702T010203Z-badbad00",
                    "case_id": "CASE-20260702-ZIPSLIP",
                    "files": [],
                }
            ),
        )
    bad_zip.seek(0)

    from app.services.case_archive import CaseArchiveError, restore_case_archive

    try:
        restore_case_archive(target_runtime, bad_zip, "bad.zip")
    except CaseArchiveError as exc:
        assert "unsafe" in str(exc).lower() or "relative" in str(exc).lower()
    else:
        raise AssertionError("expected unsafe archive error")

    assert not (tmp_path / "cases" / "CASE-20260702-ZIPSLIP").exists()


@pytest.mark.parametrize(
    "removed_key",
    ["archive_kind", "restore_policy", "case", "summary", "files", "hygiene", "side_effects"],
)
def test_restore_case_archive_rejects_missing_required_manifest_sections_without_case_output(
    tmp_path,
    removed_key,
):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_archive_case(
        source_home,
        "CASE-20260702-ARCHIVE-SCHEMA",
    )
    archive_result = export_case_archive(runtime, workspace.case_id)
    mutated_archive = _archive_bytes_with_mutated_manifest(
        archive_result["zip_abs_path"],
        removed_key,
    )
    target_runtime = RuntimePaths.from_home(target_home)

    from app.services.case_archive import CaseArchiveError, restore_case_archive

    try:
        restore_case_archive(target_runtime, io.BytesIO(mutated_archive), "case-archive.zip")
    except CaseArchiveError as exc:
        assert "manifest" in str(exc).lower()
    else:
        raise AssertionError(f"expected schema error for missing {removed_key}")

    assert not (target_home / "cases" / workspace.case_id).exists()


def test_case_archive_export_api_returns_paths_and_does_not_expose_secret(tmp_path, monkeypatch):
    secret = "case-archive-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260702-ARCHIVE-API")
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/archive")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["zip_rel_path"].startswith(f"exports/case-archives/{workspace.case_id}/")
    assert payload["audit"]["action_type"] == "case.archive.exported"
    assert "MiniMax_API_KEY" not in response.text
    assert secret not in response.text


def test_case_archive_restore_api_restores_uploaded_zip_and_conflict_returns_409(
    tmp_path,
    monkeypatch,
):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_archive_case(source_home, "CASE-20260702-ARCHIVE-RESTAPI")
    archive_result = export_case_archive(runtime, workspace.case_id)
    archive_bytes = Path(archive_result["zip_abs_path"]).read_bytes()

    monkeypatch.setenv("TRACEUSB_HOME", str(target_home))
    client = TestClient(app)
    response = client.post(
        "/api/case-archives/restore",
        files={"file": ("case-archive.zip", archive_bytes, "application/zip")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["restored_case_dir_rel"] == f"cases/{workspace.case_id}"

    conflict = client.post(
        "/api/case-archives/restore",
        files={"file": ("case-archive.zip", archive_bytes, "application/zip")},
    )
    assert conflict.status_code == 409


def test_case_archive_restore_api_malformed_upload_returns_400(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    missing_file = client.post("/api/case-archives/restore", files={})
    json_body = client.post("/api/case-archives/restore", json={"file": "not-a-zip"})
    text_field = client.post("/api/case-archives/restore", data={"file": "not-a-file"})

    assert missing_file.status_code == 400
    assert json_body.status_code == 400
    assert text_field.status_code == 400
