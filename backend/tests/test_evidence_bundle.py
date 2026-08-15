import json
import os
import shutil
import subprocess
import zipfile
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, EvidenceRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.evidence_bundle import (
    EvidenceBundleLimitError,
    save_case_evidence_bundle,
)
from app.services.evidence_bundle_history import (
    MAX_HISTORY_MANIFEST_BYTES,
    EvidenceBundleAuthorityError,
    list_case_evidence_bundles,
    resolve_case_evidence_bundle_download,
)
from app.services.exports import save_audit_log_export
from app.services.log_import import import_evidence_path
from app.services.reports import save_final_report_draft_artifact


def _seed_bundle_case(tmp_path: Path, case_id: str = "CASE-20260701-BUNDLE"):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        case_id,
        "Evidence Bundle Case",
        "Trace Lab",
    )
    source_path = tmp_path / "source-web.log"
    source_path.write_text(
        '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] '
        '"GET /../../etc/passwd HTTP/1.1" 404 512 "-" "curl/8.0"\n',
        encoding="utf-8",
    )
    evidence = import_evidence_path(runtime, workspace.case_id, source_path, "web_log")
    report = save_final_report_draft_artifact(runtime, workspace.case_id)
    append_audit_event(
        workspace.case_dir_abs,
        "web_log_analysis.committed",
        {
            "case_id": workspace.case_id,
            "artifact_rel_path": f"cases/{workspace.case_id}/derived/web-log-analysis/sample.json",
            "artifact_sha256": "a" * 64,
        },
    )
    derived_dir = workspace.case_dir_abs / "derived" / "web-log-analysis"
    derived_dir.mkdir(parents=True, exist_ok=True)
    derived_path = derived_dir / "sample.json"
    derived_path.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.web_log_analysis.v1",
                "case_id": workspace.case_id,
                "findings": [
                    {
                        "finding_id": "WF-001",
                        "evidence_ids": [evidence.evidence_id],
                        "advisory": True,
                        "confirmed_fact": False,
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    audit_export = save_audit_log_export(runtime, workspace.case_id)
    return runtime, workspace, evidence, report, audit_export, derived_path


def _read_manifest(result: dict) -> dict:
    return json.loads(Path(result["manifest_json_abs_path"]).read_text(encoding="utf-8"))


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


def test_save_case_evidence_bundle_writes_manifest_zip_audit_and_preserves_state(tmp_path):
    runtime, workspace, evidence, report, audit_export, derived_path = _seed_bundle_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))

    result = save_case_evidence_bundle(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["schema_version"] == "traceusb.case_evidence_bundle.v1"
    assert result["bundle_id"].startswith("BUNDLE-")
    assert result["bundle_dir_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/bundles/"
    )
    assert result["manifest_json_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/bundles/"
    )
    assert result["manifest_md_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/bundles/"
    )
    assert result["zip_rel_path"].startswith(f"cases/{workspace.case_id}/exports/bundles/")
    assert len(result["zip_sha256"]) == 64
    assert result["included_file_count"] >= 3
    assert result["manifest_only_count"] >= 1
    assert result["audit"]["action_type"] == "export.bundle.saved"
    assert result["side_effects"] == {
        "writes_files": True,
        "writes_audit": True,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
    }

    manifest = _read_manifest(result)
    assert manifest["schema_version"] == "traceusb.case_evidence_bundle.v1"
    assert manifest["hygiene"]["passed"] is True
    assert Path(result["manifest_json_abs_path"]).is_file()
    assert Path(result["manifest_md_abs_path"]).is_file()
    assert Path(result["zip_abs_path"]).is_file()
    assert Path(result["manifest_md_abs_path"]).read_text(encoding="utf-8").startswith(
        "# TraceUSB Case Evidence Bundle"
    )

    items = manifest["items"]
    assert all(item["sha256"] and len(item["sha256"]) == 64 for item in items)
    assert any(item["source_rel_path"] == report["rel_path"] for item in items)
    assert any(item["source_rel_path"] == audit_export["json_rel_path"] for item in items)
    assert any(item["source_rel_path"] == runtime.rel_to_home(derived_path).as_posix() for item in items)
    raw_item = next(item for item in items if item["source_rel_path"] == evidence.stored_rel_path)
    assert raw_item["inclusion"] == "manifest_only"
    assert raw_item["evidence_ids"] == [evidence.evidence_id]

    with zipfile.ZipFile(result["zip_abs_path"]) as archive:
        names = set(archive.namelist())
    copied_items = [item for item in items if item["inclusion"] == "copied"]
    assert copied_items
    assert all(item["bundle_rel_path"] in names for item in copied_items)
    assert any("reports/final-drafts" in item["bundle_rel_path"] for item in copied_items)
    assert any("exports/audit" in item["bundle_rel_path"] for item in copied_items)
    assert any("derived/web-log-analysis" in item["bundle_rel_path"] for item in copied_items)

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    audits = list_audit_events(runtime, workspace.case_id)
    bundle_audits = [event for event in audits if event["action_type"] == "export.bundle.saved"]
    assert len(bundle_audits) == 1
    assert bundle_audits[0]["details"]["zip_rel_path"] == result["zip_rel_path"]


def test_case_evidence_bundle_supports_directory_mode_long_io_paths(tmp_path: Path):
    case_id = "CASE-20260803-" + "L" * 60
    home_name_len = max(20, 210 - len(str(tmp_path)) - 82)
    runtime = RuntimePaths.from_home(tmp_path / ("h" * home_name_len))
    workspace = create_case_workspace(runtime, case_id, "Long Bundle Case", "Trace Lab")
    assert len(str(workspace.case_dir_abs)) < 240

    source = (
        workspace.case_dir_abs
        / "derived"
        / ("nested-" + "n" * 70)
        / ("artifact-" + "x" * 100 + ".json")
    )
    io_path(source).parent.mkdir(parents=True, exist_ok=True)
    io_path(source).write_text('{"evidence_ids": []}\n', encoding="utf-8")
    assert len(str(source)) > 260

    result = save_case_evidence_bundle(runtime, case_id)
    assert len(result["zip_abs_path"]) > 260
    assert io_path(result["zip_abs_path"]).is_file()
    manifest = json.loads(
        io_path(result["manifest_json_abs_path"]).read_text(encoding="utf-8")
    )
    copied = next(
        item
        for item in manifest["items"]
        if item.get("source_rel_path") == runtime.rel_to_home(source).as_posix()
    )
    assert copied["inclusion"] == "copied"

    history = list_case_evidence_bundles(runtime, case_id)
    assert history["bundles"][0]["status"] == "ready"
    download = resolve_case_evidence_bundle_download(
        runtime, case_id, result["bundle_id"], "zip"
    )
    assert io_path(download["path"]).is_file()
    assert download["sha256"] == result["zip_sha256"]
    assert "\\\\?\\" not in json.dumps(
        {"result": result, "history": history, "download": download}
    )


def test_case_evidence_bundle_api_returns_paths_and_does_not_expose_secret(
    tmp_path,
    monkeypatch,
):
    secret = "bundle-export-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _, workspace, *_ = _seed_bundle_case(tmp_path, "CASE-20260701-BUNDLE-API")
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/exports/bundle")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["manifest_json_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/bundles/"
    )
    assert payload["zip_rel_path"].endswith("/case-evidence-bundle.zip")
    assert Path(payload["zip_abs_path"]).is_file()
    assert payload["audit"]["action_type"] == "export.bundle.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret not in response.text


