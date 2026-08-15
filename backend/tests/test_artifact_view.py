from __future__ import annotations

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.artifact_view import read_case_artifact
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.command_executor import execute_command
from app.services.log_import import import_evidence_path


def _seed_artifact_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-ARTIFACT",
        "Artifact Viewer Case",
        "Synthetic Lab",
    )
    source = workspace.case_dir_abs / "imports" / "artifact-source.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("alpha\nbravo\ncharlie\n", encoding="utf-8")
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        source,
        "generic_log",
    )
    command = execute_command(
        runtime,
        workspace.case_id,
        "CMD-ARTIFACT-0001",
        "echo artifact-viewer",
        shell_type="cmd",
    )
    return runtime, workspace, evidence, command


def test_read_evidence_artifact_by_evidence_id(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)

    payload = read_case_artifact(
        runtime,
        workspace.case_id,
        ref_type="evidence",
        ref=evidence.evidence_id,
        artifact="raw",
    )

    assert payload["case_id"] == workspace.case_id
    assert payload["ref_type"] == "evidence"
    assert payload["ref"] == evidence.evidence_id
    assert payload["artifact"] == "raw"
    assert payload["rel_path"] == evidence.stored_rel_path
    assert payload["sha256"] == evidence.sha256
    assert payload["is_binary"] is False
    assert "alpha" in payload["content_text"]
    assert payload["side_effects"]["writes_case_db"] is False


def test_read_command_stdout_stderr_and_evidence_json(tmp_path):
    runtime, workspace, _, command = _seed_artifact_case(tmp_path)

    stdout_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "stdout"
    )
    stderr_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "stderr"
    )
    evidence_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "evidence"
    )

    assert "artifact-viewer" in stdout_payload["content_text"]
    assert stderr_payload["content_text"] == ""
    assert command.command_id in evidence_payload["content_text"]
    assert evidence_payload["rel_path"] == command.evidence_rel_path


def test_read_artifact_bounded_offset_and_truncation(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)

    first = read_case_artifact(
        runtime,
        workspace.case_id,
        "evidence",
        evidence.evidence_id,
        "raw",
        offset=0,
        limit=5,
    )
    second = read_case_artifact(
        runtime,
        workspace.case_id,
        "evidence",
        evidence.evidence_id,
        "raw",
        offset=first["next_offset"],
        limit=5,
    )

    assert first["content_text"] == "alpha"
    assert first["truncated"] is True
    assert first["next_offset"] == 5
    assert second["offset"] == 5
    assert second["returned_bytes"] <= 5


def test_binary_artifact_returns_metadata_without_decoding(tmp_path):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)
    binary_path = workspace.case_dir_abs / "reports" / "sample.bin"
    binary_path.parent.mkdir(parents=True, exist_ok=True)
    binary_path.write_bytes(b"\x00\xff\x00TRACEUSB")
    rel_path = runtime.rel_to_home(binary_path).as_posix()

    payload = read_case_artifact(
        runtime, workspace.case_id, "rel_path", rel_path, "file"
    )

    assert payload["is_binary"] is True
    assert payload["content_text"] == ""
    assert payload["size"] == binary_path.stat().st_size
    assert payload["warnings"] == ["binary_artifact_not_decoded"]


@pytest.mark.parametrize(
    "ref",
    [
        "../config/local.env",
        "C:/Windows/win.ini",
        "cases/CASE-OTHER/evidence/raw/file.txt",
    ],
)
def test_path_traversal_and_other_case_rel_paths_are_rejected(tmp_path, ref):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)

    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "rel_path", ref, "file")


def test_invalid_reference_combinations_are_rejected(tmp_path):
    runtime, workspace, evidence, command = _seed_artifact_case(tmp_path)

    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "evidence", evidence.evidence_id, "stdout")
    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "command", command.command_id, "raw")
    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "rel_path", evidence.stored_rel_path, "raw")
    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "unknown", evidence.evidence_id, "raw")


def test_missing_refs_raise_file_not_found(tmp_path):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)

    with pytest.raises(FileNotFoundError):
        read_case_artifact(runtime, workspace.case_id, "evidence", "EV-MISSING", "raw")
    with pytest.raises(FileNotFoundError):
        read_case_artifact(runtime, workspace.case_id, "command", "CMD-MISSING", "stdout")


def test_gb18030_text_fallback(tmp_path):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)
    text_path = workspace.case_dir_abs / "reports" / "gb18030.txt"
    text_path.parent.mkdir(parents=True, exist_ok=True)
    text_path.write_bytes("中文证据".encode("gb18030"))
    rel_path = runtime.rel_to_home(text_path).as_posix()

    payload = read_case_artifact(runtime, workspace.case_id, "rel_path", rel_path, "file")

    assert payload["encoding"] == "gb18030"
    assert "中文证据" in payload["content_text"]


def test_read_case_artifact_is_read_only(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    audit_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    read_case_artifact(runtime, workspace.case_id, "evidence", evidence.evidence_id, "raw")

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_audit_events(runtime, workspace.case_id) == audit_before


def test_artifact_view_api_reads_command_stdout(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, _, command = _seed_artifact_case(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/api/cases/{workspace.case_id}/artifacts/view",
        params={
            "ref_type": "command",
            "ref": command.command_id,
            "artifact": "stdout",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["artifact"] == "stdout"
    assert "artifact-viewer" in payload["content_text"]
    assert payload["side_effects"]["writes_case_db"] is False


def test_artifact_view_api_rejects_path_escape(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, _, _ = _seed_artifact_case(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/api/cases/{workspace.case_id}/artifacts/view",
        params={"ref_type": "rel_path", "ref": "../config/local.env", "artifact": "file"},
    )

    assert response.status_code == 400


def test_artifact_view_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.get(
        "/api/cases/CASE-20260630-MISSING/artifacts/view",
        params={"ref_type": "evidence", "ref": "EV-NOPE", "artifact": "raw"},
    )

    assert response.status_code == 404
