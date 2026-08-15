from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.windows_persistence_collection import (
    WindowsPersistenceCollectionError,
    WindowsPersistenceCollectionOutcomeUnknown,
)


CASE_ID = "CASE-20260729-PERSIST-TOOL"
RUN_ID = "AGRUN-PERSIST-TOOL"
TOOL_CALL_ID = "AGTC-PERSIST-TOOL"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Persistence Tool", "Synthetic")
    return runtime


def _result(collection_status: str) -> dict:
    statuses = {
        "completed": ("completed",) * 4,
        "partial": ("completed", "completed", "completed", "failed"),
        "failed": ("failed",) * 4,
    }[collection_status]
    sections = []
    evidence_refs = []
    command_evidence_refs = []
    audit_refs = ["AUD-WPC-SYNTHETIC"]
    for index, (collector, status) in enumerate(
        zip(
            (
                "scheduled_tasks",
                "startup_commands",
                "run_keys",
                "wmi_persistence",
            ),
            statuses,
            strict=True,
        ),
        start=1,
    ):
        evidence_id = (
            f"EV-SECTION-{index}" if status == "completed" else ""
        )
        command_evidence_id = f"EV-COMMAND-{index}"
        command_audit_id = f"AUD-COMMAND-{index}"
        if evidence_id:
            evidence_refs.append(evidence_id)
        command_evidence_refs.append(command_evidence_id)
        audit_refs.append(command_audit_id)
        sections.append(
            {
                "collector": collector,
                "status": status,
                "error_code": (
                    "" if status == "completed" else "collector_command_failed"
                ),
                "row_limit": (10_000, 5_000, 10_000, 5_000)[index - 1],
                "row_count": 1 if status == "completed" else 0,
                "has_more": False,
                "observed_at": (
                    "2026-07-29T04:00:00+00:00"
                    if status == "completed"
                    else ""
                ),
                "evidence_id": evidence_id,
                "source_type": (
                    "windows_scheduled_tasks",
                    "windows_startup_commands",
                    "windows_run_keys",
                    "windows_wmi_persistence",
                )[index - 1],
                "source_command_id": f"CMD-WPC-{index}",
                "source_command_evidence_id": command_evidence_id,
                "command_audit_id": command_audit_id,
                "absolute_path": r"C:\customer\raw.txt",
                "raw_stderr": "SECRET-VALUE",
                "command_line": "sensitive --argument",
            }
        )
    manifest_id = "EV-PERSIST-MANIFEST"
    evidence_refs.append(manifest_id)
    completed = sum(status == "completed" for status in statuses)
    return {
        "schema_version": "traceusb.windows_persistence_collection.v1",
        "collection_id": "WPC-SYNTHETIC",
        "host_name": "WIN-SYNTHETIC",
        "observed_start": (
            "2026-07-29T04:00:00+00:00" if completed else ""
        ),
        "observed_end": (
            "2026-07-29T04:00:00+00:00" if completed else ""
        ),
        "collection_status": collection_status,
        "sections": sections,
        "coverage": {
            "requested_collectors": 4,
            "completed_collectors": completed,
            "failed_collectors": 4 - completed,
            "row_limit_reached": False,
            "run_keys_loaded_hives_best_effort": True,
            "wmi_namespace": "root\\subscription",
        },
        "limitations": (
            ["snapshot_only"]
            if collection_status == "completed"
            else ["snapshot_only", "partial_collection"]
        ),
        "evidence_refs": evidence_refs,
        "command_evidence_refs": command_evidence_refs,
        "audit_refs": audit_refs,
        "artifacts": [],
        "adopted": False,
        "raw_stdout": "SECRET-VALUE",
        "raw_stderr": "SECRET-VALUE",
        "absolute_path": r"C:\customer\raw.txt",
        "command_text": "Get-Secret",
        "confirmed_fact": False,
    }