def test_case_evidence_bundle_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260701-BUNDLE-MISSING/exports/bundle")

    assert response.status_code == 404


def test_case_evidence_bundle_allows_manifest_only_network_config_evidence_path(
    tmp_path,
):
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        "CASE-20260701-BUNDLE-NETCFG",
    )
    evidence_path = (
        workspace.case_dir_abs
        / "evidence"
        / "commands"
        / "QT-20260701000100-3dd3be-02-network-config.evidence.json"
    )
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "command_id": "QT-20260701000100-3dd3be-02-network-config",
                "evidence_id": "EV-20260701-CMD-QT-NETCFG",
                "summary": "Windows network config collection metadata.",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    rel_path = runtime.rel_to_home(evidence_path).as_posix()
    with create_session(workspace.case_dir_abs / "case.db") as session:
        session.add(
            EvidenceRecord(
                evidence_id="EV-20260701-CMD-QT-NETCFG",
                case_id=workspace.case_id,
                source_type="command_output",
                original_filename=evidence_path.name,
                stored_abs_path=str(evidence_path.resolve()),
                stored_rel_path=rel_path,
                sha256=sha256(evidence_path.read_bytes()).hexdigest(),
                size=evidence_path.stat().st_size,
                parser_status="pending",
                related_command_id="QT-20260701000100-3dd3be-02-network-config",
            )
        )
        session.commit()

    result = save_case_evidence_bundle(runtime, workspace.case_id)

    manifest = _read_manifest(result)
    network_config_item = next(
        item for item in manifest["items"] if item["source_rel_path"] == rel_path
    )
    assert network_config_item["inclusion"] == "manifest_only"
    assert network_config_item["category"] == "raw_evidence"


