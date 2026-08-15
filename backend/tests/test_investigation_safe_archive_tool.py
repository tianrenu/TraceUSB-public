from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import zipfile

import pytest

from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path


CASE_ID = "CASE-20260729-SAFE-ARCHIVE-TOOL"


def _zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    payload = BytesIO()
    with zipfile.ZipFile(
        payload,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return payload.getvalue()


def _runtime_with_archive(tmp_path: Path) -> tuple[RuntimePaths, str]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Safe Archive", "Synthetic")
    source = tmp_path / "evidence.zip"
    source.write_bytes(
        _zip_bytes(
            [
                ("logs/firewall.csv", b"RAW_ARCHIVE_MEMBER_CONTENT"),
                ("nested/sample.zip", b"NOT_OPENED"),
            ]
        )
    )
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "archive_file",
    )
    return runtime, imported.evidence_id


def test_safe_archive_manifest_has_strict_evidence_only_input(tmp_path: Path):
    runtime, evidence_id = _runtime_with_archive(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item for item in registry.manifest() if item.name == "safe_archive_inventory"
    )

    assert manifest.category.value == "read"
    assert manifest.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "executes_command": False,
        "calls_llm": False,
    }
    assert set(manifest.input_schema["properties"]) == {"evidence_id"}
    assert manifest.input_schema["additionalProperties"] is False
    registry.validate(
        "safe_archive_inventory",
        "1.0.0",
        {"evidence_id": evidence_id},
    )
    for forbidden in (
        {"path": r"C:\customer\archive.zip"},
        {"password": "secret"},
        {"extract_to": "cases/output"},
        {"member": "logs/firewall.csv"},
        {"recursive": True},
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate(
                "safe_archive_inventory",
                "1.0.0",
                {"evidence_id": evidence_id, **forbidden},
            )


def test_safe_archive_tool_is_bounded_advisory_and_domain_read_only(
    tmp_path: Path,
):
    runtime, evidence_id = _runtime_with_archive(tmp_path)
    before = {
        "evidence": list_evidence(runtime, CASE_ID),
        "tasks": list_tasks(runtime, CASE_ID),
        "graph": read_graph(runtime, CASE_ID),
        "audits": list_audit_events(runtime, CASE_ID),
        "commands": list_commands(runtime, CASE_ID),
        "tree": sorted(
            path.relative_to(runtime.case_dir(CASE_ID)).as_posix()
            for path in runtime.case_dir(CASE_ID).rglob("*")
        ),
    }
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "safe_archive_inventory",
        "1.0.0",
        {"evidence_id": evidence_id},
    )

    outcome = registry.execute(
        "safe_archive_inventory",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_tool_call_id="AGTC-SAFE-ARCHIVE",
    )

    assert outcome.status.value == "completed"
    assert not any(outcome.side_effects.model_dump().values())
    assert outcome.evidence_refs == [evidence_id]
    assert outcome.details["content_type"] == "safe_archive_inventory"
    assert outcome.details["schema_version"] == (
        "traceusb.safe_archive_inventory.v2"
    )
    assert outcome.details["requested_evidence_ids"] == [evidence_id]
    assert outcome.details["consumed_evidence_ids"] == [evidence_id]
    assert outcome.details["source_tool_call_id"] == "AGTC-SAFE-ARCHIVE"
    assert outcome.details["archive"]["member_count"] == 2
    assert outcome.details["archive"]["nested_archive_candidate_count"] == 1
    assert outcome.details["coverage"]["central_directory_complete"] is True
    assert outcome.details["coverage"]["local_headers_complete"] is True
    assert outcome.details["coverage"]["local_headers_consistent"] is True
    assert (
        outcome.details["archive"]["local_header_inconsistent_member_count"]
        == 0
    )
    assert outcome.details["member_content_read"] is False
    assert outcome.details["members_extracted"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["incident_attribution"] is False
    serialized = json.dumps(outcome.model_dump(mode="json"))
    assert "RAW_ARCHIVE_MEMBER_CONTENT" not in serialized
    assert "NOT_OPENED" not in serialized
    assert str(tmp_path) not in serialized
    assert list_evidence(runtime, CASE_ID) == before["evidence"]
    assert list_tasks(runtime, CASE_ID) == before["tasks"]
    assert read_graph(runtime, CASE_ID) == before["graph"]
    assert list_audit_events(runtime, CASE_ID) == before["audits"]
    assert list_commands(runtime, CASE_ID) == before["commands"]
    assert sorted(
        path.relative_to(runtime.case_dir(CASE_ID)).as_posix()
        for path in runtime.case_dir(CASE_ID).rglob("*")
    ) == before["tree"]


def test_safe_archive_tool_rejects_wrong_source_tamper_and_invalid_zip(
    tmp_path: Path,
):
    runtime, archive_evidence_id = _runtime_with_archive(tmp_path)
    plain = tmp_path / "plain.txt"
    plain.write_text("not archive", encoding="utf-8")
    wrong_source = import_evidence_path(
        runtime,
        CASE_ID,
        plain,
        "generic_log",
    )
    invalid_zip = import_evidence_path(
        runtime,
        CASE_ID,
        plain,
        "archive_file",
    )
    registry = InvestigationToolRegistry(runtime)

    cases = [
        (
            wrong_source.evidence_id,
            "safe_archive_source_type_invalid",
        ),
        (
            invalid_zip.evidence_id,
            "archive_invalid_zip",
        ),
    ]
    for evidence_id, expected_code in cases:
        arguments = registry.validate(
            "safe_archive_inventory",
            "1.0.0",
            {"evidence_id": evidence_id},
        )
        outcome = registry.execute(
            "safe_archive_inventory",
            "1.0.0",
            CASE_ID,
            arguments,
            runtime_tool_call_id=f"AGTC-{expected_code}",
        )
        assert outcome.status.value == "failed"
        assert outcome.error_code == expected_code
        assert outcome.details["confirmed_fact"] is False
        assert outcome.details["members_extracted"] is False
        assert "not archive" not in json.dumps(outcome.model_dump(mode="json"))

    stored_rel = next(
        item["stored_rel_path"]
        for item in list_evidence(runtime, CASE_ID)
        if item["evidence_id"] == archive_evidence_id
    )
    runtime.abs_from_rel(stored_rel).write_bytes(b"tampered")
    tampered = registry.execute(
        "safe_archive_inventory",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "safe_archive_inventory",
            "1.0.0",
            {"evidence_id": archive_evidence_id},
        ),
        runtime_tool_call_id="AGTC-SAFE-ARCHIVE-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "safe_archive_evidence_invalid"
    assert tampered.details["gate_warnings"]