def test_windows_persistence_collect_manifest_has_strict_empty_input(
    tmp_path: Path,
) -> None:
    registry = InvestigationToolRegistry(_runtime(tmp_path))
    manifest = next(
        item for item in registry.manifest()
        if item.name == "windows_persistence_collect"
    )
    assert manifest.category.value == "command"
    assert manifest.side_effects.model_dump() == {
        "writes_case_db": True,
        "writes_files": True,
        "writes_audit": True,
        "executes_command": True,
        "calls_llm": False,
    }
    assert manifest.input_schema["properties"] == {}
    assert manifest.input_schema["additionalProperties"] is False
    registry.validate("windows_persistence_collect", "1.0.0", {})
    for invalid in (
        {"command": "Get-Process"},
        {"path": r"C:\Windows"},
        {"host": "remote"},
        {"limit": 1},
        {"timeout": 1},
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate(
                "windows_persistence_collect",
                "1.0.0",
                invalid,
            )


@pytest.mark.parametrize(
    ("collection_status", "tool_status", "error_code"),
    [
        ("completed", "completed", ""),
        ("partial", "completed", ""),
        (
            "failed",
            "failed",
            "windows_persistence_collection_failed",
        ),
    ],
)
def test_windows_persistence_collect_projection_is_bounded_and_advisory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    collection_status: str,
    tool_status: str,
    error_code: str | None,
) -> None:
    runtime = _runtime(tmp_path)
    from app.services import investigation_tools

    monkeypatch.setattr(
        investigation_tools,
        "collect_windows_persistence",
        lambda *_args, **_kwargs: _result(collection_status),
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "windows_persistence_collect",
        "1.0.0",
        {},
    )
    outcome = registry.execute(
        "windows_persistence_collect",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_run_id=RUN_ID,
        runtime_tool_call_id=TOOL_CALL_ID,
        runtime_secret_values=("SECRET-VALUE",),
    )

    assert outcome.status.value == tool_status
    assert outcome.error_code == error_code
    assert outcome.details["content_type"] == "windows_persistence_collection"
    assert outcome.details["collection_status"] == collection_status
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["host_compromise_confirmed"] is False
    assert outcome.details["raw_command_output_returned"] is False
    assert outcome.details["raw_stderr_returned"] is False
    assert outcome.details["host_state_changed"] is False
    assert outcome.evidence_refs == [
        *_result(collection_status)["evidence_refs"],
        *_result(collection_status)["command_evidence_refs"],
    ]
    assert outcome.audit_refs == _result(collection_status)["audit_refs"]
    serialized = json.dumps(outcome.model_dump(), ensure_ascii=False)
    assert "SECRET-VALUE" not in serialized
    assert r"C:\\customer" not in serialized
    assert "Get-Secret" not in serialized
    assert "sensitive --argument" not in serialized


@pytest.mark.parametrize(
    ("failure", "status", "error_code"),
    [
        (
            WindowsPersistenceCollectionError(
                "windows_persistence_platform_unsupported",
                r"raw C:\host",
            ),
            "blocked",
            "windows_persistence_platform_unsupported",
        ),
        (
            WindowsPersistenceCollectionError(
                "windows_persistence_collection_write_failed",
                "raw stderr",
                {
                    "schema_version": "traceusb.windows_persistence_collection.v1",
                    "collection_id": "WPC-SYNTHETIC",
                    "collection_status": "failed",
                    "sections": [],
                    "canonical_evidence_written": False,
                    "command_results_preserved": True,
                },
            ),
            "failed",
            "windows_persistence_collection_write_failed",
        ),
        (
            WindowsPersistenceCollectionOutcomeUnknown(
                "raw stderr",
                {
                    "schema_version": "traceusb.windows_persistence_collection.v1",
                    "collection_id": "WPC-SYNTHETIC",
                    "collection_status": "partial",
                    "sections": [],
                },
            ),
            "outcome_unknown",
            "tool_outcome_unknown",
        ),
    ],
)
def test_windows_persistence_collect_failures_are_controlled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
    status: str,
    error_code: str,
) -> None:
    runtime = _runtime(tmp_path)
    from app.services import investigation_tools

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(
        investigation_tools,
        "collect_windows_persistence",
        fail,
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "windows_persistence_collect",
        "1.0.0",
        {},
    )
    outcome = registry.execute(
        "windows_persistence_collect",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_run_id=RUN_ID,
        runtime_tool_call_id=TOOL_CALL_ID,
    )

    assert outcome.status.value == status
    assert outcome.error_code == error_code
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["host_compromise_confirmed"] is False
    serialized = json.dumps(outcome.model_dump(), ensure_ascii=False)
    assert r"C:\\host" not in serialized
    assert "raw stderr" not in serialized


def test_windows_persistence_collect_requires_durable_runtime_authority(
    tmp_path: Path,
) -> None:
    registry = InvestigationToolRegistry(_runtime(tmp_path))
    arguments = registry.validate(
        "windows_persistence_collect",
        "1.0.0",
        {},
    )
    outcome = registry.execute(
        "windows_persistence_collect",
        "1.0.0",
        CASE_ID,
        arguments,
    )
    assert outcome.status.value == "failed"
    assert outcome.error_code == (
        "windows_persistence_runtime_authority_missing"
    )
    assert outcome.evidence_refs == []
    assert outcome.audit_refs == []