def test_case_evidence_bundle_hygiene_blocks_credential_artifact_before_writes(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    secret = "should-not-appear-in-error"
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260701-BUNDLE-HYGIENE",
        "Evidence Bundle Hygiene",
        "Trace Lab",
    )
    bad_dir = workspace.case_dir_abs / "derived" / "web-log-analysis"
    bad_dir.mkdir(parents=True, exist_ok=True)
    (bad_dir / "contains-secret.json").write_text(
        f"MiniMax_API_KEY={secret}\n",
        encoding="utf-8",
    )
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/exports/bundle")

    assert response.status_code == 400
    assert "credential" in response.text.lower()
    assert secret not in response.text
    assert not (workspace.case_dir_abs / "exports" / "bundles").exists()
    audits = list_audit_events(runtime, workspace.case_id)
    assert all(event["action_type"] != "export.bundle.saved" for event in audits)


@pytest.mark.parametrize(
    ("limits", "expected_code"),
    [
        ({"max_copied_bytes": 1}, "bundle_copied_bytes_limit_exceeded"),
        ({"max_item_count": 1}, "bundle_item_count_limit_exceeded"),
        ({"max_manifest_bytes": 1}, "bundle_manifest_bytes_limit_exceeded"),
    ],
)
def test_case_evidence_bundle_optional_runtime_limits_fail_before_writes(
    tmp_path: Path,
    limits: dict[str, int],
    expected_code: str,
):
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        f"CASE-20260723-BUNDLE-{expected_code[-8:].upper()}",
    )
    audits_before = list_audit_events(runtime, workspace.case_id)

    with pytest.raises(EvidenceBundleLimitError) as exc_info:
        save_case_evidence_bundle(runtime, workspace.case_id, **limits)

    assert exc_info.value.code == expected_code
    assert exc_info.value.actual > exc_info.value.limit
    assert not (workspace.case_dir_abs / "exports" / "bundles").exists()
    assert list_audit_events(runtime, workspace.case_id) == audits_before


def test_list_case_evidence_bundles_orders_snapshots_and_has_no_side_effects(
    tmp_path: Path,
):
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        "CASE-20260723-BUNDLE-HISTORY",
    )
    first = save_case_evidence_bundle(runtime, workspace.case_id)
    second = save_case_evidence_bundle(runtime, workspace.case_id)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    evidence_before = deepcopy(list_evidence(runtime, workspace.case_id))
    audits_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    result = list_case_evidence_bundles(runtime, workspace.case_id)

    assert result["schema_version"] == "traceusb.case_evidence_bundle.list.v1"
    assert result["case_id"] == workspace.case_id
    assert result["bundle_root_rel_path"] == (
        f"cases/{workspace.case_id}/exports/bundles"
    )
    assert result["total_count"] == 2
    assert result["returned_count"] == 2
    assert result["skipped_entry_count"] == 0
    assert result["truncated"] is False
    assert [item["bundle_id"] for item in result["bundles"]] == [
        second["bundle_id"],
        first["bundle_id"],
    ]
    latest = result["bundles"][0]
    assert latest["status"] == "ready"
    assert latest["manifest_json_rel_path"] == second["manifest_json_rel_path"]
    assert latest["manifest_json_sha256"] == second["manifest_json_sha256"]
    assert latest["manifest_md_sha256"] == second["manifest_md_sha256"]
    assert latest["zip_sha256"] == second["zip_sha256"]
    assert latest["included_file_count"] == second["included_file_count"]
    assert latest["manifest_only_count"] == second["manifest_only_count"]
    assert latest["audit_id"] == second["audit"]["audit_id"]
    assert latest["download_verifies_sha256"] is True
    assert latest["warnings"] == []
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
    assert "_abs_path" not in json.dumps(result, ensure_ascii=False)
    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    assert list_audit_events(runtime, workspace.case_id) == audits_before


