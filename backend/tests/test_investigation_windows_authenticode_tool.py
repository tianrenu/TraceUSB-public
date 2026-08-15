from __future__ import annotations

import json
from pathlib import Path
from threading import Event
from typing import Any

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
import app.services.investigation_tools as investigation_tools_module
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path
from app.services.windows_authenticode_analysis import (
    WindowsAuthenticodeAnalysisError,
    WindowsAuthenticodeEvidenceInvalid,
)


CASE_ID = "CASE-20260729-AUTHENTICODE-TOOL"
RAW_MARKER = "TRACEUSB-AUTHENTICODE-RAW-MARKER"


def _runtime_with_sample(tmp_path: Path) -> tuple[RuntimePaths, str]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Authenticode Tool", "Synthetic")
    source = tmp_path / "sample.exe"
    source.write_bytes(f"MZ{RAW_MARKER}".encode("ascii"))
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "file_sample",
    )
    return runtime, imported.evidence_id


def _analysis_result(evidence_id: str) -> dict[str, Any]:
    return {
        "schema_version": "traceusb.windows_authenticode_analysis.v1",
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "source": {
            "evidence_id": evidence_id,
            "byte_size": 37,
            "sha256": "1" * 64,
        },
        "engine": {
            "name": "winverifytrust_embedded_offline",
            "powershell_version": "5.1.22621.4391",
            "script_sha256": "2" * 64,
            "job_object_used": True,
        },
        "observed_at": "2026-07-29T01:02:03+00:00",
        "trust": {
            "status": "valid",
            "hresult": "0x00000000",
            "signature_present": True,
            "signature_integrity_valid": True,
            "current_host_trust_accepted": True,
        },
        "signer_certificate": {
            "subject": "CN=TraceUSB Synthetic Publisher",
            "issuer": "CN=TraceUSB Synthetic Root",
            "thumbprint_sha1": "3" * 40,
            "certificate_sha256": "4" * 64,
            "serial_number": "00ab12",
            "not_before_utc": "2025-01-01T00:00:00+00:00",
            "not_after_utc": "2030-01-01T00:00:00+00:00",
            "signature_algorithm_oid": "1.2.840.113549.1.1.11",
            "public_key_algorithm_oid": "1.2.840.113549.1.1.1",
            "enhanced_key_usages": [
                {"oid": "1.3.6.1.5.5.7.3.3", "name": "Code Signing"}
            ],
        },
        "coverage": {
            "source_evidence_verified_before": True,
            "source_evidence_verified_after": True,
            "embedded_signature_checked": True,
            "catalog_signature_checked": False,
            "primary_signature_only": True,
            "network_retrieval_disabled": True,
            "revocation_checked": False,
            "current_host_trust_store_used": True,
            "sample_executed": False,
            "external_lookup_performed": False,
            "source_tool_call_id": "AGTC-AUTHENTICODE",
            "limitations": ["catalog_signatures_not_checked"],
        },
        "limitations": [
            "catalog_signatures_not_checked",
            "signature_status_is_not_a_malware_verdict",
        ],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "external_lookup_performed": False,
        "network_retrieval_disabled": True,
        "revocation_checked": False,
        "catalog_signature_checked": False,
        "primary_signature_only": True,
        "raw_payload_not_returned": True,
        "host_path_not_returned": True,
    }


def test_authenticode_manifest_is_exact_evidence_only_command(tmp_path: Path):
    runtime, evidence_id = _runtime_with_sample(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item
        for item in registry.manifest()
        if item.name == "windows_authenticode_analyze"
    )

    assert manifest.category.value == "command"
    assert manifest.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": True,
    }
    assert set(manifest.input_schema["properties"]) == {"evidence_id"}
    assert manifest.input_schema["required"] == ["evidence_id"]
    assert manifest.input_schema["additionalProperties"] is False
    registry.validate(
        "windows_authenticode_analyze",
        "1.0.0",
        {"evidence_id": evidence_id},
    )

    for invalid in (
        {},
        {"evidence_id": ""},
        {"evidence_id": f" {evidence_id}"},
        {"evidence_id": evidence_id, "path": r"C:\customer\sample.exe"},
        {"evidence_id": evidence_id, "powershell": "Get-AuthenticodeSignature"},
        {"evidence_id": evidence_id, "revocation": True},
        {"evidence_id": evidence_id, "catalog": True},
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate(
                "windows_authenticode_analyze",
                "1.0.0",
                invalid,
            )


def test_authenticode_tool_projects_bounded_advisory_result_and_no_domain_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, evidence_id = _runtime_with_sample(tmp_path)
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
    captured: dict[str, Any] = {}

    def analyze(runtime_arg, case_id, **kwargs):
        captured["runtime"] = runtime_arg
        captured["case_id"] = case_id
        captured.update(kwargs)
        return _analysis_result(kwargs["evidence_id"])

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_windows_authenticode_scoped",
        analyze,
    )
    registry = InvestigationToolRegistry(runtime)
    cancellation = Event()
    arguments = registry.validate(
        "windows_authenticode_analyze",
        "1.0.0",
        {"evidence_id": evidence_id},
    )
    outcome = registry.execute(
        "windows_authenticode_analyze",
        "1.0.0",
        CASE_ID,
        arguments,
        runtime_tool_call_id="AGTC-AUTHENTICODE",
        tool_cancellation=cancellation,
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": True,
    }
    assert outcome.evidence_refs == [evidence_id]
    assert not outcome.artifact_refs
    assert not outcome.audit_refs
    assert outcome.details["content_type"] == "windows_authenticode_analysis"
    assert outcome.details["schema_version"] == (
        "traceusb.windows_authenticode_analysis.v1"
    )
    assert outcome.details["requested_evidence_ids"] == [evidence_id]
    assert outcome.details["consumed_evidence_ids"] == [evidence_id]
    assert outcome.details["source_tool_call_id"] == "AGTC-AUTHENTICODE"
    assert outcome.details["trust"]["status"] == "valid"
    assert outcome.details["coverage"]["catalog_signature_checked"] is False
    assert outcome.details["raw_payload_not_returned"] is True
    assert outcome.details["host_path_not_returned"] is True
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["host_infection_confirmed"] is False
    assert captured["runtime"] is runtime
    assert captured["case_id"] == CASE_ID
    assert captured["source_tool_call_id"] == "AGTC-AUTHENTICODE"
    assert captured["cancellation"] is cancellation
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    assert RAW_MARKER not in serialized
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