def test_list_case_evidence_bundles_empty_limit_and_per_item_degradation(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260723-BUNDLE-HISTORY-DEGRADE",
        "Evidence Bundle History Degrade",
        "Trace Lab",
    )
    assert list_case_evidence_bundles(runtime, workspace.case_id)["bundles"] == []

    source = tmp_path / "history-source.log"
    source.write_text("history marker\n", encoding="utf-8")
    import_evidence_path(runtime, workspace.case_id, source, "generic_log")
    first = save_case_evidence_bundle(runtime, workspace.case_id)
    second = save_case_evidence_bundle(runtime, workspace.case_id)

    limited = list_case_evidence_bundles(runtime, workspace.case_id, limit=1)
    assert limited["total_count"] == 2
    assert limited["returned_count"] == 1
    assert limited["truncated"] is True
    with pytest.raises(ValueError, match="limit"):
        list_case_evidence_bundles(runtime, workspace.case_id, limit=0)
    with pytest.raises(ValueError, match="limit"):
        list_case_evidence_bundles(runtime, workspace.case_id, limit=201)

    bundle_root = workspace.case_dir_abs / "exports" / "bundles"
    orphan_id = "BUNDLE-20260723T235959Z-deadbeef"
    orphan_dir = bundle_root / orphan_id
    shutil.copytree(Path(first["bundle_dir_abs_path"]), orphan_dir)
    orphan_manifest_path = orphan_dir / "manifest.json"
    orphan_manifest = json.loads(orphan_manifest_path.read_text(encoding="utf-8"))
    orphan_manifest["bundle_id"] = orphan_id
    orphan_manifest["created_at"] = "2026-07-23T23:59:59+00:00"
    orphan_manifest_path.write_text(
        json.dumps(orphan_manifest, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )

    invalid_id = "BUNDLE-20260723T235958Z-badbad00"
    invalid_dir = bundle_root / invalid_id
    invalid_dir.mkdir()
    (invalid_dir / "manifest.json").write_text("{not-json", encoding="utf-8")
    (invalid_dir / "manifest.md").write_text("# invalid\n", encoding="utf-8")
    (invalid_dir / "case-evidence-bundle.zip").write_bytes(b"invalid zip")

    oversized_id = "BUNDLE-20260723T235957Z-feedface"
    oversized_dir = bundle_root / oversized_id
    oversized_dir.mkdir()
    (oversized_dir / "manifest.json").write_bytes(
        b"{" + (b" " * MAX_HISTORY_MANIFEST_BYTES)
    )
    (oversized_dir / "manifest.md").write_text("# oversized\n", encoding="utf-8")
    (oversized_dir / "case-evidence-bundle.zip").write_bytes(b"oversized zip")

    unknown_dir = bundle_root / "not-a-bundle"
    unknown_dir.mkdir()

    result = list_case_evidence_bundles(runtime, workspace.case_id, limit=50)
    by_id = {item["bundle_id"]: item for item in result["bundles"]}
    assert by_id[orphan_id]["status"] == "unverified_audit"
    assert "bundle_audit_missing" in by_id[orphan_id]["warnings"]
    assert by_id[invalid_id]["status"] == "invalid_manifest"
    assert "manifest_json_invalid" in by_id[invalid_id]["warnings"]
    assert by_id[oversized_id]["status"] == "invalid_manifest"
    assert "manifest_json_too_large" in by_id[oversized_id]["warnings"]
    assert by_id[second["bundle_id"]]["status"] == "ready"
    assert result["skipped_entry_count"] == 1


def test_case_evidence_bundle_history_api_downloads_and_rejects_tamper(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        "CASE-20260723-BUNDLE-HISTORY-API",
    )
    bundle = save_case_evidence_bundle(runtime, workspace.case_id)
    client = TestClient(app)
    audits_before = list_audit_events(runtime, workspace.case_id)

    list_response = client.get(
        f"/api/cases/{workspace.case_id}/exports/bundles",
        params={"limit": 50},
    )

    assert list_response.status_code == 200
    listed = list_response.json()
    assert listed["bundles"][0]["bundle_id"] == bundle["bundle_id"]
    assert listed["bundles"][0]["status"] == "ready"
    for artifact, expected_content_type, expected_hash in (
        ("manifest_json", "application/json", bundle["manifest_json_sha256"]),
        ("manifest_md", "text/markdown", bundle["manifest_md_sha256"]),
        ("zip", "application/zip", bundle["zip_sha256"]),
    ):
        response = client.get(
            (
                f"/api/cases/{workspace.case_id}/exports/bundles/"
                f"{bundle['bundle_id']}/download"
            ),
            params={"artifact": artifact},
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(expected_content_type)
        assert sha256(response.content).hexdigest() == expected_hash
        assert bundle["bundle_id"] in response.headers["content-disposition"]

    assert list_audit_events(runtime, workspace.case_id) == audits_before
    bad_artifact = client.get(
        (
            f"/api/cases/{workspace.case_id}/exports/bundles/"
            f"{bundle['bundle_id']}/download"
        ),
        params={"artifact": "raw_evidence"},
    )
    assert bad_artifact.status_code == 400

    Path(bundle["zip_abs_path"]).write_bytes(
        Path(bundle["zip_abs_path"]).read_bytes() + b"tampered"
    )
    tampered = client.get(
        (
            f"/api/cases/{workspace.case_id}/exports/bundles/"
            f"{bundle['bundle_id']}/download"
        ),
        params={"artifact": "zip"},
    )
    assert tampered.status_code == 409
    assert "integrity" in tampered.text.lower()
    assert list_audit_events(runtime, workspace.case_id) == audits_before


def test_case_evidence_bundle_history_rejects_traversal_and_audit_path_mismatch(
    tmp_path: Path,
):
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        "CASE-20260723-BUNDLE-HISTORY-AUTH",
    )
    bundle = save_case_evidence_bundle(runtime, workspace.case_id)

    with pytest.raises(ValueError, match="bundle_id"):
        resolve_case_evidence_bundle_download(
            runtime,
            workspace.case_id,
            "../config",
            "zip",
        )

    audit_id = bundle["audit"]["audit_id"]
    with create_session(workspace.case_dir_abs / "case.db") as session:
        record = session.get(AuditEventRecord, audit_id)
        assert record is not None
        details = json.loads(record.details_json)
        details["zip_rel_path"] = (
            "cases/CASE-20260723-OTHER/exports/bundles/"
            f"{bundle['bundle_id']}/case-evidence-bundle.zip"
        )
        record.details_json = json.dumps(details, ensure_ascii=False, sort_keys=True)
        session.add(record)
        session.commit()

    listed = list_case_evidence_bundles(runtime, workspace.case_id)
    assert listed["bundles"][0]["status"] == "integrity_metadata_mismatch"
    assert "audit_zip_rel_path_mismatch" in listed["bundles"][0]["warnings"]
    with pytest.raises(EvidenceBundleAuthorityError, match="authority"):
        resolve_case_evidence_bundle_download(
            runtime,
            workspace.case_id,
            bundle["bundle_id"],
            "zip",
        )


def test_case_evidence_bundle_history_degrades_ambiguous_audit_and_missing_file(
    tmp_path: Path,
):
    runtime, workspace, *_ = _seed_bundle_case(
        tmp_path,
        "CASE-20260723-HIST-AMB",
    )
    bundle = save_case_evidence_bundle(runtime, workspace.case_id)
    original_audit = next(
        item
        for item in list_audit_events(runtime, workspace.case_id)
        if item["audit_id"] == bundle["audit"]["audit_id"]
    )
    append_audit_event(
        workspace.case_dir_abs,
        "export.bundle.saved",
        original_audit["details"],
    )

    ambiguous = list_case_evidence_bundles(runtime, workspace.case_id)

    assert ambiguous["bundles"][0]["status"] == "unverified_audit"
    assert "bundle_audit_ambiguous" in ambiguous["bundles"][0]["warnings"]
    with pytest.raises(EvidenceBundleAuthorityError, match="authority"):
        resolve_case_evidence_bundle_download(
            runtime,
            workspace.case_id,
            bundle["bundle_id"],
            "manifest_json",
        )

    Path(bundle["manifest_md_abs_path"]).unlink()
    incomplete = list_case_evidence_bundles(runtime, workspace.case_id)
    assert incomplete["bundles"][0]["status"] == "incomplete"
    assert "manifest_md_missing" in incomplete["bundles"][0]["warnings"]


def test_case_evidence_bundle_history_rejects_bundle_directory_alias(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260723-BUNDLE-HISTORY-ALIAS",
        "Evidence Bundle History Alias",
        "Trace Lab",
    )
    bundle_root = workspace.case_dir_abs / "exports" / "bundles"
    bundle_root.mkdir(parents=True)
    external = tmp_path / "external-bundle"
    external.mkdir()
    alias_id = "BUNDLE-20260723T235956Z-cafebabe"
    alias = bundle_root / alias_id
    _create_directory_alias(alias, external)

    listed = list_case_evidence_bundles(runtime, workspace.case_id)

    assert listed["bundles"][0]["bundle_id"] == alias_id
    assert listed["bundles"][0]["status"] == "invalid_path"
    assert listed["bundles"][0]["manifest_json_rel_path"] == ""
    with pytest.raises(ValueError, match="alias"):
        resolve_case_evidence_bundle_download(
            runtime,
            workspace.case_id,
            alias_id,
            "zip",
        )