def test_authenticode_tool_rejects_wrong_source_and_tampered_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, evidence_id = _runtime_with_sample(tmp_path)
    generic = tmp_path / "generic.log"
    generic.write_text("synthetic", encoding="utf-8")
    wrong_source = import_evidence_path(
        runtime,
        CASE_ID,
        generic,
        "generic_log",
    )
    calls = 0

    def should_not_run(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _analysis_result(evidence_id)

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_windows_authenticode_scoped",
        should_not_run,
    )
    registry = InvestigationToolRegistry(runtime)

    wrong = registry.execute(
        "windows_authenticode_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "windows_authenticode_analyze",
            "1.0.0",
            {"evidence_id": wrong_source.evidence_id},
        ),
        runtime_tool_call_id="AGTC-AUTHENTICODE-WRONG",
    )
    assert wrong.status.value == "failed"
    assert wrong.error_code == "authenticode_source_type_invalid"
    assert wrong.details["partial_result_returned"] is False

    stored_rel = next(
        item["stored_rel_path"]
        for item in list_evidence(runtime, CASE_ID)
        if item["evidence_id"] == evidence_id
    )
    runtime.abs_from_rel(stored_rel).write_bytes(b"MZtampered")
    tampered = registry.execute(
        "windows_authenticode_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "windows_authenticode_analyze",
            "1.0.0",
            {"evidence_id": evidence_id},
        ),
        runtime_tool_call_id="AGTC-AUTHENTICODE-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "authenticode_evidence_invalid"
    assert tampered.details["gate_warnings"]
    assert calls == 0


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (
            WindowsAuthenticodeAnalysisError(
                "authenticode_host_unsupported",
                "synthetic",
            ),
            "blocked",
        ),
        (
            WindowsAuthenticodeAnalysisError(
                "authenticode_engine_unavailable",
                "synthetic",
            ),
            "blocked",
        ),
        (
            WindowsAuthenticodeAnalysisError(
                "authenticode_cancelled",
                "synthetic",
                stdout_bytes=10,
            ),
            "cancelled",
        ),
        (
            WindowsAuthenticodeAnalysisError(
                "authenticode_timed_out",
                "synthetic",
                stderr_bytes=11,
            ),
            "timed_out",
        ),
        (
            WindowsAuthenticodeAnalysisError(
                "authenticode_output_invalid",
                "synthetic",
                stdout_bytes=12,
                stderr_bytes=13,
            ),
            "failed",
        ),
        (
            WindowsAuthenticodeEvidenceInvalid(
                "authenticode_evidence_changed",
                "synthetic",
                stdout_bytes=14,
            ),
            "failed",
        ),
    ],
)
def test_authenticode_tool_maps_controlled_failures_without_partial_trust(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: WindowsAuthenticodeAnalysisError,
    expected_status: str,
):
    runtime, evidence_id = _runtime_with_sample(tmp_path)

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_windows_authenticode_scoped",
        fail,
    )
    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "windows_authenticode_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "windows_authenticode_analyze",
            "1.0.0",
            {"evidence_id": evidence_id},
        ),
        runtime_tool_call_id="AGTC-AUTHENTICODE-FAILURE",
    )

    assert outcome.status.value == expected_status
    assert outcome.error_code == error.code
    assert outcome.details["content_type"] == (
        "windows_authenticode_analysis_rejected"
    )
    assert outcome.details["partial_result_returned"] is False
    assert "trust" not in outcome.details
    assert "signer_certificate" not in outcome.details
    assert outcome.details["raw_payload_not_returned"] is True
    assert outcome.details["host_path_not_returned"] is True
